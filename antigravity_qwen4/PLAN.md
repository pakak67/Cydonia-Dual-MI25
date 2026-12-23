# CYDONIA · Qwen4 performance plan for Antigravity

**Start here.** Optimize one interactive Qwen4-35B-A3B coding session on the two MI25s, at 115 W each and 196,608 context. Use F0 as A. First make sampled decode and fresh prefill measurable on that exact server, then try one change per B. Return the fastest verified combination, its raw comparisons and a rollback procedure for owner review. Leave services, the release and trunk untouched.

**First work session** — Prepare the runner and test cases in steps 1 and 2 offline. Create two independent config trials, `hc4` for decode and `pc1152` for prefill. Report their diffs, CPU tests and the supervised trial checklist. Only a supervised hardware session can establish performance. If hardware is unavailable, continue with the offline checks and candidate reviews below. Keep all data local.

## What the build actually does

Workspace `/home/user/helios900/helios-g9`. Paths below are relative to it. Engine source references are relative to `run/wt/recover-p2p-short` at **`1113f239c04dd740c31a46d64733d139dd292ddb`**. Analysis date 22 December 2026.

| Component | Control to preserve |
|---|---|
| Model | `run/models.json` entries `main`, `main2` and `mtp`. UD-Q4_K_XL shards and separate 1207 Q8_0 MTP head. One slot, `--mtp auto`, depth 6, joint DraftStop, draft vocab 65,536. |
| Split | `G9_RSPLIT=1,0`, `G9_RS_P2P=2`, `G9_RS_P2P_LONG=0`. Short exchanges use both peer directions. Long buffers stay in pinned host RAM. Keep graphs and token-parallel prefill mixers enabled. |
| Memory | `G9_KV_HOST=1`, `G9_QSA_QG=24`, 12,288 cache blocks, 4,096 ring rows at default chunk size. Keep the model, context, sampler and tune file fixed. |
| Build | F0 changes only `hg9/config.json` from `c0abddf`. The verified server is `run/wt/recover-p2p/build/bin/g9-server`. Use the **F0 config** with that binary. `run/engine` is at `fb5aa18`, and `run/release/current` points to `green-0001-CFG-01`. Neither is the control. Preserve layer fallback `122e279` in `run/wt/mi25-stability`. |

### Saved performance, in tokens per second

I re-scored the final same-boot comparison in `results/recovery/s01-{a,f0}-full-fin{1,2}`. These are means of the two F0 trial rates. The two individual runs show the scale of run-to-run variation. Re-establish A on the test boot.

| Metric | Run 1 | Run 2 | F0 mean | Existing target |
|---|---:|---:|---:|---:|
| Plain, width 1 | 105.7 | 105.7 | 105.7 | 100 |
| Greedy code | 240.4 | 240.4 | 240.4 | 210 |
| Greedy prose | 147.7 | 147.3 | 147.5 | 130 |
| Greedy file edit | 413.0 | 413.8 | 413.4 | 350 |
| pp512 | 1,145.7 | 1,137.4 | 1,141.6 | Preserve |
| pp2048 | 1,213.9 | 1,204.0 | 1,209.0 | 1,250 requires **+3.39%** |
| pp8192 | 1,145.1 | 1,140.5 | 1,142.8 | 1,250 requires **+9.38%** |

Plain comes from `1000 / g9-vbench width-1 ms` at 4,096 context. Other rows are server medians. The pp8192 label covers **10,275 and 10,296 actual input tokens**. The extended F0 log shows **207.12 s** reading 196,480 fresh tokens, about **949 tok/s**. Its 195 tok/s figure measures the ensuing 16-token decode.

