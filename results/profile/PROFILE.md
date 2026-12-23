# Profile of trunk 7e7ba3f0af2f (2026-12-19T10:05:10+00:00)

## Decode and check passes by part (`G9_PARTS=1`; graphs off, so slightly slower than a real pass)

```
parts: card 1, 1 columns, 22 passes, ms a pass 8.662:  mixers 2.079 (81)  gdn -0.011 (30)  attention -0.004 (10)  ffn 2.580 (40)  exchange 0.367 (40)  other 3.650 (80)  [event 4.5 us]
parts: card 1, 2 columns, 22 passes, ms a pass 10.753:  mixers 2.539 (81)  gdn -0.007 (30)  attention -0.002 (10)  ffn 3.683 (40)  exchange 0.458 (40)  other 4.082 (80)  [event 4.3 us]
parts: card 1, 3 columns, 22 passes, ms a pass 12.540:  mixers 2.965 (81)  gdn -0.004 (30)  attention -0.001 (10)  ffn 4.812 (40)  exchange 0.528 (40)  other 4.240 (80)  [event 4.3 us]
parts: card 1, 5 columns, 22 passes, ms a pass 15.056:  mixers 3.746 (81)  gdn -0.005 (30)  attention -0.002 (10)  ffn 5.867 (40)  exchange 0.512 (41)  other 4.938 (80)  [event 4.3 us]
parts: card 1, 8 columns, 22 passes, ms a pass 19.384:  mixers 4.432 (81)  gdn -0.002 (30)  attention -0.000 (10)  ffn 7.775 (40)  exchange 0.753 (41)  other 6.427 (80)  [event 4.2 us]
parts: card 1, 12 columns, 22 passes, ms a pass 23.834:  mixers 4.695 (81)  gdn 0.001 (30)  attention 0.001 (10)  ffn 10.111 (40)  exchange 0.851 (41)  other 8.176 (80)  [event 4.2 us]
parts: card 1, 16 columns, 22 passes, ms a pass 29.694:  mixers 5.374 (81)  gdn -0.014 (30)  attention -0.004 (10)  ffn 12.391 (40)  exchange 1.100 (41)  other 10.847 (80)  [event 4.7 us]
parts: card 1, 255 columns, 1 passes, ms a pass 2263.088:  mixers 195.848 (82)  gdn -0.083 (30)  attention -0.029 (10)  ffn -0.111 (40)  exchange 19.463 (161)  other 2047.999 (161)  [event 7.4 us]
parts: card 0, 1 columns, 22 passes, ms a pass 8.708:  mixers 2.028 (81)  gdn -0.010 (30)  attention -0.004 (10)  ffn 2.611 (40)  exchange 0.475 (40)  other 3.607 (80)  [event 4.4 us]
parts: card 0, 2 columns, 22 passes, ms a pass 10.719:  mixers 2.482 (81)  gdn -0.013 (30)  attention -0.004 (10)  ffn 3.677 (40)  exchange 0.525 (40)  other 4.051 (80)  [event 4.5 us]
parts: card 0, 3 columns, 22 passes, ms a pass 12.416:  mixers 2.864 (81)  gdn -0.020 (30)  attention -0.007 (10)  ffn 4.780 (40)  exchange 0.632 (40)  other 4.165 (80)  [event 4.7 us]
parts: card 0, 5 columns, 22 passes, ms a pass 15.057:  mixers 3.597 (81)  gdn -0.006 (30)  attention -0.002 (10)  ffn 5.918 (40)  exchange 0.625 (41)  other 4.925 (80)  [event 4.3 us]
parts: card 0, 8 columns, 22 passes, ms a pass 19.357:  mixers 4.444 (81)  gdn -0.005 (30)  attention -0.002 (10)  ffn 7.739 (40)  exchange 0.769 (41)  other 6.411 (80)  [event 4.3 us]
parts: card 0, 12 columns, 22 passes, ms a pass 23.744:  mixers 4.669 (81)  gdn -0.011 (30)  attention -0.003 (10)  ffn 10.074 (40)  exchange 0.970 (41)  other 8.045 (80)  [event 4.6 us]
parts: card 0, 16 columns, 22 passes, ms a pass 29.787:  mixers 5.529 (81)  gdn -0.007 (30)  attention -0.002 (10)  ffn 12.255 (40)  exchange 1.327 (41)  other 10.686 (80)  [event 4.4 us]
parts: card 0, 255 columns, 1 passes, ms a pass 2263.781:  mixers 176.522 (82)  gdn -0.048 (30)  attention -0.015 (10)  ffn -0.059 (40)  exchange 801.471 (161)  other 1285.909 (161)  [event 5.9 us]
```

## Matvecs by type and shape (`g9-vbench --mv`, microseconds by width)

```
(ks 16) q8_0 8192x260        v4  n  80    2.8 MB | 1: 33 2: 59>59 5: 101>101 8: 137>137 us
```

## Prefill of 2048 tokens, by kernel (rocprofv3, includes one warm run)

Total kernel time 7982.43 ms over both cards.

