# MI25 recovery results, 21 December 2026 UTC

Fallback `122e279` (`fix/mi25-stability`), trunk (`fb5aa18`), and the deployed release symlink remain unchanged pending the final owner-supervised 4-hour mixed Qwen Code soak across two cold boots. Both cards ran capped at 115 W with `mi25-watchdog` active, `/var/lib/study/HALT` clear, and `hg9-campaign` stopped and disabled (`enabled=disabled`). No automatic promotion.

## Champion Candidate (`f0` / `recover/p2p-short`, commit `1113f23`)

- **Code base:** `122e279` (`fix/mi25-stability`: staged MTP uploads + `1339ea4` bidirectional exchange slot-reuse fix) + `c0abddf` (T-178 symmetric P2P exchanges, `rs_p2p.inc`).
- **Configuration (`run/wt/recover-p2p-short/hg9/config.json`):** `G9_RSPLIT=1,0`, `G9_RS_P2P=2`, `G9_RS_P2P_LONG=0`, `G9_KV_HOST=1`, `G9_QSA_QG=24`, `--mtp auto`, `--ctx 196608`.
- **Binary:** Verified `run/wt/recover-p2p/build/bin/g9-server` (SHA-256 manifest in `results/recovery/build-p2p-c0abddf/sha256`), using 3.0 MiB/card uncached VRAM for symmetric decode P2P while keeping long prefill exchanges in pinned host memory.

## Link Recovery & Hardware Verification (`s01`)

Before cold-reboot maintenance (`link-01`), card `09:00.0` (Slot 1, `00:03.0` → `07:00.0`) was stuck at Gen3 x1 (0.881 / 0.848 GB/s H2D/D2H) with `LaneErr` across lanes 0–15.

After owner cold reboot and disabling `hg9-campaign`, the loaded 32 MiB HIP copy probe (`link-s01.log`, `link-s01/monitor.jsonl`) verified full PCIe widths under load across 24/24 samples with zero AER deltas and zero kernel faults:
- **`0000:06:00.0` (Gen3 x8 upstream / x16 endpoint):** H2D **6.943 GB/s**, D2H **7.226 GB/s**
- **`0000:09:00.0` (Gen3 x16 end-to-end):** H2D **13.791 GB/s**, D2H **14.299 GB/s** (~16× recovery)

Note for second cold boot: `mi25-caps.service` booted `0000:06:00.0` at 140 W (`09:00.0` at 115 W); `06:00.0` was lowered to 115 W prior to `s01 probe`. Confirm `mi25-caps.service` caps both cards at 115 W before the second soak boot.

## Staged Gate Progression (`a → f → f0`)

All stages ran one at a time under `recovery/supervised.py` with `RECOVERY_STRICT=1`, 115 W caps, per-tick PCIe width/speed enforcement, and before/after AER & `journalctl` fault checks. Every stage completed with **0 AER changes** and **0 GPU faults**:

| Stage | Configuration | `s01-*-boundary` | Notes |
|---|---|---|---|
| `a` | Layer fallback `1,0:23`, `--mtp auto` (`122e279`) | **PASS** (59 s) | Weight load on `09` fell 17.4 s → 3.9 s; repeat/extend/rewind all reused 548 |
| `b` | Row `1,0`, `G9_Q4_GRAPH=0`, `G9_HC_PF=0`, `--mtp 0` | **PASS** (60 s) | Plain decode 107–112 tok/s (~2× layer) |
| `c` | Row `1,0`, `G9_Q4_GRAPH=0`, HC prefill on, `--mtp 0` | **PASS** (57 s) | `27823` prefill 25.51 s → 22.86 s |
| `d` | Row `1,0`, HC prefill + decode graphs, `--mtp 0` | **PASS** (57 s) | 12/12 exact SHA parity vs `c`; plain 112.5–113.7 tok/s |
| `e` | Row `1,0`, HC + graphs + `--mtp auto` | **PASS** (60 s) | 12/12 exact SHA parity vs `c`/`d` |
| `f` | `e` + `G9_RS_P2P=2` (`c0abddf`, `LONG=1`) | **PASS** (60 s) | Symmetric P2P (`1->0 1, 0->1 1`), 19.3 MiB/card uncached VRAM; 12/12 SHA parity |
| `f0` | `f` + `G9_RS_P2P_LONG=0` (`1113f23`) | **PASS** (60 s) | Symmetric P2P, 3.0 MiB/card uncached VRAM; 12/12 SHA parity |

