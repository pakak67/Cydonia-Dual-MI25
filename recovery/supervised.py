"""One foreground test per invocation. Never starts a row test on a degraded path."""

import argparse
import json
import os
import re
import subprocess as sp
import sys

from candidates import BASE, WT, git
from guard import (
    FAULT,
    ROOT,
    aer,
    boot_id,
    health,
    links,
    read,
    require,
    require_full_link,
)

RESULT = ROOT / "results/recovery"
HG9 = ROOT / "bin/hg9"
HERE = ROOT / "recovery"
RATE115_TABLE = (
    "9.56,11.62,13.65,15.64,16.08,17.48,18.93,20.79,21.51,22.88,24.30,25.74,"
    "27.20,28.48,29.34,32.19,33.20,35.19,36.91,38.76,40.54,43.40,43.62,43.68"
)
STAGES = {
    "a": "base",
    "b": "row-b",
    "c": "row-c",
    "d": "row-d",
    "e": "row-e",
    "f": "p2p",
    "f0": "p2p-short",
    "dec01": "dec01",
    "dec02": "dec02",
    "rate": "rate",
    "rate115": "rate115",
}
MODES = ["boundary", "screen", "widths", "latency", "full", "kld", "gsm", "extended", "prefill"]
FLAGS = {
    "b": {"G9_Q4_GRAPH": "0", "G9_HC_PF": "0"},
    "c": {"G9_Q4_GRAPH": "0"},
    "f": {"G9_RS_P2P": "2"},
    "f0": {"G9_RS_P2P": "2", "G9_RS_P2P_LONG": "0"},
    "dec01": {"G9_RS_BAL": "1"},
    "dec02": {"G9_RS_FFM_W": "1"},
    "rate": {"G9_SPEC_RATE": "1"},
    "rate115": {"G9_SPEC_RATE": "1", "G9_SPEC_TABLE": RATE115_TABLE},
}


def verify_probe(log, samples):
    for i, bus in enumerate(("06", "09")):
        require(
            re.search(rf"^device {i} 0000:{bus}:00\.0 gfx900(:\S+)? cu=64$", log, re.M), "device mismatch"
        )
        for direction in ("H2D", "D2H"):
            rates = re.findall(rf"^0000:{bus}:00\.0 {direction} median ([0-9.]+) GB/s$", log, re.M)
            require(len(rates) == 1 and float(rates[0]) > 1.0, "transfer consistent with x1 or missing")
    require(len(samples) >= 3, "no loaded samples")
    for sample in samples:
        require_full_link(sample["links"])


def passed(folder):
    require(
        (folder / "passed").is_file() and read(folder / "boot") == boot_id(),
        f"missing pass this boot: {folder.name}",
    )
    require(
        json.loads(read(folder / "aer-after.json")) == json.loads(read(folder / "aer-before.json")) == aer(),
        "AER counters changed",
    )


def probe(label, env):
    tag = "link-" + label
    folder = RESULT / tag
    require(not folder.exists(), "probe ID already used")
    binary = ROOT / "run/recovery" / tag
    sp.run(
        [
            HG9,
            "cpu",
            "--",
            f'cd "{ROOT}" && "$ROCM_PATH/llvm/bin/clang++" -std=c++17 -O2 -D__HIP_PLATFORM_AMD__ -I"$ROCM_PATH/include" recovery/link.cpp -L"$ROCM_PATH/lib" -lamdhip64 -o "{binary}"',
        ],
        env=env,
        check=True,
    )
    health()
    with (RESULT / (tag + ".log")).open("x") as f:
        sp.run(
            [HG9, "gpu", "--max", "120", "--", "python3", HERE / "guard.py", tag, binary],
            env=env,
            check=True,
            stdout=f,
            stderr=sp.STDOUT,
        )
    verify(label)
    (folder / "verified").write_text(boot_id())
    print("Verified both loaded paths on this boot. No model started.")


def verify(label):
    folder = RESULT / ("link-" + label)
    passed(folder)
    samples = [json.loads(s) for s in read(folder / "monitor.jsonl").splitlines()]
    verify_probe(read(RESULT / ("link-" + label + ".log")), samples)
    require_full_link(links())
    journal = sp.check_output(
        ["journalctl", "-k", "-b", "--since=@" + str(int(samples[0]["time"])), "--no-pager"], text=True
    )
    require(not FAULT.search(journal), "kernel fault since probe")