| kernel | card | calls | ms | us each |
|---|---|---:|---:|---:|
| `k_ts_xch<true, true>` | Agent 2 | 480 | 1147.773 | 2391.19 |
| `pkm::k_mmqk_lp<` | Agent 3 | 288 | 455.028 | 1579.96 |
| `pkm::k_mmqk_lp<` | Agent 2 | 288 | 447.945 | 1555.37 |
| `pkm::k_mmqk_lp<` | Agent 3 | 288 | 349.586 | 1213.84 |
| `pkm::k_mmqk_lp<` | Agent 2 | 288 | 345.171 | 1198.51 |
| `Cijk_Ailk_Bljk_HB_MT128x128x16_SN_AF0EM2_AF1EM1_AMAS3_ASAE01_ASCE01_ASEM2_BL1_BS1_DTLA0_DTLB0_EPS1_FL0_GLVWA8_` | Agent 3 | 180 | 271.849 | 1510.27 |
| `Cijk_Ailk_Bljk_HB_MT128x128x16_SN_AF0EM2_AF1EM1_AMAS3_ASAE01_ASCE01_ASEM2_BL1_BS1_DTLA0_DTLB0_EPS1_FL0_GLVWA8_` | Agent 2 | 180 | 263.162 | 1462.01 |
| `k_ts_xch<true, false>` | Agent 2 | 486 | 219.201 | 451.03 |
| `k_gdn_pf_scan_c<128, 256, 8, true>` | Agent 2 | 180 | 203.835 | 1132.42 |
| `k_gdn_pf_scan_c<128, 256, 8, true>` | Agent 3 | 180 | 203.76 | 1132.0 |
| `k_ts_xch<true, false>` | Agent 3 | 486 | 199.528 | 410.55 |
| `k_ts_xch<true, true>` | Agent 3 | 480 | 199.476 | 415.58 |
| `pkm::k_mmqk_lp6<16, 4>` | Agent 3 | 144 | 192.752 | 1338.55 |
| `pkm::k_mmqk_lp6<16, 4>` | Agent 2 | 144 | 190.023 | 1319.6 |
| `k_gemm_hk` | Agent 3 | 486 | 167.462 | 344.57 |
| `Cijk_Ailk_Bljk_HB_MT128x64x8_SN_AF0EM2_AF1EM1_AMAS3_ASAE01_ASCE01_ASEM2_BL1_BS1_DTLA0_DTLB0_EPS1_FL0_GLVWA4_GL` | Agent 3 | 252 | 162.708 | 645.67 |
| `k_gemm_hk` | Agent 2 | 486 | 159.024 | 327.21 |
| `Cijk_Ailk_Bljk_HB_MT128x64x8_SN_AF0EM2_AF1EM1_AMAS3_ASAE01_ASCE01_ASEM2_BL1_BS1_DTLA0_DTLB0_EPS1_FL0_GLVWA4_GL` | Agent 2 | 252 | 157.897 | 626.57 |
| `k_hcp_norm` | Agent 3 | 486 | 130.363 | 268.24 |
| `k_dq_q8v4` | Agent 3 | 2472 | 125.367 | 50.71 |
| `k_dq_q8v4` | Agent 2 | 2472 | 121.032 | 48.96 |
| `k_hcp_norm` | Agent 2 | 486 | 117.592 | 241.96 |
| `k_router_gemm<32, 32, true>` | Agent 3 | 240 | 108.957 | 453.99 |
| `k_router_gemm<32, 32, true>` | Agent 2 | 240 | 106.604 | 444.18 |
| `Cijk_Ailk_Bljk_HB_MT128x64x16_SN_AF0EM2_AF1EM1_AMAS3_ASAE01_ASCE01_ASEM2_BL1_BS1_DTLA0_DTLB0_EPS1_FL0_GLVWA4_G` | Agent 3 | 486 | 81.567 | 167.83 |
| `Cijk_Ailk_Bljk_HB_MT128x128x32_SN_AF0EM2_AF1EM1_AMAS3_ASAE01_ASCE01_ASEM2_BL1_BS1_DTLA0_DTLB0_EPS1_FL0_GLVWA8_` | Agent 3 | 60 | 79.646 | 1327.44 |
| `Cijk_Ailk_Bljk_HB_MT128x64x16_SN_AF0EM2_AF1EM1_AMAS3_ASAE01_ASCE01_ASEM2_BL1_BS1_DTLA0_DTLB0_EPS1_FL0_GLVWA4_G` | Agent 2 | 486 | 78.608 | 161.75 |
| `Cijk_Ailk_Bljk_HB_MT128x128x32_SN_AF0EM2_AF1EM1_AMAS3_ASAE01_ASCE01_ASEM2_BL1_BS1_DTLA0_DTLB0_EPS1_FL0_GLVWA8_` | Agent 2 | 60 | 77.353 | 1289.21 |
| `k_moe_out` | Agent 3 | 480 | 76.689 | 159.77 |
| `Cijk_Ailk_Bljk_HSS_BH_MT128x64x16_SE_AF0EM2_AF1EM1_AMAS3_ASAE01_ASCE01_ASEM2_BL1_BS1_DTLA0_DTLB0_EPS1_FL0_GLVW` | Agent 3 | 60 | 73.739 | 1228.99 |

## Decode without drafts, by kernel (includes the prompt)

Total kernel time 6.64 ms over both cards.

| kernel | card | calls | ms | us each |
|---|---|---:|---:|---:|
| `__amd_rocclr_copyBuffer` | Agent 2 | 287 | 2.267 | 7.9 |
| `__amd_rocclr_copyBuffer` | Agent 3 | 287 | 1.837 | 6.4 |
| `__amd_rocclr_fillBufferAligned` | Agent 3 | 293 | 1.54 | 5.26 |
| `__amd_rocclr_fillBufferAligned` | Agent 2 | 188 | 0.994 | 5.29 |

