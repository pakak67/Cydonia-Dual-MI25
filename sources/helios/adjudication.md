PROJECT HELIOS-900 — WAVE 5 ADJUDICATION REPORT

Status: Final adjudication for the measured host, under the 78 hard gates and the original campaign weights.
Date (UTC): 2026-12-18
Adjudicator: Chief Systems Adjudicator, Wave 5
Winner: B — HELIOS-NATIVE (conditional, not production-certified)
Runner-up: C — STRATA-BRIDGE
Decision file: 05_decision/scorecard.json
Build specification: 06_blueprint/MASTER_ARCHITECTURE_SPEC.md

This report uses the Wave-4.5 rebuttal claims as the authoritative post-patch projections. The Wave-3 headline numbers in 03_designs/ are retained only as provenance and are not current claims. R8 v1.1.0-wave2 self-checks are not measurements, and no simulated tok/s value in this report is an SLO.

1. Executive decision

Select B, HELIOS-NATIVE, as the single winning architecture.

The decision is conditional on the Phase-0 and Phase-1 evidence gates in §11 and in the master specification. B is the only candidate that satisfies all three of: (a) no formal hard veto from any of the 12 Wave-4 reviews, (b) the highest post-Wave-4.5 conservative projection on every admitted benchmark configuration, and (c) a complete, host-constant-correct ledger for all six model families while explicitly refusing the configurations that cannot fit. Its final weighted score is 4.9625, versus 4.4000 for C, 4.3625 for A, and 4.2188 for D.

The raw specialist-mean ranking was B (4.8250), A (4.7250), C (4.6083), D (4.4667). After the Wave-4.5 rebuttals, the physics position changed materially because every candidate's admissible throughput fell by 47–75% once G-K-17 CPU-share removal, precedence-aware scheduling, SDMA-off, table random-row I/O and the 5.5 ms target-pass overhead were applied. The adjudicator therefore adjusted the physics dimension and several secondary dimensions. The full adjustment table is in §3.4. No raw score was silently replaced.

A is not automatically disqualified. No candidate has an unmitigated SMU/KFD hard veto, so the automatic-disqualification rule is not triggered. A's formal vetoes are resolved except one explicit partial mitigation: its Mistral MTP-2 configuration depends on an unpublished three-Householder ReplaySSM record. That configuration is ineligible until P0-09; A's no-draft configuration (22.085 tok/s Mistral, 23.049 tok/s Flash) remains admissible. C and D are eligible but lose on score. The scorecard records disqualified_designs: [] and one configuration-level disqualification for A's Mistral MTP-2 claim.

B is a conditional winner, not a validated engine. Every B tok/s number is a scenario projection. The exact unresolved conditions are listed in §11. The master specification must not be read as a production certification, a full-NInfer-parity claim, or a measurement report.

2. Evidence authority and method

2.1 Inputs read

00_constitution/spec.md, 00_constitution/agents.md.
CAMPAIGN_LOG.md.
02_constraints/hard_gates.json: 78 hard gates, 38 automatic veto triggers, 16 Phase-0 experiments, 22 unresolved items, 22 truth-reconciliation entries, 14 constitution errata, 7 model fixtures.
02_constraints/R7_SIM_RESOLUTION.md.
The three Wave-2 audits: 02_constraints/audit_hw.md, audit_kernel.md, audit_engine.md.
01_research/R8_physics_simulator.py and 01_research/R8_sim_results.json v1.1.0-wave2; the 2 MB JSON was parsed with Python, not loaded into the narrative.
All four 03_designs/ design documents, claims files and simulators.
All 12 04_reviews/review_<ID>_<specialist>.{md,json} files.
All four 04_reviews/rebuttal_<ID>.md files and rebuttal_<ID>_claims.json files.
The patched Wave-4.5 simulator outputs: 04_reviews/sim_A_rebuttal.json, sim_B_rebuttal.json, sim_C_wave45_patched.json, sim_D_wave45_patched.json.
2.2 Decision method

Re-evaluate every formal veto against its Wave-4.5 rebuttal.
Re-evaluate every material fatal flaw and non-fatal finding against its rebuttal.
Compute raw specialist means per dimension and the specified weighted score.
Apply justified adjudicator adjustments for post-rebuttal evidence, showing raw and final values.
Apply the automatic-disqualification rule for unmitigated SMU/KFD hard vetoes.
Select one winner; designate a runner-up; document cherry-picks, rejected alternatives, dissents and risk.
2.3 Measured-host truth used throughout

Quantity	Binding value	Status
GPU count / model / arch	2 × AMD Radeon Instinct MI25, gfx900 (Vega 10)	measured
GPU NUMA nodes	both node 0 (0000:06:00.0, 0000:09:00.0)	measured
GPU0 path / rates	root port 0000:00:02.2, x8; H2D/D2H 6.90/7.08 GB/s	measured
GPU1 path / rates	root port 0000:00:03.0, x16; H2D/D2H 13.51/14.13 GB/s	measured
Aggregate H2D	20.41 GB/s	measured
SDMA-off H2D	5.70 GB/s x8, 6.48 GB/s x16; single-stream effective 6.0650 GB/s	measured
Kernel-visible RAM	121.49967575 GiB (130,459,283,456 B)	measured
KFD system limit	118.1012433 GiB = totalram − totalram/64 − 1.5	derived
Static 4 GiB safety cap	114.1012433 GiB	derived
Runtime MemAvailable cap	sample 107.5774 GiB = MemAvailable 111.5774 − 4	dynamic
Node 0 total / upper available / plan cap	62.5113945 / 55.7746353 / 51.7746353 GiB	measured sample
Node 1 total	58.98828125 GiB; remote to both GPUs	measured
TTM/GTT limit	60.749835968 GiB per GPU (15,925,205 × 4 KiB)	measured
VRAM per card / total	15.984375 / 31.96875 GiB	measured
HBM2 spec / pure-read	484 GB/s/card spec; 379.6–413.3 GB/s pure read, mean 398.15	measured pure read; not quant-GEMV
GPU compute	24.6 TFLOP/s FP16-accumulate; 12.29 TFLOP/s FP32-accumulate; pure ALU 16.41/9.16/9.49	measured/derived
NVMe	single Crucial P1 QLC: 1.66 GB/s sequential, 1.47 GB/s random 1 MiB, 0.16 GB/s random 4 KiB; no mirror	measured
CPU	2 × E5-2678 v3, 24C/48T; 12 physical node-0 workers; local read 54.5 GB/s; quant-dot 47.8–53.9 GB/s; 24 SMT regresses to 31–32 GB/s	measured
QPI remote read	17.4 GB/s	measured
ROCm/TheRock	working off-PATH community stack at /home/user/therock-gfx900; HIP 7.14.60850; rocminfo enumerates both gfx900; not officially supported	measured/status
P2PDMA	no stock AMD VRAM provider; no p2pmem; no mirror; baseline NVMe → pinned node-0 host → GPU	measured/status
Power	product TDP 300 W/card; 150–220 W caps UNVERIFIED; provision 300 W/card	gate
2.4 Constitution errata applied

The 14 errata CE-01..CE-14 are binding. In summary: both GPUs and every GPU-facing tier are node 0 (CE-01/CE-14); x8/x16 path minima, not symmetric x16 (CE-02); 121.4997/118.1012/114.1012 and one 12-physical-thread node-0 team, not 124.5/117/60.5/24/90/109.36 (CE-03/CE-04/CE-13); NVMe 1.66/1.47, not 3.2 (CE-05); VRAM 31.96875/15.984375 (CE-06); SMU −22 is init/resume/firmware until the preceding IP block says otherwise (CE-07); SDMA is stack-dependent (CE-08); provision 300 W/card (CE-09); TheRock is a pinned community stack, not official support (CE-10); stock P2PDMA is unavailable (CE-11); no dot2/dot4/MFMA/native conversions, FP32-accumulate default (CE-12); full host plan charged to node 0 and TTM tracked separately (CE-14).

