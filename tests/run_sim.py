#!/usr/bin/env python3
"""A whole campaign in minutes, without GPUs, Docker, root or a model: python3 tests/run_sim.py [--real-dsh DIR] [--keep DIR]

The controller under test is the shipped one. Replaced are the machine (a pretend sysfs, docker, sudo), the engine (scripts whose
speed depends on files a ticket changes) and the model (tests/sim/actor.py plays each role). Injected: a failing first build, invalid
and incomplete agent output, API errors, a broken build, changed text, a crash, a merge conflict, a thermal trip, kill -9 of the
controller. --real-dsh: the agents run in the real DeepSeek Harness against a mock of the DeepSeek API."""
import argparse
import hashlib
import json
import os
import random
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent


def gguf(path: Path, size: int, kv: dict, tensors: list):
    s = lambda x: struct.pack("<Q", len(x)) + x.encode()
    b = b"GGUF" + struct.pack("<IQQ", 3, len(tensors), len(kv))
    for k, v in kv.items():
        b += s(k) + (struct.pack("<I", 8) + s(v) if isinstance(v, str) else struct.pack("<II", 4, v))
    for name, ne, t in tensors:
        b += s(name) + struct.pack("<I", len(ne)) + struct.pack(f"<{len(ne)}Q", *ne) + struct.pack("<IQ", t, 0)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        f.write(b)
        f.truncate(size)


def sysfs(root: Path):
    def w(p, v):
        p = root / p
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(str(v) + "\n")
    w("class/kfd/kfd/topology/nodes/0/properties", "cpu_cores_count 24\nsimd_count 0")
    for i, (bus, port, width) in enumerate((("06", "0000:00:02.2", 8), ("09", "0000:00:03.0", 16)), 1):
        loc = int(bus, 16) << 8
        w(f"class/kfd/kfd/topology/nodes/{i}/properties", f"simd_count 256\ngfx_target_version 90000\nlocation_id {loc}\ndomain 0\ndrm_render_minor {127 + i}")
        real = root / "devices/pci0000:00" / port / f"0000:{int(bus, 16) - 1:02x}:00.0" / f"0000:{bus}:00.0"
        real.mkdir(parents=True)
        for d, x in ((real, 16), (real.parent, width), (real.parent.parent, width)):
            (d / "current_link_width").write_text(f"{x}\n")
            (d / "current_link_speed").write_text("8.0 GT/s PCIe\n")
        hw = real / "hwmon/hwmon3"
        hw.mkdir(parents=True)
        for f, v in {"temp1_input": 41000, "temp2_input": 44000, "temp3_input": 48000, "temp1_label": "edge", "temp2_label": "junction", "temp3_label": "mem",
                     "power1_average": 90000000, "power1_cap": 220000000, "power1_cap_max": 220000000}.items():
            (hw / f).write_text(f"{v}\n")
        for f, v in {"numa_node": 0, "mem_info_vram_total": 17163091968, "mem_info_vis_vram_total": 17163091968, "vbios_version": "113-D0510400-105", "vendor": "0x1002"}.items():
            (real / f).write_text(f"{v}\n")
        (root / "bus/pci/devices").mkdir(parents=True, exist_ok=True)
        (root / "bus/pci/devices" / f"0000:{bus}:00.0").symlink_to(real)
    (root / "class/kfd/kfd/proc").mkdir(parents=True)
    for n, c in ((0, "0-11,24-35"), (1, "12-23,36-47")):
        w(f"devices/system/node/node{n}/cpulist", c)
    w("devices/system/cpu/online", "0-47")


