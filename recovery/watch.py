"""One-shot, local watcher of Codex's five-hour usage for this window."""

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "run/recovery"


def usage(line):
    # Never log or forward any conversation data.
    if b'"token_count"' not in line:
        return None
    try:
        entry = json.loads(line)
        event = entry.get("payload", {})
        if entry.get("type") != "event_msg" or event.get("type") != "token_count":
            return None
        limits = event.get("rate_limits") or {}
        primary = limits.get("primary") or {}
        if limits.get("limit_id") == "codex" and primary.get("window_minutes") == 300:
            used = float(primary["used_percent"])
            if 0 <= used <= 100:
                return used, int(primary["resets_at"])
    except (ValueError, TypeError, KeyError):
        pass
    return None


def trigger(record, reset, now):
    return bool(record and record[1] == reset and now < reset and record[0] >= 80)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("session", type=Path)
    ap.add_argument("reset", type=int)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    path = args.session.resolve(strict=True)
    if not path.is_relative_to(Path.home() / ".codex/sessions") or path.suffix != ".jsonl":
        raise ValueError("Expected local session telemetry")
    seen = None
    with path.open("rb") as f:
        while time.time() < args.reset:
            while True:
                pos = f.tell()
                line = f.readline()
                if not line.endswith(b"\n"):
                    f.seek(pos)
                    break
                value = usage(line)
                if value and value[1] == args.reset:
                    seen = value
            if seen:
                state = {"remaining": 100 - seen[0], "reset": args.reset, "threshold": 20}
                if args.check:
                    print(state)
                    return
                target = WORK / "watch.json"
                tmp = target.with_suffix(".tmp")
                tmp.write_text(json.dumps(state))
                tmp.replace(target)
                if trigger(seen, args.reset, time.time()):
                    print("20% threshold reached. Handing off to Flash.", flush=True)
                    subprocess.run(
                        [sys.executable, str(ROOT / "recovery/foreman.py"), str(args.reset)],
                        cwd=ROOT,
                        check=True,
                    )
                    return
            elif args.check:
                raise ValueError("No matching five-hour window")
            time.sleep(5)
    print("Window expired without a threshold event")


if __name__ == "__main__":
    os.umask(0o077)
    main()