No design may use 124.5/117 GiB, node-1 GPU tiers, symmetric x16, 3.2 GB/s NVMe, 64 full-context claims, forbidden gfx900 instructions, graphs over loans, runtime pinning, stock P2PDMA, or full NInfer parity as a premise.

3. Scoring matrix

3.1 Weights

The original campaign weights are applied exactly:

physics_and_throughput: 25%
whole_machine_utilization: 25%
gfx900_reliability_and_safety: 20%
ninfer_feature_parity: 15%
engineering_roi_and_maintainability: 15%
Weighted score = 0.25·physics + 0.25·utilization + 0.20·safety + 0.15·feature + 0.15·ROI.

3.2 Raw specialist means (Wave-4 reviews, before adjudication)

Design	Physics	Utilization	Feature	Safety	ROI	Raw weighted
A	4.8333	4.8333	3.6667	5.1667	4.8333	4.7250
B	5.1667	4.6667	5.0000	5.3333	3.6667	4.8250
C	4.8333	4.0000	4.0000	6.5000	3.3333	4.6083
D	4.6667	4.3333	4.3333	5.3333	3.3333	4.4667
3.3 Adjudicator final scores and weighted values

Design	Physics	Utilization	Feature	Safety	ROI	Final weighted	Raw weighted	Delta
B	5.5000	4.7500	5.0000	5.5000	3.6667	4.9625	4.8250	+0.1375
C	4.0000	4.0000	4.0000	6.5000	3.3333	4.4000	4.6083	−0.2083
A	4.0000	4.5000	3.5000	5.0000	4.7500	4.3625	4.7250	−0.3625
D	4.0000	4.1250	4.2500	5.2500	3.3333	4.2188	4.4667	−0.2479
3.4 Adjustment table and justification

Design	Dimension	Raw	Final	Why adjusted
A	Physics	4.8333	4.0000	Post-patch Mistral fell 49.787 → 23.315 and Flash 45.317 → 13.703 tok/s (−53%/−70%); Mistral MTP-2 is conditional on an unpublished ReplaySSM record; no MI25 measurement.
A	Utilization	4.8333	4.5000	Lending retained, but G-K-17 restricts CPU share to attention MoE layers; per-layer handshake and 10 µs/layer placeholder limit overlap; no measured timeline.
A	Feature	3.6667	3.5000	DeepSeek and GLM have no interactive path; Edge0 is Phase 3 only; Mistral codec/record conditional.
A	Safety	5.1667	5.0000	Formal veto history; Mistral record remains PARTIAL; no P0-09 proof.
A	ROI	4.8333	4.7500	Fork remains lowest-rebase, but the patch adds ledger/codec/table/schedule tests and the worktree is compile-only.
B	Physics	5.1667	5.5000	Conservative post-patch projections remain highest on every admitted configuration: Mistral 31.96, Flash 29.68, Qwen4 P1 67.62, P2 81.98; upper bounds 36.40/33.30/84.82/112.13. Not measurements.
B	Utilization	4.6667	4.7500	Only no-veto candidate with precedence-aware post-router overlap, host-superset/GPU-subset semantics, per-stage joint cache, two-stage pipeline and paired-lane path; Phase-1 fixed pool.
B	Safety	5.3333	5.5000	No formal veto; all fatal flaws patched or phase-gated; graphs off, startup-only allocation, no node 1, fail-closed supervisor. Overlap/mailbox unmeasured.
B	Feature	5.0000	5.0000	Broadest honest classification; still no full NInfer parity.
B	ROI	3.6667	3.6667	Clean-room cost unchanged: ~35–50k LOC Phase 1, 150k+ LOC and 2–3 years full scope.
C	Physics	4.8333	4.0000	Post-patch Mistral 20.551 and Flash 18.902 (−67%/−75%); Qwen4 196K 41.594; no measured overlap.
C	Utilization	4.0000	4.0000	Fixed prefill pool; Avalon lending absent; no product three-tier expert disk tier.
C	Feature	4.0000	4.0000	DeepSeek, GLM and Edge0 1M have no interactive path; mission gaps explicit.
C	Safety	6.5000	6.5000	Best safety architecture: zero-device-handle control plane, supervisor quarantine/swap, no retry, cold boot; no formal veto.
C	ROI	3.3333	3.3333	Two engine topologies and custom IPC; ~150–230k LOC, multi-year.
D	Physics	4.6667	4.0000	Post-patch Mistral 19.903 and Flash 18.403 (−62%/−70%); Qwen4 196K 39.938; AQL dispatch/copy unmeasured.
D	Utilization	4.3333	4.1250	AQL copy-kernel rate and CU/HBM interference unmeasured; fixed pool; post-router overlap only.
D	Feature	4.3333	4.2500	DeepSeek/GLM/Edge0 interactive paths absent; DFlash2 not admitted.
D	Safety	5.3333	5.2500	Formal vetoes patched, but the custom 5–7k-LOC ROCr/AQL runtime adds unmeasured doorbell/packet/signal failure modes; identity conditional on P0-10.
D's ROI is 3.3333 both raw and final; it is not adjusted because the AQL runtime and 90–135k LOC scope add no ROI improvement.

3.5 Rank, disqualification and eligibility

Rank: B (4.9625) > C (4.4000) > A (4.3625) > D (4.2188).
Winner: B.
Runner-up: C.
Automatically disqualified: none. No candidate has an unmitigated SMU/KFD hard veto.
Configuration-level disqualification: A's Mistral MTP-2 primary configuration is ineligible until P0-09; its no-draft fallback is admissible.
Eligibility notes: B's claims are conditional on P0-05/P0-06/P0-08/P0-09/P0-10/P0-11; C's on its four unresolved mission/ROI gaps; D's AQL identity on P0-10; A's Mistral MTP-2 on P0-09.
4. Formal veto-resolution ledger

The four formal-veto reviews contain 14 listed veto reasons: A/hw-architect 2, A/gfx900-kernel 4, D/hw-architect 4, D/gfx900-kernel 4. Each is re-evaluated against the Wave-4.5 rebuttal claims and patched simulator outputs. "RESOLVED" means the design/claims now satisfy the gate or explicitly withdraw the offending claim; "PARTIAL" means the vetoed configuration is withdrawn or phase-gated but a material measurement remains open; "UPHELD" means the hard veto still disables the design. No formal veto is UPHELD.

