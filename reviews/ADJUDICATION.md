# Adjudication

Adjudication of the two-round, five-expert review, 2026-12-20 04:40 UTC. State has moved past the reviews: /var/lib/study/HALT re-latched at 2026-12-20T02:03:32Z ('0000:09:00.0 mem 100 C >= 85 C') after thermal trip 3 (GPU0 junction 100 C, cap lowered to 140 W), GPU0 then reset during the CFG-06 gate at 02:14 ('VRAM is lost due to GPU reset!', 'smu firmware loading failed'), the 02:15 reboot failed at 02:17, and run/STATUS.txt at 04:40 reports gpu_dead (rocminfo sees 0, rc 1) and gpu_halt. No GPU work is possible until the owner clears HALT and the cards answer; T-140 (read-only audit) is priority 100 and the top of the backlog is CPU-only work executable now: T-157 (kstats absolute-readelf workaround), T-146 (ISA audit), T-153 (quant/read-byte ledger), T-159 (ticket audit), T-136 (fit ledger), plus T-124 text fixes. Settled contradictions from source: actual two-card decode read is 3.6666 GB/token = 217.2 tok/s dense stream floor (shared expert read once as half rows per card, padded down_inject rows are VRAM-only and not read, hc/PLE/indexer mirrored, dead blk.40 excluded); refuse hardware's 3.8838/205, quant's padding-based 3.7082/0.105 ms, R01's 3.52/226; drop T-152. Active k_ffm FM3 instances are 16 Q4_K/Q5_K + 16 Q5_K/Q6_K + 8 Q4_K/Q6_K; blk.40 Q5_K/Q5_K is not loaded with --mtp-file. Prefill 5,479 uses nominal 16.41 TF/s and hardcoded 5.99 GFLOP/token (forge/gguf.py:118); measured 17.66/17.34 would give 5,896 but is not adopted as a bound until T-141 sustains it at 140 W. 30 s poll limits exist in tsplit/q4_rsplit contrary hardware F10, yet T-132 hung >560 s and one reboot remains, so T-161 deadline plumbing is required before new spin kernels. Decisions applied to the backlog: dropped 11 tickets (QNT-01 premise false + gate bypass; QNT-02 duplicate; DEC-05/DEC-06 stale/mistargeted; PF-03 join never called; INF-01 already native; SPEC-03 probability regression; T-131 asks to edit forge/; T-111 merged into T-125; T-114 merged into T-108; T-152 premise false). Kept 65 alive; PF-02 is already implementing and stays the first GPU profile after T-140; top ten keeps enabling work first and includes decode (T-146 ISA audit, T-144 code-pf budgets) and prefill (T-106 mmqk pre-unpack capped 1.5-2.0%). Caps applied from evidence: PF-04 <=~0.8-1.0% (not 8%), DEC-03 0.4-1.2%, T-121 ~1.4-1.7%, T-122 0.5-0.85%, T-103 0.5-0.7%, T-104 0.4-0.7%, T-106 1.5-2.0%, SPEC-01/T-115 merged and capped 1-1.5%, T-128 0.35-0.7%. Quant order is T-154/T-124 (12 chunks, baseline 0.027525/0.030889, limits forge/config.py:30) -> T-155 byte-preserving variants -> T-121 -> T-122 -> T-123; T-155 reclassified from quant to measure. Controller/owner defects are accepted and reported, not edited: release.py ships ok=False/tags[:5], weak 1-round A/B and judge_kld(c,k,k), code-review failure skipped, ready code/quant/measure guard (<8), Lease t0 resets under HALT, reboot failed, profiler bare llvm-readelf, missing-dep ignore, worktree -f -B reset, no ccache/27-min builds. Two new optional tickets added (QNT-04 MTP head derivative gated on T-119/T-115; T-168 token-id histogram for T-116).

## Decisions

### 1. BLOCKER: HALT, dead GPUs and unrecovered reset stop all GPU work

