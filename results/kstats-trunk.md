# Trunk kernel table: `qwen35.hip`, `gemm.hip`, `mv_gfx900.hip` (T-157)

Measured 2026-12-20 11:36-11:38 UTC on trunk `fb5aa18e6e6f841242c2d4e45f811b839143a35c` (worktree `run/wt/T-157`, `git rev-parse HEAD` in `results/kstats-trunk/summary.json`). CPU-only device compiles through `hg9 cpu`; no GPU lease, no GPU tracing, no `forge/` or engine edit.

## Read this first: "0 kernels" is a tool failure, not an empty module

`hg9 kstats` silently prints `0 kernels, 0 listed (vgpr / vgpr spills / scratch bytes / LDS / code bytes)` on this rig.
`forge/profiler.py:96-108` calls bare `llvm-readelf` in subprocess. Native LLVM 23 (`AMD LLVM version 23.0.0git`) rejects an
argv[0] with no slash: `llvm-readelf --version` exits 1 with `could not find path component of main program: 'llvm-readelf'`
(`results/kstats-trunk/readelf_path_check.txt`). `kstats()` reads only readelf's stdout and ignores its rc/stderr, so it returns `{}`
(`default_kstats_qwen35.json`, `default_kstats_gemm.json`, `default_kstats_mv_gfx900.json` are all `{}`).

**Workaround:** call `forge.profiler.kstats(Path(co), readelf='/home/user/therock-gfx900/lib/python3.12/site-packages/_rocm_sdk_devel/llvm/bin/llvm-readelf')`
from a scratch script (read-only import of `forge`; `forge/` not edited). With the absolute path the same `.co` files give
266 (`qwen35.hip`), 104 (`gemm.hip`) and 83 (`mv_gfx900.hip`) kernels. If an `hg9 kstats` run prints 0 kernels, treat it as this tool
failure; check the readelf path before trusting any `{}` result or cache.

Two pre-existing poisoned caches were found and left untouched (not created by this ticket):
`run/profile/kstats-e02a9b25d433-qwen35.json` and `run/profile/kstats-fb5aa18e6e6f-qwen35.json` are 3-byte `{}`. They should be purged
by the owner/controller, not read as an empty module.

## Expected before measuring and what each outcome would mean

- Expected from the prior R11/review artifacts at `e02a9b2`: 266 / 104 / 83 kernels; `qwen35.hip` 12 kernels > 32 KB and 14 with
  `vspill > 0`; `gemm.hip` 7 > 32 KB and 3 with `vspill > 0`; `mv_gfx900.hip` 0 > 32 KB and 0 with `vspill > 0`.
- Expected `fb5aa18` to have the same device kernel table as `e02a9b2`: `git diff --stat e02a9b2..fb5aa18` changes only
  `src/core/upload.h`, `src/models/qwen3.8-27b/qwen35.h` and host-side `Qwen35::mtp_upload` in `qwen35.hip` (plus its include);
  no `__global__` body or `gemm.hip`/`mv_gfx900.hip` changed.
- If counts were 0: readelf argv[0] tool failure. If counts differed from 266/104/83: source, flags or compiler mismatch. If
  `fb5aa18` vs `e02a9b2` differed: T-112 changed device code after all. **Observed:** all expected counts exact and
  **0 field differences** against all three `e02a9b2` JSONs (`run/scratch/review-kernel/kstats_{qwen35,gemm,mv_gfx900}.json`,
  whose kw worktree HEAD is `e02a9b2`). Two independent compiles/worktrees, spread 0. The `.co` sizes are identical
  (3,869,872 / 1,149,328 / 1,017,400 B); hashes differ between worktrees while every extracted kstats field is equal.

## Kernel counts and code/spill totals

| source | kernels | total code B | max code B | >32 KB | vspill>0 | sspill>0 | any spill | sum vspill | sum sspill | bare kstats |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `src/models/qwen3.8-27b/qwen35.hip` | 266 | 3,298,660 | 140,264 | 12 | 14 | 27 | 38 | 992 | 980 | 0 |
| `src/kernels/gemm.hip` | 104 | 972,260 | 63,704 | 7 | 3 | 3 | 6 | 27 | 71 | 0 |
| `src/kernels/mv_gfx900.hip` | 83 | 924,312 | 27,608 | 0 | 0 | 35 | 35 | 0 | 506 | 0 |
| **total** | **453** | **5,195,232** | **231,576** | **19** | **17** | **65** | **79** | **1019** | **1557** | **0** |

`vspill` and `sspill` are the code-object metadata counts (on gfx900, flat-scratch VGPR spill stores and SGPR spill instructions
into VGPRs, per R11). `scratch` in the tables below is `.private_segment_fixed_size` bytes; `lds` is `.group_segment_fixed_size` bytes.
Kernel names are demangled with `c++filt`, with `g9::` stripped and `(ggml_type)8/12/13/14` shown as `Q8_0/Q4_K/Q5_K/Q6_K`
(`third_party/llama.cpp/ggml/include/ggml.h:227-233`). Full mangled keys are in the raw JSON.

## Exact commands, logs and raw output

1. Configure the worktree (4.5 s; log `run/logs/agent-gpu/1220-113612-977828.log`, scratch `run/scratch/T-157/cmake.log`):

```
hg9 cpu --max 600 -- bash -c 'set -e; R=${ROCM_PATH:-/opt/rocm}; echo "ROCM_PATH=$R"; cmake -S /home/user/helios900/helios-g9/run/wt/T-157 -B /home/user/helios900/helios-g9/run/wt/T-157/build -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_COMPILER=$R/llvm/bin/clang -DCMAKE_CXX_COMPILER=$R/llvm/bin/clang++ -DCMAKE_HIP_COMPILER=$R/llvm/bin/clang++ -DCMAKE_PREFIX_PATH=$R -DGPU_TARGETS=gfx900 > /home/user/helios900/helios-g9/run/scratch/T-157/cmake.log 2>&1; tail -5 /home/user/helios900/helios-g9/run/scratch/T-157/cmake.log'
```

2. Device-compile all three sources and extract metadata (102.8 s compile total, 103 s wall; log
   `run/logs/agent-gpu/1220-113640-982368.log`, script `run/scratch/T-157/measure_kstats.py`, raw copy
   `results/kstats-trunk/measure_kstats.py`):

```
hg9 cpu --max 1500 -- python3 /home/user/helios900/helios-g9/run/scratch/T-157/measure_kstats.py
```

   The script uses the same rule extraction as `forge/cli.py:_co` from
   `run/wt/T-157/build/build.ninja` and runs, for each source, `$ROCM_PATH/llvm/bin/clang++ {DEFINES} {INCLUDES} {FLAGS}
   -x hip --cuda-device-only --no-gpu-bundle-output -o <out.co> <source>` from `run/wt/T-157/build`, then:

```
PYTHONPATH=/home/user/helios900/helios-g9 python3 -c "from pathlib import Path; from forge.profiler import kstats; import json; print(json.dumps(kstats(Path('/home/user/helios900/helios-g9/run/scratch/T-157/qwen35.co'), readelf='/home/user/therock-gfx900/lib/python3.12/site-packages/_rocm_sdk_devel/llvm/bin/llvm-readelf')))"
```

   Exact compile commands (raw copies in `results/kstats-trunk/<name>.co.cmd`):

`src/models/qwen3.8-27b/qwen35.hip` (rc 0, 66.3 s, log `run/scratch/T-157/qwen35.co.log`, raw copy `results/kstats-trunk/qwen35.co.log`):

```
/home/user/therock-gfx900/lib/python3.12/site-packages/_rocm_sdk_devel/llvm/bin/clang++ -DG9_GFX900 -DGGML_USE_CPU -DGGML_USE_HIP -DUSE_PROF_API=1 -D__HIP_PLATFORM_AMD__=1 -D__HIP_ROCclr__=1 -I/home/user/helios900/helios-g9/run/wt/T-157/src/core -I/home/user/helios900/helios-g9/run/wt/T-157/src/kernels -I/home/user/helios900/helios-g9/run/wt/T-157/src/models/qwen3.8-27b -I/home/user/helios900/helios-g9/run/wt/T-157/src/models/qwen4-35b-a3b -I/home/user/helios900/helios-g9/run/wt/T-157/src/models/inkling-2-mini -I/home/user/helios900/helios-g9/run/wt/T-157/src/models/qwen3-embed -I/home/user/helios900/helios-g9/run/wt/T-157/src/text -I/home/user/helios900/helios-g9/run/wt/T-157/third_party/llama.cpp/ggml/include -I/home/user/helios900/helios-g9/run/wt/T-157/third_party/llama.cpp/include -I/home/user/helios900/helios-g9/run/wt/T-157/third_party/llama.cpp/common -I/home/user/helios900/helios-g9/run/wt/T-157/third_party/llama.cpp/ggml/src -I/home/user/helios900/helios-g9/run/wt/T-157/third_party/llama.cpp/ggml/src/ggml-cuda -I/home/user/helios900/helios-g9/run/wt/T-157/third_party/llama.cpp/ggml/src/../include -I/home/user/helios900/helios-g9/run/wt/T-157/third_party/llama.cpp/src/../include -O3 -DNDEBUG -std=gnu++17 --offload-arch=gfx900 -fPIC -O3 -Wno-unused-result -Wno-unused-function -Wno-pass-failed -ffp-contract=off -x hip --cuda-device-only --no-gpu-bundle-output -o /home/user/helios900/helios-g9/run/scratch/T-157/qwen35.co /home/user/helios900/helios-g9/run/wt/T-157/src/models/qwen3.8-27b/qwen35.hip
```

