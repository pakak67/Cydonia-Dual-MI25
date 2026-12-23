# Controller workflow defects: T-167 reproduction and minimal patches

Ticket **T-167** (measure, lane quality, CPU-only). Measured 2026-12-21 01:50-01:58 UTC against package HEAD `2a15540` (`T-143: blocked`) and engine trunk `fb5aa18e6e6f841242c2d4e45f811b839143a35c`.

Scope kept: **no GPU command, no GPU lease, no network, no edit to `forge/`, `config.env`, `systemd/`, benchmark prompts, `run/state/`, the main checkout `run/engine`, or another worktree.** The reproduction imports `forge` from the package in a scratch Python script that works only in `tempfile.mkdtemp()` package/run trees and silences forge logging. The only new files written are `results/controller-workflow-defects.py` (reproducer) and this report.

Result: **all five defects reproduced** with exact output below. `python3 -m unittest tests.test_units.Contracts` passes (7/7, 0.033 s). No forbidden file was changed (`git status` in the package showed only the two new `results/` files while the measurements ran).

## Expectations (stated before measuring)

| # | Prediction before running | What a different outcome would have meant |
|---|---|---|
| a | The old adjudication schema (`a1fbcdc`: backlog `maxItems 70`, decisions `maxItems 60`, new_tickets `20`) rejects a 76-entry backlog and >60 decisions; the current file (`1d6f88c`: 300/300/40) accepts them. A 70-entry backlog passes the old schema but fails `campaign.adjudicate`'s check because 76 queued ids are missing; a 76-entry backlog fails the old schema before the check runs. So 76 queued tickets cannot fit the old contract. | No repro would mean the old schema did not bind the adjudicator; a call without errors would mean the ticket's premise (76 queued, 70 cap) was wrong. It held. |
| b | `Runner.run` makes 4 contract attempts (initial + 3 repairs, `repairs=3`), returns `ok=False`; `adjudicate` raises; `design()` catches the exception per phase and still calls `documents()` with `reviews/adjudication.json` and `reviews/ADJUDICATION.md` absent. | If `Runner.run` stopped earlier or `design()` did not continue, the lost-adjudication path would be less severe. It continued exactly as predicted. |
| c | `adjudicate()` and `orchestrate()` apply `keep:false`, `priority` and `drop` only to `status == "queued"`; ready tickets including `T-139` are untouched. `Backlog.next()` silently ignores a dependency id absent from the backlog. | If ready tickets were dropped/re-ranked, the queue bypass would not exist; if missing deps raised or blocked, `T-139` could not have become ready. Both defects reproduced. |
| d | The prebuild loop submits ready tickets in `state["tickets"]` insertion order, not priority order; the first three slots can go to lower-priority tickets while higher-priority ones wait for, or miss, the first build wave. | If `by_status("ready")` were priority sorted, no inversion would be possible from this loop. It is insertion-order, and the inversion reproduced. |
| e | A config-only candidate returns `Arm.bin` under the **old** trunk commit's `run/builds/<old>/bin` while `Arm.commit` is the new merge commit. Gate acceptance advances `hg9/trunk` without creating `run/builds/<new>/bin`, so the next `trunk_arm()` runs the build path. | If `store_build`/hardlinking happened on acceptance, the next trunk arm would not rebuild; the reproduced path and the CFG-01 26-minute build show it does. It held. |

## Cost and repeatability

There is no GPU timing or trace in this ticket, so there is no traced-vs-untraced GPU overhead to subtract; the measured cost is CPU wall time of the reproducer and the unit tests:

```
$ cd /home/user/helios900/helios-g9
$ /usr/bin/time -f 'run_seconds=%e' python3 results/controller-workflow-defects.py
run_seconds=0.63
run_seconds=0.77
run_seconds=0.93
```

Three runs (0.63/0.77/0.93 s, spread 0.30 s) produced identical output after normalising the temp-root path and the synthetic git commit hashes (`git commit` hashes vary with the temp repo timestamp; the 8-hex `trunk-...` build label moves with them). The script's structured output is deterministic for (a)-(d) and has the same structure/values for (e). No live campaign state is read or written by the reproducer.

```
$ python3 -m unittest tests.test_units.Contracts -v
test_documents (tests.test_units.Contracts.test_documents) ... ok
test_json_out_of_text (tests.test_units.Contracts.test_json_out_of_text) ... ok
test_launch_configuration (tests.test_units.Contracts.test_launch_configuration) ... ok
test_schema_subset (tests.test_units.Contracts.test_schema_subset) ... ok
test_seed_backlog (tests.test_units.Contracts.test_seed_backlog) ... ok
test_settings (tests.test_units.Contracts.test_settings) ... ok
test_workflow_map_matches_the_code (tests.test_units.Contracts.test_workflow_map_matches_the_code) ... ok
----------------------------------------------------------------------
Ran 7 tests in 0.033s
OK
```

Only `Contracts` was run, per the ticket; the long simulation tests in `tests/test_units.py` were not run.

## Summary

