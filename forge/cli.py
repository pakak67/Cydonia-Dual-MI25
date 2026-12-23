"""hg9: one command for the owner (start, status, pause, stop ...) and for the agents (build, quick, exact, ab, gpu ...)."""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

from . import bench, engine, gitx, host, profiler, release, util
from .config import ROOT, Config
from .engine import Arm
from .gpu import Gpu, rootctl
from .util import die, now, read_json, write_json


def cfg() -> Config:
    return Config(ROOT)


def tree() -> Path:
    """The engine tree an agent works in: HG9_WT, else the git tree around the current directory."""
    t = os.environ.get("HG9_WT")
    if not t:
        t = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True).stdout.strip()
    p = Path(t or ".")
    if not (p / "src" / "core").exists():
        die(f"{p} is not an engine tree: cd into your worktree")
    return p


def mine(c: Config) -> Arm:
    t = tree()
    if not (t / "build" / "bin" / "g9-vbench").exists():
        die("no build in this tree yet: run `hg9 build`")
    conf = engine.load_config(t)
    errs = engine.config_errors(conf)
    if errs:
        die("hg9/config.json: " + "; ".join(errs))
    return Arm("mine", t / "build" / "bin", conf)


def budget(c: Config, want: float) -> float:
    """An agent's share of the GPUs: AGENT_GPU_TOTAL_S over its life, AGENT_GPU_S a run unless it asks for more (at most GPU_LEASE_MAX_S)."""
    who = os.environ.get("HG9_AGENT")
    want = min(want, c.GPU_LEASE_MAX_S)
    if not who:
        return want
    used = 0.0
    try:
        for l in (c.run / "gpu-hours.jsonl").read_text().splitlines():
            d = json.loads(l)
            if d.get("agent") == who:
                used += d["s"]
    except (OSError, ValueError):
        pass
    if used > c.AGENT_GPU_TOTAL_S:
        die(f"this agent has used {used / 60:.0f} GPU minutes, its whole share ({c.AGENT_GPU_TOTAL_S / 60:.0f}). Finish with what you know; the gate measures the rest")
    return want


def table(rows: list[list[str]]) -> None:
    w = [max(len(r[i]) for r in rows) for i in range(len(rows[0]))]
    for r in rows:
        print("  ".join(x.ljust(w[i]) if i == 0 else x.rjust(w[i]) for i, x in enumerate(r)))


# ---- the owner's commands --------------------------------------------------------------------------------------------
def c_run(a) -> int:
    from .campaign import Campaign
    return Campaign(cfg()).run()


def _pid(c: Config) -> int | None:
    """The running controller of this directory."""
    for x in subprocess.run(["pgrep", "-f", r"python3?[0-9.]* -m forge run"], capture_output=True, text=True).stdout.split():
        try:
            if int(x) != os.getpid() and os.path.realpath(f"/proc/{x}/cwd") == str(c.root.resolve()):
                return int(x)
        except OSError:
            continue
    return None


def c_start(a) -> int:
    c = cfg()
    if _pid(c):
        print("the campaign is already running: ./hg9 status")
        return 0
    if rootctl("campaign", "enable").ok and rootctl("campaign", "start").ok:
        print("started as service hg9-campaign (it resumes after a reboot)")
    else:
        c.logs.mkdir(parents=True, exist_ok=True)
        with open(c.logs / "nohup.log", "ab") as f:
            subprocess.Popen([sys.executable, "-m", "forge", "run"], cwd=c.root, stdout=f, stderr=f, stdin=subprocess.DEVNULL, start_new_session=True)
        print("started in the background (no service: it will not resume after a reboot)")
    print("watch it: ./hg9 watch")
    return 0


def c_stop(a) -> int:
    c = cfg()
    rootctl("campaign", "stop", timeout=200)
    for _ in range(60):
        p = _pid(c)
        if not p:
            break
        os.kill(p, 15)
        time.sleep(2)
    Gpu(c).kill_ours()
    print("stopped; ./hg9 start goes on from here")
    return 0


