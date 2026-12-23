# HW_SDMA — T-143: SDMA event-wait behavior for 2-16 MiB two-stream exchanges

**Status: BLOCKED — no GPU run, no measurement taken.** Snapshot 2026-12-21 01:50-01:52 UTC.
T-143's "how" begins "After HALT is cleared and the health audit passes". `/var/lib/study/HALT` is
still latched (`2026-12-20T05:11:53Z 0000:09:00.0 mem unreadable`), so no `hg9 gpu` lease can or may
start (`forge/gpu.py:401-403`; `docs/directive.md:5,11,29,37,39`). No GPU program, `rocminfo`, HIP
query, microbench or engine change was run by this ticket.

What this file contains: (1) the blocker and read-only state, (2) why the existing evidence does not
answer the event-wait question, (3) the pre-registered expectation and decision rules for the
measurement, (4) the exact bounded protocol and case matrix to run after HALT clears. The required
2/8/16 MiB measured table is **not filled** — every cell is blocked, not zero.

## 1. Blocker and read-only snapshot (01:50-01:52 UTC)

```
$ date -u
Mon Dec 21 01:52:08 AM UTC 2026
$ stat -c '%n size=%s mtime=%y owner=%U' /var/lib/study/HALT; cat /var/lib/study/HALT
/var/lib/study/HALT size=49 mtime=2026-12-20 05:11:53.470176076 +0000 owner=root
2026-12-20T05:11:53Z 0000:09:00.0 mem unreadable
$ head -8 run/STATUS.txt
HELIOS-G9 campaign, 2026-12-21T01:51:03+00:00
...
WARNING    gpu_halt: 2026-12-20T05:11:53Z 0000:09:00.0 mem unreadable. All GPU work waits until you remove /var/lib/study/HALT
$ ls -A /sys/class/kfd/kfd/proc/        # empty
$ cat run/gpu.want                      # gate DEC-01
$ tail -1 run/gpu-hours.jsonl
{"t": "2026-12-20T05:11:54+00:00", "label": "gate CFG-06", "s": 184.3, "agent": null}
$ ls run/gpu.lease.json                 # absent
$ tail -2 run/logs/owner-recovery.log
2026-12-20T05:08:49Z archived /var/lib/study/HALT -> /var/lib/study/HALT.cleared-20261220T050849Z
2026-12-20T05:08:55Z hg9-campaign.service is active
$ uptime -s; uptime
2026-12-20 20:34:27
 01:51:21 up  5:16,  0 users,  load average: 19.60, 12.66, 6.58
```

The host booted at 2026-12-20 20:34:27 UTC (after the 09:31 boot in `docs/spec.md:13`); HALT
persisted across that boot and no owner-recovery event exists after 05:08:55. Journal for this boot
shows `mi25-watchdog` started and `hg9-root runtime-pm 0000:06:00.0 on` / `0000:09:00.0 on` at
20:36:38 (`journalctl -b 0`), and the campaign resumed 20:36:42 with the halt flag.

| read-only check | value at 01:50-01:52 UTC | source |
|---|---|---|
| HALT | present, root 49 B, `2026-12-20T05:11:53Z 0000:09:00.0 mem unreadable` | `/var/lib/study/HALT` |
| watchdog / lease | no KFD holder; no `run/gpu.lease.json`; `run/gpu.want` = `gate DEC-01`; last lease 2026-12-20T05:11:54 gate CFG-06 | sysfs, `run/gpu-hours.jsonl` |
| card0 `0000:06:00.0` (hwmon3) | edge 15 C, junction 15 C, mem 19 C; cap 140 W; pwm1=24, fan1=0 | `/sys/class/drm/card0/device/hwmon/hwmon3` |
| card1 `0000:09:00.0` (hwmon4) | edge 15 C, junction 16 C, mem 19 C; cap 115 W; pwm1=24, fan1=0 | `/sys/class/drm/card1/device/hwmon/hwmon4` |
| GPU0 link chain | `00:02.2` 8/8, `04:00.0` 8/16, `05:00.0` 16/16, `06:00.0` 16/16 -> min x8 | `/sys/bus/pci/devices/*/current_link_width` |
| GPU1 link chain | `00:03.0` **1**/16, `07:00.0` **1**/16, `08:00.0` 16/16, `09:00.0` 16/16; all 8.0 GT/s | same; **anomaly also recorded in `results/HW_MEMORY.md` §2/§7 at 01:36:56 UTC** |