| Item | Defect | Code (package-relative) | Reproduced result | Minimal patch |
|---|---|---|---|---|
| a | Adjudication/orchestration schema maxima cannot hold the live queue; schema is loaded once per process | `forge/agent.py:375`; `forge/schema.py:46-47`; `workflow/schemas/adjudication.json:7,18,22`; `workflow/schemas/orchestrate.json:6-9`; `forge/campaign.py:38,378-382`; `forge/tickets.py:16-27` | Old 70/60 rejects 76 backlog and 66/156 decisions; 70 backlog passes schema but misses 6 ids in the check; current 300/300 accepts both; old orchestrate 70/30 rejects 76/31. Historical 01:59:45 prompt carried old 70/60 with 83 open queued ids; after restart 02:01:37 prompt carried 300/300 with 76 open. | Already raised in `1d6f88c`; document restart requirement after any schema edit. |
| b | Review/adjudication failure is swallowed; documents run without `ADJUDICATION.md` | `forge/agent.py:312-313,372-388,383-385`; `forge/campaign.py:374-402,185-205,405-447` | `Runner.run` = 4 attempts, `ok=False`, reason `contract: ...`; `adjudicate` raises; phases end `research=done, review=failed, documents=done`; both adjudication files absent when documents is called. New 300/300 schema: 1 attempt, both files present. | Fail review loudly, or write an `ADJUDICATION.md` stub on failure before continuing; never enter `documents()` with neither file. |
| c | Ready tickets bypass adjudication/orchestrate drops and re-ranking; dangling `depends` silently ignored | `forge/campaign.py:391-398,806-813,933-936`; `forge/tickets.py:92-93,101-104` | Queued tickets get dropped/re-ranked; ready `CFG-03/04`, `HOST-02`, `T-139` stay `ready` with unchanged priority despite `keep:false`, `priority 1/2/5`, `drop`; `Backlog.next` returns `T-139` with missing `R14-01`. Live snapshot 01:55:15 UTC: 18 ready; `T-139` ready 0.0 depends `R14-01` missing. | Apply `keep/drop/priority` to `ready` too in both loops (drop worktree on drop); reject/drop missing dependency ids instead of `continue`. |
| d | Prebuild iterates ready tickets in state insertion order, not priority | `forge/campaign.py:945-948`; `forge/tickets.py:70-72,92-93` | First wave cap 3 submits `CFG-03(60), CFG-04(70), CFG-05(55)` while priority-sorted first three are `CFG-06(88), CFG-08(87), CFG-07(85)`. Live ready insertion order still starts `CFG-03(60), CFG-04(70), CFG-05(55)`. | `for t in sorted(b.by_status("ready"), key=lambda t: (-t["priority"], t["created"])):`. |
| e | Config-only accept moves trunk without storing binaries under the new commit, forcing a full rebuild | `forge/engine.py:173-180,191-208,255-280`; `forge/campaign.py:642-651` | Synthetic: `arm.commit` new, `arm.bin` under old build dir, `builds/<new>/bin` absent before and after advance; next `trunk_arm` invokes `build` and creates it. Historical CFG-01: diff is only `hg9/config.json` (1 line); accepted 21:18:17; `run/logs/build/trunk-e02a9b25.log` and `builds/e02a9b25d433` both end 21:44:54 (26m37s). | Hardlink (fallback copy) the reused binaries into `cfg.builds / c[:12] / "bin"` in the config-only branch of `candidate()`. |

## Reproducer command and full output

Command (from package root):

```
python3 results/controller-workflow-defects.py
```

Output of the recorded run (`/tmp/t167_run1.out`; temp paths and hashes vary per run):