def c_status(a) -> int:
    c = cfg()
    f = c.run / "STATUS.txt"
    if f.exists():
        print(f.read_text(), end="")
        age = now() - f.stat().st_mtime
        if age > 120:
            print(f"\n(this is {age / 60:.0f} minutes old; the controller is {'running' if _pid(c) else 'NOT running: ./hg9 start'})")
    else:
        print("no campaign yet: ./kickoff.sh")
    return 0


def c_watch(a) -> int:
    try:
        while True:
            print("\033[2J\033[H", end="")
            c_status(a)
            time.sleep(5)
    except KeyboardInterrupt:
        return 0


def c_log(a) -> int:
    return subprocess.call(["tail", "-n", str(a.n), "-f" if a.f else "-q", str(cfg().logs / "forge.log")])


def c_pause(a) -> int:
    (cfg().run / "PAUSE").write_text(util.iso())
    print("paused: the running GPU job finishes, then the GPUs are free; agents that run go on thinking. ./hg9 resume")
    return 0


def c_resume(a) -> int:
    (cfg().run / "PAUSE").unlink(missing_ok=True)
    print("resumed")
    return 0


def c_doctor(a) -> int:
    rows = host.preflight(cfg())
    for n, s, d in rows:
        print(f"{s:<5} {n:<18} {d}")
    bad = [n for n, s, _ in rows if s == "FAIL"]
    print(f"\n{'READY' if not bad else 'NOT READY: ' + ', '.join(bad)}")
    return 1 if bad else 0


def c_setup(a) -> int:
    """What kickoff does in the foreground: dsh, the key, one request to the model."""
    from .agent import Runner
    from .state import State
    c = cfg()
    print("installing dsh", c.DSH_VERSION, "into run/toolchain ...", flush=True)
    print("  ", host.ensure_dsh(c))
    key, where = host.find_key(c)
    alt_key, alt_where = host.find_named_key(c, "OPENROUTER_API_KEY", "openrouter.env")
    if where == "environment":                   # the service does not inherit this shell
        util.atomic_write(c.run / "secrets" / "deepseek.env", f"DEEPSEEK_API_KEY={key}\n", 0o600)
    if alt_where == "environment":
        util.atomic_write(c.run / "secrets" / "openrouter.env", f"OPENROUTER_API_KEY={alt_key}\n", 0o600)
    if not key and not host.has_login():
        die("no DeepSeek key: export DEEPSEEK_API_KEY, or put DEEPSEEK_API_KEY=... into run/secrets/deepseek.env", 3)
    runner = Runner(c, State(c.run / "state" / "probe.json"), key, alt_key)
    ok, d = runner.probe()
    print(f"   {c.MODEL} through dsh (key from {where or 'the dsh sign-in'}): {'answers' if ok else d}")
    print(f"   second route {c.ALT_PROVIDER}/{c.ALT_MODEL}: {'on, ' + f'{c.ALT_SHARE:.0%}' + ' of agents' if runner.alt else 'off'}"
          + (f" (key from {alt_where})" if alt_key else ""))
    (c.run / "state" / "probe.json").unlink(missing_ok=True)
    return 0 if ok else 4 if key else 3          # 3: kickoff.sh asks for a key


def c_serve(a) -> int:
    return release.guard(cfg())


def c_extend(a) -> int:
    """Goes on building after the end, or moves the deadline of a running campaign's next start."""
    c = cfg()
    f = c.run / "state" / "campaign.json"
    d = read_json(f)
    if not d:
        die("no campaign yet: ./kickoff.sh")
    if _pid(c):
        die("the campaign is running: ./hg9 stop first")
    d["deadline"] = now() + a.hours * 3600
    for k in ("build", "release"):
        d["phases"].pop(k, None)
    d["flags"].update(orch_empty="0", orch_stop="0", no_agents="", gpu_dead="", extended=str(now()))
    d["counters"]["fresh"] = 0
    write_json(f, d)
    print(f"{a.hours:g} more hours; the server stops while the campaign has the GPUs")
    return c_start(a)


