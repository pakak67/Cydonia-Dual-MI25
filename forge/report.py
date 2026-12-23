"""Everything people and agents read about the campaign: tables, status, ledger, the final report."""
from __future__ import annotations

import re
from pathlib import Path

from . import util
from .bench import WEIGHTS
from .util import now, read_json

NAMES = {"plain": "decode, no drafts", "code": "decode, code", "prose": "decode, prose", "edit": "decode, file edit", "pp512": "prefill, 0.5K prompt", "pp2048": "prefill, 2K prompt", "pp8192": "prefill, 8K prompt"}


def _f(x) -> str:
    return "" if x is None else (f"{x:,.0f}" if abs(x) >= 1000 else f"{x:.1f}")


def ceiling(camp) -> dict:
    d = read_json(camp.cfg.root / "results" / "ceilings.json", {}) or {}
    return {"plain": d.get("decode_plain_toks"), "code": d.get("decode_mtp90_toks"), "prose": d.get("decode_mtp78_toks"), "pp2048": d.get("prefill_toks"), "pp8192": d.get("prefill_toks")}


def metrics_table(camp, cols: dict | None = None) -> str:
    M = camp.state.d["metrics"]
    cols = cols or {"baseline": M.get("baseline"), "trunk now": M.get("trunk")}
    ceil = ceiling(camp)
    L = ["| tok/s | " + " | ".join(cols) + " | ceiling | of ceiling |", "|---|" + "---:|" * (len(cols) + 2)]
    for k in WEIGHTS:
        last = list(cols.values())[-1] or {}
        c = ceil.get(k)
        L.append(f"| {NAMES[k]} | " + " | ".join(_f((v or {}).get(k)) for v in cols.values()) + f" | {_f(c)} | {f'{100 * last[k] / c:.0f} %' if c and last.get(k) else ''} |")
    w = (M.get("trunk") or {}).get("widths_ms")
    if w:
        L += ["", "Milliseconds a pass by columns (trunk): " + ", ".join(f"{k}: {v}" for k, v in w.items())]
    k = M.get("trunk_kld")
    if k:
        L.append(f"KLD against llama.cpp: decode {k['decode']['kld']:.5f} (top-1 {k['decode']['top1']:.2f} %), prefill {k['prefill']['kld']:.5f} (top-1 {k['prefill']['top1']:.2f} %). GSM8K baseline {M['baseline_gsm8k']['acc_pct']} %.")
    return "\n".join(L)


def baseline_md(camp) -> str:
    M, c = camp.state.d["metrics"], camp.cfg
    cards = "\n".join("- " + ", ".join(f"{k} {v}" for k, v in x.as_dict().items()) for x in camp.gpu.cards)
    return (f"# Baseline on this rig\n\nThe unmodified fork (`{M['baseline_commit'][:12]}`), measured {util.iso()}, median of three rounds.\n\n{metrics_table(camp, {'baseline': M['baseline']})}\n\n"
            f"Passes of 1 to 24 columns equal one token at a time: {'yes' if M['baseline_widths'][0] else 'NO'} ({M['baseline_widths'][1]}).\n"
            f"Greedy replies repeat over three starts: {'yes' if M.get('texts_stable', True) else 'NO, so the gate does not compare texts'}. KLD repeats: {'yes' if M.get('kld_stable', True) else 'NO, so exact tickets get the small-step limit instead of equality'}.\n\n## Cards\n\n{cards}\n\n"
            f"Launch configuration: `run/engine/hg9/config.json`. Power cap: at most {c.POWER_CAP_W} W a card, never raised by the campaign.\n")