#	Review	Veto issue	Gate IDs	Disposition	Evidence/patch relied on	Residual risk
1	A/hw-architect	Published max-C/operational-default tables charge one MTP KV instead of per lane; Mistral MTP-7 and Flash MTP-5 exceed VRAM; Mistral C=6 stage 0 over 15.984 GiB.	G-HW-16, G-ENG-14, G-HW-21, G-ENG-13	RESOLVED	Rebuttal HW-V1/HW-V2/FF-01: per-lane draft KV/DFlash2 state; full per-stage workspace; max C re-searched. Corrected max C Mistral MTP 5, Flash MTP 4, Flash DFlash2 5, Qwen4 MTP 7; C=1 h=0.85 feasible.	Max C relies on P0-11 inputs (1.5 GiB workspace, 0.3 GiB reserve); no MI25 hit map.
2	A/hw-architect	Per-card max-C margins invalid: workspace split by stage and one MTP KV charged.	G-HW-21, G-ENG-13	RESOLVED	Rebuttal HW-V2: stage-split workspace and per-lane charges recomputed; max C searched across stage splits.	Estimates not measurements; P0-11.
3	A/gfx900-kernel	Max-C/per-card ledger adds only one draft block and never multiplies per-lane MTP KV/DFlash2 state by C.	G-HW-16, G-ENG-14	RESOLVED	Rebuttal K-V1/FF-A-MAXC: per-lane charge; corrected max C Mistral 5, Flash MTP 4, DFlash2 5, Qwen4 7/8.	P0-11.
4	A/gfx900-kernel	Mistral 5 path not codec-correct: generic int8/fp8 rows and Qwen4-style GDN/ReplaySSM applied; three-Householder record unresolved.	G-K-09, G-K-16, G-K-17, G-ENG-16, G-ENG-17	PARTIAL — explicitly mitigated	Rebuttal K-V2/FF-A-MISTRAL-CODEC: Mistral E4M3 + power-of-two per-128 profile; 656 B/position/layer; 3-Householder GDN kernel; ReplaySSM record derived in P0-09; Mistral MTP-2 relabelled conditional; no-draft fallback 22.085 tok/s.	Record layout unpublished; MTP-2 configuration not admissible until P0-09.
5	A/gfx900-kernel	Flash PLE table on disk with 16 random row reads/token unmodeled; G-HW-14 marked compliant while claiming 45.32 tok/s.	G-HW-14, G-HW-07, G-ENG-10	RESOLVED	Rebuttal K-V3/HW-FF-03: 16 rows/token × 90 B, 4 KiB page amplification, 0.16 GB/s random-4K; 3.28 ms per B=8; G-HW-14 conditional on P0-06.	QLC queue depth/latency unmeasured.
6	A/gfx900-kernel	Claims use R8 avalon_overlapped though Phase 1 has per-layer host-plan/merge handshake; Phase 2 plan kernel unbuilt; CPU share 0.75 contradicts text.	G-K-18, G-ENG-07, G-ENG-11	RESOLVED	Rebuttal K-V4/F-A04: precedence-aware pre/post-router schedule; QSA-only CPU share in primary; 10 µs/layer handshake; 11-dispatch sensitivity; R8 full-overlap retained only as counterfactual.	Handshake and dispatch count are placeholders; P0-10/P1-T04.
7	D/hw-architect	R8 applies cpu_share=0.75 to GDN/linear recurrence-feeding layers while design disables it; no bitwise proof.	G-K-17	RESOLVED	Rebuttal D-01/F-D1: primary uses 0 on every GDN/linear MoE layer, 0.75 attention-only; all five scenarios re-run; qualified full-share upside conditional.	Bitwise CPU/GPU equality unproven; full-share upside 35.79/37.17 not claimed.
8	D/hw-architect	Flash 26.92 GiB IQ4_NL table on NVMe with 16 random row lookups/token unmodeled; 61.13 tok/s omits required cost.	G-HW-14, G-HW-07, G-ENG-10, G-HW-23	RESOLVED	Rebuttal D-02/F-D2: 16 rows/token × B × 4 KiB / 0.16 GB/s = 1.2288 ms/pass at B=3; Flash primary 18.403; table hash/row formula artifact-driven.	Analytical sector lower bound; QLC latency/QD unmeasured (P0-06).
9	D/hw-architect	Flash 49 vs 57 GiB census treated as settled; AV-33 sweep row claims census labelled.	G-X-04, G-HW-14, G-HW-13	RESOLVED	Rebuttal D-03: 49 GiB labelled UNVERIFIED; 57 GiB sensitivity: 4.898 GiB disk tail at 38 GiB arena, or 42.86 GiB arena with 0.333 GiB margin at h=0.80; AV-33 cleared.	Census unresolved; P0-05.
10	D/hw-architect	Max-C proof omits per-lane workspace/activation, prefetch/ring, stage-boundary storage; 0.25 GiB ring held constant.	G-HW-16, G-ENG-14, G-ENG-13, G-HW-21	RESOLVED	Rebuttal D-04: 64 MiB/lane activation, 0.01 GiB/lane draft reserve, 0.125 GiB/card ReplaySSM, 16 MiB/card stage buffer; max C Qwen4 196K MTP 5, Mistral 1, Flash 1.	Engineering reserves; P0-11.
11	D/gfx900-kernel	11-dispatch layer program puts MoE router before attention/GDN; R8 full-layer max overlap invalid; claimed 53.01/61.13 produced by invalid overlap; AV-36.	G-ENG-07, G-K-18, G-K-19	RESOLVED	Rebuttal D-07: layer program reordered (sequence mixer → KV/state/replay → norm → router/tier → GPU hit → miss/prefetch → CPU merge → residual); precedence-aware primary 39.94/19.90/18.40; serialized floor 33.06/16.47/14.98.	No measured P1-T04 timeline; post-router overlap is design assumption.
12	D/gfx900-kernel	Flash table row reads unmodeled; G-HW-14 violated.	G-HW-14, G-HW-07, G-ENG-10	RESOLVED	Rebuttal D-02/D-F2: table rows charged; G-HW-14 Phase-gated.	P0-06.
13	D/gfx900-kernel	IQ4_NL specified as a 128-weight group; standard 32-value/18 B block, per-block FP16 scale and j/j+16 omitted.	G-K-13, G-K-16	RESOLVED	Rebuttal D-08: IQ4_NL corrected to 32 values/18 B, per-block FP16 scale, low=j/high=j+16; kvalues_iq4nl exact; 128-value PLE row = four blocks.	Codec oracle not run; P0-08/P0-09.
14	D/gfx900-kernel	Qwen4 StateImage called complete but omits PLE convolution, continuation hidden and drafter state.	G-K-17, G-ENG-16	RESOLVED	Rebuttal D-09: Qwen4 61.40625 MiB recurrent+conv + 0.28125 MiB PLE conv + 4 KiB continuation = 61.69140625 MiB; Flash 110.5 + 0.3515625 + 4 KiB; MTP KV per lane; DFlash2 rings not admitted; ReplaySSM workspace 0.125 GiB/card.	Mistral three-Householder record U-17; bitwise replay P0-09.
Formal veto counts: 14 reasons; 13 RESOLVED, 1 PARTIAL and explicitly mitigated, 0 UPHELD. No automatic SMU/KFD disqualification.

5. Latent-issue resolution ledger

This ledger covers the material fatal flaws in the reviews that are not already one of the 14 formal-veto reasons, plus the material non-fatal findings. Disposition vocabulary is the same as §4. A "PARTIAL" item is not a promise: it is either an explicit phase gate that removes the claim, or an open measurement that remains listed in §11.

5.1 Design A — VEGA-AVALON

