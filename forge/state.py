"""Campaign state: one JSON file, saved after every change, so a crash or a reboot resumes where it stopped."""
from __future__ import annotations

import json
import threading
from pathlib import Path

from .util import iso, log, now, read_json, write_json


class State:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.events = self.path.with_name("events.jsonl")
        self.lock = threading.RLock()
        self.d: dict = read_json(self.path, None) or {
            "created": now(), "phases": {}, "tickets": {}, "order": [], "counters": {}, "usage": {}, "accepted": [],
            "metrics": {}, "flags": {}, "notes": [],
        }

    def save(self) -> None:
        with self.lock:
            write_json(self.path, self.d)

    def event(self, kind: str, msg: str = "", **data) -> None:
        with self.lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.events, "a", encoding="utf-8") as f:
                f.write(json.dumps({"t": iso(), "kind": kind, "msg": msg, **data}, ensure_ascii=False) + "\n")
        log(f"[{kind}] {msg}")

    # phases: pending -> running -> done | failed | skipped
    def phase(self, name: str) -> str:
        return self.d["phases"].get(name, {}).get("status", "pending")

    def set_phase(self, name: str, status: str, note: str = "") -> None:
        with self.lock:
            p = self.d["phases"].setdefault(name, {})
            p["status"] = status
            p.setdefault("started", now())
            if status in ("done", "failed", "skipped"):
                p["ended"] = now()
            if note:
                p["note"] = note
            self.save()
        self.event("phase", f"{name}: {status}" + (f" ({note})" if note else ""))

    def flag(self, k: str, v=None):
        with self.lock:
            if v is None:
                return self.d["flags"].get(k)
            self.d["flags"][k] = v
            self.save()
            return v

    def count(self, k: str, by: int = 1) -> int:
        with self.lock:
            self.d["counters"][k] = self.d["counters"].get(k, 0) + by
            self.save()
            return self.d["counters"][k]

    def add_usage(self, role: str, u: dict) -> None:
        with self.lock:
            for key in ("total", role):
                a = self.d["usage"].setdefault(key, {"runs": 0, "input": 0, "cached": 0, "output": 0, "usd": 0.0})
                a["runs"] += 1
                for k in ("input", "cached", "output"):
                    a[k] += int(u.get(k, 0))
                a["usd"] = round(a["usd"] + float(u.get("usd", 0)), 4)
            self.save()