def c_rollback(a) -> int:
    c = cfg()
    camp = SimpleNamespace(cfg=c, gpu=Gpu(c))
    commit = gitx.head(c.engine, a.tag)
    arm = release.arm_of(camp, "rollback", commit)
    port = ((read_json(c.run / "state" / "campaign.json", {}) or {}).get("release") or {}).get("port")
    d = release.stage(camp, arm, a.tag, port)
    print(f"current -> {d.name}")
    if c.SERVE and not _pid(c):
        r = rootctl("server", "restart", timeout=120)
        print("server restarted" if r.ok else f"restart it yourself: {d}/run-server.sh")
    return 0


# ---- the agents' commands --------------------------------------------------------------------------------------------
def c_build(a) -> int:
    c, t = cfg(), tree()
    g = Gpu(c)
    t0 = now()
    lp = t / "build-hg9.log"
    lp.unlink(missing_ok=True)
    ok, err = engine.build(c, g, t, re.sub(r"\W", "-", t.name), log_path=lp)
    print(f"{'BUILD OK' if ok else 'BUILD FAILED'} in {now() - t0:.0f} s (full log: {lp})")
    if not ok:
        print(err)
    return 0 if ok else 1


def c_quick(a) -> int:
    """Trunk and this tree once each: pass times and prefill. For steering only; the gate decides."""
    c = cfg()
    g = Gpu(c)
    m, t = mine(c), engine.trunk_arm(c, g)
    out = {}
    with g.lease(f"quick {os.environ.get('HG9_AGENT', '')}".strip(), budget(c, 900)):
        for arm in (t, m):
            g.wait_cool(max_s=90)
            r = {}
            if a.what in ("decode", "both"):
                r.update({f"{w} col": ms for w, ms in bench.vbench(c, g, arm, f"quick-{arm.name}", reps=14).items()})
            if a.what in ("prefill", "both"):
                for n in (2048, 8192):
                    q = g.run(f"{arm.bin}/g9-gen {bench.model_path(c, arm.config.get('model', 'main'))} --pp {n}", f"pp-{arm.name}", 400, env=bench.env_of(arm))
                    v = [float(x) for x in re.findall(r"run \d+: [\d.]+ s \(([\d.]+) tok/s\)", q.out)]
                    if not v:
                        die(f"g9-gen --pp {n} (rc {q.rc}): {q.out[-800:]}")
                    r[f"pp{n}"] = max(v)
            out[arm.name] = r
    rows = [["", "trunk", "mine", "change"]]
    for k in out["trunk"]:
        x, y = out["trunk"][k], out["mine"][k]
        better = (x / y if "col" in k else y / x) - 1
        rows.append([k + (" ms" if "col" in k else " tok/s"), f"{x:.2f}" if "col" in k else f"{x:.0f}", f"{y:.2f}" if "col" in k else f"{y:.0f}", f"{100 * better:+.1f} %"])
    table(rows)
    print("(positive is faster; one run each, so differences under about 1 % mean nothing)")
    return 0


def c_exact(a) -> int:
    c = cfg()
    g = Gpu(c)
    m, t = mine(c), engine.trunk_arm(c, g)
    P = json.loads((c.root / "bench" / "prompts" / "bench.json").read_text())
    logs = c.logs / "exact" / re.sub(r"\W", "-", tree().name)
    with g.lease(f"exact {os.environ.get('HG9_AGENT', '')}".strip(), budget(c, 900)):
        ok, why = bench.gate_widths(c, g, m, logs)
        print(("PASS" if ok else "FAIL"), "widths:", why)
        texts = []
        for arm in (t, m):
            with bench.Server(c, g, arm, f"exact-{arm.name}", logs / f"server-{arm.name}.log", port=c.BENCH_PORT + 1) as s:
                texts.append([s.chat(p["messages"], 200)["text"] for k in ("code", "prose", "edit") for p in P[k][:1]])
    for k, x, y in zip(("code", "prose", "edit"), *texts):
        same = x == y
        ok = ok and same
        n = next((i for i, (p, q) in enumerate(zip(x, y)) if p != q), min(len(x), len(y)))
        print("PASS" if same else "FAIL", f"greedy {k}:", "same text as trunk" if same else f"differs from trunk at character {n}: ...{x[max(0, n - 30):n + 30]!r} / {y[max(0, n - 30):n + 30]!r}")
    return 0 if ok else 1


