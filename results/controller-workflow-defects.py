#!/usr/bin/env python3
"""T-167: CPU-only reproduction of the controller review/adjudication and ready-queue defects.

Run from the package root:
    python3 results/controller-workflow-defects.py

No GPU, no network, no edits to forge/ or run/state/. Everything is done in
throw-away temp package/run directories; the real package is read only for
workflow/schemas, roles, reviews/r[12]-*.json and `git show` of the delivered
schema. Forge logging is silenced so the structured output stays readable.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.pop("HG9_RUN", None)
os.environ["HG9_SIM"] = "1"

from forge import agent as agent_mod  # noqa: E402
from forge import campaign  # noqa: E402
from forge import engine, gitx, report, schema, state as state_mod, tickets, util  # noqa: E402
from forge.agent import Runner  # noqa: E402
from forge.config import Config  # noqa: E402

# Keep the reproduction output clean: forge log() prints every state.event line.
for _m in (util, state_mod, campaign, agent_mod):
    if hasattr(_m, "log"):
        _m.log = lambda *a, **k: None


class FakeGpu:
    def __init__(self, cfg, state=None):
        self.cfg, self.state = cfg, state
        self.cards = []
        self.lease_path = cfg.run / "gpu.lease.json"
        self.hold = cfg.run / "HOLD"
        self.want = cfg.run / "gpu.want"

    def kill_ours(self):
        pass

    def waiters(self):
        return []


class FakeRunner:
    def __init__(self):
        self.cancel = threading.Event()
        self.live = {}


campaign.Gpu = FakeGpu  # Campaign.__init__ must not probe the sysfs GPUs


def make_pkg(tmp: Path) -> Path:
    pkg = tmp / "pkg"
    (pkg / "workflow" / "schemas").mkdir(parents=True)
    for f in (ROOT / "workflow" / "schemas").glob("*.json"):
        shutil.copy2(f, pkg / "workflow" / "schemas" / f.name)
    (pkg / "roles").mkdir()
    for f in (ROOT / "roles").glob("*.md"):
        shutil.copy2(f, pkg / "roles" / f.name)
    (pkg / "reviews").mkdir()
    for f in sorted((ROOT / "reviews").glob("r[12]-*.json")):
        shutil.copy2(f, pkg / "reviews" / f.name)
    return pkg


def make_campaign(pkg: Path):
    return campaign.Campaign(Config(pkg))


def add_ticket(camp, tid: str, title: str, kind: str = "measure", priority: float = 1.0, depends=None):
    t = {
        "id": tid, "title": title, "kind": kind, "lane": "quality", "exact": True,
        "expected_gain_pct": 0.0, "confidence": 0.1, "cost": "S",
        "why": "reproduction ticket for T-167, CPU-only", "how": "reproduction ticket for T-167, CPU-only",
        "accept": "reproduction prints the expected defect", "risks": "",
    }
    if depends:
        t["depends"] = depends
    if kind in ("config", "host"):
        t["config_patch"] = {"env": {"G9_REPRO": tid}}
    nid, why = camp.backlog.add(t, "T-167-repro", priority=priority)
    if nid != tid:
        raise RuntimeError(f"could not add {tid}: {nid} {why}")


def decision(i: int) -> dict:
    return {"title": f"Decision {i:02d}", "decision": "d" * 25, "because": "b" * 25, "overrules": ""}


def sub_ticket(sch: dict, pkg: Path) -> dict:
    ticket = json.loads((pkg / "workflow" / "schemas" / "ticket.json").read_text())

    def sub(x):
        if isinstance(x, dict):
            if x.get("$ticket"):
                return ticket
            return {k: sub(v) for k, v in x.items()}
        return [sub(v) for v in x] if isinstance(x, list) else x
    return sub(sch)


def old_schema(name: str, pkg: Path) -> dict:
    raw = subprocess.check_output(["git", "-C", str(ROOT), "show", f"a1fbcdc:workflow/schemas/{name}.json"], text=True)
    return sub_ticket(json.loads(raw), pkg)


def max_items(sch: dict, *keys: str) -> dict:
    p = sch.get("properties", {})
    return {k: p.get(k, {}).get("maxItems") for k in keys if k in p}


def stub_runner(camp, doc: dict):
    r = Runner(camp.cfg, camp.state, key="T-167-stub-key")
    prompts = []
    dirs = []

    def once(res, prompt, cwd, n, timeout, effort, extra_env):
        prompts.append(prompt)
        dirs.append(res.dir)
        util.atomic_write(res.dir / "out.json", json.dumps(doc, indent=1))
        res.text = "stub wrote out.json"
        res.session = res.session or "stub-session"
        return {"kind": "completed"}

    r._once = once
    camp.runner = r
    return r, prompts, dirs


# ---------------------------------------------------------------------------------------------------------------------
def section_a() -> None:
    print("== (a) adjudication/orchestration schema maxima: old file (a1fbcdc) vs current file ==")
    tmp = Path(tempfile.mkdtemp(prefix="t167-a-"))
    pkg = make_pkg(tmp)
    camp = make_campaign(pkg)
    ids = [f"T-{i:03d}" for i in range(1, 77)]
    for tid in ids:
        add_ticket(camp, tid, f"Schema reproduction ticket {tid}", "measure", priority=10.0)
    old_adj = old_schema("adjudication", pkg)
    new_adj = camp.schemas["adjudication"]
    print("old adjudication maxItems:", max_items(old_adj, "decisions", "backlog", "new_tickets"))
    print("new adjudication maxItems:", max_items(new_adj, "decisions", "backlog", "new_tickets"))
    open_ids = set(ids)

    def doc(n_backlog: int, n_dec: int) -> dict:
        return {"summary": "s" * 120, "decisions": [decision(i) for i in range(n_dec)],
                "backlog": [{"id": ids[i], "priority": 1 + (i % 99)} for i in range(n_backlog)]}

    print("\nbacklog cap vs campaign check (queued ids = 76):")
    for n in (70, 76):
        d = doc(n, 5)
        eo, en = schema.validate(d, old_adj), schema.validate(d, new_adj)
        miss = open_ids - {b["id"] for b in d["backlog"]}
        chk = [f"the backlog ranking misses {', '.join(sorted(miss)[:30])}"] if miss else []
        print(f"  backlog={n:2d} decisions=5 | old schema: {eo} | adjudicate check: {chk} | new schema: {en}")

    print("\ndecisions cap (backlog=70 for old schema so only decisions can fail; backlog=76 for new schema):")
    for n in (60, 66, 156):
        d_old, d_new = doc(70, n), doc(76, n)
        eo, en = schema.validate(d_old, old_adj), schema.validate(d_new, new_adj)
        print(f"  decisions={n:3d} | old schema: {eo} | new schema: {en}")
    print("  round-1 review findings (blocker+major): 66; rounds 1+2: 156 (counted from reviews/r[12]-*.json)")

    old_orch = old_schema("orchestrate", pkg)
    new_orch = camp.schemas["orchestrate"]
    print("\norchestrate maxItems old:", max_items(old_orch, "priorities", "drop", "new_tickets"),
          "new:", max_items(new_orch, "priorities", "drop", "new_tickets"))
    od = {"assessment": "a" * 90, "priorities": [{"id": tid, "priority": 1} for tid in ids],
          "drop": [{"id": ids[i], "why": "drop!"} for i in range(31)], "new_tickets": [], "stop": False}
    print("  orchestrate priorities=76 drop=31 | old schema:", schema.validate(od, old_orch),
          "| new schema:", schema.validate(od, new_orch))


# ---------------------------------------------------------------------------------------------------------------------
def section_b() -> None:
    print("\n== (b) Runner.run repairs=3 -> adjudicate raises -> design() documents without ADJUDICATION.md ==")
    all_ids = [f"T-{i:03d}" for i in range(1, 77)]
    doc = {"summary": "s" * 120, "decisions": [decision(i) for i in range(66)],
           "backlog": [{"id": tid, "priority": 1} for tid in all_ids]}

    # Fresh package with reviews r1/r2 and no reviews/adjudication.json; old schema snapshot loaded.
    tmp = Path(tempfile.mkdtemp(prefix="t167-b-old-"))
    pkg = make_pkg(tmp)
    camp = make_campaign(pkg)
    for tid in all_ids:
        add_ticket(camp, tid, f"Queued reproduction ticket {tid}", "measure", priority=10.0)
    camp.schemas["adjudication"] = old_schema("adjudication", pkg)
    camp.state.set_phase("research", "done", "already done in this reproduction")
    camp.baseline_ready.set()
    camp.commit = lambda *a, **k: None
    r, prompts, dirs = stub_runner(camp, doc)
    seen = {}

    def fake_documents():
        seen["called"] = True
        seen["adjudication_json"] = (pkg / "reviews" / "adjudication.json").exists()
        seen["adjudication_md"] = (pkg / "reviews" / "ADJUDICATION.md").exists()
        return "documents stub"

    camp.documents = fake_documents
    camp.design()
    resjson = json.loads((dirs[0] / "result.json").read_text())
    print("old-schema case (loaded schema snapshot: decisions<=60, backlog<=70):")
    print(f"  Runner.run attempts (initial + 3 repairs): {len(prompts)}")
    print(f"  attempt 2 prompt starts: {prompts[1].splitlines()[0]!r}")
    print(f"  result.json ok={resjson['ok']} reason={resjson['reason']!r}")
    print("  phases:", {k: v["status"] for k, v in camp.state.d["phases"].items()})
    print("  review phase note:", camp.state.d["phases"]["review"].get("note"))
    print("  documents called:", seen)
    print("  reviews/adjudication.json exists:", (pkg / "reviews" / "adjudication.json").exists(),
          "| reviews/ADJUDICATION.md exists:", (pkg / "reviews" / "ADJUDICATION.md").exists())

    # Fresh package, current schema (300/300): same 76-open backlog in the doc; but decisions=66 also fits;
    # separate check-failure run with only 70 backlog entries and 5 decisions.
    tmp2 = Path(tempfile.mkdtemp(prefix="t167-b-new-"))
    pkg2 = make_pkg(tmp2)
    camp2 = make_campaign(pkg2)
    for tid in all_ids:
        add_ticket(camp2, tid, f"Queued reproduction ticket {tid}", "measure", priority=10.0)
    camp2.state.set_phase("research", "done", "already done in this reproduction")
    camp2.baseline_ready.set()
    camp2.commit = lambda *a, **k: None
    r2, prompts2, dirs2 = stub_runner(camp2, doc)
    seen2 = {}

    def fake_documents2():
        seen2["called"] = True
        seen2["adjudication_json"] = (pkg2 / "reviews" / "adjudication.json").exists()
        seen2["adjudication_md"] = (pkg2 / "reviews" / "ADJUDICATION.md").exists()
        return "documents stub"

    camp2.documents = fake_documents2
    camp2.design()
    resjson2 = json.loads((dirs2[0] / "result.json").read_text())
    print("\nnew-schema case (backlog<=300, decisions<=300, doc has 76 backlog / 66 decisions):")
    print(f"  Runner.run attempts: {len(prompts2)} ok={resjson2['ok']} reason={resjson2['reason']!r}")
    print("  phases:", {k: v["status"] for k, v in camp2.state.d["phases"].items()})
    print("  documents called:", seen2)

    # Check failure under the new schema: 70 backlog entries cannot cover 76 queued ids.
    tmp3 = Path(tempfile.mkdtemp(prefix="t167-b-check-"))
    pkg3 = make_pkg(tmp3)
    camp3 = make_campaign(pkg3)
    for tid in all_ids:
        add_ticket(camp3, tid, f"Queued reproduction ticket {tid}", "measure", priority=10.0)
    camp3.baseline_ready.set()
    camp3.commit = lambda *a, **k: None
    doc70 = {"summary": "s" * 120, "decisions": [decision(i) for i in range(5)],
             "backlog": [{"id": tid, "priority": 1} for tid in all_ids[:70]]}
    r3, prompts3, dirs3 = stub_runner(camp3, doc70)
    res3 = r3.run("adjudicator", "adjudication-check-test",
                  "Adjudicate the review. " + "x" * 40, camp3.schemas["adjudication"],
                  cwd=pkg3 / "run" / "scratch", check=lambda d: [f"the backlog ranking misses {', '.join(sorted(set(all_ids) - {b['id'] for b in d['backlog']})[:30])}"])
    print("\ncurrent-schema check-failure case (70 backlog entries for 76 queued ids):")
    print(f"  Runner.run attempts: {len(prompts3)} ok={res3.ok} reason={res3.reason!r}")


# ---------------------------------------------------------------------------------------------------------------------
def section_c() -> None:
    print("\n== (c) ready tickets bypass adjudicate()/orchestrate() drops; missing depends ignored ==")
    tmp = Path(tempfile.mkdtemp(prefix="t167-c-"))
    pkg = make_pkg(tmp)
    camp = make_campaign(pkg)
    camp.commit = lambda *a, **k: None
    queued = [f"T-{i}" for i in range(901, 911)]
    for i, tid in enumerate(queued):
        add_ticket(camp, tid, f"Queued reproduction ticket {tid}", "measure", priority=float(50 - i))
    ready_specs = [("CFG-03", 60.0, "config", None), ("CFG-04", 70.0, "config", None),
                   ("HOST-02", 82.0, "host", None), ("T-139", 0.0, "config", ["R14-01"])]
    for tid, prio, kind, deps in ready_specs:
        add_ticket(camp, tid, f"Ready reproduction ticket {tid}", kind, priority=prio, depends=deps)
        camp.backlog.set(tid, status="ready", branch=f"t/{tid}", base="oldhead", commit="0" * 40)

    before = {tid: (camp.backlog.get(tid)["status"], camp.backlog.get(tid)["priority"]) for tid in [*queued, *[x[0] for x in ready_specs]]}
    backlog = []
    for i, tid in enumerate(queued):
        if tid == "T-902":
            backlog.append({"id": tid, "priority": 0, "keep": True, "note": "drop queued by priority 0"})
        elif tid == "T-903":
            backlog.append({"id": tid, "priority": 33, "keep": False, "note": "drop queued by keep:false"})
        elif tid == "T-901":
            backlog.append({"id": tid, "priority": 55, "keep": True, "note": "raise queued priority"})
        else:
            backlog.append({"id": tid, "priority": 30, "keep": True, "note": "keep queued"})
    backlog += [
        {"id": "CFG-03", "priority": 1, "keep": False, "note": "adjudicator asks to drop ready CFG-03"},
        {"id": "CFG-04", "priority": 1, "keep": True, "note": "adjudicator asks to re-rank ready CFG-04"},
        {"id": "HOST-02", "priority": 1, "keep": False, "note": "adjudicator asks to drop ready HOST-02"},
        {"id": "T-139", "priority": 5, "keep": False, "note": "adjudicator asks to drop ready T-139"},
    ]
    adj_doc = {"summary": "s" * 120, "decisions": [decision(i) for i in range(5)], "backlog": backlog, "new_tickets": []}
    stub_runner(camp, adj_doc)
    print("adjudicate(5):")
    print(" ", camp.adjudicate(5))
    for tid in [*queued, *[x[0] for x in ready_specs]]:
        t = camp.backlog.get(tid)
        print(f"  {tid:7s} before={before[tid]!s:24s} after=({t['status']!r}, {t['priority']!r})"
              + (f" depends={t.get('depends')}" if tid == "T-139" else ""))
    print("  missing dep R14-01 in backlog:", "R14-01" in camp.backlog.all)
    print("  ready tickets in backlog now:", [(t["id"], t["status"], t["priority"]) for t in camp.backlog.by_status("ready")])

    # Orchestrator: prompt contains ready tickets (campaign.py:800), apply loops filter status == queued (806-813).
    tmp2 = Path(tempfile.mkdtemp(prefix="t167-c-orch-"))
    pkg2 = make_pkg(tmp2)
    camp2 = make_campaign(pkg2)
    camp2.commit = lambda *a, **k: None
    for i, tid in enumerate(queued):
        add_ticket(camp2, tid, f"Queued reproduction ticket {tid}", "measure", priority=float(50 - i))
    for tid, prio, kind, deps in ready_specs:
        add_ticket(camp2, tid, f"Ready reproduction ticket {tid}", kind, priority=prio, depends=deps)
        camp2.backlog.set(tid, status="ready", branch=f"t/{tid}", base="oldhead", commit="0" * 40)
    orch_doc = {"assessment": "a" * 90,
                "priorities": [{"id": "CFG-03", "priority": 1}, {"id": "CFG-04", "priority": 2}, {"id": "T-901", "priority": 66}],
                "drop": [{"id": "HOST-02", "why": "no-op config"}, {"id": "T-139", "why": "dangling depends"}, {"id": "T-904", "why": "queued drop test"}],
                "new_tickets": [], "stop": False}
    stub_runner(camp2, orch_doc)
    camp2.orchestrate()
    print("\norchestrate():")
    for tid in ["T-901", "T-904", "CFG-03", "CFG-04", "HOST-02", "T-139"]:
        t = camp2.backlog.get(tid)
        print(f"  {tid:7s} status={t['status']!r:10s} priority={t['priority']!r}")

    # Dangling depends: Backlog.next ignores a dep id that is not in the backlog.
    tmp3 = Path(tempfile.mkdtemp(prefix="t167-c-dep-"))
    pkg3 = make_pkg(tmp3)
    camp3 = make_campaign(pkg3)
    add_ticket(camp3, "T-139", "Test q8_0 pure-VRAM KV release config", "config", priority=0.0, depends=["R14-01"])
    got = camp3.backlog.next(("config", "host"))
    print("\ndangling depends in Backlog.next:")
    print("  R14-01 present:", "R14-01" in camp3.backlog.all)
    print("  next(('config','host')) returned:", None if not got else (got["id"], got["depends"], got["status"]))


# ---------------------------------------------------------------------------------------------------------------------
def section_d() -> None:
    print("\n== (d) prebuild selection order is state-dict insertion order, not priority ==")
    tmp = Path(tempfile.mkdtemp(prefix="t167-d-"))
    pkg = make_pkg(tmp)
    camp = make_campaign(pkg)
    # Live ready order/priorities at 2026-12-21 01:50 UTC (run/state/campaign.json snapshot).
    live_ready = [("CFG-03", 60.0, "config"), ("CFG-04", 70.0, "config"), ("CFG-05", 55.0, "config"),
                  ("CFG-06", 88.0, "config"), ("CFG-07", 85.0, "config"), ("CFG-08", 87.0, "config"),
                  ("CFG-09", 62.0, "config"), ("CFG-10", 50.0, "config"), ("CFG-11", 52.0, "config"),
                  ("CFG-12", 48.0, "config"), ("HOST-02", 82.0, "host"), ("HOST-03", 58.0, "host"),
                  ("HOST-04", 56.0, "host"), ("T-107", 8.4, "config"), ("T-110", 1.7, "config"),
                  ("T-118", 64.0, "code"), ("T-120", 1.5, "config"), ("T-139", 0.0, "config")]
    for tid, prio, kind in live_ready:
        add_ticket(camp, tid, f"Live-order ready ticket {tid}", kind, priority=prio)
        camp.backlog.set(tid, status="ready", base="oldhead", branch=f"t/{tid}", commit="0" * 40)
    insertion = [(t["id"], t["priority"]) for t in camp.backlog.by_status("ready")]
    by_priority = sorted(insertion, key=lambda x: -x[1])
    print("  state insertion order (Backlog.by_status):", insertion)
    print("  priority-sorted order:                    ", by_priority)

    (camp.cfg.run / "PAUSE").write_text("T-167 reproduction\n")
    camp.gpu = FakeGpu(camp.cfg, camp.state)
    camp.runner = FakeRunner()
    camp.prebuild = lambda tid: None
    prebuild_order = []

    class FakeFuture:
        def done(self):
            return True

    class FakeExec:
        def __init__(self, max_workers=None, thread_name_prefix="", **kw):
            self.prefix = thread_name_prefix

        def submit(self, fn, *a, **k):
            if self.prefix == "build":
                prebuild_order.append(a[0] if a else None)
            return FakeFuture()

        def shutdown(self, wait=False, cancel_futures=False):
            pass

    orig_tpe, orig_head, orig_sleep, orig_status = (
        campaign.ThreadPoolExecutor, campaign.engine.trunk_head, campaign.util.sleep, campaign.report.write_status)
    campaign.ThreadPoolExecutor = FakeExec
    campaign.engine.trunk_head = lambda cfg_: "newhead"
    campaign.util.sleep = lambda sec: (_ for _ in ()).throw(campaign.Stopped())
    campaign.report.write_status = lambda camp_: None
    try:
        try:
            camp.build()
        except campaign.Stopped:
            pass
    finally:
        campaign.ThreadPoolExecutor, campaign.engine.trunk_head, campaign.util.sleep, campaign.report.write_status = (
            orig_tpe, orig_head, orig_sleep, orig_status)
    print("  prebuild submissions in first build() iteration (cap 3):", prebuild_order)
    print("  priority-sorted first 3:", [x[0] for x in by_priority[:3]])
    print("  priority of prebuilt:", {tid: camp.backlog.get(tid)["priority"] for tid in prebuild_order},
          "| skipped higher priorities:", [x[0] for x in by_priority[:3] if x[0] not in prebuild_order])


# ---------------------------------------------------------------------------------------------------------------------
def section_e() -> None:
    print("\n== (e) config-only candidate returns old trunk bin; accept moves trunk; next trunk_arm rebuilds ==")
    tmp = Path(tempfile.mkdtemp(prefix="t167-e-"))
    pkg = make_pkg(tmp)
    cfg = Config(pkg)
    repo = cfg.engine
    repo.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    gitx.git(repo, "checkout", "-q", "-b", engine.TRUNK)
    (repo / "hg9").mkdir()
    (repo / "hg9" / "config.json").write_text(json.dumps({"env": {"G9_RSPLIT": "0,1"}, "args": []}, indent=1) + "\n")
    (repo / "README.md").write_text("T-167 synthetic engine\n")
    gitx.commit_all(repo, "initial", ["."])
    h = engine.trunk_head(cfg)
    old_bin = cfg.builds / h[:12] / "bin"
    old_bin.mkdir(parents=True)
    for b in engine.BINS:
        (old_bin / b).write_text("old-bin-" + b)

    dev = cfg.worktrees / "cfgtest-dev"
    gitx.worktree_add(repo, dev, "t/cfgtest", h)
    (dev / "hg9" / "config.json").write_text(json.dumps({"env": {"G9_RSPLIT": "1,0"}, "args": []}, indent=1) + "\n")
    gitx.commit_all(dev, "CFG-TEST: config-only change", ["hg9/config.json"])
    branch_commit = gitx.head(dev)
    gitx.worktree_remove(repo, dev)

    arm, kind, detail = engine.candidate(cfg, None, "CFG-TEST", "t/cfgtest")
    print(f"  old trunk head: {h}")
    print(f"  branch commit:  {branch_commit}")
    print(f"  candidate arm.commit: {arm.commit}  kind={kind!r} detail={detail!r}")
    print(f"  candidate arm.bin: {arm.bin}")
    print(f"  arm.bin is under old trunk build dir: {arm.bin == old_bin}")
    print(f"  builds/<arm.commit[:12]>/bin exists before accept: {(cfg.builds / arm.commit[:12] / 'bin').exists()}")

    engine.advance_trunk(cfg, arm.commit, "green/9999-CFG-TEST", "T-167 synthetic config accept")
    new_head = engine.trunk_head(cfg)
    new_bin = cfg.builds / new_head[:12] / "bin"
    print(f"  after advance_trunk: hg9/trunk = {new_head}")
    print(f"  builds/<new_trunk[:12]>/bin exists right after accept: {new_bin.exists()}")
    print(f"  old bin still exists: {old_bin.exists()}")

    build_calls = []

    def fake_build(cfg_, gpu, tree, label, log_path=None, timeout=None):
        build_calls.append((str(tree), label))
        bd = tree / "build" / "bin"
        bd.mkdir(parents=True)
        for b in engine.BINS:
            (bd / b).write_text("rebuilt-" + b)
        return True, ""

    orig_build = engine.build
    engine.build = fake_build
    try:
        new_arm = engine.trunk_arm(cfg, None)
    finally:
        engine.build = orig_build
    print(f"  trunk_arm(new head) invoked build: {build_calls}")
    print(f"  new arm.bin now: {new_arm.bin} (exists={new_bin.exists()})")


if __name__ == "__main__":
    section_a()
    section_b()
    section_c()
    section_d()
    section_e()
