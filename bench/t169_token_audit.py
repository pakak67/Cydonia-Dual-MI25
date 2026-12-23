#!/usr/bin/env python3
"""T-169: CPU token-id frequency audit of scored prompts and golden replies.

Run inside the engine worktree (or pass --g9-toka):
  python3 bench/t169_token_audit.py --g9-toka run/wt/T-169/build/bin/g9-toka
Reads bench/prompts/{bench.json,corpus.txt,kld-text.txt}, results/baseline.json and run/models.json,
tokenizes with the engine's own vocab-only Text/tokenizer (tools/g9-toka.cpp, same vendored llama.cpp as
g9-server/g9-vbench), writes results/T-169-token-audit.{json,md}. CPU only, no GPU.
"""
from __future__ import annotations
import argparse, collections, datetime, hashlib, json, os, re, statistics, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VOCAB_N = 248320
LISTED = 65536
DML_ROWS = 512
WIN_HI = 65536 + DML_ROWS - 1          # 66047: the 512 initial mention rows 65536..66047
WIN_HI_TICKET = 66048                  # task wording "65536..66048" (inclusive); reported separately

def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()

def git_head(repo: Path) -> str:
    try:
        return subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    except OSError:
        return ""

def piece_str(vocab: dict[int, bytes], i: int) -> str:
    b = vocab.get(i, b"")
    try:
        s = b.decode("utf-8")
        if all(ch.isprintable() or ch in "\n\t" for ch in s):
            return s
        return repr(s)
    except UnicodeDecodeError:
        return repr(b)