```
== (a) adjudication/orchestration schema maxima: old file (a1fbcdc) vs current file ==
old adjudication maxItems: {'decisions': 60, 'backlog': 70, 'new_tickets': 20}
new adjudication maxItems: {'decisions': 300, 'backlog': 300, 'new_tickets': 40}

backlog cap vs campaign check (queued ids = 76):
  backlog=70 decisions=5 | old schema: [] | adjudicate check: ['the backlog ranking misses T-071, T-072, T-073, T-074, T-075, T-076'] | new schema: []
  backlog=76 decisions=5 | old schema: ['$.backlog: 76 items, at most 70 allowed'] | adjudicate check: [] | new schema: []

decisions cap (backlog=70 for old schema so only decisions can fail; backlog=76 for new schema):
  decisions= 60 | old schema: [] | new schema: []
  decisions= 66 | old schema: ['$.decisions: 66 items, at most 60 allowed'] | new schema: []
  decisions=156 | old schema: ['$.decisions: 156 items, at most 60 allowed'] | new schema: []
  round-1 review findings (blocker+major): 66; rounds 1+2: 156 (counted from reviews/r[12]-*.json)

orchestrate maxItems old: {'priorities': 70, 'drop': 30, 'new_tickets': 10} new: {'priorities': 300, 'drop': 100, 'new_tickets': 10}
  orchestrate priorities=76 drop=31 | old schema: ['$.priorities: 76 items, at most 70 allowed', '$.drop: 31 items, at most 30 allowed'] | new schema: []

== (b) Runner.run repairs=3 -> adjudicate raises -> design() documents without ADJUDICATION.md ==
old-schema case (loaded schema snapshot: decisions<=60, backlog<=70):
  Runner.run attempts (initial + 3 repairs): 4
  attempt 2 prompt starts: 'Your output does not meet the contract yet:'
  result.json ok=False reason='contract: $.decisions: 66 items, at most 60 allowed; $.backlog: 76 items, at most 70 allowed'
  phases: {'research': 'done', 'review': 'failed', 'documents': 'done'}
  review phase note: RuntimeError: adjudication: contract: $.decisions: 66 items, at most 60 allowed; $.backlog: 76 items, at most 70 allowed; going on with what there is
  documents called: {'called': True, 'adjudication_json': False, 'adjudication_md': False}
  reviews/adjudication.json exists: False | reviews/ADJUDICATION.md exists: False

new-schema case (backlog<=300, decisions<=300, doc has 76 backlog / 66 decisions):
  Runner.run attempts: 1 ok=True reason='completed'
  phases: {'research': 'done', 'review': 'done', 'documents': 'done'}
  documents called: {'called': True, 'adjudication_json': True, 'adjudication_md': True}

current-schema check-failure case (70 backlog entries for 76 queued ids):
  Runner.run attempts: 4 ok=False reason='contract: the backlog ranking misses T-071, T-072, T-073, T-074, T-075, T-076'

== (c) ready tickets bypass adjudicate()/orchestrate() drops; missing depends ignored ==
adjudicate(5):
  5 decisions, 8 open tickets
  T-901   before=('queued', 50.0)         after=('queued', 55)
  T-902   before=('queued', 49.0)         after=('dropped', 49.0)
  T-903   before=('queued', 48.0)         after=('dropped', 48.0)
  T-904   before=('queued', 47.0)         after=('queued', 30)
  T-905   before=('queued', 46.0)         after=('queued', 30)
  T-906   before=('queued', 45.0)         after=('queued', 30)
  T-907   before=('queued', 44.0)         after=('queued', 30)
  T-908   before=('queued', 43.0)         after=('queued', 30)
  T-909   before=('queued', 42.0)         after=('queued', 30)
  T-910   before=('queued', 41.0)         after=('queued', 30)
  CFG-03  before=('ready', 60.0)          after=('ready', 60.0)
  CFG-04  before=('ready', 70.0)          after=('ready', 70.0)
  HOST-02 before=('ready', 82.0)          after=('ready', 82.0)
  T-139   before=('ready', 0.0)           after=('ready', 0.0) depends=['R14-01']
  missing dep R14-01 in backlog: False
  ready tickets in backlog now: [('CFG-03', 'ready', 60.0), ('CFG-04', 'ready', 70.0), ('HOST-02', 'ready', 82.0), ('T-139', 'ready', 0.0)]

orchestrate():
  T-901   status='queued'   priority=66
  T-904   status='dropped'  priority=47.0
  CFG-03  status='ready'    priority=60.0
  CFG-04  status='ready'    priority=70.0
  HOST-02 status='ready'    priority=82.0
  T-139   status='ready'    priority=0.0

dangling depends in Backlog.next:
  R14-01 present: False
  next(('config','host')) returned: ('T-139', ['R14-01'], 'queued')

== (d) prebuild selection order is state-dict insertion order, not priority ==
  state insertion order (Backlog.by_status): [('CFG-03', 60.0), ('CFG-04', 70.0), ('CFG-05', 55.0), ('CFG-06', 88.0), ('CFG-07', 85.0), ('CFG-08', 87.0), ('CFG-09', 62.0), ('CFG-10', 50.0), ('CFG-11', 52.0), ('CFG-12', 48.0), ('HOST-02', 82.0), ('HOST-03', 58.0), ('HOST-04', 56.0), ('T-107', 8.4), ('T-110', 1.7), ('T-118', 64.0), ('T-120', 1.5), ('T-139', 0.0)]
  priority-sorted order:                     [('CFG-06', 88.0), ('CFG-08', 87.0), ('CFG-07', 85.0), ('HOST-02', 82.0), ('CFG-04', 70.0), ('T-118', 64.0), ('CFG-09', 62.0), ('CFG-03', 60.0), ('HOST-03', 58.0), ('HOST-04', 56.0), ('CFG-05', 55.0), ('CFG-11', 52.0), ('CFG-10', 50.0), ('CFG-12', 48.0), ('T-107', 8.4), ('T-110', 1.7), ('T-120', 1.5), ('T-139', 0.0)]
  prebuild submissions in first build() iteration (cap 3): ['CFG-03', 'CFG-04', 'CFG-05']
  priority-sorted first 3: ['CFG-06', 'CFG-08', 'CFG-07']
  priority of prebuilt: {'CFG-03': 60.0, 'CFG-04': 70.0, 'CFG-05': 55.0} | skipped higher priorities: ['CFG-06', 'CFG-08', 'CFG-07']

== (e) config-only candidate returns old trunk bin; accept moves trunk; next trunk_arm rebuilds ==
  old trunk head: 877cf9930146f9580790dfd21796bae4270ed151
  branch commit:  cffee0df7d34e32c46551029a5bd44c848091ef2
  candidate arm.commit: a6c1c6c4ddf11921cc1ddf67350e1c6b246c5529  kind='' detail=''
  candidate arm.bin: /tmp/t167-e-xolhsv_w/pkg/run/builds/877cf9930146/bin
  arm.bin is under old trunk build dir: True
  builds/<arm.commit[:12]>/bin exists before accept: False
  after advance_trunk: hg9/trunk = a6c1c6c4ddf11921cc1ddf67350e1c6b246c5529
  builds/<new_trunk[:12]>/bin exists right after accept: False
  old bin still exists: True
  trunk_arm(new head) invoked build: [('/tmp/t167-e-xolhsv_w/pkg/run/wt/_trunk', 'trunk-a6c1c6c4')]
  new arm.bin now: /tmp/t167-e-xolhsv_w/pkg/run/builds/a6c1c6c4ddf1/bin (exists=True)
```