- F0 beat full P2P stage F by **0.649% weighted** with 0/25 output differences. Keeping long transfers on the host gained 1.87% on pp2048 and 1.43% on pp8192. Against layer fallback the score rose 75.87%, with 15/25 output differences. Use F0 for exact output checks.
- The 221-turn Qwen Code soak produced 224,926 tokens at **181.91 sampled tok/s**. Decode took 1,236.47 of 1,771.47 recorded read/write seconds. Nine turns with over 8,192 new input tokens took **75.6% of all read time**. At the same workload, 5% faster decode would save about 59 seconds and 5% faster prefill about 25 seconds. These are projections.
- The separate `qwen4-f0-dsh.log` snapshot contains 138 sampled turns at **170.63 tok/s**, with 77.1% of read/write time in decode. The inputs and server starts differ. Treat it as workload evidence only. In both logs use generated tokens divided by summed write time and count only unreused prompt tokens. Exclude queue and idle time.
- The saved 50.57-minute soak covers one boot. I found no completed four-hour, two-cold-boot release record. The older campaign status and HALT snapshot predate the supervised recovery. Recheck live conditions.

## 1. Reproduce the evidence and prepare the runner

Run these read-only or isolated CPU checks from the workspace. Read `AGENTS.md`, `docs/directive.md`, `recovery/HANDOFF.md`, `results/recovery/REPORT.md` and the engine's `AGENTS.md`. Preserve existing uncommitted work, including the local `recovery/` directory.

```bash
cd /home/user/helios900/helios-g9
git status --short
git -C run/wt/recover-p2p-short rev-parse HEAD
git -C run/engine diff --stat c0abddf 1113f23
(cd run/wt/recover-p2p && sha256sum -c ../../../results/recovery/build-p2p-c0abddf/sha256)
python3 -B antigravity_qwen4/scorecard.py
python3 -B recovery/test_recovery.py
python3 -B tests/test_units.py
```

- Use a new engine worktree per idea. For example, from the package root run `git -C run/engine worktree add -b recover/hc4 "$PWD/run/wt/recover-hc4" 1113f23` after checking that name is free. Commit only the intended delta there. The old `recovery/candidates.py` starts at the layer fallback and drops F0 settings. The campaign's `hg9 ab` compares against old trunk.
- **Runner prerequisite.** `recovery/supervised.py` only knows its existing stages. Prepare an isolated extension beside it. Register explicit names, exact env, F0 ancestry and `f0` boundary prerequisite for each new candidate. Preserve clean-tree, boot, AER, config, binary, watchdog, timeout, idle and foreground checks. Never accept arbitrary extra env. Test rejection of wrong bases, dirty trees, mismatched manifests, missing prerequisites and stale boot IDs.
- For config-only B, verify its diff from F0 contains only `hg9/config.json`, record the candidate commit and config, and reuse the same verified parent binary as F0. For source B, use `bash recovery/build.sh NAME` on the clean `run/wt/recover-NAME` candidate. Require the exchange test, 58 API checks and its own SHA-256 manifest. Verify model and tune hashes separately. Leave `forge/`, `config.env`, `run/state/`, existing worktrees and scored prompts alone.
- Build opt-in paths with the original path as fallback. For a code change first compare switch-off with A, then switch-on with A. Record actual dispatch counts in a separate diagnostic run so a dormant switch cannot win on noise.
- Review synchronization before changing kernel launch geometry. The local grid waits in `qwen4_mixn.inc:9,24,541` lack the deadline used by the peer waits at lines 274 and 593. Keep the existing block counts for the configuration tests. For any new or modified waits, require a device deadline, an error surfaced to the host, a fallback and a bounded host timeout. Keep explicit hang trials within the project's 40-second limit.

## 2. Add the missing workload checks

The existing full trial is greedy. Its sampled boundary case checks completion only. Keep the original benchmark unchanged and add a **separate** supervised workload using public or synthetic text. Freeze inputs, seed list, client sampler settings, output limits and order before comparing arms.

