# Post-HALT prefill exchange skew (T-214)

Status at 2026-12-21T02:29Z: **BLOCKED by `/var/lib/study/HALT`**; no GPU lease, no GPU query, no engine change.
CPU-only preparation is complete (microbench compiled for gfx900, trace analyzer tested on an existing CSV,
release-path driver written and dry-run checked) so the post-HALT run needs no compilation.

## 1. Blocker snapshot (2026-12-21T02:23-02:29Z, read-only)

| item | value |
|---|---|
| HALT | `/var/lib/study/HALT`, root, 49 B, mtime `2026-12-20 05:11:53.470Z`: `2026-12-20T05:11:53Z 0000:09:00.0 mem unreadable` |
| lease / want | `run/gpu.lease.json` absent; `run/gpu.want` = `gate DEC-01` |
| last GPU lease | `run/gpu-hours.jsonl` last entry `2026-12-20T05:11:54Z gate CFG-06` (184.3 s) |
| owner recovery | `run/logs/owner-recovery.log` last line `2026-12-20T05:08:55Z hg9-campaign.service is active`; no later entry |
| KFD holders | `/sys/class/kfd/kfd/proc` empty; helper `/var/lib/hg9/reboots` = 2 (not reconciled) |
| services | `mi25-watchdog` active, `hg9-campaign.service` active |
| caps | hwmon3 (card0 `0000:06:00.0`) `power1_cap=140000000` uW; hwmon4 (card1 `0000:09:00.0`) `115000000` uW |
| temps | card0 edge 14 / junction 14 / mem 17 C; card1 edge 14 / junction 15 / mem 17 C; `pwm1=24`, `fan1=0` |
| PCIe widths | card0 `00:02.2` 8/8, `04:00.0` 8/16, `05:00.0` 16/16, `06:00.0` 16/16 (min x8); card1 `00:03.0` **1/16**, `07:00.0` **1/16**, `08:00.0` 16/16, `09:00.0` 16/16 (min x1 idle) |
| ticket state | T-140 done (read-only audit, 11:38Z: "safe to resume: NO"); T-141/T-142/T-143 failed; T-174 done (card-09 crash cause open); T-214 implementing |

`docs/directive.md` rules 9/10/11/29/37/39/58 and `forge/gpu.py:401-403` forbid any GPU lease or GPU program
while HALT exists; `forge/gpu.py:401-402` resets the lease wait timer under HALT, so an attempt would hang
rather than time out. The ticket risk clause therefore applies: returned blocked without GPU work.

## 2. Prior evidence this measurement must separate (T-171, 7e7ba3f, CPU-only analysis)

Source: `results/tickets/T-171.json`, `run/scratch/T-171/analyze_t171.py`, `results/profile/profile.json`,
`run/scratch/R10/pp2048_parts.log`, `run/scratch/R09/*.out`. Old profile is `G9_RSPLIT=0,1`, MTP off,
g9-gen `--pp 2048` (2 x 1024 chunks, 3 runs incl. 3.516 s warm run); old G9_PARTS run also had `G9_GEMM_PROF=1`.

| item (ms/chunk) | card0/rank0 (Agent 2) | card1/rank1 (Agent 3) | diff |
|---|---:|---:|---:|
| `k_ts_xch<true,true>` (80 calls: 40 attn/GDN + 40 MoE) | 191.30 (2.391 ms/call) | 33.25 (0.416 ms/call) | +158.05 |
| `k_ts_xch<true,false>` (81 calls: mixers + output_hc) | 36.53 (0.451 ms/call) | 33.25 (0.411 ms/call) | +3.28 |
| G9_PARTS exchange (161 events) | 204.69 | 65.33 | +139.36 |
| G9_PARTS non-exchange stream wall | 742.86 | 882.76 | -139.90 |
| paired compute kernels (top-45) | — | 3-11 % slower per kernel | 14.09 paired / 21.55 unpaired |

