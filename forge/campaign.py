"""The campaign: bring-up and research side by side, review, documents, the build loop, the release.

The controller is plain code. It decides order, limits, gates, merges and the end; agents write findings, reviews, documents
and code, and every one of their outputs is checked before it has an effect."""
from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import threading
import time
import traceback
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

from . import bench, engine, gguf, gitx, host, profiler, release, report, util
from .agent import ApiDown, Runner
from .gpu import Gpu, Watchdog, rootctl
from .state import State
from .tickets import Backlog, load_schemas
from .util import STOP, Stopped, log, now, read_json, write_json

DOCS = ["build-plan.md", "spec.md", "directive.md", "decisions.md", "agents.md", "workflow.md", "orchestrator.md", "kickoff.md"]
EXPERTS = ["hardware", "kernel", "engine", "quantization", "workflow"]
AUTHORS = {"engine": ["spec.md"], "kernel": ["build-plan.md"], "hardware": ["directive.md"], "workflow": ["workflow.md", "orchestrator.md", "agents.md", "kickoff.md"]}
IMPLEMENTER = {"decode": "implementer-kernel", "prefill": "implementer-kernel", "spec": "implementer-engine", "quant": "implementer-quant", "host": "implementer-engine",
               "quality": "implementer-engine", "infra": "implementer-engine"}