| Test | Inputs and measurements |
|---|---|
| Coding and edits | Use the code, prose and edit fixtures plus a held-out tool call and patch. Run greedy and sampled with fixed seeds, including top-k 20 and a separate full-vocabulary case. Include short context, 64K and 128K with room for at least 256 generated tokens. Track generated tokens/s, ms per emitted token, median and p95 time to first streamed token, output lengths, finish reasons, accepted drafts/cycle and width histogram. |
| Fresh prefill | Preserve the scored lengths. Add exact token counts 2,048, 8,192, 32,768 and 131,072 with unrelated prefixes. Verify zero reused tokens. Separate server prompt time, time to first token and end-to-end duration. |
| Reuse and compaction | At 64K and 128K append 31, 44, 128, 512 and 2,048 tokens. Repeat, edit near the end, rewind, rotate conversations and compact. Record common prefix, actual restored prefix and recomputed tokens. Compare with a fresh run under the same policy. |

For profiling only, use `G9_SRV_PROF=1` on the real server to split draft, verify, lookup and settlement. Add per-rank timings for QSA, expert kernels, mixers, long transfers and peer waits, plus counts for graph replay and host KV misses. Measure both cards' peak VRAM and node-0 host use. Keep diagnostics out of timed runs. `G9_PARTS` disables graphs and `G9_SPEC_TRACE` contains token IDs. Avoid tracing private input. The old `results/profile/PROFILE.md` used a different split and MTP path, and its decode trace is incomplete. Paired GPU time includes overlap and peer wait.

## 3. Run the experiments in order

Use the hardware procedure in step 4 for every measurement. Each row is an independent hypothesis. Keep its control fixed. Stop a line of work when its targeted path does not run, correctness fails or the improvement disappears at server level.

### First pass · configuration only

| Order | Candidate | Reason and decision |
|---|---|---|
| 1 | `hc4` changes `G9_HC_CS` from default 5 to 4 | F0's 4-column verification costs 15.38 ms and 5 columns 15.64 ms. The mixer starts sharing at 5. Test whether short P2P makes sharing worthwhile at 4 now. Verify mixer ownership and graph use, then check widths 3–6 and sampled code. The old implementation notes reported a loss at 4. Revert on a repeat of that loss. |
| 2 | `pc1152`, then `pc1536` and `pc1792` change only `G9_PCHUNK` | Start with 1,152 to cross both measured prompt breakpoints at low additional memory cost. Test medium, long and near-full prompts. Check per-rank scratch before each increase. See the table below. |
| 3 | `pmin40` and `pmin60` set `G9_MTP_PMIN` to 0.40 or 0.60 | Bracket the existing 0.50. Keep `G9_MTP_PDROP=0.30` at its default and preserve lookup. Decide by emitted tokens per wall second including rejected drafts. Measure lookup runs separately. Edit can accept over six tokens through prompt lookup. Preserve sampler and verifier semantics. |
| 4 | `lm5` changes `G9_LM9_P2` from 9 to 5 | Only if `lm9_` is active and widths 5–8 are frequent. Time the two-block head, including top-k and synchronization. Verify widths 1–24, especially graph replays and long lookup runs. |
| 5 | `long32`, then `long64` change `G9_TS_LONG` from 16 to 32 or 64 | Only if paired traces show long exchange transfer on the critical path. Preserve `G9_RS_P2P_LONG=0`. If one rank is late, locate its preceding compute or enqueue gap first. Skip if both settings are flat. |

Source map — `src/models/qwen4-35b-a3b/qwen4_host.inc:39–49,195–216,548–554,674–734`, `src/core/spec_ctl.h` (`DraftStop`), `tools/g9-server.cpp:915–1030`, `src/kernels/mv_gfx900.hip:451–471` and `src/models/qwen3.8-27b/tsplit.inc:263,330–355`.

**Prefill chunk count.** The server feeds the last token separately. For a fresh text prompt of length N, F0 balances the first N−1 tokens over `ceil((N−1)/pm_)` chunks. The values below are calculations assuming the displayed effective limit, no extra checkpoint cuts and no reuse. Log the actual post-fit `pm_` on both ranks.

