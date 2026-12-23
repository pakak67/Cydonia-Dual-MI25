"""Measurements and gates. Every number that decides something is made here, by the controller, under the GPU lease."""
from __future__ import annotations

import functools
import json
import math
import re
import statistics as st
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import util
from .engine import Arm
from .util import STOP, Stopped, log, now, read_json

# the score: a weighted geometric mean of throughput ratios; decode 60 %, prefill 40 %
WEIGHTS = {"plain": 0.20, "code": 0.20, "prose": 0.15, "edit": 0.05, "pp512": 0.05, "pp2048": 0.20, "pp8192": 0.15}
WIDTHS = (1, 2, 3, 5, 8, 12)
CHECK_WIDTHS = "1,2,3,4,5,6,8,12,16,24"


class GpuAborted(RuntimeError):
    """The watchdog killed the job (temperature): run it again after the cool-down."""


class BenchError(RuntimeError):
    """The engine did not start, crashed or answered nonsense."""


def steady(fn):
    """Runs a measurement again, after the cool-down, when the thermal watchdog killed it. fn(cfg, gpu, ...)."""
    @functools.wraps(fn)
    def w(cfg, gpu, *a, **k):
        for _ in range(3):
            try:
                return fn(cfg, gpu, *a, **k)
            except GpuAborted as e:
                log(f"{fn.__name__}: {e}; cooling down and measuring again")
                t0 = now()
                while gpu.hold.exists() and now() - t0 < 2400:
                    util.sleep(1 if cfg.sim else 3)
                gpu.abort.clear()
        raise BenchError(f"{fn.__name__}: three thermal aborts in a row ({gpu.trip_reason})")
    return w


def model_path(cfg, role: str) -> str:
    f = (read_json(cfg.run / "models.json", {}) or {}).get("files", {}).get(role)
    if f:
        return f["path"]
    raise BenchError(f"no model file registered as {role!r}")


def env_of(arm: Arm, extra: dict | None = None) -> dict:
    return {**{k: str(v) for k, v in arm.config.get("env", {}).items()}, **(extra or {})}


def server_cmd(cfg, arm: Arm, port: int, host: str = "127.0.0.1", ctx: int | None = None) -> str:
    c = arm.config
    # g9-server takes MODEL.gguf as argv[1]; every option follows it.
    a = [f"{arm.bin}/g9-server", model_path(cfg, c.get("model", "main")),
         "--host", host, "--port", str(port), "--alias", "hg9", "--ctx", str(ctx or c.get("ctx") or cfg.SERVE_CTX)]
    a += [str(x) for x in c.get("args", [])]
    if c.get("mtp"):
        a += ["--mtp-file", model_path(cfg, c["mtp"])]
    import shlex
    return "exec " + " ".join(shlex.quote(x) for x in a)


class Server:
    """A benchmark server: `with Server(...) as s: s.chat(...)`."""

    def __init__(self, cfg, gpu, arm: Arm, label: str, log_path: Path, port: int | None = None, env: dict | None = None, ctx: int | None = None, start_s: float = 900):
        self.cfg, self.gpu, self.arm, self.label, self.log_path = cfg, gpu, arm, label, log_path
        self.port, self.extra, self.ctx, self.start_s = port or cfg.BENCH_PORT, env, ctx, start_s
        self.load_s = 0.0

    def __enter__(self):
        t0 = now()
        self.p, self.stop = self.gpu.spawn(server_cmd(self.cfg, self.arm, self.port, ctx=self.ctx), self.label, env_of(self.arm, self.extra), self.log_path,
                                           cpus=self.arm.config.get("cpus") or None)
        while True:
            if STOP.is_set():
                self.stop()
                raise Stopped()
            if self.gpu.abort.is_set():
                self.stop()
                raise GpuAborted(self.gpu.trip_reason)
            if self.p.poll() is not None:
                self.stop()
                raise BenchError(f"the server exited with {self.p.returncode} while loading:\n" + util.tail(self.log_path, 25))
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/health", timeout=3) as r:
                    if r.status == 200:
                        break
            except (OSError, urllib.error.URLError):
                pass
            if now() - t0 > self.start_s:
                self.stop()
                raise BenchError(f"the server was not ready after {self.start_s:.0f} s:\n" + util.tail(self.log_path, 25))
            time.sleep(0.5)
        self.load_s = now() - t0
        return self

    def __exit__(self, *exc):
        self.stop()
        return False

    def chat(self, messages, max_tokens: int, timeout: float = 600, **kw) -> dict:
        body = {"model": "hg9", "messages": messages, "max_tokens": max_tokens, "temperature": 0, "stream": False,
                "chat_template_kwargs": {"enable_thinking": False}, **kw}
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/v1/chat/completions", json.dumps(body).encode(), {"content-type": "application/json"})
        t0 = now()
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                d = json.loads(r.read())
        except (OSError, ValueError) as e:
            if self.gpu.abort.is_set():
                raise GpuAborted(self.gpu.trip_reason) from e
            detail = e.read().decode("utf-8", "replace")[:500] if isinstance(e, urllib.error.HTTPError) else ""
            raise BenchError(f"request failed: {e} {detail}\n" + util.tail(self.log_path, 15)) from e
        t = d.get("timings") or {}
        m = d["choices"][0]["message"]
        return {"text": m.get("content") or "", "finish": d["choices"][0].get("finish_reason"), "wall_s": now() - t0, "prompt_n": t.get("prompt_n", 0),
                "prompt_ms": t.get("prompt_ms", 0.0), "predicted_n": t.get("predicted_n", 0), "predicted_ms": t.get("predicted_ms", 0.0),
                "accepted": t.get("draft_accepted_per_cycle")}