Issue	Gate(s)	Disposition	Evidence/patch relied on	Residual risk
A/hw FF-02: reviewed 49.79/45.32 tok/s used unmeasured HBM, one-launch overhead and non-target acceptance.	G-K-07, G-K-18, G-K-19, G-ENG-12, G-X-02	RESOLVED	Rebuttal lowers primary to 23.315/13.703; Qwen4 P1 35.959, P2 38.771; emits HBM 0.6992/0.8223/0.85, 5.5/0 ms, SDMA off/on and 11-dispatch sensitivities; all labelled projections.	No MI25 quant-GEMV or MTP measurement; P0-08/P0-10.
A/hw FF-03: Flash table random-row I/O unmodeled while G-HW-14 marked compliant.	G-HW-14, G-ENG-10, G-HW-23	RESOLVED	Table model 16 rows/token × 90 B, 4 KiB page amplification, 0.16 GB/s random-4K; 3.28 ms per B=8; G-HW-14 conditional on P0-06; max-C disk share reported.	QLC QD/latency unmeasured.
A/hw FF-04: DeepSeek, GLM and Edge0 at target have no product path.	G-HW-22, G-ENG-21, G-ENG-22, G-X-04	PARTIAL	Mission gap stated; Phase-3 cold-spill research path added; DeepSeek 106.7 GiB experts + 103 GiB Engram and GLM 290.3 GiB experts are non-interactive; Edge0 256K capacity study only; 4×1M host KV refused.	No interactive Phase 1/2 path; candidate is an explicit subset.
A/engine F-A01: Flash PLE table on disk with 16 rows/token unmodeled.	G-HW-14, G-HW-07, G-ENG-10	RESOLVED	Same as A/hw FF-03.	P0-06.
A/engine F-A02: prefill loan/prefetch/floor proof aggregate; prefetch slots and boundary ring uncharged.	G-HW-17, G-ENG-08, G-ENG-13	RESOLVED	Per-card peak rule max(decode target + floor, prefill slots + compute + floor); 2-slot prefetch charged; never-lent floor max(0.3 GiB, 5% of card cache); stage boundary 0.3125 GiB host-staged inside staging; every C=1 card fits.	Slot size/workspace are estimates; P0-11.
A/engine F-A03: Mistral MTP placed on stage 0 while final hidden is on stage 1; DFlash2 feature IDs straddle the split.	G-ENG-05, G-ENG-13, G-HW-10	RESOLVED	Mistral MTP moved to stage 1; DFlash2 drafter on stage 1; target-feature rings split 16/24 MiB per lane; cross-stage feature transfer charged.	Two-stage Mistral path is Phase 2 port.
A/engine F-A04: R8 full-overlap ignores per-layer host plan/mailbox handshake; 5.5 ms may not cover 40–48 round trips.	G-ENG-07, G-ENG-11	PARTIAL	Primary uses precedence-aware schedule and 10 µs/layer handshake; 11-dispatch sensitivity adds 29.1 µs/layer; R8 full overlap retained only as counterfactual.	Handshake/dispatch are placeholders; P0-10/P1-T04.
A/engine F-A05: reuse claims taken from R2 snapshot 176e009, not chosen worktree 78e79a9.	G-X-06, G-HW-20, G-ENG-21	PARTIAL	File-level audit of 78e79a9; R2 object not in local worktree; uncommitted diff is tool-only; P0-01 records inventory and behavioural diff.	Behavioural equivalence not proven; worktree compile-only.
A/engine F-A06: mission coverage.	G-HW-22, G-X-04, G-ENG-21	PARTIAL	Same as A/hw FF-04.	DeepSeek/GLM non-interactive; Edge0 Phase 3.
A/engine F-A07: no MI25 inference; 4,113 spill-marked kernels; R8 unvalidated.	G-K-07, G-K-18, G-K-19, G-ENG-12	PARTIAL	No inference/SLO claimed; one-card Qwen4 32K rig-day go/no-go; P0-08/P0-10/P0-13/P0-14; lower claims labelled.	Runtime bring-up and kernel quality unproven.
5.2 Design B — HELIOS-NATIVE

Issue	Gate(s)	Disposition	Evidence/patch relied on	Residual risk
B/hw B-FF-01: 60.58/73.22 headlines are R8 projections at pure-read HBM, 8 launches/layer, no 5.5 ms.	G-K-07, G-K-18, G-K-19, G-ENG-12, G-X-02	RESOLVED	Original numbers withdrawn; new conservative headline 31.96/29.68; bridge 60.58 → 60.68 → 53.92 → 36.40 → 31.96 (Mistral) and 73.22 → 70.19 → 57.35 → 33.30 → 29.68 (Flash); P0-08/P0-10 remain.	No MI25 quant-GEMV or MTP measurement.
B/hw B-FF-02: host ledger thin; Mistral/Flash headroom and staging/other charges.	G-HW-02, G-HW-03, G-HW-13, G-HW-14, G-ENG-02	PARTIAL	Mistral text-only 46.5487 GiB (headroom 5.2259); overlay 49.6047 (2.1699); Flash 49.4544 (2.3202); staging 0.25 derived; Flash refuses if census is 57 GiB or the 4.97 GiB remainder must be pinned.	Flash headroom 2.32 GiB at the sample; census/remainder UNVERIFIED.
B/hw B-FF-03: defining overlap relies on unverified GPU→host mailbox ordering, doorbell and merge flag.	G-ENG-07, G-HW-11, G-K-18	PARTIAL	Overlap is now precedence-aware and post-router only; "designed" replaces "real"; fallback host-plan 31.06/28.70; serialized floor 26.41/23.83; mailbox is P0-03/P0-14.	No measured P1-T04 timeline; doorbell ordering unverified.
B/kernel F1: claimed decode TPS uses pure-read HBM mean and non-target acceptance.	G-K-07, G-K-18, G-K-19, G-ENG-12, G-X-02	RESOLVED	Same as B-FF-01; central is conservative 0.75 HBM + 5.5 ms; 0.8223 row is upper bound; launch count is P0-08.	Quant-GEMV HBM and MTP acceptance unmeasured.
B/kernel F2: Mistral MTP relies on unpublished three-Householder ReplaySSM/state rollback.	G-K-17, G-ENG-11, AV-28	PARTIAL	Mistral-specific record specification added (raw K/V, gate g/beta, three Householder transition vectors per value head, projected convolution columns, state-cast marker, PLE convolution, continuation, separate MTP KV); exact layout is P0-09; MTP conditional; plain fallback 26.96.	Exact Mistral record layout unresolved; MTP not committed.
B/kernel F3: per-stage GPU cache allocation exceeds stage cache in Flash/Mistral; global and per-stage tier maps mixed.	G-HW-13, G-ENG-13, G-HW-21	RESOLVED	Joint per-stage solve: Mistral S_gpu 223/214, cache 11.1002/7.9892, h 0.8813/0.8753; Flash S_gpu 190/199, cache 10.6071/7.9354, h 0.8581/0.8648; per-stage S_gpu is the only tier map in the round.	Per-stage h slightly lower; no residual ledger inconsistency.
B/kernel F4: Flash table row latency and 4.97 GiB remainder not charged.	G-HW-14, G-HW-07, G-K-19, G-X-02	PARTIAL	16 rows/token × 4 KiB QLC / 0.16 GB/s = 48 rows at B=3 = 1.2288 ms/round; added to headline; 4.97 GiB remains disk/UNVERIFIED; if remainder or table pinned, Flash is refused.	QLC latency/QD and hot-row hit rate unmeasured; census unresolved.
B/kernel F5: Mistral Phase-2 resident vision claimed but ledger charged host overlay; parking claim depends on it.	G-HW-13, G-HW-14, G-ENG-16, G-ENG-21	RESOLVED	Text-only is canonical (46.5487); resident-vision ledger separate (3.05 GiB device on stage 1, h 0.8104, 29.27 tok/s); overlay is Phase 3; text-only headroom 5.2259 fits one 2.875 GiB parking lane.	Resident-vision projection conditional on P0-15; not headline.
B/kernel F6: overlap asserted from a model; fallback throughput unreported.	G-ENG-07, G-ENG-19	PARTIAL	Overlap no longer asserted; precedence-aware; fallback and serialized floors published; mailbox P0-03/P0-14.	No measured timeline; design target only.
B/kernel F7: per-card workspace/prefetch-pool/ring arithmetic and rk8v4 LDS tile arithmetic.	G-HW-17, G-HW-21, G-ENG-13, G-K-05	RESOLVED	Workspace additive 0.5 prefill + 64 MiB ring + 32 MiB activation/boundary = 0.59375 GiB/card; 64 MiB/lane activation slab; rk8v4 64-token K tile corrected to 25.5 KiB; LDS budget P0-09.	Per-lane activation/workspace are budgets; P0-11.
B/kernel F8: Edge0 table labelled IQ4_NL while canonical fixture is FP8.	G-HW-14, G-X-04, G-HW-07	RESOLVED	Edge0 table relabelled FP8 E4M3, 47.7 GiB, 2,576 B/token, on disk; if IQ4_NL intended, a new size/kernel/projection is required; MTP block 2.0 GiB disabled; vision 0.9 not loaded.	Edge0 is Phase-3 capability; FP8 table random-row term modelled at 0.41 ms/round.
B/engine N1: staging 0.25 GiB and host-other 0.1 GiB not derived; Flash margin thin.	G-HW-13, G-ENG-02, G-HW-03	RESOLVED	Staging derived from 2×64–80 MiB chunk boundaries, 64 MiB ingress and metadata; host-other covers AOT descriptors/route logs; Flash with generic 2.0/0.5 staging would be 51.6064 GiB, so the derived plan is committed.	P0-04 measures actual staging; Flash margin thin.
B/engine N2: feature matrix missing decode-paced chunked prefill and dual-GPU streamed KV.	G-ENG-21, G-ENG-16	RESOLVED	Added: concurrent decode-paced/chunked prefill Phase 2 (P0-11); dual-GPU streamed KV Phase 3 with explicit refusal at target contexts.	Both remain Phase 2/3.
B/engine N3: DeepSeek index not charged.	G-HW-21, G-ENG-13	RESOLVED	Index charged at 64×40=2,560 B/position (0.625 GiB at 262K); research projection 5.17 conservative/5.38 upper; refused as deployment.	DeepSeek geometry UNVERIFIED.
B/engine N4: Qwen4 state used R8 61.4 MiB, not worst-case 108 MiB.	G-ENG-14, G-HW-16	RESOLVED	Worst observed 108 MiB/lane used; max C target 2, zero-cache 8; Qwen4 P1 zero-cache max C 17; P0-09/U-03.	Exact state composition unresolved.
B/engine N5: fallback host-plan h_* buffers not sized.	G-HW-13, G-HW-05	RESOLVED	Fallback mode sized: Qwen4 0.146 GiB total, Mistral 0.20, Flash 0.182; page tables included; production inverted mailbox 8 MiB.	h_* sizes inherited from R2; P0-04.
B/engine N6: new wrapper/prose inconsistency; stale DFlash2 prose.	G-X-01, G-ENG-13	RESOLVED	New 04_reviews/sim_B_rebuttal.py rebuilds from stage ledgers; R8 profile workspace 1.1875 GiB two-card; stale DFlash2 sentence superseded; rebuttal authoritative.	Design prose remains in 03_designs and is not edited; blueprint uses rebuttal.
B/engine N7: Edge0 artifact scan and 0.9 GiB vision not explained.	G-HW-14, G-X-04	RESOLVED	Scan explicit: 44.3+5.59+3.48+47.7+2.0 MTP(disabled)=103.07 GiB; 0.9 GiB vision not loaded; if all loaded 103.97.	Edge0 remains Phase 3.
B/engine N8: Qwen4 device-only operator variants.	G-HW-13, G-HW-14	RESOLVED	IQ4_NL PLE device-only host 11.5605 GiB; BF16 PLE host 39.0341 GiB; canonical host-superset remains default and refuses BF16.	Device-only has no host refill tier.
B/engine N9: Gate A scope/ROI risk.	G-ENG-19, G-ENG-20, G-ENG-21, G-HW-24, G-X-07	RESOLVED	No production claim; Gate A narrowed to one-card Qwen4 32K forward + CPU-miss path + ledger; MTP/ReplaySSM Phase 1.5; P0-13/P0-14/P1-T04 remain.	Clean-room schedule and 150k+ LOC full scope remain dominant ROI risk.
5.3 Design C — STRATA-BRIDGE