`src/kernels/gemm.hip` (rc 0, 22.1 s, log `run/scratch/T-157/gemm.co.log`, raw copy `results/kstats-trunk/gemm.co.log`):

```
/home/user/therock-gfx900/lib/python3.12/site-packages/_rocm_sdk_devel/llvm/bin/clang++ -DG9_GFX900 -DGGML_USE_CPU -DGGML_USE_HIP -DUSE_PROF_API=1 -D__HIP_PLATFORM_AMD__=1 -D__HIP_ROCclr__=1 -I/home/user/helios900/helios-g9/run/wt/T-157/src/core -I/home/user/helios900/helios-g9/run/wt/T-157/src/kernels -I/home/user/helios900/helios-g9/run/wt/T-157/src/models/qwen3.8-27b -I/home/user/helios900/helios-g9/run/wt/T-157/src/models/qwen4-35b-a3b -I/home/user/helios900/helios-g9/run/wt/T-157/src/models/inkling-2-mini -I/home/user/helios900/helios-g9/run/wt/T-157/src/models/qwen3-embed -I/home/user/helios900/helios-g9/run/wt/T-157/src/text -I/home/user/helios900/helios-g9/run/wt/T-157/third_party/llama.cpp/ggml/include -I/home/user/helios900/helios-g9/run/wt/T-157/third_party/llama.cpp/include -I/home/user/helios900/helios-g9/run/wt/T-157/third_party/llama.cpp/common -I/home/user/helios900/helios-g9/run/wt/T-157/third_party/llama.cpp/ggml/src -I/home/user/helios900/helios-g9/run/wt/T-157/third_party/llama.cpp/ggml/src/ggml-cuda -I/home/user/helios900/helios-g9/run/wt/T-157/third_party/llama.cpp/ggml/src/../include -I/home/user/helios900/helios-g9/run/wt/T-157/third_party/llama.cpp/src/../include -O3 -DNDEBUG -std=gnu++17 --offload-arch=gfx900 -fPIC -O3 -Wno-unused-result -Wno-unused-function -Wno-pass-failed -x hip --cuda-device-only --no-gpu-bundle-output -o /home/user/helios900/helios-g9/run/scratch/T-157/gemm.co /home/user/helios900/helios-g9/run/wt/T-157/src/kernels/gemm.hip
```

`src/kernels/mv_gfx900.hip` (rc 0, 14.4 s, log `run/scratch/T-157/mv_gfx900.co.log`, raw copy `results/kstats-trunk/mv_gfx900.co.log`):

```
/home/user/therock-gfx900/lib/python3.12/site-packages/_rocm_sdk_devel/llvm/bin/clang++ -DG9_GFX900 -DGGML_USE_CPU -DGGML_USE_HIP -DUSE_PROF_API=1 -D__HIP_PLATFORM_AMD__=1 -D__HIP_ROCclr__=1 -I/home/user/helios900/helios-g9/run/wt/T-157/src/core -I/home/user/helios900/helios-g9/run/wt/T-157/src/kernels -I/home/user/helios900/helios-g9/run/wt/T-157/src/models/qwen3.8-27b -I/home/user/helios900/helios-g9/run/wt/T-157/src/models/qwen4-35b-a3b -I/home/user/helios900/helios-g9/run/wt/T-157/src/models/inkling-2-mini -I/home/user/helios900/helios-g9/run/wt/T-157/src/models/qwen3-embed -I/home/user/helios900/helios-g9/run/wt/T-157/src/text -I/home/user/helios900/helios-g9/run/wt/T-157/third_party/llama.cpp/ggml/include -I/home/user/helios900/helios-g9/run/wt/T-157/third_party/llama.cpp/include -I/home/user/helios900/helios-g9/run/wt/T-157/third_party/llama.cpp/common -I/home/user/helios900/helios-g9/run/wt/T-157/third_party/llama.cpp/ggml/src -I/home/user/helios900/helios-g9/run/wt/T-157/third_party/llama.cpp/ggml/src/ggml-cuda -I/home/user/helios900/helios-g9/run/wt/T-157/third_party/llama.cpp/ggml/src/../include -I/home/user/helios900/helios-g9/run/wt/T-157/third_party/llama.cpp/src/../include -O3 -DNDEBUG -std=gnu++17 --offload-arch=gfx900 -fPIC -O3 -Wno-unused-result -Wno-unused-function -Wno-pass-failed -ffp-contract=off -fopenmp -x hip --cuda-device-only --no-gpu-bundle-output -o /home/user/helios900/helios-g9/run/scratch/T-157/mv_gfx900.co /home/user/helios900/helios-g9/run/wt/T-157/src/kernels/mv_gfx900.hip
```

Raw output files copied into the package: `results/kstats-trunk/kstats_{qwen35,gemm,mv_gfx900}.json` (full dicts),
`results/kstats-trunk/raw/{qwen35,gemm,mv_gfx900}.notes.txt` (`llvm-readelf --notes`) and `.syms.txt` (`llvm-readelf -sW`),
`results/kstats-trunk/summary.json` (commands, hashes, counts), `results/kstats-trunk/readelf_path_check.txt`,
`results/kstats-trunk/default_kstats_*.json` (`{}`), and scratch copies under `run/scratch/T-157/`.

## Kernels over 32 KB of code (threshold 32,768 B)

All 19 over 32 KB are in `qwen35.hip` (12) and `gemm.hip` (7); `mv_gfx900.hip` has none (max 27,608 B). Sorted by code bytes.

| source | kernel | code B | vgpr | vspill | sgpr | sspill | scratch B | LDS B |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `qwen35` | `k_q4_gu_g<Q5_K, Q5_K, 8>` | 140,264 | 128 | 0 | 42 | 0 | 0 | 28708 |
| `qwen35` | `k_q4_gu_g<Q4_K, Q5_K, 8>` | 138,708 | 128 | 0 | 42 | 0 | 0 | 28708 |
| `qwen35` | `k_q4_gu_g<Q5_K, Q8_0, 8>` | 91,588 | 128 | 16 | 52 | 0 | 16 | 28708 |
| `qwen35` | `k_q4_gu_g<Q4_K, Q8_0, 8>` | 89,992 | 128 | 16 | 52 | 0 | 16 | 28708 |
| `gemm` | `k_mmq<2, true, false>` | 63,704 | 128 | 7 | 44 | 0 | 32 | 32768 |
| `gemm` | `k_mmq<2, false, false>` | 63,380 | 112 | 0 | 36 | 0 | 0 | 32768 |
| `gemm` | `k_mmq3<true>` | 61,768 | 128 | 5 | 44 | 0 | 24 | 31232 |
| `gemm` | `k_mmq<1, true, false>` | 61,504 | 128 | 15 | 44 | 0 | 64 | 30720 |
| `gemm` | `k_mmq3<false>` | 61,432 | 125 | 0 | 40 | 0 | 0 | 31232 |
| `gemm` | `k_mmq<1, true, true>` | 61,376 | 127 | 0 | 36 | 0 | 0 | 30720 |
| `gemm` | `k_mmq<1, false, false>` | 61,028 | 122 | 0 | 36 | 0 | 0 | 30720 |
| `qwen35` | `k_hc_up_h<12, 8>` | 51,048 | 102 | 0 | 90 | 0 | 0 | 10496 |
| `qwen35` | `k_attn_split2<6, true, 1, 5>` | 45,376 | 256 | 317 | 52 | 0 | 1044 | 43560 |
| `qwen35` | `k_attn_split2<6, false, 1, 5>` | 37,576 | 256 | 81 | 52 | 0 | 256 | 50280 |
| `qwen35` | `rs::k_ffn<Q5_K, Q6_K>` | 35,568 | 127 | 0 | 100 | 39 | 0 | 28256 |
| `qwen35` | `rs::k_ffn<Q4_K, Q6_K>` | 34,600 | 127 | 0 | 100 | 27 | 0 | 28256 |
| `qwen35` | `rs::k_ffn<Q5_K, Q5_K>` | 34,144 | 127 | 0 | 100 | 39 | 0 | 28256 |
| `qwen35` | `rs::k_ffn<Q4_K, Q5_K>` | 33,184 | 127 | 0 | 100 | 27 | 0 | 28256 |
| `qwen35` | `k_attn_split2<6, true, 1, 4>` | 32,852 | 256 | 86 | 48 | 0 | 348 | 34848 |

## Kernels with vspill > 0 (sorted by vspill descending, then code bytes)

All 17 are in `qwen35.hip` (14) and `gemm.hip` (3); `mv_gfx900.hip` has none. Sorted by vspill desc, then code desc.

