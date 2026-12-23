# ruby-gfx906 2.1.3 (upstream), main at a6a15b8

MIT, by G0ldd1. For MI50, MI60 and MI100 (gfx906 and gfx908), which have `v_dot4`. Branch `upstream-pin` in the engine repository.

A whole merge into the fork conflicts in 15 files, among them `qwen35.hip`, `tsplit.inc` and `qwen4_rsplit.inc`. Take single features.

## Speed work since the fork split off (measured upstream on two MI50)

| Commit | What | Upstream's gain | On gfx900 |
|---|---|---|---|
| f245ef0 | `rs_ffn5.inc`: `k_ffn` with row bases in SGPRs (`readfirstlane`) and less unrolling, so fewer spills and no reload inside the weight stream | plain 133.8 -> 139.8, MTP +3 to 4 % | the fork's `k_ffn` is a different, later kernel: take the technique, not the file |
| 9f2f84d, 53c6d11, f6160c8 | `rs_gdn.inc`: one head's state cut into 4 parts, 64 blocks instead of 16, exchange inside the kernel | 131.9 -> 134.6 | the fork still runs 16 blocks of 512 threads a card for one column. Its default sums partial outputs (`G9_RS_KO=1`), so the join inside the kernel does not apply |
| b9953d8 | `k_rsg_ver2`: the same for draft checks | MTP 4 prose +1.7 % | row split only (9271139): on one card its columns differ from `decode()` |
| 95af337 | `rs_p2p.inc`: rank B writes its halves and flags into A's VRAM | +0.6 / +1.3 % | needs `hipDeviceCanAccessPeer` and a 16 GB BAR; the sockets allow it here (3 GB/s measured) |
| a1c5286 | `G9_RS_BAL`: both host threads spin instead of yielding | evens out launch gaps | small and safe |
| ac293c6 | `G9_PF_ATT`: prompt attention reads keys a cache line at a time | prefill | branch `seed/pf-att` in this package: applied, compiles for gfx900, never run |
| a235e97 | `rs_pf.inc`: large exchanges go out and come in at once, in pieces | off upstream after testing | worth trying: GPU0 is on x8 here |
| 4d3f190 | `G9_PF_MMQ` | prefill | useless: that path needs `v_dot4` |

## Tried upstream, slower or wrong: do not repeat without a new idea

`G9_RS_FFN2` (112.7 against 132), `G9_RS_FFN3`, `G9_RS_OUT`, `G9_RS_HC`, `G9_RS_HC_FN`, `G9_RS_MTP_MOE`, `G9_RS_FOLD`, the D3 router and the D1 MTP mixer.