Accept every HALT blocker (r1-hardware, r1-kernel, r1-quantization, r1-workflow; r2-engine #2, r2-hardware #1, r2-kernel #1, r2-quantization #2, r2-workflow #2). Current state at 04:40 UTC is worse than the reviews saw: /var/lib/study/HALT is latched again at 2026-12-20T02:03:32Z ('0000:09:00.0 mem 100 C >= 85 C'); run/state/events.jsonl records trip 3 at 02:03:40 (GPU0 junction 100 C, cap lowered to 140 W), a GPU0 reset at 02:14 during the CFG-06 gate ('VRAM is lost due to GPU reset!', 'smu firmware loading failed'), a reboot attempt at 02:15 and reboot-failed at 02:17, and run/STATUS.txt at 04:40 warns gpu_dead (rocminfo sees 0, rc 1) and gpu_halt. No GPU ticket may start until the owner clears HALT and the cards answer; T-140 is the first read-only health audit. CPU-only work proceeds now under HALT.

Because: run/STATUS.txt:8, /var/lib/study/HALT, run/state/events.jsonl (02:03-02:17), forge/gpu.py:401 blocks leases on HALT.

Overrules: Amends r2-hardware/r2-kernel/r2-quantization/r2-workflow statements that HALT was cleared at 01:54: it re-latched at 02:03 and the cards are now absent from rocminfo. Overrules any plan that starts a GPU lease before T-140/owner clearance.

### 2. Owner-only GPU recovery; agents do not clear HALT or reboot

Agents must not remove /var/lib/study/HALT, reboot the host, or start a GPU program outside hg9; the failed root-helper reboot at 02:17 and the one remaining reboot in counters.reboots=1/2 make this mandatory. T-140 must produce a read-only audit (HALT text, sensors, BDF/link, root-port, dmesg/forge.log reset lines, thermal_trips, reboots, cap_w) and an owner handoff naming the GPU1 0000:09:00.0 mem-unreadable and GPU0 0000:06:00.0 reset/VRAM-lost/SMU-failure history.

Because: directive Never list; run/state/events.jsonl 02:15-02:17 reboot-failed; run/state/campaign.json counters thermal_trips=3, reboots=1.

Overrules: none

### 3. Wrong-target early ports dropped/retargeted; freeze M4 auto-start

Accept r1-engine blocker, r1-kernel F2-F5, r1-hardware F12, r2-engine blocker, r2-hardware F6, r2-kernel, r2-workflow F5. DEC-02 targets k_ffn but default Qwen4 linear decode runs k_ffm<Q4_K,Q5_K,1> (G9_RS_FFM defaults 1, qwen4_rsplit.inc:1241-1258); retarget to T-105. Drop DEC-05 (native clang23 active mixer kernels have 0 VSPILL: k_hcw 16.8-20.7 KB, k_hcfn 17.5-20.3 KB, k_hcx 15-24 KB), DEC-06 (Qwen4 gqa8 launches k_attn_split<8>/k_attn_split_b<8>/k_qsa_score_b<4>, all 0 vspill; k_attn_split2<6> is gqa6 only), PF-03 (TsComm::join never called with default rs_ko/rs_fcol, tsplit.inc:418-445), QNT-01 and QNT-02 (see separate decision), INF-01 (native TheRock 7.14/clang23 is already the build, host.json runtime native). DEC-04 bulk peer copy is refused (slower than host, reversed orientation +16.5% after CFG-01, 180 s timeout); only a bounded flags experiment <=0.2%. DEC-03 is capped to 0.4-1.2%. DEC-01 and DEC-04/PF-01/PF-02/T-112 already implementing remain visible but no new early=True ticket auto-starts; M4 freeze in docs v2.

Because: qwen4_rsplit.inc:1241-1258; qwen4_qsa.inc:586,856; tsplit.inc:418-445; run/scratch/review-kernel/kstats_qwen35.json; results/host.json runtime; baseline log 'separate file; the built-in head is not loaded'.

Overrules: Overrules r1-workflow votes DEC-02 95, DEC-03 92, DEC-05 88, DEC-06 78, PF-03 83, PF-04 86, QNT-02 68 and r1-kernel's rejected retarget of DEC-06 to k_attn_split<8>.

### 4. QNT-01/QNT-02 dropped; D-03 allows one KLD-gated derivative GGUF

Accept r1/r2-quantization, r1/r2-kernel, r1/r2-hardware, r1/r2-engine findings on quant premises. Mixers are already Q8_0: ceilings.json hc mixers has Q8_0 0.3638 GB, F32 0.0027 GB, Q5_K 0.0058 GB, and qwen4_host.inc:69 requires Q8_0; 12-bit would be 1.41x larger. QNT-01's premise is false and its kind=code/lane=quant would bypass the quant KLD/GSM8K gate (forge/campaign.py:591,628-664). QNT-02 duplicates T-121 and proposes --allow-requantize double quantization though local BF16 (REVISION 3260a77d) and Unsloth imatrix exist. Drop both (priority 0). Amend D-03: UD-Q4_K_XL plus 12-07 MTP head stays the baseline identity; the quant lane may ship one registered derivative GGUF (same arch/tokenizer, non-target tensors byte-identical, KLD/GSM8K/long-prompt gated, revertible by config). Only tickets that change served weights/model are kind=quant; reclassify T-155 from quant to measure/code.

Because: results/ceilings.json types; qwen4_host.inc:69; forge/campaign.py:591,628-664; roles/implementer-quant.md:6; run/models.json.

Overrules: Overrules hardware r2 F13 language calling for T-152/T-122 as the only quant levers and any reading of D-03 that forbids derivatives; confirms quant's and kernel's refusal of QNT-01/02.

### 5. Decode read traffic: 3.6666 GB/token, 217.2 tok/s stream floor; refuse 3.52/226, 3.76/212 and 3.884/205

Settle the traffic contradiction from source. Unique main-file bytes without dead blk.40 are 3.2315 GB/token (blk.40 is 593.9 MB in file / 0.0488 GB/token and is skipped when --mtp-file is used: qwen35.hip:2428-2430,2474; baseline-0-server.log:12). Starting from that base, the actual two-card read adds one extra mirrored copy of hc mixers (0.3664 GB, both cards read full: no slice in tsplit.inc:436-451), PLE (0.0421 GB) and indexer (0.0262 GB); the router is read as BF16 copies on both cards totaling 0.0839 GB, equal to the unique F32 bytes already in the base (no extra), and experts 0.6685 GB and state 0.1258 GB are counted at their per-token read rates. Shared expert 0.1340 GB is read ONCE across the two cards, not twice (k_ffm gate/up r0=card*4 of 8 row groups, qwen4_rsplit.inc:761,783-812; down each card reads half the K superblocks, :928,1010-1032). v4 down_inject padding 260->320 rows is NOT read from HBM (see T-152 decision). 3.2315+0.3664+0.0421+0.0262 = 3.6662 GB/token, 3.6666 with the remaining small classes = 4.605 ms/pass at 796.3 GB/s = 217.2 tok/s dense stream floor; QSA long-context indexer q_proj may add ~0.042 GB if not already counted, hence ~3.71 GB/token / ~214.5 tok/s. Adopt kernel r2 ledger 3.6666; refuse hardware's 3.8838/205.0 (double-counts shared expert and padding), quant r1's 3.76/212 and r2's 3.7082/214.7 (padding), and R01's 3.52/226.

Because: forge/gguf.py read_split + classify output; qwen4_rsplit.inc:761,783-812,928,1010-1032; tsplit.inc:436-451; qwen35.hip:2428-2430,2474; results/ceilings.json; run/logs/baseline/baseline-0-server.log:12.

Overrules: Overrules hardware r1 F4/r2 F3/F12 (3.8838/205), quant r1 F2/r2 F3 (3.7082 dense), R01 3.52/226; adopts kernel r2 F76/F91 traffic correction.

### 6. Prefill ceiling 5,479 is nominal/hardcoded; 5,896 is not adopted as a bound

Accept r1-hardware F2/F3, r2-hardware F2/F3, kernel F106/F111, quant F106. forge/gguf.py:118 hardcodes fp16_tflops_per_card=16.41 (1.0 GHz nominal, 64*64*4*1.0e9) and gflop_per_prefill_token=5.99; 2*16.41e12*1000/5.99e9=5,479. This rig measured 17.66 TF/s fresh / 17.34 in-engine (R10), which would give 5,896, but packed-FP16 GEMM peak is not the whole prefill path (attention HSS accumulates FP32, MMQK/norm/gather add work) and sustained 150 W rate after three trips is unmeasured. Refuse replacing 5,479 with 5,896 as a ceiling; label 5,479 nominal, compute GFLOP/token from GGUF geometry in T-162, and republish after T-141 measures sustained dual-card rate at the current cap. Correct spec 'about a third' to 25.6% pp2048 / 25.0% pp8192. Report forge/gguf.py hardcode to the owner; agents do not edit forge/.

Because: forge/gguf.py:110-132 (lines 118); results/BASELINE.md; results/host.json; research R10 17.66/17.34; kernel r2 F106.

Overrules: Overrules r1-hardware's proposed 5,896 ceiling (held as optimistic by kernel r2 F106) and spec text 245/400/510 where it disagrees with ceilings.json.

### 7. Decode/MTP ceilings reconciled; separate 12-07 MTP head added to ledger

Accept r1-hardware F3, r2-hardware F3/F12, quant F36/F111. ceilings.json is the numeric source for decode: 242.8 plain, 389.7 MTP p=.78, 493.5 MTP p=.90; spec 245/400/510 must be replaced. Those MTP numbers are model estimates (extra=(0.85*experts+state)/gb, 4.5% draft cost, constant acceptance), not byte bounds. The release uses the separate 12-07 head mtp-Qwen4-35B-A3B-1207-Q8_0.gguf (915,168,256 B, all Q8_0), which reads ~0.219 GB/draft step (0.109 GB block + 0.110 GB draft lm rows = 5.9% of a token); add this row to T-153/T-162, not to main-model bytes. Do not credit T-123's draft-head saving (~0.022 ms/step) before T-119/T-115, and keep the 12-07 head Q8_0 (Unsloth reports Q5_K/Q6_K head slower on another machine).

Because: results/ceilings.json; forge/gguf.py:120-131; run/models.json mtp entry; docs/mtp-head.md; qwen4_host.inc:742-793.

Overrules: Overrules spec.md 245/400/510 and any ceiling model that omits the separate MTP head or counts dead blk.40.

### 8. VRAM/host memory ledger wrong and 0.8 GiB/card cap ungated

Accept r1-hardware F6-F8, r2-hardware F4, engine F41/F101/r2 F9, quant F126, workflow F18/r2 F8. This rig baseline log reports VRAM 15.0 of 17.2 GB (13.97 GiB used, ~2.05 GiB free), while fit.cpp prints 17.1 of 17.1 GB because it uses full c0 instead of rs_config, defaults S=8192 vs qsa_slots()=12288, and omits host terms (fit.cpp:39-124,233; qwen4_qsa.inc:547). Node 0 has 61.25 GiB free but a 51.7746 GiB plan cap; release charges PLE 10.73 GiB host mmap, host KV 5.16 GiB/slot, checkpoints 4 GiB/slot and page tables. The 0.8 GiB/card cap has no gate. T-136 must fix the ledger (rs_config, slots, host terms, node0 cap), T-142 must measure 196K release-config VRAM/host usage, T-137 fixes startup admission; all three precede SPEC-01/T-115/SPEC-04/T-139/CFG-06 and any model-swap quant ticket. Report fit.cpp/cap check to owner for a spec v2 gate rule.

Because: run/logs/baseline/baseline-0-server.log:6,13,21; results/host.json:6,52; fit.cpp:39-124,233; qwen4_qsa.inc:547.

Overrules: none

### 9. Hardware limits corrected: 150 W (now 140 W), trips 82/87/97, 2/3 trips, 1/2 reboots

Accept r1-hardware F5, r2-hardware F5/F9, workflow W. Both cards shipped at 150 W cap (max 260 W), run/cap_w=150 before 02:03; after trip 3 at 02:03:40 the controller lowered cap to 140 W (events.jsonl), so v2 docs must state 150 W base, 140 W current, and 82/87/97 C effective trips (forge/gpu.py:126-127; host differs from 85/90/100 in directive). Counters at 04:40: thermal_trips=3, reboots=1 (plus failed attempt at 02:17). No agent may change caps, clocks, voltages, VBIOS or pp_table. Correct report.py POWER_CAP_W=170/doc 150 W and memory 14.2 GiB/55 GiB to measured 13.97 GiB/card and 61.25/51.77 GiB node0.

Because: results/host.json:19,32; run/cap_w; run/state/campaign.json counters; run/state/events.jsonl 02:03:40; forge/gpu.py:126-127,328-334.

Overrules: none

### 10. Exchange path: PF-03 dropped, DEC-04 bulk peer refused, T-109 capped ~0.4%

Accept r1-kernel F21, r1-hardware F9/F10, r2-kernel F146, r2-engine F9. Default Qwen4 row split sets G9_RS_KO and G9_RS_FFN_COL true (tsplit.inc:418-430) and cuts attn_output/ssm_out and ffn_down (rs_slice:444-445); TsComm::join is defined at qwen4_rsplit.inc:1125 but never called by the default path, and k_ts_xch already issues writes (waves 0-1) and reads (waves 2-3) in one launch (tsplit.inc:153-200). Two-stream copy measured 12.7% faster (0.338/0.210 vs 0.387 ms) caps saving ~7.8 ms/chunk (~0.4% score), not 3%. GPU0 is on an x8 link (6.9/7.08 GB/s), setting the exchange floor. Drop PF-03 (priority 0, folded into T-109); refuse DEC-04 bulk peer copy (16 MiB peer 4.54/3.80 GB/s, slower orientation after CFG-01, P2 timed out 180 s), allow only a bounded flags-only experiment <=0.2%. T-143 resolves SDMA event-wait before any copy-engine change.

Because: tsplit.inc:153-200,418-445; qwen4_rsplit.inc:1125; results/profile/PROFILE.md:36,47; R09#10/#16.

Overrules: Overrules r1-workflow PF-03 83 and any PF-03 two-stream claim of 3%; refuses hardware/kernel r1's DEC-06/PF-03 wording as written.

### 11. Profile/chunking: PF-02/T-119/T-158 must profile release path at 722/936 tokens

Accept r1-engine F3/F10/r2 F4, r2-hardware F10, r2-kernel F76/F101, workflow F7/F18/r2 F15. q4_prefill splits n into ceil(n/1024) balanced chunks (qwen4_host.inc:703-733): scored pp2048 (2,167 tokens) is 3 chunks of ~722/723; pp8192 (10,300) is 11 chunks of ~936/937; CFG-06 G9_PCHUNK=2048 would make 2x1084 and 6x1717. Each chunk re-dequantizes dense weights and runs full q4_mtp over all pairs; pp2048's last chunk (pbase~1445, end 2167>lim 2051) sends all 722 tokens through QSA (qwen4_qsa.inc:830,848). The shipped prefill profile is g9-gen --pp2048 2x1024 MTP-off, and the decode profile fails at default ctx 4096 (profiler.py:67-69, four rocclr blit kernels). PF-02, T-119, T-158, T-151 and T-163 must use the release server path, 2,167/10,300 tokens, MTP pairs, QSA and host KV; CFG-06 gate result must be checked first. All MTP/prefill ticket arithmetic must use P=722/936 (or 1084/1717 under CFG-06), not 1024.

Because: qwen4_host.inc:703-733; qwen4_qsa.inc:830,848; forge/profiler.py:67-69; run/logs/baseline/baseline-0-server.log prompt sizes; results/profile/PROFILE.md.

Overrules: Overrules research line 309's 8 pair passes and any ticket using P=1024.

### 12. Release MTP configuration and host-serialized cycle govern spec tickets

Accept r1-engine F4/F5, r2-engine F5, r2-hardware F8, quant F111, workflow r2 F7. The release starts --mtp auto --mtp-file with the 12-07 head and logs depth 6, gap 4, draft_vocab 65536, controller off, DraftStop logistic pmin .5 / pdrop .3 active (baseline-0-server.log:4-5; mtp_head.cpp:86-106). CFG-11 (G9_SPEC_VOCAB) is a no-op under the head file; T-120 (G9_MTP_VOCAB) is the real override. A cycle can run up to 5 single-pair m.mtp steps (r2-engine F5 corrects r1-engine's 6), each followed by draft()->topk_rows with 2 launches+2 D2H+rank sync, then verify forward_n and settle topk_rows: up to 7 host rounds/14 rank syncs. Draft cost 0.98 ms/step is another machine's number; T-119 must measure phases here, T-118 must cover DraftStop (not only SpecCtl). T-136 must include the +272.8 MiB/card device embed table for device-side acceptance.

Because: baseline-0-server.log:4-5; mtp_head.cpp:86-106; spec_ctl.h:49-57,105-123; qwen35.hip:4234-4270; qwen4_host.inc:752.

Overrules: Overrules SPEC-02's assumption that SpecCtl adaptive depth is active; corrects engine r1's up-to-6 steps to up to 5.

### 13. Gate blind spots and broken release.full_gate accepted; fix via measurement tickets and owner report

Accept r1-engine F6, r2-engine F6/F11, r2-hardware F15, r2-quantization F101/F116, workflow F1/F7/F9/F17/r2 F6/F7. The gate's KLD runs g9-kld at ctx 512 with load_mtp=false and prefill_chunk 512 (g9-kld.cpp:51), so MTP, QSA (>2051) and host KV are untested; width check covers 10 of 24 widths (forge/bench.py:21) on 112 tokens and never reaches QSA/host-KV miss; q4_mtp prompt-pair/draft0/verify parity is unchecked; release.full_gate calls judge_kld(c,k,k) so the quant step is always 0, A/B passes score>-0.5% in 1 round ignoring by_metric/texts_equal, release.py:171 treats non-empty ok=False as success, and only tags[:5] are walked. T-135 (all 24 widths + 64K host-KV), T-151 (release-path QSA/host-KV parity 2K-64K), T-163 (q4_mtp pairs/draft0/verify parity), T-165 (candidate quant GGUF parity+acceptance), T-154 (4 vs 12 chunk KLD) and T-133 (A/B noise) are the executable responses. Report release.py/bench.py defects through T-160/T-167; agents do not edit forge/.

Because: forge/bench.py:21,237-284; forge/release.py:106-172; g9-kld.cpp:51; qwen4_qsa.inc:568.

Overrules: Overrules any claim that hg9 exact/width/KLD covers the release QSA/MTP path.

### 14. G9_PARTS misattribution accepted; T-148 must fix outer and inner boundaries

Accept r1-engine F7, r2-engine F7/F91, quant F131. PartProf charges ev[i-1]->ev[i] to kind[i] (qwen35.hip:3044-3078), while out_gdn/out_attn/rs_ksum record inner POTHER/PJOIN events on the same stream (qwen35.hip:3091-3094,3161-3170; qwen4_host.inc:556-616), so GDN and attention go negative (width 1: gdn -0.011 ms, attention -0.004 ms, other 3.650 of 8.662 ms=42%) and LM head runs after the last event. T-148 must guard inner part() calls (thread-local depth/tag) AND add outer buckets for ts_sum/exchange, PLE and LM head; flipping kind[i] alone still mislabels. Re-profile with G9_PARTS=1 at widths 1,5,8 and require positive GDN/attention and bucket sum within 5% of untraced g9-vbench. Do not size DEC-03/T-152/T-104/quant effective-rate claims from the current PROFILE.

Because: results/profile/PROFILE.md:6-12,67-76; qwen35.hip:3044-3078,3091-3094,3161-3170; qwen4_host.inc:556-616.

Overrules: none

### 15. Cancellation and slot serialization: port upstream G9_SPLIT_CANCEL (T-149)

Accept r1-engine F8, r2-engine F8/F96, workflow F16. Server read/feed runs to completion; Job::cancel is checked only in emit() (g9-server.cpp:449-451,538-589,764-815,1484-1510); release n_slots=1 has no yield_fn and pf_yield returns immediately when comm_ is non-null (qwen35.hip:3722-3724), so a disconnect during a 30K-196K prompt burns both cards and two slots serialize under row split. Withdraw r1's new-callback design: T-149 must port upstream-pin a14ed03's G9_SPLIT_CANCEL handshake (rank0 split_stop/pf_dec via pf_arr, split_edge checkpoint, both ranks throw same n_past, ts_run closes handshake, G9_SPLIT_CANCEL=0 fallback), wire cancel/gone_edge for non-stream+/v1/messages, and reset state. T-134 tests disconnect at 2K/32K after T-149; document serialization.

Because: g9-server.cpp:449-451,538-589,764-815,1484-1510; qwen35.hip:2529,3722-3724; upstream-pin a14ed03.

Overrules: Overrules r1-engine's proposed new cancel callback ticket (superseded by upstream port).

### 16. kstats and decode profile broken; drop T-131, execute T-157/T-158

Accept r1-engine F9, r1-kernel F12, r1-workflow F6, r2-engine F10, r2-kernel F116, r2-workflow F17. hg9 kstats prints '0 kernels, 0 listed' because forge/profiler.py:96-108 calls bare llvm-readelf, which LLVM 23 rejects when argv[0] has no slash; with absolute $ROCM_PATH/llvm/bin/llvm-readelf the same .co files give 266 (qwen35.hip), 104 (gemm.hip), 83 (mv_gfx900.hip) kernels. T-131 asks an agent to edit forge/profiler.py and forge/cli.py, forbidden by roles/_common and not executable by the ticket runner; drop T-131 (priority 0, controller/owner one-line fix reported via T-160). Raise T-157 for the CPU-only workaround and trunk kernel table; T-158 re-measures decode with --ctx>=16384 and release env after T-140, since PROFILE.md's decode rows are four rocclr copy/fill kernels from a failed ctx-4096 run. Document that '0 kernels' is a tool failure and purge any poisoned kstats cache.

Because: forge/profiler.py:67-76,96-108; run/scratch/review-kernel/kstats_run.log; kstats_*.json; results/profile/PROFILE.md:67-76.

Overrules: Overrules r1-kernel/r1-workflow recommendation to apply T-131 or raise it to 80; refuses agent edits to forge/.

### 17. Ticket hygiene: paths, 8 dangling depends, cost-L, overlaps, worktree reset

Accept r1-workflow F11-F15, r2-workflow F19, r2-hardware F13, r2-engine F15, quant F121/F136. forge/tickets.py silently ignores missing depends ids; map the 8 dangling deps: T-141/T-142/T-143->T-140, T-130->T-129, T-139->T-136, and remove/sequence T-109, T-115, T-126 references. Remove forbidden/missing paths from tickets: forge/gguf.py, forge/bench.py, forge/profiler.py from T-121/T-123/T-124/T-131/T-133; normalize run/engine/* in T-136..T-140/T-142 to src/.../tools/...; drop nonexistent tools/quantize/quantize.cpp (use $HG9_RUN/llama.cpp/build/bin/llama-quantize). T-155 kind quant->measure. 13 cost-L tickets exceed the 150-min agent timeout; split or cap (T-121 kernel-only M, T-156 split, T-109/T-132 bounded). Sequence same-file tickets: qwen4_rsplit T-101->T-102->T-145->T-103->T-105; bundle mv.hip/mv_gfx900 changes (T-121/T-123/T-156) to pay the ~26-min rebuild once. T-159 performs the audit against a live campaign.json snapshot (not workflow/backlog.json). Report the -f -B worktree reset that deletes untracked scratch and the tickets.py missing-dep ignore to the controller; no agent edits forge/.

Because: forge/tickets.py:13,95-121; forge/agent.py:258,327; run/state/campaign.json ticket fields; research R11 build 27 min.

Overrules: Overrules any ticket file list naming forge/ or run/engine/ paths; accepts r2-workflow F13/F19 corrections.

### 18. Controller/process blockers reported; adjudication fits current 300-item schema

Accept r1-workflow F1-F5/F19, r2-workflow F1-F4/F6, r2-engine F14, r2-quantization F136/F151. Confirmed defects: release.py:171 treats non-empty ok=False gate result as success and walks only tags[:5]; release.full_gate A/B accepts score>-0.5% in 1 round ignoring by_metric/texts_equal and judge_kld(c,k,k); campaign.py:546-576 marks ready when a code reviewer fails (rv=None); campaign.py:938-939 starts non-config agents only while fewer than 8 ready code, quant or measurement tickets exist (config/host and gating are not counted; 16 ready/76 queued was blocked); Lease resets t0 while HALT exists (forge/gpu.py:395-410), so a gate can block forever and recover() attempted a reboot at 02:15-02:17; ApiDown at prepare returns 1 into Restart=on-failure. These are owner/controller fixes, forbidden to agents; T-160 and T-167 document reproducers. The running adjudication prompt now carries maxItems 300 for backlog/decisions/new_tickets, so this output ranks all 76 open tickets (65 kept, 11 dropped) and 46 decisions without schema failure; if the service still holds the 23:38 schema snapshot (70/60), the owner must restart it. Note current STATUS shows 7 implementing and 16 ready; the guard counts only ready code, quant or measurement tickets, and non-early code also waits on design_ready.

Because: forge/release.py:106-172; forge/campaign.py:546-576,938,1120-1129; forge/gpu.py:395-410; workflow/schemas/adjudication.json; run/STATUS.txt.

Overrules: Overrules workflow r2 B1's assertion that adjudication is impossible under the current prompt contract; accepts its controller-defect findings.

### 19. Quant KLD blocker: use 12 chunks, baseline 0.027525/0.030889, limits in forge/config.py

Accept r1/r2-quantization blocker and kernel/engine endorsements. roles/implementer-quant.md:7 and T-124 still say --chunks 4 against 0.026472 decode / 0.0181 prefill and point to QUANT_KLD_STEP in config.env. The controller runs g9-kld --chunks 12 against run/kld/Qwen4-35B-A3B-UD-Q4_K_XL-12.kldbase (forge/bench.py:252-255) with results/baseline.json baseline_kld 0.027525 decode / 0.030889 prefill; QUANT_KLD_STEP=0.004 and QUANT_KLD_TOTAL=0.010 are in forge/config.py:29-30, while config.env:32-33 has only KLD_STEP=0.003/KLD_TOTAL=0.006. T-124 how must be rewritten now (CPU text) to --chunks 12, baseline 0.027525/0.030889, V0 control, paired repeats, PPL/median/p99/max, GSM8K/long prompt; add depends T-124 to T-121/T-122/T-123/T-156 and T-124/T-154 to quant ordering. Raise T-124 (92), T-154 (79), T-155 (83), T-153 (94). T-166 fixes roles/implementer-quant.md:7; directive/spec v2 name both config sources. Report that config.env lacks QUANT_KLD_STEP.

Because: roles/implementer-quant.md:7; forge/bench.py:252-255; forge/config.py:29-30; config.env:32-33; results/BASELINE.md:16; results/baseline.json baseline_kld.

Overrules: Overrules r1-workflow's claim that the quant limits live in config.env; confirms quant blocker.

### 20. KLD noise: treat KLD as whole-model drift bound, not per-class resolution

Accept r1-quantization F8, r2-quantization F41/F116, r1/r2-engine F5/F11, workflow F10. Per-class dense Q6_K deltas (+0.0005..0.0014) are at or below metric noise: spec.md:76 says one reordered fp32 sum moves KLD by thousandths; R13#15 shows slice dependence 0.00109; env.md:203 G9_RS_KO 4x512 decode 0.0295 vs 0.0283; judge_kld keeps only mean KLD/top-1 and discards PPL/median/p99/max; GSM8K 200 items has ~2 pp resolution and no long-prompt quant check. T-124 must run paired repeats with a V0 control at 12 chunks; judge single changes only above noise; gate stacks on quant budget + paired GSM8K lost/won + T-165 long-prompt/QSA/MTP parity; record PPL/median/p99/max. Do not cite a +0.0005..0.001 KLD as proof a class is safe. BF16+imatrix byte-preserving variants (T-155) avoid spending budget on unrelated tensors.

Because: docs/spec.md:69-76; forge/bench.py:266-284; research R13#15, R08#11-12; roles/implementer-quant.md:7.

Overrules: Overrules any claim that single-class KLD or PPL alone certifies a quant class.

### 21. Quant per-class ledger and ticket caps; shared-expert saving is once, not doubled

Accept r1-quantization F2-F7, r2-quantization F16-F36/F76-F91, kernel F161, workflow r2 F12. Publish T-153 ledger before quant kernels. Corrected aggregate savings: T-121 GDN attn_qkv_gate+ssm_out Q8_0 0.8022+0.2674 GB -> Q6_K saves 243.8 MB/token = 0.306 ms/pass at 796.3 GB/s (~1.4-1.7% score), needs new v4 Q6_K matvec K=2048/4096 NT1..24 and T-124/T-155; T-122 hc up 178.26 MB/card mirrored -> Q6_K saves 81.3 MB/token aggregate = 0.102 ms ceiling (~0.5-0.85%), needs Q6_K decoder in 16.8-24 KB mixer kernels; T-123 lm head 417.2 MB Q6_K -> Q5_K saves 67.5 MB/token = 0.085 ms (~0.5-0.6%, KLD unpublished, borderline gate), Q4_K 131 MB risky; T-156 attention Q6_K saves 66 MB/0.083 ms but high KLD risk; shared expert Q8_0->Q6_K saves 30.5 MB/token = 0.038 ms (half rows per card; refuse hardware's 2x=0.077 ms); routed experts all-Q4_K saves 102 MB but KLD/GSM8K risk high; router/PLE/indexer/state no standalone tickets (keep state F32, router BF16). T-153/T-155 first; T-121 -> T-122 -> T-123; T-123/T-156 low priority 61/32.

Because: results/ceilings.json by_class/types; GGUF sums (attn_qkv_gate 802,160,640 B, ssm_out 267,386,880 B, output.weight 417,177,600 B); qwen4_rsplit.inc:1159-1170,761,783-812,928; mv_gfx900.hip:452.

Overrules: Overrules r1/r2-hardware shared-expert double saving (61 MB/0.077 ms) and traffic double count; overrules T-121/T-122/T-123 original priority/4% figures.

### 22. T-152 dropped: v4-padded rows are VRAM-only, not HBM traffic

Accept r2-kernel F81/F83, refuse r1-quantization F4/F21, r2-quantization F81 and r2-hardware F12/F13. Default paths never read padded rows 260..319 of hc down_inject: k_hcw wraps the 5th row group with lane&3 (qwen4_mixn.inc:501), k_hcfn the same (:53), k_hcx also wraps (:784,796), and prefill k_dq_q8v4 returns for r0+lane>=N (gemm.hip:348, bounds to N=260); repack.cpp:44 stores n_rg=ceil(N/64)=5 groups but only 4 rows of the last group are addressed. Only non-default fallbacks (G9_HC_W=0/G9_HC_F=0, G9_HC_P=2, G9_HC_FN=0) read padding. The padding is 41.78 MB/card of VRAM, not 83.56 MB/token of HBM read; a tail kernel would add ~0.12 ms launch cost. Drop T-152 (priority 0); record padding in T-136/T-142 VRAM ledger only; refuse quant's 0.105 ms/pass and hardware's traffic 0.0836 GB/token.

Because: qwen4_mixn.inc:53,501,784,796; qwen4_dec.inc:190,569; gemm.hip:345-348; repack.cpp:44; qwen4_host.inc:156-160.

Overrules: Overrules quant r1 F4/r2 F81/hardware r1 F13/r2 F12 that credit 60 padded rows as HBM savings; confirms kernel r2 F76/F81.

### 23. T-145/T-103/T-105 active k_ffm instantiations corrected; T-145 first

Accept r2-kernel F86, r2-engine F71, r2-kernel F31/F56. The active k_ffm<...,3> instantiations in the 40-layer main model are 16 layers Q4_K/Q5_K (28,364 B code, 2 VGPR spills, 57 SGPR spills), 16 layers Q5_K/Q6_K (29,384 B, 0 VSPILL, 63 SSPILL), 8 layers Q4_K/Q6_K (27,884 B, 0/45); k_ffm<Q5_K,Q5_K,3> (30,652 B, 6 VSPILL, 77 SSPILL) is blk.40 only and is not loaded with --mtp-file (qwen35.hip:2428-2430,2474). Correct T-145's why and split the shared-expert chunk out of all three active FM3 templates before T-103/T-105 add code; T-145 acceptance target <=28 KB/0 vspill is tight (0.4-1.4 KB headroom). Cap T-103 at 0.5-0.7% (width-5 shared duplication 66.85 MB/card = ~0.39 ms = 2.75% of 15.1 ms pass), T-105 at 0.2-0.4% (k_ffm FM1 21,800-22,816 B, 0 vspill; k_ffm<Q4_K,Q5_K,1> 21,800 B, and 22,248 B is k_ffm<Q5_K,Q5_K,1>). Serialize order T-101->T-102->T-145->T-103->T-105.

Because: run/scratch/review-kernel/kstats_qwen35.json: k_ffm<12,13,3>, <13,14,3>, <12,14,3>, <13,13,3>; GGUF tuple count 16/16/8 (+blk40 1); qwen35.hip:2428-2430,2474; qwen4_rsplit.inc:756,1173-1180,1241-1258.

Overrules: Overrules r1-kernel F6/T-145 why (30,652 B/17-layer Q5_K/Q5_K template) and engine r2 F71/T-145 stale numbers; confirms kernel r2 self-correction.

### 24. T-106 capped 1.5-2.0% with TB=2 and split weight halves

Accept r1-kernel F7, r2-kernel F36/F91, engine F36, hardware F; refuse the 1.58x assumption. ISA dump of trunk e02a9b2 k_mmqk_lp<Q4_K,16,4> inner loop is 1607 instructions per 16-token/64-weight chunk (~100 inst/token: 512 v_pk_mad_u16, 513 unpack SALU, 259 float/int, 64 scalar loads, weight setup); removing unpack gives ~73 inst/token, a 1.37x ceiling before extra bytes/latency, not 1.58x. The proposed 136 B record doubles activation bytes/VGPR vs 72 B q8_1; TB=4 needs ~136 VGPR and spills. Build TB=2 (68 VGPR activations), q[32] split in two ib halves (16 pk2 live), 9 u32x4 loads per token in flight, next chunk's 8 weight dwords overlapped, and write hidden records directly in a k_swiglu_q8 variant; measure isolated k_mmqk_lp first; T-146 before. Cap expected gain 1.5-2.0%*score (priority 88, after PF-02/T-140).

Because: run/scratch/review-kernel/gemm.co objdump loop 0xa2960..0xa4e74; kstats_gemm.json Q4_K 77 VGPR/23 sspill, Q5_K 95/22, lp6 94/26; mmqk_pk.inc:80-103,124-190.

Overrules: Overrules r1-kernel F7's 1.58x ratio and T-106's TB=4 136 B design; confirms kernel r2 F91 cap.

### 25. DEC-03 capped 0.4-1.2% and exact norm design amended

Accept r1-kernel F8, r2-kernel F41/F96, engine F41, hardware F; refuse 2.5%. Upstream's +2.0% plain decode (131.9->134.6 tok/s, R03#1) translates to +0.4% score at plain weight 0.20 and +1.2% if all decode widths gained 2%; not +2.5%. Exactness constraint: the current gated norm computes two 64-lane shfl_xor trees over channels 0..63 and 64..127 then ss=red[0]+red[1]; splitting into four 32-column partials changes association and is not bit-equal. The port must use g9_sdot4 (no v_dot4 on gfx900), own the 4 blocks/head design with 512 threads, publish 32 v values to scratch and replay the exact two-tree order (or block0 publishes sc), keep state FP32, verify widths 1..24 with hg9 exact. Grid 64 (16 heads x4) vs current 16 blocks/512 (16 of 64 CUs) is the real occupancy lever; 79 VGPR/0 spill/7.2 KB. Sequence after T-148/T-158; expected 0.4-1.2%, priority 68.

Because: R03#1; qwen35.hip:378-397,412-421,3193-3196; kstats_qwen35.json k_gdn_head<128,1,true> 79/0/0/2120/7236.

Overrules: Overrules r1-kernel F8 vote's four-partial exactness recipe and DEC-03 2.5% gain; confirms kernel r2 F96 amendment.

### 26. T-104/T-117: private barrier counter, wave count, timeout; T-104 exact first

Accept r1-kernel F9, r2-kernel F121, hardware F; T-102/T-104/T-161 constraints. k_hcw launches 60 blocks x 512 and shares g9_hcfn_arrive with k_hcfn (qwen4_mixn.inc:4,8-9,533,541); changing the grid to 64 blocks breaks target=(a/G+1)*G and hangs. A private g9_hcw_arrive (or k_hcx pattern) plus wall_clock deadline is required. A 64x128 up kernel has only 2 waves/block (2 SIMDs/CU) if one block/CU; prefer one 64x512 kernel remapping down/up waves across all 64 CUs (or >=128 blocks/256 threads), keeping all 4 streams per channel in LDS. T-104 exact is first (cap 0.4-0.7%, priority 71); T-117's 2-lane/row repack changes K=256 fp32 sum order, is non-exact and KLD-gated, cap <=0.4%, priority 48. Both require bounded waits per T-161.

Because: qwen4_mixn.inc:4,8-9,373,382,501,533,541,631; qwen4_host.inc:126-129; kstats k_hcw<4> 112 VGPR/0/20,660 B.

Overrules: Overrules T-117's 1.5% gain and any 64-block launch reusing the shared barrier counter.

### 27. T-102/T-101/T-128/T-147/T-144 design and gain caps

Accept r1/r2-kernel votes (T-102 F126, T-101, T-128 F176, T-147, T-144) and engine/hardware/quant endorsements. T-102: k_ffm<Q4_K,Q5_K,1> 128 VGPR/512 threads = full CU, keep grid 64 for gbar; 36 gate/up items x8 waves on blocks 0..35 leave 28 CUs idle; map task t=item*8+sb to block=t%64, wave=t/64, write 2 floats/lane to ~147,456 B scratch, sum sb0..7 in fixed order, bounded spin/counter with wall_clock timeout, keep shared items 0..3, G9_FFN_GU64=0 fallback, cap 0.5-0.8% score (priority 85). T-101: router rows over all 64 blocks, exact cap 0.2-0.4% (priority 67). T-128: k_gemm_hk 85 VGPR/10,240 B LDS/7,424 B code, loop 685 inst = 384 v_pk_fma_f16, 54.4 ms/card/run at 6.49 TF/s (3.73% pp2048 wall); rewrite 96x64/192 threads/TT8x4/DepthU16 double-buffered keeping exact 256-k fold order and <=84 VGPR, cap 0.35-0.7% score (priority 81). T-147: k_router_gemm 32x32 prefill 215.6 ms of 7,982 ms profile (2.7%), exact FP32 32x64/64x32/64x64 tiles selected by nt, keep 32-term tile sum order, cap 0.3% (priority 59). T-144: g9_code_pf budgets (HCW_KB=15 vs 16.8-20.7 KB; HCX_KB=14 vs 15-24; k_hcfn 17 vs 17.5-20.3; k_ffm 20/23/27 vs 21.8-30.7 KB including blk.40; 21.8-29.4 KB active) must be sized per instantiation after T-146/T-157, exact, cap 0.3-0.4% (priority 89).

Because: kstats_qwen35.json/gemm.json; qwen4_rsplit.inc:747-760,794-816,903-990; qwen4_mixn.inc:372,642; research R10#14; run/scratch/review-kernel/gemm.co.

Overrules: Overrules original T-102 0.8% without scratch/timeout notes, T-104/T-128 higher estimates, and any claim that code-pf budgets already cover hot code.

### 28. PF-04 capped ~0.8% (0.5-1.0), not 8%; T-128 first

Accept r1-kernel F26, r2-kernel F111, r2-hardware F8, engine F11, workflow F5. pp2048 profile dense FP16 GEMMs total 311.9 ms/card/run of a ~1,459 ms profile wall (1,544 ms another estimate), of which HB+HK FP16-accum is 272.8 ms / 3,664.8 GFLOP and HSS FP32 attention is 39.1 ms at 5.3-8.6 TF/s. At 17.66 TF/s on HB+HK, saving ~65 ms = 4.5% of pp2048 wall = at most +0.9% score weighted to pp2048 (.20) or +1.8% if all three prefill prompts scale; realistic T-128 at 12-13 TF/s saves 25-27 ms = ~0.35-0.7% score. Set PF-04 expected_gain ~0.8% (0.5-1.0), confidence ~0.3, priority 58, dependent on PF-02/T-141; make T-128 the first concrete GEMM step; only write a second hand GEMM if PF-02 shows a shape consuming >15% of wall. Remove +8% and 14-17 TF/s claims.

Because: results/profile/PROFILE.md:31-65; research R10#13; results/baseline.json pp2048 1403.711; qwen4_host.inc:703-733.

Overrules: Overrules PF-04 +8% and r1-engine's 1.5-2% cap (kernel r2's 0.5-1.0% is tighter); overrules r2-kernel/r2-hardware 1.8-2.3% upper estimates as requiring 17.66 TF/s everywhere.

### 29. MTP ticket overlaps and exactness: drop T-111/T-114, T-125 first, T-163 parity

Accept r1-kernel F10, r2-kernel F131, r2-engine F136, quant F111, workflow F15. T-125 (skip MTP h ts_h broadcast for hcat_/hpend_/hbuf_/mtph_) subsumes T-111 (hbuf_/mtph_); drop T-111 (priority 0). T-108 (exact=false) and T-114 (exact=true) implement the same last-pair/KV-only catch-up and disagree on exactness; the gate only proved nt=1..24 forward_n equality at 10 widths on 112 tokens, not the q4_mtp pair path, and switching last column from batched nt=n to nt=1 can change fp32 sum order. Drop T-114 as duplicate, keep T-108 non-exact until T-163 verifies q4_mtp pairs/draft0/verify logits and T-125 lands first (priority 66); T-108 priority 49. T-126 (token-parallel MTP prefill pairs) overlaps T-125 ts_h and T-127 whole-R; sequence after T-125, low priority 33. Replace every P=1024/32 MiB/8-pass arithmetic with scored chunks 722/936 (22.6/29.3 MiB each way, 4.3-5.5 ms/chunk, ~0.4-0.6% score) and CFG-06 1084/1717. T-163 is the required parity probe (priority 65).

Because: qwen4_host.inc:679-684,730,742-793,752; qwen35.hip:2359-2365,4139; BASELINE.md:18; tickets T-108/T-111/T-114/T-125/T-126/T-127/T-163.

Overrules: Overrules T-114 exact=true claim until proven and double counting of T-111+T-125 or T-125+T-126 gains.

### 30. MTP engine tickets: T-119/T-118 first; SPEC-01/T-115 merged lever cap 1-1.5%

Accept r1-engine F4/F5, r2-engine F5, hardware F8/F111/F116, quant F111, workflow r2 F7/F15. T-119 profiles the 0.98 ms draft step by phase on this rig (G9_MTP_PROF/G9_SRV_PROF) and T-118 measures/tunes the active DraftStop rule over DraftStop::see and SpecCtl; both precede SPEC-01, T-115, SPEC-02 and T-150. SPEC-02's premise that SpecCtl adaptive depth is active is wrong for the release (depth6/gap4/vocab65536/controller off/DraftStop); T-118 covers the real rule. SPEC-01 (device acceptance->follow->draft with one round-boundary wait) and T-115 (lone-slot round chaining) are the same lever: merge/sequence, never sum gains; cap combined MTP engine gain 1-1.5% not 4%; require T-136 fit for +272.8 MiB/card embed table and T-161 bounded deadline. Priorities: T-119 87, T-118 64, SPEC-01 63, T-115 62, SPEC-02 47, T-150 38.

Because: baseline-0-server.log:4-5; mtp_head.cpp:86-106; spec_ctl.h:49-57,105-123; qwen35.hip:4234-4270; qwen4_host.inc:752.

Overrules: Overrules SPEC-02 premise, SPEC-01 4% and T-115 independent gain; overrules r1-engine's 6-step/22-kernel claim (5 steps, r2 corrects).

### 31. PF-01 QSA scope: 33% of pp2048 and 82% of pp8192, needs >2051 parity

Accept r2-kernel F101, r1/r2-engine F1/F3, hardware; refuse r1 PF-01 vote/R03 scope that pp2048 is untouched. The scored pp2048 prompt is 2,167 tokens split into ~722/722/723 chunks; the last chunk starts at pbase~1445 and ends 2167>lim 2051, so all 722 tokens (33%) take QSA selection (qwen4_qsa.inc:830,848); pp8192 (10,300 tokens, 11x~936) has chunks 2..10 (~82%) through QSA. pp512 (~0.5K) is untouched. The exactness gate cannot see this path (width checks 112 tokens, KLD ctx 512). Require T-151 parity at 2200 and 4096 tokens (and T-135 all widths/64K) before accepting PF-01/seed-pf-att; PF-01 is already ready and on trunk seed/pf-att, keep verification; expected ~0.4-0.6% score.

Because: qwen4_host.inc:703-733; qwen4_qsa.inc:552-555,806-820,830,848; run/logs/baseline/baseline-0-server.log prompt sizes; forge/bench.py:21; g9-kld.cpp:51.

Overrules: Overrules r1-kernel PF-01 vote/R03 assertion that pp2048 is untouched by QSA; corrects engine r1's 'last chunk all 722' wording to 722 of 2167.

### 32. Unbounded waits and 30 s poll limits: T-161 deadline rule; T-132 isolation

Accept r1-hardware F11, r2-engine F141, r2-kernel F151, r2-hardware F9, quant F131. Correct hardware F10's 'no kernel poll limit': tsplit/q4_rsplit flag waits already carry 30 s wall_clock64 limits (tsplit.inc:32-35,63-66,121-124,186-189,291; qwen4_rsplit.inc:36-39,52-55,477-480,727-730,741-744,1064-1067); however T-132's rolled-kernel swap still hung pp4096 >560 s vs 2.52 s baseline, meaning waits are outside/defeat the timeout or set error without stopping peers. With one reboot left and GPU1 reset history, add a spec/workflow rule that every cross-card flag, grid/barrier spin, device-side chain and persistent kernel has a wall_clock deadline with error flag and host fallback; wrap every experiment in an explicit host timeout (<=40 s for hang trials); health-check after timeouts. T-161 implements deadline plumbing (priority 86, before new spin kernels T-102/T-104/T-115/SPEC-01/DEC-04); T-132 isolates the pp4096 hang with unchanged-.co control and per-family timeouts (priority 37).

Because: tsplit.inc:32-35,63-66,121-124,186-189,291; qwen4_rsplit.inc:36-39,52-55,477-480,727-730,741-744,1064-1067; qwen4_mixn.inc:4-10,533-541; research R11 T-132.

Overrules: Overrules hardware F10's claim of no poll limits; confirms engine r2 F141 and kernel r2 F151.

### 33. Prompt-cache/checkpoint parity probe (T-164) and live-server parity (T-134)

Accept r2-engine F146, r1-engine F26, workflow F16, quant F101. Release server saves/restores checkpoints and reuses prefixes (g9-server.cpp:764-815,1212-1220,1500-1520; baseline log 'prompt 79 (78 reused)' and reuse mismatch warning), and edit weight 0.05 depends on it; no gate compares cached/checkpoint-restored continuation to a cold server, and soak has no multi-turn prefix case. T-164 compares greedy continuation after prefix reuse/checkpoint restore at 2K/32K/64K and mid-prefill disconnect (after T-149) against a cold server on the same full prompt, including --slots 2 (priority 36); fold into T-134. T-134 runs live-server parity smoke (stream/non-stream, /v1/messages, tools, sampled determinism, 2 slots, cancel during prefill) with existing tests/api.py/soak.py (priority 57). T-151 covers QSA/host-KV release-path logits (priority 56).

Because: g9-server.cpp:449-451,538-589,764-815,1031-1149,1212-1220,1500-1520; baseline-0-server.log:42-49; release.py:87-102.

Overrules: none

### 34. A/B noise calibration (T-133) before trusting small accepts

Accept r1-workflow F19/F20, r2-workflow, engine/hardware; raise T-133 to priority 72. CFG-01 was accepted +1.084% with SE ~0.724 (from baseline runs/gate logs); the gate's +0.5% line with 1-round A/B has a material false-accept/false-reject rate (workflow analysis ~17% false accept at 0%, ~77% at +1%). T-133 calibrates A/B noise from baseline runs and gate logs on CPU and reports to results/; it cannot change the owner's +0.5% threshold or A/B rule, which are controller-owned. Use T-133 results to set T-154/T-124 repeat counts and to interpret marginal accepts; report controller weak A/B (score>-0.5%, max_rounds=1, ignoring by_metric/texts_equal) in T-160/T-167.

Because: forge/bench.py:204-226,266-319; forge/release.py:126-131; research R13#4; CFG-01 ledger +1.08% with SE reported by workflow.

Overrules: none

### 35. Build economy: no ccache, 27-min builds, prebuild order, CFG no-ops

Accept r1-workflow F9, r2-workflow F6, kernel F166, engine. Baseline build took 27 min (~08:59-09:26), dominated by mv.hip ~26 min; ccache is not on PATH and run/ccache-tool/ccache fails libfmt.so.10; campaign prebuild dict order let CFG-02/03/04 fill slots ahead of higher priorities. CFG-01 accept moved trunk without binaries and triggered a 26.5-min rebuild. CFG-02 was rejected after G9_RS_DMA=32 illegal memory access at qwen4_host.inc:319 and owner quarantine (events 02:01:32); CFG-06 (G9_PCHUNK=2048) is the one config change affecting prefill/MTP chunking and was gating when the GPU died; CFG-11 (G9_SPEC_VOCAB) is a no-op under the head file; CFG-02/03/04/07/08/11 are no-ops/slower and should be pruned so they do not consume gates. Report ccache/build-order/bin-copy and CFG-06 handling to owner/controller; T-159 audits sizes and same-file overlap; docs v2 state real build cost and 6-vs-10 implementer count.

Because: forge/engine.py:109-115; forge/campaign.py:952-960; run/logs/forge.log CFG-01/CFG-02/CFG-06 entries; run/state/events.jsonl 02:01:32; research R11#16; roles/implementer-quant.md:7.

Overrules: none

### 36. Docs v2 must rewrite stale numbers and claims; T-166 fixes role prompts

Accept r1-workflow F7/F22/r2 F22/#5/#22, hardware F, engine, kernel, quant. v2 documents must state: native TheRock ROCm 7.14/clang23, no Docker (amends D-13; INF-01 dropped); actual 150 W base/140 W current cap, 82/87/97 C trips, 3 trips, 1/2 reboots and failed 02:17 reboot; measured 13.97 GiB/card used/~2.05 free and node0 61.25 GiB free under 51.77 GiB plan cap (not 14.2/55); corrections to ceilings (5,479 nominal/hardcoded; 25.6/25.0%); decode/MTP ceilings from corrected ledger and separate MTP head; clang23 spills not clang17; widths check 10 of 24, not 1..24; implementer count 6 vs 10; orchestrator cadence and ALT_SHARE; report POWER_CAP_W=170 vs 150; HALT behavior and 'agents go on' false for GPU jobs; drop +60% sum and QNT-01/02; corrected M4/M5 and quant order T-124/T-155 -> T-121/T-122/T-123; T-152 removed; T-131 controller-only; T-166 rewrites roles/implementer-quant.md:7 and other role prompts to --chunks 12, forge/config.py limits, real cost-L limits, no forge edits, and the current hg9 commands.

Because: docs/spec.md, build-plan.md, decisions.md D-12/D-13/D-14, directive.md, workflow.md, agents.md, kickoff.md, orchestrator.md; roles/*.md; results/host.json; baseline logs.

Overrules: Overrules D-13 container premise and D-14 wording; overrules spec '1 to 24 widths', 'about a third', 14.2 GiB, 170 W, 6 implementers and +60% product.

### 37. Orchestrator/roles/controller contract mismatches reported

Accept r1-workflow F20, r2-workflow F20/F25, F22. forge/campaign.py:843-875 calls the orchestrator at fresh>=4 (or queue<10) then fresh>=6, while docs say once after six gate results; audit profile every six accepts uses the broken profiler; stalled() ends on empty backlog+orch_empty>=2 or no_agents; orch_stop tail>=6 after 20 h; ALT_SHARE=0.5 config not in docs; roles misstate 6 vs 10 implementers, healer scope, build time; code-reviewer env rule only Advice. These are documentation/controller contract mismatches; T-166 repairs role prompts, T-167 reproduces review/adjudication contract and ready-queue bypass for the owner; agents do not edit forge/. Priority T-166 84, T-167 52, T-160 53.

Because: forge/campaign.py:185-205,732-778,843-875; docs/orchestrator.md; docs/workflow.md; roles/_common.md; systemd/hg9-root.

Overrules: none

### 38. Config/env/VRAM enforcement and no-op CFG tickets

Accept r1-workflow F18, r2-workflow F8/F21, hardware F141. The spec's 0.8 GiB/card cap, host memory plan cap, and env-switch documentation have no gate or measurement; env-switch rule is only Advice in roles/code-reviewer.md:11-12. T-136/T-142 must add/enforce the memory ledger and VRAM-delta check (<=0.8 GiB/card, <=15.98 GiB total, node0 <=51.77 GiB plan) before model swaps and 196K configs; T-159 audits tickets for missing env/config declarations. CFG-02 (DMA from 32 KiB) is quarantined after illegal memory access/GPU reset; do not retest until T-143/T-109 audit copy-engine; CFG-03/04/07/08/11 are no-ops/slower and should not consume gate turns; CFG-06 must be gated first when GPUs return because all prefill/MTP chunk tickets depend on its result.

Because: docs/spec.md:88; roles/code-reviewer.md:11-12; run/state/events.jsonl 02:01:32; forge/bench.py; config.env.

Overrules: none

### 39. Measurement tickets promoted; T-140/T-141/T-142/T-143/T-135/T-151/T-163/T-165/T-157/T-146/T-153/T-154/T-158/T-133

Accept the reviewers' priority-0 finding: measurement/enabling tickets were seeded at 0 and cannot compete. This adjudication promotes them: T-140 100, T-157 98, T-146 96, T-153 94, T-159 93, T-124 92, T-136 90, T-144 89, T-106 88, T-119 87, T-161 86, T-102 85, T-166 84, T-155 83, T-154 79, T-135 78, T-158 77, T-148 76, T-141 75, T-142 74, T-162 73, T-133 72, T-163 65, T-151 56, T-143 55, T-129 54, T-160 53, T-167 52, T-165 46, T-132 37, T-164 36. PF-02 is already implementing (not in the queued list) and remains the first GPU profile after T-140; T-124 text fixes are CPU-only now. CPU-only tickets executable now under HALT (T-157, T-146, T-153, T-159, T-133, T-160, T-167, T-166, T-162 geometry, T-155 artifact prep after T-124 and T-168) are ordered before GPU-dependent ones; GPU measurement tickets wait for T-140/owner clearance.

Because: adjudication backlog below; run/STATUS.txt HALT/gpu_dead; review votes.

Overrules: Overrules seeded priority 0 for all measurement tickets and r2-workflow's T-159 30/T-146 45 low votes (raised because CPU-only work is the only work that can proceed under HALT).

### 40. SPEC-03 dropped; T-116 rare rows, SPEC-04 DFlash2, DEC-07 launches, DEC-08 fused GDN draft check

Accept r1/r2 votes. Drop SPEC-03 (priority 0): NMAX 32/31 loses 17-21% at p=.95 and wins only at p>=.99; prompt lookup up to 31 drafts is a probability regression on this head's acceptance. T-116 rare-token rows beyond fixed draft_vocab=65536: 512 BF16 rows=2 MiB/card, +1.7% on 14 prompts on RTX5090 (other machine), needs host ring/token histogram and T-119/T-120 acceptance; keep low priority 44 and add a CPU token-id frequency audit ticket. SPEC-04 DFlash2 drafter: GGUF not on rig, row split refuses DFlash2, VRAM ~2.05 GiB free under broken fit, needs T-136/T-142/T-134 + model acquisition; keep low 30, L cost. DEC-07 fewer launches: ~332.5 kernels/card x ~1.5 us replay = ~0.5 ms plain (~1% score absolute max), dependent fusion gains near 0; requires T-158/T-148 first, low 34. DEC-08 fused GDN draft check: upstream k_rsg_ver2 +1.7% MTP prose on MI50 = <=0.7% score, nt>=2 already 3 launches, must use g9_sdot4, preserve width 2..8 sum order and row split, after DEC-03; low 35. T-117 non-exact low 48; T-126 low 33; T-156 low 32.

Because: forge/campaign votes r2; research R07/R03/R09; qwen4_host.inc:742-793; qwen35.hip:3626,372-420.

Overrules: none

### 41. Cross-expert contradictions settled from source (summary)

Settled: (1) row-split traffic — source rules give 3.6666 GB/token, not hardware 3.8838/205, quant 3.7082, or R01 3.52/226; shared expert is read once (half rows/card), padding is VRAM-only. (2) T-152 — v4 padding is not HBM traffic; drop (kernel r2 F81 wins over quant r2 F81/hardware F12). (3) T-145/T-103 — active FM3 instantiations are 16 Q4_K/Q5_K + 16 Q5_K/Q6_K + 8 Q4_K/Q6_K; blk.40 Q5_K/Q5_K is not loaded (kernel r2 F86 over its own r1 F6). (4) Unbounded waits — 30 s poll limits exist in tsplit/q4_rsplit (tsplit.inc:32-35, etc.), contrary hardware F10; T-132 hang still real, so T-161 rule stands (engine r2 F141 wins). (5) Workflow early-port votes (DEC-02 95, DEC-03 92, DEC-05 88, DEC-06 78, PF-03 83, QNT-02 68) contradict its own findings and source; overruled. (6) HALT state — reviews' 01:54 clearance is stale: HALT re-latched at 02:03, GPU0 reset at 02:14, reboot failed 02:17, rocminfo sees 0 at 04:40; current state controls. (7) Quant KLD slice/limits — 12 chunks and forge/config.py limits control over 4-chunk/config.env text. (8) PF-04 cap — kernel r2 0.5-1.0% is the adopted bound over hardware/engine 1.5-2.3% and original 8%. (9) MTP engine gain — cap 1-1.5% over original 4%; SPEC-01/T-115 one lever. (10) Decode ceiling — 242.8 unique file ideal is not achievable traffic; corrected stream floor 217.2 tok/s dense (3.6666 GB/token) and long-context ~214.5.

Because: All citations in the individual rulings above; results/ceilings.json; qwen4_rsplit.inc; qwen4_mixn.inc; tsplit.inc; run/STATUS.txt; run/state/events.jsonl.

Overrules: overrules all contradicted votes/findings named in this item and the individual rulings

### 42. Ticket caps and caps edits: expected_gain corrections

Accept the reviewers' cap corrections and apply them to backlog fields/notes: PF-04 8%->~0.8%; QNT-01 5%->drop; QNT-02 4%->drop; T-121 4%->~1.4-1.7%; T-122 1.0%->~0.5-0.85%; T-123 ~0.5-0.6% borderline; DEC-03 2.5%->0.4-1.2%; DEC-08 1.5%-><=0.7%; DEC-07 2.0%->~0.5 ms ceiling; T-106 3.5%->1.5-2.0%; T-103 1.0%->0.5-0.7%; T-105 0.6%->0.2-0.4%; PF-03 3%->drop; PF-05 4%->~0.8% (only high-token experts, dequant write ~274 MB/layer/card); T-109 2.5%->~0.4%; T-117 1.5%-><=0.4% non-exact; T-152 0.5%->drop; SPEC-01 4%->1-1.5% merged; T-104 0.6%->0.4-0.7%; T-108/T-114 1-2%->~0.4-0.6% for 722/936 chunks; T-156 0.4%->~0.35-0.5% low confidence; SPEC-04 3%->keep low; T-111 0.7%->drop/merge; T-128 0.65%->0.35-0.7%; T-147 0.3%; T-144 0.4%->0.3-0.4%. No owner limit, gate threshold or controller file is changed.

Because: This adjudication's rulings and review vote/evidence; all cited above.

Overrules: Overrules original ticket expected_gain_pct where it exceeded source/arithmetic caps.

### 43. T-155 reclassified and new tickets added for residual risks

Accept quant F96: T-155 only builds a CPU tool and changes no served weights; kind=quant would make had_quant() true and relax later non-quant total KLD budget 0.006->0.010 while gating a tool ticket (campaign.py:661; bench.py:270). Reclassify T-155 kind=measure (or code) with lane=quant; keep depends T-124. Add two new tickets: (a) QNT-04 MTP 12-07 head block Q5_K/Q6_K derivative only after T-119/T-115/T-124/T-155 prove host serialization is gone and acceptance preserved (priority 12, expected 0.2%, confidence 0.25, exact=false); (b) T-168 CPU token-id frequency audit of scored prompt/reply token ids for draft_vocab=65536 and T-116 rare rows (priority 20, expected 0%, exact=true). Neither disturbs the current backlog ordering; T-155 kind fix is immediate CPU text.

Because: roles/implementer-quant.md:6; forge/campaign.py:661; forge/bench.py:270; docs/mtp-head.md; research R05/R08.

Overrules: Overrules T-155 kind=quant; adds two optional tickets without changing gates or limits.

### 44. T-143 SDMA event-wait and copy-engine audit before T-109/CFG-02

Accept r1-hardware F14 and r2-workflow/kernels: rig-facts SDMA event-wait-crawl warning conflicts with R12#4/#14 (no 2 ms stall for 8-64 KB/in-stream 1 MiB; default SDMA correct; large event-wait still open). CFG-02 G9_RS_DMA=32 caused illegal memory access at qwen4_host.inc:319 and owner quarantine. T-143 must resolve SDMA event-wait behavior for 2-16 MiB two-stream exchanges with explicit timeout; T-109 and any copy-engine retry wait for T-143 and bounded waits (T-161). T-109 capped ~0.4% and priority 50; PF-03 dropped; do not retest DMA config until audited.

Because: research R12#4/#14; sources/digests/rig-facts.md; run/state/events.jsonl 02:01:32; tsplit.inc:153-200.

Overrules: none

### 45. T-129/T-130 rocBLAS solution headroom and deterministic fallback

Accept kernel/hardware/workflow/quant votes: T-129 measures rocBLAS solution-index headroom for the 5 dense/attention GEMM shapes (HB 129.2 + attention PV 24.2 ms/card/run potential ~0.4-0.5% score), priority 54; T-130 pins faster solutions per shape only if T-129 shows API support on this ROCm, exact=false (different tile/GSU order -> KLD gate), env-gated G9_GEMM_SOL with deterministic fallback, priority 45. Fix dangling T-130 depends R10-02 -> T-129 in T-159 audit; do not count potential gain until measured on this rig.

Because: forge/tickets.py:101-104; research R10#11/#13; results/profile/PROFILE.md rocBLAS rows.

Overrules: none

### 46. PF-05 routed-experts prefill: only high-token experts; cap ~0.8%

Accept hardware/engine/kernel/quant/workflow votes: routed experts ~1,030.8 GFLOP/card/chunk; per-expert FP16 matmul needs dequant write of ~274 MB/layer/card (~55 ms/chunk at 398 GB/s) against current mmqk_pk ~171 ms/chunk; average ~22-29 tokens/expert at 722-936 token chunks, so only high-token experts (multiple experts reused across token groups) can pay. Sequence after PF-02 histogram and T-106; use combined dequant/GEMM, keep code <32 KB, exact/KLD per existing gate, expected ~0.8% (not 4%), priority 51. No new hand FP16 GEMM before PF-02 shows routed-expert share.

Because: research R10#13; PROFILE.md:31-65 (k_mmqk_lp 1,598 ms of 7,982 ms); gemm.hip/mmqk_pk.inc; workflow/quant r2 votes.

Overrules: Overrules PF-05 4% and any 'dequant all experts' estimate ignoring write traffic.

## Backlog order

| ticket | priority | note |
|---|---:|---|
| T-140 | 100 | FIRST: read-only post-trip GPU health and HALT/sensor audit before any GPU work. Current HALT 2026-12-20T02:03:32Z mem 100 C, trip 3, cap 140 W, GPU0 reset/VRAM lost/SMU fail at 02:14, reboot failed 02:17, rocminfo sees 0 at 04:40. Collect logs/sensors/BDF/link/root-port/dmesg, hand off to owner; never clear HALT/reboot. |
| T-157 | 98 | CPU-only executable T-131 substitute: run kstats with absolute $ROCM_PATH/llvm/bin/llvm-readelf on existing .co files, publish trunk e02a9b2 kernel table (266/104/83 kernels) in results/; warn that 0 kernels = tool failure; unblocks T-101/T-104/T-105/T-121/T-128/T-144/T-145/T-146. |
| T-146 | 96 | CPU-only ISA instruction/wait audit of hot gfx900 kernels (k_ffm, k_hcw, k_hcx, k_mmqk_lp, k_gemm_hk): run now under HALT with llvm-objdump on .co, verify instruction/waitcnt/code_pf claims, feeds T-144/T-145/T-106/T-102/T-104/T-128; no GPU needed. |
| T-153 | 94 | CPU-only now: publish measured per-class quantization ledger and corrected read bytes (3.6666 GB/token dense, 217.2 tok/s floor; unique main 3.2315 without blk.40; shared once; padding VRAM-only; hc/PLE/indexer mirrored; 12-07 MTP head 0.219 GB/draft step; per-class KLD expectations); corrects ceilings/spec/T-121/T-122/T-123 inputs. |
| T-159 | 93 | CPU-only read-only audit of open tickets against live campaign.json snapshot (not workflow/backlog.json): fix 8 dangling depends (T-141/142/143->T-140, T-130->T-129, T-139->T-136, remove T-109/115/126 refs), wrong forge//run/engine//tools paths, T-155 kind, cost-L>150 min, file overlaps, kind/lane; report to adjudicator/orchestrator; no mutation of run/state. |
| T-124 | 92 | Quant blocker/pre-requisite: fix T-124 how to --chunks 12 against -12.kldbase baseline 0.027525 decode/0.030889 prefill (not 0.026472/0.0181), V0 control, paired repeats, PPL/median/p99/max, GSM8K+long prompt; add depends T-124 to T-121/122/123/156; run after T-140. |
| T-136 | 90 | Fix Qwen4 fit ledger for row split, KV slots and host memory: fit.cpp uses full c0 not rs_config, S=8192 vs qsa_slots 12288, omits PLE 10.73 GiB mmap, host KV 5.16 GiB/slot, checkpoints 4 GiB/slot, page tables, node0 51.77 GiB cap; required before SPEC-01/T-115/SPEC-04/CFG-06/T-139/quant model swaps; CPU work can start now. |
| T-144 | 89 | Size g9_code_pf budgets to actual per-instantiation code (k_hcw 16.8-20.7 vs 15 KB; k_hcx 15-24 vs 14; k_hcfn 17.5-20.3 vs 17; k_ffm 21.8-30.7 KB including blk.40, active 21.8-29.4 KB, vs 20/23/27). Exact S, ~0.3-0.4%; after T-157/T-146; verify address < symbol end. |
| T-106 | 88 | Top prefill kernel lever: pre-unpack q8_1 into mmqk_pk layout, bit-exact. ISA shows ~100 inst/token (1.37x ceiling not 1.58x); use TB=2, split q into halves, write records directly; cap 1.5-2.0%; after T-146/PF-02/T-140. |
| T-119 | 87 | Profile the 0.98 ms MTP draft step by phase on this rig (G9_MTP_PROF/G9_SRV_PROF, acceptance by width): prerequisite for T-118/SPEC-01/T-115/SPEC-02/T-150 and draft-row quant; needs GPU after T-140; also fix profiler ctx bug via T-158/T-167. |
| T-161 | 86 | Bound every cross-card barrier and device-side wait with a wall_clock deadline, error flag and host fallback (including new spin kernels T-102/T-104/T-115/SPEC-01/DEC-04): existing 30 s limits in tsplit/q4_rsplit do not cover k_hcfn/k_hcw or defeat T-132 hang >560 s; 1 reboot left; S exact; before new spin kernels. |
| T-102 | 85 | k_ffm one-column gate/up spread over all 64 blocks, exact: 36 items x8 waves on blocks 0..35; map block/ wave, 147,456 B scratch, fixed sb0..7 order, bounded spin; keep grid 64x512; cap 0.5-0.8%; after T-145/T-161. |
| T-166 | 84 | CPU-only repair roles/*.md against controller tools/limits/gates: roles/implementer-quant.md:7 says --chunks 4/0.026472/0.0181 and QUANT_KLD_STEP in config.env (actual 12 chunks, 0.027525/0.030889, forge/config.py:30); document no forge edits, cost-L>150 min, 6 vs 10 implementers, HALT/GPU commands, native runtime, widths 10 not 24; roles are read at agent start and docs phase does not rewrite them. |
| T-155 | 83 | Build byte-preserving dense Q6_K/Q5_K GGUF variants from local BF16+Unsloth imatrix and UD base so non-target tensors are byte-identical; CPU-only tool/artifact (depends T-124 for valid KLD); enables T-121/T-122/T-123/T-156; RECLASSIFY kind quant->measure/code to avoid relaxing had_quant KLD budget. |
| T-121 | 82 | Best quant lever: GDN attn_qkv_gate+ssm_out Q6_K saves 243.8 MB/token=0.306 ms/pass (~1.4-1.7% score), VRAM -121.9 MB/card. Depends T-124 (12-chunk), T-155 byte-preserving build; new v4 Q6_K matvec NT1..24; reissue kernel-only M, fix forge/tools paths; rebuild mv.hip cost. |
| T-128 | 81 | Rewrite k_gemm_hk for mixer down at 96x64, 192 threads, TT8x4, DepthU16 double-buffered, exact 256-k fold order, <=84 VGPR; current 54.4 ms/card/run at 6.49 TF/s (3.73% pp wall); cap 0.35-0.7%; after PF-02/T-141. |
| T-145 | 80 | Corrected prerequisite for T-103/T-105: split shared-expert Q8_0 chunk out of FM3 template; active FM3 are 16 Q4_K/Q5_K 28,364 B/2 vspill, 16 Q5_K/Q6_K 29,384/0, 8 Q4_K/Q6_K 27,884/0; Q5_K/Q5_K 30,652/6 is blk.40-only (not loaded); target <=28 KB/0 vspill. Exact; ~0.4% enabling. |
| T-154 | 79 | Calibrate KLD at the 12-chunk gate slice and retire 4-chunk figures (0.026472/0.0181): use baseline 0.027525/0.030889, confirm quant limits .004/.010 in forge/config.py:30; fix roles/implementer-quant.md via T-166; needs GPU after T-140, text fixes CPU now; feeds T-124. |
| T-135 | 78 | Probe all 24 widths and 64K host-KV overflow on trunk: gate checks only 10 widths at 112 tokens (bench.py:21) and long prompt ~30-33K<49,152; QSA>2051, host-KV>2072; run after T-140; S measure; needed before QSA/MTP/KV changes. |
| T-158 | 77 | Re-measure decode kernel profile with a valid context (--ctx>=16384, release env, rocprofv3): current PROFILE decode rows are four rocclr blit kernels from failed ctx-4096 run; after T-140 and T-148; also profile release server path with MTP/QSA/host KV. |
| T-148 | 76 | Fix G9_PARTS bucket attribution so GDN/attention/exchange/LM head time is visible: guard inner part() calls and label outer ts_sum/PLE/LM head (flipping kind[i] alone still mislabels); validate widths 1,5,8, no negative buckets, sum within 5%; required before sizing DEC-03/T-104/quant from profile. |
| T-141 | 75 | Measure sustained dual-card FP16 GEMM rate, clocks and temperatures at 140-150 W after T-140: 17.66 fresh/17.34 in-engine currently; settles prefill ceiling/PF-04/T-128; stop 5 C before 82/87/97 limits; S measure. |
| T-142 | 74 | Measure 196K release-config VRAM and node-0 host ledger on this rig: baseline logs 13.97 GiB used/~2.05 free vs fit 17.1; node0 61.25 free with 51.77 plan cap; PLE 10.73 GiB + host KV 5.16 GiB/slot + checkpoints 4 GiB/slot; required by T-136/SPEC-01/SPEC-04/T-139; after T-140. |
| T-162 | 73 | Publish corrected ceilings from GGUF geometry and sustained rate: compute GFLOP/token from GGUF (not hardcoded 5.99), label 16.41 TF/s nominal, report 17.66/17.34 measured with caveat, replace ceilings.json decode 242.8 unique ideal with corrected traffic/stream bound and MTP-head row, fix 25.6%/25.0%; CPU geometry now, final rate after T-141; report forge/gguf.py to owner. |
| T-133 | 72 | Calibrate A/B noise from baseline runs/gate logs on CPU: CFG-01 accepted +1.084% with SE ~0.724; 0.5% threshold/1-round stop has material false accept/reject risk; feeds T-124/T-154 repeat counts; cannot change owner threshold. |
| T-104 | 71 | k_hcw up half on all 64 CUs (32 of 60 used): exact first, add private g9_hcw_arrive (shared g9_hcfn_arrive hangs on 64 blocks), keep 60/64 mapping with >=4-8 waves/CU, wall_clock deadline; cap 0.4-0.7%; after T-157/T-146/T-161. |
| T-103 | 70 | k_ffm one chunk per distinct expert/shared once; cap 0.5-0.7% (width-5 shared re-read 66.85 MB/card); active FM3 code 27.9-29.4 KB; do T-145 shared-chunk split first; serialize qwen4_rsplit chain. |
| T-105 | 69 | Retarget DEC-02 to default k_ffm FM1 (k_ffn bypassed; G9_RS_FFM=1 runs k_ffm<Q4_K,Q5_K,1> 21,800 B/0 vspill; 22,248 B is <Q5_K,Q5_K,1>); 0.2-0.4%, after T-145/T-157; serialize qwen4_rsplit. |
| T-101 | 67 | k_ffm/k_ffn router rows over all 64 blocks, exact; ~0.2-0.4% score; fix n=b*8+wave mapping; needs T-157/T-146; serialize before T-102. |
| T-125 | 66 | Skip redundant MTP h ts_h broadcast for all local pointer sources (hcat_/hpend_/hbuf_/mtph_), exact, subsumes T-111; scored chunks 722/936 -> 22.6/29.3 MiB each way; do before T-108/T-126/T-127; ~0.5-0.65%. |
| T-163 | 65 | MTP path parity probe: q4_mtp prompt pairs, draft0 and verify logits vs trunk/one-token, sampled MTP on/off, at 722/936 and >2051 tokens; gate currently runs 112-token width checks, KLD ctx512, MTP off; required before T-108/T-125/T-126/T-127/SPEC-01/T-150 acceptance. |
| T-118 | 64 | Column/rate-aware DraftStop (and SpecCtl if enabled) depth/stop rule: first T-119 trace on this rig with release DraftStop pmin.5/pdrop.3/depth6/gap4; 0.98 ms is other-machine; ~0.2-0.8%; overlaps SPEC-02. |
| SPEC-01 | 63 | Device MTP round chaining; largest MTP engine lever but L cost and same lever as T-115. Merge/sequence; do not add gains. Cap 1-1.5% (not 4%); needs T-119/T-118, T-136 +272.8 MiB/card embed table, T-161 bounded deadline. |
| T-115 | 62 | Lone-slot MTP round chaining (acceptance->follow->drafts with one round wait): same lever as SPEC-01; sequence after, do not add gains; needs T-136 fit for 272.8 MiB/card embed table and T-161 bounded wait; cap 1-1.5% combined. |
| T-123 | 61 | LM head output.weight Q6_K->Q5_K saves 67.5 MB/token=0.085 ms (~0.5-0.6%, borderline +0.5% gate), KLD unpublished (Unsloth never ships head below Q6_K); depends T-124/T-155; files fix (no forge/gguf.py or quantize.cpp); Q4_K only if KLD allows. |
| T-122 | 60 | hc up Q6_K saves 81.3 MB/token aggregate=0.102 ms ceiling (~0.5-0.85%); needs Q6_K decoder in 16.8-24 KB mixer kernels; private barrier counter, T-144/T-146/T-157; after T-124/T-155/T-121; cap not 0.20 ms effective. |
| T-147 | 59 | k_router_gemm prefill exact FP32 32x64/64x32/64x64 tiles instead of 32x32; router 215.6 ms of 7982 ms profile (2.7%); keep 32-term tile sum order; pick tile by nt with >=64 blocks; ~0.3%. |
| PF-04 | 58 | Capped ~0.8% (0.5-1.0), not 8%: HB+HK dense GEMMs 272.8 ms/card/run of ~1459 ms pp2048 wall; T-128 first concrete step; only a second hand GEMM if PF-02 shows a shape >15% of wall. Depends T-140/PF-02/T-141. |
| T-134 | 57 | Time live-server parity smoke (stream/non-stream, /v1/messages, tools, sampled determinism, 2 slots, cancel-during-prefill) with existing tests/api.py/soak.py; after T-140/T-149; fold T-164 prompt-cache/checkpoint parity; S measure. |
| T-151 | 56 | Release-path QSA/host-KV parity probe on 2K-64K prompts against dense/VRAM reference: gates miss >2051 QSA, host-KV>2072/49,152 overflow, MTP on/off; include sampled MTP; S/M measure after T-140; required before PF-01/QSA/MTP/KV changes. |
| T-143 | 55 | Resolve SDMA event-wait behavior for 2-16 MiB two-stream exchanges with timeout: conflicting R12#4/#14 vs rig-facts warning; CFG-02 G9_RS_DMA=32 caused illegal memory access/quarantine; do not retest copy-engine until audited; before T-109/CFG-02. |
| T-129 | 54 | Measure rocBLAS solution-index headroom for the 5 dense/attention GEMM shapes (HB 129.2 + attention PV 24.2 ms/card/run potential ~0.4-0.5%); prerequisite T-130; deterministic check; measurement exact. |
| T-160 | 53 | CPU-only reproduce/document controller release-gate and HALT end-path defects with patches for owner: release.py:171 ok=False as success, tags[:5], weak A/B, judge_kld(c,k,k), code-review skip, ready code/quant/measure guard (<8), Lease t0 under HALT, reboot failure, kstats/profiler absolute readelf; cannot edit forge/; T-167 covers review/adjudication contract. |
| T-167 | 52 | CPU-only reproduce review/adjudication contract failures and ready-queue bypass: schema maxItems 70/60 vs 76 queued (prompt now 300 but service loaded old schema at 23:38), ready code/quant/measure guard (<8) with 16 ready/0 queued admitted, worktree -f -B reset, code-review failure skip, missing-dep silent ignore; patches/report for owner; cannot edit forge/. |
| PF-05 | 51 | Routed experts prefill: per-expert FP16 needs ~274 MB/layer/card dequant write (~55 ms/chunk) vs mmqk ~171 ms/chunk; only high-token experts; after PF-02/T-106; cap ~0.8% not 4%. |
| T-109 | 50 | Retarget PF-03 to default k_ts_xch/k_ts_suml two-stream/copy-engine path: existing k_ts_xch already overlaps, two-stream copy only 12.7% faster -> cap ~0.4%; wait T-143 SDMA audit; bounded timeout. |
| T-108 | 49 | MTP prefill compute last pair only, keep K/V/indexer rows; non-exact until T-163 parity; overlaps dropped T-114; use scored chunks 722/936; after T-125/T-163; expected ~0.4-0.6%. |
| T-117 | 48 | k_hcw 64-block up half with 2-lane/row or 32-row repack: non-exact (K=256 sum order), KLD-gated; needs private g9_hcw_arrive and >=4-8 waves/CU; cap <=0.4%; after T-104/T-122. |
| SPEC-02 | 47 | Premise wrong for release: DraftStop depth6/gap4/vocab65536/controller off, not SpecCtl; T-119 trace and T-118 DraftStop rule first; do not double count with T-118. Cap ~0.6%. |
| T-165 | 46 | Candidate quantized GGUF: long-prompt QSA/host-KV parity and MTP acceptance before accept; KLD gate is ctx512/MTP-off/QSA-off and cannot see release path; after T-124/T-155/T-121; M measurement. |
| T-130 | 45 | Pin faster rocBLAS solutions per dense/attention shape (env-gated G9_GEMM_SOL, deterministic fallback): only after T-129 tests solution API on this ROCm; exact=false (tile/GSU order -> KLD), max ~0.4-0.5%; fix depends T-129. |
| T-116 | 44 | Draft rare token rows beyond fixed 65536 shortlist: 512 BF16 rows=2 MiB/card, compute <0.01 ms; benefit unmeasured on this rig (needs token-id histogram new ticket T-168 and T-119/T-120 acceptance); other-machine +1.7% on RTX5090. |
| T-127 | 43 | Token-parallel PLE in prefill: drop 16 MiB whole-R xch, exchange 9 conv-history rows (288 KiB), halve duplicated PLE GEMMs; exactness needs bit-identical PLE/conv under token parallel; after T-136/T-125; ~0.4%. |
| T-138 | 42 | A/B gate-compliant int8 prefill (G9_GEMM_I8=1) and audit gfx900 ISA manifest: gemm_i8_default false on gfx900, emulated sdot4 ~6 ops vs packed FP16 likely slower; cheap measure + ISA manifest; env.md:94 compliance; low. |
| T-113 | 41 | Measure KFD evicted_ms/compaction pauses during release config: cheap CPU/log scan with G9_SLOW_MS=1, no code change; host effect likely <0.5%; after T-140. |
| T-137 | 40 | Enforce HELIOS startup admission and startup-only host pools: compliance/robustness, no score; after T-136/T-140; fix run/engine/ paths per T-159. |
| T-149 | 39 | Cancel long prompt prefill: port upstream-pin a14ed03 G9_SPLIT_CANCEL handshake (not new callback), check Job::cancel per chunk/layer, wire cancel/gone_edge for non-stream+/v1/messages, reset state, G9_SPLIT_CANCEL=0 fallback; T-134 disconnect tests after; host code. |
| T-150 | 38 | Sampled MTP with top_k=0: batch D+1 full-vocab D2H rows into one pinned buffer with one sync/rank instead of D+1 syncs per rank; soak uses temp0.7/top_p0.9 no top_k; same sampler/acceptance; non-scored greedy, no score gain; after T-119. |
| T-132 | 37 | Isolate pp4096 hang of rolled-kernel variant (hung >560 s vs 2.52 s baseline) and close/scope pragma-unroll rolling: no width gain, width8 ~2% slower, 1 reboot left; unchanged-.co control, per-family timeout 40 s, bounded waits T-161; safety. |
| T-164 | 36 | Prompt-cache and checkpoint parity: multi-turn/edit prefix reuse equals cold server at 2K-64K, checkpoint restore, mid-prefill disconnect (after T-149), include --slots 2; edit metric weight 0.05 relies on prefix reuse; fold into T-134. |
| DEC-08 | 35 | Fused GDN draft check (k_rsg_ver2): upstream +1.7% MTP prose on MI50 <=0.7% score; nt>=2 already 3 launches; use g9_sdot4, preserve widths 2..8 sum order, after DEC-03. |
| DEC-07 | 34 | Fewer launches: ~332.5 kernels/card x ~1.5 us replay = ~0.5 ms plain (~1% score absolute max); dependent fusion gains ~0; needs valid decode profile T-158 and T-148 first. |
| T-126 | 33 | Token-parallel MTP prefill pairs on row split: overlaps T-125 (ts_h) and T-127/T-108; removes end whole-R and ts_h, halves MTP mixers; L cost, exactness needs fp16 rounding check; after T-125 outcome; do not double count. |
| T-156 | 32 | Attention Q/K/V/out Q6_K with mixed-type attn_mv9: saves 66 MB/token=0.083 ms ceiling (~0.35-0.5%) but needs T-124 V3 + T-121 v4 Q6_K + mixed launch; high KLD risk (Unsloth only UD-IQ3_S 0.0664); L cost split; low. |
| SPEC-04 | 30 | DFlash2 drafter: drafter GGUF not on rig; row split refuses DFlash2; ~2.05 GiB free with broken fit; needs T-136/T-142/T-134/model acquisition; L cost, low. |
| QNT-01 | dropped | DROP: premise false; mixers already Q8_0 0.3638 GB (ceilings.json; qwen4_host.inc:69), 12-bit 1.41x larger; kind=code/lane=quant would bypass KLD/GSM8K gate. |
| DEC-05 | dropped | DROP: native clang23 kstats show active mixer kernels 0 VSPILL (k_hcw<1..4> 16.8-20.7 KB, k_hcfn, k_hcx, k_q4_hcf<3>); only non-default G9_HC_P=0 k_q4_hcdown_p spills. Real levers T-104/T-117/T-122. |
| PF-03 | dropped | DROP: TsComm::join never called with default rs_ko/rs_fcol (tsplit.inc:418-445); k_ts_xch already overlaps write/read; two-stream copy only 12.7% faster, cap ~0.4% score; fold into T-109. |
| DEC-06 | dropped | DROP: Qwen4 gqa8 launches k_attn_split<8>/k_attn_split_b<8>/k_qsa_score_b<4>, all 0 VSPILL on clang23; k_attn_split2<6> is gqa6-only and never runs. |
| QNT-02 | dropped | DROP: duplicate of T-121; --allow-requantize double quantizes from UD despite local BF16+Unimatrix; 4% unsupported (T-121 ~1.4-1.7%). |
| INF-01 | dropped | DROP: native TheRock ROCm 7.14/clang23 is already the build (host.json runtime native); no Docker/6.3.4 container on this rig; D-13 amended in docs v2. |
| SPEC-03 | dropped | DROP: prompt lookup up to 31 loses 17-21% at p=.95 and only wins at p>=.99 (R07); NMAX/head acceptance does not support it. |
| T-111 | dropped | DROP: merged into T-125 (same MTP h ts_h skip; T-125 covers hcat_/hpend_/hbuf_/mtph_). |
| T-114 | dropped | DROP: duplicate of T-108 (same KV-only catch-up); exact=true unproven on q4_mtp path; fold into T-108 with T-163 parity. |
| T-152 | dropped | DROP: default kernels wrap tail lanes with lane&3 (qwen4_mixn.inc:53,501,784,796) and k_dq_q8v4 bounds r0+lane>=N (gemm.hip:348); 41.78 MB/card padding is VRAM-only, no HBM saving and no extra launch. Quant/hardware 0.105 ms claim false. |
| T-131 | dropped | DROP: asks agents to edit forge/profiler.py+cli.py (forbidden); no controller ticket runner and no poisoned cache. Controller/owner one-line absolute $ROCM_PATH/llvm/bin/llvm-readelf fix reported via T-160; T-157 is the executable workaround. |