| Chunk limit | pp2048 | pp8192 | 196,480 tokens | Ring rows |
|---:|---:|---:|---:|---:|
| 1,024 default request | 3 | 11 | 192 | 4,096 |
| 1,152 | 2 | 9 | 171 | 4,096 |
| 1,536 | 2 | 7 | 128 | 4,096 |
| 1,792 | 2 | 6 | 110 | 4,096 |
| 2,048 | 2 | 6 | 96 | 4,144 |

Explicit `G9_PCHUNK` bypasses automatic shrinking in `qwen35.hip:2559–2572`. Limit 2,048 also changes the half-ring from 2,048 to 2,072 because of the 24-token lag. Defer it until 1,792 proves useful and memory permits. Retest wrap and flush boundaries. Chunk changes can alter rounding and text. Measure actual allocations. The old `results/HW_MEMORY.md` logits estimate used the chunk size, while F0 `qwen35.hip:2556,2574,2602` allocates logits for 24 rows. The single startup VRAM line does not establish both cards' peaks.

### Second pass · code changes driven by the profile

**A. Prefill attention at the actual group size.** This is the first kernel experiment for long inputs. In `qwen4_qsa.inc:547–555,796–824,866–882`, host KV limits the read group to 24, and `NMAX=24`. The three-kernel prompt reader requires `n > NMAX`. Consequently every F0 group misses it. The old PF-01 branch `bd5aa69` leaves that condition intact. Toggling `G9_PF_ATT` cannot solve this on F0.

1. Count actual group sizes, `k_attn_sel` and `attn_combine` time after the dense boundary. Keep `G9_QSA_QG=24`. At 512 selected blocks/query, 24 × 512 exactly fits the 12,288 slots. Larger groups can incur a host flag read and sync.
2. Behind a new off-by-default switch, pass an explicit flag from the outer prompt pass that identifies prefill. Try the existing `k_qs_e/k_qs_w/k_qs_v` on full 24-query prompt groups only. Keep tails, decode, verify, graph replay and unsupported layouts on F0. Require f16 KV, a valid cache map and scratch bounds. Simply removing the width guard could route graph calls through host position values.
3. Compare selection IDs, logits and generated sequences around 2,051, ring wrap and real cache misses. Confirm changed launch counts. Only then evaluate PF-01's alternative kernels as a separate delta. Keep the original path if extra launches outweigh saved partial writes.

**B. Decode verification and sampling.** In `tools/g9-server.cpp:1081–1149` measure `settle` with actual `topk_needed()`, including the frequency of zero. `src/text/text.cpp:283–284` can force full rows with penalties. For ordinary top-k, time the per-rank synchronization and host merge in `qwen35.hip:4235–4254`. Reuse per-slot temporary buffers only if CPU allocation is material. If full-row copies dominate instead, review `4e48262` for bounded pinned batching. Retain exact row ordering, stop conditions, identical seeded draws, and lower-ID tie handling. Do not change sampling defaults to improve speed.

If verify compute dominates, use the measured width distribution to choose the next kernel. Examine `80bd43e` for `k_ffm` spills at frequently used widths, or `a2757c1` for one-column GDN **only after verifying that the measured caller reaches it**. `forward_n` and plain `decode` take distinct paths. If packed experts dominate prefill, measure item occupancy and padding, then test one tile or prefetch change in `src/kernels/mmqk_pk.inc:109,172,226–248` with bitwise checks. Its active packed path selects 16 columns directly, so a generic MMQ tune entry can have no effect.