def prompts(cfg) -> dict:
    return read_json(cfg.root / "bench" / "prompts" / "bench.json")


def vbench(cfg, gpu, arm: Arm, label: str, reps: int = 24, widths=WIDTHS, log_path: Path | None = None) -> dict[int, float]:
    r = gpu.run(f"{arm.bin}/g9-vbench {model_path(cfg, arm.config.get('model', 'main'))} -f {cfg.root}/bench/prompts/kld-text.txt --ctx 4096 --reps {reps} "
                f"--widths {','.join(map(str, widths))}", f"vbench-{label}", 900, env=env_of(arm), log_path=log_path, cpus=arm.config.get("cpus") or None)
    if gpu.abort.is_set():
        raise GpuAborted(gpu.trip_reason)
    out = {int(w): float(ms) for w, ms in re.findall(r"^width (\d+): ([\d.]+) ms a pass", r.out, re.M)}
    if not r.ok or set(out) != set(widths):
        raise BenchError(f"g9-vbench (rc {r.rc}): {r.out[-1500:]}")
    return out


@steady
def measure(cfg, gpu, arm: Arm, label: str, logs: Path) -> dict:
    """One arm: pass times by width, then a real server with fixed prompts. About two minutes. The lease must be held."""
    gpu.wait_cool()
    gpu.maxima.clear()
    P = prompts(cfg)
    w = vbench(cfg, gpu, arm, label, log_path=logs / f"{label}-vbench.log")
    m: dict = {"plain": 1000.0 / w[1], "widths_ms": w, "texts": {}, "detail": {}}
    corpus = (cfg.root / "bench" / "prompts" / "corpus.txt").read_text(encoding="utf-8")
    with Server(cfg, gpu, arm, f"bench-{label}", logs / f"{label}-server.log") as s:
        m["load_s"] = round(s.load_s, 1)
        s.chat([{"role": "user", "content": "Say hello."}], 16)
        for kind in ("code", "prose", "edit"):
            rates = []
            for i, p in enumerate(P[kind]):
                for rep in range(P["reps"]):
                    a = s.chat(p["messages"], p["max_tokens"])
                    if a["predicted_n"] < 24 or not a["predicted_ms"]:
                        raise BenchError(f"{kind} prompt {i}: only {a['predicted_n']} tokens ({a['finish']}): {a['text'][:200]!r}")
                    rates.append(1000.0 * a["predicted_n"] / a["predicted_ms"])
                    if rep == 0:
                        m["texts"][f"{kind}{i}"] = a["text"]
            m[kind] = st.median(rates)
            m["detail"][kind] = [round(x, 1) for x in rates]
        for name, chars, reps in (("pp512", P["chars"]["pp512"], 4), ("pp2048", P["chars"]["pp2048"], 4), ("pp8192", P["chars"]["pp8192"], 2)):
            rates, n = [], 0
            for rep in range(reps):
                a = s.chat([{"role": "user", "content": f"[{label}-{name}-{rep}] Reply with the word done.\n\n" + corpus[rep * 64:rep * 64 + chars]}], 2)
                n = a["prompt_n"]
                rates.append(1000.0 * n / max(a["prompt_ms"], 1e-3))
            m[name] = st.median(rates)
            m["detail"][name] = {"tokens": n, "rates": [round(x) for x in rates]}
    m["temps_max"] = {k: round(v) for k, v in gpu.maxima.items()}
    m["time"] = util.iso()
    return m


def score(base: dict, cand: dict) -> tuple[float, dict]:
    """(log score, log ratio by metric)."""
    r = {k: math.log(cand[k] / base[k]) for k in WEIGHTS}
    return sum(WEIGHTS[k] * r[k] for k in WEIGHTS), r


