"""git merge driver for hg9/config.json: merges settings, not lines, so two tickets that each add a setting never conflict.
usage (git calls it): mergeconf.py BASE OURS THEIRS   writes the result over OURS; exit 1 leaves a normal conflict.
A setting both sides changed keeps OURS, or THEIRS with HG9_MERGE_PREFER=theirs (the gate: the candidate's value is the one under test)."""
import json
import os
import sys

NO = object()


def groups(args: list) -> dict:
    """["--a", "1", "--b"] -> {"--a": ["1"], "--b": []}"""
    out: dict = {}
    k = ""
    for a in args:
        if a.startswith("-") or not out:
            k = a
            out[k] = []
        else:
            out[k].append(a)
    return out


def pick(b, o, t, theirs: bool):
    if o == t or t == b:
        return o
    if o == b:
        return t
    if isinstance(o, dict) and isinstance(t, dict):
        return merge(b if isinstance(b, dict) else {}, o, t, theirs)
    if isinstance(o, list) and isinstance(t, list) and all(isinstance(x, str) for x in o + t):
        m = merge(groups(b) if isinstance(b, list) else {}, groups(o), groups(t), theirs)
        return [x for k, v in m.items() for x in (k, *v)]
    return t if theirs else o


def merge(b: dict, o: dict, t: dict, theirs: bool = False) -> dict:
    out = {}
    for k in [*o, *(k for k in t if k not in o)]:
        v = pick(b.get(k, NO), o.get(k, NO), t.get(k, NO), theirs)
        if v is not NO:
            out[k] = v
    return out


def main(argv: list) -> int:
    try:
        b, o, t = (json.loads(open(p, encoding="utf-8").read() or "{}") for p in argv[:3])
    except (OSError, ValueError):
        return 1
    with open(argv[1], "w", encoding="utf-8") as f:
        f.write(json.dumps(merge(b, o, t, os.environ.get("HG9_MERGE_PREFER") == "theirs"), indent=1, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
