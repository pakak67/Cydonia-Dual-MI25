# CYDONIA

Dual-MI25 (**gfx900**) inference engines, optimization campaign harness, and published benchmark archive for **Qwen4-35B-A3B** and **Muse Glimmer 1.5 30B**, built on [`vega-bench/ruby-gfx900`](https://github.com/vega-bench/ruby-gfx900) (a gfx900/MI25 fork of [`G0ldd1/ruby-gfx906`](https://github.com/G0ldd1/ruby-gfx906)).

## Quick Start: Just Run the Engine (No API Keys)

If you have a Linux x86_64 machine with **two AMD MI25 (gfx900)** GPUs and either **Docker** or a **native ROCm** install, you can build and run our verified finalist engines directly—no DeepSeek API key or 48-hour campaign required:

```bash
git clone https://github.com/pakak67/Cydonia-Dual-MI25.git cydonia && cd cydonia

# Build & serve Qwen4-35B-A3B (recover/q4-safe, up to 413 tok/s edit @ 115 W):
./serve.sh qwen4

# Or build & serve Muse Glimmer 1.5 30B (feature/muse-opt + DFlash2):
./serve.sh muse
```

`./serve.sh` automatically clones `vega-bench/ruby-gfx900`, applies the finalist branch from `engine/cydonia-engine.bundle`, compiles `g9-server` for `gfx900` (using native ROCm if present, or Docker `rocm/dev-ubuntu-24.04:6.3.4-complete`), downloads the HuggingFace GGUF + draft/MTP weights (reusing any copies already in `--models-dir` or `~/models`), orders the two cards with the widest PCIe link first, and serves OpenAI- and Anthropic-compatible APIs on `http://127.0.0.1:8080`.

Useful flags (run `./serve.sh --help` for all options):
```bash
./serve.sh qwen4 --dry-run                       # inspect resolved runtime, cards, env, and command
./serve.sh qwen4 --host 0.0.0.0 --port 8080      # listen on the network
./serve.sh qwen4 --models-dir /data/models       # reuse or store GGUF weights elsewhere
./serve.sh qwen4 --no-p2p                        # fallback if your motherboard doesn't support PCIe P2P
./serve.sh muse  --runtime docker                # force ROCm 6.3.4 Docker build & runtime
```

---

## Optional: Run the Unattended 48-Hour Optimization Campaign

Every campaign agent is DeepSeek Flash in DeepSeek Harness; `config.env` also sends the configured `ALT_SHARE` fraction through OpenRouter for additional agent capacity (set `ALT_SHARE=0` if you do not use OpenRouter).

```bash
./kickoff.sh
```

(Or from a release archive: `tar xzf cydonia.tar.gz && cd cydonia && ./kickoff.sh`.)

> **Archive vs. fresh campaign:** This repository includes the completed scouts (`research/`), expert reviews (`reviews/`), hardware/benchmark logs (`results/`), and rig-specific rewritten `docs/` from our dual-MI25 run. Running `./kickoff.sh` directly on this checkout reuses those committed `research/` and `reviews/` files (skipping scouts, verification, and reviews). To run a fresh campaign from scratch on a new machine, remove the committed `research/R*.json`, `research/verification.json`, `research/RESEARCH.md`, and `reviews/r*.json` / `reviews/adjudication.json` files first, and set `ALT_SHARE=0` in `config.env` if you only have a DeepSeek API key.

Needed for `./kickoff.sh`: your sudo password once, a DeepSeek API key with balance (found by itself where dsh keeps it), about 130 GB of free disk (93 GB if the model files are already there). `./kickoff.sh --check` tests the machine and starts nothing.

## What happens

1. **Baseline, 2 to 5 hours.** The controller builds the unmodified `ruby-gfx900` fork (itself a gfx900 fork of `ruby-gfx906`), gates it and measures it here. From then on there is always a working engine in `run/release/current`.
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
python3 tests/test_units.py              # controller unit tests (seconds)
python3 recovery/test_recovery.py        # recovery harness tests (seconds)
python3 antigravity_qwen4/test_run_q4.py # Qwen4 candidate runner tests (seconds)
python3 tests/run_sim.py                 # full campaign simulation with mock machine/engine (~5 minutes)
```

The simulation runs the shipped controller and injects failures: a broken build, changed text, a crash, a merge conflict, a hung agent, API errors, heat (also in the finished server), the HALT latch of `mi25-watchdog`, a change that loses accuracy behind the gates, and `kill -9` of the controller at random moments. It needs no GPU, and none of its numbers mean anything.

## Repository layout

- `serve.sh`, `engine/` — one-command dual-MI25 build/serve launcher and unified incremental git bundle (`recover/q4-safe`, `recover/p2p-short`, `feature/muse-opt`, `feature/muse-gguf`, `feature/muse-int4`) over public `vega-bench/ruby-gfx900` (`bf79ba3`)
- `forge/`, `bin/`, `systemd/`, `kickoff.sh`, `config.env` — campaign controller, CLI (`./hg9`), root helper, and machine setup
- `docs/`, `roles/`, `workflow/`, `bench/` — architecture/operations docs, agent role prompts, phase graph, seed backlogs, schemas, and benchmark suites
- `sources/` — pinned source lockfile (`SOURCES.lock.json`), HELIOS reference docs, and source digests (the base `ruby-gfx900` fork is cloned on demand from GitHub rather than vendored)
- `research/`, `reviews/`, `results/` — campaign scout reports, review/adjudication records, baseline/hardware measurements, and recovery trial data (with local host/username paths sanitized)
- `recovery/`, `antigravity_qwen4/` — supervised MI25 recovery harness, scorecards, and follow-up optimization plan
- `muse-glimmer/` — incremental git bundle (`feature/muse-gguf`, `feature/muse-int4`, `feature/muse-opt`) and KLD reference fixtures for Muse Glimmer 1.5 30B on dual MI25s
- `tests/` — unit tests and full end-to-end campaign simulation

## License

MIT — see [LICENSE](LICENSE). Third-party source pins and their licenses are listed in `sources/SOURCES.lock.json`.