def c_ab(a) -> int:
    c = cfg()
    g = Gpu(c)
    m, t = mine(c), engine.trunk_arm(c, g)
    logs = c.logs / "ab" / re.sub(r"\W", "-", tree().name)
    with g.lease(f"ab {os.environ.get('HG9_AGENT', '')}".strip(), budget(c, 1200)):
        x = bench.measure(c, g, t, "agent-a", logs)
        y = bench.measure(c, g, m, "agent-b", logs)
    s, by = bench.score(x, y)
    rows = [["tok/s", "trunk", "mine", "change"]] + [[k, f"{x[k]:.1f}", f"{y[k]:.1f}", f"{100 * (math.exp(by[k]) - 1):+.1f} %"] for k in bench.WEIGHTS]
    table(rows)
    print(f"score {100 * (math.exp(s) - 1):+.2f} % (one pair; the gate wants +{100 * c.ACCEPT_GAIN:.1f} % over two pairs or more), greedy replies {'equal' if x['texts'] == y['texts'] else 'DIFFER'}")
    return 0


def _container(a, gpu: bool) -> int:
    c = cfg()
    g = Gpu(c)
    if not a.cmd:
        die("give a command after --")
    cmd = a.cmd[1:] if a.cmd[0] == "--" else a.cmd
    import shlex
    script = cmd[0] if len(cmd) == 1 else shlex.join(cmd)
    env = dict(e.split("=", 1) for e in (a.env or []))
    wd = Path.cwd() if str(Path.cwd()).startswith(str(c.run)) else c.run
    lp = c.logs / "agent-gpu" / f"{time.strftime('%m%d-%H%M%S')}-{os.getpid()}.log"
    if gpu:
        conf = engine.load_config(tree()) if os.environ.get("HG9_WT") else {"env": {}}
        s = budget(c, a.max or c.AGENT_GPU_S)
        with g.lease(f"gpu {os.environ.get('HG9_AGENT', 'owner')}", s):
            r = g.run(script, "agent", s, env={**bench.env_of(Arm("x", Path("."), conf)), **env}, workdir=wd, log_path=lp)
    else:
        r = g.run(script, "cpu", a.max or 3600, env=env, workdir=wd, gpu=False, log_path=lp, tick=util.Waiting().tick)
    lines = r.out.splitlines()
    print("\n".join(lines[-400:]))
    print(f"[exit {r.rc}{', TIMED OUT' if r.timed_out else ''}, {r.seconds:.0f} s{', killed by the thermal watchdog: ' + g.trip_reason if g.abort.is_set() else ''}; full output {lp}]")
    return r.rc if r.rc else (124 if r.timed_out else 0)


def c_gpu(a) -> int:
    return _container(a, True)


def c_cpu(a) -> int:
    return _container(a, False)


