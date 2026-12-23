# Baseline on this rig

The unmodified fork (`7e7ba3f0af2f`), measured 2026-12-19T10:06:41+00:00, median of three rounds.

| tok/s | baseline | ceiling | of ceiling |
|---|---:|---:|---:|
| decode, no drafts | 110.6 | 242.8 | 46 % |
| decode, code | 247.5 | 493.5 | 50 % |
| decode, prose | 151.9 | 389.7 | 39 % |
| decode, file edit | 441.5 |  |  |
| prefill, 0.5K prompt | 1,271 |  |  |
| prefill, 2K prompt | 1,404 | 5,479 | 26 % |
| prefill, 8K prompt | 1,369 | 5,479 | 25 % |

Milliseconds a pass by columns (trunk): 1: 9.04, 2: 11.13, 3: 12.86, 5: 15.19, 8: 19.29, 12: 23.71
KLD against llama.cpp: decode 0.02753 (top-1 91.50 %), prefill 0.03089 (top-1 91.54 %). GSM8K baseline 97.0 %.

Passes of 1 to 24 columns equal one token at a time: yes (10 widths, 0 columns differ).
Greedy replies repeat over three starts: yes. KLD repeats: yes.

## Cards

- hip_index 0, bdf 0000:06:00.0, cus 64, numa 0, vram_gib 15.984, visible_vram_gib 15.984, path_width 8, path_gts 8.0, vbios 113-D0513300-C104, power_cap_w 150, power_cap_max_w 260
- hip_index 1, bdf 0000:09:00.0, cus 64, numa 0, vram_gib 15.984, visible_vram_gib 15.984, path_width 16, path_gts 8.0, vbios 113-D0513300-C104, power_cap_w 150, power_cap_max_w 260

Launch configuration: `run/engine/hg9/config.json`. Power cap: at most 170 W a card, never raised by the campaign.
