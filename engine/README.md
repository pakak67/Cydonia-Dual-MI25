# Cydonia Engine Bundle

`cydonia-engine.bundle` is an incremental git bundle over upstream [`vega-bench/ruby-gfx900`](https://github.com/vega-bench/ruby-gfx900) commit `bf79ba3dfa83c6241f5c762ed565e30eaa41311c` (a gfx900/MI25 fork of [`G0ldd1/ruby-gfx906`](https://github.com/G0ldd1/ruby-gfx906)).

It contains all verified dual-MI25 finalist branches (~130 KB total, without vendoring the base fork):

| Branch | Commit | Purpose |
|---|---|---|
| `recover/q4-safe` | `e7cf960` | Verified Qwen4-35B-A3B finalist (`hc4 + mtp-last + mtph`, P2P row split, QSA QG=24, up to 413 tok/s edit at 115 W) |
| `recover/p2p-short` | `1113f23` | Qwen4-35B-A3B F0 stability baseline (`G9_RS_P2P=2, G9_RS_P2P_LONG=0`) |
| `feature/muse-opt` | `aa59c9e` | Verified Muse Glimmer 1.5 30B finalist (`GEMM_MIN=384`, `KC=3328`, D4 overlapped DFlash2 draft + pinned top-K, D2b GQA-16) |
| `feature/muse-gguf` | `4bb35b9` | Muse Glimmer 1.5 30B base branch (tiled GQA-16, 2x FP16 chunked-K prefill GEMM, ConvArchive, zero-scratch pk) |
| `feature/muse-int4` | `d13e98d` | Opt-in Muse Glimmer 1.5 30B native INT4 decode kernels for dual gfx900 |

## Quickest way to build & run

From the repository root:
```bash
./serve.sh qwen4     # Qwen4-35B-A3B (recover/q4-safe) on http://127.0.0.1:8080
./serve.sh muse      # Muse Glimmer 1.5 30B (feature/muse-opt + DFlash2) on http://127.0.0.1:8080
```

## Manual git fetch

```bash
git clone https://github.com/vega-bench/ruby-gfx900 && cd ruby-gfx900
git bundle verify /path/to/cydonia/engine/cydonia-engine.bundle
git fetch /path/to/cydonia/engine/cydonia-engine.bundle 'refs/heads/*:refs/remotes/cydonia/*'
git checkout -b q4-safe cydonia/recover/q4-safe
```
