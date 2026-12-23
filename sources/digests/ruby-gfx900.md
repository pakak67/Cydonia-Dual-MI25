# ruby-gfx900 (the base), branch gfx900-mi25 at bf79ba3

MIT. The gfx900 fork of Ruby (ruby-gfx906), by vega-bench. 61 commits ahead of the common ancestor `9f68dec`; upstream is 124 ahead of it.

## What it does today (its own report: two MI25, 250 W, x16, ROCm 6.3.4; committed artifacts under `bench/verification/`)

| | tok/s |
|---|---:|
| Decode, no drafts | 110.0 |
| Decode, greedy code with MTP | 179 to 230 |
| Decode, sampled code | 189 |
| Decode, prose (tg128) | 177 |
| Decode at 17K to 20K of context | 158 to 178 |
| File edits (prompt lookup) | 453 to 485 |
| Prefill pp512 / pp2048 / pp4096 / pp8192 | 1,505 / 1,961 / 1,807 / 1,741 |

14.2 GiB a card at 196K context with the KV cache in host memory. Loads in about 22 s from the page cache.

**Nobody has run it on this rig.** Expect less: 170 W, and GPU0 on x8. Our guess before measuring: 100 to 108 plain, 165 to 215 for code, 1,350 to 1,600 for prefill.

## How it splits the model

- **Row split** (`G9_RSPLIT=a,b`): both cards work on every layer. Half of the heads, half of every expert's intermediate channels, half of the output head on each; the halves meet in pinned host memory. This is why it is twice as fast for one user as a layer split, where one card waits while the other works.
- **Mirrored on both cards:** the hyper-connection mixers and the routers. Each card reads all of them.
- One decode token is about 390 kernel launches with about 1.5 us between them.

## Milliseconds a pass, by columns checked at once (250 W)

| columns | 1 | 2 | 3 | 5 | 8 | 12 | 16 | 20 | 24 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| whole pass | 8.94 | 10.32 | 12.30 | 14.37 | 18.20 | 22.28 | 27.67 | 32.3 | 38.1 |
| FFN only | 2.47 | 3.44 | 4.46 | 5.66 | 7.77 | | 12.27 | | |

Half the output head: 0.552 ms (378 GB/s, so it already streams at full speed). An MTP draft step: 0.98 ms.

**Where the 8.94 ms go** (our estimate; only the FFN and the head are measured): GDN 2.5, FFN 2.47, hyper-connection mixers 1.8 (81 calls), attention 1.0, gaps between launches 0.6, output head 0.55, exchanges 0.5.

## Where things are

| what | file |
|---|---|
| Row-split decode graph, FFN, mixers | `src/models/qwen4-35b-a3b/qwen4_rsplit.inc`, `qwen4_dec.inc`, `qwen4_mixn.inc`, `qwen4_graph.inc` |
| Attention, block selection, host KV | `qwen4_qsa.inc`, `qwen4_qsread.inc`, `qwen4_host.inc` (same directory) |
| GDN layers, prefill, the model class | `src/models/qwen3.8-27b/qwen35.hip`, `qwen35.h` |
| Cross-card exchange | `src/models/qwen3.8-27b/tsplit.inc` |
| gfx900 matvecs, emulated dot product | `src/kernels/mv_gfx900.hip`, `g9_dot.h` |
| Prefill matmuls, K-quant experts | `src/kernels/gemm.hip`, `mmqk_pk.inc` |
| Draft controller, command graphs, memory fit | `src/core/spec_ctl.h`, `dgraph.h`, `fit.cpp` |
| Server | `tools/g9-server.cpp`, `g9-api.h` |
| Every switch, with its measurement | `docs/env.md` |

The commit messages carry the measurements: `git log 9f68dec..hg9/trunk`.

`qwen35.hip` includes every `.inc`, so it is one translation unit: a change to any kernel recompiles all of it (minutes). `hg9 kstats` compiles the device side alone. `mv.hip` is worse: the fork's README gives about 40 minutes for it on one core, and changes to `mv.h`, `g9_dot.h`, `device.h` or `repack.h` trigger it.

## Static facts of its kernels

Compiled for gfx900 with clang 17 (Ubuntu's HIP 5.7) in the cloud, not with the ROCm 6.3.4 compiler of the rig, so treat the numbers as hints and check with `hg9 kstats --all`.

| kernel | VGPRs | spilled | code bytes |
|---|---:|---:|---:|
| `k_attn_split2<6,false,1,3>` (check of 3 columns) | 256 | 401 | 30,424 |
| `k_qsa_score_b<4>` | 256 | 208 | 11,136 |
| `k_attn_split2<6,false,1,2>` | 256 | 189 | 20,108 |
| `k_q4_hcdown_p<1,2>` | 128 | 140 | 14,552 |
| `k_attn_split2<6,false,1,5>` | 256 | 66 | 38,516 |
| `rs::k_ffn` (largest variant) | 128 | 1 | about 36,700 |

Over 32 KB of code a kernel does not fit the instruction cache.

## Prefill on gfx900

- The int8 matmul path needs `v_dot4`, so it is off. Dense matrices are unpacked to FP16 and multiplied by rocBLAS or by the hand-written `k_gemm_hk` (`G9_GEMM_F16`, `G9_GEMM_KC`, `G9_GEMM_HK`). Experts run in `mmqk_pk.inc` with packed 16-bit products.
- Upstream's `G9_PF_MMQ` therefore does nothing here. Do not port it.
- The row split sends about 9 MB a layer each way for a 1,024-token chunk. At 6.9 GB/s that is 1.3 ms a layer on GPU0.