def ledger_md(camp) -> str:
    s = camp.state.d
    L = ["# Ledger", "", "Accepted changes in order. The score is the weighted geometric mean over decode (60 %) and prefill (40 %), measured against the trunk of that moment.", "",
         "| tag | ticket | score | " + " | ".join(WEIGHTS) + " |", "|---|---|---:|" + "---:|" * len(WEIGHTS)]
    for a in s["accepted"]:
        L.append(f"| `{a['tag']}` | {a['title']} | {a['score_pct']:+.2f} % | " + " | ".join(f"{a['by'][k]:+.1f}" for k in WEIGHTS) + " |")
    rej = [t for t in s["tickets"].values() if t["status"] in ("rejected", "failed")]
    L += ["", "# Not accepted", "", "| ticket | status | why |", "|---|---|---|"]
    for t in sorted(rej, key=lambda t: t.get("closed", 0)):
        L.append(f"| {t['id']} {t['title']} | {t['status']} | {t.get('why_closed', '')[:220]} |".replace("\n", " "))
    return "\n".join(L) + "\n"


def review_md(d: dict, rnd: int) -> str:
    L = [f"# {d['reviewer']} review, round {rnd}", "", d["verdict"], "", "## Findings", ""]
    for f in d["findings"]:
        L.append(f"- **{f['severity']}**, {f['where']}: {f['problem']} Fix: {f['fix']} (Evidence: {f['evidence']})")
    L += ["", "## Votes", "", "| ticket | priority | gain % | confidence | note |", "|---|---:|---:|---:|---|"]
    for v in d["ticket_votes"]:
        L.append(f"| {v['id']} | {v['priority']} | {v['gain_pct']} | {v['confidence']} | {v['note']} |".replace("\n", " "))
    for t in d.get("new_tickets", []):
        L += ["", f"### New: {t['title']}", "", t["why"], "", t["how"]]
    return "\n".join(L) + "\n"


def adjudication_md(d: dict) -> str:
    L = ["# Adjudication", "", d["summary"], "", "## Decisions", ""]
    for i, x in enumerate(d["decisions"], 1):
        L += [f"### {i}. {x['title']}", "", x["decision"], "", f"Because: {x['because']}", ""] + ([f"Overrules: {x['overrules']}", ""] if x["overrules"].strip() else [])
    L += ["## Backlog order", "", "| ticket | priority | note |", "|---|---:|---|"]
    for b in sorted(d["backlog"], key=lambda b: -b["priority"]):
        L.append(f"| {b['id']} | {b['priority'] if b.get('keep', True) else 'dropped'} | {b.get('note', '')} |".replace("\n", " "))
    return "\n".join(L) + "\n"


def research_fallback(reports: dict, ver: dict) -> str:
    L = ["# Research", "", "Assembled by the controller from the scout reports (the synthesis agent did not deliver).", ""]
    for k, v in reports.items():
        L += [f"## {k}", "", v["summary"], ""]
        for i, f in enumerate(v["findings"]):
            x = ver.get(f"{k}#{i}")
            if x and x["verdict"] == "wrong":
                continue
            L.append(f"- {f['claim']} ({f['kind']}, confidence {f['confidence']}" + (f", check: {x['verdict']}" if x else "") + f"). Evidence: {'; '.join(f['evidence'][:3])}")
        L.append("")
    return "\n".join(L)


REQUIRED = {   # what each document must still contain, so a rewrite cannot lose a contract the controller relies on
    "build-plan.md": ["Milestone", "Ticket"], "spec.md": ["Gate", "Ceiling", "KLD"], "directive.md": ["Limits the controller owns", "Never"], "decisions.md": ["D-01", "Because"],
    "agents.md": ["hg9 build", "hg9 quick"], "workflow.md": ["Research", "Review", "Build", "Release"], "orchestrator.md": ["new_tickets", "stop"], "kickoff.md": ["./kickoff.sh", "status"]}


