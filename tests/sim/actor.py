#!/usr/bin/env python3
"""Plays every agent role of the campaign without a model: reads the prompt, does what the role would do, writes the contract's JSON.
Used by the dsh stand-in and, through the mock API, by the real dsh."""
import json, os, re, subprocess, sys, time
from pathlib import Path

ROOT = Path(os.environ["HG9_SIMROOT"])
P = sys.stdin.read() if not sys.stdin.isatty() else ""
if not P.strip():
    P = sorted(Path(os.environ["HG9_AGENT_DIR"]).glob("prompt-*.md"), key=lambda p: int(p.stem.split("-")[1]))[-1].read_text()
RUN, AGENT, DIR = Path(os.environ["HG9_RUN"]), os.environ.get("HG9_AGENT", "?"), Path(os.environ["HG9_AGENT_DIR"])
OUT = DIR / "out.json"
first = (DIR / "prompt-1.md").read_text() if (DIR / "prompt-1.md").exists() else P
ROLE = (re.search(r"^# Role: (.+)$", first, re.M) or re.search(r"^# Role: (.+)$", P, re.M))
ROLE = ROLE.group(1).strip() if ROLE else ""


def out(d): OUT.write_text(json.dumps(d, indent=1)); print("wrote", OUT); sys.exit(0)


def count(k):
    """How often this has happened in the whole simulation."""
    f = RUN / "simstate" / f"n-{re.sub(r'[^A-Za-z0-9]', '_', k)}"
    n = int(f.read_text()) + 1 if f.exists() else 1
    f.write_text(str(n)); return n


def git(*a, **k): return subprocess.run(["git", *a], capture_output=True, text=True, **k)


def block(tag="json"):
    return [json.loads(x) for x in re.findall(r"```json\n(.*?)\n```", P, re.S) if x.lstrip()[0] in "[{"]


def ticket(title, **k):
    return {**{"title": title, "kind": "code", "lane": "decode", "exact": True, "expected_gain_pct": 1.5, "confidence": 0.4, "cost": "S", "why": "A simulated reason with a number behind it: 3 percent of the pass.",
               "how": "Change the simulated kernel in the simulated way, then measure it.", "accept": "The gate accepts it.", "risks": "none"}, **k}


def ids(): return re.findall(r'"id": "([A-Z]+[0-9]*-\d+[a-z]?)"', first.split("# Output contract")[0])


if ROLE == "research scout":
    sid = re.search(r"scout \*\*(R\d+)", first).group(1)
    if sid == "R03" and count("R03") == 1: out({"scout": sid, "summary": "too short"})
    f = [{"claim": f"{sid}: simulated claim number {i} about the decode path of the engine", "evidence": [f"src/models/x.inc:{i}"], "kind": "read in source", "confidence": 0.5 + i / 10, "applies_to_gfx900": True} for i in range(4)]
    out({"scout": sid, "summary": "A simulated summary that is long enough to satisfy the contract of the research schema, with one sentence more.", "findings": f,
         "tickets": [ticket(f"Simulated idea of scout {sid}", lane="prefill" if sid == "R02" else "decode")] if sid in ("R01", "R02", "R05") else []})
if ROLE == "verifier":
    if count("verifier") == 1 and os.environ.get("HG9_AGENT_IDLE_MIN"): time.sleep(90)                     # a command that hangs: the idle clock must end it
    out({"checked": [{"ref": r, "verdict": "wrong" if r.endswith("R05#1") else "confirmed", "note": "opened the simulated evidence"} for r in re.findall(r'"ref": "([^"]+)"', P)[:40]]})
if ROLE == "synthesizer":
    Path(re.search(r"Write `([^`]+RESEARCH\.md)`", first).group(1)).write_text("# Research\n\n" + "Simulated synthesis line with a fact (R01#1).\n" * 120)
    out({"files": ["research/RESEARCH.md"], "changes": ["wrote the synthesis"]})