def ab(cfg, gpu, a: Arm, b: Arm, label: str, logs: Path, max_rounds: int = 2, prepare=None) -> dict:
    """Trunk (A) against candidate (B), interleaved A B B A so that drift hits both alike. Stops early when B is clearly worse;
    a result near the line gets a second round. prepare(arm) puts the host into the arm's state before each run."""
    pairs, runs = [], []
    gain, regress = math.log(1 + cfg.ACCEPT_GAIN), math.log(1 + cfg.ACCEPT_REGRESS)
    cut = False

    def one(arm: Arm, name: str) -> dict:
        if prepare:
            prepare(arm)
        m = measure(cfg, gpu, arm, name, logs)
        runs.append({"arm": arm.name, "run": name, **{q: m[q] for q in WEIGHTS}, "widths_ms": m["widths_ms"], "temps_max": m["temps_max"], "detail": m["detail"]})
        return m
    for rnd in range(max_rounds):
        a1, b1 = one(a, f"{label}-r{rnd}-a1"), one(b, f"{label}-r{rnd}-b1")
        pairs.append(score(a1, b1))
        texts = (a1["texts"], b1["texts"])
        if rnd == 0 and (pairs[0][0] < -0.012 or min(pairs[0][1].values()) < -0.06):
            cut = True
            break
        b2, a2 = one(b, f"{label}-r{rnd}-b2"), one(a, f"{label}-r{rnd}-a2")
        pairs.append(score(a2, b2))
        s = [p[0] for p in pairs]
        if st.mean(s) >= 2 * gain or st.mean(s) < 0:
            break
    s = [p[0] for p in pairs]
    by = {k: st.mean([p[1][k] for p in pairs]) for k in WEIGHTS}
    se = st.stdev(s) / math.sqrt(len(s)) if len(s) > 1 else abs(s[0])
    mean = st.mean(s)
    worst = min(by, key=by.get)
    allow = regress if mean < 0.05 else 3 * regress      # a big win may cost a little somewhere
    ok = not cut and mean >= gain and mean - se > 0 and by[worst] >= -allow
    why = ("early stop: clearly slower" if cut else "faster" if ok else
           f"score {100 * (math.exp(mean) - 1):+.2f} % is under the +{100 * cfg.ACCEPT_GAIN:.1f} % line" if mean < gain else
           "the rounds disagree" if mean - se <= 0 else f"{worst} loses {-100 * (math.exp(by[worst]) - 1):.1f} %")
    same = {k: texts[0][k] == texts[1].get(k) for k in texts[0]}
    return {"accept": ok, "why": why, "score_pct": round(100 * (math.exp(mean) - 1), 3), "se_pct": round(100 * se, 3), "rounds": len(pairs),
            "by_metric_pct": {k: round(100 * (math.exp(v) - 1), 2) for k, v in by.items()}, "texts_equal": all(same.values()), "texts": same, "runs": runs}


# ---- correctness -----------------------------------------------------------------------------------------------------
def gate_api(cfg, gpu, arm: Arm, logs: Path) -> tuple[bool, str]:
    r = gpu.run(f"{arm.bin}/g9-api-test", f"api-{arm.name}", 300, gpu=False, log_path=logs / "api-test.log")
    m = re.search(r"(PASS|FAIL): (\d+) checks, (\d+) failed", r.out)
    return bool(r.ok and m and m.group(1) == "PASS"), m.group(0) if m else r.out[-400:]


@steady
def gate_widths(cfg, gpu, arm: Arm, logs: Path, widths: str = CHECK_WIDTHS) -> tuple[bool, str]:
    """Passes of every width give the logits of one token at a time, bit for bit."""
    r = gpu.run(f"{arm.bin}/g9-vbench {model_path(cfg, arm.config.get('model', 'main'))} -f {cfg.root}/bench/prompts/kld-text.txt --ctx 4096 --check --reps 1 --widths {widths}",
                f"check-{arm.name}", 900, env=env_of(arm), log_path=logs / "check-widths.log")
    if gpu.abort.is_set():
        raise GpuAborted(gpu.trip_reason)
    got = re.findall(r"check width (\d+): (\d+) of (\d+) columns differ -> (PASS|FAIL)", r.out)
    bad = [f"width {w}: {b} of {n} columns differ" for w, b, n, v in got if v != "PASS"]
    if len(got) != len(widths.split(",")):
        return False, f"g9-vbench --check (rc {r.rc}) covered {len(got)} widths: {r.out[-600:]}"
    return not bad, "; ".join(bad) or f"{len(got)} widths, 0 columns differ"