Issue	Gate(s)	Disposition	Evidence/patch relied on	Residual risk
C/hw C-FF-01: 115.65/62.81/75.79 are uncalibrated R8 MTP-2 rows; no MI25 measurement.	G-X-02, G-ENG-12, G-K-19, AV-07, AV-26, AV-35	RESOLVED	Primary re-based to 41.594/20.551/18.902 at SDMA off, HBM 0.822314, 5.5 ms, precedence f=0.85, QSA-only CPU share, Flash table rows; no SLO.	No MI25 MTP/GEMV measurement.
C/hw C-FF-02: Flash table rows unmodeled; G-HW-14 marked compliant.	G-HW-14, G-HW-07, G-ENG-10	RESOLVED	48 rows × 4 KiB / 0.16 GB/s = 1.2288 ms per B=3 pass; Flash 18.90; G-HW-14 Phase-gated (P0-06).	Row packing/QLC tail unmeasured.
C/hw C-FF-03: two-GPU split not simulated; 0.02 ms/layer implies ping-pong while text says contiguous halves.	G-ENG-04, G-ENG-07, G-HW-10, G-ENG-05	RESOLVED	Explicit contiguous split; one boundary per target pass 0.02 ms; stage ring 0.625 GiB host; R8 single-card serial overlay labelled; no two-card decode gain.	Stage-boundary cost unmeasured; P0-12.
C/hw C-FF-04: DeepSeek, GLM and Edge0 1M have no admitted path.	G-HW-22, G-ENG-22, G-HW-23, G-X-04	PARTIAL	Refusals stand for interactive SLO; Phase-3 cold-spill offline class added with byte ledgers; mission gap stated (3/6 families; workload 4 unserved).	Phase-3 kernels not implemented; non-interactive only.
C/hw C-FF-05: primary uses default SDMA while policy is SDMA off.	G-HW-06, G-ENG-04, AV-04	RESOLVED	Primary SDMA off (6.0650 GB/s); default SDMA only as sensitivity after P0-02/P0-03; SDMA off costs about 23–25% on Mistral/Flash.	SDMA ordering soak not run.
C/hw C-FF-06: fixed prefill pool replaces Avalon lending; no measured overlap; second card mostly prefetch/table.	G-HW-17, G-ENG-07, G-ENG-08, G-ENG-05	PARTIAL	Fixed pool remains default (G-HW-17 alternative); optional Phase-3 controlled-lending experiment (2 GiB/card loan zone, no active KV/state, reader pins, restore-before-decode); precedence-aware claim replaces full-layer max; measured overlap P1-T04.	Lending not delivered in P1/P2; no measured overlap.
C/kernel FF-01: claims select unvalidated SDMA/HBM branch; 5.5 ms/kernel count omitted.	G-HW-06, G-K-07, G-K-18, G-K-19, G-X-02	RESOLVED	Primary SDMA off, HBM 0.822314, 5.5 ms, precedence; 11×3 µs kernel sensitivity 40.74/20.34/18.67; 0.75 and no-5.5 rows upper bounds.	No MI25 quant-GEMV/kernel count.
C/kernel FF-02: no path to DeepSeek/GLM/Edge0 1M; no KDA/DSA, Engram, DSpark, IQ1_M.	G-HW-22, G-X-04, G-ENG-22	PARTIAL	Mission gap plus Phase-3 cold-spill offline class; no interactive SLO; kernels listed as Phase-3 build items.	As C/hw C-FF-04.
C/kernel FF-03: node-0 margins 0.452/0.582 GiB on unverified charges.	G-HW-03, G-HW-13, G-ENG-02, G-ENG-09	RESOLVED	Split-ownership additive arenas: Mistral 33.537, Flash 36.846; stage ring 0.625 host; worker pageable 0.25; control plane node 1 8 GiB; totals 40.114/46.906; margins 10.660/3.868; Qwen4 host-full replica 16.3.	57 GiB census, 4.97 remainder, Mistral 0.25 state, page tables remain P0.
C/kernel FF-04: whole-machine overlap/lending/cold-disk partial; no measured timeline.	G-ENG-07, G-HW-17, G-ENG-08, G-ENG-13	PARTIAL	Precedence-aware schedule plus P1-T04; Qwen4 8 GiB-arena cold-tier exercise (S_disk 32, 2.04 GiB tail, 37.32 tok/s projection) exercises O_DIRECT/io_uring and NVMe overlap; optional Phase-3 lending.	No measured overlap; no product disk-expert tier.
C/kernel FF-05: delivery scope/ROI; two engines duplicate.	G-X-06, G-X-07, G-ENG-19	PARTIAL	Preserve process isolation/supervisor; Phase 1 one engine/slice; share kernel/quant/KV core; Engine A/swap Phase 2; minimal IPC; hard go/no-go P0-X1.	Still multi-year; two engine topologies remain.
C/kernel FF-06: codec/arithmetic edge choices open.	G-K-02, G-K-03, G-K-11, G-K-12, G-K-15, G-K-16	RESOLVED	Freeze v_cvt_pkrtz to exact small integers with FP64 oracle; Q8_0 two's-complement/weights -128 handled, activations clamped/refused; MXFP4 e=255 NaN/reject; PQ2_0 q=3 and T2 code 10 illegal; PTQ1_0 base-3 or repack to T2; IQ4_NL 32/18; Mistral E4M3; StateImage composition.	P0-17 oracles not run; PQ2_0/PTQ1_0 have no admitted target.
C/engine FF-01: three target families refused; mission incomplete.	G-HW-22, G-ENG-22, G-X-04	PARTIAL	Same as C/hw C-FF-04.	Phase 3 only.
C/engine FF-02: three-tier/NVMe overlap not delivered for admitted models; F-15 P2 label unsupported.	G-ENG-21, G-ENG-17, G-ENG-07, G-ENG-10	PARTIAL	Relabel F-15 device+host product for admitted targets; Qwen4 cold-tier exercise only; no product expert-disk SLO; DeepSeek/GLM/Edge0 offline class.	Product three-tier absent.
C/engine FF-03: headline upper bound; stage boundary inconsistent; R8 uncalibrated.	G-K-07, G-K-19, G-ENG-12, G-ENG-07, G-X-02, G-ENG-22	RESOLVED	Primary 20.55/18.90; range; stage boundary one per pass; R8 upper bound; no SLO.	As above.
C/engine FF-04: control plane not charged/bound; stage ring ambiguity; Flash 41 GiB arena not derived; census.	G-HW-03, G-HW-13, G-ENG-02, G-ENG-13	RESOLVED	Control plane/supervisor node 1 8 GiB; worker pageable 0.25 node 0; stage ring 0.625 host; Flash arena 36.846 derived; Mistral 33.537; Qwen4 host-full replica; 49 provisional/57 refused; exact minimum node-0 availability.	Page tables, state, census remain P0.
C/engine FF-05: two-engine clean-room plus Avalon fork poor ROI.	G-X-06, G-X-07, G-ENG-19	PARTIAL	Share kernel/quant/KV core; keep supervisor boundary; Phase 1 one engine; Engine A/swap Phase 2; cut duplicate surfaces.	Multi-year; two topologies remain.
5.4 Design D — DIRECT-KFD / VULKAN-REBEL