(`/tmp/t167-e-xolhsv_w` is a temp directory created by the reproducer; the path and commit hashes vary per run.)

## (a) Schema maxima and the loaded-schema snapshot

**Code.** `workflow/schemas/adjudication.json` lines 7, 18, 22 now hold `decisions.maxItems=300`, `backlog.maxItems=300`, `new_tickets.maxItems=40`; `workflow/schemas/orchestrate.json` lines 6-9 hold `priorities.maxItems=300`, `drop.maxItems=100`, `new_tickets.maxItems=10`. The old delivered file at package commit `a1fbcdc` had adjudication 60/70/20 and orchestrate 70/30/10; commit `1d6f88c` ("review round 2", 2026-12-20 01:59:45) shows the exact change:

```
$ git -C /home/user/helios900/helios-g9 show --stat 1d6f88c
...
 workflow/schemas/adjudication.json |   6 +-
 workflow/schemas/orchestrate.json  |   4 +-
...
```

`forge/campaign.py:377-386` calls `Runner.run(..., self.schemas["adjudication"], check=check)`; the check at `:378-382` requires every id in `by_status("queued")` to appear in `d["backlog"]`. `forge/tickets.py:16-27` loads every `workflow/schemas/*.json` once, and `forge/campaign.py:38` calls `load_schemas(cfg.root)` once in `Campaign.__init__`. `forge/schema.py:46-47` rejects arrays above `maxItems`.

**Reproduction.** The reproducer adds 76 queued tickets through the real `Backlog.add` and validates adjudication dicts built against those ids with the old schema (read from `git show a1fbcdc:workflow/schemas/adjudication.json`, with `$ticket` expanded as `load_schemas` does) and the current schema. It also counts review findings from the package's `reviews/r[12]-*.json`:

| Case | Old schema (`a1fbcdc`) | `adjudicate` check | Current schema |
|---|---|---|---|
| backlog 70 entries | `[]` | fails, misses T-071..T-076 | `[]` |
| backlog 76 entries | `['$.backlog: 76 items, at most 70 allowed']` | `[]` | `[]` |
| decisions 60 | `[]` | — | `[]` |
| decisions 66 | `['$.decisions: 66 items, at most 60 allowed']` | — | `[]` |
| decisions 156 | `['$.decisions: 156 items, at most 60 allowed']` | — | `[]` |

Round 1 has 7 blockers + 59 majors = **66** blocker/major findings; rounds 1+2 have 17 blockers + 139 majors = **156**. The old decisions cap of 60 was therefore already exceeded by round 1 alone.

**Historical evidence of the loaded schema and the restart requirement.**