## Automated Correctness Gates on Champion `f0` (and `f`)

| Gate | Stage `f` (`c0abddf`) | Champion `f0` (`1113f23`) |
|---|---|---|
| `boundary` (512–27823, repeat/extend/rewind, sampled) | **PASS** (12/12 parity) | **PASS** (12/12 parity) |
| `widths` (1–24 bit-exact check) | **PASS** (24/24, 0 diffs) | **PASS** (24/24, 0 diffs) |
| `kld` decode (vs `baseline_kld` 0.027525 / 91.503%) | **PASS** (`0.027525 / 91.503%`, Δ=0) | **PASS** (`0.027525 / 91.503%`, Δ=0) |
| `kld` prefill (vs `baseline_kld` 0.030889 / 91.536%) | **PASS** (`0.030889 / 91.536%`, Δ=0) | **PASS** (`0.030889 / 91.536%`, Δ=0) |
| `gsm` (GSM8K-200 vs 97.0% baseline) | **PASS** (97.0%, 0 lost / 0 won) | **PASS** (97.0%, 0 lost / 0 won) |
| `extended` (49151–196480 ctx) | **PASS** (`196480` in 209.0 s, 195.5 tok/s) | **PASS** (`196480` in 207.4 s, 195.0 tok/s, 7/7 SHA match `f`) |
| Sustained thermal ceiling (`extended`, 971–981 samples) | `06`: 43/51/49 °C, `09`: 48/60/56 °C | `06`: 43/51/49 °C, `09`: 49/61/56 °C |

## Interleaved ABBA Speed Scorecards & Candidate Screening

All ABBA comparisons ran chronologically on the same boot (`s01`) with **0 output differences** across all 25 prompts:

1. **Stage `e` vs Stage `f` (`s01-e-full-r2a1`, `s01-f-full-r2b1`, `s01-f-full-r2b2`, `s01-e-full-r2a2`):**
   - **PASS (`+0.58%`, SE `0.23%`):** `plain` +1.06%, `code` +1.90%, `prose` +1.82%, `edit` +0.37%, `pp512` -0.49%, `pp2048` -0.77%, `pp8192` -0.79%.
2. **Stage `f` vs Champion `f0` (`s01-f-full-h1a1`, `s01-f0-full-h1b1`, `s01-f0-full-h1b2`, `s01-f-full-h1a2`):**
   - **PASS (`+0.65%`, SE `0.10%` — 6.6× SE):** `pp512` **+1.52%**, `pp2048` **+1.87%**, `pp8192` **+1.43%** while retaining full P2P decode (`plain` -0.05%, `code` -0.07%, `prose` +0.13%, `edit` -0.14%).
3. **Final Head-to-Head ABBA — Layer Fallback `a` (`122e279`) vs Champion `f0` (`1113f23`) on repaired x16 (`s01-a-full-fin1`, `s01-f0-full-fin1`, `s01-f0-full-fin2`, `s01-a-full-fin2`):**
   - **PASS (`+75.87%` weighted geometric speedup, SE `0.09%`):** `plain` **+82.9%** (57.8 → 105.7), `code` **+140.1%** (100.1 → 240.4), `prose` **+123.0%** (66.1 → 147.5), `edit` **+220.7%** (128.9 → 413.4), `pp512` **+64.0%** (696.0 → 1141.6), `pp2048` **+32.5%** (912.7 → 1209.0), `pp8192` **+6.3%** (1075.5 → 1142.8).
   - **24-width latency speedup (`a` → `f0`):** width 1: `17.30 → 9.46 ms` (1.83×), width 4: `35.06 → 15.38 ms` (2.28×), width 6: `45.89 → 17.07 ms` (2.69×), width 8: `57.70 → 20.38 ms` (2.83×), width 12: `82.98 → 25.38 ms` (3.27×), width 24: `165.13 → 43.57 ms` (3.79×).
   - *(15 text differences between `a` and `f0` reflect expected row-split `G9_RS_KO=1`/`G9_TS_F16=2` sum order, verified 0.000000 KLD delta and 97.0% 0-lost GSM8K-200; within row-split `e`/`f`/`f0`, output differences are 0/25.)*

