# CYDONIA

An unattended campaign that builds the fastest correct engine it can for **Qwen4-35B-A3B on two MI25 (gfx900)**. Every agent is DeepSeek Flash in DeepSeek Harness; this configuration also sends the `ALT_SHARE` fraction configured in `config.env` through OpenRouter, for more agent capacity. You start it once; the end is a running server and `REPORT.md`.

```bash
git clone https://github.com/pakak67/Cydonia-Dual-MI25.git cydonia && cd cydonia
./kickoff.sh
```

(Or from a release archive: `tar xzf cydonia.tar.gz && cd cydonia && ./kickoff.sh`.)

Needed: your sudo password once, a DeepSeek API key with balance (found by itself where dsh keeps it), about 130 GB of free disk (93 GB if the model files are already there). `./kickoff.sh --check` tests the machine and starts nothing.

## What happens

1. **Baseline, 2 to 5 hours.** The controller builds the unmodified fork of ruby-gfx900, gates it and measures it here. From then on there is always a working engine in `run/release/current`.
2. **Research swarm**, at the same time: 14 scouts, 6 verifiers, one synthesis.
3. **Review team:** hardware, kernel, engine, quantization and workflow experts, two rounds, one adjudicator. They rewrite the eight documents in `docs/` with this rig's numbers.
4. **Build loop:** up to ten implementers in their own git worktrees. A candidate reaches trunk only if it builds, stays correct and is at least 0.5 % faster in an interleaved A/B.
5. **Release**, at most 48 hours after the start: fresh build, full gate, soak, service `cydonia` on port 8080, `REPORT.md`.

## Watch and control

```bash
./hg9 watch          # phases, speed against the baseline, tickets, cost
./hg9 log -f         # what the controller does
./hg9 pause          # the running GPU job finishes, then the GPUs are yours; ./hg9 resume
./hg9 stop           # state saved; ./hg9 start goes on
./hg9 extend 24      # after the end: 24 more hours of building
```

Settings are in `config.env`: deadline, power cap, temperature limits, port. Read `docs/kickoff.md` for everything it changes on the machine and how to undo it.

## Why a fork and not a new engine

The HELIOS plan for an engine from scratch projects 82 tok/s on this rig, 112 at most, after 20 to 32 weeks. The fork already reports 110 without drafts and 179 to 230 with them on the same cards. The full argument is decision D-01 in `docs/decisions.md`; the reviewers may overturn it only with measurements.

## What the agents may do

They run with full shell access as your user, without asking. Root is limited to the verbs of `/usr/local/sbin/hg9-root`. At the start whatever holds the GPUs is stopped and recorded in `run/stopped.json`. Power caps are only ever lowered; no VBIOS, pp_table, clock or voltage is touched.

## Tests

```bash
python3 tests/test_units.py      # seconds
python3 tests/run_sim.py         # a whole campaign with a pretend machine, engine and model, about 5 minutes
```

The simulation runs the shipped controller and injects failures: a broken build, changed text, a crash, a merge conflict, a hung agent, API errors, heat (also in the finished server), the HALT latch of `mi25-watchdog`, a change that loses accuracy behind the gates, and `kill -9` of the controller at random moments. It needs no GPU, and none of its numbers mean anything.

## Repository layout

- `forge/`, `bin/`, `systemd/`, `kickoff.sh`, `config.env` — campaign controller, CLI (`./hg9`), root helper, and machine setup
- `docs/`, `roles/`, `workflow/`, `bench/` — architecture/operations docs, agent role prompts, phase graph, seed backlogs, schemas, and benchmark suites
- `sources/` — pinned source lockfile (`SOURCES.lock.json`), HELIOS reference docs, and source digests (the base `ruby-gfx900` fork is cloned on demand from GitHub rather than vendored)
- `research/`, `reviews/`, `results/` — campaign scout reports, review/adjudication records, baseline/hardware measurements, and recovery trial data (with local host/username paths sanitized)
- `recovery/`, `antigravity_qwen4/` — supervised MI25 recovery harness, scorecards, and follow-up optimization plan
- `muse-glimmer/` — incremental git bundle (`feature/muse-gguf`, `feature/muse-int4`, `feature/muse-opt`) and KLD reference fixtures for Muse Glimmer 1.5 30B on dual MI25s
- `tests/` — unit tests and full end-to-end campaign simulation

## License

MIT — see [LICENSE](LICENSE). Third-party source pins and their licenses are listed in `sources/SOURCES.lock.json`.