The GPU1 x1/16 reading on the root port and switch upstream port is an unresolved health anomaly
(previous audits read x16 end-to-end). It is a prerequisite for the card1 x16 half of T-143: the
post-HALT health query/audit must establish the width under load before card1 is reported as x16.

## 2. Why existing evidence does not answer the question

The conflict is between an unsourced warning and a narrow test:

| source | what it says | scope / limitation |
|---|---|---|
| `sources/digests/rig-facts.md:39` | "SDMA copies that wait on another stream's event crawl. Use kernel copies, or copies that wait on nothing." | no citation in rig-facts; not measured on this rig in the report |
| upstream commit `1749b3b` (2026-12-09, G0ldd1), `src/core/device.h:15-18` | "ROCm sends a host-device copy over 16 KB through the SDMA engine, which stalls a busy stream ~2 ms (the PLE rows of a step with 3+ columns)"; sets `GPU_FORCE_BLIT_COPY_SIZE=64` | upstream claim; no size/card/mode table; not a two-stream event-wait measurement |
| `research/R12.json` findings[4]; `run/scratch/R12/new/out3_base.txt:12-26` | on 7.14: after a 142 us spin kernel, same-stream H2D copy adds 4.9/5.9/7.2/8.9/15.2/156.7 us at 8/16/24/32/64 KiB/1 MiB; a copy on another stream overlaps the spin (delta 0.1/2.6/25.6 us at 32/64 KiB/1 MiB total); "No ~2 ms SDMA stall was reproduced" | single-card, one H2D copy, <=1 MiB, no cross-stream event wait, not a 2-16 MiB two-way exchange |
| `research/R12.json` findings[14]; `run/scratch/R12/new/out_base_b.txt:113,115` vs `out_sdmaoff.txt:113,115` | default SDMA is correct: `HSA_ENABLE_SDMA=0` slows 1 MiB H2D 159.5 -> 209.1 us and 16 MiB 6.929 -> 5.695 GB/s | 7.14 measured; no event-wait test |
| `run/scratch/R09/pcie_r09b.hip:130-143`, `pcie_r09b.out:9-10` | copy engine H2D+D2H 2 MiB each way: card0 0.338 ms = 6.21 GB/s each way; card1 0.210 ms = 9.99 GB/s each way | **two independent streams s1/s2, no events, no dependency**, single card at a time, only 2 MiB; not an event-wait mode |
| `run/scratch/R09/pcie_r09.out:33,36,37`, `pcie_r09c.out:1-7` | k_ts_xch baseline: 2 MiB fp16 each way 0.387 ms = 5.42 GB/s (8 blocks 0.365 ms; r09c default pc=1024 0.435 ms, 8 blocks 0.368 ms); 4 MiB fp32 each way 0.678 ms = 6.19 GB/s; 8 MiB fp32 each way 1.343 ms = 6.25 GB/s | two-card synchronized exchange; no 16 MiB row; R09 buffer slot is 8 MiB (`TSL_FLOATS = 1<<21` floats, `pcie_r09.hip:21-23`), so 16 MiB each way needs a larger buffer |
| `run/scratch/R09/pcie_bench.out:7-14` | 64 MiB copy engine per card: H2D/D2H 6.92/7.12 GB/s card0, 13.81/14.21 card1; H2D+D2H at once 6.46 GB/s each way card0, 10.46 card1 | independent streams, no events, single card at a time, 64 MiB |
| `run/engine/src/models/qwen4-35b-a3b/qwen4_rsplit.inc:1123-1148` | `G9_RS_DMA` is read only inside `TsComm::join` (`:1133`): copy-engine branch issues `hipMemcpyAsync(..., s)`, `k_rs_join`, `hipMemcpyAsync(..., s)` all on the same stream `s` (no cross-stream event wait) | default Qwen4 row split exchange is `k_ts_xch`/`k_ts_suml` (`tsplit.inc:153-215`); `TsComm::join` is not on that default path (`reviews/ADJUDICATION.md:81`; `docs/spec.md:103`) |
| `run/state/events.jsonl:163`; `reviews/ADJUDICATION.md:351-355` | CFG-02 `G9_RS_DMA=32` owner-quarantined after illegal memory access reported at `qwen4_host.inc:319` (now `q4_stage` `hipEventSynchronize(pin_ev_)` at `qwen4_host.inc:311-320`) and GPU reset/HALT 2026-12-19T21:50Z; "do not retest copy-engine before T-143 audits SDMA" | causal chain for G9_RS_DMA unproven in source (flag is read only in join); quarantine remains in force |