Interpretation from T-171: equal pass wall (947.57 vs 948.11 ms) balances card0's +139.4 ms in exchange kernels
with card1's +139.9 ms outside them; only 14-21.5 ms/chunk of that is paired compute, leaving ~118-126 ms/chunk
of candidate non-kernel stream gap on card1. Link width explains ~0.04 ms/call (~3-6 ms/chunk): Agent 3
ADD=true (0.4156 ms) equals ADD=false (0.4106 ms), and the 2 MiB fp16 exchange microbench is 0.387-0.435 ms
(R09). Candidate causes left open: rank1 worker-thread/host enqueue gap, gemm prefetch
`hipStreamWaitEvent(st_, ev_dq_)` (gemm.hip:1369-1400,1475-1550), genuine card1 kernel speed, or MTP-release-path
whole-R/ts_h exchanges. Release-path share is unknown; T-170's trace was never produced (API 402).

## 3. Pre-registered expectations and what each outcome means

Written before any GPU run (analyst requirement).

### (1) Raw release-path trace, `G9_RSPLIT=1,0` and `0,1`, 3 repeats each

Expectation: `G9_RSPLIT=1,0` (rank0 on card1/GPU1 x16, rank1 on card0/GPU0 x8) should move the ADD=true excess
to card1/rank0 if the wait follows the **rank/worker-thread**, or to whichever card is **slower** if it follows
GPU speed; it should NOT change the per-call transfer floor if the wait is a link effect (x8 is always card0).
Outcome meanings:
- Excess ADD=true stays on card1 in both splits (card0 fast, card1 waits in both) -> wait follows GPU1/card1
  (kernel speed or link/prefetch), not rank1 host enqueue.