if "Write version 2 of" in first or "Write version 2 of" in P:
    q = P if "Write version 2 of" in P else first
    fs = re.findall(r"`([^`]+/docs/[a-z-]+\.md)`", q.split("Edit only")[0])
    for f in fs:
        t = Path(f).read_text()
        if f.endswith("agents.md") and count("agents.md") == 1: t = t.replace("hg9 quick", "hg9 fast")      # a lost contract: the lint must catch it
        elif f.endswith("agents.md"): t = t.replace("hg9 fast", "hg9 quick")
        Path(f).write_text(t.rstrip() + f"\n\nRevised by {AGENT} with the rig's numbers.\n")
    out({"files": [Path(f).name for f in fs], "changes": ["applied the adjudication to this document"]})
if "with fresh eyes" in first:
    n = re.search(r"^fresh(\d)-(\w+)", AGENT); new = n.group(1) == "1" and n.group(2) == "kernel"
    out({"assessment": "Simulated: one gap is left that nobody attacked, or none, depending on the round of this.", "priorities": [], "drop": [], "new_tickets": [ticket("Simulated fresh idea")] if new else [], "stop": not new, "stop_why": "" if new else "nothing left"})
if ROLE.endswith(("specialist", "expert")):
    me = re.search(r"You are the \*\*(\w+)\*\* reviewer, round (\d)", first)
    out({"reviewer": me.group(1), "verdict": "A simulated verdict that says in enough words what is sound and what is not in this plan.",
         "findings": [{"severity": s, "where": "docs/spec.md", "problem": "A simulated problem with the plan as written", "fix": "Do it differently", "evidence": "results/BASELINE.md"} for s in ("major", "minor", "minor")],
         "ticket_votes": [{"id": i, "priority": 60, "gain_pct": 1.0, "confidence": 0.4, "note": ""} for i in dict.fromkeys(ids())],
         "new_tickets": [ticket("Simulated proposal of the kernel reviewer")] if me.group(1) == "kernel" and me.group(2) == "1" else []})
if ROLE == "adjudicator":
    all_ = list(dict.fromkeys(ids()))
    if count("adj") == 1: all_ = all_[:-2] if len(all_) > 12 else all_                                   # forgets two: the check must send it back
    out({"summary": "A simulated adjudication. " * 8, "decisions": [{"title": f"Ruling number {i}", "decision": "The simulated finding is accepted as written.", "because": "The simulated evidence holds.", "overrules": ""} for i in range(6)],
         "backlog": [{"id": i, "priority": 0 if i == "SPEC-04" else max(1, 90 - 2 * n), "keep": i != "SPEC-04", "note": ""} for n, i in enumerate(all_)], "new_tickets": []})
if ROLE == "consistency checker":
    n = count("consistency")
    out({"ok": n > 1, "problems": [] if n > 1 else [{"file": "docs/spec.md", "problem": "a simulated contradiction with the directive", "fix": "say the same number"}]})
if ROLE == "code reviewer":
    tid = re.search(r"for ticket ([A-Z]+-\d+)", first).group(1)
    bad = tid == "DEC-05" and count("review-DEC-05") == 1
    out({"verdict": "fix" if bad else "approve", "exact_claim_holds": True, "issues": [{"severity": "blocking", "where": "sim/DEC-05.json", "problem": "a simulated poll without a limit", "fix": "give it one"}] if bad else [], "summary": "read"})
if ROLE == "orchestrator":
    n = count("orch")
    out({"assessment": "Simulated: the last gates taught that small kernels win and large rewrites do not, so far.", "priorities": [{"id": i, "priority": 50} for i in dict.fromkeys(ids())][:20], "drop": [],
         "new_tickets": [ticket(f"Simulated orchestrator idea {n}"), ticket(f"Simulated prefill idea {n}", lane="prefill")] if n <= 2 else [], "stop": n > 2, "stop_why": "nothing left"})
if ROLE == "healer":
    (RUN / "simstate" / "docker_ok").write_text("1"); out({"fixed": True, "cause": "the simulated /tmp was full", "did": ["emptied the simulated /tmp"]})
if ROLE == "release writer":
    Path(re.search(r"Write `([^`]+ENGINE\.md)`", first).group(1)).write_text("# Engine\n\nSimulated.\n"); out({"files": ["ENGINE.md"], "changes": ["wrote the owner's page"]})
if ROLE == "analyst":
    out({"status": "done", "summary": "Simulated table: matmuls take 61 percent of the prefill, exchanges 14, attention 12, the rest 13.", "exact": True, "evidence": ["hg9 profile prefill: simulated output"], "lessons": ["the x8 card waits"],
         "follow_ups": [ticket("Simulated follow-up of the prefill table", lane="prefill")]})
