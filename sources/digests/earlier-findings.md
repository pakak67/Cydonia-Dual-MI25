# What earlier work in this project established

## Bytes one plain decode token must read (Qwen4-35B-A3B UD-Q4_K_XL)

About 3.25 GB. The controller recomputes this from the file (`results/ceilings.json`).

| part | type | GB | share |
|---|---|---:|---:|
| GDN projections | Q8_0 | 1.078 | 33 % |
| Routed experts | Q4_K and others | 0.644 | 20 % |
| Output head | Q6_K | 0.417 | 13 % |
| Hyper-connection mixers | float | 0.364 | 11 % |
| Attention and its indexer | | 0.316 | 10 % |
| Shared expert | | 0.134 | 4 % |
| GDN state, read and written | F32 | 0.126 | 4 % |
| Routers | | 0.084 | 3 % |
| KV, per-layer embeddings | | 0.087 | 3 % |

About 80 % is the dense path. The experts, which the quantization is named after, are a fifth.

## Ceilings on this rig (2 x 398.15 GB/s, 2 x 16.41 TFLOP/s)

| | tok/s |
|---|---:|
| Plain decode, every byte at the pure-read rate | 245 |
| With MTP at 78 % acceptance | 400 |
| With MTP at 90 % acceptance | 510 |
| Prefill, 5.99 GFLOP a token | 5,480 |
| Plain, if mixers and routers stay mirrored on both cards | about 215 |

With the dense path and the head at Q4_K the decode ceilings would rise by about 40 %; that needs the accuracy gate. No engine reaches a ceiling like this: there are latency, launches and exchanges. The best published Vega engines run near 45 to 50 % of it without drafts.

A tuned FP16 matmul reached 14.7 to 17.2 TFLOP/s on one MI25; llama.cpp's path reaches 3.45.

## HELIOS's own projections for Qwen4 on this rig

67.6 (one card) and 82.0 (two cards), upper bounds 84.8 and 112.1, with a layer pipeline and no tensor split; 20 to 32 weeks for its first phase. The fork already reports 110 without drafts on the same cards. See decision D-01.
