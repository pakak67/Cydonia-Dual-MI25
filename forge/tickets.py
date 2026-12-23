"""The backlog. Tickets come from the seed list, the scouts, the reviewers and the orchestrator; only the gates close one as accepted."""
from __future__ import annotations

import json
import re
from pathlib import Path

from .schema import validate
from .util import now, read_json

OPEN = ("queued", "implementing", "ready", "gating")
CLOSED = ("accepted", "rejected", "failed", "dropped", "done")
COST_H = {"S": 1.0, "M": 2.5, "L": 6.0}


def load_schemas(root: Path) -> dict:
    """The schema files, with {"$ticket": true} replaced by the ticket schema."""
    d = root / "workflow" / "schemas"
    ticket = read_json(d / "ticket.json")

    def sub(x):
        if isinstance(x, dict):
            if x.get("$ticket"):
                return ticket
            return {k: sub(v) for k, v in x.items()}
        return [sub(v) for v in x] if isinstance(x, list) else x
    return {p.stem: sub(read_json(p)) for p in d.glob("*.json")}


class Backlog:
    def __init__(self, cfg, state, schemas: dict):
        self.cfg, self.state, self.schemas = cfg, state, schemas

    @property
    def all(self) -> dict[str, dict]:
        return self.state.d["tickets"]

    def get(self, tid: str) -> dict:
        return self.all[tid]

    def value(self, t: dict) -> float:
        """Expected gain per hour, as a 0..100 priority, for tickets nobody ranked."""
        g = max(0.0, float(t["expected_gain_pct"])) * float(t["confidence"])
        return round(min(99.0, 12 * g / COST_H[t["cost"]]), 1)

    def add(self, t: dict, source: str, priority: float | None = None) -> tuple[str | None, str]:
        """Returns (id, "") or (None, why not)."""
        errs = validate(t, self.schemas["ticket"])
        if errs:
            return None, "; ".join(errs[:3])
        with self.state.lock:
            norm = lambda s: re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()
            for o in self.all.values():
                if norm(o["title"]) == norm(t["title"]):
                    return None, f"same title as {o['id']} ({o['status']})"
            if t["kind"] in ("config", "host") and not t.get("config_patch"):
                return None, "a config or host ticket needs config_patch"
            for o in self.all.values():
                if t.get("config_patch") and o.get("config_patch") == t["config_patch"]:
                    return None, f"same configuration as {o['id']} ({o['status']})"
            if t["kind"] == "quant" and not self.cfg.LANE_QUANT:
                return None, "the quant lane is off (LANE_QUANT=0)"
            tid = t.get("id") if t.get("id") and re.match(r"^[A-Z][A-Z0-9]*-\d{1,4}[a-z]?$", t["id"]) and t["id"] not in self.all else None
            if not tid:
                n = self.state.d["counters"].get("ticket_no", 100) + 1
                while f"T-{n}" in self.all:
                    n += 1
                self.state.d["counters"]["ticket_no"] = n
                tid = f"T-{n}"
            rec = {**t, "id": tid, "source": source, "status": "queued", "created": now(), "log": []}
            rec["priority"] = self.value(t) if priority is None else priority
            self.all[tid] = rec
            self.state.save()
        self.state.event("ticket", f"{tid} added by {source}: {t['title']} (priority {rec['priority']})")
        return tid, ""

    def set(self, tid: str, **kw) -> None:
        with self.state.lock:
            self.all[tid].update(kw)
            self.state.save()

    def note(self, tid: str, msg: str) -> None:
        with self.state.lock:
            self.all[tid]["log"].append({"t": now(), "msg": msg[:4000]})
            self.state.save()

    def close(self, tid: str, status: str, why: str) -> None:
        self.note(tid, f"{status}: {why}")
        self.set(tid, status=status, closed=now(), why_closed=why[:4000])
        self.state.event("ticket-" + status, f"{tid} {self.get(tid)['title']}: {why[:300]}")

    def by_status(self, *status: str) -> list[dict]:
        return [t for t in self.all.values() if t["status"] in status]

    def next(self, kinds: tuple[str, ...], early_only: bool = False) -> dict | None:
        """The best queued ticket whose dependencies are settled. early_only: the ports that need no design decision."""
        for t in sorted(self.by_status("queued"), key=lambda t: (-t["priority"], t["created"])):
            if t["kind"] not in kinds or (early_only and not t.get("early")):
                continue
            wait = dead = None
            for d in t.get("depends", []):
                o = self.all.get(d)
                if o is None:
                    continue
                if o["status"] in OPEN:
                    wait = d
                elif o["status"] not in ("accepted", "done"):
                    dead = d
            if dead:
                self.close(t["id"], "dropped", f"it depends on {dead}, which was {self.all[dead]['status']}")
                continue
            if not wait:
                return t
        return None

    def reset_interrupted(self) -> None:
        """After a restart: work in flight goes back to the last safe step."""
        for t in self.by_status("implementing", "gating", "ready"):
            back = "ready" if t["status"] in ("gating", "ready") and t.get("branch") else "queued"
            self.note(t["id"], f"restart: {t['status']} -> {back}")
            self.set(t["id"], status=back)

    def brief(self, t: dict) -> dict:
        """What the orchestrator and the reviewers see of a ticket."""
        b = {k: t.get(k) for k in ("id", "title", "kind", "lane", "status", "priority", "expected_gain_pct", "confidence", "cost", "exact", "source") if t.get(k) is not None}
        if t.get("gate"):
            g = t["gate"]
            b["gate"] = {k: g.get(k) for k in ("accept", "why", "score_pct", "by_metric_pct") if k in g}
        if t.get("why_closed"):
            b["why_closed"] = t["why_closed"][:600]
        if t.get("lessons"):
            b["lessons"] = t["lessons"][:6]
        return b

    def brief_all(self, status=None) -> str:
        ts = sorted(self.all.values(), key=lambda t: -t["priority"])
        return json.dumps([self.brief(t) for t in ts if not status or t["status"] in status], indent=1, ensure_ascii=False)