def arm(stage):
    name = STAGES[stage]
    base = WT / "mi25-stability"
    wt = base if stage == "a" else WT / ("recover-" + name)
    require(not git(wt, "status", "--porcelain"), "dirty worktree")
    commit = git(wt, "rev-parse", "HEAD")
    git(wt, "merge-base", "--is-ancestor", BASE, commit)
    conf = json.loads(read(wt / "hg9/config.json"))
    expected = {"G9_QSA_QG": "24", "G9_KV_HOST": "1", **FLAGS.get(stage, {})}
    if stage == "a":
        expected["G9_SPLIT"] = "1,0:23"
    else:
        expected["G9_RSPLIT"] = "1,0"
    require(
        conf["env"] == expected
        and conf["ctx"] == 196608
        and conf["args"] == ["--mtp", "0" if stage in ("b", "c", "d") else "auto"],
        "unexpected stage configuration",
    )
    if stage in ("a", "b", "c", "d", "e"):
        git(wt, "diff", "--quiet", BASE, "--", ".", ":!hg9/config.json")
        binary_tree = base
        manifest = "\n".join(read(ROOT / "results/mi25-stability/verification.log").splitlines()[-6:])
    elif stage in ("f0", "rate115"):
        parent_name = "p2p" if stage == "f0" else "rate"
        parent_wt = WT / ("recover-" + parent_name)
        parent_commit = git(parent_wt, "rev-parse", "HEAD")
        git(wt, "diff", "--quiet", parent_commit, "--", ".", ":!hg9/config.json")
        binary_tree = parent_wt
        built = RESULT / ("build-" + parent_name + "-" + git(parent_wt, "rev-parse", "--short", "HEAD"))
        require(read(built / "commit") == parent_commit, "build mismatch")
        manifest = read(built / "sha256")
    else:
        binary_tree = wt
        built = RESULT / ("build-" + name + "-" + git(wt, "rev-parse", "--short", "HEAD"))
        require(read(built / "commit") == commit, "build mismatch")
        manifest = read(built / "sha256")
    sp.run(
        ["sha256sum", "-c", "-"],
        input=manifest + "\n",
        text=True,
        cwd=binary_tree,
        check=True,
        stdout=sp.DEVNULL,
    )
    return wt, binary_tree / "build/bin/g9-server", commit


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("label", help="unique supervised session ID")
    ap.add_argument("stage", choices=["probe", *STAGES])
    ap.add_argument("mode", choices=MODES, nargs="?", default="boundary")
    ap.add_argument("--trial", help="unique suffix for follow-up measurements")
    ap.add_argument("--yes", action="store_true", help="skip interactive TTY confirmation (owner-approved)")
    args = ap.parse_args()
    label, stage, mode = args.label, args.stage, args.mode
    require(re.fullmatch("[a-z0-9]+", label), "invalid session ID")
    os.chdir(ROOT)
    os.umask(0o077)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("G9_", "HG9_", "RECOVERY_"))}
    if stage == "probe":
        probe(label, env)
        return
    require_full_link(links())
    if not args.yes:
        require(sys.stdin.isatty() and sys.stdout.isatty(), "foreground operator required")
    require(read(RESULT / ("link-" + label) / "verified") == boot_id(), "missing verified probe")
    verify(label)
    wt, server, commit = arm(stage)
    prereq = {
        "b": "a",
        "c": "b",
        "d": "c",
        "e": "d",
        "f": "e",
        "f0": "f",
        "dec01": "e",
        "dec02": "e",
        "rate": "e",
        "rate115": "rate",
    }
    prior = prereq.get(stage)
    if mode != "boundary" or args.trial:
        prior = stage
    if prior:
        prev = RESULT / f"{label}-{prior}-boundary"
        passed(prev)
        require(read(prev / "commit") == arm(prior)[2], "prior stage changed")
    tag = f"{label}-{stage}-{mode}"
    if args.trial:
        require(re.fullmatch("[a-z0-9-]+", args.trial), "invalid trial ID")
        tag += "-" + args.trial
    require(not (RESULT / tag).exists(), "trial exists")
    if not args.yes:
        require(input(f"Owner-supervised test {tag}. Type the trial ID to begin: ").strip() == tag, "cancelled")
    verify(label)
    health()
    env["HG9_WT"] = str(wt)
    limit = "2400" if mode in ("extended", "kld", "gsm") else "600"
    sp.run(
        [
            HG9,
            "gpu",
            "--max",
            limit,
            "-e",
            "RECOVERY_STRICT=1",
            "--",
            "python3",
            "-u",
            HERE / "guard.py",
            tag,
            "python3",
            "-u",
            HERE / "trial.py",
            mode,
            server,
        ],
        cwd=wt,
        env=env,
        check=True,
    )
    verify(label)
    (RESULT / tag / "commit").write_text(commit + "\n")


if __name__ == "__main__":
    main()