if "implementer" in ROLE:
    tid = re.search(r"Ticket \*\*([A-Z]+-\d+)\*\*", first)
    tid = tid.group(1) if tid else re.match(r"([A-Z]+-\d+)", AGENT).group(1)
    w = Path(os.environ["HG9_WT"]); (w / "sim").mkdir(exist_ok=True); f = w / "sim" / f"{tid}.json"; n = count(f"impl-{tid}")
    gone = re.search(r"`git diff (\w+) (\w+)`", P)
    if gone:                                                                                               # trunk gave up a change this branch carries
        git("-C", str(w), "reset", "-q", "--hard", "hg9/trunk")
        own = git("-C", str(w), "diff", "--binary", gone.group(1), gone.group(2)).stdout
        if subprocess.run(["git", "-C", str(w), "apply", "--3way"], input=own, text=True, capture_output=True).returncode: (w / "sim" / "shared.txt").write_text("both\n")
        git("-C", str(w), "add", "-A"); git("-C", str(w), "commit", "-qm", "own work on the restored trunk")
    elif "Merge `hg9/trunk`" in P or "The gate sent" in P or "no longer merges" in P:
        if git("-C", str(w), "merge", "-q", "--no-edit", "hg9/trunk").returncode:
            (w / "sim" / "shared.txt").write_text("both\n"); git("-C", str(w), "add", "-A"); git("-C", str(w), "commit", "-qm", "resolve")
    d, ok, exact = {}, "done", True
    if tid == "DEC-01": d = {"decode": 1.02}
    elif tid == "DEC-02":
        d = {"decode": 1.03}; b = w / "sim" / "x.break"
        b.write_text("") if n == 1 else b.unlink(missing_ok=True)
    elif tid == "DEC-03": d = {"decode": 1.025, "text": "changed " if n == 1 else ""}
    elif tid == "DEC-04": d = {"decode": 0.97}
    elif tid == "PF-01": d = {"prefill": 1.06}
    elif tid == "QNT-01": d, exact = {"decode": 1.05, "kld": 0.001}, False
    elif tid == "QNT-02": d, exact = {"decode": 1.06, "kld": 0.02}, False
    elif tid == "PF-04": d, exact = {"prefill": 1.12, "kld": 0.0005}, False
    elif tid == "PF-05": d, exact = {"prefill": 1.08, "kld": 0.0005, "acc": 12}, False                     # passes every gate and loses accuracy: the audit must find it
    elif tid == "DEC-06": d = {"decode": 1.01, "crash": n == 1}
    elif tid in ("DEC-05", "DEC-07"): d = {"decode": 1.015}; (w / "sim" / "shared.txt").write_text(tid + "\n")
    elif tid == "DEC-08": d = {"decode": 1.04, "widths_ok": n > 1}
    elif sum(map(ord, tid)) % 3 == 0: ok = "no_gain"
    else: d = {"decode": 1 + (sum(map(ord, tid)) % 4) / 200}
    f.write_text(json.dumps(d)); time.sleep(0.05)
    cl = RUN / "simstate" / "cli.log"
    if tid == "DEC-07" and not (cl.exists() and cl.read_text().count("=== hg9") == 10):                    # one ticket uses every agent command
        with open(RUN / "simstate" / "cli.log", "w") as L:
            for c in ("build", "quick", "quick both", "exact", "ab", "gpu --max 60 -- echo on-the-cards", "cpu -- echo in-the-container", "profile parts", "ceilings", "status"):
                r = subprocess.run("hg9 " + c, shell=True, capture_output=True, text=True, cwd=w); L.write(f"=== hg9 {c}: rc {r.returncode}\n{r.stdout[-3000:]}{r.stderr[-2000:]}\n"); L.flush()
    if ok == "done": git("-C", str(w), "add", "-A"); git("-C", str(w), "commit", "-qm", f"{tid}: simulated change {n}")
    out({"status": ok, "summary": "A simulated change to the engine with its simulated measurement, long enough for the schema.", "exact": exact, "evidence": ["hg9 quick: simulated"], "lessons": [f"{tid} taught something"], "follow_ups": []})
print("actor: no role in the prompt:", P[:200]); sys.exit(0)