Issue	Gate(s)	Disposition	Evidence/patch relied on	Residual risk
D/hw F-D4: host ledgers reserve full expert arena while R8 uses additive GPU+host coverage; one-owner claim contradicted.	G-HW-13, G-ENG-02, G-ENG-13, AV-18	RESOLVED	Adopt additive host-tier semantics: Qwen4 host arena 9.996484, Mistral 33.537109, Flash 38.0 allocated/36.845703 live; host totals 33.284/37.613/45.562; margins 17.490/13.161/5.213; no double reserve.	P0-04/P0-05 reconciliation; 38 GiB Flash allocation has spare.
D/hw F-D6: direct AQL hot path, custom copy kernel, 1 h soak and kernel-count trace unmeasured.	G-K-18, G-K-23, G-HW-11, G-HW-12, G-ENG-19	PARTIAL	AQL-Escape Gate P0-10/E-S2 first go/no-go; dispatch sensitivity 1.5–5.0 µs changes primary <2%; if it fails, identity withdrawn and no silent HIP fallback.	AQL dispatch/copy/soak unmeasured.
D/engine D-FF-01: host arena vs additive cache over-reservation and vision refusal.	G-HW-13, G-ENG-02, G-ENG-13, G-HW-14	RESOLVED	Same as D/hw F-D4; Mistral vision host 40.669 fits; resident-on-card0 variant 14.032/15.984; parking 6/4/1 lanes only with reserved state pool; zero-idle is Phase 2.	Zero-idle not measured; parking unadmitted.
D/engine D-FF-02: per-layer performance/AQL copy path; PCIe co-dominant at h=0.80.	G-HW-06, G-ENG-04, G-K-18, G-ENG-07	PARTIAL	Bottleneck narrative corrected; AQL copy 5.5/5.0/4.0 GB/s sensitivities; 4-of-64 CU reservation; serialized floor; primary uses measured blit as conditional upper path.	AQL copy rate/CU interference unmeasured; on critical path.
D/engine D-FF-03: Flash 49/57 GiB census treated as settled; no UNVERIFIED label.	G-HW-14, G-X-04, AV-33	RESOLVED	49 GiB provisional UNVERIFIED; 57 GiB sensitivity: 38 GiB arena leaves 4.898 GiB experts on disk and 15.774 tok/s; 42.86 GiB arena leaves 0.333 GiB margin and 16.434 tok/s at h=0.80; AV-33 cleared.	Census unresolved; P0-05.
D/engine D-FF-04: Phase-1 claim uses host arena/CPU miss while feature matrix classifies them Phase 2.	G-ENG-21, G-ENG-22, G-ENG-13, G-HW-14	RESOLVED	Host expert arena, host-tier path and AVX2 CPU-miss kernels moved into Phase 1; feature matrix/LOC corrected; Phase-1 ~26–40k LOC, 18–28 weeks.	Phase-1 scope grows; P0-04/05/07/08/09/10.
6. Design-by-design rationale

6.1 B — HELIOS-NATIVE (winner)

Why it wins. B has no formal veto. Its Wave-4.5 conservative projections are the highest on every admitted configuration: Qwen4 Phase 1 67.62 tok/s (32K one-card, MTP K=2), Qwen4 Phase 2 81.98 tok/s (196K, MTP K=2), Mistral 31.96 tok/s (262K, text-only, MTP K=2), Flash 29.68 tok/s (262K, table on disk, MTP K=2). The upper-bound same-scenario values are 84.82/112.13/36.40/33.30. These are projections, not measurements. Its architecture is the most complete host-truth construction: clean-room AOT layer programs, lock-free node-0 dispatcher with inverted mailbox, host-superset/GPU-subset tier semantics, per-stage arena zones, fixed prefill pool first and controlled lending second, host-staged two-card pipeline with paired-lane path, and explicit refusals. It prices all six model families, including DeepSeek/GLM research/refused and Edge0 Phase-3 capability. It uses the measured node-0 limits, TTM, x8/x16 paths, NVMe, HBM and CPU rates. Its own Wave-4.5 patches (per-stage joint cache, workspace 0.59375 GiB/card, 64 MiB/lane activation, Qwen4 108 MiB state, Mistral E4M3 record spec, table row I/O, Edge0 FP8) are mandatory baseline parts of the winning design.

Why it is conditional. B's primary still rests on: HBM 0.75 × 484 GB/s (no quant-GEMV measurement), 8 launches/layer × 3 µs (design budget), 5.5 ms target-pass overhead (cross-architecture), QSA-only CPU share (bitwise equality unproven), Flash 49 GiB census/4.97 GiB remainder (unverified), 16-row/token table I/O (analytical), Mistral ReplaySSM record (unpublished), inverted mailbox ordering (unverified), and no measured P1-T04 overlap. The master specification may not present any B tok/s as an SLO or production guarantee.