**C. Remove redundant MTP work cautiously.** Inspect `qwen4_hcpf.inc:117–119`, `qwen4_host.inc:679–683,742–776` and `qwen35.hip:2360–2366`. F0 reconstructs the residual and broadcasts rank 0's hidden input. First adapt the parity probe in `5c8297f` for the external head and live F0 shapes. Then use `da7ed08` as a reference for eliminating `ts_h` only on proven identical local rows. The server writes `hpend` and short `hcat` through the main model at `g9-server.cpp:699–702,774–779`. Pointer membership alone cannot prove peer freshness. Keep the broadcast for unproven first rows, slot buffers, resumed or rewound state. Preserve signed-zero behavior. Compare hidden rows, MTP KV, draft logits and continuation after partial acceptance.

If that passes and the MTP prefill layer still costs enough, separately review `4688653` for computing only the last pair's outputs while retaining **all** KV and indexer writes. Keep the broadcast change independent. Distinguish prompt pairs from `feed_pairs()` after a lookup run. Revalidate the projection scratch capacity and wraparound. **Exclude `09314bb` as written.** Its one-way `xch` calls pass zero pieces in one direction. F0's `ts_exchange.inc` rejects both (8,192, 0) and (0, 8,192) in a CPU reproduction. Preserve two-way progress and the staged upload fix.

**D. Reduce avoidable re-reading.** Measure this separately from raw prefill. The 138-turn log has 16 large-divergence messages with a total 106,835 tokens between the common prefix and planned reuse. Only part of this gap may be recoverable. Check `g9-server.cpp:1439–1459` against actual restored lengths. Test `G9_SYS_CHECKPOINT=1` alone on stable tool/system prefixes. For the frequent short additions, separately test `G9_PF_MIN=49` against 26 on 27–49 fresh tokens (137/221 soak turns). Preserve cold-prompt comparisons and charge checkpoint creation time. Recheck consistency after edits, cancellation and compaction. The existing single-card conversation archive is disabled on this split with host KV (`g9-server.cpp:437–445`).

**Skip repeat work.** The recovery screens found flat or negative results for DEC-01, DEC-02 and the two rate controllers. Keep the original depth-6 policy as the starting point. Leave quarantined `G9_RS_DMA=32`, bulk peer copies, new quantization and hardware changes out of this pass. Existing ticket branches are source references, often based on older trunk. Port only the reviewed change into an isolated F0 branch.

## 4. Supervised hardware procedure and decision rules

**Before GPU use** — Follow the owner-supervised recovery process. Verify an active watchdog, no HALT, inactive campaign, both cards idle and 115 W on each. Only the owner handles maintenance, service changes, reboot, recovery or HALT. If a server is using the GPUs, leave it alone. No direct GPU commands, unattended stage loops or automatic retries. Use the foreground runner and its `hg9` leases. Respect `recovery/guard.py` and all project budgets, including at most 0.8 GiB growth per card and the 51.7746 GiB node-0 host budget. Stop at the first fault, AER change, link degradation, watchdog or sensor anomaly, unexpected exit, timeout, memory failure or output corruption. Preserve evidence for review.

1. **Qualify the boot.** Choose a fresh lowercase alphanumeric label such as `q4b01`. With the owner present, run `python3 recovery/supervised.py q4b01 probe`. Verify both 64-CU cards under load at Gen3, the entire 06 path at least x8 and 09 at x16. Last good H2D/D2H rates were 6.943/7.226 and 13.791/14.299 GB/s, respectively. Review each result separately. The same-boot boundary chain is `a → b → c → d → e → f → f0`, using one invocation per stage, e.g. `python3 recovery/supervised.py q4b01 a boundary`. Never skip a prerequisite or use `--yes`. Each new boot needs fresh proof.
2. **Establish A and screen B.** Verify the server logs for both peer directions, 3.0 MiB per peer allocation, 196,608 context, one slot, correct head and depth. Run each B boundary after F0, then `widths` and the relevant `screen` or `prefill` mode. The short screen omits plain width latency and most prefill data. It can eliminate losers. It cannot qualify a winner. Use unique trial suffixes for repeated runs.
3. **Compare finalists.** Run `full` trials on the same boot, A1 B1 B2 A2, each from a fresh server. Example A1 is `python3 recovery/supervised.py q4b01 f0 full --trial hc4a1`. Use the extended runner for registered B. Save the four distinct directories. If near threshold or variable, repeat a second ABBA on the same boot and score all eight. Never pool across boots. Separately compare the sampled coding suite and cached-turn latency. Only combine independent, repeatable improvements. Run the combination against original F0 and the previous winner.
4. **Score speed and correctness independently.** For example, this command replays a known comparison from saved data. Substitute the four or eight chronological trial directories for new measurements.