| source | kernel | vspill | sspill | vgpr | sgpr | scratch B | LDS B | code B |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `qwen35` | `k_attn_split2<6, true, 1, 5>` | 317 | 0 | 256 | 52 | 1044 | 43560 | 45,376 |
| `qwen35` | `k_q4_down<Q6_K, Q8_0>` | 154 | 0 | 84 | 36 | 596 | 9216 | 24,832 |
| `qwen35` | `k_q4_down<Q6_K, Q5_K>` | 147 | 0 | 84 | 36 | 564 | 9216 | 27,012 |
| `qwen35` | `k_q4_hcdown_p<1, 2>` | 138 | 0 | 128 | 36 | 348 | 6688 | 23,068 |
| `qwen35` | `k_attn_split2<6, true, 1, 4>` | 86 | 0 | 256 | 48 | 348 | 34848 | 32,852 |
| `qwen35` | `k_attn_split2<6, false, 1, 5>` | 81 | 0 | 256 | 52 | 256 | 50280 | 37,576 |
| `qwen35` | `k_q4_gu_g<Q5_K, Q8_0, 8>` | 16 | 0 | 128 | 52 | 16 | 28708 | 91,588 |
| `qwen35` | `k_q4_gu_g<Q4_K, Q8_0, 8>` | 16 | 0 | 128 | 52 | 16 | 28708 | 89,992 |
| `qwen35` | `k_attn_split2<6, true, 1, 3>` | 16 | 0 | 256 | 48 | 68 | 26136 | 25,352 |
| `gemm` | `k_mmq<1, true, false>` | 15 | 0 | 128 | 44 | 64 | 30720 | 61,504 |
| `gemm` | `k_mmq<2, true, false>` | 7 | 0 | 128 | 44 | 32 | 32768 | 63,704 |
| `qwen35` | `rs::k_ffm<Q5_K, Q5_K, 3>` | 6 | 77 | 128 | 104 | 24 | 25024 | 30,652 |
| `qwen35` | `k_attn_split2<6, false, 1, 4>` | 6 | 0 | 256 | 48 | 28 | 40224 | 29,152 |
| `gemm` | `k_mmq3<true>` | 5 | 0 | 128 | 44 | 24 | 31232 | 61,768 |
| `qwen35` | `k_attn_splitq_q8<6, 4>` | 5 | 0 | 256 | 96 | 24 | 27936 | 25,084 |
| `qwen35` | `rs::k_ffm<Q4_K, Q5_K, 3>` | 2 | 57 | 128 | 104 | 12 | 25024 | 28,364 |
| `qwen35` | `k_qsa_topk_r<16>` | 2 | 57 | 64 | 104 | 8 | 9352 | 12,828 |

For SGPR-only spills: `qwen35.hip` has 27 kernels with `sspill>0` (980 SGPR spill instructions total; 38 kernels have either
`vspill>0` or `sspill>0`), `gemm.hip` 3 (71 total), `mv_gfx900.hip` 35 (506 total, all with `vspill=0`; largest `k_mv9<23, 2>` 51 sspill).
Every kernel's `sspill` is in the full table below and in the raw JSON.

## Full kernel tables (all 266 + 104 + 83 kernels)

Sorted by code bytes descending within each source. Same columns as `kstats`: VGPR, VGPR spill, SGPR, SGPR spill, scratch bytes, LDS bytes, code bytes.

### `src/models/qwen3.8-27b/qwen35.hip` (266 kernels, 3,298,660 B total code)