@steady
def kld(cfg, gpu, arm: Arm, logs: Path) -> dict:
    base = cfg.run / "kld" / f"Qwen4-35B-A3B-UD-Q4_K_XL-{cfg.KLD_CHUNKS}.kldbase"
    out = {}
    for mode, flag in (("decode", ""), ("prefill", "--prefill")):
        r = gpu.run(f"{arm.bin}/g9-kld {model_path(cfg, arm.config.get('model', 'main'))} {base} --chunks {cfg.KLD_CHUNKS} {flag}", f"kld-{arm.name}-{mode}", 1200,
                    env=env_of(arm), log_path=logs / f"kld-{mode}.log")
        if gpu.abort.is_set():
            raise GpuAborted(gpu.trip_reason)
        a, b, c = (re.search(p, r.out) for p in (r"Mean KLD:\s*([\d.eE+-]+)", r"Same top p:\s*([\d.]+)", r"PPL\(ours\)\s*([\d.]+)"))
        if not (a and b and c):
            raise BenchError(f"g9-kld {mode} (rc {r.rc}): {r.out[-900:]}")
        out[mode] = {"kld": float(a.group(1)), "top1": float(b.group(1)), "ppl": float(c.group(1))}
    return out


def judge_kld(cfg, new: dict, trunk: dict, baseline: dict, exact: bool, quant: bool = False, had_quant: bool = False) -> tuple[bool, str]:
    """Exact tickets: the same numbers as trunk. Others: a small step from trunk, and a fixed budget from the baseline for the whole
    campaign (the larger one once a quantization ticket is in). Reordering one fp32 sum already moves this KLD by a few thousandths, so
    the steps are not smaller than that noise."""
    lim_step, lim_total = cfg.QUANT_KLD_STEP if quant else cfg.KLD_STEP, cfg.QUANT_KLD_TOTAL if quant or had_quant else cfg.KLD_TOTAL
    if exact:
        same = all(abs(new[m][k] - trunk[m][k]) < 1e-9 for m in new for k in new[m])
        return same, "KLD, top-1 and PPL equal trunk's" if same else f"the ticket says bit-exact, but {new} is not {trunk}"
    bad = []
    for m in new:
        step, total = new[m]["kld"] - trunk[m]["kld"], new[m]["kld"] - baseline[m]["kld"]
        if step > lim_step:
            bad.append(f"{m} KLD +{step:.4f} in one step (at most {lim_step})")
        if total > lim_total:
            bad.append(f"{m} KLD +{total:.4f} since the baseline (at most {lim_total})")
        drop = baseline[m]["top1"] - new[m]["top1"]
        if drop > cfg.TOP1_DROP:
            bad.append(f"{m} same-top-1 {new[m]['top1']:.2f} %, {drop:.2f} points under the baseline")
    return not bad, "; ".join(bad) or "inside the KLD budget: " + ", ".join(f"{m} {new[m]['kld']:.5f} (trunk {trunk[m]['kld']:.5f})" for m in new)


_NUM = re.compile(r"-?\d[\d,]*(?:\.\d+)?")


@steady
def gsm8k(cfg, gpu, arm: Arm, logs: Path, n: int | None = None) -> dict:
    """Greedy accuracy on fixed GSM8K items, thinking off. The same items for every build, so two builds compare pair by pair."""
    items = [json.loads(l) for l in (cfg.root / "bench" / "gsm8k-200.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()][: n or cfg.GSM8K_N]
    right, t0 = [], now()
    with Server(cfg, gpu, arm, f"gsm8k-{arm.name}", logs / "gsm8k-server.log") as s:
        for q in items:
            a = s.chat([{"role": "user", "content": q["question"] + "\n\nSolve it step by step in a few short lines. End with a line that says: Answer: <number>"}], 700)
            got = [x.replace(",", "").rstrip(".") for x in _NUM.findall(a["text"].split("Answer:")[-1])] or ["nan"]
            try:
                right.append(abs(float(got[0]) - float(q["answer"])) < 1e-6)
            except ValueError:
                right.append(False)
    return {"n": len(items), "right": sum(right), "acc_pct": round(100 * sum(right) / max(1, len(items)), 2), "items": "".join("1" if r else "0" for r in right), "seconds": round(now() - t0)}


def judge_gsm8k(cfg, new: dict, base: dict) -> tuple[bool, str]:
    d = base["acc_pct"] - new["acc_pct"]
    lost = sum(a == "1" and b == "0" for a, b in zip(base["items"], new["items"]))
    won = sum(a == "0" and b == "1" for a, b in zip(base["items"], new["items"]))
    return d <= cfg.GSM8K_DROP_PP, f"GSM8K {new['acc_pct']} % against {base['acc_pct']} % ({lost} lost, {won} won, {new['n']} items)"
