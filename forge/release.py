"""Staging after every accept, and the final release: rebuilt, gated again in full, soaked, installed as a service, reported."""
from __future__ import annotations

import os
import random
import shlex
import shutil
import socket
import subprocess
import urllib.request
from pathlib import Path

from . import bench, engine, gitx, report, util
from .engine import Arm
from .gpu import rootctl
from .util import STOP, log, now, write_json


def serve_port(cfg) -> int:
    """SERVE_PORT, or the next free port when something else already listens there."""
    for p in range(cfg.SERVE_PORT, cfg.SERVE_PORT + 20):
        with socket.socket() as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind((cfg.SERVE_HOST if cfg.SERVE_HOST != "localhost" else "127.0.0.1", p))
                return p
            except OSError:
                continue
    return cfg.SERVE_PORT


def stage(camp, arm: Arm, tag: str, port: int | None = None) -> Path:
    """run/release/<tag>/ with the binaries, the launch configuration and run-server.sh; `current` points to it."""
    c = camp.cfg
    d = c.run / "release" / tag.replace("/", "-")
    (d / "bin").mkdir(parents=True, exist_ok=True)
    for b in engine.BINS:
        shutil.copy2(arm.bin / b, d / "bin" / b)
    write_json(d / "launch.json", arm.config)
    (d / "VERSION").write_text(f"{tag}\n{arm.commit}\n")
    a = Arm("cydonia", d / "bin", {**arm.config, "ctx": arm.config.get("ctx") or c.SERVE_CTX}, arm.commit)
    cmd = bench.server_cmd(c, a, port or c.SERVE_PORT, host=c.SERVE_HOST).replace("--alias hg9", "--alias qwen4-35b-a3b")
    if c.SERVE_HOST not in ("127.0.0.1", "localhost", "::1"):      # anyone who can reach the port could use it: make a key
        k = c.run / "secrets" / "server.key"
        if not k.exists():
            util.atomic_write(k, os.urandom(24).hex() + "\n", 0o600)
        cmd = cmd.replace(" --host ", f" --api-key-file {shlex.quote(str(k))} --host ", 1)
    argv = camp.gpu.command(cmd, "cydonia", bench.env_of(a), a.config.get("cpus") or camp.gpu.bench_cpus, c.run, True)
    sh = ("#!/bin/bash\n"
          f"# CYDONIA {tag} ({arm.commit[:12]}): Qwen4-35B-A3B on two MI25. OpenAI and Anthropic APIs on {c.SERVE_HOST}:{port or c.SERVE_PORT}.\n"
          "# Written by the forge. The service cydonia runs this file; run it by hand only while the service is stopped.\n"
          "set -e\n"
          "[ \"$(command -v docker)\" ] && docker rm -f cydonia >/dev/null 2>&1 || true\n"
          "exec " + shlex.join(argv) + "\n")
    util.atomic_write(d / "run-server.sh", sh, 0o755)
    cur = c.run / "release" / "current"
    tmp = cur.with_name(".current.tmp")
    tmp.unlink(missing_ok=True)
    tmp.symlink_to(d.name)
    os.replace(tmp, cur)
    for old in sorted((p for p in (c.run / "release").iterdir() if p.is_dir() and not p.is_symlink() and p.name.startswith("green-")), key=lambda p: p.stat().st_mtime)[:-6]:
        if "baseline" not in old.name:
            shutil.rmtree(old, ignore_errors=True)
    return d


@bench.steady
def long_prompt(cfg, gpu, arm: Arm, logs: Path) -> tuple[bool, str]:
    """About 24K tokens with one fact a third of the way in; the reply must contain it. Covers host KV and block selection."""
    t = (cfg.root / "bench" / "prompts" / "corpus.txt").read_text(encoding="utf-8")
    t = (t + "\n\n# Second reading\n\n" + t)[:96000]
    cut = len(t) // 3
    t = t[:cut] + "\n\nNote for the night shift: the access code of the north gate is 7421.\n\n" + t[cut:]
    with bench.Server(cfg, gpu, arm, f"long-{arm.name}", logs / "long-server.log") as s:
        a = s.chat([{"role": "user", "content": t + "\n\nWhat is the access code of the north gate? Reply with the number only."}], 24, timeout=900)
    ok = "7421" in a["text"]
    return ok, f"{a['prompt_n']} tokens read at {1000 * a['prompt_n'] / max(a['prompt_ms'], 1):.0f} tok/s, reply {a['text'].strip()[:40]!r}"