def _co(c: Config, g: Gpu, t: Path, src: str, out: Path, root: Path | None = None) -> dict:
    """Compiles one engine source for the device only, with its own flags from t's build.ninja, and reads the kernels' metadata.
    root: take the sources under src/ from there instead (trunk's, for the comparison)."""
    nin = (t / "build" / "build.ninja").read_text(errors="replace")
    full = str((t / src).resolve())
    m = re.search(r"^build [^\n]*: [^\n]*" + re.escape(full) + r"[ \n].*?\n((?:  [^\n]*\n)+)", nin, re.M)
    if not m:
        die(f"build.ninja has no rule for {src}: give a file the build compiles itself (.hip), not an include")
    fl = " ".join(re.search(rf"^  {k} = (.*)$", m.group(1), re.M).group(1) for k in ("DEFINES", "INCLUDES", "FLAGS") if re.search(rf"^  {k} = ", m.group(1), re.M))
    if root:
        fl, full = fl.replace(f"-I{t.resolve()}/src/", f"-I{root}/src/"), str(root / src)
    out.parent.mkdir(parents=True, exist_ok=True)
    r = g.run(f"R=${{ROCM_PATH:-/opt/rocm}}; $R/llvm/bin/clang++ {fl} -x hip --cuda-device-only --no-gpu-bundle-output -o {out} {full} && PATH=$R/llvm/bin:$PATH PYTHONPATH={c.root} python3 -c "
              f"\"import json; from pathlib import Path; from forge.profiler import kstats; print('KSTATS' + json.dumps(kstats(Path('{out}'))))\"", "kstats", 7200, workdir=t / "build", gpu=False, tick=util.Waiting().tick)
    k = re.search(r"^KSTATS(\{.*\})$", r.out, re.M)
    if not k:
        die("device compile failed:\n" + engine.errors_of(r.out))
    return json.loads(k.group(1))


def c_kstats(a) -> int:
    """Registers, spills, LDS and code size of the kernels a source defines, against trunk's."""
    c, t = cfg(), tree()
    g = Gpu(c)
    src = a.src or "src/models/qwen3.8-27b/qwen35.hip"
    new = _co(c, g, t, src, t / "build" / "kstats.co")
    h = engine.trunk_head(c)
    cache = c.run / "profile" / f"kstats-{h[:12]}-{Path(src).stem}.json"
    old = read_json(cache)
    if old is None and not a.all:
        d = c.run / "profile" / f"src-{h[:12]}"
        if not (d / src).exists():
            d.mkdir(parents=True, exist_ok=True)
            subprocess.run(f"git -C '{c.engine}' archive {h} src | tar -x -C '{d}'", shell=True, check=True)
        old = _co(c, g, t, src, d / f"{Path(src).stem}-{os.getpid()}.co", root=d)
        write_json(cache, old)
        for p in (c.run / "profile").glob("src-*"):
            if p != d and now() - p.stat().st_mtime > 3600:
                shutil.rmtree(p, ignore_errors=True)
    print(profiler.kstats_diff(new, None if a.all else old))
    return 0


def c_profile(a) -> int:
    c = cfg()
    g = Gpu(c)
    m = mine(c)
    d = c.run / "profile" / f"agent-{os.getpid()}"
    mp = bench.model_path(c, m.config.get("model", "main"))
    text = f"{c.root}/bench/prompts/kld-text.txt"
    with g.lease(f"profile {os.environ.get('HG9_AGENT', '')}".strip(), budget(c, 900)):
        if a.what == "parts":
            r = g.run(f"{m.bin}/g9-vbench {mp} -f {text} --ctx 4096 --reps 20 --widths {a.widths}", "parts", 600, env={**bench.env_of(m), "G9_PARTS": "1"})
            print("\n".join(l for l in r.out.splitlines() if l.startswith(("parts:", "width"))) or r.out[-1500:])
            return r.rc
        args = "--pp 2048" if a.what == "prefill" else f"-f {text} -n 64 --temp 0 --mtp 0 --mtp-file none"
        r = g.run(f"rocprofv3 --kernel-trace --output-format csv -d {d} -o t -- {m.bin}/g9-gen {mp} {args}", "trace", 900, env=bench.env_of(m))
    rows = profiler.kernel_table(d)
    shutil.rmtree(d, ignore_errors=True)
    if not rows:
        print(r.out[-2500:])
        return 1
    print(f"{sum(x['ms'] for x in rows):.1f} ms of kernel time")
    table([["kernel", "card", "calls", "ms", "us each"]] + [[x["kernel"][:90], str(x["card"]), str(x["calls"]), f"{x['ms']:.2f}", f"{x['us_each']:.2f}"] for x in rows[: a.n]])
    return 0


