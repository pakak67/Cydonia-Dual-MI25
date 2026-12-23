# Cydonia Muse Glimmer 1.5 30B Engine Parts

Incremental git bundle and supporting test data for the three Muse Glimmer 1.5 30B engine branches (incremental over upstream `vega-bench/ruby-gfx900` commit `bf79ba3`, a gfx900 fork of `G0ldd1/ruby-gfx906`; includes the 4 campaign base commits up to `fb5aa18` without vendoring the base fork):

- `feature/muse-gguf` (`4bb35b9`) — tiled GQA-16 attention, 2x FP16 chunked-K prefill GEMM, ConvArchive, zero-scratch pk
- `feature/muse-int4` (`d13e98d`) — opt-in native INT4 decode kernels for dual gfx900
- `feature/muse-opt` (`aa59c9e`) — `GEMM_MIN=384`, `KC=3328`, D4 overlapped draft + pinned top-K, `prefill_topk`, DflCtl curve + fallback, D2b attention

Also included:
- `tests-muse/` — Muse Glimmer KLD test corpus (`wiki128.txt`) and reference logits (`wiki128.kldbase`)
- Optimization plan: [../research/GLIMMER-1.5-30B-PLAN.md](../research/GLIMMER-1.5-30B-PLAN.md)
- Verification & benchmark logs: `../results/recovery/glimmer-*.log` and `../results/recovery/muse-opt-*.log`

To inspect or fetch the branches into a fresh clone of `vega-bench/ruby-gfx900`:
```bash
git clone https://github.com/vega-bench/ruby-gfx900 && cd ruby-gfx900
git bundle verify /path/to/cydonia/muse-glimmer/muse-glimmer.bundle
git fetch /path/to/cydonia/muse-glimmer/muse-glimmer.bundle 'refs/heads/*:refs/remotes/muse/*'
git checkout -b muse-opt muse/feature/muse-opt
```

(Note: the 17 GB GGUF weights in `/home/user/models/muse-glimmer-1.5-30b/` are not included.)