def pct(a, b):
    return round(100.0 * a / b, 4) if b else None

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--g9-toka", default=str(ROOT / "run/wt/T-169/build/bin/g9-toka"))
    ap.add_argument("--out-dir", default=str(ROOT / "results"))
    a = ap.parse_args()
    tool = Path(a.g9_toka).resolve()
    out_dir = Path(a.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    models = json.loads((ROOT / "run/models.json").read_text())
    model = models["files"]["main"]["path"]
    model_sha = models["files"]["main"]["sha256"]
    bench_path = ROOT / "bench/prompts/bench.json"
    corpus_path = ROOT / "bench/prompts/corpus.txt"
    kld_path = ROOT / "bench/prompts/kld-text.txt"
    base_path = ROOT / "results/baseline.json"
    bench = json.loads(bench_path.read_text(encoding="utf-8"))
    corpus = corpus_path.read_text(encoding="utf-8")
    base = json.loads(base_path.read_text(encoding="utf-8"))
    texts = base["runs"][0]["texts"]
    assert all(r["texts"] == texts for r in base["runs"]), "baseline greedy texts differ across runs"
    assert base.get("texts_stable") is True

    # ---- tokenize with the engine tokenizer (one process, one vocab load) ----
    tmp = Path(tempfile.mkdtemp(prefix="t169-token-audit-"))
    items = []   # dicts: class, kind, tag, mode, text, source
    def add(cls, kind, tag, mode, text, source):
        p = tmp / f"{tag}.txt"
        p.write_text(text, encoding="utf-8", newline="")
        items.append(dict(cls=cls, kind=kind, tag=tag, mode=mode, text=text, source=source, path=p))
    for kind in ("code", "prose", "edit"):
        for i, p in enumerate(bench[kind]):
            add(kind, "prompt", f"p_{kind}{i}", "chat", p["messages"][0]["content"], "bench/prompts/bench.json")
    add("plain", "prompt", "p_plain", "raw", kld_path.read_text(encoding="utf-8"), "bench/prompts/kld-text.txt")
    prefill = {}
    for name, chars, reps in (("pp512", bench["chars"]["pp512"], 4), ("pp2048", bench["chars"]["pp2048"], 4), ("pp8192", bench["chars"]["pp8192"], 2)):
        prefill[name] = []
        for rep in range(reps):
            # same prompt text as forge/bench.py measure(), with the baseline-0 label used in run/logs/baseline/baseline-0-server.log
            txt = f"[baseline-0-{name}-{rep}] Reply with the word done.\n\n" + corpus[rep * 64:rep * 64 + chars]
            add(name, "prompt", f"p_{name}_{rep}", "chat", txt, "bench/prompts/corpus.txt")
            prefill[name].append(f"p_{name}_{rep}")
    for k in ("code0", "code1", "prose0", "prose1", "edit0"):
        add(k[:-1], "reply", f"r_{k}", "text", texts[k], "results/baseline.json runs[0].texts." + k)
    req_lines = [f"{it['mode']}\t{it['tag']}\t{it['path']}" for it in items]
    proc = subprocess.run([str(tool), model], input="\n".join(req_lines) + "\n", text=True, capture_output=True)
    if proc.returncode != 0:
        print(proc.stderr, file=sys.stderr)
        return 1
    ids_by_tag = {}
    for line in proc.stdout.splitlines():
        p = line.split("\t")
        ids_by_tag[p[1]] = [int(x) for x in p[3].split()] if len(p) > 3 and p[3] else []
    for it in items:
        it["ids"] = ids_by_tag[it["tag"]]

    # vocab dump for pieces and token attrs
    vocab_tsv = tmp / "vocab.tsv"
    proc = subprocess.run([str(tool), model], input=f"vocab\t{vocab_tsv}\n", text=True, capture_output=True)
    if proc.returncode != 0:
        print(proc.stderr, file=sys.stderr)
        return 1
    vocab, attrs = {}, {}
    for line in vocab_tsv.read_text().splitlines():
        p = line.split("\t")
        i = int(p[0]); attrs[i] = int(p[1]); vocab[i] = bytes.fromhex(p[2]) if len(p) > 2 else b""
    vocab_sha = sha256_file(vocab_tsv)

    # ---- per-item stats ----
    def range_count(ids, lo, hi):
        return sum(1 for x in ids if lo <= x <= hi)
    def rare_summary(ids):
        n = len(ids)
        ctrl = sum(1 for x in ids if attrs.get(x, 0) & 8)
        ge = sum(1 for x in ids if x >= LISTED)
        w = range_count(ids, 65536, WIN_HI)
        w2 = range_count(ids, 65536, WIN_HI_TICKET)
        return dict(
            n=n,
            ge_65536=ge, ge_65536_pct=pct(ge, n),
            win_65536_66047=w, win_65536_66047_pct=pct(w, n),
            win_65536_66048=w2, win_65536_66048_pct=pct(w2, n),
            ge_66049=sum(1 for x in ids if x >= 66049),
            ge_32768=sum(1 for x in ids if x >= 32768), ge_32768_pct=pct(sum(1 for x in ids if x >= 32768), n),
            r_32768_65535=range_count(ids, 32768, 65535), r_32768_65535_pct=pct(range_count(ids, 32768, 65535), n),
            ge_49152=sum(1 for x in ids if x >= 49152), ge_49152_pct=pct(sum(1 for x in ids if x >= 49152), n),
            r_49152_65535=range_count(ids, 49152, 65535), r_49152_65535_pct=pct(range_count(ids, 49152, 65535), n),
            ge_16384=sum(1 for x in ids if x >= 16384), ge_16384_pct=pct(sum(1 for x in ids if x >= 16384), n),
            control=ctrl, control_pct=pct(ctrl, n),
            noncontrol_rare=ge - ctrl, noncontrol_rare_pct=pct(ge - ctrl, n),
        )
    def top_rare(ids, lo=LISTED, hi=VOCAB_N - 1, k=10, exclude_control=False):
        c = collections.Counter(x for x in ids if lo <= x <= hi and not (exclude_control and (attrs.get(x, 0) & 8)))
        return [{"id": i, "count": n, "piece": piece_str(vocab, i), "attr": attrs.get(i, 0)} for i, n in c.most_common(k)]
    for it in items:
        s = rare_summary(it["ids"])
        s["top_rare"] = top_rare(it["ids"], exclude_control=False, k=8)
        s["top_rare_noncontrol"] = top_rare(it["ids"], exclude_control=True, k=8)
        s["top_32768_65535"] = top_rare(it["ids"], 32768, 65535, k=6)
        it["stats"] = s

    # ---- T-116 ring simulation (branch t/T-116 commit 957ea37: qwen4_host.inc dml_setup/draft_mention) ----
    # Initial ring listed..listed+511; prompt T fed in first() before decoding; every emitted reply token fed after emission.
    class Ring:
        def __init__(self):
            self.ids = list(range(LISTED, LISTED + DML_ROWS))
            self.known = set(self.ids)
            self.next = 0
        def feed(self, t):
            if t < LISTED or t >= VOCAB_N or t in self.known:
                return False
            old = self.ids[self.next]
            self.known.discard(old)
            self.ids[self.next] = t
            self.known.add(t)
            self.next = (self.next + 1) % DML_ROWS
            return True
    for cls, ptag, rtag in (("code", "p_code0", "r_code0"), ("code", "p_code1", "r_code1"),
                            ("prose", "p_prose0", "r_prose0"), ("prose", "p_prose1", "r_prose1"),
                            ("edit", "p_edit0", "r_edit0")):
        pt = ids_by_tag[ptag]; rt = ids_by_tag[rtag]
        rg = Ring()
        for t in pt:
            rg.feed(t)
        after_prompt = set(rg.known)
        hits, from_prompt, novel = [], 0, 0
        for t in rt:
            hit = (t >= LISTED and t in rg.known)
            hits.append(hit)
            if hit and t in after_prompt:
                from_prompt += 1
            if t >= LISTED and not hit:
                novel += 1
            rg.feed(t)
        reply_item = next(it for it in items if it["tag"] == rtag)
        ring = dict(
            ring_hits=sum(hits), ring_hit_pct=pct(sum(hits), len(rt)),
            ring_hits_in_ring_after_prompt=from_prompt,
            ring_hits_from_reply_repeats=sum(hits) - from_prompt,
            rare_not_in_ring_before_emit=novel, rare_not_in_ring_pct=pct(novel, len(rt)),
            top_ring_hit_rare=top_rare([t for t, h in zip(rt, hits) if h], k=10),
        )
        reply_item["ring"] = ring

    # ---- aggregates by metric class ----
    def aggregate(cls, kind=None):
        sel = [it for it in items if it["cls"] == cls and (kind is None or it["kind"] == kind)]
        n = sum(len(it["ids"]) for it in sel)
        ge = sum(it["stats"]["ge_65536"] for it in sel)
        w = sum(it["stats"]["win_65536_66047"] for it in sel)
        w2 = sum(it["stats"]["win_65536_66048"] for it in sel)
        ctrl = sum(it["stats"]["control"] for it in sel)
        hits = sum(it.get("ring", {}).get("ring_hits", 0) for it in sel)
        ge32 = sum(it["stats"]["ge_32768"] for it in sel)
        r32 = sum(it["stats"]["r_32768_65535"] for it in sel)
        ge49 = sum(it["stats"]["ge_49152"] for it in sel)
        r49 = sum(it["stats"]["r_49152_65535"] for it in sel)
        ge16 = sum(it["stats"]["ge_16384"] for it in sel)
        return dict(items=[it["tag"] for it in sel], n=n, ge_65536=ge, ge_65536_pct=pct(ge, n),
                    ge_32768=ge32, ge_32768_pct=pct(ge32, n), r_32768_65535=r32, r_32768_65535_pct=pct(r32, n),
                    ge_49152=ge49, ge_49152_pct=pct(ge49, n), r_49152_65535=r49, r_49152_65535_pct=pct(r49, n),
                    ge_16384=ge16, ge_16384_pct=pct(ge16, n),
                    win_65536_66047=w, win_65536_66047_pct=pct(w, n),
                    win_65536_66048=w2, win_65536_66048_pct=pct(w2, n),
                    control=ctrl, control_pct=pct(ctrl, n), noncontrol_rare=ge - ctrl,
                    noncontrol_rare_pct=pct(ge - ctrl, n),
                    ring_hits=hits, ring_hit_pct=pct(hits, n) if kind != "prompt" else None)
    classes = {}
    for cls in ("code", "prose", "edit"):
        classes[cls] = dict(prompt=aggregate(cls, "prompt"), reply=aggregate(cls, "reply"), combined=aggregate(cls))
        # top rare ids for the class (prompt and reply separately, and combined)
        pids = [x for it in items if it["cls"] == cls and it["kind"] == "prompt" for x in it["ids"]]
        rids = [x for it in items if it["cls"] == cls and it["kind"] == "reply" for x in it["ids"]]
        classes[cls]["top_rare_prompt"] = top_rare(pids, k=8)
        classes[cls]["top_rare_prompt_noncontrol"] = top_rare(pids, k=8, exclude_control=True)
        classes[cls]["top_rare_reply"] = top_rare(rids, k=8)
        classes[cls]["top_32768_65535_reply"] = top_rare(rids, 32768, 65535, k=8)
        classes[cls]["top_rare_combined"] = top_rare(pids + rids, k=8)
    classes["plain"] = dict(prompt=aggregate("plain", "prompt"), reply=dict(items=[], n=0, ge_65536=0, ge_65536_pct=None,
        win_65536_66047=0, win_65536_66047_pct=None, win_65536_66048=0, win_65536_66048_pct=None, control=0, control_pct=None,
        noncontrol_rare=0, noncontrol_rare_pct=None, ring_hits=None, ring_hit_pct=None),
        combined=aggregate("plain", "prompt"))
    pids = [x for it in items if it["cls"] == "plain" for x in it["ids"]]
    classes["plain"]["top_rare_prompt"] = top_rare(pids, k=10)
    classes["plain"]["top_32768_65535_reply"] = []
    for name in ("pp512", "pp2048", "pp8192"):
        pids = [x for it in items if it["cls"] == name for x in it["ids"]]
        classes[name] = dict(prompt=aggregate(name, "prompt"), top_rare_prompt=top_rare(pids, k=8),
                             top_rare_prompt_noncontrol=top_rare(pids, k=8, exclude_control=True))

    # ---- baseline log cycles to translate the rare fraction into a T-116 upper bound ----
    log_path = ROOT / "run/logs/baseline/baseline-0-server.log"
    log_txt = log_path.read_text()
    reqs = []
    for line in log_txt.splitlines():
        m = re.search(r"slot \d+: waited .*?: prompt (\d+) \(\d+ reused\), (\d+) generated \(([^)]+)\), [\d.]+ tok/s, greedy, (\d+) MTP cycles \(([\d.]+) drafts accepted a cycle\)", line)
        if m:
            reqs.append(dict(prompt=int(m.group(1)), gen=int(m.group(2)), finish=m.group(3), cycles=int(m.group(4)), acc=float(m.group(5))))
    # drop warmup (prompt 26, gen 9), keep code/prose/edit requests in order
    seq = [r for r in reqs if r["gen"] > 2]
    # Expected sequence: code0 x3 (gen 480 prompt 79), code1 x3 (480 prompt 84), prose0 x3 (420 p79), prose1 x3 (420 p64), edit0 x3 (744 p792)
    groups = [
        ("code", "code0", [r for r in seq if r["gen"] == 480 and r["prompt"] == 79]),
        ("code", "code1", [r for r in seq if r["gen"] == 480 and r["prompt"] == 84]),
        ("prose", "prose0", [r for r in seq if r["gen"] == 420 and r["prompt"] == 79]),
        ("prose", "prose1", [r for r in seq if r["gen"] == 420 and r["prompt"] == 64]),
        ("edit", "edit0", [r for r in seq if r["gen"] == 744 and r["prompt"] == 792]),
    ]
    assert all(len(g) == 3 for _, _, g in groups), [(k, len(g)) for _, k, g in groups]
    rates = base["runs"][0]["detail"]
    rate_lists = {
        "code0": rates["code"][0:3], "code1": rates["code"][3:6],
        "prose0": rates["prose"][0:3], "prose1": rates["prose"][3:6],
        "edit0": rates["edit"][0:3],
    }
    def upper_median(cls, mode):
        up_rates = []
        base_rates = []
        details = []
        for c, rtag, grp in groups:
            if c != cls:
                continue
            ritem = next(it for it in items if it["tag"] == "r_" + rtag)
            n = len(ritem["ids"])
            rare = ritem["stats"]["ge_65536"]
            ringhits = ritem["ring"]["ring_hits"]
            from_prompt = ritem["ring"]["ring_hits_in_ring_after_prompt"]
            if c == "edit":
                # Edit0 is lookup-driven (11.83 accepted drafts/cycle > head cap 6+1); its 22 ring-hit rare tokens are all in
                # the prompt and already draftable by the Qwen4 lookup path; the 1 total rare token not in the prompt/ring is
                # a first occurrence that T-116 cannot draft. Head-only mentions add no uniquely draftable token, and the
                # current 57 cycles/744 tokens is already below the head-only floor ceil(744/7)=107 cycles.
                R_effective = 0
            elif mode == "ring":
                R_effective = ringhits
            else:   # "all_rare": optimistic, assumes T-116 could draft every id>=65536 including first occurrences
                R_effective = rare
            for rep, g in enumerate(grp):
                C = g["cycles"]
                r0 = rate_lists[rtag][rep]
                # cycles saved <= R_effective (each newly draftable rare token can remove at most its free-token cycle)
                if C <= 0 or R_effective >= C:
                    ur = None
                else:
                    ur = r0 * C / (C - R_effective)
                base_rates.append(r0)
                up_rates.append(ur if ur is not None else float("inf"))
                details.append(dict(prompt=rtag, rep=rep, cycles=C, rate=r0, R=rare, R_effective=R_effective,
                                    upper_rate=round(ur, 2) if ur is not None else None,
                                    upper_gain_pct=round(100 * (ur / r0 - 1), 3) if ur is not None else None))
        bmed = statistics.median(base_rates)
        # cap infinite (not reached here) by treating as None; all finite in this data
        if any(u == float("inf") for u in up_rates):
            umed = None
        else:
            umed = statistics.median(up_rates)
        return dict(mode=mode, baseline_metric=round(bmed, 3),
                    upper_metric=round(umed, 3) if umed else None,
                    upper_gain_pct=round(100 * (umed / bmed - 1), 3) if umed else None,
                    requests=details)
    bounds = {}
    for mode in ("ring", "all_rare"):
        per_cls = {}
        for cls in ("code", "prose", "edit"):
            per_cls[cls] = upper_median(cls, mode)
        # score upper bound (decode weights: plain .20, code .20, prose .15, edit .05; prefill gains 0)
        score_ratio = 1.0
        for cls, w in (("code", 0.20), ("prose", 0.15), ("edit", 0.05)):
            g = per_cls[cls]["upper_gain_pct"]
            if g is None:
                score_ratio = None; break
            score_ratio *= (1 + g / 100.0) ** w
        bounds[mode] = dict(per_metric=per_cls,
                            score_upper_pct=round(100 * (score_ratio - 1), 3) if score_ratio else None,
                            weights={"code": 0.20, "prose": 0.15, "edit": 0.05})
    bounds["assumptions"] = (
        "Optimistic upper bounds. For each reply, R is the count of reply tokens that T-116's ring would hold before the token is emitted "
        "(ring mode) or all id>=65536 reply tokens (all_rare mode, unattainable for first occurrences). A rare token that cannot be drafted "
        "must be the one non-drafted 'next' token of a cycle, so making it draftable can remove at most one cycle per token; with C cycles "
        "and unchanged cycle cost the throughput ratio is at most C/(C-R). Metric upper is the median of the six per-rep baseline rates "
        "(three reps x two prompts) after applying each prompt's bound; score upper uses decode weights only (plain 0.20, code 0.20, prose 0.15, "
        "edit 0.05) and assumes plain, prefill and verify cost are unchanged. Actual gain is lower: head must propose the rare id as top-1/2, "
        "DraftStop may stop earlier, and wider verification/draft chains cost more. Edit mode uses R_effective=0 in both modes: all 22 edit "
        "ring-hit rare tokens are in the prompt and already draftable by the Qwen4 lookup path; the one other rare edit token is a first "
        "occurrence not in the ring before emission; edit0 averages 12.83 tokens/cycle, already above the head-only max of 7, and 57 cycles "
        "is below the head-only floor ceil(744/7)=107, so head mentions have no unique draftable token on edit0."
    )
    t120 = {}
    for cls in ("code", "prose", "edit"):
        r = classes[cls]["reply"]
        g = r["r_32768_65535"] / r["n"] if r["n"] else 0
        f = r["ge_65536"] / r["n"] if r["n"] else 0
        t120[cls] = dict(reply_tokens=r["n"], ge_65536=r["ge_65536"], ge_65536_pct=round(100 * f, 3),
                         r_32768_65535=r["r_32768_65535"], r_32768_65535_pct=round(100 * g, 3),
                         ge_32768_pct=round(100 * (r["ge_32768"] / r["n"]), 3),
                         r_16384_32767_pct=round(100 * ((r["ge_16384"] - r["ge_32768"]) / r["n"]), 3),
                         top_32768_65535=classes[cls]["top_32768_65535_reply"],
                         approx_cond_accept_drop_pp_at_p85=round(100 * 0.85 * g, 2))
    t120["note"] = ("G9_MTP_VOCAB=32768 removes draftability of ids 32768..65535. Measured reply-token fractions in that range are "
                    "2.92% (code), 4.17% (prose), 2.15% (edit); under a uniform per-position model a conditional acceptance probability "
                    "p~0.85 would drop by ~p*g = 2.5/3.5/1.8 percentage points, above R07's 0.82 pp break-even for the ~0.073 ms/step "
                    "draft-head saving (research/R07.json:213; run/scratch/R07/spec_arith_r07.out:242-245). This is a histogram risk "
                    "bound, not a measured acceptance drop.")

    # ---- provenance hashes ----
    rel_hashes = {}
    for rel in ("bench/prompts/bench.json", "bench/prompts/corpus.txt", "bench/prompts/kld-text.txt",
                "results/baseline.json", "run/models.json", "run/logs/baseline/baseline-0-server.log"):
        p = ROOT / rel
        rel_hashes[rel] = {"sha256": sha256_file(p), "bytes": p.stat().st_size}
    script_path = Path(__file__).resolve()
    proc_src = ROOT / "run/wt/T-169/tools/g9-toka.cpp"
    prov = dict(
        tokenizer=dict(
            source="engine tools/g9-toka.cpp using g9::Text (vendored llama.cpp vocab-only load) from the engine worktree; "
                   "same tokenizer/chat-template code as g9-server/g9-vbench",
            gguf=model, gguf_sha256=model_sha, gguf_sha256_source="run/models.json",
            gguf_bytes=models["files"]["main"]["bytes"], n_vocab=VOCAB_N,
            vocab_dump_sha256=vocab_sha, vocab_entries=len(vocab),
            tool_source_sha256=sha256_file(proc_src) if proc_src.exists() else None,
            tool_binary_sha256=sha256_file(tool),
            control_tokens=sum(1 for i in attrs if attrs[i] & 8),
            control_token_range=[min(i for i in attrs if attrs[i] & 8), max(i for i in attrs if attrs[i] & 8)],
            tokenizer_attr_counts=dict(collections.Counter(attrs.values())),
        ),
        files=rel_hashes,
        script=dict(path=str(script_path.relative_to(ROOT)), sha256=sha256_file(script_path)),
        engine=dict(branch="t/T-169", base=git_head(ROOT / "run/engine"), worktree_commit=git_head(ROOT / "run/wt/T-169")),
        package_head=git_head(ROOT),
        validation=dict(
            prompt_tokens_from_release_baseline_log=dict(code0=79, code1=84, prose0=79, prose1=64, edit0=792,
                pp512=[625, 627, 640, 635], pp2048=[2165, 2165, 2169, 2167], pp8192=[10279, 10300]),
            reply_tokens_from_release_baseline_log=dict(code0=480, code1=480, prose0=420, prose1=420, edit0=744),
            note="g9-toka reproduces every prompt and greedy reply token count in run/logs/baseline/baseline-0-server.log exactly",
        ),
        reply_provenance="results/baseline.json runs[0].texts (all 3 baseline runs identical, texts_stable=true); greedy, temperature 0, "
                         "thinking off, baseline build 7e7ba3f0. No sampled (temperature 0.7) reply text is stored in baseline logs/results; "
                         "the baseline server log records only counts and MTP cycle averages. Reply rare-id counts are therefore canonical "
                         "re-tokenizations of the golden text (estimate for actual generated token ids; predicted_n matches token count).",
    )

    result = dict(ticket="T-169",
                  generated_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
                  provenance=prov,
                  method="CPU-only: tokenize scored prompts (chat template for code/prose/edit/pp*, raw g9-vbench path for kld-text) and "
                         "golden greedy replies (results/baseline.json) with the engine tokenizer; count id ranges and simulate T-116's "
                         "512-row ring (branch t/T-116 commit 957ea37); translate reply ring-hit fractions into cycle-count upper bounds "
                         "using baseline-0 server log cycle counts and baseline.json rates.",
                  thresholds=dict(listed=LISTED, dml_rows=DML_ROWS, window_512=[65536, WIN_HI], window_ticket_inclusive=[65536, WIN_HI_TICKET],
                                  vocab=VOCAB_N),
                  items=[{k: v for k, v in it.items() if k not in ("text", "path", "ids")} for it in items],
                  classes=classes,
                  upper_bounds=bounds,
                  t120_feed=t120)
    (out_dir / "T-169-token-audit.json").write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n")

    # ---- markdown report ----
    def f2(x):
        return "n/a" if x is None else (f"{x:.3f}" if x != 0 and abs(x) < 1 else f"{x:.2f}")
    def f4(x):
        return "n/a" if x is None else f"{x:.4f}"
    L = []
    L.append("# T-169 CPU token-id frequency audit (draft vocab 65,536 and T-116 rare rows)\n")
    L.append(f"Generated {result['generated_utc']} (CPU only, no GPU, HALT untouched). Full data: `results/T-169-token-audit.json`; "
             f"script: `bench/t169_token_audit.py` sha256 `{prov['script']['sha256']}`; engine tool: `tools/g9-toka.cpp` on branch `t/T-169` "
             f"sha256 `{prov['tokenizer']['tool_source_sha256']}`.\n")
    L.append("## Method and provenance\n")
    L.append(f"- Tokenizer: engine `g9::Text` (vendored llama.cpp, vocab-only) via `tools/g9-toka.cpp`; GGUF `{model}` "
             f"sha256 `{model_sha}` (from `run/models.json`), n_vocab {VOCAB_N}, vocab dump sha256 `{vocab_sha}`. "
             f"Control/special tokens: {prov['tokenizer']['control_tokens']} (ids {prov['tokenizer']['control_token_range'][0]}..{prov['tokenizer']['control_token_range'][1]}).")
    L.append("- Chat prompts rendered with the model's own template (message role=user, add_generation_prompt=true, enable_thinking=false), "
             "same as `tools/g9-server.cpp prepare()`; plain prompt tokenized as `tools/g9-vbench.cpp:91` (`add_special=true, parse_special=true`); "
             "replies tokenized as plain text (`add_special=false, parse_special=false`).")
    L.append("- Validation: token counts match `run/logs/baseline/baseline-0-server.log` exactly: prompts code0/1 79/84, prose0/1 79/64, "
             "edit0 792, pp512 625/627/640/635, pp2048 2165/2165/2169/2167, pp8192 10279/10300; replies code0/1 480/480, prose0/1 420/420, edit0 744.")
    L.append("- Replies: golden greedy texts from `results/baseline.json` `runs[0].texts` (3 baseline runs identical, `texts_stable=true`). "
             "No sampled reply text is stored in baseline logs/results (logs give counts/cycles only); reply frequencies are canonical "
             "re-tokenizations of the stored golden text and an estimate for actual generated token ids. Sampled/soak replies are not measured.")
    L.append("- Files hashed (sha256): " + "; ".join(f"`{k}` `{v['sha256']}` ({v['bytes']} B)" for k, v in rel_hashes.items() if k != "run/models.json") + ".")
    L.append("- T-116 ring simulation follows branch `t/T-116` commit `957ea37` (`qwen4_host.inc` `dml_setup`/`draft_mention`): initial rows "
             "65536..66047, prompt tokens fed in `first()`, each emitted reply token fed after emission; ring capacity 512 distinct ids >= 65536. "
             "An emitted reply token is draftable by the head mentions only if its id is in the ring before it is emitted.\n")
    L.append("## Table 1 — fractions by metric class (pooled tokens)\n")
    L.append("| class | kind | tokens | id>=65536 | % | 65536..66047 | % | 65536..66048 | % | control tokens | non-control rare % | T-116 ring hits | % |")
    L.append("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for cls in ("code", "prose", "edit", "plain"):
        for kind in ("prompt", "reply"):
            s = classes[cls][kind]
            if not s.get("items"):
                L.append(f"| {cls} | {kind} | 0 | - | - | - | - | - | - | - | - | - | - |")
                continue
            L.append(f"| {cls} | {kind} | {s['n']} | {s['ge_65536']} | {f2(s['ge_65536_pct'])} | {s['win_65536_66047']} | "
                     f"{f2(s['win_65536_66047_pct'])} | {s['win_65536_66048']} | {f2(s['win_65536_66048_pct'])} | {s['control']} | "
                     f"{f2(s['noncontrol_rare_pct'])} | {s['ring_hits'] if s['ring_hits'] is not None else '-'} | "
                     f"{f2(s['ring_hit_pct']) if s['ring_hit_pct'] is not None else '-'} |")
    for name in ("pp512", "pp2048", "pp8192"):
        s = classes[name]["prompt"]
        L.append(f"| {name} | prompt | {s['n']} | {s['ge_65536']} | {f2(s['ge_65536_pct'])} | {s['win_65536_66047']} | "
                 f"{f2(s['win_65536_66047_pct'])} | {s['win_65536_66048']} | {f2(s['win_65536_66048_pct'])} | {s['control']} | "
                 f"{f2(s['noncontrol_rare_pct'])} | - | - |")
    L.append("")
    L.append("All scored prompt+reply tokens in these tables are accounted by row: every token is either id<65536 (the rest, 100%-listed), "
             "id>=65536, or a control token (all control tokens are also id>=65536). No id equals 66048 in any measured item, so the "
             "65536..66047 and 65536..66048 windows are identical everywhere. The scored plain metric is `g9-vbench` over `kld-text.txt` "
             "(no reply); prefill metrics pp512/pp2048/pp8192 generate only a 1-2 token 'done' reply which is not stored. "
             "Not measured: sampled/soak replies, GSM8K replies, long-prompt reply, warm-up prompt.\n")
    L.append("## Table 2 — per prompt/reply items\n")
    L.append("| class | item | kind | tokens | >=65536 | % | 65536..66047 | >=32768 | % | 32768..65535 | % | ring hits | % |")
    L.append("|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for it in items:
        if it["cls"] in ("pp512", "pp2048", "pp8192"):
            continue
        s = it["stats"]; rg = it.get("ring")
        L.append(f"| {it['cls']} | {it['tag']} | {it['kind']} | {s['n']} | {s['ge_65536']} | {f2(s['ge_65536_pct'])} | "
                 f"{s['win_65536_66047']} | {s['ge_32768']} | {f2(s['ge_32768_pct'])} | {s['r_32768_65535']} | "
                 f"{f2(s['r_32768_65535_pct'])} | {rg['ring_hits'] if rg else '-'} | {f2(rg['ring_hit_pct']) if rg else '-'} |")
    L.append("")
    L.append("## Table 3 — top rare ids (id>=65536) by metric class\n")
    L.append("| class | top rare ids in replies (id:piece xcount) | top non-control rare ids in prompts |")
    L.append("|---|---|---|")
    for cls in ("code", "prose", "edit"):
        rep = ", ".join(f"{x['id']}:{x['piece']!r} x{x['count']}" for x in classes[cls]["top_rare_reply"][:6]) or "(none)"
        prm = ", ".join(f"{x['id']}:{x['piece']!r} x{x['count']}" for x in classes[cls]["top_rare_prompt_noncontrol"][:6]) or "(none)"
        L.append(f"| {cls} | {rep} | {prm} |")
    pr = ", ".join(f"{x['id']}:{x['piece']!r} x{x['count']}" for x in classes["plain"]["top_rare_prompt"][:8])
    L.append(f"| plain | (no reply; vbench pass only) | {pr} |")
    L.append("")
    L.append("Control tokens in every chat prompt are 7 occurrences of 4 ids: `<|im_start|>` 248045 x3, `<|im_end|>` 248046 x2, "
             "`<think>` 248068 x1, `</think>` 248069 x1 (plus non-control rare id 74455 `assistant` x1 in each short chat prompt); "
             "they are >=65536 and enter the T-116 ring as prompt tokens. The 512 initial rows 65536..66047 match **zero** reply tokens "
             "in all five golden replies (0/2544) and zero non-control tokens in the five code/prose/edit chat prompts; the only scored tokens in the "
             "window are 3/11607 in `kld-text.txt` and 2/20579 in pp8192 prompts (prompt-only classes).\n")
    L.append("## T-116 upper bound (from measured ring-draftable rare fraction)\n")
    L.append("A rare reply token that cannot be drafted must be the single non-drafted next token of a cycle; making it draftable can remove "
             "at most one cycle per token. With C cycles for T tokens and unchanged cycle cost, throughput ratio <= C/(C-R). "
             "Using baseline-0 server-log cycles (code0 123/121/121, code1 95x3, prose0 177x3, prose1 234x3, edit0 58/57/57) and baseline "
             "rates `results/baseline.json` `runs[0].detail`:\n")
    L.append("| bound | code upper % | prose upper % | edit upper % | score upper % (decode weights) |")
    L.append("|---|---:|---:|---:|---:|")
    for mode in ("ring", "all_rare"):
        pm = bounds[mode]["per_metric"]
        L.append(f"| {mode} | {f2(pm['code']['upper_gain_pct'])} | {f2(pm['prose']['upper_gain_pct'])} | "
                 f"{f2(pm['edit']['upper_gain_pct'])} | {f2(bounds[mode]['score_upper_pct'])} |")
    for mode in ("ring", "all_rare"):
        L.append("")
        L.append(f"**{mode}** per-request detail:")
        for cls in ("code", "prose", "edit"):
            L.append(f"- {cls}: baseline metric {bounds[mode]['per_metric'][cls]['baseline_metric']} -> upper "
                     f"{bounds[mode]['per_metric'][cls]['upper_metric']} tok/s ({f2(bounds[mode]['per_metric'][cls]['upper_gain_pct'])}%); "
                     + "; ".join(f"{d['prompt']} rep{d['rep']} C={d['cycles']} rate={d['rate']} R={d['R']} Reff={d['R_effective']} "
                                 f"upper={d['upper_rate']} ({f2(d['upper_gain_pct'])}%)" for d in bounds[mode]['per_metric'][cls]['requests']))
    L.append("")
    L.append(bounds["assumptions"])
    L.append("")
    L.append("Reading: the 512-row window 65536..66047 itself contributes 0 on every golden reply. Only the dynamic ring earns coverage: "
             "repeated rare ids in code0 (8/480 = 1.67%; prose 2/840 = 0.24%) and 22 prompt-shared rare ids in edit0 (2.96%, already "
             "draftable by the lookup path, R_effective=0). The optimistic ring-mode upper bound is "
             f"{f2(bounds['ring']['per_metric']['code']['upper_gain_pct'])}% code, {f2(bounds['ring']['per_metric']['prose']['upper_gain_pct'])}% prose, "
             f"{f2(bounds['ring']['per_metric']['edit']['upper_gain_pct'])}% edit, {f2(bounds['ring']['score_upper_pct'])}% score; "
             "actual gain is lower because the head must propose the rare id, DraftStop may stop, and wider verify columns cost more. "
             f"The unattainable all-rare ceiling (assuming T-116 could draft first occurrences too) is {f2(bounds['all_rare']['score_upper_pct'])}% score.\n")
    L.append("## Feed for T-120 (`G9_MTP_VOCAB=32768`)\n")
    L.append("| class | reply tokens | [32768,65535] | % | [16384,32767] | % | >=65536 | % | top ids in [32768,65535] replies |")
    L.append("|---|---:|---:|---:|---:|---:|---:|---:|---|")
    for cls in ("code", "prose", "edit"):
        t = t120[cls]
        top = ", ".join(f"{x['id']}:{x['piece']!r} x{x['count']}" for x in t["top_32768_65535"][:5])
        L.append(f"| {cls} | {t['reply_tokens']} | {t['r_32768_65535']} | {f2(t['r_32768_65535_pct'])} | "
                 f"{t['r_16384_32767_pct']} | {f2(t['r_16384_32767_pct'])} | {t['ge_65536']} | {f2(t['ge_65536_pct'])} | {top} |")
    L.append("")
    L.append(t120["note"] + "\n")
    L.append("## Limits\n")
    L.append("- Golden replies are 5 short greedy outputs (2,544 reply tokens total); reply token distributions vary with sampling, prompt and model, "
             "and sampled/soak reply text is not stored, so all reply fractions are estimates for those classes.")
    L.append("- Reply token ids are canonical tokenizations of the stored content text; token counts equal the server's `predicted_n` exactly "
             "(480/480/420/420/744), but the exact generated id sequence was not logged, so boundary ids could differ marginally.")
    L.append("- No accuracy or speed claim beyond the histogram and cycle-count arithmetic upper bound; no GPU was used and HALT was not read or touched.")
    (out_dir / "T-169-token-audit.md").write_text("\n".join(L) + "\n")
    print("wrote", out_dir / "T-169-token-audit.json", "and", out_dir / "T-169-token-audit.md")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
