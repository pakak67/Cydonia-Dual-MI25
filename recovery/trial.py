"""One local engine, fixed public benchmark prompts, existing server timings."""

import hashlib
import json
import os
import socket
import subprocess as sp
import sys
import threading
import time
import urllib.request
from pathlib import Path
from types import SimpleNamespace

from guard import ROOT, require

sys.path.insert(0, str(ROOT))
from forge.bench import Server, prompts


def chat(server, out, mode):
    P = prompts(SimpleNamespace(root=ROOT))
    corpus = (ROOT / "bench/prompts/corpus.txt").read_text()

    def run(kind, i, j, m, n):
        a = Server.chat(server, m, n, timeout=240)
        text = a.pop("text")
        if kind == "warm":
            return
        pp = kind.startswith("pp")
        require(a["predicted_ms"] > 0 and (pp or a["predicted_n"] >= 24), "insufficient output")
        if pp:
            require(a["prompt_n"] > 0 and a["prompt_ms"] > 0, "no prefill timing")
        rate = 1000 * (a["prompt_n"] / a["prompt_ms"] if pp else a["predicted_n"] / a["predicted_ms"])
        row = dict(kind=kind, i=i, j=j, rate=rate, sha=hashlib.sha256(text.encode()).hexdigest(), **a)
        with (out / "samples.jsonl").open("a") as f:
            print(json.dumps(row), file=f)
        print(kind, i, j, round(rate, 2), flush=True)

    run("warm", 0, 0, [dict(role="user", content="Say hello.")], 16)
    full = mode == "full"
    for k in () if mode == "prefill" else ("code", "prose", "edit"):
        for i, p in enumerate(P[k]):
            for j in range(P["reps"] if full else 1):
                run(k, i, j, p["messages"], p["max_tokens"])
    for k, reps in (
        [("pp512", 4), ("pp2048", 4), ("pp8192", 2)]
        if full
        else [("pp512", 2), ("pp2048", 2), ("pp8192", 2)]
        if mode == "prefill"
        else [("pp2048", 1)]
    ):
        for j in range(reps):
            msg = f"[{j}-{k}] Reply with the word done.\n\n" + corpus[j * 64 : j * 64 + P["chars"][k]]
            run(k, 0, j, [dict(role="user", content=msg)], 2)


def mtp_arg(args):
    require("--mtp" in args, "missing --mtp argument")
    i = args.index("--mtp")
    require(i + 1 < len(args), "missing --mtp value")
    return args[i + 1]


def expected_mtp_depth(conf):
    depth = mtp_arg(conf["args"])
    env = conf["env"]
    if depth != "auto":
        return int(depth)
    if env.get("G9_MTP_JOINT") == "0":
        return 4
    if env.get("G9_SPEC_RATE") == "1":
        return 23
    return 6


def validate_config(conf, env):
    require(
        conf["ctx"] == 196608 and conf["env"]["G9_KV_HOST"] == "1" and conf["env"]["G9_QSA_QG"] == "24",
        "configuration changed",
    )
    depth = mtp_arg(conf["args"])
    require(
        not (depth == "auto" and "G9_SPEC_ADAPT" in conf["env"]),
        "G9_SPEC_ADAPT cannot be paired with --mtp auto",
    )
    require(
        not {k for k in env if k.startswith("G9_") and k not in conf["env"]},
        "unexpected G9 environment",
    )
    require(all(env.get(k) == v for k, v in conf["env"].items()), "config mismatch")


def wait_vram_idle(timeout=15.0, limit_bytes=32 << 20):
    paths = [Path(f"/sys/bus/pci/devices/0000:{b}:00.0/mem_info_vram_used") for b in ("06", "09")]
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if all(int(p.read_text().strip()) < limit_bytes for p in paths):
            return
        time.sleep(0.1)
    used = {p.parent.name: int(p.read_text().strip()) for p in paths}
    raise RuntimeError(f"VRAM did not settle before server startup: {used}")


def main():
    out = Path(os.environ["RECOVERY_OUTPUT"])
    mode = sys.argv[1]
    (out / "mode").write_text(mode)
    conf = json.loads(Path("hg9/config.json").read_text())
    validate_config(conf, os.environ)
    (out / "config.json").write_text(json.dumps(conf, indent=2))
    if mode in ("widths", "latency", "kld", "full"):
        from validate import tools

        tools("latency" if mode == "full" else mode, Path(sys.argv[2]).parent, out)
        if mode != "full":
            return
        wait_vram_idle()
    M = json.loads((ROOT / "run/models.json").read_text())["files"]
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    args = [
        sys.argv[2],
        M["main"]["path"],
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "--alias",
        "hg9",
        "--ctx",
        str(conf["ctx"]),
        *conf["args"],
        "--mtp-file",
        M["mtp"]["path"],
    ]
    log = out / "server.log"
    start = time.monotonic()
    with log.open("w") as f:
        proc = sp.Popen(args, stdout=f, stderr=f)
        try:
            while True:
                require(proc.poll() is None and time.monotonic() - start < 200, "server startup failed")
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2) as r:
                        if r.status == 200:
                            break
                except OSError:
                    time.sleep(0.5)
            s = log.read_text()
            expected_depth = expected_mtp_depth(conf)
            require(f"(ctx {conf['ctx']} a slot, 1 slots, mtp {expected_depth})" in s, "wrong ctx / MTP")
            if "G9_RS_P2P" in conf["env"]:
                require(s.count("writes its halves and flags into card") == 2, "symmetric P2P failed")
            if "G9_SPLIT" in conf["env"]:
                k = int(conf["env"]["G9_SPLIT"].split(":")[1])
                require(f"layers 0-{k - 1} on card 1, {k}-39" in s, "wrong cut")
            else:
                require("g9: row split:" in s, "wrong mode")
            print("ready", round(time.monotonic() - start, 1), flush=True)
            server = SimpleNamespace(port=port, log_path=log, gpu=SimpleNamespace(abort=threading.Event()))
            if mode in ("boundary", "extended"):
                from validate import boundary

                boundary(port, out, mode == "extended")
            elif mode == "gsm":
                from validate import gsm

                gsm(server, out)
            else:
                require(mode in ("screen", "full", "prefill"), "unknown mode")
                chat(server, out, mode)
            require(proc.poll() is None, "server exited early")
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=20)
            except sp.TimeoutExpired:
                proc.kill()
                proc.wait()
                raise


if __name__ == "__main__":
    main()
