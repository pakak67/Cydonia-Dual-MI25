"""Isolated supervised runner for Qwen4 F0 optimization candidates (PLAN.md §1, §3, §4).

Leaves recovery/supervised.py untouched while preserving every guard, manifest,
ancestry, config, boot, AER, watchdog, link, timeout, and hg9 lease invariant.
"""

import argparse
import hashlib
import json
import os
import re
import subprocess as sp
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "recovery"))

from candidates import WT, git  # noqa: E402
from guard import (  # noqa: E402
    FAULT,
    aer,
    boot_id,
    health,
    links,
    read,
    require,
    require_full_link,
)
import supervised  # noqa: E402

RESULT = ROOT / "results/recovery"
HG9 = ROOT / "bin/hg9"
HERE = ROOT / "recovery"
Q4DIR = Path(__file__).resolve().parent

F0_COMMIT = "1113f239c04dd740c31a46d64733d139dd292ddb"
F0_ENV = {
    "G9_QSA_QG": "24",
    "G9_KV_HOST": "1",
    "G9_RSPLIT": "1,0",
    "G9_RS_P2P": "2",
    "G9_RS_P2P_LONG": "0",
}

# Explicit registry of Qwen4 candidates branched from F0 (1113f23).
# kind="config": diff from F0 must contain ONLY hg9/config.json; reuses verified F0 parent binary.
# kind="source": requires its own recovery/build.sh manifest in results/recovery/build-<wt>-<short>.
CANDIDATES = {
    # Control (for coding workload / profiling comparison against F0)
    "f0": {"wt": "p2p-short", "kind": "config", "extra_env": {}, "prereq": None},
    # First pass · configuration only (PLAN.md §3; pc1536 & pc1792 permanently rejected after 09:00.0 SQC faults)
    "hc4": {"wt": "hc4", "kind": "config", "extra_env": {"G9_HC_CS": "4"}, "prereq": "f0"},
    "pc1152": {"wt": "pc1152", "kind": "config", "extra_env": {"G9_PCHUNK": "1152"}, "prereq": "f0"},
    "pmin40": {"wt": "pmin40", "kind": "config", "extra_env": {"G9_MTP_PMIN": "0.40"}, "prereq": "f0"},
    "pmin60": {"wt": "pmin60", "kind": "config", "extra_env": {"G9_MTP_PMIN": "0.60"}, "prereq": "f0"},
    "lm5": {"wt": "lm5", "kind": "config", "extra_env": {"G9_LM9_P2": "5"}, "prereq": "f0"},
    "long32": {"wt": "long32", "kind": "config", "extra_env": {"G9_TS_LONG": "32"}, "prereq": "f0"},
    "rt64": {"wt": "rt64", "kind": "config", "extra_env": {"G9_ROUTER_T": "64"}, "prereq": "f0"},
    "sv64": {"wt": "sv64", "kind": "config", "extra_env": {"G9_SPEC_VOCAB": "65536"}, "prereq": "f0"},
    "sv32": {"wt": "sv32", "kind": "config", "extra_env": {"G9_SPEC_VOCAB": "32768"}, "prereq": "f0"},
    "att32": {"wt": "att32", "kind": "config", "extra_env": {"G9_ATTN_PF_MB": "32"}, "prereq": "f0"},
    # Second pass · source changes (opt-in switches, off by default in source)
    "qsa24": {"wt": "qsa24", "kind": "source", "extra_env": {"G9_PF_QSA24": "1"}, "prereq": "f0"},
    "mtp-last": {"wt": "mtp-last", "kind": "source", "extra_env": {"G9_MTP_PF_LAST": "1"}, "prereq": "f0"},
    "mtph": {"wt": "mtph", "kind": "source", "extra_env": {"G9_RS_MTPH": "1"}, "prereq": "f0"},
    "fb2h": {"wt": "fb2h", "kind": "source", "extra_env": {"G9_ROW_D2H": "1"}, "prereq": "f0"},
    "up64": {"wt": "up64", "kind": "source", "extra_env": {"G9_HC_UP64": "1"}, "prereq": "f0"},
    "rsgdn": {"wt": "rsgdn", "kind": "source", "extra_env": {"G9_RS_GDN": "1"}, "prereq": "f0"},
    # Combined verified safe finalist (hc4 + mtp-last + mtph, default G9_PCHUNK=1024, +0.0 GB VRAM)
    "q4-safe": {
        "wt": "q4-safe",
        "kind": "source",
        "extra_env": {
            "G9_HC_CS": "4",
            "G9_MTP_PF_LAST": "1",
            "G9_RS_MTPH": "1",
        },
        "prereq": "f0",
    },
}

MODES = ["boundary", "screen", "prefill", "widths", "latency", "full", "kld", "gsm", "extended", "coding"]


def expected_env(name):
    require(name in CANDIDATES, f"unregistered candidate: {name}")
    return {**F0_ENV, **CANDIDATES[name]["extra_env"]}