| kernel | vgpr | vspill | sgpr | sspill | scratch B | LDS B | code B |
|---|---:|---:|---:|---:|---:|---:|---:|
| `k_q4_gu_g<Q5_K, Q5_K, 8>` | 128 | 0 | 42 | 0 | 0 | 28708 | 140,264 |
| `k_q4_gu_g<Q4_K, Q5_K, 8>` | 128 | 0 | 42 | 0 | 0 | 28708 | 138,708 |
| `k_q4_gu_g<Q5_K, Q8_0, 8>` | 128 | 16 | 52 | 0 | 16 | 28708 | 91,588 |
| `k_q4_gu_g<Q4_K, Q8_0, 8>` | 128 | 16 | 52 | 0 | 16 | 28708 | 89,992 |
| `k_hc_up_h<12, 8>` | 102 | 0 | 90 | 0 | 0 | 10496 | 51,048 |
| `k_attn_split2<6, true, 1, 5>` | 256 | 317 | 52 | 0 | 1044 | 43560 | 45,376 |
| `k_attn_split2<6, false, 1, 5>` | 256 | 81 | 52 | 0 | 256 | 50280 | 37,576 |
| `rs::k_ffn<Q5_K, Q6_K>` | 127 | 0 | 100 | 39 | 0 | 28256 | 35,568 |
| `rs::k_ffn<Q4_K, Q6_K>` | 127 | 0 | 100 | 27 | 0 | 28256 | 34,600 |
| `rs::k_ffn<Q5_K, Q5_K>` | 127 | 0 | 100 | 39 | 0 | 28256 | 34,144 |
| `rs::k_ffn<Q4_K, Q5_K>` | 127 | 0 | 100 | 27 | 0 | 28256 | 33,184 |
| `k_attn_split2<6, true, 1, 4>` | 256 | 86 | 48 | 0 | 348 | 34848 | 32,852 |
| `rs::k_ffn<Q8_0, Q8_0>` | 127 | 0 | 100 | 27 | 0 | 28256 | 31,776 |
| `rs::k_ffm<Q5_K, Q5_K, 3>` | 128 | 6 | 104 | 77 | 24 | 25024 | 30,652 |
| `k_attn_splitq_q8<6, 5>` | 228 | 0 | 47 | 0 | 0 | 34920 | 30,512 |
| `rs::k_ffm<Q5_K, Q6_K, 3>` | 128 | 0 | 100 | 63 | 0 | 25024 | 29,384 |
| `k_attn_splitq<6, 5>` | 192 | 0 | 45 | 0 | 0 | 34920 | 29,320 |
| `k_attn_split2<6, false, 1, 4>` | 256 | 6 | 48 | 0 | 28 | 40224 | 29,152 |
| `rs::k_ffm<Q4_K, Q5_K, 3>` | 128 | 2 | 104 | 57 | 12 | 25024 | 28,364 |
| `rs::k_ffm<Q4_K, Q6_K, 3>` | 128 | 0 | 100 | 45 | 0 | 25024 | 27,884 |
| `k_q4_down<Q6_K, Q5_K>` | 84 | 147 | 36 | 0 | 564 | 9216 | 27,012 |
| `k_hc_down_b<3, 8>` | 82 | 0 | 24 | 0 | 0 | 8192 | 26,232 |
| `k_hc_up_h<12, 4>` | 91 | 0 | 74 | 0 | 0 | 5248 | 26,016 |
| `rs::k_ffm<Q5_K, Q6_K, 2>` | 128 | 0 | 100 | 40 | 0 | 20024 | 25,664 |
| `rs::k_ffm<Q4_K, Q6_K, 2>` | 128 | 0 | 100 | 36 | 0 | 20024 | 25,364 |
| `k_attn_split2<6, true, 1, 3>` | 256 | 16 | 48 | 0 | 68 | 26136 | 25,352 |
| `rs::k_ffm<Q5_K, Q5_K, 2>` | 128 | 0 | 100 | 39 | 0 | 20024 | 25,228 |
| `k_qs_e<11>` | 77 | 0 | 100 | 0 | 0 | 0 | 25,120 |
| `k_gdn_pf_pre3<128, 8>` | 70 | 0 | 100 | 227 | 0 | 0 | 25,108 |
| `k_attn_splitq_q8<6, 4>` | 256 | 5 | 96 | 0 | 24 | 27936 | 25,084 |
| `k_q4_down<Q6_K, Q8_0>` | 84 | 154 | 36 | 0 | 596 | 9216 | 24,832 |
| `rs::k_ffm<Q4_K, Q5_K, 2>` | 128 | 0 | 100 | 34 | 0 | 20024 | 24,636 |
| `k_hcx<12>` | 122 | 0 | 100 | 0 | 0 | 45040 | 24,052 |
| `k_hcx<11>` | 123 | 0 | 100 | 4 | 0 | 42096 | 23,920 |
| `k_q4_gu<Q5_K, Q5_K>` | 127 | 0 | 26 | 0 | 0 | 7168 | 23,588 |
| `k_attn_splitq<6, 4>` | 256 | 0 | 42 | 0 | 0 | 27936 | 23,428 |
| `k_q4_down<Q5_K, Q5_K>` | 59 | 0 | 36 | 0 | 0 | 9216 | 23,088 |
| `k_q4_hcdown_p<1, 2>` | 128 | 138 | 36 | 0 | 348 | 6688 | 23,068 |
| `rs::k_ffm<Q5_K, Q6_K, 1>` | 128 | 0 | 100 | 28 | 0 | 15024 | 22,816 |
| `k_hcx<10>` | 119 | 0 | 100 | 0 | 0 | 37536 | 22,804 |
| `k_hcx<9>` | 120 | 0 | 100 | 2 | 0 | 34592 | 22,620 |
| `k_attn_split2<6, false, 1, 3>` | 219 | 0 | 41 | 0 | 0 | 30168 | 22,516 |
| `rs::k_ffm<Q4_K, Q6_K, 1>` | 128 | 0 | 100 | 26 | 0 | 15024 | 22,368 |
| `rs::k_ffm<Q5_K, Q5_K, 1>` | 128 | 0 | 100 | 28 | 0 | 15024 | 22,248 |
| `k_q4_gu<Q4_K, Q5_K>` | 128 | 0 | 26 | 0 | 0 | 7168 | 22,028 |
| `rs::k_ffm<Q4_K, Q5_K, 1>` | 128 | 0 | 100 | 26 | 0 | 15024 | 21,800 |
| `k_qs_score<4, 4, 1>` | 57 | 0 | 57 | 0 | 0 | 0 | 21,724 |
| `k_q4_down<Q5_K, Q8_0>` | 64 | 0 | 34 | 0 | 0 | 9216 | 21,488 |
| `k_hcw<4>` | 112 | 0 | 95 | 0 | 0 | 17552 | 20,660 |
| `k_hcfn<5>` | 116 | 0 | 78 | 0 | 0 | 16016 | 20,296 |
| `k_hcfn<16>` | 189 | 0 | 49 | 0 | 0 | 51232 | 20,248 |
| `k_hcfn<8>` | 119 | 0 | 84 | 0 | 0 | 25616 | 19,944 |
| `k_attn_splitq_q8<6, 3>` | 244 | 0 | 56 | 0 | 0 | 20952 | 19,888 |
| `k_hcfn<7>` | 118 | 0 | 76 | 0 | 0 | 22416 | 19,868 |
| `k_hcfn<6>` | 117 | 0 | 78 | 0 | 0 | 19216 | 19,812 |
| `k_hcw<3>` | 110 | 0 | 94 | 0 | 0 | 13200 | 19,588 |
| `k_hcfn<4>` | 115 | 0 | 78 | 0 | 0 | 12816 | 19,576 |
| `k_hcfn<3>` | 114 | 0 | 78 | 0 | 0 | 9616 | 19,460 |
| `k_hcfn<2>` | 113 | 0 | 78 | 0 | 0 | 6416 | 19,428 |
| `k_attn_splitq<6, 3>` | 133 | 0 | 41 | 0 | 0 | 20952 | 19,384 |
| `k_q4_down<Q8_0, Q8_0>` | 53 | 0 | 32 | 0 | 0 | 9216 | 19,204 |
| `k_hcw<2>` | 111 | 0 | 94 | 0 | 0 | 8848 | 18,180 |
| `k_attn_split2<6, true, 1, 2>` | 236 | 0 | 39 | 0 | 0 | 17424 | 18,096 |
| `k_hcx<8>` | 117 | 0 | 100 | 1 | 0 | 30032 | 17,920 |
| `k_hcx<7>` | 117 | 0 | 100 | 3 | 0 | 27088 | 17,760 |
| `k_hcfn<15>` | 186 | 0 | 49 | 0 | 0 | 48016 | 17,664 |
| `k_hcfn<14>` | 183 | 0 | 51 | 0 | 0 | 44816 | 17,636 |
| `k_hcfn<13>` | 180 | 0 | 51 | 0 | 0 | 41616 | 17,588 |
| `k_hcfn<10>` | 129 | 0 | 51 | 0 | 0 | 32016 | 17,536 |
| `k_hcfn<12>` | 179 | 0 | 51 | 0 | 0 | 38416 | 17,528 |
| `k_hcfn<9>` | 128 | 0 | 51 | 0 | 0 | 28816 | 17,488 |
| `k_hcfn<11>` | 177 | 0 | 51 | 0 | 0 | 35216 | 17,480 |
| `k_hcw<1>` | 113 | 0 | 93 | 0 | 0 | 4496 | 16,808 |
| `k_hcx<6>` | 114 | 0 | 100 | 1 | 0 | 22528 | 16,780 |
| `k_hcx<5>` | 114 | 0 | 100 | 4 | 0 | 19584 | 16,636 |
| `k_attn_split2<6, false, 1, 2>` | 203 | 0 | 39 | 0 | 0 | 20112 | 15,636 |
| `k_q4_gu<Q5_K, Q8_0>` | 122 | 0 | 26 | 0 | 0 | 7168 | 15,028 |
| `k_hcx<4>` | 111 | 0 | 100 | 1 | 0 | 15024 | 15,000 |
| `k_attn_splitq_q8<6, 2>` | 158 | 0 | 88 | 0 | 0 | 13968 | 14,792 |
| `k_q4_hcdown<2, 8>` | 118 | 0 | 52 | 0 | 0 | 3344 | 14,256 |
| `k_q4_hcdown<2, 4>` | 118 | 0 | 52 | 0 | 0 | 3344 | 14,244 |
| `k_q4_hcdown<2, 2>` | 117 | 0 | 42 | 0 | 0 | 3344 | 14,144 |
| `k_attn_splitq<6, 2>` | 116 | 0 | 39 | 0 | 0 | 13968 | 14,076 |
| `k_hc_up_h<12, 2>` | 85 | 0 | 64 | 0 | 0 | 2624 | 13,776 |
| `k_q4_gu<Q4_K, Q8_0>` | 128 | 0 | 26 | 0 | 0 | 7168 | 13,468 |
| `k_hc_down_b<3, 4>` | 81 | 0 | 24 | 0 | 0 | 4096 | 13,384 |
| `k_qsa_topk_r<16>` | 64 | 2 | 104 | 57 | 8 | 9352 | 12,828 |
| `k_q4_hcdown<1, 8>` | 189 | 0 | 50 | 0 | 0 | 3344 | 12,308 |
| `k_q4_hcdown<1, 4>` | 189 | 0 | 50 | 0 | 0 | 3344 | 12,304 |
| `k_q4_hcdown<1, 2>` | 189 | 0 | 48 | 0 | 0 | 3344 | 12,300 |
| `k_q4_hcdown<1, 1>` | 165 | 0 | 36 | 0 | 0 | 3344 | 12,148 |
| `k_q4_hcdown<3, 8>` | 100 | 0 | 50 | 0 | 0 | 3344 | 12,096 |
| `k_q4_hcdown<3, 4>` | 100 | 0 | 50 | 0 | 0 | 3344 | 12,084 |
| `k_q4_hcdown<3, 2>` | 101 | 0 | 40 | 0 | 0 | 3344 | 11,976 |
| `k_q4_hcup_p<16, 2>` | 117 | 0 | 65 | 0 | 0 | 4672 | 11,836 |
| `k_q4_hcdown_p<2, 2>` | 104 | 0 | 36 | 0 | 0 | 6688 | 11,644 |
| `k_q4_hcup_p<12, 2>` | 113 | 0 | 57 | 0 | 0 | 4672 | 11,612 |
| `k_gdn_head_nb<128, 0, 24>` | 81 | 0 | 70 | 0 | 256 | 50880 | 11,436 |
| `k_q4_hcup_p<8, 2>` | 113 | 0 | 56 | 0 | 0 | 4672 | 11,384 |
| `k_attn_split2<6, true, 1, 1>` | 130 | 0 | 34 | 0 | 0 | 8712 | 11,148 |
| `k_q4_hcup_p<4, 2>` | 113 | 0 | 35 | 0 | 0 | 4672 | 11,140 |
| `k_gdn_head_nb<128, 1, 24>` | 81 | 0 | 70 | 0 | 256 | 50880 | 10,992 |
| `k_attn_split_q8<8>` | 145 | 0 | 68 | 0 | 0 | 9312 | 10,972 |
| `k_gdn_head_nb<128, 2, 24>` | 81 | 0 | 70 | 0 | 256 | 50880 | 10,972 |
| `k_q4_hcf<3>` | 123 | 0 | 60 | 0 | 0 | 4656 | 10,488 |
| `k_attn_split_b<8>` | 126 | 0 | 39 | 0 | 0 | 9312 | 10,396 |
| `k_attn_sel<8, true>` | 86 | 0 | 48 | 0 | 0 | 9408 | 10,268 |
| `k_attn_split_q8<7>` | 123 | 0 | 90 | 0 | 0 | 8156 | 10,260 |
| `k_attn_sel_b<8, true>` | 85 | 0 | 50 | 0 | 0 | 9408 | 10,208 |
| `k_attn_split<8>` | 125 | 0 | 34 | 0 | 0 | 9312 | 10,200 |
| `k_q4_hcdown<4, 8>` | 80 | 0 | 50 | 0 | 0 | 3344 | 9,948 |
| `k_q4_hcdown<4, 4>` | 80 | 0 | 50 | 0 | 0 | 3344 | 9,936 |
| `k_q4_hcdown<4, 2>` | 80 | 0 | 40 | 0 | 0 | 3344 | 9,888 |
| `k_q4_hcdown_p<3, 2>` | 83 | 0 | 36 | 0 | 0 | 6688 | 9,700 |
| `k_attn_splitq_q8<6, 1>` | 108 | 0 | 84 | 0 | 0 | 6984 | 9,540 |
| `k_attn_split_q8<6>` | 108 | 0 | 84 | 0 | 0 | 6984 | 9,496 |
| `k_attn_split<7>` | 110 | 0 | 34 | 0 | 0 | 8156 | 9,444 |
| `k_attn_sel_b<8, false>` | 93 | 0 | 33 | 0 | 0 | 9408 | 9,340 |
| `k_attn_sel<8, false>` | 80 | 0 | 33 | 0 | 0 | 9408 | 9,304 |
| `k_attn_split2<6, false, 1, 1>` | 127 | 0 | 34 | 0 | 0 | 10056 | 8,752 |
| `k_attn_split_q8<5>` | 110 | 0 | 84 | 0 | 0 | 5828 | 8,728 |
| `k_attn_splitq<6, 1>` | 103 | 0 | 34 | 0 | 0 | 6984 | 8,708 |
| `k_attn_split<6>` | 103 | 0 | 34 | 0 | 0 | 6984 | 8,696 |
| `k_qs_v<4>` | 62 | 0 | 100 | 22 | 0 | 0 | 8,560 |
| `k_gdn_head_n<128, 0, true>` | 124 | 0 | 96 | 0 | 0 | 2120 | 8,496 |
| `k_gdn_head_n<128, 1, true>` | 124 | 0 | 98 | 0 | 0 | 2120 | 8,148 |
| `k_gdn_head_n<128, 2, true>` | 124 | 0 | 98 | 0 | 0 | 2120 | 8,128 |
| `k_gdn_head_n<128, 0, false>` | 118 | 0 | 100 | 0 | 0 | 2120 | 8,124 |
| `k_attn_split_q8<4>` | 108 | 0 | 80 | 0 | 0 | 4656 | 7,924 |
| `k_attn_split<5>` | 109 | 0 | 34 | 0 | 0 | 5828 | 7,916 |
| `k_gdn_head_b<128, 0, false>` | 63 | 0 | 52 | 0 | 0 | 2120 | 7,872 |
| `k_q4_hcup<16, 4>` | 187 | 0 | 49 | 0 | 0 | 1312 | 7,828 |
| `k_q4_hcup<16, 8>` | 187 | 0 | 49 | 0 | 0 | 1312 | 7,828 |
| `k_gdn_head_n<128, 1, false>` | 118 | 0 | 100 | 0 | 0 | 2120 | 7,780 |
| `k_q4_hcup<16, 2>` | 156 | 0 | 74 | 0 | 0 | 1312 | 7,780 |
| `k_gdn_head<128, 0, false>` | 63 | 0 | 48 | 0 | 0 | 2120 | 7,760 |
| `k_gdn_head_n<128, 2, false>` | 118 | 0 | 100 | 0 | 0 | 2120 | 7,760 |
| `k_gdn_head_b<128, 0, true>` | 79 | 0 | 50 | 0 | 0 | 2120 | 7,728 |
| `k_gdn_head<128, 0, true>` | 79 | 0 | 54 | 0 | 0 | 2120 | 7,616 |
| `k_q4_hcup<16, 1>` | 121 | 0 | 60 | 0 | 0 | 1312 | 7,604 |
| `k_q4_hcup<12, 4>` | 179 | 0 | 49 | 0 | 0 | 1312 | 7,600 |
| `k_q4_hcup<12, 8>` | 179 | 0 | 49 | 0 | 0 | 1312 | 7,600 |
| `k_q4_hcup<12, 2>` | 156 | 0 | 66 | 0 | 0 | 1312 | 7,552 |
| `k_q4_hcdown<2, 1>` | 99 | 0 | 34 | 0 | 0 | 3344 | 7,520 |
| `k_gdn_head_b<128, 1, false>` | 63 | 0 | 54 | 0 | 0 | 2120 | 7,452 |
| `k_gdn_head_b<128, 2, false>` | 63 | 0 | 54 | 0 | 0 | 2120 | 7,424 |
| `k_q4_hcdown_p<4, 2>` | 68 | 0 | 36 | 0 | 0 | 6688 | 7,412 |
| `k_q4_hcup<12, 1>` | 113 | 0 | 56 | 0 | 0 | 1312 | 7,388 |
| `k_q4_hcup<8, 4>` | 171 | 0 | 51 | 0 | 0 | 1312 | 7,388 |
| `k_q4_hcup<8, 8>` | 171 | 0 | 51 | 0 | 0 | 1312 | 7,388 |
| `k_gdn_head<128, 1, false>` | 63 | 0 | 50 | 0 | 0 | 2120 | 7,368 |
| `k_gdn_head<128, 2, false>` | 63 | 0 | 50 | 0 | 0 | 2120 | 7,348 |
| `k_qsa_score<4>` | 149 | 0 | 28 | 0 | 0 | 16384 | 7,324 |
| `k_gdn_head_b<128, 1, true>` | 79 | 0 | 52 | 0 | 0 | 2120 | 7,320 |
| `k_q4_hcup<8, 2>` | 156 | 0 | 58 | 0 | 0 | 1312 | 7,300 |
| `k_gdn_head_b<128, 2, true>` | 79 | 0 | 52 | 0 | 0 | 2120 | 7,292 |
| `k_attn_split_q8<3>` | 76 | 0 | 86 | 0 | 0 | 3500 | 7,244 |
| `k_attn_split<4>` | 73 | 0 | 34 | 0 | 0 | 4656 | 7,236 |
| `k_gdn_head<128, 1, true>` | 79 | 0 | 60 | 0 | 0 | 2120 | 7,236 |
| `k_gdn_head<128, 2, true>` | 79 | 0 | 60 | 0 | 0 | 2120 | 7,216 |
| `k_q4_hcup<8, 1>` | 107 | 0 | 44 | 0 | 0 | 1312 | 7,164 |
| `k_q4_hcup<4, 4>` | 161 | 0 | 48 | 0 | 0 | 1312 | 7,128 |
| `k_q4_hcup<4, 8>` | 161 | 0 | 48 | 0 | 0 | 1312 | 7,128 |
| `k_q4_hcup<4, 2>` | 154 | 0 | 48 | 0 | 0 | 1312 | 7,048 |
| `k_qsa_score_b<4>` | 143 | 0 | 22 | 0 | 0 | 16384 | 7,044 |
| `k_hc_down_b<3, 2>` | 80 | 0 | 24 | 0 | 0 | 2048 | 6,972 |
| `k_q4_hcup<4, 1>` | 107 | 0 | 36 | 0 | 0 | 1312 | 6,908 |
| `k_qsa_topk_r<8>` | 47 | 0 | 92 | 0 | 0 | 8808 | 6,800 |
| `k_attn_split<3>` | 79 | 0 | 34 | 0 | 0 | 3500 | 6,468 |
| `k_attn_split_q8<2>` | 80 | 0 | 85 | 0 | 0 | 2328 | 6,412 |
| `k_q4_gu<Q8_0, Q8_0>` | 69 | 0 | 26 | 0 | 0 | 7168 | 6,400 |
| `k_q4_hcdown<3, 1>` | 82 | 0 | 36 | 0 | 0 | 3344 | 6,376 |
| `k_attn_split<2>` | 75 | 0 | 33 | 0 | 0 | 2328 | 5,664 |
| `k_attn_prep` | 27 | 0 | 56 | 0 | 0 | 0 | 5,636 |
| `k_router_gemm<64, 64, true>` | 109 | 0 | 54 | 0 | 0 | 16640 | 5,632 |
| `k_q4_hcdown<4, 1>` | 65 | 0 | 32 | 0 | 0 | 3344 | 5,184 |
| `k_idx_pool` | 18 | 0 | 51 | 0 | 0 | 544 | 5,168 |
| `k_attn_split_q8<1>` | 78 | 0 | 70 | 0 | 0 | 1164 | 5,144 |
| `k_topk<16>` | 47 | 0 | 29 | 0 | 0 | 132 | 5,132 |
| `k_attn_prep_b` | 25 | 0 | 47 | 0 | 0 | 0 | 5,064 |
| `k_add_norm_q8<256, true>` | 98 | 0 | 34 | 0 | 0 | 16 | 4,936 |
| `k_router_gemm<64, 64, false>` | 93 | 0 | 48 | 0 | 0 | 16640 | 4,908 |
| `k_idx_pool_b` | 18 | 0 | 49 | 0 | 0 | 544 | 4,900 |
| `k_gdn_commit<128>` | 47 | 0 | 47 | 0 | 0 | 0 | 4,776 |
| `k_qsa_topk_r<4>` | 39 | 0 | 60 | 0 | 0 | 8536 | 4,508 |
| `k_attn_split<1>` | 82 | 0 | 33 | 0 | 0 | 1164 | 4,404 |
| `k_qsa_topk` | 62 | 0 | 49 | 0 | 0 | 8264 | 4,340 |
| `k_qsa_topk_b` | 61 | 0 | 49 | 0 | 0 | 8264 | 4,248 |
| `k_gdn_pf_pre<128, 0>` | 26 | 0 | 60 | 0 | 0 | 1088 | 4,160 |
| `k_idx_q` | 20 | 0 | 25 | 0 | 0 | 544 | 3,956 |
| `k_gdn_pf_pre2<128>` | 34 | 0 | 62 | 0 | 0 | 0 | 3,924 |
| `k_gdn_pf_pre<128, 1>` | 25 | 0 | 62 | 0 | 0 | 1088 | 3,760 |
| `k_gdn_pf_pre<128, 2>` | 25 | 0 | 62 | 0 | 0 | 1088 | 3,740 |
| `k_moe_group` | 12 | 0 | 56 | 0 | 0 | 10272 | 3,520 |
| `k_gdn_pf_scan<128>` | 96 | 0 | 36 | 0 | 0 | 0 | 3,468 |
| `k_idx_q_b` | 19 | 0 | 21 | 0 | 0 | 544 | 3,460 |
| `k_add_norm_q8<512, true>` | 50 | 0 | 34 | 0 | 0 | 32 | 3,308 |
| `k_q4_router_b` | 77 | 0 | 38 | 0 | 0 | 1040 | 3,308 |
| `k_attn_combine<4, 1>` | 24 | 0 | 46 | 0 | 0 | 12288 | 3,272 |
| `k_attn_combine<1, 1>` | 23 | 0 | 46 | 0 | 0 | 12288 | 3,208 |
| `k_q4_router` | 50 | 0 | 28 | 0 | 0 | 1044 | 3,192 |
| `k_attn_combine<1, 4>` | 23 | 0 | 40 | 0 | 0 | 16384 | 2,908 |
| `k_attn_combine_b` | 16 | 0 | 43 | 0 | 0 | 16384 | 2,888 |
| `k_gdn_pf_scan_c<128, 256, 8, false>` | 77 | 0 | 42 | 0 | 0 | 8768 | 2,876 |
| `k_moe_route2` | 19 | 0 | 24 | 0 | 0 | 304 | 2,808 |
| `k_gdn_pf_scan_c<128, 512, 16, true>` | 67 | 0 | 42 | 0 | 0 | 18560 | 2,800 |
| `k_attn_combine<1, 16>` | 16 | 0 | 40 | 0 | 0 | 16384 | 2,784 |
| `k_gdn_pf_scan_c<128, 256, 8, true>` | 68 | 0 | 42 | 0 | 0 | 8768 | 2,764 |
| `k_hc_norm_b` | 27 | 0 | 26 | 0 | 0 | 16 | 2,632 |
| `k_ple_gate<256>` | 26 | 0 | 40 | 0 | 0 | 16 | 2,580 |
| `k_add_norm_q8<1024, true>` | 29 | 0 | 34 | 0 | 0 | 64 | 2,536 |
| `k_topk<4>` | 23 | 0 | 30 | 0 | 0 | 132 | 2,528 |
| `k_attn_decode` | 27 | 0 | 45 | 0 | 0 | 2080 | 2,448 |
| `k_router_gemm<32, 32, true>` | 71 | 0 | 36 | 0 | 0 | 8448 | 2,400 |
| `k_moe_route` | 19 | 0 | 66 | 0 | 0 | 1296 | 2,364 |
| `k_kvh_prep` | 41 | 0 | 60 | 0 | 0 | 72 | 2,148 |
| `k_router_gemm<32, 32, false>` | 62 | 0 | 31 | 0 | 0 | 8448 | 2,060 |
| `k_hc_post_norm<256>` | 33 | 0 | 30 | 0 | 0 | 16 | 1,972 |
| `k_gdn_pf_post<128>` | 23 | 0 | 26 | 0 | 0 | 8 | 1,720 |
| `k_add_norm_q8<1024, false>` | 29 | 0 | 32 | 0 | 0 | 64 | 1,696 |
| `k_ts_suml<true>` | 58 | 0 | 41 | 0 | 0 | 8 | 1,396 |
| `k_hcp_norm` | 17 | 0 | 30 | 0 | 80 | 16 | 1,380 |
| `k_mtp_cat<256>` | 19 | 0 | 35 | 0 | 0 | 16 | 1,348 |
| `k_hc_lo2` | 14 | 0 | 22 | 0 | 0 | 0 | 1,280 |
| `k_hc_mix` | 16 | 0 | 20 | 0 | 0 | 0 | 1,252 |
| `k_gdn_step<128>` | 34 | 0 | 26 | 0 | 0 | 0 | 1,248 |
| `k_ts_xch<true, true>` | 33 | 0 | 36 | 0 | 0 | 0 | 1,248 |
| `k_ts_xch<true, false>` | 37 | 0 | 36 | 0 | 0 | 0 | 1,236 |
| `k_rs_join` | 21 | 0 | 44 | 0 | 0 | 0 | 1,208 |
| `k_gdn_gates` | 16 | 0 | 24 | 0 | 0 | 0 | 1,200 |
| `k_hcp_mix` | 23 | 0 | 20 | 0 | 0 | 0 | 1,188 |
| `k_ts_sum` | 18 | 0 | 36 | 0 | 0 | 0 | 1,132 |
| `k_swiglu_q8` | 14 | 0 | 18 | 0 | 0 | 0 | 1,104 |
| `k_quant_yf` | 18 | 0 | 18 | 0 | 0 | 0 | 1,096 |
| `k_ts_suml<false>` | 38 | 0 | 41 | 0 | 0 | 8 | 1,080 |
| `k_ts_xch<false, true>` | 37 | 0 | 36 | 0 | 0 | 0 | 1,060 |
| `k_conv_step` | 18 | 0 | 31 | 0 | 0 | 0 | 1,052 |
| `k_rs_copy` | 18 | 0 | 33 | 0 | 0 | 0 | 1,032 |
| `k_gated_norm` | 15 | 0 | 20 | 0 | 0 | 16 | 1,016 |
| `k_l2norm` | 15 | 0 | 16 | 0 | 0 | 16 | 1,000 |
| `k_ts_xch<false, false>` | 21 | 0 | 36 | 0 | 0 | 0 | 964 |
| `k_qs_w` | 15 | 0 | 16 | 0 | 0 | 0 | 940 |
| `k_ts_sum_own` | 16 | 0 | 32 | 0 | 0 | 0 | 896 |
| `k_rmsnorm<256>` | 11 | 0 | 26 | 0 | 0 | 16 | 832 |
| `k_hc_norm<256>` | 12 | 0 | 25 | 0 | 0 | 16 | 828 |
| `k_ple_conv` | 21 | 0 | 31 | 0 | 0 | 0 | 712 |
| `k_hcp_lo` | 15 | 0 | 26 | 0 | 0 | 0 | 644 |
| `k_hc_lo` | 15 | 0 | 25 | 0 | 0 | 0 | 636 |
| `rs::k_bf16_pack` | 20 | 0 | 15 | 0 | 0 | 0 | 628 |
| `k_router_f32` | 11 | 0 | 20 | 0 | 0 | 0 | 536 |
| `k_moe_out` | 7 | 0 | 31 | 0 | 0 | 0 | 484 |
| `k_hc_post` | 16 | 0 | 20 | 0 | 0 | 0 | 456 |
| `k_q4g_bcast` | 6 | 0 | 26 | 0 | 0 | 0 | 440 |
| `k_moe_rows` | 6 | 0 | 18 | 0 | 0 | 0 | 420 |
| `k_kvh_fill` | 22 | 0 | 28 | 0 | 0 | 0 | 396 |
| `k_silu_mul` | 10 | 0 | 12 | 0 | 0 | 0 | 348 |
| `k_silu_mul_glu` | 10 | 0 | 12 | 0 | 0 | 0 | 252 |
| `k_ple_hist` | 9 | 0 | 21 | 0 | 0 | 0 | 244 |
| `k_idx_raw_b` | 3 | 0 | 14 | 0 | 0 | 0 | 240 |
| `k_idx_raw` | 3 | 0 | 20 | 0 | 0 | 0 | 224 |
| `k_q4_pool_positions` | 7 | 0 | 13 | 0 | 0 | 0 | 212 |
| `k_hc_bcast` | 4 | 0 | 16 | 0 | 0 | 0 | 196 |
| `k_kvh_drop` | 5 | 0 | 14 | 0 | 0 | 0 | 156 |
| `k_q4g_copy` | 10 | 0 | 12 | 0 | 0 | 0 | 140 |
| `k_add` | 6 | 0 | 11 | 0 | 0 | 0 | 132 |
| `k_kvh_ident` | 6 | 0 | 11 | 0 | 0 | 0 | 120 |