Arithmetic of the capped gain: the only directly comparable pair is card0 (x8 limiting card) at
2 MiB, 0.338 ms copy-engine two-independent-stream vs 0.387 ms `k_ts_xch`, `1 - 0.338/0.387 = 12.7 %`;
saving 0.049 ms per 2 MiB exchange. At 160 layer exchanges of 2 MiB each way per 1,024-token
chunk (320 MiB each way per chunk; `run/scratch/R09/make_out.py:48,178`), `0.049 x 160 = 7.84 ms/chunk`
(~1.1 % prefill speed, ~0.4 % score cap; `reviews/ADJUDICATION.md:81`; `docs/spec.md:103`). At 8 MiB the measured `k_ts_xch` is already
6.25 GB/s each way vs 64 MiB copy-engine 6.46 GB/s each way on card0; the copy-engine advantage at
8/16 MiB is therefore expected to be much smaller (derived from those two measured rates, not a
measurement of the 8/16 MiB cases).

**Unresolved by all of the above:** whether a 2, 8 or 16 MiB copy that waits on another stream's
event hangs, times out, or crawls (e.g. adds ~2 ms or more per exchange), on either card, and
whether the copy engine beats `k_ts_xch` at 8/16 MiB. That is the T-143 measurement.

## 3. Pre-registered expectation and decision rules (stated before measuring)

Expected (guess, based on the rates above):
- 2 MiB copy-engine no-dependency on card0 ~0.31-0.34 ms (6.2-6.9 GB/s each way); card1 ~0.21 ms
  (9.99 GB/s each way) if the link is really x16. Stream-internal serialized H2D then D2H should
  be ~0.55-0.65 ms card0 (one way each at 6.90/7.08 GB/s) and ~0.30-0.35 ms card1.
- 8/16 MiB no-dependency should scale toward the 64 MiB rates: card0 ~1.3/2.6 ms (6.46 GB/s each
  way), card1 ~0.80/1.60 ms (10.46 GB/s each way); `k_ts_xch` ~1.34 ms at 8 MiB and ~2.7 ms at
  16 MiB (6.25 GB/s each way extrapolated), so card0 copy-engine gain at 8/16 MiB may be near zero.
- Event-wait mode: if rig-facts:39 is right for large copies, the event-wait case will be >=2 ms
  slower than no-dependency (or hit the 30 s timeout / leave a hung KFD process); if the warning
  only applied to old stacks or tiny copies, event-wait will match no-dependency within noise.

| outcome of the planned run | meaning for T-109 / PF-03 / CFG-02 |
|---|---|
| event-wait <= no-dep within noise, no timeout, both cards | warning not reproduced at 2-16 MiB on 7.14; event-synchronized two-stream copy engine is usable for T-109, still capped ~0.4 % score and needs bounded waits (T-161) + exactness checks |
| event-wait crawls (>=2 ms extra or >~1.2x no-dep) or hangs/timeout | rig-facts:39 confirmed for large event waits; T-109 must avoid copies that wait on another stream's event (use copies waiting on nothing / kernel xch / event-free handshake with bounded deadline); keep CFG-02 quarantined |
| copy engine ~= `k_ts_xch` at 8/16 MiB, faster only at 2 MiB | no large-size copy-engine gain; value of T-109 stays limited to the ~2 MiB layer-exchange case (~0.4 % cap), not bulk 16 MiB exchanges; PF-03 stays dropped |
| GPU1 link is still x1 (or not x16) | stop / do not report card1 as x16; health anomaly must be resolved by owner/T-140 before card1 measurement |

## 4. Required table (blocked — to be filled by the post-HALT run)