def sha256_file(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_manifest(binary_tree, manifest):
    tree = Path(binary_tree)
    lines = [line.strip() for line in manifest.splitlines() if line.strip()]
    require(bool(lines), "empty sha256 manifest")
    for line in lines:
        parts = line.split(None, 1)
        require(len(parts) == 2, f"malformed sha256 manifest line: {line}")
        expected, rel = parts[0], parts[1].lstrip("*")
        target = tree / rel
        require(target.is_file(), f"missing manifest file: {rel}")
        actual = sha256_file(target)
        require(actual == expected, f"sha256 mismatch for {rel}: got {actual} want {expected}")


def arm_candidate(name, wt_root=WT, result_root=RESULT):
    require(name in CANDIDATES, f"unregistered candidate: {name}")
    spec = CANDIDATES[name]
    wt = wt_root / ("recover-" + spec["wt"])
    require(wt.is_dir(), f"missing worktree: {wt}")
    require(not git(wt, "status", "--porcelain"), f"dirty worktree: {wt.name}")
    commit = git(wt, "rev-parse", "HEAD")
    git(wt, "merge-base", "--is-ancestor", F0_COMMIT, commit)

    conf = json.loads(read(wt / "hg9/config.json"))
    exp = expected_env(name)
    require(
        conf.get("env") == exp
        and conf.get("ctx") == 196608
        and conf.get("args") == ["--mtp", "auto"],
        f"unexpected candidate configuration for {name}: got {conf.get('env')} want {exp}",
    )

    if spec["kind"] == "config":
        # Diff from F0 must touch ONLY hg9/config.json.
        git(wt, "diff", "--quiet", F0_COMMIT, "--", ".", ":!hg9/config.json")
        parent_wt = wt_root / "recover-p2p"
        parent_commit = git(parent_wt, "rev-parse", "HEAD")
        parent_short = git(parent_wt, "rev-parse", "--short", "HEAD")
        built = result_root / f"build-p2p-{parent_short}"
        require(read(built / "commit") == parent_commit, "parent build commit mismatch")
        manifest = read(built / "sha256")
        binary_tree = parent_wt
    else:
        short = git(wt, "rev-parse", "--short", "HEAD")
        built = result_root / f"build-{spec['wt']}-{short}"
        require(built.is_dir(), f"missing build record: {built.name}")
        require(read(built / "commit") == commit, "candidate build commit mismatch")
        manifest = read(built / "sha256")
        binary_tree = wt

    verify_manifest(binary_tree, manifest)
    return wt, binary_tree / "build/bin/g9-server", commit


def require_prereq(label, name, mode, trial_suffix, wt_root=WT, result_root=RESULT):
    spec = CANDIDATES[name]
    prior = spec["prereq"]
    if mode != "boundary" or trial_suffix:
        prior = name if name != "f0" else "f0"
    if not prior:
        return
    prev = result_root / f"{label}-{prior}-boundary"
    supervised.passed(prev)
    if prior == "f0":
        expected_commit = F0_COMMIT
    else:
        expected_commit = arm_candidate(prior, wt_root=wt_root, result_root=result_root)[2]
    require(read(prev / "commit") == expected_commit, f"prior stage {prior} commit changed")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("label", help="qualified boot session ID (e.g. s01)")
    ap.add_argument("candidate", choices=sorted(CANDIDATES))
    ap.add_argument("mode", choices=MODES, nargs="?", default="boundary")
    ap.add_argument("--trial", help="unique suffix for follow-up measurements")
    ap.add_argument("--yes", action="store_true", help="skip interactive TTY confirmation (owner-approved)")
    ap.add_argument("--dry-run", action="store_true", help="verify candidate, prereq, and links without launching GPU")
    args = ap.parse_args()

    label, cand, mode = args.label, args.candidate, args.mode
    require(re.fullmatch("[a-z0-9]+", label), "invalid session ID")
    os.chdir(ROOT)
    os.umask(0o077)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("G9_", "HG9_", "RECOVERY_"))}

    require_full_link(links())
    require(read(RESULT / ("link-" + label) / "verified") == boot_id(), "missing verified probe for this boot")
    supervised.verify(label)
    wt, server, commit = arm_candidate(cand)
    require_prereq(label, cand, mode, args.trial)

    tag = f"{label}-{cand}-{mode}"
    if args.trial:
        require(re.fullmatch("[a-z0-9-]+", args.trial), "invalid trial ID")
        tag += "-" + args.trial
    require(not (RESULT / tag).exists(), f"trial exists: {tag}")

    if args.dry_run:
        print(json.dumps({"tag": tag, "wt": str(wt), "server": str(server), "commit": commit, "mode": mode}, indent=2))
        return

    if not args.yes:
        require(sys.stdin.isatty() and sys.stdout.isatty(), "foreground operator required")
        require(input(f"Owner-supervised test {tag}. Type the trial ID to begin: ").strip() == tag, "cancelled")

    supervised.verify(label)
    health()
    env["HG9_WT"] = str(wt)
    limit = "2400" if mode in ("extended", "kld", "gsm", "coding") else "600"
    runner = Q4DIR / "coding_suite.py" if mode == "coding" else HERE / "trial.py"
    cmd = (
        ["python3", "-u", str(runner), str(server)]
        if mode == "coding"
        else ["python3", "-u", str(runner), mode, str(server)]
    )
    sp.run(
        [HG9, "gpu", "--max", limit, "-e", "RECOVERY_STRICT=1", "--", "python3", "-u", str(HERE / "guard.py"), tag, *cmd],
        cwd=wt,
        env=env,
        check=True,
    )
    supervised.verify(label)
    (RESULT / tag / "commit").write_text(commit + "\n")


if __name__ == "__main__":
    main()
