# Qwen4 MI25 performance recovery handoff

The user wants fast, correct single-user code and edit inference with Qwen4-35B-A3B at 196608 context on two 64-CU MI25s capped at 115 W each. Codex reviews the work after the five-hour window resets. Flash may prioritize and draft offline changes. Save all work separately for review. Never deploy, edit the working tree, issue commands, access GPUs, change caps, clocks, firmware, PCI settings, services, HALT, or reboot. Do not send private prompts, credentials or address logs anywhere.

## Starting point

The fallback candidate 122e279 keeps the staged MTP uploads, fixes two-way exchange slot reuse in 1339ea4 and uses layers 0 through 22 on card 09 with the rest on 06. Host KV and G9_QSA_QG=24 stay enabled. Trunk and the old row-split release remain unchanged. The owner archived the old HALT. The old campaign is inactive but enabled at boot. Prevent unattended starts before any owner-managed maintenance.

The upstream path to card 09 ran at Gen3 x1 throughout loaded copies despite an x16 endpoint. H2D/D2H in GB/s were 0.881/0.848 versus 6.922/7.080 on card 06. Earlier boots included x8. The x1 link is a blocker and does not establish the cause of prior row-split GPU store faults. Layer decode runs mostly serially. The old row performance figures are historical only. No new row trials until the owner has serviced the hardware, approved the supervised session and verified Gen3 x16 end to end on the 09 path and at least x8 on 06 under load, both cards healthy. Require hg9 leases, active watchdog, no HALT and no competing GPU users. Stop on the first fault, AER change, unexpected exit, timeout, sensor loss or watchdog event. No automated retries.

## Evidence and work

Current fallback medians from 25 requests per MTP mode were 56.65 plain, 99.24 code, 65.27 prose, 128.91 edit, 877 and 1019 prompt tokens/s on the nominal 2k and 8k suites. Actual large prompts were about 10k tokens. Targets are 100, 210, 130, 350, 1250 and 1250 respectively. The new short trials are exploratory. Compare identical prompts and hashes. Explicit --mtp 4 or 8 enables a controller that can limit depth to 1 or 2. Use G9_SPEC_ADAPT=0 for fixed depths. Keep G9_PARTS out of speed trials because it changes graph execution. The 27823 then 549 sequence passed in a single layer server. Repeating the short prompt reused 548 tokens. Rewinding reproduced its reply with fresh computation. These are synthetic tests.

Prioritize concrete offline improvements to the fallback, quality checks, performance comparisons and review of isolated candidates. Use only the supplied code and observations. Mark hypotheses, missing evidence and tests still required. Propose narrow changes with CPU tests. Do not run generated code. Inspect each new result as it becomes available. Give Codex an ordered list of proposed changes and remaining risks. Keep all estimates separate from measurements.

## Gates still outstanding

After repair, compare A layer fallback, B patched row with graphs, HC prefill and MTP off, C restore HC prefill, D restore graphs, E restore auto MTP and F require verified two-way P2P. Change one feature at a time. Additional separate candidates cover CPU affinity, expert FFN and speculative rate. No unattended row execution. Require 58 API checks, width checks 1 through 24, decode and prefill KLD deltas at most 0.003 per step and 0.006 total, top-1 loss at most 0.8 points, GSM8K-200 loss at most 2 points, deterministic and sampled requests, prefix and context boundaries through 196608. Require interleaved ABBA with weighted improvement of at least 0.5% and no metric down over 1%. Require four hours of mixed real Qwen Code work across two cold boots without faults before considering release. No automatic promotion.

Local evidence is in results/recovery, results/mi25-stability and run/wt/recover-*. Foreman output belongs in run/recovery/foreman. Codex should independently verify every change and retain the unmodified fallback unless all gates pass.

## Team and scope

One Flash coordinator handles orchestration, review and parsing until the Codex reset. Two Flash foremen each supervise four Flash workers. The performance group covers layout, latency, speculation and prefill. The correctness group covers synchronization, validation, cache and regression testing. Incorporate the historical Avalon findings without assuming identical layouts. Codex takes over the coordinator role at reset and reviews the saved draft work. No automatic extension or further spend.

The final revision packet lives in run/recovery/foreman/revisions. Read that REPORT.md and both foreman reviews first, then verify each worker proposal independently. The first review understated medium-prompt control drift. The two values were 871.32 and 878.63 (about 0.84%). The final code-quality and full performance gates remain open.
