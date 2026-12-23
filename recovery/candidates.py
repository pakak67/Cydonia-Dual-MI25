"""Prepare separate candidates without moving trunk or the installed release."""

import json
import subprocess as sp
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WT = ROOT / "run/wt"
BASE = "122e2793632fc2827ee2281e5d40e745d8cca97a"


def git(path, *args):
    return sp.check_output(
        ["git", "-C", path, "-c", "user.name=Codex", "-c", "user.email=codex@localhost", *args], text=True
    ).strip()


def add(name, env=None, depth="auto", source=None, row=False):
    tree = WT / ("recover-" + name)
    if tree.exists():
        if git(tree, "branch", "--show-current") != "recover/" + name:
            raise ValueError(tree)
        return
    git(ROOT / "run/engine", "worktree", "add", "-b", "recover/" + name, tree, BASE)
    config = tree / "hg9/config.json"
    c = json.loads(config.read_text())
    if row:
        del c["env"]["G9_SPLIT"]
        c["env"]["G9_RSPLIT"] = "1,0"
    c["env"].update(env or {})
    c["args"] = ["--mtp", str(depth)]
    config.write_text(json.dumps(c, indent=1) + "\n")
    git(tree, "commit", "-m", f"Recovery trial {name} on the MI25 stability branch", "--", "hg9/config.json")
    if source:
        git(tree, "cherry-pick", "-x", source)
    print(name, git(tree, "rev-parse", "--short", "HEAD"))


if __name__ == "__main__":
    add("layer-d4", depth=4)
    add("layer-d8", depth=8)
    add("layer-k22", {"G9_SPLIT": "1,0:22"})
    add("layer-k24", {"G9_SPLIT": "1,0:24"})
    add("row-b", {"G9_Q4_GRAPH": "0", "G9_HC_PF": "0"}, 0, row=True)
    add("row-c", {"G9_Q4_GRAPH": "0"}, 0, row=True)
    add("row-d", depth=0, row=True)
    add("row-e", row=True)
    add("dec01", {"G9_RS_BAL": "1"}, source="feb02ff", row=True)
    add("dec02", {"G9_RS_FFM_W": "1"}, source="4549f40", row=True)
    add("rate", {"G9_SPEC_RATE": "1"}, source="fdf0236", row=True)
    add("p2p", {"G9_RS_P2P": "2"}, source="7dd6ce5", row=True)
    # Numeric --mtp defaults to a different controller than auto.
    for depth in (4, 8):
        add(f"layer-fixed{depth}", {"G9_SPEC_ADAPT": "0"}, depth=depth)
    for n in (512, 768, 1024):
        add(f"layer-p{n}", {"G9_PCHUNK": str(n)})