### `src/kernels/gemm.hip` (104 kernels, 972,260 B total code)

| kernel | vgpr | vspill | sgpr | sspill | scratch B | LDS B | code B |
|---|---:|---:|---:|---:|---:|---:|---:|
| `k_mmq<2, true, false>` | 128 | 7 | 44 | 0 | 32 | 32768 | 63,704 |
| `k_mmq<2, false, false>` | 112 | 0 | 36 | 0 | 0 | 32768 | 63,380 |
| `k_mmq3<true>` | 128 | 5 | 44 | 0 | 24 | 31232 | 61,768 |
| `k_mmq<1, true, false>` | 128 | 15 | 44 | 0 | 64 | 30720 | 61,504 |
| `k_mmq3<false>` | 125 | 0 | 40 | 0 | 0 | 31232 | 61,432 |
| `k_mmq<1, true, true>` | 127 | 0 | 36 | 0 | 0 | 30720 | 61,376 |
| `k_mmq<1, false, false>` | 122 | 0 | 36 | 0 | 0 | 30720 | 61,028 |
| `pkm::k_mmqk_lp6<16, 4>` | 94 | 0 | 100 | 26 | 0 | 0 | 12,124 |
| `pkm::k_mmqk_lp<Q5_K, 16, 4>` | 95 | 0 | 100 | 22 | 0 | 0 | 11,664 |
| `k_dq<Q5_K>` | 48 | 0 | 48 | 0 | 192 | 0 | 10,828 |
| `pkm::k_mmqk_lp<Q4_K, 16, 4>` | 77 | 0 | 100 | 23 | 0 | 0 | 10,744 |
| `k_dq<(ggml_type)11>` | 47 | 0 | 48 | 0 | 144 | 0 | 10,172 |
| `k_dq<Q6_K>` | 58 | 0 | 48 | 0 | 224 | 0 | 9,284 |
| `k_dq<Q4_K>` | 47 | 0 | 48 | 0 | 160 | 0 | 8,992 |
| `k_dq<(ggml_type)21>` | 47 | 0 | 48 | 0 | 128 | 0 | 8,936 |
| `k_dq<(ggml_type)29>` | 47 | 0 | 48 | 0 | 64 | 0 | 8,900 |
| `k_dq<(ggml_type)23>` | 54 | 0 | 48 | 0 | 144 | 0 | 8,776 |
| `k_dq<(ggml_type)18>` | 47 | 0 | 48 | 0 | 112 | 0 | 8,740 |
| `k_dq<(ggml_type)10>` | 47 | 0 | 48 | 0 | 96 | 0 | 8,676 |
| `k_dq<(ggml_type)17>` | 48 | 0 | 48 | 0 | 96 | 0 | 8,656 |
| `k_dq<(ggml_type)22>` | 47 | 0 | 48 | 0 | 96 | 0 | 8,604 |
| `k_dq<(ggml_type)16>` | 47 | 0 | 48 | 0 | 80 | 0 | 8,508 |
| `k_dq<(ggml_type)19>` | 47 | 0 | 48 | 0 | 64 | 0 | 8,484 |
| `k_dq<(ggml_type)7>` | 47 | 0 | 48 | 0 | 32 | 0 | 8,476 |
| `k_dq<(ggml_type)6>` | 47 | 0 | 48 | 0 | 32 | 0 | 8,412 |
| `k_q8w<Q5_K, false>` | 77 | 0 | 52 | 0 | 192 | 0 | 8,404 |
| `k_dq<(ggml_type)20>` | 55 | 0 | 44 | 0 | 0 | 6144 | 8,396 |
| `k_q8w<Q6_K, false>` | 46 | 0 | 52 | 0 | 224 | 0 | 8,252 |
| `k_q8w<(ggml_type)11, false>` | 83 | 0 | 52 | 0 | 144 | 0 | 8,100 |
| `k_dq<(ggml_type)2>` | 47 | 0 | 44 | 0 | 0 | 6144 | 7,780 |
| `k_dq<(ggml_type)3>` | 47 | 0 | 44 | 0 | 0 | 6144 | 7,752 |
| `k_q8w<(ggml_type)21, false>` | 64 | 0 | 92 | 0 | 128 | 0 | 7,556 |
| `k_gemm_hk` | 85 | 0 | 42 | 0 | 0 | 10240 | 7,324 |
| `k_q8w<(ggml_type)18, false>` | 64 | 0 | 92 | 0 | 112 | 0 | 7,304 |
| `k_dq<Q8_0>` | 47 | 0 | 48 | 0 | 48 | 0 | 7,268 |
| `k_q8w<(ggml_type)17, false>` | 64 | 0 | 92 | 0 | 96 | 0 | 7,224 |
| `k_q8w<(ggml_type)22, false>` | 64 | 0 | 92 | 0 | 96 | 0 | 7,196 |
| `k_q8w<(ggml_type)16, false>` | 64 | 0 | 92 | 0 | 80 | 0 | 7,140 |
| `k_q8w<Q4_K, false>` | 53 | 0 | 52 | 0 | 160 | 0 | 6,968 |
| `k_q8w<(ggml_type)29, false>` | 45 | 0 | 52 | 0 | 64 | 0 | 6,688 |
| `k_q8w<(ggml_type)23, false>` | 54 | 0 | 52 | 0 | 144 | 0 | 6,416 |
| `k_qx` | 47 | 0 | 33 | 0 | 0 | 0 | 6,284 |
| `k_q8w<(ggml_type)6, false>` | 45 | 0 | 52 | 0 | 32 | 0 | 6,276 |
| `k_q8w<(ggml_type)19, false>` | 45 | 0 | 52 | 0 | 64 | 0 | 6,260 |
| `k_q8w<(ggml_type)10, false>` | 47 | 0 | 52 | 0 | 96 | 0 | 6,056 |
| `k_q8w<(ggml_type)7, false>` | 45 | 0 | 52 | 0 | 32 | 0 | 6,052 |
| `k_q8w<(ggml_type)20, false>` | 51 | 0 | 48 | 0 | 0 | 6144 | 5,980 |
| `k_q8w<Q5_K, true>` | 77 | 0 | 56 | 0 | 0 | 5760 | 5,624 |
| `k_dqt<Q5_K, false>` | 79 | 0 | 26 | 0 | 0 | 11264 | 5,612 |
| `k_q8w<Q6_K, true>` | 52 | 0 | 55 | 0 | 0 | 6912 | 5,532 |
| `k_q8w<(ggml_type)2, false>` | 45 | 0 | 48 | 0 | 0 | 6144 | 5,428 |
| `k_dq_f<1>` | 62 | 0 | 42 | 0 | 0 | 0 | 5,412 |
| `k_dq_f<2>` | 62 | 0 | 42 | 0 | 0 | 0 | 5,412 |
| `k_q8w<(ggml_type)11, true>` | 77 | 0 | 60 | 0 | 32 | 4608 | 5,392 |
| `k_dq_f<0>` | 62 | 0 | 41 | 0 | 0 | 0 | 5,364 |
| `k_q8w<(ggml_type)21, true>` | 64 | 0 | 92 | 0 | 0 | 4608 | 5,344 |
| `k_q8w<(ggml_type)3, false>` | 45 | 0 | 48 | 0 | 0 | 6144 | 5,332 |
| `k_q8w<(ggml_type)22, true>` | 64 | 0 | 92 | 0 | 0 | 4608 | 5,200 |
| `k_q8w<(ggml_type)18, true>` | 64 | 0 | 92 | 0 | 0 | 4608 | 5,160 |
| `k_q8w<(ggml_type)17, true>` | 64 | 0 | 92 | 0 | 0 | 4608 | 5,120 |
| `k_q8w<(ggml_type)16, true>` | 64 | 0 | 92 | 0 | 0 | 4608 | 5,092 |
| `k_q8w<Q8_0, false>` | 45 | 0 | 52 | 0 | 48 | 0 | 5,064 |
| `k_dq_q8v4` | 41 | 0 | 20 | 0 | 0 | 0 | 4,952 |
| `k_q8w<Q4_K, true>` | 44 | 0 | 56 | 0 | 0 | 4736 | 4,908 |
| `k_q8w<(ggml_type)29, true>` | 44 | 0 | 55 | 0 | 0 | 4608 | 4,804 |
| `k_q8w<(ggml_type)23, true>` | 54 | 0 | 56 | 0 | 0 | 4608 | 4,664 |
| `k_q8w<(ggml_type)19, true>` | 44 | 0 | 55 | 0 | 0 | 4608 | 4,648 |
| `k_q8w<(ggml_type)6, true>` | 44 | 0 | 57 | 0 | 0 | 7168 | 4,560 |
| `k_dqt<(ggml_type)21, false>` | 27 | 0 | 28 | 0 | 0 | 7040 | 4,552 |
| `k_q8w<(ggml_type)10, true>` | 47 | 0 | 56 | 0 | 0 | 4608 | 4,452 |
| `k_q8w<(ggml_type)20, true>` | 51 | 0 | 57 | 0 | 0 | 6144 | 4,420 |
| `k_q8w<(ggml_type)7, true>` | 44 | 0 | 57 | 0 | 0 | 7168 | 4,400 |
| `k_dqt<(ggml_type)22, false>` | 32 | 0 | 26 | 0 | 0 | 5248 | 4,296 |
| `k_dqt<(ggml_type)18, false>` | 30 | 0 | 26 | 0 | 0 | 6272 | 4,244 |
| `k_q8w<(ggml_type)2, true>` | 44 | 0 | 57 | 0 | 0 | 6144 | 4,124 |
| `k_dqt<(ggml_type)17, false>` | 30 | 0 | 26 | 0 | 0 | 4736 | 4,100 |
| `k_dqt<(ggml_type)7, false>` | 43 | 0 | 26 | 0 | 0 | 12288 | 4,076 |
| `k_dqt<(ggml_type)6, false>` | 44 | 0 | 26 | 0 | 0 | 11264 | 4,056 |
| `k_dqt<(ggml_type)16, false>` | 29 | 0 | 26 | 0 | 0 | 4224 | 4,032 |
| `k_dqt<(ggml_type)23, false>` | 59 | 0 | 26 | 0 | 0 | 8704 | 4,016 |
| `k_q8w<(ggml_type)3, true>` | 44 | 0 | 57 | 0 | 0 | 6144 | 4,004 |
| `k_q8w<Q8_0, true>` | 49 | 0 | 57 | 0 | 0 | 10240 | 3,924 |
| `k_dqt<(ggml_type)29, false>` | 22 | 0 | 26 | 0 | 0 | 3584 | 3,916 |
| `k_dqt<Q4_K, false>` | 42 | 0 | 26 | 0 | 0 | 9216 | 3,916 |
| `k_dqt<(ggml_type)10, false>` | 78 | 0 | 26 | 0 | 0 | 5376 | 3,788 |
| `k_dqt<(ggml_type)19, false>` | 21 | 0 | 26 | 0 | 0 | 3200 | 3,720 |
| `k_dqt<(ggml_type)20, false>` | 51 | 0 | 26 | 0 | 0 | 9216 | 3,652 |
| `k_dqt<(ggml_type)2, false>` | 45 | 0 | 26 | 0 | 0 | 9216 | 3,400 |
| `k_dqt<(ggml_type)18, true>` | 47 | 0 | 30 | 0 | 0 | 9216 | 3,360 |
| `k_dqt<(ggml_type)3, false>` | 39 | 0 | 26 | 0 | 0 | 10240 | 3,356 |
| `k_dqt<Q6_K, false>` | 55 | 0 | 26 | 0 | 0 | 13440 | 3,264 |
| `k_dqt<Q8_0, false>` | 26 | 0 | 26 | 0 | 0 | 17408 | 3,088 |
| `k_mmq_red` | 14 | 0 | 30 | 0 | 0 | 0 | 1,364 |
| `k_attn_gate` | 13 | 0 | 27 | 0 | 0 | 0 | 1,340 |
| `k_attn_softmax` | 19 | 0 | 22 | 0 | 0 | 16 | 1,340 |
| `k_h2f_split` | 15 | 0 | 32 | 0 | 0 | 0 | 1,264 |
| `k_attn_q2h` | 13 | 0 | 27 | 0 | 0 | 0 | 1,124 |
| `k_f2h` | 13 | 0 | 27 | 0 | 0 | 0 | 932 |
| `k_h2f` | 14 | 0 | 25 | 0 | 0 | 0 | 932 |
| `k_wr` | 12 | 0 | 13 | 0 | 0 | 0 | 468 |
| `k_h2f_sum` | 7 | 0 | 16 | 0 | 0 | 0 | 224 |
| `k_h2h_sum` | 7 | 0 | 16 | 0 | 0 | 0 | 224 |
| `k_f2h4` | 7 | 0 | 20 | 0 | 0 | 0 | 216 |
| `k_h2f4` | 9 | 0 | 20 | 0 | 0 | 0 | 208 |

