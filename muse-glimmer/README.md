# Cydonia Muse Glimmer 1.5 30B Engine Parts

Incremental git bundle and supporting test data for the three Muse Glimmer 1.5 30B engine branches (incremental over base commit `fb5aa18` / `hg9/trunk`; does not vendor the base `ruby-gfx900` fork):

- `feature/muse-gguf` (`4bb35b9`) — tiled GQA-16 attention, 2x FP16 chunked-K prefill GEMM, ConvArchive, zero-scratch pk
- `feature/muse-int4` (`d13e98d`) — opt-in native INT4 decode kernels for dual gfx900
- `feature/muse-opt` (`aa59c9e`) — `GEMM_MIN=384`, `KC=3328`, D4 overlapped draft + pinned top-K, `prefill_topk`, DflCtl curve + fallback, D2b attention

Also included:
- `tests-muse/` — Muse Glimmer KLD test corpus (`wiki128.txt`) and reference logits (`wiki128.kldbase`)
- Optimization plan: [../research/GLIMMER-1.5-30B-PLAN.md](../research/GLIMMER-1.5-30B-PLAN.md)
- Verification & benchmark logs: `../results/recovery/glimmer-*.log` and `../results/recovery/muse-opt-*.log`

To inspect or fetch the branches into an engine clone that contains prerequisite commit `fb5aa18`:
```bash
git bundle verify muse-glimmer.bundle
git fetch muse-glimmer.bundle 'refs/heads/*:refs/remotes/muse/*'
```
> **Prerequisite note:** `muse-glimmer.bundle` is currently incremental over the local campaign trunk commit `fb5aa18` (`T-112: stage Qwen4 MTP prefill uploads`), which is **not** present in upstream `vega-bench/ruby-gfx900` (pinned at `bf79ba3` in `sources/SOURCES.lock.json`). Fetching this bundle into a stock upstream `ruby-gfx900` clone will fail until the bundle is regenerated from `bf79ba3` on the build host.

(Note: the 17 GB GGUF weights in `/home/user/models/muse-glimmer-1.5-30b/` are not included.)