Columns are "each way" payload bytes. `ms` = per-exchange time, `GB/s` = payload bytes per second per
direction, outcome = OK / HANG(timeout 30 s) / CRAWL. Every cell below is **NOT MEASURED (HALT)**.

| MiB each way | card (link) | k_ts_xch baseline | copy: no dependency | copy: stream-internal | copy: event wait on another stream | outcome |
|---:|---|---|---|---|---|---|
| 2 | card0 (x8) | NOT MEASURED; existing two-card kernel 0.387 ms / 5.42 GB/s (`pcie_r09.out:33`) | NOT MEASURED; existing single-card no-event 0.338 ms / 6.21 GB/s (`pcie_r09b.out:9`) | NOT MEASURED | NOT MEASURED | blocked |
| 8 | card0 (x8) | NOT MEASURED; existing two-card kernel 1.343 ms / 6.25 GB/s (`pcie_r09.out:37`) | NOT MEASURED | NOT MEASURED | NOT MEASURED | blocked |
| 16 | card0 (x8) | NOT MEASURED | NOT MEASURED | NOT MEASURED | NOT MEASURED | blocked |
| 2 | card1 (x16) | NOT MEASURED; same two-card exchange 0.387 ms / 5.42 GB/s | NOT MEASURED; existing single-card no-event 0.210 ms / 9.99 GB/s (`pcie_r09b.out:10`) | NOT MEASURED | NOT MEASURED | blocked |
| 8 | card1 (x16) | NOT MEASURED; same two-card exchange 1.343 ms / 6.25 GB/s | NOT MEASURED | NOT MEASURED | NOT MEASURED | blocked |
| 16 | card1 (x16) | NOT MEASURED | NOT MEASURED | NOT MEASURED | NOT MEASURED | blocked |

Temperatures and timeouts for every case: **none logged — no case ran.** Each case in the planned
run must carry its own `timeout 30 s`, print exit code / outcome, and log edge/junction/mem temps
before and after; stop on the first timeout, error or temp at 77/82/92 C (mem/edge/junction).

## 5. Exact post-HALT protocol (for the follow-up)

Only after the owner clears HALT (`run/recover-and-resume.sh`), the bounded `./hg9 gpu --max 120`
device query passes, and T-140's health audit reports safe, including both card link widths under
load and both copy rates at the current caps:

1. **Compile on CPU first** (no GPU lease): build a microbench (adapt `run/scratch/R09/pcie_r09b.hip`
   copy-engine loop and `pcie_r09.hip` `k_ts_xch` kernels). Enlarge the host slots to >=16 MiB each
   way (`TSL_FLOATS >= 4<<20` floats if using fp32 `k_ts_xch`; R09's 8 MiB slot is too small for
   16 MiB). Keep `GPU_FORCE_BLIT_COPY_SIZE=64` as in the engine if testing engine runtime env; sizes
   >=2 MiB go through SDMA regardless of the 64 KiB blit threshold.
2. **Run under `hg9 gpu --max 300` only**, one mode at a time, one case per `timeout -k 5 30`:
   `timeout -k 5 30 ./sdma_bench <size_mib> <card> <mode>`; record exit code 124 as HANG and stop
   the lease immediately; do not continue a mode after a hang or trip. Log hwmon temps before/after
   each case and confirm `/sys/class/kfd/kfd/proc` is empty between cases.