### `src/kernels/mv_gfx900.hip` (83 kernels, 924,312 B total code)

| kernel | vgpr | vspill | sgpr | sspill | scratch B | LDS B | code B |
|---|---:|---:|---:|---:|---:|---:|---:|
| `k_mv9<24, 2>` | 82 | 0 | 100 | 12 | 0 | 24576 | 27,608 |
| `k_mv9<23, 2>` | 81 | 0 | 100 | 51 | 0 | 23552 | 27,416 |
| `k_mv9<24, 1>` | 83 | 0 | 100 | 14 | 0 | 49152 | 27,400 |
| `k_mv9<23, 1>` | 82 | 0 | 100 | 29 | 0 | 47104 | 26,828 |
| `k_mv9<22, 2>` | 80 | 0 | 100 | 7 | 0 | 22528 | 25,432 |
| `k_mv9<22, 1>` | 81 | 0 | 100 | 10 | 0 | 45056 | 25,260 |
| `k_mv9<21, 2>` | 79 | 0 | 100 | 47 | 0 | 21504 | 25,176 |
| `k_mv9<21, 1>` | 80 | 0 | 100 | 25 | 0 | 43008 | 24,588 |
| `k_mv9<20, 2>` | 78 | 0 | 100 | 3 | 0 | 20480 | 23,284 |
| `k_mv9<20, 1>` | 79 | 0 | 100 | 3 | 0 | 40960 | 23,060 |
| `k_mv9<19, 2>` | 77 | 0 | 100 | 43 | 0 | 19456 | 22,936 |
| `k_mv9<19, 1>` | 78 | 0 | 100 | 21 | 0 | 38912 | 22,348 |
| `k_mv9<18, 2>` | 75 | 0 | 100 | 0 | 0 | 18432 | 21,156 |
| `k_mv9<18, 1>` | 77 | 0 | 100 | 2 | 0 | 36864 | 20,968 |
| `k_mv9<17, 2>` | 75 | 0 | 100 | 38 | 0 | 17408 | 20,756 |
| `k_mv9<17, 1>` | 76 | 0 | 100 | 16 | 0 | 34816 | 20,168 |
| `k_mv9<16, 2>` | 73 | 0 | 98 | 0 | 0 | 16384 | 19,104 |
| `k_mv9<16, 1>` | 74 | 0 | 100 | 2 | 0 | 32768 | 18,916 |
| `k_mv9<15, 2>` | 73 | 0 | 100 | 35 | 0 | 15360 | 18,664 |
| `k_mv9<15, 1>` | 73 | 0 | 100 | 13 | 0 | 30720 | 18,076 |
| `k_mv9<14, 2>` | 72 | 0 | 100 | 1 | 0 | 14336 | 17,072 |
| `k_mv9<14, 1>` | 72 | 0 | 100 | 2 | 0 | 28672 | 16,860 |
| `k_mv9<13, 2>` | 70 | 0 | 100 | 31 | 0 | 13312 | 16,540 |
| `k_mv9<13, 1>` | 70 | 0 | 100 | 5 | 0 | 26624 | 15,888 |
| `k_mv9<12, 2>` | 68 | 0 | 98 | 0 | 0 | 12288 | 14,992 |
| `k_mv9<12, 1>` | 69 | 0 | 100 | 2 | 0 | 24576 | 14,804 |
| `k_mv9<11, 2>` | 68 | 0 | 100 | 25 | 0 | 11264 | 14,380 |
| `k_mv9<11, 1>` | 68 | 0 | 100 | 2 | 0 | 22528 | 13,780 |
| `k_mv9<10, 2>` | 66 | 0 | 98 | 0 | 0 | 10240 | 12,936 |
| `k_mv9<10, 1>` | 67 | 0 | 100 | 2 | 0 | 20480 | 12,752 |
| `k_mv9<9, 2>` | 65 | 0 | 100 | 23 | 0 | 9216 | 12,296 |
| `k_mv9<9, 1>` | 65 | 0 | 100 | 2 | 0 | 18432 | 11,736 |
| `k_mv9<8, 2>` | 64 | 0 | 98 | 0 | 0 | 8192 | 10,904 |
| `k_mv9<8, 1>` | 65 | 0 | 100 | 2 | 0 | 16384 | 10,720 |
| `k_mv9<7, 2>` | 64 | 0 | 100 | 23 | 0 | 7168 | 10,252 |
| `k_mv9<7, 1>` | 64 | 0 | 100 | 2 | 0 | 14336 | 9,692 |
| `k_lm9<16, 2>` | 82 | 0 | 94 | 0 | 0 | 16384 | 8,932 |
| `k_mv9<6, 2>` | 62 | 0 | 98 | 0 | 0 | 6144 | 8,840 |
| `k_lm9<16, 1>` | 81 | 0 | 90 | 0 | 0 | 32768 | 8,672 |
| `k_mv9<6, 1>` | 63 | 0 | 100 | 2 | 0 | 12288 | 8,656 |
| `k_lm9<15, 2>` | 79 | 0 | 94 | 0 | 0 | 15360 | 8,492 |
| `k_lm9<15, 1>` | 78 | 0 | 90 | 0 | 0 | 30720 | 8,232 |
| `k_lm9<14, 2>` | 77 | 0 | 94 | 0 | 0 | 14336 | 8,040 |
| `k_mv9<5, 2>` | 62 | 0 | 100 | 7 | 0 | 5120 | 7,948 |
| `k_lm9<14, 1>` | 76 | 0 | 90 | 0 | 0 | 28672 | 7,780 |
| `k_mv9<5, 1>` | 62 | 0 | 100 | 2 | 0 | 10240 | 7,648 |
| `k_lm9<13, 2>` | 75 | 0 | 94 | 0 | 0 | 13312 | 7,596 |
| `k_lm9<13, 1>` | 74 | 0 | 90 | 0 | 0 | 26624 | 7,336 |
| `k_lm9<12, 2>` | 73 | 0 | 94 | 0 | 0 | 12288 | 7,160 |
| `k_lm9<12, 1>` | 72 | 0 | 90 | 0 | 0 | 24576 | 6,888 |
| `k_mv9<4, 2>` | 60 | 0 | 98 | 0 | 0 | 4096 | 6,816 |
| `k_lm9<11, 2>` | 71 | 0 | 94 | 0 | 0 | 11264 | 6,712 |
| `k_mv9<4, 1>` | 60 | 0 | 92 | 0 | 0 | 8192 | 6,600 |
| `k_lm9<11, 1>` | 70 | 0 | 90 | 0 | 0 | 22528 | 6,440 |
| `k_lm9<10, 2>` | 69 | 0 | 94 | 0 | 0 | 10240 | 6,264 |
| `k_lm9<10, 1>` | 68 | 0 | 90 | 0 | 0 | 20480 | 5,992 |
| `k_lm9<9, 2>` | 67 | 0 | 94 | 0 | 0 | 9216 | 5,816 |
| `k_mv9<3, 2>` | 59 | 0 | 99 | 0 | 0 | 3072 | 5,792 |
| `k_mv9<3, 1>` | 60 | 0 | 100 | 2 | 0 | 6144 | 5,608 |
| `k_lm9<9, 1>` | 66 | 0 | 90 | 0 | 0 | 18432 | 5,544 |
| `k_lm9<8, 2>` | 66 | 0 | 94 | 0 | 0 | 8192 | 5,320 |
| `k_lm9<8, 1>` | 65 | 0 | 90 | 0 | 0 | 16384 | 5,048 |
| `k_lm9<7, 2>` | 63 | 0 | 78 | 0 | 0 | 7168 | 4,876 |
| `k_mv9<2, 2>` | 57 | 0 | 95 | 0 | 0 | 2048 | 4,768 |
| `k_lm9<7, 1>` | 62 | 0 | 74 | 0 | 0 | 14336 | 4,612 |
| `k_mv9<2, 1>` | 58 | 0 | 90 | 0 | 0 | 4096 | 4,556 |
| `k_lm9<6, 2>` | 61 | 0 | 94 | 0 | 0 | 6144 | 4,428 |
| `k_lm9<6, 1>` | 60 | 0 | 90 | 0 | 0 | 12288 | 4,160 |
| `k_lm9<5, 2>` | 59 | 0 | 78 | 0 | 0 | 5120 | 4,044 |
| `k_lm9<5, 1>` | 58 | 0 | 74 | 0 | 0 | 10240 | 3,804 |
| `k_mv9<1, 2>` | 51 | 0 | 94 | 0 | 0 | 1024 | 3,776 |
| `k_mv9<1, 1>` | 51 | 0 | 89 | 0 | 0 | 2048 | 3,560 |
| `k_lm9<4, 2>` | 58 | 0 | 93 | 0 | 0 | 4096 | 3,492 |
| `k_lm9<4, 1>` | 57 | 0 | 88 | 0 | 0 | 8192 | 3,240 |
| `k_lm9<3, 2>` | 55 | 0 | 86 | 0 | 0 | 3072 | 3,024 |
| `k_lm9<3, 1>` | 54 | 0 | 82 | 0 | 0 | 6144 | 2,772 |
| `k_lm9<2, 2>` | 54 | 0 | 69 | 0 | 0 | 2048 | 2,580 |
| `k_lm9<2, 1>` | 53 | 0 | 64 | 0 | 0 | 4096 | 2,332 |
| `k_lm9<1, 2>` | 51 | 0 | 66 | 0 | 0 | 1024 | 2,104 |
| `k_lm9<1, 1>` | 50 | 0 | 64 | 0 | 0 | 2048 | 1,880 |
| `k_lm9_y` | 17 | 0 | 21 | 0 | 0 | 0 | 768 |
| `k_mv9_y` | 15 | 0 | 21 | 0 | 0 | 0 | 544 |
| `k_mv9_step` | 3 | 0 | 11 | 0 | 0 | 0 | 72 |