- Excess ADD=true stays on rank0 in both splits, or moves with rank -> wait follows worker-thread/host-enqueue
  timing (rank0 launches first / rank1's worker starts late), independent of card BDF.
- Excess shrinks in one split only -> prefetch `hipStreamWaitEvent` or per-card queue/stream state difference.
- Per-call `k_ts_xch<true,true>` mean ~0.4-0.5 ms plus ~0.415 ms peer overlap and per-layer table sums within 5 %
  of chunk wall -> release skew is proportional to 722-piece payload, not 1024.

### (2) `G9_PARTS=1` without `G9_GEMM_PROF`, interleaved 3 repeats

Expectation: parts exchange diff should be roughly (ADD=true wait per call x 160 calls/chunk x 3 chunks) minus
paired compute diff; with prefetch enabled (`pipe_=true`) the card1 non-exchange stream wall should be smaller
or similar than the old `G9_GEMM_PROF=1` run (139.4 ms/chunk exchange).
Outcome meanings:
- exchange diff ~ 158 ms/chunk and non-exchange diff balances -> reproduces old skew with prefetch enabled.
- exchange diff much smaller with prefetch -> old `G9_GEMM_PROF` (which serialized GEMM, gemm.hip:1306) was
  inflating the skew; the true release skew is smaller.
- exchange diff stays but mixers/other balance shifts into mixer bucket -> gap is in mixer segment (k_hcp_norm /
  k_hcp_mix / hc mixers), not MoE/attention.

### (3) Un-traced pp2048 wall A/B, `G9_RSPLIT=1,0` vs `0,1`, interleaved >=3x

Expectation: if the wait is ~139 ms/chunk = ~417 ms over 3 chunks on the waiting card while the other card spins,
un-traced pass wall should differ between `1,0` and `0,1` only by the card-speed asymmetry (paired compute
14-21 ms/chunk, card1 3-11 % slower) and x16-home gain (~+0.5 % pp2048 in CFG-01); a symmetric rank wait cancels
in wall time because the peer card absorbs it as spin either way.
Outcome meanings:
- `1,0` (home card x16) loses ~0.5 % pp2048 like CFG-01 gate -> prefetch/card speed asymmetry favors card1 as
  rank0; the skew is not rank-only.
- `1,0` and `0,1` identical wall within spread -> the exchange wait is pure intra-rank spin that cancels, and the
  cause must be split by trace (1)/(4)/(5), not by wall.
- One split much slower -> card1/GPU1 kernel speed or x8/x16 link asymmetry dominates; report ms.

### (4) Microbench `xch_bench` (722 and 1024 pieces, per-card events, flag-only, delayed peer)

Expectation: per-card `k_ts_xch<true,true>` and `<true,false>` at 1024 pieces ~0.4-0.5 ms each way (5-6 GB/s
each way, consistent with R09 0.387-0.435 ms), and at 722 pieces ~0.28-0.35 ms (1.410/2.000 = 0.705 of bytes);
card0 x8 link slower than card1 x16 by ~0.03-0.06 ms/call at 2 MiB (T-171). Flag-only spin much cheaper than
data (flags only); delayed-peer slope ~1:1 into the non-delayed card's ADD=true duration if it spins for peer.
Outcome meanings:
- card0 ADD=true - card0 ADD=false ~ 0.04 ms and card1 ~0 -> link transfer alone cannot explain 1.94 ms/call.
- If delayed-peer (D = 2 ms) raises the peer's kernel by ~2 ms and the delayed card's own kernel stays ~0.4 ms,
  then an observed 2.39 ms ADD=true call on rank0 means rank1 posted its kernel ~1.9 ms late (host/stream gap),
  not equal link slowness.
- If even with delay 0 the first-launched card's ADD=true is ~0.5-1 ms above ADD=false, launch skew matters and
  the trace gap must be attributed to host enqueue vs kernel execution.

### (5) Segment attribution and gemm prefetch test

Expectation: card1's gap should concentrate in one segment class (mixer vs attn/GDN+out vs MoE) or in
inter-kernel stream gaps after GEMM/prefetch waits; `G9_GEMM_SYNC=1` (sets `pipe_=false`, gemm.hip:1306)
should remove `hipStreamWaitEvent(st_, ev_dq_)` waits and change the gap distribution if prefetch is the cause.
Outcome meanings:
- gap collapses under `G9_GEMM_SYNC=1` -> prefetch stream event wait is the mechanism; open a code ticket only
  with the measured ms/chunk and the exact gemm.hip wait site.
- gap persists under `G9_GEMM_SYNC=1` -> not prefetch; if it sits in mixer segment -> mixer/host path; if it sits
  before `k_ts_xch<true,true>` across all kernels -> rank1 host enqueue gap; name the concrete site or record
  "host/stream gap, no concrete code site" and do not write a code ticket without measured ms.

## 4. CPU-only artifacts prepared (no GPU lease used)

All under `run/scratch/T-214/` unless noted.

| artifact | what it does | checked |
|---|---|---|
| `xch_bench.hip` + `xch_bench` | exact `k_ts_xch<true,true>`/`<true,false>` from R09/tsplit.inc:155-215 with per-card hipEvents, alternating launch order, np=1024 (2.000 MiB each way) and np=722 (1.410 MiB each way), blocks=16, 256 threads; `flag` mode piece-flag spin + single-flag round trip; `delay` mode GPU spin 0/100/250/500/1000/2000 us on card0 or card1; prints `RESULT`/`TEMP` lines | compiled with `hg9 cpu -- bash -c 'cd .../run/scratch/T-214 && hipcc -O2 -std=c++17 --offload-arch=gfx900 -o xch_bench xch_bench.hip'` exit 0 in 3 s; `strings` has `hipv4-amdgcn-amd-amdhsa--gfx900`, `_Z8k_ts_xchILb1ELb1EE...`, `_Z8k_ts_xchILb1ELb0EE...`, `_Z12k_flag_piece...`, `_Z10k_flag_one...`, `_Z7k_delayy`; `--help` rc=0, bad mode/np rc=2 under `hg9 cpu` |
| `run_xch_bench.sh` | per-case wrapper: refuses HALT/no lease; logs temps/caps/link widths/KFD before+after; `timeout -k 5 30`; classifies rc (0 OK, 124/137 HANG, 3 kernel flag timeout); stops on edge>=77 C / junction>=82 C / mem>=92 C; warns if card1 min width != x16 (never labels x16) | `bash -n` clean; HALT guard tested rc=2 under current latch |
| `xch_matrix.sh` | runs `xch 1024/722`, `flag 1024/722`, `delay 1024/722` x 3 interleaved repeats, stops on first non-OK | `bash -n` clean; `--dry-run` prints all 18 invocations |
| `analyze_trace.py` | parses raw rocprofv3 `t_kernel_trace.csv` (demangles `_Z*` with c++filt, maps Agent 2/3 via `t_agent_info.csv` Location_Id 0x600/0x900 to card0/card1), prints per-card wall decomposition (kernels+gaps residual), per-call `k_ts_xch` duration/gap-before/gap-after/predecessors, per-layer/per-segment accounting (mix_attn, attn_gdn, mix_ffn, moe, mix_output_hc, xch_sum), gaps by preceding/following category, top gaps/kernels, cross-file repeat spread; `--calls-csv`, `--json` | tested on `run/scratch/R10/prof4096/t_kernel_trace.csv` (235 kernels, residual 0.000000 ms) and a synthetic 2-card 2-layer xch trace (segments decompose to span exactly; `segments_per_layer_ms` in JSON) |
| `release_measure.py` | post-HALT driver (run inside `hg9 gpu --max 600`): `ab` fresh server per sample `G9_RSPLIT=1,0` vs `0,1` interleaved; `parts` `G9_PARTS=1` without `G9_GEMM_PROF` via g9-gen `-f prompt --chat --no-think --mtp auto --mtp-file ... --ctx 196608 -n 0`; `trace` rocprofv3 around g9-server keeping raw `t_kernel_trace.csv`/`t_agent_info.csv`; refuses HALT/no lease; `--dry-run` only prints | `python3 -m py_compile`-clean AST; `--dry-run` for ab/parts/trace prints exact commands (build `run/builds/fb5aa18e6e6f/bin`); HALT guard tested rc=1 |

## 5. Post-HALT run sequence (only after owner clears HALT and recovery)

Order required by directive rule 9 and T-140/T-141/T-174 state:
1. Owner stops non-campaign GPU work, restores/verifies caps (currently 140/115 W), runs
   `run/recover-and-resume.sh`, clears HALT.
2. Bounded query first: `./hg9 gpu --max 120 -- bash -c 'rocminfo | grep -E "Name:|gfx" ; ...'` recording both
   BDFs, hwmon, link widths, both host copy rates (no model load). Re-check card1 chain under load (idle reads
   x1/16). T-141 sustained-rate check at actual caps; T-174 owner decision on card-09 row fault.
3. Microbench (no model load):
   `./hg9 gpu --max 600 -- bash /home/user/helios900/helios-g9/run/scratch/T-214/xch_matrix.sh`
   (each case already `timeout -k 5 30` inside `run_xch_bench.sh`; stop on heat/HALT).
4. Release `ab` (un-traced wall, 3 repeats interleaved):
   `./hg9 gpu --max 600 -- python3 .../run/scratch/T-214/release_measure.py ab --reps 3`
   plus `... --env G9_GEMM_SYNC=1 --tag gemm_sync` for part (5).
5. Release `parts` (3 repeats interleaved, `G9_PARTS=1`, no `G9_GEMM_PROF`):
   `./hg9 gpu --max 600 -- python3 .../release_measure.py parts --reps 3`
6. Release trace (3 repeats each split; raw CSVs kept under `run/scratch/T-214/raw/`):
   `./hg9 gpu --max 600 -- python3 .../release_measure.py trace --reps 3 --splits 1,0 0,1`
   and `... trace --reps 1 --splits 1,0 --env G9_GEMM_SYNC=1 --tag gemm_sync`
7. Analyze: `python3 .../analyze_trace.py run/scratch/T-214/raw/split10_rep*/t_kernel_trace.csv --agent-info .../t_agent_info.csv --calls-csv ... --json ...`
   and the same for split01; check `tf_calls` and `tt_calls` (expect 81/80 per chunk; with server warmup
   (160-token GEMM prefill) + 3 measured chunks expect ~324/320 tf/tt if warmup is a full hcp chunk; use
   segment counts and chunk totals to separate warmup chunk from measured 3 chunks), verify response
   `prompt_n==2167` and no cache reuse (`cache_n=0`).

## 6. Decision rules (pre-registered)

- A code ticket is opened only if a specific kernel/layer carries >=10 ms/chunk in the release trace **or** an
  A/B mechanism (`G9_RSPLIT=1,0` vs `0,1`, `G9_GEMM_SYNC=1` vs default) names a host site with measured ms.
  Compute-skew kernel ticket is one arithmetic ticket naming kernels/layers with ms/card/chunk.
- If the skew moves with rank (worker thread/host enqueue), target the new measurement at the rank1 worker loop
  / `hipStreamWaitEvent` in gemm.hip:1369-1400 only with measured ms of the gap segment; otherwise report
  "host/stream gap, no concrete host site" and do not write a code ticket.
- The microbench separates link transfer (`ADD=true` minus `ADD=false` on same card, flag-only spin) from peer
  wait (delayed-peer slope); the trace separates segment (mixer/attn_gdn/moe) and card/rank.
- No engine changes in T-214. Re-verify caps/link widths/copy rates before rate claims; never change
  caps/clocks/VBIOS/pp_table; no soak <=10 min turn and `--max<=600` s; stop on heat/HALT.

## 7. Corrections and caveats found during CPU preparation

- **Prompt token count / chunking:** the current gate `pp2048` request used label-generated prefix
  `[{label}-pp2048-{rep}]` and recorded `prompt_n=2172` (`results/tickets/CFG-01.json:99`, HOST-01.json:98),
  i.e. 2171 prefilled tokens; with `prefill_chunk=1024` (`qwen35.h:34`) and equal-chunk split
  (`qwen4_host.inc:703,710`: `nch=ceil(n/1024)=3`, `P=ceil(2171/3)=724`) that is chunks 724/724/723, not
  3x722. `prompt_n=2167` (2166 prefilled) is required for 3x722 (`P=722,722,722`). `release_measure.py` uses a
  fixed prefix and logs a warning if `prompt_n != 2167`; adjust `--prefix` length if needed (bench label length
  shifted 2167 -> 2172 in the gate). Record actual chunk sizes from trace xch counts.
- **G9_PARTS on server:** `PartProf` prints only in its destructor (`qwen35.hip:3050-3065`); `g9-server` has no
  signal handler and returns only from `listen()` (`tools/g9-server.cpp:3365`), so SIGTERM/SIGINT from a client
  does not flush `parts:` lines. The `parts` subcommand therefore runs `g9-gen` with the same prompt text
  (`-f ... --chat --no-think --mtp auto --mtp-file ... --ctx 196608 -n 0`), which exits cleanly after the GEMM
  prefill + MTP pairs and flushes PartProf. A server-path parts print would need a clean-exit mechanism (not
  added here; no engine change in this ticket).
- **G9_GEMM_PROF confound already known:** `gemm.hip:1306` sets `pipe_ = getenv("G9_GEMM_SYNC")==nullptr && !prof_`;
  never set `G9_GEMM_PROF` with `G9_PARTS`. Old 139.4 ms/chunk parts skew included that confound.
- **MTP-on release exchanges under row split:** `TsComm::sum` calls in `qwen4_host.inc:592,598,769,772` are
  `Qwen35::ts_sum` no-ops under row split (`qwen35.hip:2354-2358`); `q4_body_pf` end-of-chunk `whole()` is
  `k_ts_xch<false,false>` and `q4_mtp`'s `ts_h` is `k_ts_suml<false>` (`qwen35.hip:2360-2368`). The analyzer
  treats `xch_T_F`/`xch_T_T` as layer boundaries (81/80 per chunk) and `k_ts_suml`/other xch as separate
  boundaries, so check the printed counts before trusting the per-layer mapping.
- **GPU1 link anomaly:** card1 root port `00:03.0` and bridge `07:00.0` read x1/16 idle at 02:29Z (same as T-143
  01:50Z and T-171 02:16Z). The bounded post-HALT query must verify width under load and both host copy rates;
  `run_xch_bench.sh` logs widths before/after and warns without hard-failing unless `XCH_LINK_GATE=1`.
- **HALT still latched:** `results/HW_XCH.md` adds no measurement; all numbers in section 2 are T-171's CPU-only
  analysis of the old 7e7ba3f profile, not this machine's post-HALT release path.