@bench.steady
def soak(cfg, gpu, arm: Arm, logs: Path, minutes: float) -> dict:
    """Mixed requests without a pause; every reply must be there and the card must stay cool."""
    P = bench.prompts(cfg)
    corpus = (cfg.root / "bench" / "prompts" / "corpus.txt").read_text(encoding="utf-8")
    rnd, n, bad, t0, rates = random.Random(9), 0, [], now(), []
    gpu.maxima.clear()
    with bench.Server(cfg, gpu, arm, "soak", logs / "soak-server.log") as s:
        while now() - t0 < minutes * 60 and not STOP.is_set():
            kind = rnd.choice(["code", "prose", "edit", "read", "sampled"])
            if kind == "read":
                i = rnd.randrange(0, 30000)
                a = s.chat([{"role": "user", "content": f"[{n}] Summarize in two sentences:\n\n" + corpus[i:i + rnd.randrange(2000, 36000)]}], 120)
            elif kind == "sampled":
                a = s.chat([{"role": "user", "content": f"[{n}] Tell me something surprising about {rnd.choice(['bees', 'granite', 'Budapest', 'tides', 'vinegar'])}."}], 200, temperature=0.7, top_p=0.9)
            else:
                p = rnd.choice(P[kind])
                a = s.chat(p["messages"], p["max_tokens"])
            n += 1
            if len(a["text"].strip()) < 20:
                bad.append(f"{kind}: {a['text'][:80]!r}")
            elif a["predicted_ms"]:
                rates.append(1000 * a["predicted_n"] / a["predicted_ms"])
    return {"minutes": round((now() - t0) / 60, 1), "requests": n, "bad": bad[:10], "median_toks": round(sorted(rates)[len(rates) // 2], 1) if rates else 0, "temps_max": {k: round(v) for k, v in gpu.maxima.items()}}


def full_gate(camp, arm: Arm, base: Arm, logs: Path) -> dict:
    """Everything, once more, on the binaries that ship."""
    c, g, M = camp.cfg, camp.gpu, camp.state.d["metrics"]
    out: dict = {"commit": arm.commit, "checks": []}

    def add(name, ok, why):
        out["checks"].append([name, bool(ok), why])
        log(f"release check {name}: {'PASS' if ok else 'FAIL'} {why}")
    with g.lease("release gate", 3 * 3600, gate=True):
        camp.set_host(arm.config)
        add("g9-api-test", *bench.gate_api(c, g, arm, logs))
        ok, why = bench.gate_widths(c, g, arm, logs)
        add("passes of 1 to 24 columns", ok or not M["baseline_widths"][0], why)
        k = bench.kld(c, g, arm, logs)
        add("KLD against llama.cpp", *(bench.judge_kld(c, k, k, M["baseline_kld"], False, had_quant=camp.had_quant()) if arm.commit != base.commit else (True, "the baseline itself")))
        a = bench.gsm8k(c, g, arm, logs)
        add("GSM8K", *bench.judge_gsm8k(c, a, M["baseline_gsm8k"]))
        add("24K-token prompt", *long_prompt(c, g, arm, logs))
        s = soak(c, g, arm, logs, 0.2 if c.sim else c.SOAK_MIN)
        add("soak", not s["bad"] and s["requests"] > 0, f"{s['requests']} requests in {s['minutes']} min, {len(s['bad'])} bad, hottest " + ", ".join(f"{k} {v} C" for k, v in sorted(s["temps_max"].items())))
        if arm.commit != base.commit:
            r = bench.ab(c, g, base, arm, "final", logs, max_rounds=1, prepare=lambda x: camp.set_host(x.config))
            out["ab"] = {q: r[q] for q in ("score_pct", "by_metric_pct", "rounds")}
            add("faster than the baseline", r["score_pct"] > -0.5, f"{r['score_pct']:+.1f} %")
            out["final"] = merge([x for x in r["runs"] if x["arm"] == arm.name])
            out["base"] = merge([x for x in r["runs"] if x["arm"] == base.name])
        else:
            out["final"] = out["base"] = M["baseline"]
    out.update(kld=k, gsm8k=a, soak=s, ok=all(x[1] for x in out["checks"]))
    return out


def merge(runs):
    from .campaign import merge_runs
    return merge_runs(runs)


def final(camp) -> str:
    """Releases the newest trunk state that passes the full gate; walks back over the green tags if one does not."""
    c, s = camp.cfg, camp.state.d
    camp.guard_trunk()
    tags = [a["tag"] for a in reversed(s["accepted"])][:5] + ["green/0000-baseline"]
    base_commit = gitx.head(c.engine, "green/0000-baseline")
    base = arm_of(camp, "baseline", base_commit)
    res = None
    for tag in tags:
        commit = gitx.head(c.engine, tag)
        logs = c.logs / "release" / tag.replace("/", "-")
        try:
            t = engine.worktree(c, "_release", "hg9/_release-build", commit)     # a fresh tree, not a leftover
            ok, err = engine.build(c, camp.gpu, t, "release")
            if not ok:
                raise RuntimeError(f"{tag} does not build from a fresh checkout: {err[:400]}")
            arm = Arm("release", engine.store_build(c, t, commit), engine.load_config(t), commit)
            res = full_gate(camp, arm, base, logs)
        except util.Stopped:
            raise
        except Exception as e:
            camp.state.event("release-check", f"{tag}: {type(e).__name__}: {str(e)[:400]}")
            camp.recover(f"release gate of {tag}")
            res = None
            continue
        if res["ok"]:
            break
        camp.state.event("release-check", f"{tag} fails: " + "; ".join(f"{n}: {w}" for n, ok, w in res["checks"] if not ok)[:600])
    if not res:
        raise RuntimeError("no state passed the release gate, not even the baseline")
    port = serve_port(c)
    v = f"v{len(s.setdefault('releases', [])) + 1}"
    d = stage(camp, arm, v, port)
    gitx.tag(c.engine, f"release/{v}", arm.commit, f"CYDONIA {v}\n\n{res.get('ab')}")
    s["release"] = {"version": v, "tag": tag, "commit": arm.commit, "dir": str(d), "port": port, **{k: res.get(k) for k in ("checks", "final", "base", "kld", "gsm8k", "soak", "ab", "ok")}}
    camp.state.save()
    camp.put("results/release.json", s["release"])
    if not camp.state.flag("no_agents"):
        camp.runner.run("release-writer", "release-notes", (
            f"Write `{c.root}/ENGINE.md`: what this engine is, what changed against the unmodified fork, and how to use, tune and roll back the release.\n\n"
            f"Release: `{c.root}/results/release.json`. Accepted tickets: `{c.root}/results/LEDGER.md`, `{c.root}/results/tickets/`. Code: `git -C {c.engine} log --first-parent green/0000-baseline..release/{v}`. Launch: `{d}/run-server.sh`, `{d}/launch.json`.\n\n{camp.packet()}"),
            camp.schemas["doc"], cwd=c.root, timeout=45 * 60, check=lambda _: [] if (c.root / "ENGINE.md").exists() else ["ENGINE.md is missing"])
    served = serve(camp, port) if c.SERVE else "not started (SERVE=0)"
    s["release"]["served"] = served
    camp.put("REPORT.md", report.report_md(camp))
    s["releases"].append(v)
    camp.state.save()
    camp.commit(f"release {v}")
    gitx.tag(c.root, f"release-{v}", "HEAD", f"the campaign that built CYDONIA {v}")
    for repo, name in ((c.engine, "engine.bundle"), (c.root, "campaign.bundle")):
        subprocess.run(["git", "-C", str(repo), "bundle", "create", "-q", str(d / name), "--branches", "--tags"], capture_output=True, stdin=subprocess.DEVNULL)
    return f"{tag} released as {v}; {served}"


def arm_of(camp, name: str, commit: str) -> Arm:
    c = camp.cfg
    d = c.builds / commit[:12] / "bin"
    if not all((d / b).exists() for b in engine.BINS):
        t = engine.worktree(c, f"_{name}", f"hg9/_{name}-build", commit)
        ok, err = engine.build(c, camp.gpu, t, name)
        if not ok:
            raise RuntimeError(f"{name} does not build: {err[:500]}")
        engine.store_build(c, t, commit)
    return Arm(name, d, engine.config_at(c, commit), commit)


def guard(cfg) -> int:
    """What the service cydonia runs: cap and host settings first, then the released server with an eye on the temperatures. Over a
    limit the server is stopped, the cards cool down, the cap drops by 10 W and the server starts again."""
    import signal
    from .gpu import Gpu
    for s in (signal.SIGTERM, signal.SIGINT):
        signal.signal(s, lambda *_: STOP.set())
    g, cur = Gpu(cfg), cfg.run / "release" / "current"
    host = (util.read_json(cur / "launch.json", {}) or {}).get("host") or {}
    while not STOP.is_set():
        if g.halted():
            print(f"GPUs halted by mi25-watchdog ({g.halted()}): waiting until the owner clears it", flush=True)
        while g.halted() and not STOP.wait(10):
            pass
        if STOP.is_set():
            return 0
        g.awake()
        for k, v in host.items():
            for a in ([k, c.bdf, v] for c in g.cards) if k == "perf" else ([k, v],):
                rootctl(*a)
        p, hot = subprocess.Popen([str(cur / "run-server.sh")], stdin=subprocess.DEVNULL, start_new_session=True), ""
        while p.poll() is None and not STOP.is_set() and not hot:
            STOP.wait(2)
            hot = g.over_limit()
        if p.poll() is None:
            if shutil.which("docker"):
                subprocess.run(["docker", "stop", "-t", "15", "cydonia"], capture_output=True, timeout=90)
            util.kill_group(p, grace=20)
        if STOP.is_set():
            return 0
        if not hot:
            return p.returncode or 1                  # it ended by itself: systemd starts it again
        print(f"{hot}: server stopped, cooling down; the cap goes to {g.lower_cap()} W", flush=True)
        g.cool_down()
    return 0


def serve(camp, port: int) -> str:
    """Enables and starts the service, then asks it one question."""
    c = camp.cfg
    rootctl("server", "enable")
    r = rootctl("server", "restart", timeout=120)
    if not r.ok:
        return f"the service did not start ({r.out.strip()[-200:]}); start it by hand: {c.run}/release/current/run-server.sh"
    t0 = now()
    url = f"http://127.0.0.1:{port}"
    while now() - t0 < (20 if c.sim else 600):
        try:
            with urllib.request.urlopen(url + "/health", timeout=3) as q:
                if q.status == 200:
                    return f"serving on http://{c.SERVE_HOST}:{port} (service cydonia, starts at boot)"
        except OSError:
            pass
        util.sleep(1 if c.sim else 3)
    return f"the service started but did not answer on port {port} in 10 minutes: journalctl -u cydonia"