```bash
python3 -B antigravity_qwen4/scorecard.py --compare \
  results/recovery/s01-f-full-h1a1 results/recovery/s01-f0-full-h1b1 \
  results/recovery/s01-f0-full-h1b2 results/recovery/s01-f-full-h1a2
```

- Keep the existing geometric score weights. Plain/code/prose/edit contribute 20/20/15/5%, pp512/2048/8192 contribute 5/20/15%. Require at least **+0.5%**, mean log gain above its standard error and no individual metric down more than **1%**. Inspect `output_differences` and `prompt_n_differences` separately. A speed pass alone does not certify correctness. Compare identical fresh work. Report cache gains separately. Prefer a winner that also improves sampled coding and long prefill. If the two objectives conflict, show both measured options and retain F0 pending review.
- Run `widths` 1–24 with zero differences, `kld` for both paths, `gsm` for 200 items, `boundary` and `extended`. Exact changes must match F0's deterministic outputs, counts, finish reasons, KLD, top-1 and perplexity. Investigate any divergence. Isolate changes that alter arithmetic for separate review. Enforce KLD increases ≤0.003 per step and ≤0.006 total, top-1 loss ≤0.8 percentage points and GSM8K loss ≤2 points, including the existing paired judge. F0 recorded KLD 0.027525/0.030889, top-1 91.503/91.536% and GSM8K 194/200. Compare each actual step as well as the saved baseline.
- The KLD tool uses context 512 with MTP off. The width test uses the built-in head. Add external-head server checks with seeded sampled parity, prompt lengths 512–514, 1,024–1,026, 2,050–2,052, each new chunk boundary ±1, KV flush/half-ring + 24 and wrap ±1, 27,823 → 549 → repeat → extend → rewind, 49,152 and 51,200 ±1, and 196,480 with output room. Recompute flush boundaries from the effective ring. Compare raw token IDs or logits on synthetic cases before declaring an exact kernel.
- **Release remains separate.** On the exact proposed build, require four hours of mixed real Qwen Code across two owner-managed cold boots with both links reverified and no faults or AER deltas. Preserve F0 and `122e279`. Deliver a report containing candidate commits, config and binary hashes, evidence paths, per-metric changes and uncertainty, prefix and output comparisons, memory peaks, health, soak duration by boot, and a keep/reject decision for each change. Roll back an experiment by ending its supervised trial and selecting unchanged F0 for the next qualified control. After a hardware anomaly, wait for owner recovery and requalification. No automatic promotion.

### Evidence index

- `results/recovery/REPORT.md`, `link-s01.log`, `s01-f0-*/`, `soak-boot1/` and `qwen4-f0-dsh.log` under `results/recovery/`. The sibling `scorecard.py` reads these saved timings locally. Its `--sampled PATH` mode expects one slot and exclusively sampled completions.
- `recovery/{supervised,trial,validate,guard,report}.py`, `forge/bench.py`, `results/mi25-stability/REVIEW.md` and `results/HW_XCH.md` define the measurement process and historical hazards.
- Offline verification for this plan passed the six-entry parent build manifest, 10 recovery tests, 23 package tests and the C++ exchange test with undefined-behavior checks. No new GPU timings were collected. The workspace used for analysis had no exposed GPU devices.
