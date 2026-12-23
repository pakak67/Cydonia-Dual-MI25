# Research: Qwen4-35B-A3B on HELIOS-G9

Synthesis of the fourteen scout reports (`research/R01.json` .. `research/R14.json`) and the
239 claims checked in `research/verification.json` (165 confirmed, 57 overstated, 17 wrong; 8
gfx900-inapplicable findings were not in the verification batch). Every claim below carries the
scout and finding number (`R05#3`) plus a file, commit or link. Paths without a prefix are in
`run/engine/` (source files under `src/` are named by basename, e.g. `qwen4_host.inc`);
`upstream-pin:` paths are on branch `upstream-pin`; `results/`, `research/`, `docs/` are in the
package; `run/ref/ninfer-all` and `run/ref/mi-scream` are the reference clones. Numbers are
marked **measured here** (this rig, with the results file), **reported** (another machine or a
commit), or **derived** (arithmetic shown). Wrong findings are left out; overstated ones are
stated with the corrected fact.

## 1. What the reader must know first

- **Current trunk is `e02a9b2`** (`hg9/config.json`: `G9_RSPLIT=1,0`, `G9_KV_HOST=1`,
  `--mtp auto`, ctx 196608). It includes `CFG-01`, accepted at **+1.084 % score** (SE 0.724;
  plain -0.06, code +1.76, prose +2.20, edit +4.26, pp512 +0.45, pp2048 +0.50, pp8192 +0.56;
  texts equal). The PCIe byte path is symmetric, so the mechanism of this gain is not
  established (guess: run/host variance); it is not a predictive lever (`R09#11`;
  `results/tickets/CFG-01.json`, `run/engine/hg9/config.json`).
- **The baseline on this rig** (`7e7ba3f`, measured 2026-12-19, median of three rounds):
  plain **110.6 tok/s**, code **247.5**, prose **151.9**, edit **441.5**, pp512 **1,271**,
  pp2048 **1,404**, pp8192 **1,369**. Widths in ms: 1: 9.04, 2: 11.13, 3: 12.86, 5: 15.19,
  8: 19.29, 12: 23.71. Ceilings (every byte at 796.3 GB/s aggregate): plain 242.8, code
  493.5, prose 389.7, pp2048/8192 5,479. KLD decode 0.02753 (top-1 91.50 %), prefill 0.03089
  (top-1 91.54 %); GSM8K 97.0 %; texts and KLD repeat (`results/BASELINE.md`,
  `results/baseline.json`, `results/ceilings.json`). Trunk after CFG-01 is 9.01 ms width 1 and
  111.0 tok/s plain (`run/state/campaign.json` metrics; `results/LEDGER.md`).
- **Score weights** (`docs/spec.md:47-55`, `forge/bench.py:18-19`): decode 60 % = plain 0.20 +
  code 0.20 + prose 0.15 + edit 0.05; prefill 40 % = pp512 0.05 + pp2048 0.20 + pp8192 0.15.
  So a uniform MTP-kernel speedup `x` on code+prose+edit moves the score ~`x^0.40`; a
  plain-only speedup ~`x^0.20`; an edit-only speedup ~`x^0.05` (`R05#10`).
- **Bench prompts are bigger than their names**: pp512 has **635** prompt tokens, pp2048
  **2,167**, pp8192 **10,300** (`results/baseline.json` detail). Wall time at baseline is
  therefore ~499 ms, ~1,544 ms and ~7,523 ms, i.e. **~730 ms per 1,024-token prefill chunk**
  (derived: 2167/1403.7 = 1.544 s; 10300/1369.1 = 7.523 s).
- **The machine runs native TheRock HIP 7.14.60850 and clang 23.0.0git, not the ROCm 6.3.4
  container** named in the task/spec: docker is absent, `/opt/rocm` does not exist, and every
  measurement in the reports is on native 7.14 (`R11#0`, `R12#0`; `results/host.json` runtime).
  The container comparison could not be run.
- **The profile's decode table is invalid**: `forge/profiler.py:69` runs `g9-gen -f
  kld-text.txt -n64` without `--ctx`; `g9-gen` defaults to ctx 4096, the 34,068 B prompt
  exceeds it, and the run exits 1 (`depth + prompt + n exceeds ctx 4096`). The reported 6.64 ms
  is four model-load blit kernels (`__amd_rocclr_copyBuffer` 287 calls each card;
  `__amd_rocclr_fillBufferAligned` 293 calls on Agent 3 and 188 on Agent 2), not decode
  (`R12#24`; `results/profile/PROFILE.md:67-76`, `trace-decode1.log:18`). The prefill 2048 table
  is a separate, valid run (with one warm run included).
- **The rig**: two MI25 gfx900, 64 CUs each on NUMA node 0, 15.984 GiB visible VRAM/card,
  150 W caps (max 260 W), 121.5 GiB RAM; GPU 0 `0000:06:00.0` on x8, GPU 1 `0000:09:00.0` on
  x16; stock HBM2 945 MHz/1000 mV, VBIOS 113-D0513300-C104; native 7.14, kernel 7.0.0-48,
  `vm.compaction_proactiveness=20`, `amdgpu.runpm=-1`, governor schedutil, THP madvise
  (`results/host.json`; `R04#3`, `R04#16`, `R14#1`, `R14#3`). HELIOS measured HBM pure read
  379.6–413.3 GB/s (mean **398.15 GB/s/card**; aggregate 796.3), peer copy 3.0–3.2 GB/s, and
  CPU quant-dot 47.8–53.9 GB/s at 12 physical threads (`R14#1`; `host.json`).
- **Fork power/temperature numbers do not transfer**: the fork's README numbers are from a
  250 W unlock with 477 W peak combined; this rig's caps are 150 W (max 260) and never raised
  (`R14#16`; `docs/directive.md` D-11).

## 2. Where a decode token's time goes

### 2.1 Kernel inventory and shape of a plain pass