def descendants(pid: int) -> list[int]:
    """The process and everything below it, as systemd would kill the service's control group."""
    kids: dict[int, list[int]] = {}
    for d in Path("/proc").glob("[0-9]*/stat"):
        try:
            f = d.read_text().rsplit(")", 1)[1].split()
            kids.setdefault(int(f[1]), []).append(int(d.parent.name))
        except (OSError, IndexError, ValueError):
            continue
    out, todo = [], [pid]
    while todo:
        x = todo.pop()
        out.append(x)
        todo += kids.get(x, [])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--real-dsh", help="directory with node_modules/.bin/dsh: use it, against a mock API")
    ap.add_argument("--keep", help="sandbox directory (kept)")
    ap.add_argument("--minutes", type=float, default=25)
    ap.add_argument("--kills", type=int, default=3, help="how often the controller gets kill -9, each time at a random moment")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--kickoff", action="store_true", help="start through ./kickoff.sh --force (not as root)")
    a = ap.parse_args()
    box = Path(a.keep).resolve() if a.keep else Path(tempfile.mkdtemp(prefix="hg9-sim-"))
    if box.exists() and any(box.iterdir()):
        sys.exit(f"{box} is not empty: give --keep a new directory")
    pkg, run = box / "cydonia", box / "cydonia" / "run"
    shutil.copytree(SRC, pkg, ignore=shutil.ignore_patterns("run", "__pycache__", ".git"), symlinks=True)
    lock = json.loads((pkg / "sources/SOURCES.lock.json").read_text())
    for r in lock["repos"]:
        r.pop("clone", None)                       # no network in the simulation
    (pkg / "sources/SOURCES.lock.json").write_text(json.dumps(lock))
    mf = pkg / "MANIFEST.sha256"
    if mf.exists():                                # the file we just changed, so that kickoff.sh still finds the package intact
        mf.write_text("".join(hashlib.sha256((pkg / "sources/SOURCES.lock.json").read_bytes()).hexdigest() + "  ./sources/SOURCES.lock.json\n" if l.endswith("SOURCES.lock.json\n") else l
                              for l in mf.read_text().splitlines(True)))
    (run / "simstate").mkdir(parents=True)
    (run / "simstate" / "fail_first_build").write_text("1")
    sysfs(box / "sys")
    sys.path.insert(0, str(pkg))
    from forge.host import MODEL_FILES
    from forge.config import DEFAULTS
    T1 = [("token_embd.weight", [2048, 248320], 8), ("output.weight", [2048, 248320], 14)]
    for i in range(40):
        T1 += [(f"blk.{i}.attn_qkv.weight", [2048, 9216], 8), (f"blk.{i}.ffn_down_exps.weight", [512, 2048, 256], 12), (f"blk.{i}.ssm_a.weight", [32], 0), (f"blk.{i}.ssm_norm.weight", [128], 0), (f"blk.{i}.hc_attn_up.weight", [512, 8192], 30)]
    gguf(run / "models" / MODEL_FILES["main"][0], MODEL_FILES["main"][2], {"general.architecture": "qwen4exp", "qwen4exp.expert_count": 256, "qwen4exp.expert_used_count": 8}, T1)
    gguf(run / "models" / MODEL_FILES["main2"][0], MODEL_FILES["main2"][2], {"split.no": 1}, [("per_layer_token_embd.weight", [160, 248320], 8)])
    gguf(run / "models" / MODEL_FILES["mtp"][0], MODEL_FILES["mtp"][2], {"general.architecture": "qwen4exp"}, [("blk.40.nextn.eh_proj.weight", [4096, 2048], 8)])
    lb = run / "llama.cpp" / "build" / "bin"
    lb.mkdir(parents=True)
    (lb / "llama-perplexity").write_text('#!/bin/bash\nwhile [ $# -gt 0 ]; do [ "$1" = --kl-divergence-base ] && echo _logits_ > "$2"; shift; done\necho "Final estimate: PPL = 5.2977 +/- 0.1"\n')
    (lb / "llama-quantize").write_text("#!/bin/bash\n")
    for f in lb.iterdir():
        f.chmod(0o755)
    env = {**os.environ, "HG9_SIM": "1", "HG9_SIMROOT": str(pkg), "HG9_ROOT": str(pkg), "HG9_RUN": str(run), "HG9_SYSFS": str(box / "sys"), "PYTHONPATH": str(pkg),
           "PATH": f"{pkg}/tests/sim/bin:{os.environ['PATH']}", "DEEPSEEK_API_KEY": "sk-mock", "HG9_SIM_APIERR": "0.04", "HOME": str(box / "home"),
           "HG9_DEADLINE_HOURS": str(a.minutes / 60), "HG9_RELEASE_RESERVE_HOURS": "0.015", "HG9_STALL_MIN_HOURS": "0.02", "HG9_STALL_CANDIDATES": "14", "HG9_SOAK_MIN": "0.1",
           "HG9_ENGINE_REPO": str(box / "nowhere"), "HG9_UPSTREAM_REPO": str(box / "nowhere"), "HG9_SERVE_PORT": "18480", "HG9_BENCH_PORT": "18380", "HG9_AUDIT_EVERY": "4", "HG9_API_WAIT_HOURS": "0.1",
           "HG9_AGENT_SLICE_S": "15", "HG9_FRESH_HOURS": "0.01", "HG9_AGENT_IDLE_MIN": "0.25", "HG9_HALT": str(box / "HALT")}
    (box / "home").mkdir()
    tc = run / "toolchain" / "node_modules"
    mock = None
    if a.real_dsh:
        tc.parent.mkdir(parents=True)
        tc.symlink_to(Path(a.real_dsh).resolve() / "node_modules")
        mock = subprocess.Popen([sys.executable, str(pkg / "tests/sim/mock_api.py"), "18680", str(run / "simstate" / "api.jsonl")], env=env)
        env.update(DEEPSEEK_BASE_URL="http://127.0.0.1:18680/anthropic", NO_PROXY="127.0.0.1,localhost", no_proxy="127.0.0.1,localhost", HG9_MAX_AGENTS="4", HG9_MAX_IMPLEMENTERS="3")
        env.pop("HG9_SIM_APIERR")
        env.pop("HG9_AGENT_IDLE_MIN")
    else:
        (tc / ".bin").mkdir(parents=True)
        shutil.copy(pkg / "tests/sim/bin/dsh", tc / ".bin" / "dsh")
    env["HG9_SIM_DSHV"] = DEFAULTS["DSH_VERSION"]
    state = run / "state" / "campaign.json"
    out = open(box / "controller.log", "ab")

    class Adopted:
        """The controller that ./hg9 start left in the background, with the two methods of Popen used here."""
        def __init__(self):
            q = subprocess.run(["pgrep", "-f", "python3 -m forge run"], capture_output=True, text=True).stdout.split()
            self.pid = next((int(x) for x in q if os.path.realpath(f"/proc/{x}/cwd") == str(pkg)), 0)

        def poll(self):
            return None if self.pid and Path(f"/proc/{self.pid}/stat").exists() and Path(f"/proc/{self.pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z" else (0 if state.exists() and read().get("phases", {}).get("release", {}).get("status") == "done" else 1)

    kicked: list[int] = []

    def start(first=False):
        if first and a.kickoff:
            r = subprocess.run(["./kickoff.sh", "--force"], cwd=pkg, env=env, stdout=out, stderr=out, stdin=subprocess.DEVNULL)
            kicked.append(r.returncode)
            time.sleep(1)
            return Adopted()
        return subprocess.Popen([sys.executable, "-m", "forge", "run"], cwd=pkg, env=env, stdout=out, stderr=out, start_new_session=True)
    rnd = random.Random(a.seed or None)
    t0, p, tripped = time.time(), start(True), False
    early = halted = False
    kills = sorted(rnd.uniform(15, a.minutes * 60 * 0.45) for _ in range(a.kills))
    print("kills planned at " + ", ".join(f"{k:.0f} s" for k in kills))
    sensor = next((box / "sys").glob("devices/pci*/*/*/*/hwmon/hwmon3/temp3_input"))

    def read():
        try:
            return json.loads(state.read_text())
        except (OSError, ValueError):
            return {}

    def trip():
        sensor.write_text("91000\n")
        time.sleep(4)
        sensor.write_text("48000\n")
    while True:
        rc = p.poll()
        s = read()
        n = len(s.get("accepted", []))
        if rc is not None:
            if rc != 0 and time.time() - t0 < a.minutes * 60 + 300:
                print(f"controller ended with {rc}: started again, as systemd would")
                p = start()
            else:
                break
        lease = run / "gpu.lease.json"
        if n >= 1 and not tripped and lease.exists() and "gate" in lease.read_text():
            tripped = True
            print("injecting a thermal trip")
            threading.Thread(target=trip, daemon=True).start()
        if n >= 5 and not halted:
            halted = True
            print("the owner's watchdog latches HALT for 12 s")
            (box / "HALT").write_text("simulated: GPU0 lost\n")
            threading.Timer(12, (box / "HALT").unlink).start()
        if kills and time.time() - t0 > kills[0] and p.poll() is None:
            kills.pop(0)
            early |= s.get("phases", {}).get("research", {}).get("status") != "done"
            print(f"kill -9 of the controller at {time.time() - t0:.0f} s, {n} accepted, phases {({k: v['status'] for k, v in s.get('phases', {}).items()})}")
            for q in descendants(p.pid):
                try:
                    os.kill(q, signal.SIGKILL)
                except OSError:
                    pass
        if time.time() - t0 > a.minutes * 60 + 600:
            os.killpg(p.pid, signal.SIGKILL)
            print("TIMEOUT")
            break
        time.sleep(0.5)
    took = time.time() - t0
    s = read()
    first = {"tag": (s.get("release") or {}).get("tag"), "accepted": len(s.get("accepted", [])), "fresh": s.get("counters", {}).get("fresh")}
    hg9 = lambda *x: subprocess.run([str(pkg / "hg9"), *x], env=env, capture_output=True, text=True)
    cap1 = (run / "cap_w").read_text() if (run / "cap_w").exists() else ""
    port = (s.get("release") or {}).get("port", 0)

    def answers() -> bool:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2) as q:
                return q.status == 200
        except OSError:
            return False
    before = answers()
    sensor.write_text("91000\n")                  # heat while the finished server runs
    time.sleep(5)
    down = not answers()
    sensor.write_text("48000\n")
    t1 = time.time()
    while time.time() - t1 < 30 and not answers():
        time.sleep(0.5)
    guarded = before and down and answers() and (run / "cap_w").read_text() == "150"
    rb = hg9("rollback", "green/0000-baseline")
    rolled = rb.returncode == 0 and (run / "release/current").resolve().name == "green-0000-baseline"
    ex = hg9("extend", "0.025")
    t1 = time.time()
    while time.time() - t1 < 300 and (read().get("phases", {}).get("release", {}).get("status") != "done" or not (run / "release/current").resolve().name.startswith("v")):
        time.sleep(1)
    time.sleep(2)
    extended = read()
    served = (run / "simstate/host.json").read_text() if (run / "simstate/host.json").exists() else ""
    subprocess.run([str(pkg / "tests/sim/bin/sudo"), "-n", "hg9-root", "server", "stop"], env=env, capture_output=True)
    if mock:
        mock.terminate()
    s = read()
    git = lambda d, *x: subprocess.run(["git", "-C", str(d), *x], capture_output=True, text=True).stdout.strip()
    acc = [x["id"] for x in s.get("accepted", [])]
    st = {k: t["status"] for k, t in s.get("tickets", {}).items()}
    ev = (run / "state/events.jsonl").read_text()
    ok = True

    def check(name, good, detail=""):
        nonlocal ok
        ok &= bool(good)
        print(("PASS " if good else "FAIL ") + name + (f"  ({detail})" if detail else ""))
    ph = {k: v["status"] for k, v in s.get("phases", {}).items()}
    if a.kickoff:
        check("kickoff.sh started the campaign", kicked == [0], kicked)
    check("every phase finished", all(ph.get(k) == "done" for k in ("baseline", "research", "review", "documents", "build", "release")), ph)
    check("a failed step was healed", '"healed"' in ev)
    check("good tickets are accepted", {"DEC-01", "DEC-02", "DEC-03", "PF-01", "CFG-01"} <= set(acc), acc)
    why = lambda k: s["tickets"][k].get("why_closed", "")
    check("settings merge: later configuration tickets are measured, not conflicts", "slower" in why("CFG-02") and {"CFG-06", "CFG-07"} <= set(acc) and not any("conflict" in why(k) for k in st if k.startswith(("CFG", "HOST"))), why("CFG-02"))
    check("a host setting that helps is kept, the others are undone", "HOST-02" in acc and json.loads(served or "{}") == {"aspm": "performance"}, served)
    check("slower and lossy ones are not", st.get("DEC-04") == "rejected" and st.get("QNT-02") == "rejected" and st.get("CFG-02") == "rejected", {k: st.get(k) for k in ("DEC-04", "QNT-02", "CFG-02")})
    check("the lossy one fell to the KLD gate", "KLD" in s["tickets"]["QNT-02"].get("why_closed", ""), s["tickets"]["QNT-02"].get("why_closed", "")[:90])
    logs = {k: " ".join(x["msg"] for x in t["log"]) for k, t in s["tickets"].items()}          # a kill can swallow one injected fault, not all
    check("broken builds, review findings and failed correctness gates went back to their authors", any("sent back" in x for x in logs.values()) and any("gate return" in x for x in logs.values()),
          {k: ("sent back" in x) + ("gate return" in x) for k, x in logs.items() if "sent back" in x or "gate return" in x})
    rb_ev = [json.loads(x) for x in ev.splitlines() if '"rollback"' in x]
    audits = [json.loads(x)["msg"][:90] for x in ev.splitlines() if '"kind": "audit"' in x]
    check("a change that loses accuracy behind the gates is found by the audit, rolled back and refused", st.get("PF-05") == "rejected" and rb_ev and "accuracy" in why("PF-05"), rb_ev[0]["msg"] if rb_ev else (st.get("PF-05"), audits))
    sent = [x["msg"] for x in (json.loads(l) for l in ev.splitlines()) if x["kind"] == "ticket-accepted"]
    undone = {m.split()[0] for m in sent if m.split()[0] not in acc}
    check("its neighbours come back without it", undone == {"PF-05"} and {"QNT-01", "DEC-07"} <= set(acc) and not git(run / "engine", "ls-tree", "--name-only", "hg9/trunk", "sim/PF-05.json"), f"accepted once and gone in the end: {undone or 'none'}")
    check("thermal trip handled, cap lowered", s["counters"].get("thermal_trips", 0) >= 1 and '"power-cap"' in ev)
    caps = [int(l.split()[2]) for l in (run / "simstate/root.log").read_text().splitlines() if l.startswith("power-cap 0000:06")]
    kinds = [(json.loads(x)["kind"], json.loads(x)["t"]) for x in ev.splitlines()]
    a1, b1 = (next((t for k, t in kinds if k == w), "") for w in ("halt", "halt-cleared"))
    check("no gate result while the owner's HALT latch is set", a1 and b1 and not any(k in ("ticket-accepted", "audit") and a1 < t < b1 for k, t in kinds), f"{a1[11:19]} to {b1[11:19]}")
    check("power cap applied, never raised, remembered after the trip", caps[:1] == [170] and caps == sorted(caps, reverse=True) and cap1 == "160", caps)
    check("the finished server stops when a card is hot, cools down and comes back with a lower cap", guarded, (before, down, (run / "cap_w").read_text()))
    cli = (run / "simstate/cli.log").read_text() if (run / "simstate/cli.log").exists() else ""
    check("the agents' commands work", cli.count("rc 0") == 10 and all(x in cli for x in ("BUILD OK", "pp8192 tok/s", "PASS widths", "score ", "on-the-cards", "in-the-container", "parts: card 0", "decode_plain_toks", "CYDONIA campaign")), f"{cli.count('rc 0')} of 10")
    check("documents v2 exist, the lost contract was caught", "hg9 quick" in (pkg / "docs/agents.md").read_text() and "Revised by" in (pkg / "docs/spec.md").read_text())
    check("trunk is the last accepted state", git(run / "engine", "rev-parse", "hg9/trunk") == s.get("trunk"), s.get("trunk", "")[:12])
    check("tags exist", {"green/0000-baseline", "release/v1", "release/v2"} <= set(git(run / "engine", "tag").split()))
    check("the campaign is in git", int(git(pkg, "rev-list", "--count", "HEAD") or 0) > 20 and not git(pkg, "status", "--porcelain"), git(pkg, "rev-list", "--count", "HEAD") + " commits")
    check("release and report", (run / "release/current/run-server.sh").exists() and (pkg / "REPORT.md").exists() and (run / "release/v1/engine.bundle").exists() and "serving on" in str(s.get("release", {}).get("served")), s.get("release", {}).get("served"))
    check("rollback serves the old state", rolled, (rb.stdout + rb.stderr).strip()[-120:])
    check("extend goes on and releases again", ex.returncode == 0 and extended.get("releases") == ["v1", "v2"] and extended.get("phases", {}).get("release", {}).get("status") == "done" and len(extended.get("accepted", [])) >= first["accepted"] and extended["counters"].get("orchestrations", 0) >= 1,
          (ex.stdout + ex.stderr).strip().replace("\n", "; ")[-160:])
    check("the experts looked once more before the end", any(t["source"] == "fresh:kernel" for t in s["tickets"].values()) and first["fresh"] == 2, first["fresh"])
    if not a.real_dsh and not early:
        check("a hung agent was resumed", any("printed nothing" in p.read_text() for p in (run / "agents").glob("*verify*/prompt-*.md")))
    if a.kills:
        check("the controller survived kill -9", ev.count("campaign resumes") >= a.kills, f"{ev.count('campaign resumes')} restarts")
    check("no ticket was lost to git or the controller", not any("GitError" in t.get("why_closed", "") or "three times" in t.get("why_closed", "") for t in s["tickets"].values()))
    print(f"\n{'SIMULATION PASS' if ok else 'SIMULATION FAIL'} in {took:.0f} s, {s['usage'].get('total', {}).get('runs')} agent runs, {len(st)} tickets, {len(acc)} accepted. Sandbox: {box}")
    if ok and not a.keep:
        shutil.rmtree(box, ignore_errors=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