def c_add_model(a) -> int:
    """Registers a GGUF under a name that hg9/config.json can use as "model"."""
    c = cfg()
    p = Path(a.path).resolve()
    if not p.exists() or p.open("rb").read(4) != b"GGUF":
        die(f"{p} is not a GGUF file")
    if a.role in host.MODEL_FILES:
        die(f"{a.role} is taken by a pinned file")
    mf = c.run / "models.json"
    d = read_json(mf, {"files": {}})
    d["files"][a.role] = {"path": str(p), "bytes": p.stat().st_size, "sha256": host.sha256_file(p)}
    write_json(mf, d)
    print(f"{a.role}: {p}")
    return 0


def c_ceilings(a) -> int:
    from . import gguf
    print(json.dumps(gguf.ceilings(a.path or bench.model_path(cfg(), "main"), a.hbm), indent=1))
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="hg9", description="CYDONIA: the owner's and the agents' command")
    s = p.add_subparsers(dest="c", metavar="command", required=True)

    def add(name, fn, help, *args):
        q = s.add_parser(name, help=help)
        for n, kw in args:
            q.add_argument(*n, **kw)
        q.set_defaults(fn=fn)
    add("status", c_status, "where the campaign stands")
    add("watch", c_watch, "the same, refreshed")
    add("log", c_log, "the controller's log", (("-f",), dict(action="store_true")), (("-n",), dict(type=int, default=60)))
    add("start", c_start, "start or continue the campaign")
    add("stop", c_stop, "stop it, state saved")
    add("pause", c_pause, "finish the running GPU job, then leave the GPUs alone")
    add("resume", c_resume, "go on")
    add("doctor", c_doctor, "check this machine")
    add("setup", c_setup, "install dsh, test the key (kickoff does this)")
    add("rollback", c_rollback, "serve an older green state", (("tag",), {}))
    add("extend", c_extend, "go on building for more hours after the end", (("hours",), dict(type=float)))
    add("serve", c_serve, "the released server under its thermal guard (the service cydonia runs this)")
    add("run", c_run, "the controller itself (the service runs this)")
    add("build", c_build, "agents: build this engine tree")
    add("quick", c_quick, "agents: trunk against this tree, one run each", (("what",), dict(nargs="?", choices=["decode", "prefill", "both"], default="decode")))
    add("exact", c_exact, "agents: is the output still bit-exact?")
    add("ab", c_ab, "agents: one full benchmark pair")
    add("gpu", c_gpu, "agents: a command in the ROCm container, GPUs leased", (("--max",), dict(type=float)), (("-e", "--env"), dict(action="append")), (("cmd",), dict(nargs=argparse.REMAINDER)))
    add("cpu", c_cpu, "agents: a command in the build container, no GPU", (("--max",), dict(type=float)), (("-e", "--env"), dict(action="append")), (("cmd",), dict(nargs=argparse.REMAINDER)))
    add("kstats", c_kstats, "agents: registers, spills and code size of kernels, against trunk", (("src",), dict(nargs="?")), (("--all",), dict(action="store_true")))
    add("profile", c_profile, "agents: kernel times (prefill, decode) or parts", (("what",), dict(choices=["prefill", "decode", "parts"])), (("-n",), dict(type=int, default=40)), (("--widths",), dict(default="1,2,5,12")))
    add("add-model", c_add_model, "agents: register a GGUF", (("role",), {}), (("path",), {}))
    add("ceilings", c_ceilings, "bytes a token and the HBM ceilings of a GGUF", (("path",), dict(nargs="?")), (("--hbm",), dict(type=float, default=398.15)))
    a = p.parse_args(argv)
    try:
        return int(a.fn(a) or 0)
    except (bench.BenchError, bench.GpuAborted, TimeoutError, gitx.GitError, RuntimeError) as e:
        print(f"hg9 {a.c}: {e}", file=sys.stderr)
        return 1
    except util.Stopped:
        return 130



