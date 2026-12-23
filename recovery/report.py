"""Read completed data only. Summarize exploratory runs or score a full ABBA."""

import csv
import json
import math
import statistics as st
import sys
from collections import Counter, defaultdict
from pathlib import Path

from guard import ROOT, read, require

sys.path.insert(0, str(ROOT))
from forge.bench import WEIGHTS, score

RESULT = ROOT / "results/recovery"


def samples(p):
    require((p / "passed").exists() and (p / "commit").exists(), "incomplete " + p.name)
    require(read(p / "aer-before.json") == read(p / "aer-after.json"), "AER change")
    return [json.loads(s) for s in read(p / "samples.jsonl").splitlines()]


def medians(rows):
    groups = defaultdict(list)
    for r in rows:
        require(math.isfinite(r["rate"]) and r["rate"] > 0, "invalid measurement")
        groups[r["kind"]].append(r["rate"])
    return {k: st.median(v) for k, v in groups.items()}


def signatures(rows):
    return {(r["kind"], r["i"], r["j"]): (r["sha"], r["predicted_n"], r["finish"]) for r in rows}


def screen(prefix, count):
    data = []
    for n in range(1, count + 1):
        p = RESULT / f"{prefix}-{n:02d}"
        rows = samples(p)
        c = json.loads(read(p / "config.json"))
        if n == 1:
            ref = signatures(rows)
        sig = signatures(rows)
        require(len(rows) == len(sig) == 6 and sig.keys() == ref.keys(), "incomplete screening data")
        rec = dict(
            trial=p.name,
            commit=read(p / "commit")[:7],
            cut=c["env"]["G9_SPLIT"],
            mtp=c["args"][1],
            adapt=c["env"].get("G9_SPEC_ADAPT", "default"),
            chunk=c["env"].get("G9_PCHUNK", "default"),
            mismatches=sum(sig[k] != ref[k] for k in sig),
        )
        rec.update({k: round(v, 2) for k, v in medians(rows).items()})
        data.append(rec)
    with (RESULT / (prefix + ".csv")).open("w") as f:
        w = csv.DictWriter(f, fieldnames=list(data[0]))
        w.writeheader()
        w.writerows(data)


def judge(pairs):
    require(len(pairs) >= 2, "at least two ABBA pairs required")
    values = [s for s, _ in pairs]
    require(all(math.isfinite(s) for s in values), "non-finite score")
    avg = st.mean(values)
    se = st.stdev(values) / math.sqrt(len(values))
    by = {k: math.expm1(st.mean(p[1][k] for p in pairs)) for k in WEIGHTS}
    return dict(
        gain=math.expm1(avg),
        se=se,
        pairs=len(pairs),
        fractional_changes=by,
        speed_pass=avg >= math.log1p(0.005) and avg > se and min(by.values()) >= -0.01,
    )


def compare(paths):
    require(
        len(paths) in (4, 8) and len(set(paths)) == len(paths),
        "four or eight distinct full ABBA directories required",
    )
    ids = []
    metrics = []
    times = []
    sigs = []
    boots = []
    for p in paths:
        rows = samples(p)
        require(read(p / "mode") == "full", "expected full trials")
        require(
            Counter(r["kind"] for r in rows) == dict(code=6, prose=6, edit=3, pp512=4, pp2048=4, pp8192=2),
            "missing samples",
        )
        m = medians(rows)
        latency = json.loads(read(p / "latency.json"))
        require(set(map(int, latency)) == set(range(1, 25)) and min(latency.values()) > 0, "bad widths")
        m["plain"] = 1000 / latency["1"]
        metrics.append(m)
        boots.append(read(p / "boot"))
        ids.append((read(p / "commit"), read(p / "config.json")))
        times.append(float(read(p / "passed")))
        sigs.append(signatures(rows))
    require(times == sorted(times) and len(set(boots)) == 1, "trials out of order or from different boots")
    arm_a, arm_b = ids[0], ids[1]
    require(arm_a != arm_b, "expected two distinct arms in ABBA order")
    pairs = []
    for base in range(0, len(paths), 4):
        require(
            ids[base] == arm_a
            and ids[base + 1] == arm_b
            and ids[base + 2] == arm_b
            and ids[base + 3] == arm_a,
            "expected two distinct arms in ABBA order",
        )
        pairs.extend([score(metrics[base], metrics[base + 1]), score(metrics[base + 3], metrics[base + 2])])
    require(all(len(s) == 25 and s.keys() == sigs[0].keys() for s in sigs), "unmatched prompts")
    result = judge(pairs)
    result["output_differences"] = sum(any(s[k] != sigs[0][k] for s in sigs) for k in sigs[0])
    result["trials"] = [p.name for p in paths]
    result["metrics"] = metrics
    return result


if __name__ == "__main__":
    if len(sys.argv) > 1:
        print(json.dumps(compare([Path(s) for s in sys.argv[1:]]), indent=2))
    else:
        screen("screen", 8)
        if (RESULT / "pp-05/commit").exists():
            screen("pp", 5)