B's own patches required before Phase 1. Yes. The following are not optional: per-stage joint cache/ledger, full per-stage workspace, per-lane activation slab, Qwen4 108 MiB state charge, Mistral family codec and 3-Householder GDN plan, Qwen4/Flash table row I/O charge, Edge0 FP8 label, DeepSeek index charge, Qwen4 device-only operator variants, fallback h_* accounting, and the precedence-aware layer program. The blueprint incorporates these as baseline.

6.2 C — STRATA-BRIDGE (runner-up)

C is the strongest safety architecture: zero-device-handle control plane, supervisor-owned quarantine/engine swap, no retry, cold-boot recovery, startup-fixed pools, no graphs/VMM/lending by default. It has no formal veto. Its post-patch projections are 20.551/18.902 tok/s (Mistral/Flash), Qwen4 196K 41.594, Phase-1 38.794. Its weaknesses are exactly its four unique unresolved gaps: (1) DeepSeek/GLM/Edge0 1M have no interactive path; (2) Avalon prefill lending is not delivered (fixed pool plus optional Phase-3 experiment); (3) no product three-tier/NVMe expert tier for admitted models (cold-tier exercise only); (4) the two-engine clean-room/Avalon split remains multi-year (~150–230k LOC). It is the runner-up because its safety score is 6.5 and it has no formal veto, but it cannot match B's throughput, feature scope or single-core ROI story.

6.3 A — VEGA-AVALON

A is the most correction-disciplined fork and retains the lowest-rebase path plus real prefill-lending and QSA-only CPU-share work. Its post-patch numbers are 23.315/13.703 tok/s (Mistral/Flash), Qwen4 P1 35.959, P2 38.771. The Flash collapse is severe because its primary is DFlash2-7 with table rows under the conservative CPU-share policy; the no-draft Flash fallback is 23.049. Its formal vetoes are resolved except the Mistral MTP-2 record, which remains partial; its worktree is compile-only with 4,113 spill-marked kernels; its provenance audit is file-level, not behavioural; and it refuses DeepSeek/GLM with Edge0 Phase-3 only. It has the highest ROI score (4.75) but the second-lowest final physics (4.0) and remains third overall.

6.4 D — DIRECT-KFD / VULKAN-REBEL

D is the most host-constant-honest and safety-explicit candidate, and all four formal veto reviews are resolved at design level. Its post-patch numbers are 19.903/18.403 tok/s (Mistral/Flash), Qwen4 196K 39.938, Phase-1 plain 37.380, MTP-2 44.661. Its AQL-Escape Gate is existential: direct ROCr/AQL dispatch, custom copy kernel, 1 h SDMA-off soak and kernel count are unmeasured; if P0-10 fails, its identity is withdrawn. It adds 5–7k LOC of custom runtime and its total scope is ~90–135k LOC / 13–19 months. Its max C is 1/1 for Mistral/Flash. It is fourth.

7. Cherry-picks (strictly additive, no Frankenstein)

Only three mechanisms from losing designs are admitted. Each is a bounded addition to B's existing architecture, not an import of another design's execution core. Rejected for complexity/rebase debt: A's Avalon fork base, C's dual-engine swap, D's direct-AQL runtime. All cherry-picks are optional for Phase 1; they must not delay Gate A.

ID	Source	Mechanism	Exact integration point in B	Strict benefit	Complexity cost
CP-1	A	Per-card prefill-loan peak-occupancy proof: never-lent floor, two-slot prefetch charge, stage-boundary charge, peak=max(decode target+floor, prefill slots+compute+floor).	B h9/plan Phase-2 controlled-lending gate (B §3.7/§7.5), before P0-11 admission. Floor = max(0.3 GiB, 5% of card cache); boundary ring inside host staging.	Makes Avalon-style Phase-2 lending provably safe/admissible without changing the Phase-1 fixed pool; prevents hidden uncharged loan/prefetch buffers.	~250–400 LOC planner/validation plus P0-11 tests; ~1–2 engineer-weeks; no rebase; no new runtime path.
CP-2	C	Supervisor-owned quarantine ledger keyed by GPU BDF + boot ID + serial; no auto-retry/restart of a faulted device; cold-boot-only recovery.	B external supervisor and h9/runtime watchdog (B §7.2/§7.6); h9_plan checks quarantine before device open; runbook consumes the same record.	Closes the process-restart-without-cold-boot ambiguity; enforces fail-closed across restarts; no hot-path impact.	~150–300 LOC plus P0-14 fault-injection tests; no new device-handle path.
CP-3	A	Per-stage DFlash2 target-feature rings (16 MiB stage 0 / 24 MiB stage 1 per lane) and cross-stage feature transfer charged at the boundary.	B h9/plan DFlash2 ledger and stage-boundary accounting (B §4/§9.3), only for Qwen3.8-Flash-Next/Qwen4 DFlash2 Phase 2. Primary MTP path unaffected.	Makes DFlash2 K=4 cache/max-C accounting stage-exact; removes flat-ring under/over-charge ambiguity.	~100–200 LOC ledger fields plus boundary calibration; ~0.5–1 week; no kernel change.
Not cherry-picked: A's ggml/Avalon base (rebase debt), C's two-engine selector/swap (complexity), D's direct ROCr/AQL runtime (unmeasured 5–7k LOC and identity risk), any 64-request drafting scheme, any full-layer max() overlap model.

8. Dissents and corrected reviewer positions

C's refutation of the hw-architect residual direction is accepted. The Wave-4 hw-architect review applied an ~0.81 down-factor to the +5.5 ms rows to get ~45/52 tok/s. R8's Avalon RX 7900 XT cross-check actually under-predicts MTP-2 by ~52% at the no-MTP-fitted hit rate and still by ~16–22% after solving 5.5–6.3 ms overhead; the residual is negative, not positive. The adjudicator therefore does not use the 45/52 figures. This does not rescue C's old headline: G-K-17 CPU-share removal, precedence, SDMA-off and table rows still lower the post-patch primary to 20.55/18.90. The same correction applies to A's and D's old review-adjusted figures.
The Wave-4 hw-architect's 53.9/24.3/22.8 GDN-share-removal recomputation was directionally right but not final. It isolated one hazard; the rebuttals then added precedence, 5.5 ms, table rows, SDMA-off and (for A/D) other corrections. The adjudicator uses the rebuttal claims, not intermediate review arithmetic.
B's original 60.58/73.22 and A/C/D's Wave-3 headlines are withdrawn. They are retained only as provenance. The master specification uses B's 31.96/29.68/67.62/81.98 primary and labels all upper bounds and conditional full-share rows.
The formal-veto ledger treats the Wave-4.5 claims, not the unedited Wave-3 prose, as the post-patch state. This follows the campaign instruction that the rebuttal claims are authoritative. The original design documents remain in 03_designs and are not modified. A's Mistral MTP-2 claim is still not admissible because its record is unpublished; that is why it is PARTIAL rather than RESOLVED.
No candidate gets credit for R8 self-checks, aggregate/tensor-split rows, Edge0 h=0.85, or MTP absolute values as validation. All three specialist reviews flagged these; the adjudicator agrees.
The adjudicator does not accept "MTP-2 is conditional" as a way to retain a headline number. A's Mistral MTP-2 23.315 is reported but its no-draft fallback 22.085 is the admissible configuration; B's Mistral MTP-2 31.96 is reported but conditional on P0-09; B's primary Mistral still uses MTP K=2 and is therefore itself conditional. This is a condition on B, not a veto.
9. Rejected alternatives and rejected premises

9.1 Rejected designs