3. Cases: sizes 2, 8, 16 MiB each way; card0 and card1; modes:
   - `xch`: `k_ts_xch` two-card baseline (fp32 or fp16 payload matched to bytes each way, blocks=16
     and 8 if time permits).
   - `copy-nodep`: per card, pinned host buffer; two non-blocking streams, H2D on s1 and D2H on s2
     issued concurrently, no events, no dependency; R reps with one sync at the end, per-exchange
     time = elapsed/R. Also run both cards concurrently on separate buffers as a supplemental
     contention check.
   - `copy-internal`: one stream per card; H2D then D2H in stream order (serialized), same R/sync
     timing; also note the copy-after-busy-kernel case (optional 142 us spin kernel same stream,
     matching R12#4).
   - `copy-event`: two streams per card; H2D on s1, `hipEventRecord(ev, s1)`, `hipStreamWaitEvent(s2, ev)`,
     D2H on s2; measure (a) one-way chain per rep and (b) cyclic s1->s2->s1 event ping-pong per rep
     (record ev1 on s1 after H2D, s2 waits ev1 and does D2H, record ev2 on s2, s1 waits ev2 before
     next H2D). Report both; either one hanging/crawling answers the question.
4. Useful warm cases: 2 MiB warmup before timing; R = 100 for 2 MiB, 50 for 8 MiB, 20 for 16 MiB
   (at the expected ~2.6 ms/rep for 16 MiB on card0 full duplex, 20 reps is ~52 ms, far below the
   30 s timeout; wrap every case in the timeout regardless).
5. Write measured ms, GB/s each way, timeout/outcome, temps and link-width/cap snapshot into the
   table above; then apply the §3 decision rules to T-109/PF-03/CFG-02.

## 6. Conclusion for T-109 / PF-03 / CFG-02

- **Event-wait behavior remains unresolved.** No 2/8/16 MiB copy-engine event-wait measurement
  exists on this rig; R12#4 tested only <=1 MiB in-stream/independent copies and R09 measured only
  two-independent-stream 2 MiB copy-engine and two-card `k_ts_xch`.
- **PF-03 is already dropped** (`reviews/ADJUDICATION.md:81`): `TsComm::join` is not on the default
  Qwen4 row split path and `k_ts_xch` already overlaps out/in. Do not revive it.
- **T-109 stays capped near +0.4 % score** and waits on this measurement plus bounded waits
  (T-161). Do not implement or retest a copy-engine path (including CFG-02 `G9_RS_DMA`) until the
  follow-up table exists. Conservative interim rule: treat event-wait SDMA copies as forbidden
  (rig-facts:39) and use copies waiting on nothing or kernel copies; this is a safety default, not
  a measured conclusion.
- **GPU1 link anomaly:** root port `0000:00:03.0` and bridge `0000:07:00.0` read x1/16 idle at
  01:51 UTC (same as `results/HW_MEMORY.md` at 01:36); endpoint `09:00.0` reports x16/16. The
  health audit / bounded query must verify the active width and both copy rates before card1 is
  called x16.

No engine change was made by T-143.

## 7. T-187 blocked recheck and CPU-only preparation (2026-12-21 02:18-02:21 UTC)

**Status: still BLOCKED by `/var/lib/study/HALT`; no GPU run and no measurement taken.** T-187 is
the follow-up retry of T-143. Read-only snapshot at 02:21:09 UTC:

```
$ date -u
Mon Dec 21 02:21:09 AM UTC 2026
$ stat -c '%n size=%s mtime=%y owner=%U' /var/lib/study/HALT; cat /var/lib/study/HALT
/var/lib/study/HALT size=49 mtime=2026-12-20 05:11:53.470176076 +0000 owner=root
2026-12-20T05:11:53Z 0000:09:00.0 mem unreadable
$ ls -A /sys/class/kfd/kfd/proc/ | wc -l      # 0
$ cat run/gpu.want                             # gate DEC-01
$ tail -1 run/gpu-hours.jsonl
{"t": "2026-12-20T05:11:54+00:00", "label": "gate CFG-06", "s": 184.3, "agent": null}
$ ls run/gpu.lease.json                        # absent
```

`run/logs/owner-recovery.log` still ends at 2026-12-20T05:08:55Z (`hg9-campaign.service is
active`); no recovery event and no HALT archive after 05:08:49. `mi25-watchdog` is active and
`hg9-campaign.service` is active. Read-only hwmon at 02:21:09 UTC: card0 `0000:06:00.0` edge 15 C,
junction 16 C, mem 18 C, cap 140 W; card1 `0000:09:00.0` edge 15 C, junction 16 C, mem 19 C,
cap 115 W. PCIe chain unchanged: card0 `00:02.2` 8/8, `04:00.0` 8/16, `05:00.0` 16/16,
`06:00.0` 16/16 (min x8); card1 `00:03.0` **1**/16, `07:00.0` **1**/16, `08:00.0` 16/16,
`09:00.0` 16/16 (min x1 idle). The card1 x1 anomaly is still present and unverified under load,
so card1 cases remain gated. No `hg9 gpu`, `rocminfo`, HIP query, microbench, or engine edit was
run by T-187; only CPU compilation inside `hg9 cpu`.

### 7.1 CPU-prepared measurement artifacts (step 1 of the protocol)

The blocked run now has a ready, CPU-compiled microbench and case wrappers in
`run/scratch/R09/` (ignored by the package git; the source and binary are on disk):

| artifact | role | key lines / check |
|---|---|---|
| `run/scratch/R09/sdma_bench.hip` | single-case microbench adapting `k_ts_xch` and the copy-engine loop; host slot `TSL_FLOATS = 1<<22` (16 MiB, R09 used `1<<21`), flags `TSL_FLAGS = 8192*16` for 16 MiB fp16 | :36-37; `k_ts_xch<H,ADD>` :43-106; CLI/modes :116-143; xch both fp32/fp16 payloads with 1 warmup + `reps` timed exchanges :195-231; copy-nodep :262-277; copy-internal :279-294; copy-event chain :297-319 and cyclic ping-pong :321-350; prints `CASE`/`START`/`RESULT`, exit 0 OK, 3 kernel-side 10 s flag timeout, 1 HIP error |
| `run/scratch/R09/sdma_bench` | CPU-compiled gfx900 binary | `hg9 cpu -- bash -c 'cd .../run/scratch/R09 && hipcc -O2 -std=c++17 --offload-arch=gfx900 -o sdma_bench sdma_bench.hip'` -> exit 0 in 3 s; `strings` shows `hipv4-amdgcn-amd-amdhsa--gfx900` and both `k_ts_xch<false,false>`/`<true,false>` symbols; `./sdma_bench --help` rc=0, bad size/card rc=2 verified under `hg9 cpu` |
| `run/scratch/R09/sdma_case.sh` | one-case wrapper: logs temps/caps/link widths/KFD holders before and after, runs `timeout -k 5 30 sdma_bench <size> <card> <mode>`, classifies OK/HANG(124/137)/TIMEOUT(3)/ERROR, stops on HALT/temp edge>=77 C, junction>=82 C, mem>=92 C/KFD holder/link abort | timeout :113; temp thresholds :71-72; card0 min x8 / card1 min x16 link gate and `LINK_ABORT` :88-101 (xch requires both chains pass); KFD check :103-109,125-134 |
| `run/scratch/R09/sdma_matrix.sh` | sequential matrix driver: sizes 2/8/16, modes xch, copy-nodep, copy-internal, copy-event, each repeated twice, stops on first non-OK; `xch` run once per size under card0 (two-card pair) and copy modes per card; `--dry-run` verified and `bash -n` clean | :18-28 dry-run; :37-48 two reps/stop logic |

The bench records both fp32 and fp16 `k_ts_xch` lines at every size (so 2 MiB fp16 can be compared
with existing `pcie_r09.out:33`, and 8/16 MiB fp32 with `pcie_r09.out:37` / the whole-R fp32
exchange) and both event-wait subcases (`event-chain`, `event-pp`), with separate
`copy-event-chain`/`copy-event-pp` modes to isolate a timeout. Warmup is 1 exchange for `xch` and
2 exchanges/copies for copy modes; `reps` defaults are 100/50/20 for 2/8/16 MiB as in §5.

Post-HALT invocation (only after the owner clears HALT, `run/recover-and-resume.sh` runs, the
bounded `./hg9 gpu --max 120` query passes and T-140 reports safe):

```
cd /home/user/helios900/helios-g9/run/wt/T-187
hg9 gpu --max 300 -- bash /home/user/helios900/helios-g9/run/scratch/R09/sdma_matrix.sh card0
hg9 gpu --max 300 -- bash /home/user/helios900/helios-g9/run/scratch/R09/sdma_matrix.sh card1
```

Per-case logs go to `run/scratch/R09/logs/`; `sdma_matrix.sh` exits immediately on the first
timeout/error/temp/link stop. The 2/8/16 MiB table in §4 remains **NOT MEASURED (HALT)**; the
§3 decision rules and §6 conclusion are unchanged (event-wait behavior unresolved, T-109 waits,
PF-03 dropped, CFG-02 `G9_RS_DMA` quarantined, GPU1 link anomaly unresolved). No engine change
was made by T-187.
