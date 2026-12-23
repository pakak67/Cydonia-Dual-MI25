"""Summarize local HELIOS Qwen4 evidence. No GPU, server, writes or network."""

import argparse
import json
import math
import re
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULT = ROOT / "results/recovery"
F0 = "1113f239c04dd740c31a46d64733d139dd292ddb"
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "recovery"))
import report  # noqa: E402

TURN = re.compile(
    r"slot 0: waited [\d.]+ s, read ([\d.]+) s, wrote ([\d.]+) s: "
    r"prompt (\d+) \((\d+) reused\), (\d+) generated \([^)]+\), [\d.]+ tok/s, sampled\b"
)
REWIND = re.compile(r"slot 0 reads (\d+) of (\d+) tokens: .*?from token (\d+) on")


def sampled(path):
    """Single-slot sampled requests only. The logs round read and write to 10 ms."""
    data = path.read_text()
    turns = []
    for read, write, n, reused, generated in TURN.findall(data):
        fresh = int(n) - int(reused)
        if fresh < 0:
            raise ValueError("Reused tokens exceed prompt length")
        turns.append((float(read), float(write), fresh, int(generated)))
    if not turns or len(turns) != len(re.findall(r"slot \d+: waited", data)):
        raise ValueError(f"Expected a complete single-slot sampled log in {path.name}")
    reads, writes, fresh, tokens = map(sum, zip(*turns))
    if min(reads, writes) <= 0:
        raise ValueError("No measurable read or write time")
    large = [r for r, _, n, _ in turns if n > 8192]
    # Admission estimates, before the final MTP and checkpoint validity checks.
    gaps = [int(at) - (int(n) - int(need)) for need, n, at in REWIND.findall(data)]
    return {
        "turns": len(turns),
        "generated": tokens,
        "fresh_prompt_tokens": fresh,
        "read_s": round(reads, 2),
        "write_s": round(writes, 2),
        "decode_tok_s": round(tokens / writes, 2),
        "decode_share_of_read_write_pct": round(100 * writes / (reads + writes), 2),
        "over_8192_fresh_turns": len(large),
        "over_8192_fresh_share_of_read_pct": round(100 * sum(large) / reads, 2),
        "27_to_49_fresh_turns": sum(27 <= n <= 49 for _, _, n, _ in turns),
        "logged_long_divergences": len(gaps),
        "common_prefix_beyond_planned_reuse_tokens": sum(gaps),
    }


def compare(paths):
    """Keep the recovery scorer and show speed, output and work differences separately."""
    result = report.compare(paths)
    lengths = []
    for path in paths:
        rows = report.samples(path)
        lengths.append({(r["kind"], r["i"], r["j"]): r["prompt_n"] for r in rows})
    changed = sum(any(row[key] != lengths[0][key] for row in lengths) for key in lengths[0])
    return {
        "trials": result["trials"],
        "gain_pct": round(100 * result["gain"], 3),
        "log_se_x100": round(100 * result["se"], 3),
        "change_pct": {k: round(100 * v, 3) for k, v in result["fractional_changes"].items()},
        "speed_pass": result["speed_pass"],
        "output_differences": result["output_differences"],
        "prompt_n_differences": changed,
    }


def reference():
    def trials(*arms):
        return [RESULT / ("s01-" + arm) for arm in arms]

    final = trials("a-full-fin1", "f0-full-fin1", "f0-full-fin2", "a-full-fin2")
    head = trials("f-full-h1a1", "f0-full-h1b1", "f0-full-h1b2", "f-full-h1a2")
    control = final[1:3]
    for path in control:
        if (path / "commit").read_text().strip() != F0:
            raise ValueError("Unexpected F0 reference")
    rows = [report.samples(p) for p in control]
    if report.signatures(rows[0]) != report.signatures(rows[1]):
        raise ValueError("F0 reference outputs differ")
    metrics = [report.medians(rs) for rs in rows]
    for values, path in zip(metrics, control):
        values["plain"] = 1000 / json.loads((path / "latency.json").read_text())["1"]
    mean = {k: statistics.mean(m[k] for m in metrics) for k in report.WEIGHTS}
    counts = {}
    for kind in ("pp512", "pp2048", "pp8192"):
        lengths = sorted({r["prompt_n"] for run in rows for r in run if r["kind"] == kind})
        counts[kind] = {
            "prompt_n": lengths,
            "estimated_chunks_before_last_token": {
                str(limit): sorted({math.ceil((n - 1) / limit) for n in lengths})
                for limit in (1024, 1152, 1536, 1792, 2048)
            },
        }
    return {
        "reference_commit": F0,
        "F0_final_mean_of_two_trial_rates": {k: round(v, 2) for k, v in mean.items()},
        "gain_needed_for_1250_pct": {k: round(100 * (1250 / mean[k] - 1), 2)
                                     for k in ("pp2048", "pp8192")},
        "fresh_prompts": counts,
        "F0_vs_all_P2P": compare(head),
        "F0_vs_layer": compare(final),
        "sampled_logs": {name: sampled(RESULT / name)
                         for name in ("soak-boot1/server.log", "qwen4-f0-dsh.log")},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--compare", type=Path, nargs="+", help="4 or 8 full trial directories in ABBA order")
    modes.add_argument("--sampled", type=Path, help="One single-slot sampled server log")
    args = parser.parse_args()
    if args.compare:
        output = compare([p.resolve() for p in args.compare])
    elif args.sampled:
        output = sampled(args.sampled)
    else:
        output = reference()
    print(json.dumps(output, indent=2))