- Package `workflow/schemas/adjudication.json` mtime is `2026-12-20 01:49:13.254 UTC`; package commit `1d6f88c` is 01:59:45.
- `run/state/events.jsonl:85` records the campaign start at `2026-12-19T23:38:53+00:00` — the process that loaded the old 70/60/20 schema. It was stopped/restarted at `2026-12-20T02:01:32+00:00` (`run/state/events.jsonl:162,165`).
- The first adjudication agent prompt, `run/agents/1220-015945-adjudication/prompt-1.md`, was written at 01:59:45, before that restart. It contains **83 open queued ids** and an embedded adjudication schema with `(backlog, decisions, new_tickets) maxItems = (70, 60, 20)`.
- The adjudication prompt after the restart, `run/agents/1220-020137-adjudication/prompt-1.md` (02:01:37), contains **76 open queued ids** and embedded maxItems `(300, 300, 40)`. The successful final adjudication prompt `run/agents/1220-044006-adjudication/prompt-1.md` (04:40:06) has the same 76 ids and `(300, 300, 40)`; its `result.json` reports `ok=true`, 46 decisions, 76 backlog entries, 2 new tickets, and `run/state/events.jsonl:193` records `review: done (46 decisions, 67 open tickets)`.
- **Live process check at 2026-12-21 01:55 UTC:** `ps -o pid,lstart,cmd -p 3202` and `systemctl show hg9-campaign.service -p MainPID -p ExecMainStartTimestamp` show the running controller is PID 3202, started `2026-12-20 20:36:37 UTC`, i.e. after the 01:49:13 schema edit. So the currently running service already holds the 300/300 schema (the ticket's "loaded at 23:38" snapshot belonged to the earlier 2026-12-19 23:38:53 process). **Any future edit to `workflow/schemas/*.json` still requires restarting `hg9-campaign`**, because no reload path exists (`forge/campaign.py:38`, `forge/tickets.py:16-27`); the schema is embedded in the agent prompt and used for validation only from `self.schemas`.

**Outcome meaning.** Raising the file maxima fixed the capacity for 76 queued / 66+ decisions only after the 02:01:32 restart; had the 01:59:45 adjudicator delivered a full 83-ticket ranking or >60 decisions, `Runner.run` would have burned 4 contract rounds and failed. The current 300/300/40 limits leave headroom for up to 300 queued tickets and 300 decisions (live total tickets 123 at 01:55 UTC; queued 37, ready 18); if the queue can exceed 300, raise the maxima and restart together.

## (b) Runner.run contract loop, adjudicate raise, design() continues to documents

**Code.** `Runner.run` defaults `repairs=3` (`forge/agent.py:312-313`). On a schema or `check` failure it sets `res.reason = "contract: ..."`, increments `fixes`, and breaks when `fixes > repairs` (`forge/agent.py:372-388`, especially `:381-385`). That is 4 completed agent calls: initial attempt plus 3 repairs. `adjudicate()` raises `RuntimeError(f"adjudication: {r.reason}")` when `not r.ok` (`forge/campaign.py:387-388`), before writing `reviews/adjudication.json` (`:389`). `design()` runs phases in a `for` loop, catches any non-`Stopped`/`ApiDown` exception, marks the phase failed with `... going on with what there is`, and continues to the next phase (`forge/campaign.py:185-205`, especially `:188,193-200`). `documents()` then instructs authors to "Apply `reviews/ADJUDICATION.md`" (`:418`) and the consistency agent to check the documents "against `reviews/ADJUDICATION.md`" (`:426`) without any existence guard.

**Reproduction.** The reproducer creates a temp package with the real `reviews/r1-*.json` and `r2-*.json`, no `reviews/adjudication.json` or `ADJUDICATION.md`, 76 queued tickets, a real `Runner` whose `_once` stub writes a directory `out.json` with 76 backlog entries and 66 decisions, and calls real `design()` with a recording stub for `documents()`.

- **Old schema snapshot (decisions<=60, backlog<=70):** 4 attempts; attempt 2 prompt starts `Your output does not meet the contract yet:`; `result.json` is `ok=False, reason='contract: $.decisions: 66 items, at most 60 allowed; $.backlog: 76 items, at most 70 allowed'`; phases end `{'research': 'done', 'review': 'failed', 'documents': 'done'}`; review note is `RuntimeError: adjudication: contract: ...; going on with what there is`; `documents called: {'called': True, 'adjudication_json': False, 'adjudication_md': False}`; both files are absent on disk.
- **Current 300/300 schema, same valid 76-backlog/66-decision document:** 1 attempt, `ok=True`, reason `completed`; phases `review=done, documents=done`; both `reviews/adjudication.json` and `reviews/ADJUDICATION.md` exist when documents is called.
- **Current schema with 70 backlog entries (schema passes, coverage check fails):** 4 attempts, `ok=False`, `reason='contract: the backlog ranking misses T-071, T-072, T-073, T-074, T-075, T-076'`.

So both failure channels are real: the 70/60 schema cap fails at validation; a short backlog fails `check`; both burn 4 attempts and raise through `adjudicate()` into `design()`'s swallow-and-continue path. In the old-schema case the entire review/adjudication is lost (`reviews/adjudication.json` and `reviews/ADJUDICATION.md` absent), while documents begin with v1 text and missing inputs.

## (c) Ready-ticket bypass and dangling depends

**Code.** `adjudicate()` applies backlog entries only when `t["status"] == "queued"` (`forge/campaign.py:391-398`); `orchestrate()` applies priorities and drops only when `t["status"] == "queued"` (`forge/campaign.py:806-813`), even though the orchestrator prompt includes `ready` in `brief_all(('queued','implementing','ready','gating'))` (`:800`). Config/host tickets start before review finishes because `build()` starts them as soon as the baseline stands (`forge/campaign.py:933-936`), so `ready` tickets already exist when adjudication runs. `Backlog.by_status` preserves `state.d["tickets"]` insertion order (`forge/tickets.py:92-93`; `add` inserts at `:70-72`). `Backlog.next` skips a dependency id not present in the backlog (`forge/tickets.py:101-104`: `if o is None: continue`).

**Reproduction.** `adjudicate(5)` with a valid document whose `backlog` includes queued `T-901..T-910` and ready `CFG-03` (keep:false, priority 1), `CFG-04` (priority 1), `HOST-02` (keep:false, priority 1), `T-139` (keep:false, priority 5, depends `R14-01`):

| Ticket | Before | After adjudicate | Requested in backlog |
|---|---|---|---|
| T-901 | queued 50.0 | queued 55 | priority 55 → applied |
| T-902 | queued 49.0 | dropped 49.0 | priority 0 → dropped |
| T-903 | queued 48.0 | dropped 48.0 | keep:false → dropped |
| T-904..T-910 | queued 47.0..41.0 | queued 30 | priority 30 → applied |
| CFG-03 | ready 60.0 | ready 60.0 | keep:false, priority 1 → **ignored** |
| CFG-04 | ready 70.0 | ready 70.0 | priority 1 → **ignored** |
| HOST-02 | ready 82.0 | ready 82.0 | keep:false, priority 1 → **ignored** |
| T-139 | ready 0.0 | ready 0.0 | keep:false, priority 5 → **ignored** |

`orchestrate()` with priorities `CFG-03->1, CFG-04->2, T-901->66` and drops `HOST-02, T-139, T-904`: queued `T-901` becomes 66 and queued `T-904` is dropped; ready `CFG-03` stays 60.0, `CFG-04` stays 70.0, `HOST-02` stays ready 82.0, `T-139` stays ready 0.0.

`Backlog.next(("config","host"))` on a queued `T-139` with `depends=["R14-01"]`, where `R14-01` is not in the backlog: `R14-01 present: False`; returned `('T-139', ['R14-01'], 'queued')`. The missing dependency is silently treated as satisfied.

**Live state snapshot** (read-only, `2026-12-21T01:55:15Z`, `run/state/campaign.json`; counts move as the campaign runs):

```
counts {'accepted': 2, 'done': 2, 'dropped': 15, 'failed': 36, 'gating': 1, 'implementing': 10, 'queued': 37, 'ready': 18, 'rejected': 2}
ready_state_order [('CFG-03','config',60), ('CFG-04','config',70), ('CFG-05','config',55), ('CFG-06','config',88), ('CFG-07','config',85), ('CFG-08','config',87), ('CFG-09','config',62), ('CFG-10','config',50), ('CFG-11','config',52), ('CFG-12','config',48), ('HOST-02','host',82), ('HOST-03','host',58), ('HOST-04','host',56), ('T-107','config',8.4), ('T-110','config',1.7), ('T-118','code',64), ('T-120','config',1.5), ('T-139','config',0.0)]
T-139 ready 0.0 depends ['R14-01'] branch t/T-139 base fb5aa18... commit 504905e20b14 missing_dep ['R14-01']
T-109 implementing 50 depends ['R02-XCH-BLKS'] missing_dep ['R02-XCH-BLKS']
T-126 queued 33 depends ['R09-01'] missing_dep ['R09-01']
T-130 queued 45 depends ['R10-02'] missing_dep ['R10-02']
T-143 failed 55 depends ['HW-01'] missing_dep ['HW-01']
```

The 18 ready tickets include config/host candidates that `research/RESEARCH.md` already calls no-ops or slower (`research/RESEARCH.md:375-378,431-436,526-528`: CFG-03/04/05/07/08/11 and T-107; `docs/directive.md:117` recommends they not consume gate turns). Because the adjudication and orchestration loops skip `ready`, they remain in the ready queue and will be gated by `build()` line 950's `-priority` order; CFG-06 is priority 88 (top) but CFG-08 87, CFG-07 85, HOST-02 82, CFG-04 70, T-118 64, CFG-09 62, CFG-03 60, HOST-03 58, HOST-04 56, CFG-05 55, CFG-11 52, CFG-10 50, CFG-12 48 all sit ahead of lower-priority useful work. T-139 (priority 0.0, dangling R14-01) is ready and cannot be dropped by either agent.

## (d) Prebuild order

**Code.** `forge/campaign.py:945-948`:

```python
head = engine.trunk_head(c)
for t in b.by_status("ready"):
    if t.get("base") != head and t["id"] not in pre and len(pre) < 3:
        pre[t["id"]] = builders.submit(self.prebuild, t["id"])
```

`by_status("ready")` returns state dict values in insertion order (`forge/tickets.py:92-93`); tickets are inserted in `Backlog.add` at `self.all[tid] = rec` (`forge/tickets.py:70-72`). Gate selection at `:950` is sorted by `-priority`, so the prebuild path and the gate path disagree.

**Reproduction.** The reproducer inserts the live ready ticket order/priorities from the 01:55:15 snapshot (all `base="oldhead"` so every ready ticket qualifies for prebuild), runs the real `Campaign.build()` one iteration with a fake `ThreadPoolExecutor` (prefix `"build"` records submissions), PAUSE set, and stops via `Stopped` from the stubbed sleep. Exact output:

```
prebuild submissions in first build() iteration (cap 3): ['CFG-03', 'CFG-04', 'CFG-05']
priority-sorted first 3: ['CFG-06', 'CFG-08', 'CFG-07']
priority of prebuilt: {'CFG-03': 60.0, 'CFG-04': 70.0, 'CFG-05': 55.0} | skipped higher priorities: ['CFG-06', 'CFG-08', 'CFG-07']
```

CFG-03 (priority 60), CFG-04 (70), CFG-05 (55) take the 3 builder slots; CFG-06 (88), CFG-08 (87), CFG-07 (85) wait. This matches the ticket's 21:44 inversion (CFG-02/03/04 before HOST-01/CFG-06); the live state order still has CFG-03/04/05 first.

## (e) Config-only accept does not store binaries under the new trunk commit

**Code.** `forge/engine.py:255-280` `candidate()` merges trunk and branch into a fresh worktree, validates config, and if `only_config_changed(cfg, c, h)` (`:191-193`: only `hg9/config.json`, `docs/`, `*.md`) returns

```python
return Arm(tid, trunk_arm(cfg, gpu).bin, conf, c), "", ""
```

at `:275-276` — the arm's `bin` is the **old** trunk's `run/builds/<h[:12]>/bin`, while `arm.commit` is the new merge commit `c`. The normal code path at `:277-280` builds and calls `store_build(cfg, t, c)`. `store_build` (`:173-180`) is the only writer of `run/builds/<commit[:12]>/bin`; `trunk_arm` (`:196-208`) checks `if not all((d / b).exists() for b in BINS)` and otherwise creates a `_trunk` worktree and calls `build(cfg, gpu, t, f"trunk-{h[:8]}")`. Gate acceptance calls `engine.advance_trunk(c, arm.commit, tag, ...)` (`forge/campaign.py:644`), updates `state["trunk"]` (`:646`) and records accepted (`:650`), with no binary copy.

**Reproduction.** The reproducer creates a temp git engine repo at trunk `h` with `hg9/config.json`, stores dummy binaries in `run/builds/<h[:12]>/bin`, commits a config-only branch, and calls real `engine.candidate()`, `engine.advance_trunk()`, then `engine.trunk_arm()` with a stubbed `engine.build` that records calls and creates dummy binaries:

```
old trunk head: 877cf9930146f9580790dfd21796bae4270ed151
branch commit:  cffee0df7d34e32c46551029a5bd44c848091ef2
candidate arm.commit: a6c1c6c4ddf11921cc1ddf67350e1c6b246c5529  kind='' detail=''
candidate arm.bin: /tmp/t167-e-xolhsv_w/pkg/run/builds/877cf9930146/bin
arm.bin is under old trunk build dir: True
builds/<arm.commit[:12]>/bin exists before accept: False
after advance_trunk: hg9/trunk = a6c1c6c4ddf11921cc1ddf67350e1c6b246c5529
builds/<new_trunk[:12]>/bin exists right after accept: False
old bin still exists: True
trunk_arm(new head) invoked build: [('/tmp/t167-e-xolhsv_w/pkg/run/wt/_trunk', 'trunk-a6c1c6c4')]
new arm.bin now: /tmp/t167-e-xolhsv_w/pkg/run/builds/a6c1c6c4ddf1/bin (exists=True)
```

**Historical CFG-01 evidence.** `git -C run/engine diff 7e7ba3f e02a9b2 --stat` (and `git show --stat e02a9b2`) shows **only `hg9/config.json | 2 +-`**: CFG-01 was config-only. `run/logs/forge.log:145` logs `[ticket-accepted] CFG-01 ...` at `2026-12-19T21:18:17+00:00`. The new trunk build log `run/logs/build/trunk-e02a9b25.log` and `run/builds/e02a9b25d433` both have mtime `2026-12-19 21:44:54 UTC`; the log runs `[1/192]` to `[192/192]` targets and `run/logs/build/cache-reconfigure.log` shows a fresh CMake configure for `e02a9b2` in `run/wt/_trunk/build`. From the acceptance log to the build mtime is 26m37s (the ticket cites 21:18:21-21:44:54, 26m33s).

## Minimal patch text (owner/controller; agents must not edit `forge/`)

All patches are against current package files. None of them was applied by T-167 (forbidden). Patches (1)-(5) are the minimum for the reproduced defects; (6) is recommended for dangling dependencies.

### 1. Schema maxima (already applied in `1d6f88c`; document restart requirement)

`workflow/schemas/adjudication.json` (already current at lines 7,18,22):

```diff
-   "type": "array", "minItems": 5, "maxItems": 60,
+   "type": "array", "minItems": 5, "maxItems": 300,
...
-  "backlog": {"type": "array", "minItems": 10, "maxItems": 70, "items": {
+  "backlog": {"type": "array", "minItems": 10, "maxItems": 300, "items": {
...
-  "new_tickets": {"type": "array", "maxItems": 20, "items": {"$ticket": true}}
+  "new_tickets": {"type": "array", "maxItems": 40, "items": {"$ticket": true}}
```

`workflow/schemas/orchestrate.json` (already current at lines 6-9): `priorities` 70 → 300, `drop` 30 → 100, `new_tickets` stays 10.

Documentation sentence to add near `docs/workflow.md:47` ("the controller loads schemas at start (`forge/campaign.py:38`)"):

> `workflow/schemas/*.json` is read once by `load_schemas()` at `Campaign.__init__` (`forge/campaign.py:38`; `forge/tickets.py:16-27`). After editing a schema, restart `hg9-campaign`; a running controller keeps the old `maxItems` in `self.schemas` and in the prompt it sends. Example: the 2026-12-19 23:38:53 start kept backlog/decisions 70/60 at 01:59:45; the 02:01:32 restart loaded 300/300.

### 2. Fail review loudly or keep an `ADJUDICATION.md` stub

Option A — fail loudly so `documents()` cannot run on missing adjudication (in `design()`, `forge/campaign.py:198-200`):

```diff
                 except Exception as e:
                     log(traceback.format_exc())
                     self.state.set_phase(name, "failed", f"{type(e).__name__}: {str(e)[:300]}; going on with what there is")
+                    if name == "review":
+                        raise
```

Option B — write a stub so `documents()` has a real file and the failure is explicit (in `adjudicate()`, `forge/campaign.py:387-388`):

```diff
             if not r.ok:
+                self.put("reviews/ADJUDICATION.md",
+                         f"# Adjudication unavailable\n\nReview adjudication failed and no backlog ranking exists.\n\n"
+                         f"{type(r.reason).__name__}: {str(r.reason)[:1500]}\n")
                 raise RuntimeError(f"adjudication: {r.reason}")
```

Use one of the two (or both: stub, then raise). Do not leave the current state where `design()` moves to `documents()` with neither `reviews/adjudication.json` nor `reviews/ADJUDICATION.md`.

### 3. Apply adjudication and orchestration keep/drop/priority to ready tickets too

`forge/campaign.py` `adjudicate()` `:391-398`:

```diff
         for b in d["backlog"]:
             t = self.backlog.all.get(b["id"])
-            if not t or t["status"] != "queued":
+            if not t or t["status"] not in ("queued", "ready"):
                 continue
             if b.get("keep") is False or b["priority"] == 0:
+                if t["status"] == "ready" and t.get("branch"):
+                    engine.drop_worktree(c, b["id"])
                 self.backlog.close(b["id"], "dropped", "adjudication: " + (b.get("note") or "ranked 0"))
             else:
                 self.backlog.set(b["id"], priority=b["priority"], review_note=b.get("note", ""))
```

`forge/campaign.py` `orchestrate()` `:806-813`:

```diff
         for p in d["priorities"]:
             t = b.all.get(p["id"])
-            if t and t["status"] == "queued":
+            if t and t["status"] in ("queued", "ready"):
                 b.set(p["id"], priority=p["priority"], review_note=p.get("note") or t.get("review_note", ""))
         for x in d["drop"]:
             t = b.all.get(x["id"])
-            if t and t["status"] == "queued":
+            if t and t["status"] in ("queued", "ready"):
+                if t["status"] == "ready" and t.get("branch"):
+                    engine.drop_worktree(c, x["id"])
                 b.close(x["id"], "dropped", "orchestrator: " + x["why"])
```

Note: a ready ticket dropped this way may still have a `pre`/`busy` future from the current loop iteration; `backlog.close` sets status to `dropped`, and `by_status("ready")` at `:950` will no longer select it. If desired, also skip dropped ids in `prebuild()` after `_once`; not required for the reproduced path.

### 4. Sort prebuild by priority

`forge/campaign.py:946-948`:

```diff
-                for t in b.by_status("ready"):
+                for t in sorted(b.by_status("ready"), key=lambda t: (-t["priority"], t["created"])):
                     if t.get("base") != head and t["id"] not in pre and len(pre) < 3:
                         pre[t["id"]] = builders.submit(self.prebuild, t["id"])
```

This makes the 3 builders take CFG-06(88), CFG-08(87), CFG-07(85) first in the reproduced live-order state, matching the gate's `-priority` ordering at `:950`.

### 5. Store reused binaries under the config-only merge commit

`forge/engine.py` `candidate()` `:275-276` (uses `os`, `shutil`, `BINS` already imported/defined at `:12,16,20`):

```diff
     if only_config_changed(cfg, c, h):
-        return Arm(tid, trunk_arm(cfg, gpu).bin, conf, c), "", ""
+        src = trunk_arm(cfg, gpu).bin
+        d = cfg.builds / c[:12] / "bin"
+        if not all((d / b).exists() for b in BINS):
+            d.mkdir(parents=True, exist_ok=True)
+            for b in BINS:
+                try:
+                    os.link(src / b, d / b)          # same filesystem: no extra space
+                except OSError:
+                    shutil.copy2(src / b, d / b)     # cross-device or hardlink refusal
+        return Arm(tid, d, conf, c), "", ""
```

`advance_trunk()` then moves `hg9/trunk` to `c`; the next `trunk_arm(cfg, gpu)` finds `cfg.builds/<c[:12]>/bin` complete and skips the build (`forge/engine.py:202-207`). `engine.clean` (`:290-294`) keeps accepted commits (and baseline/audited/last three accepted) so the new build directory survives; hardlinked files also survive removal of the old directory. The same copy/hardlink would fix any future config-only accept; it does not touch source or gate behavior.

### 6. Optional: do not silently ignore a missing dependency id

`forge/tickets.py:101-111`:

```diff
             for d in t.get("depends", []):
                 o = self.all.get(d)
                 if o is None:
-                    continue
+                    self.close(t["id"], "dropped", f"it depends on {d}, which does not exist")
+                    dead = d
+                    break
                 if o["status"] in OPEN:
                     wait = d
                 elif o["status"] not in ("accepted", "done"):
                     dead = d
             if dead:
-                self.close(t["id"], "dropped", f"it depends on {dead}, which was {self.all[dead]['status']}")
+                if dead in self.all:
+                    self.close(t["id"], "dropped", f"it depends on {dead}, which was {self.all[dead]['status']}")
                 continue
```

Live state at 01:55:15 UTC still has missing dependency ids on `T-139` (ready; `R14-01`), `T-109` (implementing; `R02-XCH-BLKS`), `T-126` (`R09-01`), `T-130` (`R10-02`) and `T-143` (failed; `HW-01`). Fixing the live data is an owner/state action (agents may not edit `run/state/`); with patch 3, ready `T-139` can at least be dropped by adjudication/orchestration, and with patch 6 missing-id queued tickets are dropped instead of running dependency-free.

## What was not done / open points

- No patch was applied to `forge/`, no schema or state file was edited, and the live `hg9-campaign` service was not restarted (owner action). The report supplies the patch text and the restart requirement.
- No GPU measurement or gate was run (CPU-only ticket; HALT latched and the GPUs are outside this ticket's scope). The 26m37s CFG-01 rebuild is historical disk evidence (`run/logs/forge.log:145`, `run/logs/build/trunk-e02a9b25.log` mtime 21:44:54, `run/builds/e02a9b25d433` mtime 21:44:54); the post-patch saving is expected to be that rebuild time and was not measured.
- The live campaign state is moving (37 queued / 18 ready at 01:55:15 UTC; earlier at 01:50 it was 38 queued / 18 ready); counts above are timestamped snapshots.
- `tests/test_units.py` long simulation tests were not run, only `Contracts` as the ticket asked; all 7 passed.
- No follow-up ticket is proposed here for agents: the fixes are controller/owner edits in `forge/`, `workflow/` and `run/state/`, which agents are forbidden to make. The owner recommendations are the minimal patches above (and the same restart note for `workflow/schemas`).
