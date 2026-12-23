# Faster prefill and decode for Muse Glimmer 1.5 30B on HELIOS-G9

22 December 2026 · Engine branch `feature/muse-gguf` at `4bb35b9` · Two MI25s (gfx900) at 115 W each

**First fix the sliding-window cache, then measure a corrected baseline.** For cold prompts, start with the attention work repeated for every 16 tokens. For generation, start with the target model’s verification pass. It consumed 78% of the measured DFlash2 cycle on the short coding test and 82% on the 16K test. Profile before choosing which kernel to rewrite.

The objective is single-session text and coding speed with the installed UD-Q4_K_XL target and Q4_K_M DFlash2 drafter. Keep model weights, context capacity, sampling semantics and tool support intact. The [server](../run/wt/muse-gguf/tools/g9-server.cpp#L1997) currently exposes one Glimmer slot.

## What to beat

The [Glimmer verification log](../results/recovery/glimmer-max-opt.log#L60) provides the recorded rates. The last column sets proposed engineering targets. Revisit them after the cache fix. Each row uses the output length and drafter setting shown.

| Workload | Recorded prefill, tokens/s | Recorded decode, tokens/s | Proposed next target, tokens/s |
|---|---:|---:|---|
| Code1, 183 in, 256 out, plain | 83.4 | 28.9 | 32 decode |
| Code1, 183 in, 256 out, DFlash2 | 87.9 | 65.9 | 75 decode |
| 512 in, 32 out, plain | 156.9 | 28.7 | 185 prefill |
| 2,048 in, 32 out, plain | 154.6 | 27.2 | 190 prefill |
| 8,192 in, 128 out, DFlash2 | 130.9 | 36.7 | 160 prefill and 42 decode |
| 16,384 in, 128 out, DFlash2 | 115.8 | 33.2 | 140 prefill and 40 decode |

**Why optimize both phases?** Across 31 completed requests in the [saved server trace](../results/recovery/glimmer-dsh.log#L9), prompt processing took 860 seconds and generation about 737 seconds. Four requests with zero reused tokens accounted for 537 seconds of prompt time. On the 27 requests with some reuse, generation took 66% of engine time. These estimates sum logged prompt seconds and generated tokens divided by each rate, excluding the cancelled request. Use this trace to choose test shapes. It predates the last build and cannot establish its speed.

## 1. Fix long-prompt correctness before tuning

The [cache configuration](../run/wt/muse-gguf/src/core/config.h#L90) allocates 2,048 window rows plus 24 spare rows. [Glimmer’s GEMM path](../run/wt/muse-gguf/src/models/muse-glimmer-1.5-30b/glimmer.hip#L606) writes up to 512 positions through [prepare](../run/wt/muse-gguf/src/models/muse-glimmer-1.5-30b/glimmer.hip#L126) before reading any of them. At zero-based position 2,048, the first query needs rows 1 through 2,048. Writes to positions 2,073 through 2,559 replace rows 1 through 487. A CPU simulation confirms the aliasing. Its impact on GPU logits remains unmeasured. Treat the historical 8K and 16K results as provisional.

1. Add a failing test that tags each KV row with its absolute position. The minimum capacity for a whole chunk written ahead of attention is `window + chunk_size - 1` once the window is full. Keep rollback capacity too. For the 512-token build use 2,560 rows, derived from a shared chunk limit. Keep the logical attention window at 2,048. Leave all 13 global layers at full context.
2. Update [memory accounting](../run/wt/muse-gguf/src/core/fit.cpp#L279), allocation, rewind checks, snapshots and archive sizing together. With FP16 KV, 39 local layers and one KV head per card, this adds 9.29 MiB per card for the live ring, or 46.46 MiB including four device snapshots. Measure peak VRAM and pinned memory after warm-up and session switches. Preserve a fallback that writes KV immediately before each small attention tile.
3. Compare the larger ring with the staged-write fallback using identical GEMM shapes and arithmetic. Check row identity and outputs across 2,047–2,049, 2,071–2,073, 2,559–2,561, 4K, 8K and 16K. Include partial chunks, repeated wraps, rejected drafts, edits, and A → B → A session restores. Compare restored state to a clean replay with the same chunk boundaries. No future or expired KV row may be read.

The [current width check](../run/wt/muse-gguf/tools/g9-vbench.cpp#L102) starts its crossing test at 2,040 and compares small calls after a shared prefix. The [short KLD test](../results/recovery/glimmer-max-opt.log#L3) scores 63 positions. Neither covers a full 512-row write after the ring fills. Add independent long-context references using [g9-kld’s tail format](../run/wt/muse-gguf/tools/g9-kld.cpp#L82) so the prefix takes the actual prompt path. Also capture intermediate outputs within a full chunk for the regression test.

## 2. Measure the corrected engine

* Build a separate Glimmer worktree. Start with `G9_TSPLIT=1,0`, `G9_GLIMMER_PK=1`, FP16 KV, graphs enabled, default adaptive DFlash2 and `G9_RS_P2P=0`. Leave `G9_GLIMMER_GEMM_MIN` unset to preserve the separate prompt and verification defaults. The [worktree launch configuration](../run/wt/muse-gguf/hg9/config.json) selects Qwen settings. Use explicit Glimmer arguments.
* Use the existing `hg9 gpu` lease and watchdog, confirm HALT is clear and check both caps, PCIe links and AER counters. The [last copy probe](../results/recovery/link-q4b01.log) measured 6.93 and 13.78 GB/s host-to-device. Recheck after any boot. Use bounded runs and stop on a fault, timeout, thermal trip, AER increase or link downgrade.
* Freeze prompt IDs and hashes, binary, GGUF hashes, environment, card order and power readings. Measure uncached prompts at 512, 2K, 8K, 16K and 32K, each with and without the drafter. Use code, refactoring, prose and tool turns. Include short suffixes of 32, 128 and 512 tokens after 8K and 32K prefixes, plus an A → B → A replay. Check 131,072-token server capacity separately.
* Record actual prompt and output counts, new prompt tokens/s, first-token latency, generated tokens/s, p95 inter-token gap, reused tokens and memory peaks per card. Time both ranks, separate graph capture from steady state and preserve cold-start numbers. Attribute time to dequantization, GEMM, packed projections, attention, reductions, peer waits, draft feed, draft body, vocabulary scoring and host synchronization. Measure the overlapping critical path. [G9_GEMM_PROF](../run/wt/muse-gguf/src/kernels/gemm.hip#L1316) disables pipelining, so use it only for diagnosis.

### First benchmark pair after the fix

From the corrected worktree under `run/wt`, run this cold 8K comparison after the hardware checks. Confirm that both runs consumed 8,192 tokens and emitted the same greedy IDs. The [Glimmer CLI](../run/wt/muse-gguf/tools/g9-gen.cpp#L203) accepts a prompt file and rejects `--pp`. The corpus here is a repeatable screening input. Score coding and server traces separately.

```bash
(
  set -eu
  root="$HOME/helios900/helios-g9"
  models="$HOME/models/muse-glimmer-1.5-30b"
  target="$models/Muse-Glimmer-1.5-30B-UD-Q4_K_XL.gguf"
  draft="$models/dflash-Muse-Glimmer-1.5-30B-Q4_K_M.gguf"
  "$root/hg9" build
  run_glimmer_screen() {
    "$root/hg9" gpu --max 300 -- env \
      -u G9_DFLASH_W -u G9_GLIMMER_GEMM_MIN -u G9_SPLIT -u G9_KV_HOST \
      G9_TSPLIT=1,0 G9_GLIMMER_PK=1 G9_GRAPH=1 G9_RS_P2P=0 \
      G9_GEMM_I8=0 G9_DFLASH_GEMM=0 G9_PROMPT_MAX=8192 \
      "$PWD/build/bin/g9-gen" "$target" -f "$root/bench/prompts/corpus.txt" \
      --ctx 32768 --kv f16 --temp 0 --seed 7 -n 128 "$@"
  }
  run_glimmer_screen
  run_glimmer_screen --dflash "$draft"
)
```

The CLI prints generated text and timings. Instrument the emit callbacks to record generated IDs for the parity check. `G9_DUMP_IDS` covers prompt IDs only. Use an already-warmed server with unrelated prefixes for sustained uncached rates.

## 3. Prefill experiments in priority order

| Order | Experiment | How to decide |
|---|---|---|
| P1 | Give prompt attention its own tile size. Today one 512-token chunk launches 1,664 attention and reduction pairs per card across 52 layers. Test 32 and 64 prompt tokens per launch in place of 16, with separate scratch and unchanged verification width. | First preserve 128 partitions and reduction order. Measure launch time, occupancy, spills and scratch. Then try fewer partitions or a fused online softmax for prompts under the numerical tests below. Compare local and global layers separately. |
| P2 | Tune [grouped GEMM](../run/wt/muse-gguf/src/kernels/gemm.hip#L1466) and dequantization overlap. Compare 256, 512, 768 and 1,024 prompt tokens per chunk with ring and workspace sizing tied to each build. Sweep the prompt-only GEMM crossover around 32, 64 and 128. | Test aligned and ragged lengths. Inspect the feed-forward gate/up and down projections first. For grouped or ragged K, the current code clamps the inner chunk to at least 2,048. Log effective dimensions to avoid duplicate trials. Glimmer’s chunk limit is compiled in. |
| P3 | Measure [cross-card sums](../run/wt/muse-gguf/src/models/muse-glimmer-1.5-30b/link.inc#L17). Compare host staging, symmetric short P2P only and long P2P separately. Test `G9_TS_LONG` at 8, 16 and 32 blocks on the winner. | Two sums per layer move 1,352 MiB of logical outgoing FP32 payload per card per 512 tokens. If waits matter, test half-width transport only for attention outputs already widened from FP16. The adapter currently passes `half=false`. FFN down uses FP32 partial sums and needs separate quality validation. |
| P4 | Separate DFlash2 feed cost from target prefill. [Feed](../run/wt/muse-gguf/src/models/qwen4-35b-a3b/dflash2_impl.inc#L441) processes up to eight rows at once. Batch larger groups on rank 0 if it stalls rank 1. | Compare drafter on/off at the same prompt length. Verify the last 2,048 draft rows, partial tails and system-prefix checkpoints. Report archive hits and restore latency separately from uncached throughput. |

## 4. Decode experiments in priority order

**Use milliseconds per emitted token.** On Code1, DFlash2 averaged 4.04 accepted drafts plus one target token per complete cycle. At unchanged acceptance, 75 tokens/s allows about 67.2 ms per cycle. With the draft held at 16.63 ms, verification and associated work must fall from 59.48 to about 50.6 ms. At 16K the corresponding budget for 40 tokens/s is 64.8 ms, down from 80.77 ms at 2.31 accepted drafts and 18 ms draft time. Recalculate after the cache fix.

1. **Time the real verifier.** Measure [GPU argmax](../run/wt/muse-gguf/src/models/muse-glimmer-1.5-30b/glimmer.hip#L751) and the [sampled server path](../run/wt/muse-gguf/tools/g9-server.cpp#L2094) separately at 0.5K, 8K, 16K and 32K. Sweep `G9_DFLASH_W=1,3,5,7,9,11,15` one value per run, plus adaptive and plain. Width means drafts, so verification processes one extra column. The current [timing loop](../run/wt/muse-gguf/tools/g9-vbench.cpp#L136) requests only final logits. It misses the cost of scoring every verification column.
2. **Optimize the measured bottleneck.** The FFN accounts for 82.4% of block projection weights by [shape](../run/wt/muse-gguf/src/core/config.cpp#L316). If projections dominate, tune [packed Q4_K](../run/wt/muse-gguf/src/kernels/mv_gfx900.hip#L752) for rank-local 6,656 × 9,984 and 9,984 × 6,656 matrices at the most frequent widths. Preserve zero spills and check width 1 separately. If global attention dominates at long context, instead tune its partitioning and KV tile reuse. Check that the graph cache distinguishes every new launch variant.
3. **Choose when to speculate.** The [controller](../run/wt/muse-gguf/src/core/dfl_ctl.h#L36) already optimizes expected tokens per millisecond. Seed it with measured curves by context and sampling mode. Add plain decode as an option before paying draft cost, with periodic retries when acceptance recovers. Track verified tokens, rejects, rewind cost and total wall time. A shorter verification width still incurs the full 15-proposal draft pass.
4. **Reduce remaining overhead.** If traces justify it, batch draft top-16 transfers into pinned buffers and remove redundant stream waits while preserving lifetimes. For sampled requests, transfer only needed rows or exact compatible top-k results with full-logit fallback for grammar and logprobs. Retest greedy, sampled and tool calls.

## 5. Decide what ships

Run one change at a time against the corrected baseline. Screen with a warm-up and three paired runs. Confirm finalists with at least three alternating A–B–B–A blocks and a held-out mixed-session replay. Keep separate prefill and decode geometric means of per-case speed ratios. Report raw medians, run spread and total replay time.

* **Performance decision, proposed.** Keep a change if either phase improves at least 3% beyond measured noise, the other loses at most 2%, and neither p95 first-token latency nor p95 inter-token gap worsens more than 5%. Recheck any individual regression above 5%. Choose the fastest combined build on the mixed replay that passes both phase checks.
* **Quality decision.** Require bitwise equality for exact paths at widths 1–16, greedy plain/DFlash2 token parity, correct rewind and archive behavior, valid tool calls and fixed-seed sampling tests. For rounding changes, require the existing mean KLD ≤ 0.01 and top-1 agreement ≥ 95% per suite, plus review of tail divergence and long-range retrieval against the corrected reference. Reject non-finite results.
* **Release decision.** Repeat the full matrix on the combined build, then soak alternating long prompts, edits, cancellation and session switches under the hardware guard. Save the winning settings, raw logs, hashes and rollback build. Keep each new path switchable. If results split by workload, publish separate presets with their measured trade-offs.

## Reproduce the cache finding on CPU

This position-only model mirrors the write-before-read order. It does not evaluate model quality.

```python
def missing_rows(capacity, start=2048, chunk=512, window=2048):
    ring = [-1] * capacity
    for position in range(start + chunk):
        ring[position % capacity] = position
    return [p for p in range(max(0, start - window + 1), start + 1)
            if ring[p % capacity] != p]

assert missing_rows(2072) == list(range(1, 488))
assert missing_rows(2072, chunk=25) == []
assert missing_rows(2072, chunk=26) == [1]
assert missing_rows(2560) == []
```