class Campaign:
    def __init__(self, cfg):
        self.cfg = cfg
        cfg.run.mkdir(parents=True, exist_ok=True)
        util.set_log_file(cfg.logs / "forge.log")
        self.state = State(cfg.run / "state" / "campaign.json")
        self.schemas = load_schemas(cfg.root)
        self.backlog = Backlog(cfg, self.state, self.schemas)
        self.gpu = Gpu(cfg, self.state)
        self.runner: Runner | None = None
        self.baseline_ready, self.design_ready = threading.Event(), threading.Event()
        self.baseline_failed = threading.Event()
        self.repo_lock = threading.RLock()
        self.gate_lock = threading.Lock()
        self.last_error = ""
        self.gate_ended = now()
        if "deadline" not in self.state.d:
            self.state.d["deadline"] = now() + cfg.DEADLINE_HOURS * 3600
            self.state.save()

    # ---- time --------------------------------------------------------------------------------------------------------
    @property
    def deadline(self) -> float:
        return self.state.d["deadline"]

    def build_until(self) -> float:
        return self.deadline - self.cfg.RELEASE_RESERVE_HOURS * 3600

    # ---- git: the campaign repository --------------------------------------------------------------------------------
    def commit(self, msg: str, paths: list[str] | None = None) -> None:
        with self.repo_lock:
            try:
                gitx.commit_all(self.cfg.root, msg, paths)
            except gitx.GitError as e:
                log(f"campaign commit: {e}")

    def put(self, rel: str, text_or_obj) -> Path:
        p = self.cfg.root / rel
        if isinstance(text_or_obj, str):
            util.atomic_write(p, text_or_obj if text_or_obj.endswith("\n") else text_or_obj + "\n")
        else:
            write_json(p, text_or_obj)
        return p

    # ---- steps that must work, with a healer -------------------------------------------------------------------------
    def step(self, name: str, fn, contract: str, heals: int = 4):
        """Runs fn(); when it fails, an agent with full shell access gets the error and the contract, then fn() runs again."""
        k = 0
        while True:
            try:
                r = fn()
                if k:
                    self.state.event("healed", f"{name} works after {k} repair(s)")
                return r
            except Stopped:
                raise
            except ApiDown:
                raise
            except Exception as e:
                err = f"{type(e).__name__}: {e}"
                self.last_error = f"{name}: {err[:600]}"
                self.state.event("step-failed", f"{name}: {err[:500]}")
                k += 1
                if k > heals or now() > self.build_until():
                    raise
                if self.runner is None:
                    util.sleep(5)
                    continue
                task = (f"A step of the campaign controller failed on this machine. Make it work.\n\n**Step:** {name}\n\n**What must be true afterwards:** {contract}\n\n"
                        f"**Attempt {k} of {heals}. Error:**\n\n```\n{err[-6000:]}\n```\n\n```\n{traceback.format_exc()[-2500:]}\n```\n\n"
                        f"Logs: `{self.cfg.logs}`. Package: `{self.cfg.root}`. Run directory: `{self.cfg.run}`. The controller runs the step again as soon as you finish.")
                self.runner.run("healer", f"heal-{name}-{k}", task, self.schemas["heal"], cwd=self.cfg.run, timeout=5400)

    # ---- bring-up (no judgement needed, so no agent unless something breaks) -----------------------------------------
    def bringup(self) -> None:
        c, g = self.cfg, self.gpu
        try:
            if self.state.phase("baseline") == "done":
                self.baseline_ready.set()
                return
            self.state.set_phase("baseline", "running")
            g.clear("campaign start")
            dl = ThreadPoolExecutor(2)
            models = dl.submit(lambda: self.step("models", lambda: host.ensure_models(c), "the three model files listed in forge/host.py MODEL_FILES exist on this machine with the right sha256, registered in run/models.json"))
            self.step("container images", lambda: host.ensure_images(c, g), f"`docker image inspect {c.BUILD_IMAGE}` works for this user, or run/runtime.json names a native ROCm that can build gfx900 code")
            arm = self.step("baseline build", lambda: engine.trunk_arm(c, g), "the engine trunk (branch hg9/trunk in run/engine) builds for gfx900 in the build container, all five binaries")
            models.result()
            self.put("results/ceilings.json", self.step("ceilings", lambda: gguf.ceilings(bench.model_path(c, "main")), "the GGUF header parses"))
            base = dl.submit(lambda: self.step("KLD reference", lambda: host.ensure_kldbase(c, g), "run/kld holds llama.cpp's log-probs for the fixed text"))

            def first_light():
                ok, why = g.healthy()
                if not ok:
                    raise RuntimeError(f"the GPUs are not healthy: {why}")
                logs = c.logs / "baseline"
                with g.lease("baseline", 5400, gate=True):
                    ok, why = bench.gate_api(c, g, arm, logs)
                    if not ok:
                        raise RuntimeError(f"g9-api-test: {why}")
                    w_ok, w_why = bench.gate_widths(c, g, arm, logs)
                    runs = [bench.measure(c, g, arm, f"baseline-{i}", logs) for i in range(3)]
                return {"widths_ok": w_ok, "widths": w_why, "runs": runs}
            fl = self.step("first light", first_light, "the unmodified engine loads Qwen4 on both cards, passes g9-api-test and answers the benchmark prompts", heals=8)
            base.result()

            def base_kld():
                with g.lease("baseline-kld", 4800, gate=True):
                    return [bench.kld(c, g, arm, c.logs / "baseline") for _ in range(2)]
            kl, kl2 = self.step("baseline KLD", base_kld, "g9-kld runs against the llama.cpp reference in both modes")

            def base_acc():
                with g.lease("baseline-gsm8k", 3600, gate=True):
                    return bench.gsm8k(c, g, arm, c.logs / "baseline")
            acc = self.step("baseline accuracy", base_acc, "the GSM8K items run on the baseline server")
            m = merge_runs(fl["runs"])
            self.state.d["metrics"] = {"baseline": m, "trunk": m, "baseline_kld": kl, "trunk_kld": kl, "baseline_gsm8k": acc, "audited_gsm8k": acc,
                                       "baseline_widths": [fl["widths_ok"], fl["widths"]], "baseline_commit": arm.commit,
                                       # does the unmodified engine repeat itself? If not, "the same text" and "the same KLD" cannot be asked of a candidate
                                       "texts_stable": all(r["texts"] == fl["runs"][0]["texts"] for r in fl["runs"]), "kld_stable": kl == kl2}
            self.state.d["trunk"] = arm.commit
            gitx.tag(c.engine, "green/0000-baseline", arm.commit, "the unmodified fork, gated on this rig")
            self.state.d["audited"] = "green/0000-baseline"
            self.state.save()
            self.put("results/baseline.json", {**self.state.d["metrics"], "runs": fl["runs"]})
            release.stage(self, arm, "baseline")
            self.profile(arm)
            self.put("results/BASELINE.md", report.baseline_md(self))
            self.commit("baseline: measured, gated and staged as the first release")
            self.state.set_phase("baseline", "done", f"plain {m['plain']:.1f}, code {m['code']:.1f}, pp2048 {m['pp2048']:.0f} tok/s")
            self.baseline_ready.set()
        except Stopped:
            raise
        except Exception as e:
            self.state.set_phase("baseline", "failed", f"{type(e).__name__}: {str(e)[:400]}")
            self.last_error = f"baseline: {e}"
            self.baseline_failed.set()

    def profile(self, arm) -> None:
        d = self.cfg.run / "profile" / arm.commit[:12]
        try:
            with self.gpu.lease("profile", 4200, gate=True):
                profiler.packet(self.cfg, self.gpu, arm, d)
            for f in ("profile.json", "PROFILE.md"):
                if (d / f).exists():
                    (self.cfg.root / "results" / "profile").mkdir(parents=True, exist_ok=True)
                    shutil.copy(d / f, self.cfg.root / "results" / "profile" / f)
            self.commit(f"profile of {arm.commit[:12]}")
        except Stopped:
            raise
        except Exception as e:
            log(f"profile: {e}")

    # ---- research, review, documents ---------------------------------------------------------------------------------
    def design(self) -> None:
        try:
            again = False                        # a phase that failed before a restart and works now: what follows it is done again
            for name, fn in (("research", self.research), ("review", self.review), ("documents", self.documents)):
                if self.state.phase(name) in ("done", "skipped") and not again:
                    continue
                again |= self.state.phase(name) == "failed"
                self.state.set_phase(name, "running")
                try:
                    note = fn() or ""
                    self.state.set_phase(name, "done", note)
                except (Stopped, ApiDown):
                    raise
                except Exception as e:      # the shipped v1 documents and the seed backlog are complete: go on with them
                    log(traceback.format_exc())
                    self.state.set_phase(name, "failed", f"{type(e).__name__}: {str(e)[:300]}; going on with what there is")
        except ApiDown as e:
            self.state.event("api-down", f"gave up waiting: {e}")
            self.state.flag("no_agents", "1")
        finally:
            self.design_ready.set()

    def swarm(self, jobs: list[dict]) -> list:
        """Runs agents side by side; returns their results in order."""
        with ThreadPoolExecutor(max_workers=max(1, min(len(jobs), self.cfg.MAX_AGENTS))) as ex:
            fs = [ex.submit(self.runner.run, **j) for j in jobs]
            out = []
            err = None
            for f in fs:
                try:
                    out.append(f.result())
                except (Stopped, ApiDown) as e:
                    err = e
                    out.append(None)
            if err:
                raise err
            return out

    def ref_note(self) -> str:
        c = self.cfg
        r = [f"- Package (documents, sources, research, results): `{c.root}`", f"- Engine repository, branch `hg9/trunk`: `{c.engine}` (read it; never edit it in place)"]
        for n in ("ninfer-all", "mi-scream"):
            if (c.run / "ref" / n / ".git").exists():
                r.append(f"- Clone of {n} at the pinned commit: `{c.run / 'ref' / n}`")
        r.append(f"- Upstream ruby-gfx906 2.1.3 is branch `upstream-pin` in the engine repository (`git -C {c.engine} show upstream-pin:PATH`)")
        return "\n".join(r)

    def clone_refs(self) -> None:
        lock = read_json(self.cfg.root / "sources" / "SOURCES.lock.json", {}) or {}
        for s in lock.get("repos", []):
            if not s.get("clone"):
                continue
            d = self.cfg.run / "ref" / s["name"]
            if (d / ".git").exists():
                continue
            d.parent.mkdir(parents=True, exist_ok=True)
            p = subprocess.run(["git", "clone", "-q", "--filter=blob:none", s["url"], str(d)], capture_output=True, text=True, timeout=1800, stdin=subprocess.DEVNULL)
            if p.returncode == 0:
                subprocess.run(["git", "-C", str(d), "checkout", "-q", s["commit"]], capture_output=True, timeout=900)
            else:
                log(f"clone {s['name']}: {p.stderr[-200:]} (its digest in sources/digests is used instead)")
                shutil.rmtree(d, ignore_errors=True)
        log("remotes: " + engine.fetch_remotes(self.cfg))

    def research(self) -> str:
        c = self.cfg
        self.clone_refs()
        self.put("results/host.json", host.host_snapshot(c, self.gpu))
        scouts = read_json(c.root / "workflow" / "scouts.json")["scouts"]
        scouts = [s for s in scouts if not s.get("flag") or getattr(c, s["flag"])]
        done = {s["id"] for s in scouts if (c.root / "research" / f"{s['id']}.json").exists()}
        jobs = []
        for s in scouts:
            if s["id"] in done:
                continue
            w = c.run / "scratch" / s["id"]
            w.mkdir(parents=True, exist_ok=True)
            task = (f"You are scout **{s['id']}: {s['title']}**.\n\n**Question.** {s['question']}\n\n**Read first.**\n" + "\n".join(f"- {x}" for x in s["read"]) +
                    f"\n\n**Deliver.** {s['deliver']}\n\n**Where things are.**\n{self.ref_note()}\n- Your scratch directory: `{w}`\n- Facts of this machine, read a moment ago: `{c.root}/results/host.json`\n\n"
                    f"Set `scout` to \"{s['id']}\".")
            jobs.append(dict(role="scout", label=f"scout-{s['id']}", task=task, schema=self.schemas["research"], cwd=w, timeout=s.get("minutes", 90) * 60))
        self.state.event("swarm", f"research: {len(jobs)} scouts")
        for s, r in zip([x for x in scouts if x["id"] not in done], self.swarm(jobs)):
            if r and r.data and r.ok:
                self.put(f"research/{s['id']}.json", r.data)
        self.commit("research: scout reports")
        reports = {s["id"]: read_json(c.root / "research" / f"{s['id']}.json") for s in scouts}
        reports = {k: v for k, v in reports.items() if v}
        if len(reports) < max(3, len(scouts) // 2):
            raise RuntimeError(f"only {len(reports)} of {len(scouts)} scouts delivered")
        self.verify(reports)
        n = self.synthesis(reports)
        return f"{len(reports)} scouts, {n} tickets proposed"

    def verify(self, reports: dict) -> None:
        """Other agents check the claims that would steer work, against the source they cite."""
        c = self.cfg
        if (c.root / "research" / "verification.json").exists():
            return
        claims = [{"ref": f"{k}#{i}", **{q: f[q] for q in ("claim", "evidence", "kind", "confidence")}} for k, v in reports.items() for i, f in enumerate(v["findings"]) if f["applies_to_gfx900"]]
        claims.sort(key=lambda x: -x["confidence"])
        chunks = [claims[i::6] for i in range(6)]
        jobs = []
        for i, ch in enumerate(x for x in chunks if x):
            w = c.run / "scratch" / f"verify-{i}"
            w.mkdir(parents=True, exist_ok=True)
            jobs.append(dict(role="verifier", label=f"verify-{i}", schema=self.schemas["verify"], cwd=w, timeout=90 * 60,
                             task=f"Check these {min(len(ch), 40)} claims. Use `ref` as given.\n\n```json\n{json.dumps(ch[:40], indent=1, ensure_ascii=False)}\n```\n\n**Where things are.**\n{self.ref_note()}"))
        out = {}
        for r in self.swarm(jobs):
            if r and r.ok:
                for x in r.data["checked"]:
                    out[x["ref"]] = x
        self.put("research/verification.json", out)
        self.commit("research: claims checked against their sources")

    def synthesis(self, reports: dict) -> int:
        c = self.cfg
        ver = read_json(c.root / "research" / "verification.json", {}) or {}
        added = 0
        for k, v in reports.items():                     # every proposed ticket enters the backlog; the reviewers rank or drop them
            for t in v.get("tickets", []):
                tid, _ = self.backlog.add({**t, "id": ""}, f"research:{k}")
                added += bool(tid)
        doc = c.root / "research" / "RESEARCH.md"

        def check(_):
            return [] if doc.exists() and doc.stat().st_size > 4000 else [f"{doc} is missing or too short"]
        bad = [r for r, x in ver.items() if x["verdict"] in ("wrong", "overstated")]
        r = self.runner.run("synthesizer", "synthesis", (
            f"Write `{doc}` from the scout reports in `{c.root}/research/*.json` and the checks in `{c.root}/research/verification.json`.\n\n"
            f"{len(reports)} reports, {len(ver)} claims checked, not standing: {', '.join(bad[:60]) or 'none'}.\n\n{self.ref_note()}\n\nEdit only that file."),
            self.schemas["doc"], cwd=c.root, timeout=75 * 60, check=check)
        if not r.ok:
            self.put("research/RESEARCH.md", report.research_fallback(reports, ver))
        self.commit("research: synthesis")
        return added

    def packet(self) -> str:
        """What reviewers, writers and the orchestrator are told about the state of things."""
        c, s = self.cfg, self.state.d
        L = [self.ref_note()]
        for f, t in (("research/RESEARCH.md", "Research"), ("results/BASELINE.md", "Baseline on this rig"), ("results/profile/PROFILE.md", "Profile on this rig"),
                     ("results/ceilings.json", "Ceilings from the model file"), ("results/host.json", "Machine facts")):
            if (c.root / f).exists():
                L.append(f"- {t}: `{c.root / f}`")
        if s["metrics"].get("trunk"):
            L.append("\n" + report.metrics_table(self))
        else:
            L.append("\nThe baseline is not measured yet. Say so where you depend on it.")
        return "\n".join(L)

    def review(self) -> str:
        c = self.cfg
        t0 = now()
        while not self.baseline_ready.is_set() and not self.baseline_failed.is_set() and now() - t0 < 8 * 3600:
            util.sleep(2 if c.sim else 20)                # the experts should judge with this rig's numbers in hand
        docs = "\n".join(f"- `{c.root}/docs/{d}`" for d in DOCS)
        rounds = {}
        for rnd in (1, 2):
            jobs, who = [], []
            for e in EXPERTS:
                f = c.root / "reviews" / f"r{rnd}-{e}.json"
                if f.exists():
                    rounds[(rnd, e)] = read_json(f)
                    continue
                w = c.run / "scratch" / f"review-{e}"
                w.mkdir(parents=True, exist_ok=True)
                task = f"You are the **{e}** reviewer, round {rnd}. Set `reviewer` to \"{e}\".\n\n**Documents under review**\n{docs}\n\n**State**\n{self.packet()}\n\n"
                if rnd == 2:
                    others = "\n".join(f"- `{c.root}/reviews/r1-{o}.json`" for o in EXPERTS if o != e)
                    task += ("**Round 2, cross-examination.** Read the other four reviews:\n" + others + "\n\nAnswer every blocker and major finding that touches your field: hold, amend or "
                             "withdraw your own findings, and say where another reviewer is wrong, with evidence. Give your final votes on all open tickets, including the new ones proposed in round 1.\n\n")
                task += f"**Open tickets** (vote on each that you can judge; `priority` 0 means drop)\n\n```json\n{self.backlog.brief_all(('queued',))}\n```\n\nFull ticket texts: `{c.root}/workflow/backlog.json` and `{c.run}/state/campaign.json` (key `tickets`)."
                jobs.append(dict(role=f"expert-{e}", label=f"review{rnd}-{e}", task=task, schema=self.schemas["review"], cwd=w, timeout=100 * 60))
                who.append(e)
            for e, r in zip(who, self.swarm(jobs)):
                if r and r.ok:
                    rounds[(rnd, e)] = r.data
                    self.put(f"reviews/r{rnd}-{e}.json", r.data)
                    self.put(f"reviews/r{rnd}-{e}.md", report.review_md(r.data, rnd))
                    for t in r.data.get("new_tickets", []):
                        self.backlog.add({**t, "id": ""}, f"review:{e}")
            self.commit(f"review round {rnd}")
        have = [e for e in EXPERTS if (1, e) in rounds]
        if len(have) < 3:
            raise RuntimeError(f"only {have} reviewed")
        return self.adjudicate(len(have))

    def adjudicate(self, n: int) -> str:
        c = self.cfg
        f = c.root / "reviews" / "adjudication.json"
        if not f.exists():
            open_ids = {t["id"] for t in self.backlog.by_status("queued")}

            def check(d):
                miss = open_ids - {b["id"] for b in d["backlog"]}
                return [f"the backlog ranking misses {', '.join(sorted(miss)[:30])}"] if miss else []
            r = self.runner.run("adjudicator", "adjudication", (
                f"Adjudicate the review. Reviews: `{c.root}/reviews/r1-*.json` and `r2-*.json` ({n} experts).\n\n{self.packet()}\n\n**Open tickets**\n\n```json\n{self.backlog.brief_all(('queued',))}\n```\n\n"
                "Rank every open ticket (id and priority; `keep: false` drops one). Decide every blocker and major finding."),
                self.schemas["adjudication"], cwd=c.run / "scratch", timeout=100 * 60, check=check)
            if not r.ok:
                raise RuntimeError(f"adjudication: {r.reason}")
            self.put("reviews/adjudication.json", r.data)
        d = read_json(f)
        for b in d["backlog"]:
            t = self.backlog.all.get(b["id"])
            if not t or t["status"] != "queued":
                continue
            if b.get("keep") is False or b["priority"] == 0:
                self.backlog.close(b["id"], "dropped", "adjudication: " + (b.get("note") or "ranked 0"))
            else:
                self.backlog.set(b["id"], priority=b["priority"], review_note=b.get("note", ""))
        for t in d.get("new_tickets", []):
            self.backlog.add({**t, "id": ""}, "adjudicator")
        self.put("reviews/ADJUDICATION.md", report.adjudication_md(d))
        self.commit("review: adjudicated")
        return f"{len(d['decisions'])} decisions, {len(self.backlog.by_status('queued'))} open tickets"

    def documents(self) -> str:
        """The review team writes the eight documents (v2) over the shipped v1, each author his own files, then a consistency pass."""
        c = self.cfg
        before = {d: (c.root / "docs" / d).read_text(encoding="utf-8") for d in DOCS}
        sessions: dict[str, str] = {}

        def author(who: str, files: list[str], extra: str = "", session: str | None = None, rnd: int = 1) -> dict:
            role = "adjudicator" if who == "adjudicator" else f"expert-{who}"
            paths = [c.root / "docs" / f for f in files]

            def check(_):
                return [f"{p} is missing or under 1500 bytes" for p in paths if not p.exists() or p.stat().st_size < 1500]
            task = (f"Write version 2 of {', '.join('`' + str(p) + '`' for p in paths)}. Edit only {'this file' if len(paths) == 1 else 'these files'}; other authors edit the others right now.\n\n"
                    f"Apply `{c.root}/reviews/ADJUDICATION.md` and what this rig measured. Keep what still holds. Follow the writing rules in `{c.root}/roles/documents.md`.\n\n{self.packet()}\n{extra}")
            return dict(role=role, label=f"doc{rnd}-{who}", task=task, schema=self.schemas["doc"], cwd=c.root, timeout=75 * 60, check=check, session=session)
        plan = {**AUTHORS, "adjudicator": ["decisions.md"]}
        names = list(plan)
        for w, r in zip(names, self.swarm([author(w, plan[w]) for w in names])):
            if r:
                sessions[w] = r.session
        for rnd in (2, 3):
            chk = self.runner.run("consistency", f"consistency-{rnd}", f"Check the eight documents in `{c.root}/docs/` against each other, against `{c.root}/reviews/ADJUDICATION.md` and against the code in `{c.root}/forge/`.\n\n{self.packet()}",
                                  self.schemas["consistency"], cwd=c.run / "scratch", timeout=60 * 60)
            lint = report.lint_docs(c.root / "docs", DOCS)
            probs = (chk.data["problems"] if chk.ok else []) + lint
            if not probs:
                break
            jobs = []
            for w in names:
                mine = [p for p in probs if any(Path(p["file"]).name == f for f in plan[w])]
                if mine:
                    jobs.append(author(w, plan[w], "\n**Fix these problems now:**\n\n" + "\n".join(f"- {p['file']}: {p['problem']} Fix: {p['fix']}" for p in mine), sessions.get(w), rnd))
            if jobs:
                self.swarm(jobs)
        for p in report.lint_docs(c.root / "docs", DOCS):     # a document that is still broken goes back to v1
            f = Path(p["file"]).name
            if f in before and p.get("fatal"):
                (c.root / "docs" / f).write_text(before[f], encoding="utf-8")
                log(f"docs/{f} stays at v1: {p['problem']}")
        self.put("workflow/backlog.v2.json", {"tickets": [t for t in self.backlog.all.values() if t["status"] in ("queued", "implementing", "ready")]})
        self.commit("documents v2, written by the review team")
        gitx.tag(c.root, "docs-v2", "HEAD", "the review team's documents")
        return "eight documents at v2"

    # ---- the build loop ----------------------------------------------------------------------------------------------
    def seed(self) -> None:
        if self.state.flag("seeded"):
            return
        for t in read_json(self.cfg.root / "workflow" / "backlog.json")["tickets"]:
            tid, why = self.backlog.add(t, "seed", t.get("priority"))
            if not tid:
                log(f"seed ticket {t.get('id')}: {why}")
        self.state.flag("seeded", "1")

    def guard_trunk(self) -> None:
        """Trunk moves only through a gate. If anything else moved it, it goes back."""
        want, have = self.state.d.get("trunk"), engine.trunk_head(self.cfg)
        if want and have != want:
            self.state.event("trunk-restored", f"hg9/trunk was at {have[:12]}, not at the gated {want[:12]}: put back")
            gitx.git(self.cfg.engine, "checkout", "-q", "-f", "--detach", want)
            gitx.git(self.cfg.engine, "branch", "-f", engine.TRUNK, want)
            gitx.git(self.cfg.engine, "checkout", "-q", "-f", engine.TRUNK)

    def context_for(self, t: dict) -> str:
        c = self.cfg
        rel = [o for o in self.backlog.all.values() if o["id"] != t["id"] and o["status"] in ("accepted", "rejected", "failed") and (o["lane"] == t["lane"] or set(o.get("files", [])) & set(t.get("files", [])))]
        L = [f"- Directive and spec: `{c.root}/docs/directive.md`, `{c.root}/docs/spec.md`", f"- Rig facts: `{c.root}/sources/digests/rig-facts.md`",
             f"- Profile of trunk on this rig: `{c.root}/results/profile/PROFILE.md`", f"- Research: `{c.root}/research/RESEARCH.md`", self.ref_note(), "", report.metrics_table(self)]
        if rel:
            L += ["", "**Earlier tickets in the same area (do not repeat what failed):**"]
            for o in sorted(rel, key=lambda o: -o.get("closed", 0))[:8]:
                L.append(f"- {o['id']} {o['title']}: {o['status']}. {o.get('why_closed', '')[:350]}" + ("".join(f"\n  - {x[:250]}" for x in o.get("lessons", [])[:4])))
        return "\n".join(L)

    def work(self, tid: str) -> None:
        """One ticket from queued to ready (a built candidate) or closed. Runs in a worker thread."""
        c, b = self.cfg, self.backlog
        t = b.get(tid)
        branch = f"t/{tid}"
        try:
            if t["kind"] in ("config", "host"):
                w = engine.worktree(c, tid, branch)
                engine.patch_config(w, t["config_patch"] if t["kind"] == "config" else {"host": t["config_patch"]})
                errs = engine.config_errors(engine.load_config(w))
                if errs:
                    return b.close(tid, "failed", "; ".join(errs))
                if not gitx.commit_all(w, f"{tid}: {t['title']}", ["hg9"]):
                    return b.close(tid, "dropped", "trunk already has this configuration")
                engine.drop_worktree(c, tid)
                return b.set(tid, status="ready", branch=branch, exact=bool(t["exact"]))
            self.develop(t, branch)
        except (Stopped, ApiDown):
            b.set(tid, status="queued")
            raise
        except Exception as e:
            log(traceback.format_exc())
            b.close(tid, "failed", f"{type(e).__name__}: {e}")

    def develop(self, t: dict, branch: str) -> None:
        c, b, tid = self.cfg, self.backlog, t["id"]
        w = engine.worktree(c, tid, branch, t.get("seed_branch") if t.get("seed_branch") and gitx.rc(c.engine, "rev-parse", "-q", "--verify", t["seed_branch"]) == 0 else engine.TRUNK)
        if t.get("seed_branch"):
            gitx.try_merge(w, engine.TRUNK, f"{tid}: trunk into the seed branch")
        base = engine.trunk_head(c)
        role = IMPLEMENTER[t["lane"]] if t["kind"] != "measure" else "analyst"

        def check(d):
            errs = []
            if d["status"] != "done" or t["kind"] == "measure":
                return errs
            if gitx.dirty(w):
                errs.append(f"uncommitted changes in {w}: commit them")
            if gitx.rc(w, "merge-base", "--is-ancestor", "HEAD", base) == 0:
                errs.append(f"no commit on branch {branch}")
            errs += engine.config_errors(engine.load_config(w))
            if t["exact"] and not d["exact"]:
                errs.append("the ticket asks for bit-exact output and you report exact=false: make it exact, or report no_gain / blocked and say why")
            return errs
        spec = {k: v for k, v in t.items() if k in ("id", "title", "kind", "lane", "exact", "expected_gain_pct", "files", "why", "how", "accept", "risks", "review_note", "seed_branch")}
        task = (f"Ticket **{tid}** is yours.\n\n```json\n{json.dumps(spec, indent=1, ensure_ascii=False)}\n```\n\nYour worktree (and current directory): `{w}`, branch `{branch}`, cut from trunk {base[:12]}.\n\n{self.context_for(t)}")
        r = self.runner.run(role, tid, task, self.schemas["implement"], cwd=w, check=check, extra_env={"HG9_WT": w})
        rounds = 0
        while True:
            if r.data:
                b.set(tid, agent={"dir": str(r.dir), "session": r.session, "summary": r.data.get("summary", "")[:3000]}, lessons=r.data.get("lessons", []))
            if not r.ok:
                return b.close(tid, "failed", f"the implementer did not deliver: {r.reason}")
            if t["kind"] == "measure" or r.data["status"] != "done":
                self.put(f"results/tickets/{tid}.json", {"ticket": spec, "result": r.data})
                for f in r.data.get("follow_ups", []):
                    b.add({**f, "id": ""}, f"follow-up:{tid}")
                self.commit(f"{tid}: {r.data['status']}")
                engine.drop_worktree(c, tid)
                return b.close(tid, "done" if t["kind"] == "measure" and r.data["status"] == "done" else "failed", r.data["summary"][:1500])
            arm, kind, detail = engine.candidate(c, self.gpu, tid, branch)
            back = ""
            if not arm:
                back = {"conflict": f"Your branch no longer merges into trunk. Merge `hg9/trunk` into `{branch}` in your worktree, resolve these files with both sides' intent kept, build and test again:\n{detail}",
                        "build": f"Merged with the current trunk your branch does not build:\n\n```\n{detail}\n```\n\nMerge `hg9/trunk` into your branch, fix it, build and test again.",
                        "config": f"hg9/config.json is refused: {detail}", "empty": "Your branch holds no change against trunk.", "revoked": detail}[kind]
            else:
                rv = self.code_review(t, w, branch, r)
                if rv and rv["verdict"] == "reject":
                    engine.drop_worktree(c, tid)
                    return b.close(tid, "rejected", "code review: " + "; ".join(i["problem"] for i in rv["issues"] if i["severity"] == "blocking")[:1200])
                blocking = [i for i in (rv or {}).get("issues", []) if i["severity"] == "blocking"]
                if rv and (blocking or rv["verdict"] == "fix" or (t["exact"] and not rv["exact_claim_holds"])):
                    back = "The code reviewer found problems:\n\n" + "\n".join(f"- [{i['severity']}] {i['where']}: {i['problem']} Fix: {i['fix']}" for i in rv["issues"])
                    if t["exact"] and not rv["exact_claim_holds"]:
                        back += "\n- The reviewer does not believe the output stays bit-exact. Prove it or change the code."
            if not back:
                b.set(tid, status="ready", branch=branch, base=engine.trunk_head(c), commit=arm.commit, follow_ups=r.data.get("follow_ups", []))
                self.state.event("ready", f"{tid} is built and reviewed, waiting for the gate")
                return
            rounds += 1
            if rounds > 4:
                engine.drop_worktree(c, tid)
                return b.close(tid, "failed", f"four rounds were not enough: {back[:800]}")
            b.note(tid, f"sent back ({rounds}): {back[:600]}")
            r = self.runner.run(role, f"{tid}-fix{rounds}", back + "\n\nCommit on the same branch, then write the JSON output again.", self.schemas["implement"], cwd=w, check=check, session=r.session, extra_env={"HG9_WT": w})

    def code_review(self, t: dict, w: Path, branch: str, r) -> dict | None:
        c = self.cfg
        base = gitx.git(w, "merge-base", engine.TRUNK, "HEAD")
        if engine.only_config_changed(c, gitx.head(w), base):
            return None
        diff = gitx.git(w, "diff", "--stat", base, "HEAD")
        q = self.runner.run("code-reviewer", f"{t['id']}-review", (
            f"Review branch `{branch}` (worktree `{w}`) for ticket {t['id']}: {t['title']}.\n\nDiff: `git -C {w} diff {base[:12]} HEAD`\n\n```\n{diff[-3000:]}\n```\n\nThe ticket says exact={t['exact']}.\n\n"
            f"**Ticket**\n{t['why'][:1500]}\n\n{t['how'][:2500]}\n\n**What the implementer reports**\n{r.data['summary']}\n" + "\n".join(f"- {e}" for e in r.data["evidence"][:12]) + f"\n\n{self.ref_note()}\n\nDo not change anything in the worktree."),
            self.schemas["codereview"], cwd=c.run / "scratch", timeout=60 * 60)
        return q.data if q.ok else None

    def gate(self, tid: str) -> None:
        """The only way onto trunk: merge, build, exactness, A/B, KLD (and accuracy for quantization). Runs in the gate thread."""
        c, g, b = self.cfg, self.gpu, self.backlog
        t = b.get(tid)
        logs = c.logs / "gates" / f"{tid}-{time.strftime('%m%d-%H%M%S')}"
        self.guard_trunk()
        arm, kind, detail = engine.candidate(c, g, tid, t["branch"])
        if not arm:
            return self.send_back(t, f"At the gate, merged with the current trunk: {kind}\n\n{detail}")
        b.set(tid, status="gating", commit=arm.commit)
        trunk = engine.trunk_arm(c, g)
        M = self.state.d["metrics"]
        code = arm.bin != trunk.bin
        quant = t["kind"] == "quant" or arm.config.get("model") != trunk.config.get("model")
        g.wait_cool()
        res: dict = {"ticket": tid, "title": t["title"], "commit": arm.commit, "trunk": trunk.commit, "time": util.iso(), "exact": t["exact"]}

        def settle(ok: bool, why: str, back: bool = False):
            res["accept"], res["why"] = ok, why
            self.put(f"results/tickets/{tid}.json", {"ticket": {k: t.get(k) for k in ("id", "title", "kind", "lane", "exact", "source", "expected_gain_pct")}, "agent": t.get("agent"), "gate": res})
            b.set(tid, gate={k: res.get(k) for k in ("accept", "why", "score_pct", "se_pct", "by_metric_pct", "texts_equal", "kld")})
            if back:
                return self.send_back(t, why)
            if not ok:
                b.close(tid, "rejected", why)
                engine.drop_worktree(c, f"{tid}-merge")
                engine.drop_worktree(c, tid)
                self.commit(f"{tid}: rejected ({why[:80]})")
        with g.lease(f"gate {tid}", 5400, gate=True):
            try:
                self.set_host(arm.config)
                if code:
                    ok, why = bench.gate_api(c, g, arm, logs)
                    if not ok:
                        return settle(False, f"g9-api-test: {why}", back=True)
                if code or not t["exact"]:
                    ok, why = bench.gate_widths(c, g, arm, logs)
                    res["widths"] = why
                    if not ok and M["baseline_widths"][0]:
                        return settle(False, f"passes of several columns no longer equal one token at a time: {why}", back=True)
                r = bench.ab(c, g, trunk, arm, tid, logs, prepare=lambda x: self.set_host(x.config))
                res.update({k: r[k] for k in ("score_pct", "se_pct", "by_metric_pct", "texts_equal", "texts", "rounds", "runs")})
                if t["exact"] and not r["texts_equal"] and M.get("texts_stable", True):
                    diff = [k for k, v in r["texts"].items() if not v]
                    return settle(False, f"the ticket says bit-exact, but the greedy replies to {', '.join(diff)} changed", back=True)
                if not r["accept"]:
                    return settle(False, r["why"])
                self.set_host(arm.config)
                k = bench.kld(c, g, arm, logs) if code or quant or not t["exact"] else M["trunk_kld"]
                res["kld"] = k
                ok, why = bench.judge_kld(c, k, M["trunk_kld"], M["baseline_kld"], t["exact"] and M.get("kld_stable", True), quant, self.had_quant())
                if not ok:
                    return settle(False, why, back=t["exact"])
                if quant or t.get("accuracy"):
                    a = bench.gsm8k(c, g, arm, logs)
                    res["gsm8k"] = a
                    ok, why = bench.judge_gsm8k(c, a, M["baseline_gsm8k"])
                    if ok and t.get("accuracy"):
                        ok, why = release.long_prompt(c, g, arm, logs)
                    if not ok:
                        return settle(False, f"accuracy: {why}")
                    M["audited_gsm8k"] = a
            finally:
                self.set_host(trunk.config)
        n = self.state.count("accepted")
        tag = f"green/{n:04d}-{tid}"
        engine.advance_trunk(c, arm.commit, tag, f"{tid}: {t['title']}\n\n{json.dumps({k: res.get(k) for k in ('score_pct', 'by_metric_pct', 'kld')})}")
        with self.state.lock:
            self.state.d["trunk"] = arm.commit
            cand = [x for x in res["runs"] if x["arm"] == tid]
            M["trunk"] = merge_runs(cand)
            M["trunk_kld"] = res["kld"]
            self.state.d["accepted"].append({"id": tid, "title": t["title"], "tag": tag, "commit": arm.commit, "score_pct": res["score_pct"], "by": res["by_metric_pct"], "exact": t["exact"], "t": now()})
            self.state.save()
        settle(True, f"{res['score_pct']:+.2f} % (decode and prefill together)")
        b.close(tid, "accepted", res["why"])
        for f in t.get("follow_ups", []) or []:
            b.add({**f, "id": ""}, f"follow-up:{tid}")
        release.stage(self, arm, tag)
        self.put("results/LEDGER.md", report.ledger_md(self))
        self.commit(f"{tid}: accepted, {res['score_pct']:+.2f} %")
        engine.drop_worktree(c, f"{tid}-merge")
        engine.drop_worktree(c, tid)
        engine.clean(c, {arm.commit, M["baseline_commit"], gitx.head(c.engine, self.state.d["audited"])} | {x["commit"] for x in self.state.d["accepted"][-3:]})

    def had_quant(self) -> bool:
        return any(self.backlog.all.get(a["id"], {}).get("kind") == "quant" for a in self.state.d["accepted"])

    def machine(self) -> None:
        """At every start, so also after a reboot: no server on the GPUs, caps on, cards awake, host settings as trunk was gated with."""
        rootctl("server", "stop", timeout=120)
        self.gpu.awake()
        for k in engine.HOST_KEYS:
            rootctl("restore", k)
        with self.state.lock:
            self.state.d["host_now"] = {}
            self.state.save()
        if self.state.d.get("trunk"):
            self.set_host(engine.config_at(self.cfg, self.state.d["trunk"]))

    def set_host(self, conf: dict) -> None:
        """Makes the machine match a configuration's `host` settings (governor, huge pages ...), through the root helper."""
        want = {k: str(v) for k, v in (conf.get("host") or {}).items()}
        have = self.state.d.get("host_now") or {}
        if want == have:
            return
        for k in have:
            if k not in want:
                rootctl("restore", k)
        for k, v in want.items():
            if have.get(k) == v:
                continue
            if k == "perf":
                for card in self.gpu.cards:
                    rootctl(k, card.bdf, v)
            else:
                rootctl(k, v)
        with self.state.lock:
            self.state.d["host_now"] = want
            self.state.save()

    def send_back(self, t: dict, why: str) -> None:
        """A failed merge or correctness gate goes back to the agent who wrote the code, at most twice."""
        c, b, tid = self.cfg, self.backlog, t["id"]
        n = t.get("gate_returns", 0) + 1
        b.note(tid, f"gate return {n}: {why[:1500]}")
        engine.drop_worktree(c, f"{tid}-merge")
        if t["kind"] in ("config", "host") or n > 2 or not (t.get("agent") or {}).get("session"):
            engine.drop_worktree(c, tid)
            return b.close(tid, "rejected", why[:1500])
        b.set(tid, status="queued", gate_returns=n, resume={"session": t["agent"]["session"], "why": why[:6000]}, priority=min(100, t["priority"] + 5))

    def resume_work(self, t: dict) -> None:
        """Continues a ticket that came back from the gate, in the implementer's own session and worktree."""
        c, b, tid = self.cfg, self.backlog, t["id"]
        branch, w = f"t/{tid}", c.worktrees / tid
        if not (w / ".git").exists():
            w = engine.worktree(c, tid, branch, branch)
        role = IMPLEMENTER[t["lane"]]
        try:
            r = self.runner.run(role, f"{tid}-return{t['gate_returns']}", "The gate sent your ticket back:\n\n" + t["resume"]["why"] + f"\n\nLogs of the gate: the newest directory `{c.logs}/gates/{tid}-*`. Merge `hg9/trunk` into your branch first, unless the text above tells you another way. "
                                "Find the cause, fix it, test it with `hg9 quick` and `hg9 exact`, commit on the same branch, then write the JSON output again.",
                                self.schemas["implement"], cwd=w, session=t["resume"]["session"], extra_env={"HG9_WT": w},
                                check=lambda d: [f"uncommitted changes in {w}"] if d["status"] == "done" and gitx.dirty(w) else [])
            if not r.ok or r.data["status"] != "done":
                engine.drop_worktree(c, tid)
                return b.close(tid, "failed", r.data["summary"][:1000] if r.data else r.reason)
            b.set(tid, status="ready", resume=None, branch=branch, base="")
        except (Stopped, ApiDown):
            b.set(tid, status="queued")
            raise
        except Exception as e:
            b.close(tid, "failed", f"{type(e).__name__}: {e}")

    def audit(self) -> None:
        """After every few accepts: accuracy and a long prompt on trunk. A failure rolls trunk back to the last audited tag, and the tickets
        accepted since are gated again one by one, now each with the accuracy test and the long prompt."""
        c, g, s = self.cfg, self.gpu, self.state.d
        logs = c.logs / "audits" / time.strftime("%m%d-%H%M%S")
        trunk = engine.trunk_arm(c, g)
        ok = lok = False
        why = lwhy = ""
        for _ in range(2):                       # a crash is tried once more; the second one counts as a failed audit
            try:
                with g.lease("audit", 5400, gate=True):
                    acc = bench.gsm8k(c, g, trunk, logs)
                    ok, why = bench.judge_gsm8k(c, acc, s["metrics"]["baseline_gsm8k"])
                    lok, lwhy = release.long_prompt(c, g, trunk, logs)
                break
            except Stopped:
                raise
            except Exception as e:
                ok, why = False, f"{type(e).__name__}: {str(e)[:300]}"
                lwhy = lwhy or "not reached"
                self.recover(f"audit: {why}")
        self.state.event("audit", f"{'PASS' if ok and lok else 'FAIL'}: {why}; long prompt: {lwhy}")
        if ok and lok:
            s["metrics"]["audited_gsm8k"] = acc
            s["audited"] = s["accepted"][-1]["tag"] if s["accepted"] else "green/0000-baseline"
            s["audited_count"] = len(s["accepted"])
            self.state.save()
            self.profile(trunk)
            return
        since = s["accepted"][s.get("audited_count", 0):]
        good = gitx.head(c.engine, s["audited"])
        engine.revoke(c, trunk.commit, good)
        gitx.git(c.engine, "checkout", "-q", "-f", "--detach", good)
        gitx.git(c.engine, "branch", "-f", engine.TRUNK, good)
        gitx.git(c.engine, "checkout", "-q", "-f", engine.TRUNK)
        with self.state.lock:
            s["trunk"] = good
            s["accepted"] = s["accepted"][: s.get("audited_count", 0)]
            s["redo"] = [{"id": a["id"], "commit": a["commit"], "good": good, "why": why if not ok else lwhy} for a in since]
            self.state.save()
        self.redo()
        with g.lease("audit-restore", 1800, gate=True):
            s["metrics"]["trunk"] = merge_runs([bench.measure(c, g, engine.trunk_arm(c, g), "restored", logs)])
            s["metrics"]["trunk_kld"] = bench.kld(c, g, engine.trunk_arm(c, g), logs)
        self.state.save()
        self.state.event("rollback", f"trunk is back at {s['audited']}; {len(since)} tickets affected")

    def redo(self) -> None:
        """After a rollback, also one that a crash interrupted: what was accepted since the last audit goes through the gate again."""
        s = self.state.d
        while s.get("redo"):
            a = s["redo"][0]
            t = self.backlog.all.get(a["id"])
            if t:
                todo = engine.replay(self.cfg, a["id"], a["commit"], a["good"])
                self.backlog.note(a["id"], f"trunk went back to {s['audited']}: gated again ({a['why']})"[:600])
                self.backlog.set(a["id"], status="ready", base="", gate_returns=0, accuracy=True, branch=f"t/{a['id']}")
                if todo:
                    self.send_back(t, todo)
            with self.state.lock:
                s["redo"].pop(0)
                self.state.save()

    def orchestrate(self) -> None:
        c, b = self.cfg, self.backlog
        left = (self.build_until() - now()) / 3600
        n = self.state.count("orchestrations")
        r = self.runner.run("orchestrator", f"orchestrate-{n}", (
            f"{left:.1f} hours of building are left. {len(self.state.d['accepted'])} tickets accepted so far.\n\n{self.packet()}\n\n**Open tickets**\n\n```json\n{b.brief_all(('queued', 'implementing', 'ready', 'gating'))}\n```\n\n"
            f"**Closed tickets**\n\n```json\n{b.brief_all(('accepted', 'rejected', 'failed', 'dropped', 'done'))[:60000]}\n```\n\nGate logs and full results: `{c.root}/results/tickets/`, `{c.logs}/gates/`."),
            self.schemas["orchestrate"], cwd=c.run / "scratch", timeout=60 * 60)
        if not r.ok:
            return
        d = r.data
        for p in d["priorities"]:
            t = b.all.get(p["id"])
            if t and t["status"] == "queued":
                b.set(p["id"], priority=p["priority"], review_note=p.get("note") or t.get("review_note", ""))
        for x in d["drop"]:
            t = b.all.get(x["id"])
            if t and t["status"] == "queued":
                b.close(x["id"], "dropped", "orchestrator: " + x["why"])
        new = [tid for tid, _ in (b.add({**t, "id": ""}, "orchestrator") for t in d["new_tickets"]) if tid]
        self.put(f"results/orchestration/{n:03d}.json", d)
        self.commit(f"orchestrator {n}: {len(new)} new tickets, {len(d['drop'])} dropped")
        self.state.event("orchestrated", f"{len(new)} new, {len(d['drop'])} dropped, stop={d['stop']}. {d['assessment'][:250]}")
        self.state.flag("orch_empty", str(int(self.state.flag("orch_empty") or 0) + 1) if not new else "0")
        self.state.flag("orch_stop", "1" if d["stop"] else "0")

    def fresh_ideas(self) -> None:
        """The loop ran dry with hours left: the five experts read what the gates taught, and each proposes what he would still try."""
        c, n = self.cfg, self.state.count("fresh")
        w = c.run / "scratch" / f"fresh-{n}"
        w.mkdir(parents=True, exist_ok=True)
        task = (f"The build loop has no promising ticket left and {(self.build_until() - now()) / 3600:.0f} hours remain. Look at the engine with fresh eyes, from your field.\n\n{self.packet()}\n\n"
                f"- Ledger with every measured result: `{c.root}/results/LEDGER.md`; details: `{c.root}/results/tickets/`\n\n**Closed tickets**\n\n```json\n{self.backlog.brief_all(('accepted', 'rejected', 'failed', 'dropped', 'done'))[:60000]}\n```\n\n"
                "Find the largest gap to a ceiling that nobody has attacked yet, or an idea that failed for a reason that can be removed. Propose at most four tickets, each with the number behind its gain. "
                "Do not repeat a closed ticket without saying what is different. If you have nothing with a number behind it, return no tickets and set `stop` to true.")
        jobs = [dict(role=f"expert-{e}", label=f"fresh{n}-{e}", task=task, schema=self.schemas["orchestrate"], cwd=w, timeout=90 * 60) for e in EXPERTS]
        added = 0
        for e, r in zip(EXPERTS, self.swarm(jobs)):
            if r and r.ok:
                self.put(f"results/orchestration/fresh{n}-{e}.json", r.data)
                added += sum(bool(self.backlog.add({**t, "id": ""}, f"fresh:{e}")[0]) for t in r.data["new_tickets"])
        self.commit(f"fresh ideas, round {n}: {added} new tickets")
        self.state.event("fresh-ideas", f"round {n}: {added} new tickets")
        self.state.flag("stall_from", str(now()))
        if added:
            self.state.flag("orch_empty", "0")
            self.state.flag("orch_stop", "0")

    def stalled(self, working: bool) -> str:
        """Why the loop may end before the deadline; empty when it may not."""
        s = self.state
        since = max(s.d["created"], float(s.flag("extended") or 0))
        gated = [t for t in self.backlog.all.values() if t.get("gate") and t["status"] in ("accepted", "rejected") and t.get("closed", 0) > max(since, float(s.flag("stall_from") or 0))]
        gated.sort(key=lambda t: t.get("closed", 0))
        tail = 0
        for t in reversed(gated):
            if t["status"] == "accepted":
                break
            tail += 1
        hours = (now() - since) / 3600
        idle = not working and not self.backlog.by_status("queued", "implementing", "ready", "gating")
        if idle and int(s.flag("orch_empty") or 0) >= 2:
            return "the backlog is empty and the orchestrator has no new ideas"
        if idle and s.flag("no_agents"):
            return "no agents (API down) and nothing left to gate"
        if hours > self.cfg.STALL_MIN_HOURS and tail >= self.cfg.STALL_CANDIDATES:
            return f"the last {tail} candidates brought nothing"
        if hours > self.cfg.STALL_MIN_HOURS and s.flag("orch_stop") == "1" and tail >= 6:
            return f"the orchestrator advises to stop and the last {tail} candidates brought nothing"
        return ""

    def want_orchestrator(self, busy: dict) -> bool:
        s = self.state
        gated, at, empty = s.d["counters"].get("gated", 0), s.flag("orch_at"), int(s.flag("orch_empty") or 0)
        queued = len(self.backlog.by_status("queued"))
        fresh = gated - int(at) if at is not None else gated
        if not queued and not busy and not self.backlog.by_status("ready", "gating"):
            return empty < 2
        if at is None:
            return fresh >= 4 or queued < self.cfg.MAX_IMPLEMENTERS
        return fresh >= 6 or (not empty and queued < self.cfg.MAX_IMPLEMENTERS and fresh >= 2)     # it had no new idea a moment ago: wait for results

    def agents_turn(self) -> bool:
        """After a gate the agents who queue for the cards get them for up to AGENT_SLICE_S, so that work in progress never starves."""
        lease = read_json(self.gpu.lease_path) or {}
        return now() - self.gate_ended < self.cfg.AGENT_SLICE_S and bool(lease.get("agent") or self.gpu.waiters())

    def prebuild(self, tid: str) -> None:
        """Merges a waiting candidate with the trunk of this moment and builds it, so the GPUs do not wait for a compiler."""
        t, h = self.backlog.get(tid), engine.trunk_head(self.cfg)
        try:
            arm, kind, detail = engine.candidate(self.cfg, self.gpu, tid, t["branch"])
        except Stopped:
            raise
        except Exception as e:                   # git or the disk, not the ticket: twice more, then it has to go
            n = t.get("build_errors", 0) + 1
            self.backlog.set(tid, build_errors=n)
            self.state.event("merge-error", f"{tid} ({n}): {type(e).__name__}: {str(e)[:300]}")
            if n >= 3:
                self.backlog.close(tid, "failed", f"could not be merged and built three times: {str(e)[:600]}")
            util.sleep(1 if self.cfg.sim else 30)
            return
        if arm:
            self.backlog.set(tid, base=h, commit=arm.commit, build_errors=0)
        else:
            self.send_back(t, f"Merged with the current trunk: {kind}\n\n{detail}")

    def build(self) -> str:
        c, b = self.cfg, self.backlog
        workers = ThreadPoolExecutor(max_workers=c.MAX_IMPLEMENTERS + 4, thread_name_prefix="work")
        builders = ThreadPoolExecutor(max_workers=3, thread_name_prefix="build")
        gater = ThreadPoolExecutor(max_workers=1, thread_name_prefix="gate")
        busy: dict[str, Future] = {}
        pre: dict[str, Future] = {}
        gating: Future | None = None
        orch: Future | None = None
        why = ""
        is_conf = lambda k: b.get(k)["kind"] in ("config", "host")
        self.redo()
        try:
            while True:
                if STOP.is_set():
                    raise Stopped()
                for d in (busy, pre):
                    for k in [k for k, f in d.items() if f.done()]:
                        self.reap(d.pop(k), k)
                if gating and gating.done():
                    self.reap(gating, "gate")
                    gating = None
                    self.gate_ended = now()
                if orch and orch.done():
                    self.reap(orch, "orchestrator")
                    orch = None
                if now() > self.build_until():
                    why = "the deadline"
                    break
                paused = (c.run / "PAUSE").exists()
                agents_ok = not self.state.flag("no_agents") and not paused
                # configuration tickets need no agent: they start as soon as the baseline stands
                while not paused and sum(map(is_conf, busy)) < 2 and (t := b.next(("config", "host"))):
                    b.set(t["id"], status="implementing")
                    busy[t["id"]] = workers.submit(self.work, t["id"])
                # code starts with the ports that need no design decision; the rest waits for the review team's backlog
                while (agents_ok and len(busy) - sum(map(is_conf, busy)) < c.MAX_IMPLEMENTERS
                       and sum(1 for t in b.by_status("ready") if t["kind"] in ("code", "quant", "measure")) < 8):
                    t = b.next(("code", "quant", "measure"), early_only=not self.design_ready.is_set())
                    if not t:
                        break
                    b.set(t["id"], status="implementing")
                    busy[t["id"]] = workers.submit(self.resume_work, t) if t.get("resume") else workers.submit(self.work, t["id"])
                head = engine.trunk_head(c)
                for t in b.by_status("ready"):
                    if t.get("base") != head and t["id"] not in pre and len(pre) < 3:
                        pre[t["id"]] = builders.submit(self.prebuild, t["id"])
                if gating is None and not paused and not self.agents_turn():
                    ready = sorted((t for t in b.by_status("ready") if t.get("base") == head and t["id"] not in pre), key=lambda t: -t["priority"])
                    if self.audit_due():
                        gating = gater.submit(self.audit)
                    elif ready:
                        b.set(ready[0]["id"], status="gating")
                        gating = gater.submit(self.gate_safe, ready[0]["id"])
                if orch is None and agents_ok and self.design_ready.is_set() and self.want_orchestrator(busy):
                    self.state.flag("orch_at", self.state.d["counters"].get("gated", 0))
                    orch = workers.submit(self.orchestrate)
                if gating is None and orch is None and self.design_ready.is_set():
                    why = self.stalled(bool(busy or pre))
                    if why and agents_ok and self.state.d["counters"].get("fresh", 0) < 2 and self.build_until() - now() > c.FRESH_HOURS * 3600:
                        orch, why = workers.submit(self.fresh_ideas), ""
                    if why:
                        break
                report.write_status(self)
                util.sleep(0.3 if c.sim else 5)
        finally:
            if not STOP.is_set():
                self.state.event("build-loop", f"ends: {why or 'error'}; running agents are stopped, a running gate may finish")
                self.runner.cancel.set()
                t0 = now()
                while gating and not gating.done() and now() - t0 < 5400 and not STOP.is_set():
                    time.sleep(1)
                for f in list(busy.values()) + list(pre.values()) + ([orch] if orch else []):
                    while not f.done() and now() - t0 < 5700 and not STOP.is_set():
                        time.sleep(0.2)
                self.runner.cancel.clear()
                self.gpu.kill_ours()
            for p in (workers, builders, gater):
                p.shutdown(wait=False, cancel_futures=True)
        return why

    def audit_due(self) -> bool:
        return len(self.state.d["accepted"]) - self.state.d.get("audited_count", 0) >= self.cfg.AUDIT_EVERY

    def gate_safe(self, tid: str) -> None:
        try:
            self.gate(tid)
        except Stopped:
            self.backlog.set(tid, status="ready")
            raise
        except Exception as e:
            log(traceback.format_exc())
            t = self.backlog.get(tid)
            n = t.get("gate_errors", 0) + 1
            self.backlog.set(tid, gate_errors=n)
            self.recover(f"gate {tid}: {type(e).__name__}: {str(e)[:400]}")
            if n >= 2:
                if isinstance(e, bench.BenchError) and (t.get("agent") or {}).get("session") and t.get("gate_returns", 0) < 2:
                    self.send_back(t, f"The engine failed at the gate, twice: {e}")
                else:
                    self.backlog.close(tid, "rejected", f"the gate could not finish twice: {type(e).__name__}: {str(e)[:900]}")
            else:
                self.backlog.set(tid, status="ready")
        finally:
            self.state.count("gated")

    def recover(self, what: str) -> None:
        """After a failed GPU job: are the cards still there? If not, wait, then reboot (bounded); the service resumes the campaign."""
        g, c = self.gpu, self.cfg
        faults = g.kernel_faults(now() - 1800)
        ok, why = g.healthy()
        self.state.event("gpu-check", f"after {what}: {why}" + (f"; kernel log: {faults[-300:]}" if faults else ""))
        if ok:
            return
        g.kill_ours()
        util.sleep(60)
        ok, why = g.healthy()
        if ok:
            return
        if c.ALLOW_REBOOT and self.state.d["counters"].get("reboots", 0) < c.MAX_REBOOTS:
            before = self.state.d["counters"].get("reboots", 0)
            self.state.count("reboots")
            self.state.event("reboot", f"the GPUs do not answer ({why}): rebooting; the campaign resumes at boot")
            self.commit("state before a reboot")
            rootctl("campaign", "enable")
            r = rootctl("reboot")
            log(f"reboot: {r.out[-300:]}")
            if r.ok:
                util.sleep(600)
            else:
                # no reboot happened: do not spend one of the owner's reboot allowances
                self.state.d["counters"]["reboots"] = before
                self.state.save()
                self.state.event("reboot-failed", f"the root helper could not reboot: {r.out[-200:]}")
                util.sleep(60)
        self.state.flag("gpu_dead", why)

    def reap(self, f: Future, name: str) -> None:
        try:
            f.result()
        except ApiDown as e:
            self.state.event("api-down", f"{name}: gave up waiting: {e}. The loop goes on without agents")
            self.state.flag("no_agents", "1")
        except Stopped:
            raise
        except Exception as e:
            log(f"{name}: {type(e).__name__}: {e}\n" + "".join(traceback.format_exception(e))[-3000:])

    # ---- main --------------------------------------------------------------------------------------------------------
    def run(self) -> int:
        c = self.cfg
        if self.state.phase("release") == "done":
            self.state.event("finished", "released already: see REPORT.md. `./hg9 extend HOURS` goes on building")
            rootctl("campaign", "disable")
            return 0
        signal.signal(signal.SIGTERM, lambda *_: STOP.set())
        signal.signal(signal.SIGINT, lambda *_: STOP.set())
        self.state.event("start", f"campaign {'resumes' if self.state.d['phases'] else 'starts'}; deadline {util.iso(self.deadline)}")
        (c.run / "scratch").mkdir(exist_ok=True)
        self.gpu.hold.unlink(missing_ok=True)
        self.gpu.want.unlink(missing_ok=True)
        for repo in (c.root, c.engine):
            gitx.unlock(repo)
        self.gpu.kill_ours()
        self.machine()
        own = util.cpuset(self.gpu.build_cpus) & os.sched_getaffinity(0)
        if own and self.gpu.build_cpus != self.gpu.bench_cpus:       # this program and every agent on the builds' CPUs: the cards' NUMA node is for the engine alone
            os.sched_setaffinity(0, own)
        Watchdog(self.gpu, self.state).start()
        try:
            self.prepare()
            self.backlog.reset_interrupted()
            threads = [threading.Thread(target=self.guarded, args=(self.bringup,), name="bringup", daemon=True), threading.Thread(target=self.guarded, args=(self.design,), name="design", daemon=True)]
            for t in threads:
                t.start()
            while not self.baseline_ready.is_set() and not self.baseline_failed.is_set():
                report.write_status(self)
                util.sleep(0.5 if c.sim else 10)
            if self.baseline_failed.is_set():
                return self.finish_without_baseline()
            if self.state.phase("build") != "done":
                self.state.set_phase("build", "running")
                self.state.set_phase("build", "done", self.build())
            if self.state.phase("release") != "done":
                self.state.set_phase("release", "running")
                self.state.set_phase("release", "done", release.final(self))
            report.write_status(self)
            rootctl("campaign", "disable")
            self.state.event("finished", "the campaign is complete: see REPORT.md")
            return 0
        except Stopped:
            self.state.event("stopped", "stop requested: state saved, `./hg9 start` resumes")
            report.write_status(self)
            self.gpu.kill_ours()
            return 0
        except Exception as e:
            self.last_error = f"{type(e).__name__}: {e}"
            log(traceback.format_exc())
            self.state.event("crash", f"{self.last_error[:500]} (systemd restarts the campaign from its saved state)")
            report.write_status(self)
            return 1

    def guarded(self, fn) -> None:
        try:
            fn()
        except Stopped:
            pass
        except Exception:
            log(traceback.format_exc())
            (self.baseline_failed if fn == self.bringup else self.design_ready).set()

    def prepare(self) -> None:
        """The few things everything else needs: git, the engine clone, dsh, the key."""
        c = self.cfg
        if not (c.root / ".git").exists():
            subprocess.run(["git", "init", "-q", "-b", "main", str(c.root)], check=True)
            gitx.commit_all(c.root, "cydonia package as delivered")
        self.step("engine repository", lambda: engine.ensure_repo(c), "run/engine is a clone with branch hg9/trunk at the pinned commit")
        self.step("dsh", lambda: host.ensure_dsh(c), f"run/toolchain/node_modules/.bin/dsh --version prints {c.DSH_VERSION}")
        key, where = host.find_key(c)
        alt_key, alt_where = host.find_named_key(c, "OPENROUTER_API_KEY", "openrouter.env")
        self.runner = Runner(c, self.state, key, alt_key)
        ok, detail = self.runner.probe()
        second = (f"; {self.runner.cfg.ALT_SHARE:.0%} of agents also use {c.ALT_PROVIDER}/{c.ALT_MODEL} (key from {alt_where})"
                  if self.runner.alt else "")
        self.state.event("api", f"key from {where or 'the dsh sign-in'}: {'ready' if ok else detail}{second}")
        if not ok:
            self.runner._wait_api("PROBE", detail)
        self.seed()

    def finish_without_baseline(self) -> int:
        self.state.event("no-baseline", f"the engine could not be brought up on this rig: {self.last_error[:600]}")
        self.put("REPORT.md", report.failure_md(self))
        self.commit("report: no baseline")
        report.write_status(self)
        rootctl("campaign", "disable")
        return 0


def merge_runs(runs: list[dict]) -> dict:
    """The median of several measurements of one build."""
    import statistics as st
    out = {k: round(st.median([r[k] for r in runs]), 3) for k in bench.WEIGHTS}
    w = [r["widths_ms"] for r in runs if r.get("widths_ms")]
    if w:
        out["widths_ms"] = {str(k): round(st.median([x[k] if k in x else x[str(k)] for x in w]), 3) for k in w[0]}
    return out