def lint_docs(d: Path, docs: list[str]) -> list[dict]:
    out = []
    for f in docs:
        p = d / f
        if not p.exists() or p.stat().st_size < 1500:
            out.append({"file": f, "problem": "missing or nearly empty", "fix": "write it", "fatal": True})
            continue
        t = p.read_text(encoding="utf-8", errors="replace")
        for w in REQUIRED[f]:
            if w.lower() not in t.lower():
                out.append({"file": f, "problem": f"the text \"{w}\" is gone", "fix": f"keep the section that holds \"{w}\"", "fatal": True})
        if re.search(r"^(<<<<<<<|=======|>>>>>>>)", t, re.M):
            out.append({"file": f, "problem": "conflict markers", "fix": "remove them", "fatal": True})
        for m in re.findall(r"`((?:docs|roles|workflow|forge|bench|sources|research|reviews|results|systemd|tests)/[A-Za-z0-9_./-]+)`", t):
            if not (d.parent / m).exists() and not m.startswith(("results/", "research/", "reviews/", "docs/env.md", "docs/dev/", "docs/design/")):
                out.append({"file": f, "problem": f"it names {m}, which does not exist", "fix": "correct the path"})
    return out


# ---- status ----------------------------------------------------------------------------------------------------------
def status_text(camp_or_state, cfg, live: dict | None = None) -> str:
    s = camp_or_state
    M = s["metrics"]
    L = [f"CYDONIA campaign, {util.iso()}", ""]
    L.append("phases     " + "  ".join(f"{k}:{v['status']}" for k, v in s["phases"].items()))
    hl = (s["deadline"] - now()) / 3600
    L.append(f"deadline   {util.iso(s['deadline'])} ({hl:.1f} h left)")
    u = s["usage"].get("total", {})
    if u:
        L.append(f"agents     {u['runs']} runs, {u['cached'] / 1e6:.1f}M cached + {u['input'] / 1e6:.1f}M input + {u['output'] / 1e6:.2f}M output tokens, about ${u['usd']:.2f}")
    n: dict[str, int] = {}
    for t in s["tickets"].values():
        n[t["status"]] = n.get(t["status"], 0) + 1
    L.append("tickets    " + ", ".join(f"{v} {k}" for k, v in sorted(n.items())))
    lease = read_json(cfg.run / "gpu.lease.json")
    L.append(f"GPUs       {lease['label']} ({(now() - lease['since']) / 60:.0f} min)" if lease else "GPUs       free")
    for k in ("api_down", "gpu_dead", "gpu_halt", "no_agents"):
        if s["flags"].get(k):
            L.append(f"WARNING    {k}: {s['flags'][k]}")
    if (cfg.run / "HOLD").exists():
        L.append("WARNING    thermal hold: " + (cfg.run / "HOLD").read_text()[:200])
    if (cfg.run / "PAUSE").exists():
        L.append("PAUSED     ./hg9 resume goes on")
    if M.get("trunk"):
        L += ["", f"{'tok/s':<24}{'baseline':>10}{'trunk':>10}{'change':>9}"]
        for k in WEIGHTS:
            a, b = M["baseline"][k], M["trunk"][k]
            L.append(f"{NAMES[k]:<24}{_f(a):>10}{_f(b):>10}{100 * (b / a - 1):>+8.1f}%")
    if s["accepted"]:
        L += ["", "accepted   " + "; ".join(f"{a['id']} {a['score_pct']:+.1f}%" for a in s["accepted"][-8:])]
    if live:
        L += ["", "running"] + [f"  {k:<28}{(now() - v['since']) / 60:>5.0f} min  {v.get('step', '')}" for k, v in sorted(live.items(), key=lambda x: x[1]["since"])]
    if s.get("release"):
        L += ["", f"release    {s['release']['tag']} as {s['release'].get('version', 'v1')}: {s['release'].get('served', '')}. Read REPORT.md"]
    return "\n".join(L) + "\n"


_last = [0.0]


def write_status(camp) -> None:
    if now() - _last[0] < 4:
        return
    _last[0] = now()
    with camp.state.lock:
        util.atomic_write(camp.cfg.run / "STATUS.txt", status_text(camp.state.d, camp.cfg, dict(camp.runner.live) if camp.runner else None))


