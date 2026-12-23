# Working on this engine (campaign branch hg9/trunk)

This is ruby-gfx900 at a pinned commit plus the changes that passed the campaign's gate. Target: two MI25 (gfx900), Qwen4-35B-A3B UD-Q4_K_XL with its MTP head, row split over both cards.

## Commands (on your PATH; run them inside your worktree)

| command | what it does |
|---|---|
| `hg9 build` | builds this tree in the ROCm 6.3.4 container, prints the compiler's errors |
| `hg9 quick [decode\|prefill\|both]` | this tree against trunk, one run each: pass times by width, prefill |
| `hg9 exact` | passes of 1 to 24 columns against one token at a time, greedy text against trunk |
| `hg9 ab` | one full benchmark pair, with the score |
| `hg9 kstats [FILE.hip]` | registers, spills, LDS and code size of the kernels that changed against trunk |
| `hg9 profile prefill\|decode\|parts` | kernel times of this tree |
| `hg9 gpu [-e K=V] [--max SECONDS] -- CMD` | any command in the container with the GPUs leased |
| `hg9 cpu -- CMD` | any command in the build container, no GPU |

`hg9/config.json` is the launch configuration (environment, server arguments). Setting a switch there is a change like any other.

Model paths: `run/models.json` in the package. Never start a container yourself.

## Map

- `src/models/qwen4-35b-a3b/`: `qwen4_rsplit.inc` (row-split FFN and exchanges), `qwen4_dec.inc` (decode), `qwen4_mixn.inc` (hyper-connection mixers), `qwen4_graph.inc` (command graphs), `qwen4_qsa.inc`, `qwen4_qsread.inc`, `qwen4_host.inc` (attention, host KV), `qwen4_batch.inc` (prefill).
- `src/models/qwen3.8-27b/`: `qwen35.hip` (the model class and GDN layers; it includes every `.inc`), `tsplit.inc` (cross-card exchange).
- `src/kernels/`: `mv_gfx900.hip` (matvecs), `g9_dot.h` (emulated int8 dot product), `gemm.hip`, `mmqk_pk.inc` (prefill).
- **`src/kernels/mv.hip` takes about an hour to compile** (one large file on one core). It is built again whenever it or a header it includes changes: `mv.h`, `g9_dot.h`, `mv_fast.inc`, `mv_mmq.inc`, `mmq_kq.inc`, `mv_row.inc`, `mv_wide.inc`, `src/core/device.h`, `src/core/repack.h`. Leave those alone unless your ticket is about them. New gfx900 matvecs go into `mv_gfx900.hip`. `qwen35.hip` with its `.inc` files takes minutes; everything unchanged comes from ccache.
- `src/core/`: `spec_ctl.h` (draft controller), `dgraph.h` (graphs), `fit.cpp` (memory).
- `tools/`: `g9-server.cpp`, `g9-gen.cpp`, `g9-vbench.cpp`, `g9-kld.cpp`.
- `docs/env.md`: every switch. `docs/dev/decode-graphs.md`: how graphs take per-step values.
- Branch `upstream-pin`: ruby-gfx906 2.1.3, for ports. Its `v_dot4` does not exist here.

## Rules

- Commit on your own branch only. `hg9/trunk` moves through the gate.
- A change that claims to be exact keeps the order of every floating-point operation.
- New paths get a switch and a line in `docs/env.md` with the measurement.
- Keep the license headers and the authors' notices (MIT).