A (VEGA-AVALON): best ROI and a real lending design, but post-patch Flash 13.703 tok/s is the lowest of the four; formal veto history; Mistral ReplaySSM record unresolved; compile-only worktree; refuses DeepSeek/GLM. Rejected.
C (STRATA-BRIDGE): best safety and a strong no-veto posture, but post-patch throughput is 35–40% below B on Mistral/Flash; four unresolved mission/ROI gaps; fixed prefill pool; two-engine multi-year scope. Rejected as winner; runner-up.
D (DIRECT-KFD / VULKAN-REBEL): honest host constants and a coherent AQL experiment, but the AQL identity is unmeasured and conditional, post-patch throughput is the lowest, max C is 1/1 for Mistral/Flash, and the custom runtime adds 5–7k LOC and failure modes. Rejected.
Any Frankenstein combination of A's Avalon engine, C's dual engines and D's AQL runtime is rejected. The three cherry-picks in §7 are bounded plan/supervisor/ledger additions, not an execution-core merge.
9.2 Rejected premises

124.5 GiB KFD, 117 GiB cap, 60.5 GiB per-node, 128 GiB kernel-visible RAM; node-1 GPU tiers; one GPU per socket.
Symmetric x16, 12 GB/s/card or 24 GB/s aggregate; 3.2/3.5 GB/s NVMe; 3.0 GB/s "available" mirror bandwidth.
64 full-context lanes; 64 active requests with a block drafter; MTP drafting all 64.
Stock AMD P2PDMA NVMe-to-VRAM; ReBAR/BIOS flashing; native gfx900 dot2/dot4/MFMA/WMMA/BF16/FP8/E2M1; v_pk_fma_f16 as FP32 accumulate.
Graphs over loaned/remapped/dynamic memory; runtime pinning/pageable large DMA/allocation growth; active host KV default; 4×1M host KV default.
MTP/DFlash2 absolute values, R8 self-check pass, aggregate/tensor-split rows or Edge0 h=0.85 as feasible/validated.
"Ten KV formats is parity"; "ClassLRU/LFU" as NInfer admission; "ReplaySSM sparse snapshot"; "vision host mode" or drafter-VRAM borrow; "full NInfer parity".
10. Risk register (winner)

Risk	Likelihood	Impact	Mitigation / gate
Quant-GEMV HBM below 0.75×484	Medium	All tok/s lower	P0-08; re-baseline R8; IQ4_XS/Q4_0 path; no SLO.
Per-layer kernel count/sync above 8×3 µs	Medium	24 µs/layer budget fails	P0-08/P0-02 count kernels; AOT command list; Phase-2 persistent/AQL only after P0-10.
GPU→host mailbox/doorbell ordering fails	Medium	No overlap; hang	P0-03/P0-14; fallback host-plan 31.06/28.70; serialized floor 26.41/23.83; fail closed.
Flash 49/57 census or 4.97 GiB remainder	Medium	Flash 262K refused	P0-05; 49 provisional; 57 sensitivity; refuse if remainder pinned.
Flash table 16-row latency/QLC	Medium	Flash claim lower	P0-06; 1.2288 ms/B=3 charge; ram-hot only if headroom; refuse if worse.
Mistral ReplaySSM record/0.25 GiB state	High	Mistral MTP invalid	P0-09/U-17; MTP conditional; plain 26.96.
CPU/GPU bitwise share unqualified	High	Full-share upside lost	P0-07/P0-09; QSA-only share in primary; full-share 44.73/47.41 conditional.
Inverted mailbox fallback not fast enough	Medium	Lower utilization	Fallback + serialized floors; credit scheduler; P1-T04.
Node-0 headroom (Mistral 5.23 GiB, Flash 2.32 GiB)	Medium	Startup refusal	Startup re-read; staging/other derived; P0-04/P0-05; no node 1.
SDMA default unsafe	Medium	Use SDMA off; 26.35/23.28	P0-02/P0-03; SDMA-off policy.
SMU −22/D-state/wedge	Low–Medium	Device lost	runpm=0, mode1/KFD fixes, watchdog, supervisor, no retry, cold boot; P0-14; CP-2 quarantine.
Power/thermal/PSU	Medium	Instability	300 W/card provision; airflow; ≥1 h soak; P0-13.
Clean-room schedule/ROI	High	Late Gate A	Narrow Gate A; AOT program; no feature creep; stop rule; 35–50k LOC Phase 1.
1M QSA/indexer/attention	Medium	Edge0/GLM projections	P0-09/P0-11; C=1; refuse interactive.
Vision overlay/suspend/Dexter/APIs	Medium	Feature gaps	Phase 2/3; explicit refusal; no parity claim.
64-request/block drafter	Low–Medium	Overcommit	Published max C; C≤8 block drafter; MTP stops >8.
LDS/IQ3_S/occupancy	Medium	Kernel rate	P0-08/P0-09; LDS budget; ≤128 VGPR; measured explanation.
11. Unresolved conditions

The winner is conditional on the following. They are also carried into the master specification.

P0-05: Flash 49 vs 57 GiB expert census and 4.97 GiB remainder; 49 GiB provisional; if 57 or remainder pinned, Flash 262K refused.
P0-06: Flash/Edge0 table random-row I/O at 4 KiB and 0.16 GB/s; QLC QD/latency/hot-row distribution.
P0-02/P0-03: default-SDMA ordering and sustained-load soak; primary uses default SDMA, SDMA-off sensitives 26.35/23.28.
P0-08: quant-GEMV HBM and per-layer kernel count; primary HBM 0.75×484, 8 launches/layer.
P0-10: MTP/DFlash2 acceptance, 5.5 ms overhead and route-union curves.
P0-09/P0-07: CPU/GPU bitwise canonical equality; QSA-only CPU share primary; full-share upside conditional.
P0-09/U-17: Mistral three-Householder ReplaySSM record and per-lane state; Mistral MTP conditional.
P0-03/P0-14: inverted mailbox ordering; fallback/serialized floors.
P0-11: max C at target contexts 2/1/1; prefill/TTFT/parking/lending; no 64 full-context.
P0-04/P0-05: host staging/page-table/first-failure walk; Mistral/Flash headroom.
P0-13: 300 W/card provision and ≥1 h soak.
P0-14: failure injection, watchdog, supervisor, cold-boot recovery, quarantine ledger.
Phase-1 Gate A: one-card Qwen4 32K vertical slice; P0-X1; artifact loader; no graph; no runtime pinning; ledger reconciliation.
DeepSeek/GLM/Edge0: no interactive product path; Phase-3 cold/research; no proxy; no SLO.
No full NInfer parity: Phase-1 KV subset bf16/int8; Phase-2 adds eight; Phase-3 adds fp16/mxfp8/sealed; vision overlay/suspend/Dexter/router/APIs phased.
12. Supporting artifacts

Constitution: 00_constitution/spec.md, 00_constitution/agents.md.
Gate contract: 02_constraints/hard_gates.json; resolution note: 02_constraints/R7_SIM_RESOLUTION.md.
Wave-2 audits: 02_constraints/audit_hw.md, audit_kernel.md, audit_engine.md.
Simulator: 01_research/R8_physics_simulator.py v1.1.0-wave2; results 01_research/R8_sim_results.json (2 MB, parsed with Python).
Designs: 03_designs/design_A_vega_avalon.md, design_B_helios_native.md, design_C_strata_bridge.md, design_D_aql_vulkan_rebel.md; claims and simulators alongside.
Reviews: all 12 04_reviews/review_<ID>_<specialist>.{md,json}.
Rebuttals: 04_reviews/rebuttal_A.md .. rebuttal_D.md; rebuttal_A_claims.json .. rebuttal_D_claims.json.
Patched simulators: 04_reviews/sim_A_rebuttal.json, sim_B_rebuttal.json, sim_C_wave45_patched.json, sim_D_wave45_patched.json.
Decision artifacts: 05_decision/scorecard.json, 05_decision/ADJUDICATION_REPORT.md.
Build specification: 06_blueprint/MASTER_ARCHITECTURE_SPEC.md.
End of report.