# ---- the end ---------------------------------------------------------------------------------------------------------
def report_md(camp) -> str:
    s, c = camp.state.d, camp.cfg
    r = s["release"]
    ceil = ceiling(camp)
    served = r.get("served", "")
    L = ["# CYDONIA: result", "", *(["**This was a simulation: the machine, the engine and the model were pretend. No number below means anything.**", ""] if c.sim else []), f"Released {util.iso()} as {r['version']}: `{r['tag']}`, engine commit `{r['commit'][:12]}`. {served[:1].upper() + served[1:]}.", "",
         "| tok/s | unmodified fork | this release | change | ceiling | of ceiling |", "|---|---:|---:|---:|---:|---:|"]
    for k in WEIGHTS:
        a, b, q = r["base"][k], r["final"][k], ceil.get(k)
        L.append(f"| {NAMES[k]} | {_f(a)} | {_f(b)} | {100 * (b / a - 1):+.1f} % | {_f(q)} | {f'{100 * b / q:.0f} %' if q else ''} |")
    L += ["", "Both columns were measured in one sitting, interleaved, on this rig. The ceiling is every byte at the measured HBM rate with no latency, launches or exchanges: no engine reaches it.", "",
          "## Checks of the released binaries", "", "| check | result | detail |", "|---|---|---|"]
    L += [f"| {n} | {'pass' if ok else 'FAIL'} | {w} |".replace("\n", " ") for n, ok, w in r["checks"]]
    L += ["", "## What changed", ""]
    L += [f"- {a['title']} ({a['id']}): {a['score_pct']:+.2f} %" for a in s["accepted"]] or ["- Nothing beat the fork under these gates. The release is the fork, gated and configured for this rig."]
    u = s["usage"].get("total", {"runs": 0, "usd": 0})
    n: dict[str, int] = {}
    for t in s["tickets"].values():
        n[t["status"]] = n.get(t["status"], 0) + 1
    L += ["", "## The campaign", "", f"- {(now() - s['created']) / 3600:.1f} hours, {u['runs']} agent runs, about ${u['usd']:.2f} of DeepSeek Flash at list price.",
          "- Tickets: " + ", ".join(f"{v} {k}" for k, v in sorted(n.items())) + ". Every one with its measurement: `results/LEDGER.md`, `results/tickets/`.",
          f"- Thermal trips: {s['counters'].get('thermal_trips', 0)}. Reboots: {s['counters'].get('reboots', 0)}. Power cap in force: " + ", ".join(f"{x.bdf} {x.cap()[0]} W" for x in camp.gpu.cards) + ".",
          "", "## Use", "", "```bash", f"curl http://127.0.0.1:{r['port']}/v1/chat/completions -H 'content-type: application/json' -d '{{\"model\":\"qwen4-35b-a3b\",\"messages\":[{{\"role\":\"user\",\"content\":\"hello\"}}]}}'",
          "systemctl status cydonia          # the server", "journalctl -u cydonia -f          # its log", "./hg9 rollback green/0000-baseline  # serve an older green state", "sudo hg9-root uninstall             # remove the campaign's root helper and unit", "```", ""]
    st = read_json(c.run / "stopped.json", [])
    if st:
        L += ["## Stopped at the start", "", "These held the GPUs and were stopped; start them again yourself if you still want them:", ""] + [f"- {x.get('kind')} {x.get('name', '')}: `{x['cmd'][:160]}`" for x in st[:12]] + [""]
    return "\n".join(L) + "\n"


def failure_md(camp) -> str:
    ev = util.tail(camp.state.events, 40)
    return (f"# CYDONIA: no working baseline\n\n{util.iso()}. The unmodified engine could not be brought up on this rig, so nothing was built on it.\n\n**Last error.** {camp.last_error[:1500]}\n\n"
            f"The repair agents' reports are in `run/agents/*heal*/result.json`, the logs in `run/logs/`. After fixing the cause, `./hg9 start` goes on from here.\n\n```\n{ev[-5000:]}\n```\n")