## Boot 1 Real Qwen Code Soak (`results/recovery/soak-boot1/summary.json`)
- **Duration:** 50.57 min live interactive Qwen Code (`127.0.0.1:8080`, `ctx 196608`, `mtp 6`, sampled).
- **Throughput:** **221 turns**, **224,926 tokens generated**, **181.91 tok/s** overall weighted decode rate (**331.5 tok/s** peak turn), **164,057 tokens** max prompt context exercised with multiple compactions and prefix reuses.
- **Health:** **0 kernel faults**, **0 AER changes**, continuous Gen3 x16 (`09`) / x8 (`06`), max live temps ≤56 °C mem.

| Metric (tok/s) | Layer Fallback (`122e279`) | 115 W Target | Stage `e` (Host Row) | Stage `f` (`P2P=2`) | **Champion `f0` (`P2P=2, LONG=0`)** |
|---|---:|---:|---:|---:|---:|
| `plain` | 56.65 | 100 | 104.6 | 105.1–105.7 | **105.1** |
| `code` | 99.24 | 210 | 235.9 | 240.4 | **240.2** |
| `prose` | 65.27 | 130 | 144.8 | 147.4 | **147.5** |
| `edit` | 128.91 | 350 | 409.7 | 411.2–413.2 | **412.7** |
| `pp512` | 677.34 | — | 1137.4 | 1128.7–1131.9 | **1145.8** |
| `pp2048` | 877.16 | 1250 | 1207.2 | 1194.5–1197.9 | **1216.9** |
| `pp8192` | 1018.62 | 1250 | 1143.0 | 1131.4–1133.9 | **1147.6** |

*(Note: 115 W power cap limits sustained prefill clocks to ~1070–1120 MHz vs 140–150 W historical campaign baseline; all four decode targets are exceeded by +5% to +18%.)*

### Ruled-Out Candidates (All Passed Boundary with 0 Faults, Screened on `s01`)
- **`dec01` (`G9_RS_BAL=1`, `30c4b46`):** flat/slightly slower vs `e` (`code` 234.16 vs 234.72, `edit` 404.80 vs 407.36).
- **`dec02` (`G9_RS_FFM_W=1`, `2ee119c`):** flat vs `e` at 115 W (`code` 234.76 vs 234.72, `prose` 145.75 vs 145.36, `edit` 406.59 vs 407.36).
- **`rate` (`G9_SPEC_RATE=1`, `3870f62`) & `rate115` (`f3f088f` with measured 115 W 24-width table):** regressed `edit` by -3.2% to -3.7% (`394.3` / `392.4` vs `407.4`) and trailed `e` on `prose` and `code` under the 115 W table; default `DraftStop` (`depth 6`) wins cleanly.

## Harness Fixes Landed During Recovery
- `recovery/trial.py`: flag-based `--mtp` parsing + `expected_mtp_depth()` (`23` for `G9_SPEC_RATE=1`, `4` for `G9_MTP_JOINT=0`, `6` for default `auto`), reject `--mtp auto` + `G9_SPEC_ADAPT`, and `wait_vram_idle()` (< 32 MiB/card) after `g9-vbench` to prevent KFD deferred-release races (`s01-f-full-ab1` root cause).
- `recovery/validate.py`: accept `g9-kld` exit code `0`/`2` (its built-in `<= 0.01` gate trips on baseline) while enforcing `forge.bench.judge_kld()`.
- `recovery/report.py`: support 1-round (4-dir) and 2-round (8-dir) ABBA comparisons and emit `se` and `pairs`.
- `recovery/supervised.py`: added owner-approved `--yes` flag plus config-only `f0` and `rate115` stages reusing verified parent binaries/manifests.

## Remaining Release Gate (Owner Action)

Before promoting `1113f23` (`f0`) to trunk or updating `run/release/current`:
1. Confirm `mi25-caps.service` caps both `06:00.0` and `09:00.0` at 115 W across cold boots.
2. Run **4 hours of mixed real Qwen Code workloads across two cold boots** on `f0` (`recover/p2p-short`) with `mi25-watchdog` active, verifying Gen3 x16 (`09`) / ≥x8 (`06`) after each boot, zero AER changes, and zero GPU faults.
3. Retain unmodified `122e279` as fallback until all soak criteria pass.