- One plain decode pass per card is **~332.5 kernels**: ~321.5 inside the hipGraph and 11
  outside (layer 0's 7, `k_hc_post`, `k_q4g_bcast`, two PLE key/value matvecs). The
  graph covers layers 1..39, PLE gate/conv, final mixer and LM head; the first pass of a new
  key is recorded and captured on the second pass (2–3 ms host) (`R01#0`, `R01#17`;
  `qwen4_graph.inc:197-214`, `docs/dev/decode-graphs.md:29-30`). A 5-column draft check is
  ~402 kernels/card, ~390 in the graph (`R01` summary; `docs/dev/decode-graphs.md`).
- Layer geometry: 40 trunk layers = 30 GDN + 10 attention; hc=4 (row 8,192 floats = 32 KiB
  fp32); PLE at block 1; row split halves heads (`n_head 16→8`, `n_head_kv 2→1`,
  `ssm_k_heads 16→8`, `ssm_v_heads 32→16`, `ssm_inner 4096→2048`) (`R02#0`, `R09#0`;
  GGUF metadata). Attention row split uses `k_attn_split<8>`/`k_attn_split_b<8>`, not
  `k_attn_split2<6>` (`R01#17`).
- The GDN stage (30 layers) runs 4 launches/layer/card plain: merged `qkvz` Q8_0 matvec
  (N=6144, K=2048, 13.37 MB), `k_gdn_head<<<16,512>>>` (16 of 64 CUs, state 1 MiB read+write),
  `out_gdn` Q8_0 matvec (4.46 MB) and `rs_ksum` (`k_ts_sum`) exchange of 2,048 floats. Weights
  ≈539 MB/card/pass plus ≈30 MB state read (60 MB read+write); the `wa/wb` tensors are Q8_0,
  not BF16 (`R01#5`).
- The attention stage (10 layers) plain is 11 launches/layer: one `k_mv9<1,2>` (74 row groups,
  10.55 MB/card: q 8.91 MB + k 0.557 + v 0.557 + indexer k_proj 0.524), `k_idx_raw` and
  `k_idx_pool` every 4th token (QSA indexer is forced on whenever ctx > 2051, even at short
  dense context), `k_attn_prep`, `k_attn_split<8>`, `k_attn_combine`, `k_quantize_q8_1` +
  `out_attn` matvec (4.46 MB), and `k_ts_sum` (8 KB each way). KV read is 1,024 B/key/card
  (f16) (`R01#7`).
- The MoE stage (40 layers) plain is **one `k_ffm<Q4_K,Q5_K,1><<<64,512>>>` per layer**
  (`G9_RS_FFM=1`), not `k_ffn`; `k_ffn` is bypassed by default and only the Q8_0 MTP head's
  FFN uses it (`R01#9`, `R01#17`, `R11#6`; `qwen4_rsplit.inc:1241-1262`,
  `qwen35.hip:3353-3358`). Weights/card/layer are 10.326 MB: 8 routed chunks
  (589,824 gate/up + 360,448 down) + shared (1,114,112 + 557,056) + router BF16 1,052,672,
  i.e. **413.0 MB/card/pass**. Underuse: router rows map to blocks 0..32 (33/64 CUs), gate/up
  has 36 items on blocks 0..35 (36/64 CUs), down has 288 wave tasks for 512 slots (~56 %).
  Internal xswap: 8 KB each way, 32 system-scope flags/layer (`R01#9`).
- PLE (block 1): `ple_key` BF16 [2048,8192] 33,554,432 B and `ple_value` BF16 [2048,2048]
  8,388,608 B are not row-sliced, so both cards read all **41.94 MB/card/pass**. At nt=1 the
  PLE runs two `mv_f32` launches outside the graph; the host gathers 16 IQ4_NL rows (8 KB),
  issues 16 `madvise(MADV_WILLNEED)` calls and a pinned 8 KB H2D after `hipEventSynchronize`
  (`R01#11`, `R01#14`).
- LM head: `output.weight` Q6_K [2048,248320] is split in 256-row runs; each card reads
  124,160 rows × 1,680 B = **208.6 MB/card/pass** (0.524 ms at 398 GB/s; 0.552 ms measured at
  378 GB/s/card, commit `5a5d470`). `lm9` supports widths 1..16 in one pass and splits
  17..24 into two passes (`R01#12`, `R08#6`; `mv_gfx900.hip:452-468`, `qwen4_host.inc`).

### 2.2 The byte floor and the gap to 9 ms

Per-card weight stream is **~1.76 GB** (mixers 405.5 MB, MoE 413.0 MB, GDN ~539 MB,
attention 150.1 MB, PLE 41.9 MB, LM head 208.6 MB) → **4.42 ms at 398 GB/s**, or ~226 tok/s
as a pure-stream bound for the actual two-card traffic (~3.52 GB aggregate, because mirrored
tensors are read by both cards). The published 242.8 tok/s ceiling uses unique 3.2803 GB at
796.3 GB/s = 4.12 ms (`R01` summary; `R08#0`, `R08#2`; `results/ceilings.json`). The measured
9.01 ms pass is **2.04× the 4.42 ms stream floor**; the floor is 49 % of the measured pass
(derived: 4.42/9.01).

Correction to the file-byte count: `R08#2` counts mixer files at 0.3638 GB/card, but the
engine's v4 layout pads `down_inject` from N=260 to 320 rows (`qwen4_dec.inc:62`), so a decode
pass actually reads 405.5 MB/card of mixers: 80 × (320/260 × 2,263,040 + 2,228,224) +
4,456,448 = 405,536,768 B (derived from GGUF sizes and the v4 padding rule).

Where the remaining ~4.6 ms goes, from source arithmetic and the measured `G9_PARTS` timings
(graphs off, this rig, `results/profile/PROFILE.md`; `R01#15`):

| width | ms/pass card 1 | mixers (81) | GDN (30) | attention (10) | FFN (40) | exchange (40) | other (80) |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 8.662 | 2.079 | -0.011 | -0.004 | 2.580 | 0.367 | 3.650 |
| 2 | 10.753 | 2.539 | -0.007 | -0.002 | 3.683 | 0.458 | 4.082 |
| 3 | 12.540 | 2.965 | -0.004 | -0.001 | 4.812 | 0.528 | 4.240 |
| 5 | 15.056 | 3.746 | -0.005 | -0.002 | 5.867 | 0.512 | 4.938 |
| 8 | 19.384 | 4.432 | -0.002 | -0.000 | 7.775 | 0.753 | 6.427 |
| 12 | 23.834 | 4.695 | 0.001 | 0.001 | 10.111 | 0.851 | 8.176 |

Card 0 differs by <0.1 ms at width 1 (8.708 ms: mixers 2.028, FFN 2.611, exchange 0.475,
other 3.607) (`results/profile/PROFILE.md`). The negative GDN/attention buckets mean the part
labels are mis-attributed for those stages (their work is inside "other" or the active part);
use the bucket split for mixers/FFN/exchange, not for GDN/attention. The "exchange" bucket is
only the 40 `k_ts_sum` calls; `k_ffm` xswap sits in FFN and `k_hcw` swap in mixers
(`R01#13`, `R09#1`, `R09#2`).

From width 1 to width 5 the pass grows **+6.39 ms**: FFN **+3.29 ms** (51 % of the growth),
mixers **+1.67 ms** (26 %), other **+1.29 ms** (20 %), exchange **+0.15 ms** (2 %) (derived
from the table above). This matches the byte growth for width 5: MoE/card grows to ~1.09 GB
(24 distinct of 40 routed slots, shared expert read twice because FM=3 gives NS=2 chunks),
total ~2.43 GB/card → 6.11 ms HBM lower bound vs 15.11 ms measured (`R01` summary,
`R01-T3`).

Specific losses outside the weight stream:

- **Dispatch gaps**: ~0.50 ms plain (332.5 kernels × 1.50 µs) and ~0.60 ms width 5 (402
  kernels × 1.50 µs; R01#15 counted the 391 graph kernels = 0.585 ms) (`R01#17`; `R01#15`).
  Microbench on this rig: a 100-node graph replays
  in 162 µs = **1.62 µs/kernel**, one host enqueue; a 1-node graph costs 27 µs fixed
  (`R12#2`). Launch enqueue is 1.6–2.6 µs; launch+stream-sync 8.2–11.4 µs; a 320 B kernel
  argument adds ~0.5 µs host enqueue but graph replay ignores arg size up to 1 KB (`R12#1`,
  `R12#22`).
- **`k_ffm` underuse**: 413 MB/card at ~56 % effective CU share is ~1.86 ms vs 1.04 ms at
  full HBM, against the 2.58 ms FFN bucket measured here (fork-reported 2.47 ms on its own
  run); router phase 42.1 MB/card at 33/64 CUs is ~0.20 vs 0.106 ms; gate/up phase 233.3 MB
  at 36/64 CUs is ~1.05 vs 0.586 ms (`R01#9`, `R01#15`; tickets `R01-T1`, `R01-T2`).
- **`k_hcw` up-half underuse**: `k_hcw` launches 60 blocks × 512 threads (8 waves); all do
  the down half, only blocks 0..31 do norm+up. Up weights are 2,228,224 B = 44.5 % of the
  5,013,504 B mixer stream; 178.5 MB/card/pass on 32/64 CUs is ~0.90 ms vs 0.45 ms at 64 CUs.
  4 of 64 CUs are idle. Mixer bucket measured here: 2.079 ms/81 = 25.7 µs/call; fork
  `k_q4_hcf` reported 29.1 µs/call after rolling (commit `51f5b40`, 110–123 VGPR, 0 spills)
  (`R01#4`, `R01#15`, `R06#1`, `R06#12`; `qwen4_mixn.inc:373-383,460-494,611-613`).
- **`k_gdn_head` on 16/64 CUs** (DEC-03): 30 layers, 1 MiB state read+write per layer;
  upstream `rs_gdn.inc` (f6160c8) cuts 128 state columns over 4 blocks/head → 64 blocks and
  reports 131.9→134.6 tok/s (+2.0 % plain) on the author's card (`R01#5`, `R03#1`).
- **Exchanges**: plain token has **80 cross-card exchanges** (40 `k_ts_sum` +
  40 `k_ffm` xswap), 640 KiB each way/card and **1,600 system-scope flag handshakes each
  way/token**; measured `G9_PARTS` exchange 0.367 ms card 1 / 0.475 ms card 0 (40 calls,
  graphs off). Microbench: 8 KB each way `k_ts_sum` **5.216 µs** at nb=8 warm vs x8 link floor
  2.89 µs (kernel write/read) or 2.33 µs (copy engine); flag ping-pong 1.74 µs
  (`R09#1`, `R09#2`, `R09#3`). Width 5 has 161 exchanges/card/pass and rank0 traffic
  6,846,720 B → ~0.98 ms on x8 / ~0.50 ms on x16 (baseline order; after CFG-01 rank0 is the
  x16 card) (`R01#13`).
- **Graph replay / host waits**: graph capture gives 1.4 % at width 1 (9.07→8.94 ms), 1.8 %
  at width 2, <1 % at 4–12, 0 at 16 (commit `143172f`; `R12#23`). `topk_rows` on row split
  launches 2 `k_topk` + 2 D2H copies **per rank** and syncs both streams: ~13–19 µs/call,
  with 2–3 calls per MTP cycle → ~27–57 µs (~0.18–0.38 % of score) (`R12#23`). Graph key
  changes (width, 512-key dense bucket, pool bit, mode) pay 2–3 ms capture on the second
  pass (`R01#14`). PLE host gather measured warm **0.0158 ms/token** (max call 19.7 ms;
  cold author figure 5.4 ms/token) (`R14#8`). TsWorker spins 2 ms with yield then cv.wait;
  after CFG-01 rank0 is GPU 1 and TsWorker runs GPU 0 (`R01#14`).
- **MTP draft step**: reported **0.98 ms** on the author's two MI25 after commit `49eea37`
  (1.18→0.98 ms; MTP auto 151.9→154.3 tok/s, +1.6 %); this rig has no phase measurement yet
  (`R07#15`, `R07-DRAFT-PROF`). Derived breakdown with the 12-07 head: draft LM head reads
  26.4 % of 248,320 rows = 0.110 GB total, 0.055 GB/card at 378 GB/s/card = **0.146 ms/step**;
  the remaining ~0.83 ms is body + top-k + host round trips (guess) (`R07#16`). Engine waits
  D+1 logical `topk_rows` rounds per cycle (up to 7 with depth 6), each doing 2
  `hipStreamSynchronize` calls on row split = **up to 14 actual syncs/cycle** (`R05#4`).

## 3. Where a prompt chunk's time goes

Measured baseline prompt times: pp512 635 tok / 1,271.4 tok/s = **499 ms**; pp2048 2,167 /
1,403.7 = **1,544 ms**; pp8192 10,300 / 1,369.1 = **7,523 ms** (derived from
`results/baseline.json`). Per 1,024-token chunk: **~730–748 ms** at pp2048/pp8192 (~805 ms at
pp512, where fixed per-chunk/MTP overhead is a larger share). The measured pp2048/pp8192 rates
are 26 % / 25 % of the 5,479 tok/s ceiling.

### 3.1 Compute floor and measured GEMM rates

Per 1,024-token chunk, per card (`R02#3`, `R02#4`, `R02#6`; GGUF/row-split geometry):

| part | GFLOP/card/chunk | notes |
|---|---:|---|
| GDN projections (30 layers) | 1,030.8 | qkv_gate 25.77 + ssm_out 8.59 per layer |
| attention projections + indexer + out (10) | 284.5 | qkv 19.33, k_proj 0.537, out 8.59 per layer |
| attention dense QK/PV core (10) | 85.9 / 171.8 | chunk 1 (pbase 0) / chunk 2 (pbase 1024) |
| routed experts (40, top-8, unpadded) | 1,030.8 | 1,143.5 with 8-row padding |
| shared expert (40) | 128.8 | half tokens/card under hcp |
| HC mixers (81) | 350.6 | down K=8192,N=260; up K=256,N=8192 |
| router (40, mirrored) | 43.0 | F32 read, BF16 copy in engine |
| PLE (block 1, mirrored) | 43.0 | duplicated on both cards |
| **total** | **2,997.4 / 3,083.3** | **183 / 188 ms at 16.41 TF/s** |

Measured on this rig (`R10#0`, `R10#2`, `R10#5`, `R10#10`, `R10#13`):
- Best FP16 GEMM is rocBLAS/Tensile **`Cijk_Ailk_Bljk_HB_MT128x128x16_SN`** (fp16 accumulate):
  **17.66 TF/s** fresh on 6144×1024×2048, 17.31 on 248320×1024×2048, **17.34 TF/s** in the
  engine pp2048 profile; 63 VGPR, 63 SGPR, 16 KB LDS, 29.6 KB code, no spill, 80.1 % FMA in a
  1278-instruction/32-k loop. 17.66 TF/s implies ~1.08 GHz if FMA issues fully (derived; clocks
  are not logged). FP32 compute is 9.50–9.70 TF/s.
- Other selected rocBLAS solutions: MT128x64x8 14.47 TF/s, MT128x64x16 13.03, MT128x128x32
  14.77, MT64x64x16 11.27; attention uses HS_HPA (fp32 accumulate) at **5.32 TF/s**
  (MT128x64x16, 24.2 ms/card/run) and **8.64 TF/s** (MT64x64x16, 14.91 ms/card/run) for
  128.8 GFLOP — 56 % / 91 % of the fp32 ceiling, about half the fp16-accumulate rate.
- The fork's **`k_gemm_hk`** (96×64 tile, 256 threads, TT6×4, KU=32, 85 VGPR, 10,240 B LDS,
  7,424 B code) measures **6.49 TF/s in pp2048** (54.4 ms/card/run, 162 calls, 353.3 GFLOP,
  3.73 % of wall) and 6.89 TF/s isolated; 10.40 TF/s at N=1024. It is limited by 1.67 B/fma
  LDS traffic, 2 blocks/CU (85 VGPR), 1.5 waves of 192 blocks, and 10.8 % N=260 padding.
- All FP16 dense GEMMs in the pp2048 profile total **311.9 ms/card/run** (3,922 GFLOP; HB+HK
  272.8 ms, HSS 39.1 ms) against a 1,459 ms wall computed as 2048/1403.7; the bench prompt
  actually has 2,167 tokens (wall 1,544 ms), so shares are ~5.5 % smaller (derived). Dense
  FP16 GEMM is ~20–21 % of the prompt wall; k_gemm_hk alone ~3.5–3.7 %.
- **Routed experts** are ~1,030.8 GFLOP/card/chunk unpadded (1,143.5 padded); the
  `mmqk_pk` inner loop has **32 `pk_mad` vs ~40 other instructions = ~44.4 % math** (corrected
  from 42 %), ~6.7 TF/s equivalent, giving **~171 ms/chunk** if that rate holds — close to the
  23 % of the 730 ms wall (`R02#10`; `mmqk_pk.inc:45-94`; `R10` measured f16 rocBLAS 17.66).
- Prefill path on gfx900: `gemm_i8_default()` is **false** on gfx900 (int8 needs v_dot4), so
  dense Q8_0/BF16 weights are dequantized to fp16 and run rocBLAS fp16 for K≤4096, and
  `k_gemm_hk` (nc=8 × kc=1024) + `k_h2h_sum` for the hc mixer down K=8192. K-quant experts use
  `mmqk_pk` items; Q8_0 MTP experts use emulated int8 `k_mmq` (`R02#1`, `R02#16`, `R14#12`;
  `gemm.hip:1418-1453`). `docs/env.md:94` wrongly says `G9_GEMM_I8` defaults on.
- **ILE/overhead**: q4_mtp runs the whole MTP block over all P=1024 prompt pairs every chunk
  (even though only the last pair's residual is kept and `want_logits=false`): ~160
  GFLOP/card/chunk (~5.2 % of chunk compute), plus MTP exchanges; pp8192 does 8 such passes
  (`R02#11`, `R05#13`).

### 3.2 Exchanges, host paths and PLE in a chunk

- Standard prefill exchange ledger: **161 calls/chunk** (81 mixer xch + 80 block-output sums)
  = **338 MiB each way/card**, 163 launches, 168,960 piece flags each way; measured
  `G9_PARTS` = **65.3 ms/chunk** on card 1 (matches 161 calls/65.325 ms), plus MTP extras:
  end-of-chunk whole 16 MiB each way (2.69 ms), `q4_mtp` `ts_h` 32 MiB each way (4 launches,
  6.05 ms), MTP block sums 2×4 MiB fp16 (0.72+0.72 ms) → **394 MiB each way, 171 launches,
  185,344 flags, ~75.2 ms exchange kernel time (~10 % of a 730 ms chunk)** (`R09#5`,
  `R09#13`, `R02#7`; `tsplit.inc:83-215`). Without MTP the ledger is 338 MiB, ~64.6–65 ms.
- Raw x8 link floor at measured H2D 6.90 / D2H 7.08 GB/s: **59.9 ms/chunk** with MTP
  (51.4 ms without MTP, 394/338 MiB) (`R02#8`; `sources/digests/rig-facts.md:10-12`). The
  gap from 60 to 75 ms is flag/piece overhead and skew. Microbench: `k_ts_xch` fp16 2 MiB
  each way **0.387 ms** (5.42 GB/s each way), fp32 4 MiB 0.678 ms (6.19 GB/s), `k_ts_suml`
  fp16 4 MiB 0.723 ms, non-overlapped `k_ts_sum` fp32 4 MiB 1.203 ms; a two-stream copy
  engine does 2 MiB each way in 0.338 ms on card 0 and 0.210 ms on card 1 (12.7 % faster)
  (`R09#6`, `R09#9`, `R09#16`). In the engine profile, `k_ts_xch<true,true>` shows 2.39 ms/call
  on Agent 2 vs 0.416 ms on Agent 3 (480 calls each) — the kernel time includes waiting on
  the peer/spin barriers, not just transfer (`results/profile/PROFILE.md`; arithmetic
  against the 0.387 ms microbench).
- `k_ts_xch`/`k_ts_suml` already overlap out and in (waves 0–1 write, 2–3 read), so PF-03 as
  written for upstream `rs_pf.inc`/`TsComm::join` does not touch the default Qwen4 path
  (G9_RS_KO=1, G9_RS_FFN_COL=1 never call `join`) (`R09#6`, `R09#7`, `R02#16`).
- PLE in prefill: both cards run full PLE key/value BF16 [2048,8192]+[2048,2048] as fp16
  dequant GEMMs = **42.95 GFLOP/card/chunk** (43.0 total), read+write 41.94 MB, host gathers
  16×1024 IQ4_NL rows (72 B each = 1.18 MB) into 8 MiB fp32 then H2D 8 MiB/card; a whole-R
  16 MiB fp32 exchange (2 launches, 4,096 flags, 2.69 ms) runs at the PLE boundary
  (`R02#6`, `R09#5`; `qwen4_hcpf.inc:94,99`).
- `eh_proj` in `q4_mtp` repeats dequantization **4×/chunk** (loop r=0..NC step ehc=1024):
  Q8_0 [4096,2048] 8.92 MB read + 16.78 MB fp16 write ×4 = 35.7 MB read + 67.1 MB write, plus
  converting 1024×4096 fp32 input four times; one call with nt=NC=4096 fits (`R02#15`;
  `qwen4_host.inc:758-760`).
- `q4_embed` uploads 8 MiB fp32/card per chunk through pinned staging and records `pin_ev_`;
  `q4_stage` waits on `pin_ev_` before reusing; `gemm_->take` waits `ev_dq_` and prefetch
  waits `ev_mm_`; mismatch dequantizes inline; `mdev`/`k_moe_group` avoid per-layer host
  readbacks (`R02#14`; `gemm.hip:1369-1400`, `qwen4_host.inc:311-338`). At 2,048 tokens the
  host-KV ring has no miss: `kvh_flush` D2H is gated at `n_past - hc >= qsa_H_ + QSA_LAG =
  2072`, and host-KV indexer fast path holds until slots overflow at 49,152 tokens
  (`R01#16`, `R02#14`; `qwen4_qsa.inc:547,708`).
- Attention causal waste: with default `G9_ATTN_PF_MB=512 MiB`, one rectangular tile
  computes all `pbase+nt` keys for every query; chunk 1 wastes 50 % and chunk 2 25 % of QK/PV
  work (85.9 GFLOP/card over 10 layers for a 2048 prompt) (`R02#4`, `R02#13`; `gemm.hip:1729-1756`).
  At 32 MiB tiling, pp2048 saves 22.2 %/16.7 % of QK/PV work (18.5 % average), pp8192 8.8 %
  total; at 16 MiB 25.0 %/9.9 % but tiles become small (`R02#13`).

### 3.3 Profile caveats for prefill

`results/profile/PROFILE.md` prefill table (rocprofv3, includes one warm run) sums 7,982 ms
over both cards. Its largest row is `k_ts_xch<true,true>` 1,147.8 ms on Agent 2 (480 calls ×
2.39 ms) vs 199.5 ms on Agent 3 (480 × 0.416 ms) — peer-wait/skew inside the kernel, not pure
transfer (see above). The table's MTP/attention exchange rows are 2–3 ms/call versus 0.39 ms
microbench. Treat the profile as a ranking of kernel families (rocBLAS, mmqk, GDN scan,
`k_ts_xch`, `k_hcp_norm`, `k_dq_q8v4`, router), not as an additive wall breakdown.

## 4. Levers, expected gain, evidence, owner lane

All gains are **scout estimates in score percent**; none except CFG-01 is measured on this
rig. Every code/config ticket still passes the controller's A/B and other gates. Ticket ids
`T-101..T-139` are the backlog entries created from these reports; seed ids are in
parentheses where the lever replaces or retargets one.

| # | lane | lever (tickets) | est. gain % | conf | evidence and corrections |
|---:|---|---|---:|---:|---|
| 1 | spec/prefill | **KV-only MTP catch-up**: skip attention output and experts on prompt pairs and non-last draft-0 cells (`T-108`, `T-114`; `R05-01`, `R02-MTP-LAST`) | 1.0–2.0 | 0.45–0.5 | Engine runs full `layer_attn`+`layer_moe` for all P pairs in `q4_mtp` (`qwen4_host.inc:771`); pp8192 does 8 pair passes; ninfer-all `mtp_pass` is kv_only when not drafting (`executor.cpp:11676-11715`). R05#3 confirmed; check last-column equality with hg9 exact before trusting (`R05#3`, `R05#13`, `R02#11`). |
| 2 | spec | **Chain a lone-slot MTP round on device** (`T-115`, `R05-02`; SPEC-01) | 1.5 | 0.35 | Engine waits up to 7 logical `topk_rows` rounds/cycle; each is 2 launches+2 copies+sync per rank = up to 14 `hipStreamSynchronize` calls (`R05#4`); ninfer-all follow() queues verification→follow drafts with two event waits, no host round trip between verify and next draft (`R05#0`, `R05#1`, `R05#2`). Needs device embed table 272.8 MiB/card; HIP 7.14 has no conditional graph API (`R05#5`). |
| 3 | prefill | **Pre-unpack MoE q8_1 activations once per row** (`T-106`, `R02-PK-Y`) | 3.5 | 0.35 | `pkm::pk_chunk/pk_dot` recomputes XOR/mask/split (~32 inst) on top of 32 `pk_mad` per 64-weight chunk (`mmqk_pk.inc:45-94`); ~44.4 % math (`R02#10`); if experts are ~30 % of chunk wall, prefill ~10–11 % → score ~4 %, half ~2 %; exactness/layout must be proven. |
| 4 | quant | **GDN `attn_qkv_gate` + `ssm_out` in Q6_K** (`T-121`, `R08-01`; QNT-02) | 2.0 | 0.55 | 1.0696 GB/token = 32.6 % of token bytes; Q6_K saves 182.85+60.95 = **243.8 MB/token**, 0.306 ms/pass at 796.3 GB/s; Unsloth ships `attn_qkv_gate` Q6_K in UD-Q5_K_M (threshold ≤+0.0014 KLD bound, but see corrected bound in §6); needs gfx900 v4 Q6_K matvec (`R08#3`, `R08#4`, `R08#16`, `R08#17`). Measure KLD ladder first (`T-124`). |
| 5 | decode | **`k_hcw` up half on all 64 CUs** (`T-104`, `T-117`; `R01-T4`, `R06-1`) | 0.6–1.5 | 0.3–0.32 | `k_hcw` 60 blocks, up only blocks 0..31; 178.5 MB/card/pass on 32/64 CUs ~0.90 vs 0.45 ms; 4 CUs idle (`R06#12`; `qwen4_mixn.inc:373-383,460-494,611-613`). T-117 is KLD-gated 64-block/2-lane or 32-row repack; measure profile first (`R06-1`). |
| 6 | spec | **`k_ffm` one chunk per distinct expert, shared expert once** (`T-103`, `R01-T3`) | 1.0 | 0.6 | For 5 columns NS=ceil(C/FM)=2 with FM=3, shared 1.671 MB read twice: 66.85 MB/card/pass = 2.75 % of width-5 stream; widths 6–8 NS=2..3 up to 133.7 MB; based on R01#9 bytes and `qwen4_rsplit.inc:761,897-900`. |
| 7 | decode | **Router rows and gate/up items over all 64 blocks** (`T-101`, `T-102`, `R01-T1`, `R01-T2`) | 0.4 + 0.8 | 0.4–0.55 | Router 257 rows map to blocks 0..32 (33/64 CUs), 42.1 MB/card ~0.20 vs 0.106 ms; gate/up 36 items on blocks 0..35, 233.3 MB/card ~1.05 vs 0.586 ms (`qwen4_rsplit.inc:187,903`; `R01#9`, `R01#15`). |
| 8 | decode | **Retarget DEC-02**: apply `k_ffn5` readfirstlane/SGPR techniques to default `k_ffm` (`T-105`, `R01-T5`) | 0.6 | 0.4 | Plain decode uses `k_ffm`, not `k_ffn`; `k_ffn5` (upstream f245ef0) cut spills 42→12–20 and reported +4 % MTP prose on MI25; fork `k_ffm` has 100 SGPR, 26–28 SS spills (`R01#17`, `R03#0`, `R11#4`). |
| 9 | quant | **HC up matrices in Q6_K** (`T-122`, `R08-02`) | 1.0 | 0.4 | `hc_attn_up+hc_ffn_up` 178.26 MB/card Q8_0; Q6_K saves 40.63 MB/card = 0.102 ms ceiling, ~0.20 ms at current ~200 GB/s/card mixer effective rate; Unsloth ships up Q6_K in UD-IQ4_XS/UD-IQ3_S, down_inject Q8_0; mixers use packed-16-bit `hcw_dot`, not q8v4 (`R08#7`, `R08#8`; `qwen4_mixn.inc`). |
| 10 | decode | **`k_hcw` up-half 64-block with 2 lanes/row or 32-row repack** (`T-117`, `R06-1`) | 1.5 | 0.32 | Same underuse evidence as #5; layout needs 64 up shares for 64 blocks; exactness/KLD gated; profile to decide issue- vs latency-bound (`R06#12`, `R06-1`). |
| 11 | spec | **Column- and rate-aware DraftStop/SpecCtl** (`T-118`, `R07-STOP-COST`; SPEC-02) | 0.8 | 0.3 | On baseline T(c) and t_draft 0.98 ms, derived fixed optima are **d=2/3/4/11** (3/4/5/12 cols) at p=.60/.75/.85/.95; cap Dmax=6 loses 22.8/9.7/2.0/4.9 % vs those optima (derived; §6). SpecCtl caps depth 2; default DraftStop pmin=.5/pdrop=.3/Dmax=6; scalar pmin CFG-09/10 mixed (`R07#2`, `R07#5`, `R07#6`, `R07#7`). |
| 12 | spec/prefill | **Drop redundant MTP `h` broadcast (`ts_h`)** (`T-111`, `T-125`, `R03-01`, `R09-01`) | 0.65–0.7 | 0.4–0.5 | Every `q4_mtp` calls `ts_h(h,n*HW)` (`qwen4_host.inc:752`); prefill pairs exchange 32 MiB each way = 6.05 ms/chunk, 4 launches/8,192 flags; upstream `rs_mtp.inc` tags h and skips it; rank1 may have stale rank0-only buffers, so all pointer sources (`hcat_/hpend_/hbuf_/mtph_`) must be tagged (`R09#13` correction; `R03#12`). |
| 13 | spec | **Draft head over 32,768 tokens** config A/B (`T-120`, `R07-VOCAB-32K`) | 0.5 | 0.25 | `G9_MTP_VOCAB=32768` overrides head metadata (not `G9_SPEC_VOCAB`, which is a no-op under the 12-07 head); halves draft lm_head 0.110→0.055 GB saving ~0.073 ms/step; breaks even if acceptance drops <0.82 pp (`R07#4`, `R07#16`; `mtp_head.cpp:117-121`, `spec_ctl.h:56-63`). |
| 14 | prefill | **`k_gemm_hk` rewrite** (96×64, 192 threads, TT8×4, DepthU16 double-buffered) (`T-128`, `R10-01`) | 0.65 | 0.4 | 54.4 ms/card/run = 3.73 % of pp2048 wall at 6.49 TF/s; Tensile TT8×4 reaches 13.03 TF/s in-engine / 15.22 isolated; 11–13 TF/s saves 25–27 ms = 1.7–1.9 % pp2048 wall → +0.34–0.37 % pp2048-only, +0.68–0.75 % if all prefill scales (`R10#5`, `R10#6`, `R10#13`, `R10#14`; `gemm.hip:468-522`). |
| 15 | spec | **Token-parallel MTP prefill pairs** (`T-126`, `R09-02`) | 0.6 | 0.4 | MTP prompt pairs cost 56 MiB each way (~10.2 ms exchange) + duplicate mixers (~1.4–2.7 ms); token-split turns into 8 MiB each way and removes `ts_h` and end whole-R (`R09#5`, `R09#13`, `R02#11`). |
| 16 | — | **Overlapping tickets — do not add estimates**: T-108/T-114 (one MTP catch-up idea), T-104/T-117 (one `k_hcw` up-half idea), and T-103/T-104/T-117 share one width-5 byte budget | — | — | Rank the routes after profile; adding the two estimates for one effect would overstate the backlog. |
| 17 | quant | **LM head Q6_K → Q5_K/Q4_K** (`T-123`, `R08-03`) | 0.7 (Q5_K) | 0.3 | 417.18 MB/token; half 208.6 MB/card streams at 378 GB/s/card (0.552 ms); Q5_K saves 67.54 MB = 0.089 ms (~+0.59 % score), Q4_K saves 131.11 MB = 0.174 ms (~+1.1 %); no UD quant ships below Q6_K, so KLD is unpublished — measure first (`T-124`; `R08#6`; `mv_gfx900.hip:452-468`). |
| 18 | prefill | **rocBLAS solution-index headroom** (`T-129` measure; `T-130` pin) (`R10-02`, `R10-03`) | 0.45 | 0.3 | Dense HB shapes missing 17.3–17.7 TF/s total 129.2 ms/card/run; attention PV 24.2 ms at 5.32 TF/s; gfx900 HH has 102 solutions all GSU=1, HS_HPA 21 GSU>1; headers expose `solution_index`; savings ~0.4–0.5 % only if both land (`R10#3`, `R10#13`; `rocblas-functions.h:21756-21760`). |
| 19 | spec | **Chained draft rare-token rows** (`T-116`, `R05-03`) | 0.6 | 0.35 | Fixed 65,536 draft vocab truncates ids ≥65,536; 512 BF16 mention rows = 2 MiB/card; ninfer-all measured +1.7 % on 14 prompts (RTX5090, other machine) (`R05#11`; `draft_mentions.h:12-17`, `draft_mentions.cpp:18-57`). |
| 20 | prefill | **Causal query tiling in prefill attention** (`T-110`, `R02-ATT-TILE`) | 0.4 | 0.35 | `G9_ATTN_PF_MB=32` forces `tb=min(nt,budget/(G*nkmax*6))`; saves 18.5 % of QK/PV work over pp2048 chunks, 8.8 % pp8192; not exact (reduction order/KLD) (`R02#13`; `gemm.hip:1729-1756`). |
| 21 | prefill | **Token-parallel PLE in prefill** (`T-127`, `R09-03`) | 0.4 | 0.35 | Removes 16 MiB each way whole-R xch 2.69 ms/chunk, halves duplicated 43 GFLOP PLE GEMMs and 8 MiB H2D; exchange only 9 conv-history rows = 288 KiB (`R09-03`, `R09#5`; `qwen4_hcpf.inc:94,99`). |
| 22 | prefill | **Copy-engine/two-stream prefill exchange** (`T-109`, `R02-XCH-DMA`) | 0.4 (corrected) | 0.3 | Scout estimate 2.5 % assumes 100 ms/chunk saved; measured two-stream copy at 2 MiB each way is only 12.7 % faster than `k_ts_xch`, capping saving at ~7.8 ms/chunk (~1.1 % prefill → ~**0.43 % score**) (`R09#16`; corrected from `R02-XCH-DMA`). |
| 23 | spec | **Draft-step phase profile** (`T-119`, `R07-DRAFT-PROF`) | 0 | 0.9 | 0.1 ms off every draft step at optimal depth = +1.37/1.80/2.14/3.29 % metric at p=.60/.75/.85/.95 on baseline T(c) (derived; ~+0.55–1.3 % score if all MTP metrics move alike); without measurement any depth/stop decision is a guess (`R07#13`, `R07#14`, `R07#18`). |
| 24 | spec/qual | **Draft token-id histogram** (`T-116` sizing) | 0 | 0.8 | Needed to size rare-token rows (#19) and vocab reduction (#13); not measured (`R05` open question). |
| 25 | infra | **Fix `hg9 kstats` llvm-readelf path** (`T-131`, `R11-1`) | 0 | 1.0 | `forge/profiler.py:96,98,108` calls bare `llvm-readelf`; LLVM 23 exits rc 1 without absolute path, so kstats returns 0 kernels; absolute path returns 266/104/83 kernels (`R11#1`). |
| 26 | infra | **Isolate pp4096 hang of rolled-kernel variant** (`T-132`, `R11-2`) | 0 | 0.85 | `--pragma-unroll-threshold=200` cuts 202 KB code and 438 VGPR spills, bit-exact width 5, but no width gain and ~2 % regression widths 4/8; swapall into g9-lab hung pp4096 >560 s (`R11#9`, `R11#10`). |
| 27 | prefill | **A/B gate-compliant int8 prefill (`G9_GEMM_I8=1`) + ISA audit** (`T-138`, `R14-03`) | 0 | 0.45 | HELIOS CE-10/G-HW-20 forbid rocBLAS/Tensile hot path; `gemm_i8_default` false on gfx900 and `docs/env.md:94` wrong; `G9_GEMM_I8=1` forces emulated-int8 sdot4 GEMM; needs KLD/numerics A/B (`R14#12`; `gemm.hip:1415-1431`). |
| 28 | infra | **MTP prefill upload staging (port c477177)** (`T-112`, `R04-MTP-UP`) | 0.7 claimed; robustness | 0.3 | Fork `mtp_upload` copies 8 MiB/chunk (192 KiB at 24 rows) from pageable `hrow_` under row split; upstream c477177 stages in 32 KiB chunks, 53→0 automatic HSA registrations, but **120.2 tok/s both runs** — no measured throughput gain (`R04#6`, `R03#14`; `qwen35.hip:4272-4287`). |
| 29 | host | **Measure KFD `evicted_ms` / compaction pauses** (`T-113`, `R04-COMPACT`) | 0 | 0.6 | `vm.compaction_proactiveness=20` here; urani-dev reports 0.4–0.6 s stalls every 32.77 s on two MI50s costing 1.1–1.5 % decode; sysctl cannot be set by an agent (`forge/engine.py:22` HOST_KEYS lacks sysctl; `systemd/hg9-root` no verb) (`R04#7`). |
| 30 | host | **Fix Qwen4 fit ledger** (`T-136`, `R14-01`) | 0 | 0.9 | `fit.cpp` uses full (not row-split) config, KV_SLOTS 8192 vs `qsa_slots()`=12288, omits 11.52 GB PLE mmap, host KV (~2.77 GB/card at 196K), checkpoints, page tables (`R14#4`; `fit.cpp:68-97`). |
| 31 | infra | **Startup admission + startup-only host pools** (`T-137`, `R14-02`) | 0 | 0.85 | No BDF/path-width check, no node-0/TTM/KFD/tenant/runpm=0 admission, request-path `hipHostMalloc`/`hipMalloc` (checkpoints, ConvArchive, lazy rsplit/host); `runpm=-1` (`R14#2`, `R14#3`, `R14#9`). |
| 32 | decode | **q8_0 pure-VRAM KV config** (`T-139`, `R14-04`) | 0–0.1 | 0.25 | HELIOS RT-09/G-HW-15: f16 trunk KV 20,480 B/token vs HELIOS int8 10,560; fork q8_0 10,880 B/token halves host KV/VRAM; q8_0 disables f16 GEMM prefill attention path; fit ledger fix first (`R14#6`, `R14#7`; `qwen35.hip:3266`). |
| 33 | quality | **Calibrate A/B noise, live parity smoke, probe 24 widths + 64K host-KV** (`T-133`, `T-134`, `T-135`, `R13-1..3`) | 0 | 0.8–0.9 | Gate observations in §7; these are measurements of the gate itself (`R13#0`, `R13#2`, `R13#7`, `R13#9`). |

### 4.1 Upstream 2.1.3 candidates and seed-ticket corrections

- **Confirmed upstream candidates worth having**: `G9_RS_GDN` (`rs_gdn.inc`, upstream f6160c8,
  code default on) cuts each head's 128 state columns across P=4 blocks → 64 blocks × 512
  threads vs fork's 16 blocks; reports **+2.0 % plain** on the author's card; needs
  `g9_sdot4` replacement for direct sdot4 (`R03#1`). `G9_RS_MTP` part 1 (skip `h` broadcast)
  is in #12; part 2 (`G9_RS_MTP_MOE`) is slower upstream and already covered by fork's
  `G9_RS_MTP` weight cut (`R03#12`). `G9_RS_FFN5` technique is #8 (`R03#0`).
- **`G9_RS_P2P` (DEC-04) is not a bulk-transfer win**: peer access works both ways, but
  16 MiB `hipMemcpyPeer` is 4.54/3.80 GB/s, peer reads 3.06/3.14, peer writes 6.28/5.21; the
  8 KiB decode P1 layout is 5.166 µs (vs 5.216 host) with A=GPU0/B=GPU1, **6.078 µs (+16.5 %)
  reversed**; after CFG-01 rank0=GPU1, upstream's B=rank1/A=rank0 convention is the slower
  orientation; P2 layout timed out at 180 s. Limit P2P to flags/small exchanges if at all
  (`R09#10`, `R14#17`; `rs_p2p.inc:17-18`, `R03#3`).
- **`G9_RS_BAL` (DEC-01)**: upstream made it default off after a flat two-text micro; fork
  spins 2 ms/yield in TsWorker; A/B only with the two host threads pinned to separate physical
  cores (`R03#4`; `tsplit.inc:362-380`, `a1c5286`, `b3aadab`).
- **Upstream `rs_pf`/PF-03** accelerates only `TsComm::join`, which the default Qwen4 row split
  never calls (G9_RS_KO=1, G9_RS_FFN_COL=1); the exchange work is `sum`/`k_ts_suml`/`xch`, and
  those already overlap directions (`R03#6`, `R02#16`, `R09#6`, `R09#7`).
- **Seed corrections**: `DEC-02` targets `k_ffn`, which plain decode does not run → retarget to
  `k_ffm` (`T-105`, `R01#17`). `DEC-06` names `k_attn_split2<6>`; Qwen4 row split has gqa=8
  and runs `k_attn_split<8>`/`k_attn_split_b<8>` (`R01#17`). `DEC-07` kernel count bound is
  ~0.50 ms (332.5 kernels), not ~0.6 (`R01#17`). `DEC-05` mixer spills: plain runs 80
  `k_hcw<1>` at nt=1 + one `k_q4_hcf<3>`, not 81 `k_q4_hcf` (`R06#1`, `R01#17`; cite
  `R06#1` for `k_q4_hcf` 29.1 µs and `R01#17` for `k_hcw<1>`). `QNT-01`'s 12/8-bit mixer plan is
  moot: mixers/attention/GDN projections/shared expert are already Q8_0; 12-bit would be 1.41×
  larger; only sub-8-bit (Q6_K/Q5_K/Q4_K/IQ4_XS) saves bytes (`R08#1`). `PF-04`'s +8 % guess
  is unreachable from FP16 GEMM alone: all HB+HK+HSS dense GEMMs are 311.9 ms of the pp2048
  profile and even 17.66 TF/s everywhere yields at most ~+1.8 % score (`R10#13`). `SPEC-03`
  (NMAX 24→32, width 31) loses 17–21 % at p=.95, loses 2.35–6.91 % at p=.98 vs width 19, and
  only wins near p=.99/1.0 (+2.96 % at p=.99 for T32=47.38) while changing buffers/graphs/fit
  (`R07#11`). `CFG-09/10` scalar pmin changes are mixed/no-gain (`R07#7`). `CFG-11`
  (`G9_SPEC_VOCAB=65536`) is a no-op under the 12-07 head (`R07#4`). `CFG-02/03` (`G9_RS_DMA`)
  are no-ops on the default server (`R09#7`). `CFG-04` (`G9_TS_G=128`) is an exact no-op and
  `CFG-05` (`512`) slightly slower; `T-107` (`G9_TS_LONG=64`) is slower (0.422 vs 0.387 ms)
  (`R09#8`, `R09#9`). `R13#13` shows the 0.8 GiB/card VRAM limit is not gated.

## 5. What is ruled out, and why

**MI-Scream kernels and host tricks** (`R06`):
- No MI-Scream kernel is evidenced faster for the same job on gfx900. Its README DP4A premise
  is false: HIP does not define `__CUDA_ARCH__`, so `p100_compat.h:23-56` computes scalar
  `fnx_dp4a_c`; `dense.cuh:49-52` masks are inert; docs/gfx900-profiling.md:467 itself says
  gfx900 has no dot4 (`R06#0`; correction: README:68 and profiling:273 are wrong, and no
  engine comment claims gfx900 DP4A).
- `k_hc` 38.7 µs at T=1 / 66.4 µs at T=3 (exact ssp; 61.8 float ssp; serial exact FP64 chain
  127.6 µs and 79.65 vs 90.83 tok/s decode) is slower than fork `k_q4_hcf` 29.1 µs/call
  (`R06#1`, `R06#2`; `hc_bench`, `README.md:53-62`).
- `k_q8s` averages 47.8 µs/dispatch (702.8 ms/14,692 calls) vs fork `mv9` single-read
  fp32-MAC kernel (0 spills, 3.6–19.2 KB; 49/55/83 µs for 6144×2048 at 5/8/16 columns, 24/30/51
  for 2048×2048, 51/60/94 for 5 attention matrices, 1141 µs for 16-col Q6_K LM head) (`R06#3`).
- Expert-row path 39.7 µs/dispatch with 106 B half-block Q6_K repack vs fork fused 64-block
  `k_ffn`/`k_ffm` (Q6_K 210 B block; corrected `k_ffm` 3/4/5-column cost ~112/128/147 µs/layer)
  (`R06#4`). `k_gdn_core` 4-block split is the design fork measured 1.3 % slower (`5c1b0aa`)
  and dropped (`R06#5`). `k_router_route` 34.8 µs vs fork fused router (`R06#6`). `k_ring`
  23.54 µs/dispatch vs fork `k_ts_sum` 5.216 µs measured (`R06#7`; note corrected exchange
  count: 40 effective sums/token, not 80; see §6).
- Host tricks already present or inapplicable: kernel cmdline iommu/aspm flags are **not
  required** (GUIDE says "matters", 1.25→3.4 GB/s on its box; this rig has none, IOMMU DMA-FQ,
  aspm default, and already 6.90/7.08 H2D/D2H on x8 and 13.51/14.13 on x16; `R06#8`). Fork
  already sets core=0/memlock, `GPU_FORCE_BLIT_COPY_SIZE=64`, `HSA_USERPTR_FOR_PAGED_MEM=0`,
  2 ms TsWorker spin, both cards NUMA 0. `FNX_POOL_SPIN_MS=100`, NUMA ring/experts, P100_DMA
  (hangs gfx900), `GPU_MAX_HW_QUEUES=16` (HSA out of resources on its stack; this 7.14 stack
  accepts 16 but no gain) are neutral or dead (`R06#9`; correction: clean-exit rocprof fixes
  finalization only, the prompt-path ring deadlock remains). Copy strategy already matches the
  workload; all experts are resident so MI-Scream's staging path has nothing to stage (`R06#10`).

**Upstream 2.1.3 code** (`R03`):
- `G9_PF_MMQ` needs v_dot4/int8 and is `applies_to_gfx900=false`; fork `G9_GEMM_I8` defaults
  false and emulated sdot4 costs ~3 ALU ops/byte (`R03#7`, `R03#18`; `mmq_pf.inc:110-117`,
  `g9_dot.h:5-9`).
- `rs_out`, `rs_fold`, `rs_hc`, `rs_hc_fn`, `rs_ffn3`, `k_ffn2` are default off upstream,
  slower or text-differing, conflict with fork's G9_RS_KO/G9_RS_FFN_COL/G9_HCF_XF/`k_hcw`, or
  are superseded. Fork's `G9_HCF_XF` already loads activations before weights and up weights
  after barrier arrival (`1fdca6f`: 14.4→10.0 µs, no-draft 91.6/91.7→95.7/95.9 tok/s), and `k_hcw` +
  `k_hcfn` + `k_hcx` cover widths (`R03#8`, `R03#9`, `R03#10`, `R03#11`; correction: upstream
  up weights stream during the barrier, not after; `bc08083` gains 3.9–9.3 %, not 4–8 %).
- Upstream `16a801c` verification-row batching needs one card, 3–4 slots, q8_0 device KV and
  MTP budget; release is single-slot row split (`R03#13`, `R04#15` correction: MTP_BUDGET is
  one-card only, off on any two-card split). Other 2.1.3 server commits are layer-split,
  multi-slot, API/robustness (`R03#17`).
- `9fbe10f` PagePins/G9_PLE_LOCK and `c477177` upload staging are stall/robustness fixes, not
  measured throughput gains (`R03#14`, `R03#15`). `2886c23` is already fork `49eea37` (same
  +7/−2 diff in `qwen4_host.inc`, commit date/metadata differ; `R03#16`). Upstream code defaults
  disagree with its `docs/env.md` for many switches (`R03#18`).

**Runtime/host environment knobs** (`R12`):
- `HSA_ENABLE_INTERRUPT=0` (CFG-07): engine pass times unchanged (8.97/12.88/15.16/19.15/23.46
  vs 8.97/12.87/15.17/19.18/23.51 ms), only −2.3 µs microbench graph sync (`R12#6`). No new
  config_patch ticket is proposed.
- `HIP_FORCE_DEV_KERNARG=1` (CFG-08): reported no-op on gfx900 (`R12#5`, not in the 239-claim
  verification batch; CLR pre-gfx908 keeps host kernel args and logs `dev kernel arg wa = 0`);
  drop CFG-08.
- `ROC_SYSTEM_SCOPE_SIGNAL=0`: −2.8 µs microbench but hangs `g9-vbench` startup >120 s — do not
  use (`R12#11`). `AMD_OPT_FLUSH=0`: launch/sync slightly slower, 22/100-node graph +43/+70 %
  slower, though some 32–256 KB copies ~1 µs faster; reject (`R12#12`).
- `HSA_ENABLE_SDMA=0`: loses ~25 % large-copy bandwidth (1 MiB H2D 158→209 µs; 16 MiB 5.695
  GB/s when enabled; correction to scout's 5.0) (`R12#14`). `AMD_DIRECT_DISPATCH` already on
  (`R12#7`). `HIP_HOST_COHERENT` is a no-op for engine allocations (flags 0 already set
  `CL_MEM_SVM_ATOMICS`; correction to scope clause) (`R12#13`). `GPU_MAX_HW_QUEUES`
  1/2/8/16, `ROC_AQL_QUEUE_SIZE` 256/1024, `GPU_NUM_COMPUTE_RINGS`, `GPU_CP_DMA_COPY_SIZE`,
  `ROC_CPU_WAIT_FOR_SIGNAL=1` (D2D slower), `ROC_USE_FGS_KERNARG`, `HSA_ENABLE_SDMA_HDP_FLUSH=0`,
  `HSA_SDMA_WAIT_IDLE`, `HSA_FORCE_SDMA_SIZE`, `HSA_ENABLE_SDMA_COPY_SIZE_OVERRIDE`,
  `HSA_ENABLE_SDMA_RECOMMENDED_ENG`, `HSA_ENABLE_SDMA_GANG`, `HSA_ENABLE_PEER_SDMA`,
  `HSA_XNACK`, `HSA_ENABLE_MWAITX` are neutral/inapplicable (`R12#8`, `R12#9`, `R12#10`,
  `R12#16`, `R12#17`, `R12#21`).
- Thread placement/affinity: bench runs under taskset node 0 (0-11,24-35); physical-only,
  two-core, SMT-pair and node-1 vbench all within ±1 %; ROCR runtime threads override affinity
  to 0-47 by default, setting `HSA_OVERRIDE_CPU_AFFINITY_DEBUG=0` confines them but vbench
  unchanged (`R12#18`, `R12#19`). `GPU_FORCE_BLIT_COPY_SIZE=64` is already set by engine;
  thresholds 0/1/16 all within noise on vbench, blit best for tiny in-stream copies and 8–32 KB
  (`R12#4`, `R12#15`). Kernel argument size affects only host enqueue (+0.5 µs for 320 B), not
  graph replay (`R12#22`). Total runtime wait/copy/launch overhead is ~0.18–0.38 % of score
  (corrected from 0.1–0.3 %: topk_rows does 4 launches + 4 copies + 2 syncs across both ranks)
  (`R12#23`).
- No 2 ms SDMA stall reproduced on 7.14 (in-stream 8–64 KB copies 4.9–15.2 µs) (`R12#4`).
  `HSA_USERPTR_FOR_PAGED_MEM=0` is already set by engine when pinned room ≥1536 MiB or unknown
  (`src/core/device.h:33-37`).

**Compiler/codegen** (`R11`):
- Native clang 23 already removes old clang-17 spills in
  `k_attn_split2<6,false,1,3/2>` (0 spills, 22.5/15.6 KB) and `k_qsa_score_b<4>` (0 spills,
  7.0 KB), though `k_q4_hcdown_p<1,2>` code is larger (23,068 vs 14,552 B) (`R11#2`).
- Global `--pragma-unroll-threshold=200` cuts code/spills and is bit-exact width 5, but gives
  no width gain and ~2 % regression at widths 4/8; swapping all rolled kernels into g9-lab hung
  pp4096 >560 s (`R11#9`, `R11#10`). `--amdgpu-kernarg-preload=false`,
  `--amdgpu-enable-pre-ra-optimizations=false`, `--misched=gcn-max-occupancy`,
  `--amdgpu-loop-prefetch`, `-O2` are byte/effect no-ops on hot kernels (correction: object
  files are not byte-identical, `.text` and kernel code are identical; `-O2` code delta
  −5,412 B, not ~2 KB) (`R11#11`). Relaxed occupancy, disabled unclustered reschedule,
  disable-post-ra, enable-misched=false are neutral or worse on hot kernels (correction: code
  changes are hundreds of bytes, not ~1 KB) (`R11#12`). `waves_per_eu` 2 changes little;
  6 forces 40 VGPR cap and 218 spills; current `mv9_wpe` values are tuned (`R11#13`).
- `hg9 kstats` returns 0 kernels on native 7.14 until R11-1 (`T-131`) is fixed; baseline
  build took 27 min dominated by mv.hip (~26 min), and ccache is now installed at
  `run/ccache-tool/ccache` (correction: "no ccache" is stale; `mv.hip` -O1 took 20m50s,
  qwen35 78 s, gemm 22.6 s) (`R11#1`, `R11#16`). No second HIP compiler exists; the 6.3.4
  container comparison was impossible (`R11#0`).

**Quantization ideas ruled out or deferred**:
- 12-bit/8-bit mixer plan moot (already Q8_0; `R08#1`). Attention Q6_K saves 66 MB (0.083 ms)
  but breaks `attn_mv9`'s 5-matrix single launch (~0.09 ms cost) → no net win without a
  mixed-type kernel (`R08#5`). Shared expert Q6_K saves only 0.038 ms/pass and `q4_moe_rs`
  rejects Q6_K (accepts Q5_K; `R08#9`). Router F32→Q8_0 saves 0.049 ms and risks routes;
  PLE BF16→Q8_0 saves 0.049 ms; indexer Q8_0 saves 0.031 ms and breaks `attn_mv9` BF16 job;
  state FP16 halves 0.158→0.079 ms but violates FP32 recurrence policy/drift (`R08#10`).
  Load-time Q8_0→Q6_K avoids a 36 GB GGUF but is double quantization; prefer a new GGUF from
  BF16+Unsloth imatrix (`R08#13`, `R08#14`).
- Published accuracy is whole-model, not per tensor class; bounds in §6 are contaminated by
  `token_embd` changes and are not clean isolated KLD bounds (`R08#11`, `R08#12`).

**Other news**:
- Fork PR #5 `a304072` (`G9_CKPT_VRAM` fit-only) raises max ctx 250880→580608 but changes no
  metric at ctx 196608 and is not merged; do not ticket alone (`R04#0`, `R04#1`, `R04#2`).
  PR #6 `c923b63` is docs only (stock 945 MHz/1000 mV; 1100 MHz corrupts/dies); no action
  (`R04#3`). Upstream main added only docs commit `0c45b76` (compaction tip, `R04#5`).
  MI-Scream had no new commits; issue #1 is BIOS/power reports (`R04#10`). Other Dec-2026
  gfx900 engines are far slower (5–39 tok/s decode single-card/partial offload) (`R04#11`);
  Vega 20 work is ideas-only (`R04#12`); llama.cpp GCN/Vulkan PRs are for other stacks/GPUs
  (`R04#13`); upstream open PRs #40/#43/#44/#45 are multi-slot/parser/thinking/other-model, no
  single-user score gain (`R04#14`).

## 6. Disagreements, corrections and how they were settled

- **40 vs 80 `k_ts_sum` per decode token** (`R09#2`/`R01#13` vs `R06#7`): `R06#7`'s check says
  row split calls `ts_sum` twice per layer = 80/token. Source `qwen35.hip:2353-2354`
  `ts_sum` returns immediately when `rs_` is true; the 40 real `k_ts_sum` calls come from
  `rs_ksum` in `out_gdn`/`out_attn`. Settled: **40 effective exchanges**, 640 KiB each way,
  1,600 flags; the 80 count includes two no-op `ts_sum` calls per layer (`R09#2`, `R01#13`).
- **Prefill exchange ledger**: `R02#7` gives 338 MiB each way standard and 394 with MTP;
  `R09#5` corrects the standard call count to 161 (adds output_hc mixer xch; the scout's 170
  launches was off by one) and measures ~65 ms standard / ~75.2 ms with MTP. Settled: use
  **161 calls/338 MiB/163 launches/168,960 flags/~65 ms** standard and **171 calls/394 MiB/
  185,344 flags/~75.2 ms** with MTP. `R02#8`'s 51.4/59.9 ms are raw link floors, not measured
  kernel times (`R09#5`).
- **`G9_TS_LONG=64` estimate**: `R02-XCH-BLKS` expected +2 % score; `R09#9` measured xch 64
  blocks slower (0.422 vs 0.387 ms) and larger pieces worse (TSL_PC 2048/4096/8192:
  0.396/0.477/`0.509` ms; no 8192@8 row exists). Only `G9_TS_LONG=8` saves ~3.5 ms/chunk
  (~0.2 % score), not 2 %. Settled: **negative at 64; do not ticket as +2 %** (`R09#9`).
- **Copy-engine prefill exchange**: `R02-XCH-DMA` expected 2.5 %; `R09#16` measured two-stream
  copy at 2 MiB each way only 12.7 % faster (0.338/0.210 vs 0.387 ms) → max ~7.8 ms/chunk
  (~+0.43 % score). Settled: **cap at ~0.4 %** (`R09#16`).
- **`G9_RS_DMA` CFG-02/03**: `R14#17` said valid, but its own check and `R09#7` show
  `G9_RS_DMA` is read only in `TsComm::join`, which the default Qwen4 row split never calls.
  Settled: **no-ops on default server; drop CFG-02/03** (`R09#7`, `R14#17`).
- **MTP upload staging**: `R04-MTP-UP` expects +0.7 % from porting c477177; `R03#14` reports
  commit measured 120.2 tok/s in both runs, a stall/robustness fix; `R04#6` pageable copy gap
  is real (8 MiB/chunk from pageable `hrow_`), and `R05#5` shows `mtp_upload` takes the direct
  pageable branch under row split (not pinned). Settled: **robustness lever, no measured
  throughput gain** (`R03#14`, `R04#6`, `R05#5`).
- **Graph-off arithmetic**: plain weight is 0.20 (the 0.60 is the sum of decode weights, not a
  multiplier), so 1.4 % plain gain = `1.014^0.20 - 1` ≈ **0.28 % score** (derived; commit
  `143172f`, `R12#23`; HELIOS graphs-off rule in `sources/helios/architecture-spec.md:715-719,772`).
- **`R10#13` wall denominator**: it used 2048 tokens / 1403.7 tok/s = 1,459 ms; the bench
  prompt has 2,167 tokens (`results/baseline.json` detail), wall 1,544 ms. Absolute measured
  ms/card/run (e.g. k_gemm_hk 54.4 ms, dense FP16 311.9 ms) stand; percentage shares are
  ~5.5 % lower.
- **`R07` cost table**: R07's T(c) (8.94/10.32/12.30/14.37/18.20/22.28/27.67/32.3/38.1 ms) and
  t_draft 0.98 ms are from another 250 W/x16 machine (`R07#0`, `R07#18`), with T(4)
  interpolated and used at 75 %/60 % optima (not 85 %). Recomputing with this rig's baseline
  widths (9.04/11.13/12.86/15.19/19.29/23.71) + t_draft 0.98 gives fixed-depth optima
  **d=2/3/4/11** (3/4/5/12 cols) at p=.60/.75/.85/.95 with rates 132.3/161.2/194.1/266.5 tok/s
  (derived; T(4)=14.025 interpolated; t_draft still unmeasured here). At p=.98 the cap
  Dmax=6 loses 12.3 % vs d=12. Lookup-width estimates likewise depend on T(c) beyond width 12;
  R07's headline lookup results are pattern-level (w*=3/4/8/12; w=23 only near p≥.98; w=31
  wins only near p≥.99) (`R07#1`, `R07#5`, `R07#10`, `R07#11`, `R07#18`).
- **Speculation wait count**: `R05#4` corrected: engine waits up to 7 logical `topk_rows`
  rounds/cycle, and on row split each calls `hipStreamSynchronize` on both ranks = up to 14
  actual sync calls. `R05#1` clarifies ninfer-all has two event waits per round, not literally
  one synchronize. `R05#7` corrected: the MTP host-KV ring race does not hold (`QSA_LAG=24`;
  flush copies rows ending ≤`n_past-25`, follow writes rows ≥`n_past-23`, disjoint).
- **Other key overstated corrections**: `R12#1` launch+eventSync range 8.2–11.0 µs (not 8.2
  only); `R12#4` tiny D2H 4B/32B/256B/4KiB deltas 4.345/2.544/2.544/3.012 µs, blit0 32/256B
  4.62/4.45 µs; `R11#11` no-op flags have identical `.text` and 0/266 changed kernels but not
  byte-identical objects; `R11#16` ccache now installed; `R09#9` no pc8192@8 row;
  `R09#10` peer write 6.28 GB/s exceeds host writes (5.11/6.24), only peer copies/reads are
  below; `R09#13` decode `ts_h` n is up to 7 normally (or up to NMAX=24 in lookup), not 1..5,
  and rank1 can hold stale buffers so the broadcast copies data; `R09#15` flags are not halved
  without merging pieces and int8 partial-sum saving ~15.5 ms/chunk at 0.387 ms/2 MiB;
  `R08#6` LM head headers include Q8_0 in some UD quants (never below Q6_K), and lm9 handles
  1..16 in one pass; `R08#8` `k_hcw`/`k_hcx` use `hcw_dot` packed-16, `q6k_blk_r` uses
  `g9_sdot4`; `R08#9` shared expert tensors are mirrored full on both cards and `q4_moe`
  templates already accept Q5_K (only Q6_K rejected); `R08#12` KLD bounds are contaminated by
  `token_embd` changes (token_embd Q5_K vs Q6_K/Q5_K/IQ4_NL), and quant KLD limits live in
  `forge/config.py` (QUANT_KLD_STEP/TOTAL .004/.010), not `config.env`; `R08#13` 41
  `ffn_gate_inp_shexp` tensors are [2048,1] BF16 vs [2048] UD; `R08#15` prefill output head
  uses `mv` not `mvm`; `R08#18` VRAM savings sum to 196.3 MB/card, 82.9 MB/card is only all
  four mixer matrices; `R07#9/#10/#11` width-23 losses 8.4–57.9 %, p=.98/99 best w=19/20 (not
  23), rlong p~.986, w31 loses 2.35–6.91 % at p=.98; `R06#4` k_ffm 3/4/5-col cost is
  ~112/128/147 µs/layer, not 122.6/151.5/157.8; `R06#6` router A/B is MI50-labelled, not MI25;
  `R06#12` bc08083 gains 3.9–9.3 %; `R05#6` ninfer-all target tokens come from a separate
  argmax launch in greedy path, and coupled-draw doc is `docs/drafting.md:94-100`;
  `R04#15` MTP_BUDGET is one-card only; `R03#11` upstream up weights stream during the
  barrier; `R03#16` upstream/fork commits share the +7/−2 diff but metadata differs; `R02#12`
  flags/token are not halved when chunk size doubles and whole-R launches go 4→2, not uniformly
  halved; `R02#14` flush is unconditional but D2H gated at 2072, `qsa_half` formula differs;
  `R01#13` width-5 rank traffic 6,846,720 B; `R01#14` TsWorker is GPU 0 after CFG-01; `R01#16`
  current config 1,0 and kvh flush adds D2H at 2072 while prep/fill wait for overflow;
  `R13#1` early-cut thresholds −1.19 %/−5.82 % (lines 206/212); `R13#7` 10 of 24 widths
  checked, 48–70 columns/width (615 total), not 48; `R13#8` soak does send sampled temp 0.7
  chats (length only), so sampled generation is exercised; `R13#9` long prompt ~30–33K tokens
  (not ~24K), still below 49,152 overflow; `R13#12` 3 % exception is line 219, release
  max_rounds=1 gives 1–2 pairs; `R13#14` 0/2,732 is g9-gen --check-n, and the three cold runs
  had different prompts (`[run idx]`), so no same-prompt nondeterminism is proven.

## 7. Gates and quality: what the controller measures and what it does not

The controller is described here as it is; recommendations are collected at the end of this
section.

- **A/B power and noise** (`R13#0`, `R13#1`; `forge/bench.py:188-225`): up to 2 rounds = 4 pairs
  (often 2), accepts `mean ≥ log(1.005)` and `mean > SE`, with a round-0 cut after `a1,b1` if
  score < −1.19 % or any metric < −5.82 %, and a round-0 `mean < 0` break before round 1.
  Monte Carlo of the exact branching at pair-level log-score sigma 0.5/1.0/1.5 % gives false
  accept at true 0 % = 2.9/17.1/23.4 %, accept at true +0.5 % = 49.8/47.4/42.0 %, at +1 % =
  97.5/77.3/61.6 %. A slow B1 or a negative round-0 mean can reject a good ticket.
- **Same-text check** is narrower than it looks: only `rep==0` texts on 5 short prompts, and
  `ab` compares only `a1`/`b1`, discarding `b2`/`a2` and later rounds (`R13#2`;
  `forge/bench.py:166-167,205-224`). **Timing trust**: A/B uses server-reported
  `prompt_n/prompt_ms/predicted_n/predicted_ms`, not client `wall_s` (`R13` summary).
- **Exact config-only tickets** marked `exact=true` skip code review, width gate and KLD; A/B
  and 5 short texts are the only checks (`R13#3`; `forge/engine.py:191-193,275-276`,
  `forge/campaign.py:569-570,609-610`). **Exact KLD** compares three printed rounded numbers
  (`%.6f`, `%.3f %%`, `%.4f`; `judge_kld` abs diff <1e-9), so it tests print equality, not
  bit-exactness (`R13#5`). **Width gate** checks 10 of 24 widths
  (`1,2,3,4,5,6,8,12,16,24`) at 64+48=112-token context; actual columns per width are 48–70
  (615 total), and if `baseline_widths[0]` is false later failures are ignored (currently
  baseline true) (`R13#7`; `forge/bench.py:21`, `check-widths.log`).
- **KLD bench** (`g9-kld`) uses 512-token contexts, 12 chunks, scores 3,060 positions, MTP off,
  QSA and host KV off; non-exact judgement uses mean step/total and top-1 drop only, ignoring
  printed PPL/median/p99/max, and does not check exit code (baseline itself prints KLD GATE
  FAIL/exit 2 because 0.0275 > 0.01) (`R13#4`, `R13#6`; `g9-kld.cpp:33-52,132-134`,
  `forge/bench.py:254-283`). KLD is slice-dependent: commit `0cb5ad4` reports 16-chunk
  prefill 0.018312 vs 64-chunk 0.017222 (delta 0.00109 = 36 % of the 0.003 step budget); this
  rig's fixed-12-chunk baseline is 0.02753 decode / 0.03089 prefill — never compare across
  chunk counts (`R13#15`; `bench/README.md:686,715-716`).
- **Coverage blind spots**: no per-ticket gate exercises MTP depth > short, QSA past 2,051
  tokens (note pp2048's last equal chunk with `pbase1445,nt722` *does* enter `q4_attn` and
  runs `k_qs_e2/k_qs_v2` because prompt_n=2167>2051 — see `results/baseline.json` detail and
  `qwen4_qsa.inc:827-830`), host-KV misses past 49,152
  tokens (long prompt is ~30–33K tokens, needle at 1/3), streaming, `/v1/messages`, Ollama,
  live tools/grammar, sampled penalties, or multi-slot (no `--slots`, default 1) (`R13#4`,
  `R13#9`; `g9-api-test` is CPU-only, `forge/bench.py:230-233`). Release soak is sequential
  single-slot, sends sampled temp 0.7 chats but only checks length ≥20 (`R13#8`;
  `forge/release.py:87-102`). Long prompt runs only for accuracy tickets, every 6 accept
  audits, and release (`R13#9`).
- **GSM8K**: 200 items, 2.0 pp limit = 4 lost items; 24 lost + 20 won would pass because
  lost/won are unused; parser takes first number after last `Answer:` or first number of reply,
  ignores `finish_reason` (`R13#10`; `forge/bench.py:290-319`). It runs for quant tickets, redo
  accuracy tickets, every 6 accept audits and release.
- **Policy mismatch**: directive/config say accept +0.5 % with no metric down >1 %, while
  `spec.md:67` and `bench.py:219` allow a 3 % metric drop when score gains ≥5 % (line 219);
  release `full_gate` runs max_rounds=1 and checks only `score > -0.5 %`, no per-metric floor
  and ignores `r['accept']`, so a 0.4 % slower release or cumulative metric drift passes the
  AB part (`R13#12`; `forge/bench.py:219`, `forge/release.py:127-129`). The 0.8 GiB/card VRAM
  limit is not gated anywhere in `forge/*.py` (`R13#13`).
- **Cache warmness**: `measure()` repeats code/prose/edit 3× against the same server, so reps
  1–2 reuse prompt prefix/checkpoints; the metric is warm-cache decode and median over 6/6/3
  rates can hide one prompt regression (`R13#16`; `forge/bench.py:157-167`).
- **Recommendations** (owner limits unchanged): do not reject in round 0 / require 4 pairs (or
  more pp8192 reps); cross-check server timings with `wall_s`; check all 24 widths; whitelist
  bit-preserving config switches or run KLD/widths for numeric config changes; judge
  median/p99/max KLD and PPL and check `g9-kld` exit code; bound paired GSM8K losses with a
  fixed parser; enforce per-metric floors and the 0.8 GiB/card VRAM limit; add a >49,152-token
  host-KV overflow prompt; add a cheap live stream/tool/sampled/2-slot smoke; measure actual
  A/B sigma from the three baseline runs now that `results/baseline.json` exists.

## 8. HELIOS obligations still binding

HELIOS's clean-room projections (82/112 tok/s, Phase 1/2 LOC/schedule) are not targets after
D-01; its measured host facts, safety rules and applicable hard gates are (`R14#0`).

- **Already satisfied**: `g9_dot.h` emulates sdot4/fdot2 with allowed gfx900 ops
  (`__mul24/sbfe/sad_u8/perm`; `R14#11`); GDN `forward_n` + `commit_col`/`k_gdn_commit` is a
  true ReplaySSM (state untouched during verify, accepted prefix replayed with same math/lane
  order; baseline widths 1..24 have 0 columns differ; saves 9,248 floats/token/layer/card =
  1.058 MiB/token/card saved state, 2.56× HELIOS's R6 figure) (`R14#14`); PLE table is canonical
  IQ4_NL 10.73 GiB (16 rows/token × 72 B = 1,152 B/token) (`R14#8`); Qwen4 MTP width 6, MTP KV
  2,048 B/position (`R14#13`); device-only full-fit (S_host=0, experts split across two cards)
  (`R14#5`); tensor types are Q4_K/Q5_K/Q6_K/Q8_0/IQ4_NL/BF16/F32/F16 (blk.1
  `ple_conv1d.weight` is F16 [4,8192] 65,536 B) (`R14#15`).
- **Open compliance gaps**: no BDF/path-width binding (binds by HIP ordinal; no
  `current_link_width`/`numa_node`/`runpm` checks) (`R14#2`); no admission for node-0 cap
  51.7746 GiB / TTM 60.75 GiB/card / KFD incl. other tenants / page tables, and `runpm=-1`
  while HELIOS requires `runpm=0` (`R14#3`); `fit.cpp` miscomputes row-split KV/state and
  KV_SLOTS 8192 vs 12288 and omits PLE/host KV/checkpoints/page tables (`R14#4`); release
  `G9_KV_HOST=1` keeps active f16 KV in pinned host RAM (20,480 B/token trunk vs HELIOS int8
  10,560; ~2.77 GB/card at 196K) (`R14#6`, `R14#7`); PLE is an unpinned host mmap in page
  cache (warm 0.0158 ms/token, cold author 5.4 ms/token) (`R14#8`); request-path
  `hipHostMalloc`/`hipMalloc` in CheckpointStore/ConvArchive/lazy rsplit/host paths, and
  checkpoints omit MTP KV/DFlash2 state (`R14#9`); rocBLAS/Tensile is the default prefill path
  and `docs/env.md:94` is wrong (`R14#12`); no per-HSACO ISA manifest/forbidden-opcode audit
  (`R14#11`); unbounded `--slots`, no DFlash2 concurrency admission, n-gram lookup MIN=6/anchor=2
  vs HELIOS copy min 12 and long lookup up to 23 drafts vs HELIOS multi-request ≤15; SpecCtl
  disabled under head file and DraftStop tuned on another card (`R14#13`).
- **Power/soak/CPU**: caps are 150 W (max 260), fork published 250 W/477 W numbers do not
  transfer (`R14#16`); controller taskset is node0 logical 24 CPUs (0-11,24-35); HELIOS measured
  CPU quant-dot 47.8–53.9 GB/s at 12 physical threads and 31–32 GB/s at 24 SMT, so avoid adding
  24-thread CPU-heavy host paths (`R14#18`); HELIOS asks for ≥1 h dual-GPU+dual-CPU soak before
  release and a graphs-off Phase 1/2 default, while this fork defaults graphs on (2–3 ms
  capture; graph gains 1.4 % plain ≈ 0.28 % score, and turning graphs off would breach the
  1 % per-metric A/B limit) — an owner decision, not an agent change (`R12#23`, `R14` open
  questions; `sources/helios/architecture-spec.md:715-719,772`, `G-HW-12:1322`,
  `G-ENG-19:1377`).

## 9. Open questions a measurement can answer

1. **Draft-step phase split on this rig** (`T-119`): what part of the 0.98 ms draft step
   (reported, other MI25) is body / draft head / top-k / host? 0.1 ms off every draft step is
   worth ~+0.55–1.3 % score at p=.60–.95 (derived, §4); G9_MTP_PROF exists for g9-gen but not
   g9-server (`R07#16`, `R07#18`, `R05` open questions).
2. **Acceptance/lead distributions** per code/prose/edit prompt on the release config, and
   whether acceptance decays with draft depth; needed before changing depth/stop/lookup widths
   (`R07` open questions; `R07#5`, `R07#6`).
3. **KFD `evicted_ms` / compaction pauses** during a release-config run (`T-113`): if present,
   do they distort A/B at 0.5 % and does the c477177 staging fix remove them? (`R04#6`,
   `R04#7`, `R04-COMPACT`).
4. **Measured A/B sigma** from the three baseline runs and gate logs (`T-133`): baseline is now
   stable (`texts_stable=true`, `kld_stable=true`), so the scout's Monte Carlo assumptions can
   be replaced with this rig's numbers (`R13#0`, `R13#1`; `results/BASELINE.md`).
5. **Dense-path KLD ladder** from BF16 + Unsloth imatrix (`T-124`): isolated KLD of
   `attn_qkv_gate` Q6_K, `ssm_out` Q6_K, HC up Q6_K, LM head Q5_K/Q4_K, and whether any
   double-quantized load-time conversion is acceptable (`R08#4`, `R08#12`, `R08#13`,
   `R08#14`).
6. **Does `k_hcw` up-half serialize issue-bound or overlap latency-bound?** Profile first;
   then 64-block/2-lane or 32-row repack with exact/KLD check (`R06-1`, `R01-T4`).
7. **rocBLAS solution-index headroom** for the 5 dense/attention shapes on the installed old
   gfx900 Tensile library: does `rocblas_gemm_ex_get_solutions`/`solution_index` work and are
   faster solutions available? (`T-129`, `R10#3`, `R10-02`).
8. **KV-only MTP catch-up exactness**: is `layer_moe` at nt=1 bit-identical to column n−1 of
   the nt=n kernel on row split? Verify with `hg9 exact` before cutting prompt/non-last cells
   (`R05` open questions; `T-108`/`T-114`).
9. **MTP ring + side-stream follow**: does `G9_KV_HOST=1` tolerate follow writes past the
   accepted frontier, or must indexer pooling be count-aware? (`R05` open questions; note
   `R05#7` corrected that the current flush range is disjoint from follow rows; the hazard is
   moving flush off the main stream).
10. **Token-id ≥65,536 frequency** in bench code/edit outputs: sizes the rare-token mention
    table (`T-116`, `R05#3`, `R05-03`), and whether `G9_MTP_VOCAB=32768` (`T-120`) keeps
    acceptance within ~0.82 pp.
11. **Why `k_ts_xch<true,true>` measures 2.39 ms/call on one agent vs 0.416 ms on the other**
    in the prefill profile while the microbench is 0.387 ms: instrument peer wait/skew or
    switch graph/server profiling (`results/profile/PROFILE.md`; `R09#9`, `R09#16`).
12. **`q8_0` pure-VRAM KV**: does `G9_KV=q8_0` + `G9_KV_HOST=0` fit ctx 196608 in 15.984 GiB
    once `fit.cpp` uses `rs_config` (estimate ~15.2–15.6 GiB), and does disabling the f16 GEMM
    attention path cost more than the host-KV/VRAM saving? (`T-139`, `R14#6`, `R14#7`).
13. **`G9_GEMM_I8=1` prefill**: what is its A/B/KLD on gfx900, and can a per-HSACO ISA manifest
    be produced for all production/Tensile objects? (`T-138`, `R14#11`, `R14#12`).
14. **pp4096 hang culprit** among the rolled kernels (`T-132`): per-family swaps needed before
    any rolling ticket for QSA kernels (`R11#10`, `R11-2`).
15. **Long-context / host-KV overflow and all-24-width check on trunk** (`T-135`): trunk may
    already fail one width (>12) or a >49,152-token host-KV miss; long prompt is ~30–33K
    tokens and gate checks 10 of 24 widths (`R13#7`, `R13#9`).
16. **Live-server parity smoke cost** (`T-134`): streaming, `/v1/messages`, Ollama, tools,
    sampled penalties and 2-slot concurrency are untested by forge; time a minimal subset
    (`R13#8`, `R13#2`).
17. **Staging and host memory**: does porting c477177 remove HSA stalls/compaction pauses on
    this rig, and do PLE 11.52 GB + host KV + pinned checkpoints + page tables fit node-0's
    dynamic cap? (`R04#6`, `R14#3`, `R14#8`, `R14#7`).
18. **CFG-01 mechanism**: why did swapping home rank to x16 give +1.084 % when PCIe bytes are
    symmetric? Caused by host/GPU scheduling/variance? Needed only to predict future config
    gains; it does not change current trunk (`R09#11`).

## 10. Provenance

- Scout reports: `research/R01.json` .. `research/R14.json` (each finding here is `Rxx#n`).
  Verification: `research/verification.json` (239 entries; 165 confirmed, 57 overstated, 17
  wrong, 8 findings marked `applies_to_gfx900=false` and not checked: `R03#7`, `R03#13`,
  `R03#17`, `R04#8`, `R04#12`, `R04#13`, `R12#5`, `R12#21`).
- Scout tickets entered the backlog as `T-101` .. `T-139`; seed tickets keep their ids
  (`DEC-*`, `PF-*`, `QNT-*`, `SPEC-*`, `CFG-*`). The levers table gives the mapping where a
  seed ticket is superseded or corrected.
- This rig's measured files used: `results/BASELINE.md`, `results/baseline.json`,
  `results/ceilings.json`, `results/host.json`, `results/profile/PROFILE.md`,
  `results/profile/profile.json`, `results/tickets/CFG-01.json`, `results/LEDGER.md`,
  `run/state/campaign.json`.
