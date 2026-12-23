HELIOS-900 — WAVE 6 FRESH-AGENT RALPH RED-TEAM ERRATA

Round: 1–3 of 3 (this file is the shared memory; append, do not rewrite prior rounds) Reviewers (tribunal): Hardware & Platform Systems; MI25 (gfx900) Kernel & AVX2 Compute; Engine Architecture, Tiering & Interface Date (UTC): 2026-12-18 Scope of this round: 00_constitution/spec.md, 00_constitution/agents.md, CAMPAIGN_LOG.md, 02_constraints/hard_gates.json, 01_research/R8_physics_simulator.py, 06_blueprint/MASTER_ARCHITECTURE_SPEC.md; cross-checked against 04_reviews/rebuttal_B_claims.json, 04_reviews/sim_B_rebuttal.py/.json, 03_designs/design_B_helios_native.md, 04_reviews/review_B_*, and the measured host sysfs/lspci facts. Files changed in this round: 06_blueprint/MASTER_ARCHITECTURE_SPEC.md and this file only. No file under 00_constitution/, 01_research/, 02_constraints/, 03_designs/, 04_reviews/, or 05_decision/ was modified. No Wave-5 winner re-adjudication was performed.

Severity legend: CRITICAL = can over-admit capacity, break a hard gate, or produce a wrong/corrupt codec/configuration if followed; HIGH = material misstatement of a claim, capacity sensitivity, or evidence chain; MEDIUM = material feature/model disclosure or accounting gap that can mislead a gate decision; LOW = documentation/label/command precision.

Status legend: PATCHED = blueprint text fixed in this round; PATCHED-DISCLOSURE = the defect is in a read-only evidence file or unmeasured item and the blueprint now carries the binding correction/caveat and named gate; VERIFIED-NON-DEFECT = investigated and found not to be a defect.

Round-1 summary

ID	Severity	Area	Finding (one line)	Blueprint status
RT-01	CRITICAL	Node-0 parking	Mistral text-only fits one 2.875 GiB lane (blueprint said it did not); "only Qwen4" false; Qwen4 Phase 2 fits 8 lanes, not 8–9 (9 exceeds node-0 cap)	PATCHED
RT-02	CRITICAL	Max-C formulas	per_lane_cost/parking formulas omit the 64 MiB activation slab, the stage-prorated 64 MiB state-image extra, and stage-conditional MTP KV; the old formula would compute Qwen4 P1 zero-cache 21 instead of 17	PATCHED
RT-03	CRITICAL	64-request/MTP	"MTP drafts for at most 8 at once" implies a mixed 8-draft + 56-plain mode; 64-request config would verify 80 target columns, exceeding the 64-column cap; gates require auto-plain >8	PATCHED
RT-04	HIGH	Flash 57 GiB	57 GiB sensitivity in §3.4 is Design D's (38 GiB arena, 4.898 GiB tail, 42.86 GiB arena, 0.333 GiB margin, 15.774/16.434 tok/s), not B's; §3.4 cross-reference to §9 is false	PATCHED
RT-05	HIGH	x8/x16 & stage balance	Two-card projections use R8's 9.1346 GB/s equal-share effective H2D; the published splits are unequal and cache-fraction-balanced, not time-balanced; B design's disclosure/rationale was dropped; "per-path rates in every ledger" is false for these projections; SDMA-off 6.0650 labelled MEASURED should be derived/GATE	PATCHED
RT-06	CRITICAL	PQ2_0 codec	PQ2_0 34 B/128 is hard-coded/frozen although R7 says geometry is UNVERIFIED and R1 says NInfer's PQ2_0 converts to t2_g128_fp16; gate G-K-15 only authorizes q=3 illegal for the pinned PrismML artifact	PATCHED
RT-07	MEDIUM	Disk-table I/O	DeepSeek Engram 48 rows/token is charged as 16 rows in the B simulator; 5.17/5.38 is optimistic (recomputed ≈5.15/5.35); 4 KiB is I/O page granularity, not row size; Flash 90 B, Edge0 161 B, DeepSeek 144 B; Edge0 0.4096 ms/round was undisclosed	PATCHED-DISCLOSURE
RT-08	MEDIUM	DFlash2	DFlash2 K=4 row uses the MTP VRAM ledger, not CP-3's 16/24 MiB per-stage rings; "CP-3 makes K=4 stage-exact" is unverified; DFlash2 is Phase 2 in §7.1/§8.3 and Phase 3 in §8.4; §3.4 parenthetical cites Qwen4 acceptance in the Flash row	PATCHED
RT-09	MEDIUM	KV phase	Generic fp16 KV is Phase 2 in the §7.2 table but Phase 3 in the scoping paragraph/§8.3; scope list excludes fp16	PATCHED
RT-10	MEDIUM	Avalon pillar	Qwen4 Phase 2 primary leaves 7.709375 GiB VRAM idle (4.888203 + 2.821171); zero-idle VRAM pillar not met for primary configs and not disclosed in the blueprint	PATCHED-DISCLOSURE
RT-11	MEDIUM	Fallback mode	Fallback h_* buffers (0.146/0.20/0.182 GiB) and fallback host totals (28.04/46.75/49.64 GiB) are not in the family host tables; host plan must include them for the fallback mode	PATCHED
RT-12	MEDIUM	Phase-1 placement / split	Phase-1 one-card slice is on GPU0 x8 (slower path) with no rationale; stage splits put more layers on x8 for Mistral/Flash/Edge0 (cache-fraction-balanced, not time-balanced); no stage-time balance metric	PATCHED
RT-13	LOW/MEDIUM	BDF binding	Blueprint does not explicitly bind GPU0/GPU1 to BDFs/root ports; "GPU0 x8" could be read as a HIP ordinal	PATCHED
RT-14	MEDIUM	R8 calibration	R8's Avalon RX 7900 XT cross-check under-predicts MTP-2 by 52.11% (43.58 vs 91.0 tok/s); blueprint omits this residual and only names the 5.5 ms target-pass input	PATCHED
RT-15	LOW	Round-time tables	Projection tables omit draft time and ≈0.1 ms round overhead; round times are not reconstructible from the listed rows	PATCHED
RT-16	LOW	Claim labels	§9.2 primary rows do not carry Mistral P0-09 conditional, Qwen4 Phase-1.5 MTP, Flash P0-10 MTP labels; DFlash2 sensitivity label	PATCHED
RT-17	LOW	ReplaySSM test command	--m 0..K in §8.5 does not cover the gate's m=0..A+1; use 0..K+1 (A=K)	PATCHED
Confirmed defects and exact fixes

RT-01 — CRITICAL — Parking headroom arithmetic is wrong (Mistral, "only Qwen4", Qwen4 9 lanes)

Where: §6.3 "No active host KV" bullet; §7.4 parking bullet (before patch); §3.8 cross-family parking column. Evidence: 04_reviews/sim_B_rebuttal.json ledgers mistral.host_total_gib = 46.548738, node0_headroom = 5.225897, host_parking_snapshot_gib_per_lane = 2.875; mistral_overlay.host_total = 49.604695, headroom 2.169940; qwen4_p2.host_parking_snapshot_gib_per_lane = 2.734375, headroom 23.882264; 04_reviews/rebuttal_B.md F5: "Mistral text-only ... One parking lane (2.875 GiB) fits ... overlay ... no parking lane fits"; 04_reviews/rebuttal_B_claims.json host_ledgers.mistral_text_only.headroom = 5.2259, parking_lane_gib = 2.875; 04_reviews/rebuttal_B_claims.json host_ledgers.qwen4_p2.headroom = 23.8823; 03_designs/design_B_helios_native.md line 470's old "9 lanes" was based on the older 2.6264 GiB lane. Mechanism: The blueprint regressed the Wave-4.5 F5 parking correction. It stated "Mistral headroom 5.226 GiB is less than one 2.875 GiB lane" (false: 5.226 > 2.875) and "Only Qwen4 has meaningful headroom" (false: Mistral text-only fits one lane). It also retained "up to 8–9 lanes" for Qwen4 after the parking lane was updated from 2.6264 to 2.734375 GiB: 9 × 2.734375 = 24.609375 GiB > 23.882264 GiB headroom. A 9-lane pool would push host total to 27.892371 + 24.609375 = 52.501746 GiB, exceeding the 51.7746353 GiB node-0 cap by ~0.727 GiB. Both errors are capacity/admission bugs. Exact fix: Use the measured snapshots: Mistral text-only fits one 2.875 GiB lane (headroom 5.225897); Mistral overlay fits none (headroom 2.169940); Qwen4 Phase 2 fits at most 8 lanes of 2.734375 GiB (9 requires 24.609375 and must be refused); Flash/DeepSeek/GLM/Edge0 fit none. Remove "only Qwen4". Startup must compute parking_pool_gib = configured_lanes × per_lane_snapshot_gib, assert host_total + parking_pool_gib <= node0_plan_cap, and refuse otherwise; no 9-lane Qwen4 Phase-2 configuration. Also charge the parking pool's page tables (2 MiB/GiB) by adding the pool to host_pre_page: the 8-lane Qwen4 P2 pool leaves ~1.95 GiB after snapshot+page table; a 40-lane Qwen4 P1 pool is at the cap edge (~0.008 GiB) and must not be advertised without that charge. Blueprint patch: §0.3 invariant 11; §3.1 parking bullet; §6.3; §7.4; §11 G-HW-16/G-ENG-14. Added a testable admission check requirement.

RT-02 — CRITICAL — Per-lane and parking formulas omit the activation slab, state-image extra, and stage-conditional MTP KV

Where: §3.1 code block per_lane_cost(stage); §3.1 parking bullet; §6.3 parking formula. (The printed per-lane/parking values in §3 are correct; the formulas are stale.) Evidence: 04_reviews/sim_B_rebuttal.py ledger() computes per_lane = kv + idx + st + (extra_state_gib * gd/gdn) + (mtp_kv if mtp_stage == i) + PER_LANE_ACT with PER_LANE_ACT = 0.0625 and extra_state_gib = 64/1024; parking = kv_full + idx_full + state_gib + extra_state_gib + mtp_kv. Published values: Qwen4 P1 per-lane 0.658203125 = 0.533203125 + 0.0625 activation + 0.0625 state-image extra; Qwen4 P1 parking 0.595703125 = 0.533203125 + 0.0625 state-image extra; Qwen4 P2 stage 0 1.236588542 = 1.144921875 + 0.0625 + (14/30)×0.0625; Qwen4 P2 stage 1 1.622786458 = 1.526953125 + 0.0625 + (16/30)×0.0625. The B design/rebuttal patched these (F7, H-2, N4). Mechanism: The old formula gives a smaller per-lane cost. For Qwen4 P1 zero-cache it would compute 1 + floor(10.757421875 / 0.533203125) = 21, versus the published 17 (B claims qwen4_p1.max_c_zero_gpu_cache = 17). An implementer following the printed formula could admit 4 more lanes than the ledger allows (~2.6 GiB VRAM overcommit); the host-parking formula similarly omits the 64 MiB state-image extra and would overstate lane counts. This is the exact Wave-4.5 "per-lane draft/workspace accounting in max C" hazard reappearing as a stale formula. Exact fix: The formulas must be:

Code block


per_lane_cost(stage) = KV_lane + index_lane + state_lane
                     + (MTP_KV_lane if the stage owns MTP else 0)
                     + 0.0625 GiB activation slab (per stage)
                     + 0.0625 GiB × GDN_layers(stage)/GDN_layers(total)  # state-image extra
                     + (16/24 MiB per-stage DFlash2 ring if DFlash2 is selected)
host_parking_per_lane = kv_full + index_full + state_full
                      + 0.0625 GiB state-image extra + mtp_kv
The 64 MiB activation slab is VRAM-only (per stage, 128 MiB across a two-stage plan); the state-image extra is 64 MiB total and is both prorated in VRAM and charged fully in the host snapshot; MTP KV is charged only on the MTP-owning stage. Publish the component columns for each stage in §3 and require a startup reconciliation assertion against the ledger. The previous formula is withdrawn; the printed per-lane values remain authoritative. Blueprint patch: §0.3 invariant 12; §3.1 formulas and bullets; §6.3.

RT-03 — CRITICAL — MTP "drafts for at most 8 at once" contradicts auto-plain above 8 and the 64-column cap

Where: §7.1 "Hard configuration gates"; §7.4 first bullet. §0.3 invariant 8 and §6.5 refusal 3 were already correct ("MTP drafting stops above 8 requests"; "auto-plain >8"); the two later sections regressed to "at most 8 at once". Evidence: Gate G-ENG-15: "MTP may configure up to 64 but auto-plain above 8 (32 Flash device); total target columns <=64." Gate G-ENG-11: "MTP drafts off above 8 (32 Flash device)". 03_designs/design_B_helios_native.md line 1047: "MTP C≤64 but auto-plain >8 (32 Flash); total columns ≤64." The blueprint's own §6.5 refusal 3: "MTP drafting is requested for >8 requests (or >32 for Flash-Next with device experts)". With 8 drafted requests at K=2 (B=3) plus 56 plain requests, the target columns are 8×3 + 56×1 = 80 > 64; with K=15 (Flash) it is 8×16 = 128 > 64. A mixed mode also exceeds the target-column cap declared in the same paragraph. The B design's "verifies at most 64 tokens" (line 790) makes the column cap a hard limit, not a soft target. Exact fix: State "MTP may be configured for up to 64 requests but auto-plains when more than 8 requests are active; there is no mixed mode that drafts a subset of 9–64 requests." Keep Flash-Next's one-token exception for batches 9–32 and plain above 32. Add the effective-width cap: K_effective = min(K_family, floor(64/C) − 1) for multi-token MTP; Flash's one-token mode is B=2 per request for C≤32; Flash MTP 15 is admissible only at C≤4 (and the general 8-request drafting cap still applies). Startup admission must reject any configuration whose computed total target columns exceed 64. Keep block drafters at C≤8 and the 64-active-request + block-drafter refusal. Blueprint patch: §0.3 invariant 13; §7.1; §7.4; §11 G-ENG-15.

RT-04 — HIGH — Flash 57 GiB sensitivity is Design D's numbers, not B's; false §9 cross-reference

Where: §3.4 "Flash refusals/conditions"; §3.4 "the 57 GiB sensitivity is in §9". Evidence: 04_reviews/rebuttal_B.md line 154: "If the 49-vs-57 GiB census is 57 GiB, the 49 GiB host-superset plan is invalid; a 49 GiB host arena + 8 GiB disk tail would be a cold-disk research mode... If the 4.97 GiB remainder must be pinned, Flash host plan becomes 54.4244 GiB... If the table must be pinned, ~76.4 GiB." 04_reviews/rebuttal_D.md D-03 and 04_reviews/rebuttal_D_claims.json: "57 GiB sensitivity: with a 38 GiB arena, 4.898 GiB of experts go to disk and 15.773967 tok/s; with a 42.87 GiB arena the host plan is 50.441378 GiB (0.333257 GiB margin) and 16.433542 tok/s." The blueprint's 38/42.86/4.898/0.333/15.774/16.434 values are D's. The B plan's host arena is 49.0 GiB (not 38.0), and the §3.4 cross-reference "in §9" is false: §9 has no 57 GiB sensitivity row. Mechanism: Cross-design contamination. The wrong numbers could cause an operator to size a B Flash host arena at 38 or 42.86 GiB and believe a 0.333 GiB margin; for B's fixed charges those are not the plan. The B 57 GiB sensitivity is a 49.0 GiB arena + 8.0 GiB disk tail, refused as an interactive plan; the 4.97 GiB remainder pinned gives 54.4244 GiB and refusal; the table pinned gives ~76.4 GiB and refusal. Exact fix: Replace §3.4's refusal paragraph with B's numbers exactly as above; withdraw Design D's 38 GiB/42.86 GiB rows from this blueprint; correct the cross-reference to "this section" (or §12 C-08). Do not quote 15.774/16.434 or 38/42.86 as B results. Blueprint patch: §3.4; §10.1 "Flash table"/"R7 57 GiB" rows; §12 C-08; §11 G-HW-14.

RT-05 — HIGH — Two-card projections use the equal-share 9.1346 GB/s effective H2D; splits are unequal; B design's disclosure/rationale dropped

Where: §1.2 measured-host table; §4.3 two-card rows; §9.1/§9.3; §11 G-HW-06/G-ENG-04; §2.6 Mode P. Evidence: 01_research/R8_physics_simulator.py MI25_HOST.pcie_gbps_per_card = 9.134639882410584, pcie_effective_rule = "single-stream two-stage layer split, equal stage shares: harmonic mean of measured x8/x16 H2D rates; raw per-path rates are authoritative for a single stage"; 04_reviews/sim_B_rebuttal.py SCEN uses r8.MI25_HOST for all two-card families and timing_prec uses hw.pcie_bytes_per_card (no stage index, no per-stage rate). The published splits are Qwen4 19/21, Mistral 22/18, Flash 28/20, Edge0 26/22, DeepSeek 20/20, GLM 22/23. 03_designs/design_B_helios_native.md line 80: "Single-stream effective H2D | 9.1346399 GB/s = harmonic mean of x8/x16 equal shares | GATE assumption; raw path rates authoritative"; line 195: "the Flash and Mistral splits are cache-fraction-balanced, not equal-layer splits". Both disclosures were dropped from the blueprint. The B design's line 195 also says "the x8 GPU gets fewer layers only when that improves the measured balance" — inconsistent with its own Flash/Mistral splits, which put more layers on x8; the blueprint must state the actual cache-fraction rationale, not imply time balance. Mechanism: The two-card numbers are GPU-bound in the primary (Mistral GPU 57.3 ms vs PCIe 29.1 ms; Flash 57.3 vs 38.0), so the headline is not raised; but the PCIe diagnostics are not per-stage, the SDMA-off 6.0650 GB/s is also an equal-share harmonic mean, and the stage splits put more H2D work on the x8 card (Flash 28/20, Mistral 22/18, Edge0 26/22). Per-split effective rates are ≈8.67 (Flash), ≈8.85 (Mistral), ≈9.29 (Qwen4), ≈9.20 (GLM), ≈8.90 (Edge0), ≈9.13 (DeepSeek), versus the 9.1346 used. The blueprint's "per-path rates in every ledger and prefetch plan" (CE-02) is therefore not true for the two-card projections. At C≥2 paired-lane, stage 0 (x8) is expected to be the bottleneck; no claim may imply the split is time-balanced. Exact fix: (a) Add the §1.2 row "Single-stream two-stage effective H2D 9.134639882 GB/s = harmonic mean of x8/x16 equal stage shares; GATE assumption, not a measurement; raw per-path rates authoritative"; (b) label the SDMA-off 6.0650 GB/s as derived/GATE (5.70/6.48 measured); (c) state in §2.6/§4.3/§9.1 that the two-card projections use the equal-share effective rate; (d) state the splits are cache-fraction-balanced, not time-balanced; stage 0 (x8) carries more layers for Mistral/Flash/Edge0; C≥2 is expected to be stage-0-bound until P0-11/P0-12; (e) either re-run with per-stage rates or carry C-17 as a named limitation; (f) remove/qualify any "per-path rates in every ledger" wording for the projections. Blueprint patch: §0.3 invariant 14; §1.2 rows; §1.3 CE-02; §2.6 binding/split-balance paragraph; §4.3 equal-share caveat; §9.1/§9.3; §11 G-HW-06/G-ENG-04; §12 C-17.

RT-06 — CRITICAL — PQ2_0 34 B/128 is frozen despite unverified geometry

Where: §5.3 "Ternary PQ2_0/T2/PTQ1_0" row and "Q8_0 −128, MXFP4 e=255 and ternary choices are frozen" sentence; §5.8 test list; §11 G-K-15. Evidence: 01_research/R7_serving_multimodal_format.md lines 1401–1403: "PQ2_0 | (registry) | (not verified) | (not verified) ... Do not hard-code a 34 B block based on a search snippet"; R7 line 1859 lists PQ2_0 merge status/geometry as unresolved; 01_research/R1_ninfer_deconstruction.md line 55: "Ternary exists as native t2_g128_fp16 ... Bonsai 'PQ2_0' is converted to t2_g128_fp16"; gate G-K-15 fixes only "q=3 for PrismML PQ2_0; 10 for T2" and requires artifact pinning. The B review (04_reviews/review_B_gfx900-kernel.md line 105/337) accepted the design because it labelled PQ2_0/PTQ1_0 artifact-pinned and unverified in the fetched source; the blueprint removed that qualifier and froze 34 B/128. Mechanism: If the artifact is a true T2/PrismML PQ2_0 with different block geometry, a 34 B/128 kernel can misread the scale/code layout and produce wrong outputs; this is exactly the "wrong codec geometry" hazard. The gate allows q=3 illegal only for the pinned PrismML artifact; it does not authorize freezing an unverified 34 B block. Exact fix: Keep T2 (2-bit two's complement, code 0b10 illegal) and PTQ1_0 (28 B/128 base-3, verified) frozen. Mark PQ2_0 block geometry UNVERIFIED/artifact-pinned; do not implement 34 B/128 until the artifact/producer is pinned and the geometry is confirmed; q=3 illegal applies only to the pinned PrismML PQ2_0 artifact; add P0-08 artifact-geometry test. The B design's old "PQ2_0 34 B/128" text is provenance only, not a binding blueprint value. Blueprint patch: §5.3 row/frozen sentence; §5.8 test list; §11 G-K-15; §12 C-19.

RT-07 — MEDIUM — Disk-table row model: DeepSeek 48 rows charged as 16; 4 KiB is page granularity, not row size; Edge0 row charge undisclosed

Where: §3.4 Flash table paragraph; §3.5 DeepSeek; §3.7 Edge0; §9.1/§9.2 table basis; §10.1 rows. Evidence: 04_reviews/sim_B_rebuttal.py lines 391/503/563 compute random_rows = B * 16 * 4096 / nvme_rand_4k for every disk-table model; the table_row_model has rows_per_token: 16, row_bytes.flash = 1440/16 = 90, row_bytes.edge0 = 2576/16 = 161, row_bytes.deepseek_engram = 144. DeepSeek's table is 48 rows/token × 144 B (6,912 B/token); its scenario reports table_random_row_ms = 0.4096 at B=1, i.e. 16 rows, not 48. The correct charge is 48 × 4 KiB / 0.16 GB/s = 1.2288 ms/token. Flash row bytes are 90 B, Edge0 161 B, DeepSeek 144 B; 4 KiB is the measured random-I/O page granularity, not the row size. The Edge0 table random-row term (0.4096 ms/round at B=1) is included in its 19.88 tok/s projection but not stated in §3.7. Mechanism: DeepSeek's Engram table is undercharged by 0.8192 ms/token (3× fewer rows); recomputing from the same scenario gives conservative round 194.058 ms → ≈5.15 tok/s and upper 186.746 ms → ≈5.35 tok/s vs the published 5.17/5.38. DeepSeek is refused, so no admitted claim changes, but the evidence chain is wrong and the 5.17/5.38 research row is optimistic. The "16 rows × 4 KiB" wording can be misread as a 4 KiB row; the actual Flash row is 90 B and the 4 KiB is page amplification. Exact fix: Correct the B simulator/erratum: per-model rows (Flash 16, Edge0 16, DeepSeek 48); page-amplified random I/O = rows × 4 KiB / 0.16 GB/s; DeepSeek 1.2288 ms/token; regenerate rebuttal_B_claims.json and the DeepSeek research row (≈5.15/5.35) or label it optimistic. In the blueprint, state row bytes (Flash 90 B, Edge0 161 B, DeepSeek 144 B) and the 4 KiB page granularity; disclose Edge0 0.4096 ms/round; label the DeepSeek 5.17/5.38 as undercharged/optimistic until rerun; DeepSeek remains refused. Blueprint patch: §3.4, §3.5, §3.7, §9.1/§9.2 table basis, §10.1 rows, §11 G-HW-14, §12 C-18.

RT-08 — MEDIUM — DFlash2 K=4 uses the MTP ledger; CP-3 "stage-exact" unverified; phase classification inconsistent

Where: §3.2 DFlash2 geometry; §3.4 DFlash2 K=4 paragraph; §2.9 CP-3; §7.1 per-family notes; §8.3/§8.4 scopes; §9.2 row; §11 G-ENG-11/G-HW-21. Evidence: 04_reviews/sim_B_rebuttal.py SCEN["flash_262k_dflash2_k4"] = (FLASH_P2, r8.MI25_HOST, LED["flash"], 4, "dflash2", "flash") — it uses the MTP ledger (LED["flash"]), not a DFlash2-specific ledger. 04_reviews/review_B_gfx900-kernel.md line 279: the Flash K=4 row uses the MTP VRAM ledger (MTP block 2.61 + 0.5) rather than DFlash2 weight 0.339 + 0.039; it overcharges VRAM and is a sensitivity, not a claim. 04_reviews/rebuttal_B.md F2/N6: DFlash2 K=4 26.28/28.54 is a sensitivity; a DFlash2-specific ledger is P0-10. CP-3 claims "Makes DFlash2 K=4 cache/max-C stage-exact" with 16/24 MiB per-stage rings, but those rings are not in the numerical row. The blueprint lists DFlash2 as Phase 2 in §7.1/§8.3/CP-3 and Phase 3 in §8.4. The §3.4 parenthetical "Qwen4 DFlash2 acceptance method is UNVERIFIED" is attached to the Flash DFlash2 row; Qwen4 DFlash2 is the one not claimed. Mechanism: The K=4 row is conservative (MTP overcharge > DFlash2 weight + ring), so no over-admission; but "stage-exact" is false, the Qwen4/Flash phase classification is ambiguous, and the acceptance attribution is wrong. A reader could treat 26.28/28.54 as a ready claim or as Qwen4 data. Exact fix: Label the Flash 262K DFlash2 K=4 row as a MTP-ledger sensitivity, not a CP-3 stage-exact claim; either add DFlash2 weight/state and 16/24 MiB per-stage rings to the ledger and re-run, or keep the row as sensitivity and mark CP-3 integration P0-10. Reconcile phases: DFlash2 controller is Phase 2; Flash 262K DFlash2 and Qwen4 DFlash2 qualified claims are Phase 3/P0-10; Qwen4 DFlash2 is not claimed. Correct the acceptance parenthetical: Flash DFlash2 acceptance is a non-target input and unverified on MI25; Qwen4 DFlash2 acceptance is separately unverified. Blueprint patch: §3.4; §7.1; §8.3; §8.4; §9.2; §10.1; §11 G-ENG-11; §12 C-20.

RT-09 — MEDIUM — Generic fp16 KV phase conflict (table Phase 2 vs scoping/§8.3 Phase 3)

Where: §7.2 table row 11; §7.2 scoping paragraph; §8.3 Phase-2 KV subset; §8.4 Phase-3 scope. Evidence: Blueprint row 11 said fp16 Phase 2; the same section's scoping says "Phase 1 implements only bf16/int8; Phase 2 adds the other eight; Phase 3 adds fp16, mxfp8, sk4v4, sk4v2, sk2v2"; §8.3 Phase-2 subset lists int8/fp8/rk*/nvfp4/k8v4/bf16p (no fp16); §8.4 Phase-3 includes the 15-format roster. Gate G-K-10 requires all 15 names and a phase/refusal classification. Mechanism: A feature listed in two phases is not a valid classification; an implementer could ship fp16 in Phase 2 while the Phase-2 scope/§8.3 excludes it. Mistral's fp16/bf16 aliases are a separate family-codec profile (BF16 rows), not the generic fp16 KV row. Exact fix: Classify generic fp16 KV as Phase 3 (consistent with the scoping and §8.3); keep Mistral's family fp16/bf16 aliases as BF16-row family profiles. Update the table row and the G-K-10 provision; no Phase-2 fp16 KV claim. Blueprint patch: §7.2 row 11; §11 G-K-10.

RT-10 — MEDIUM — Zero-idle VRAM / Avalon pillar gap not disclosed

Where: §3.2 Qwen4 Phase-2; §1.1/§7.8/§12 (no disclosure before patch). Evidence: 04_reviews/rebuttal_B_claims.json caveats: "Qwen4 Phase-2 C=1 leaves ~7.7 GiB VRAM slack (stage 0/1 ~4.89/2.82 GiB) after workspace; zero-idle VRAM and prefill arena lending are only partially met." Blueprint §3.2: cache available 12.630703125/11.378671875, GPU cache used 7.7425/8.5575 → idle 4.888203125 + 2.821171875 = 7.709375 GiB. GLM idle 0.360052/0.325246 = 0.685298 GiB. The constitution (00_constitution/spec.md §4A) requires "Zero-Idle VRAM Dynamic Cache ... consuming all spare HBM2". Mechanism: The primary Phase-2 claim does not consume all spare HBM; the Avalon pillar is only partially met. The blueprint's tables show cache available vs used but do not label the idle bytes or the resulting mission gap; the B claims caveat did. Without disclosure the blueprint can be read as satisfying the pillar. Exact fix: Add an explicit disclosure to §3.2 (and §7.8/§12): list the idle bytes per family; state no zero-idle-VRAM claim for primary Phase-1/2 configs; the idle bytes are a Phase-2 controlled-lending/vision reserve only after P0-11/P0-15, or an explicit unmet-pillar gap; do not claim full Avalon utilization. No winner change is needed. Blueprint patch: §0.3 invariant 16; §3.2 idle disclosure; §12 C-21.

RT-11 — MEDIUM — Fallback mode h_* buffers and host totals not in the family host ledger

Where: §2.4 fallback path; §6.1/§10.1; §3 host tables (no fallback rows). Evidence: 04_reviews/rebuttal_B.md N5 and 04_reviews/rebuttal_B_claims.json: fallback h_* buffers ~0.146 GiB Qwen4 (2×74.6 MiB), 0.20 GiB Mistral, 0.182 GiB Flash (2×93.1 MiB), plus page tables; fallback host totals 28.04/46.75/49.64 GiB; production inverted mailbox 8 MiB. Gate G-HW-13 requires the host plan to include h_* mapped buffers. The blueprint's §10.1 mentions the sizes but the host tables and host totals use only the 8 MiB production mailbox; the fallback totals are not shown. Mechanism: If an operator/bring-up uses the fallback path, the host plan is missing 0.146–0.182 GiB plus page tables; the primary tables would understate the host total. All fit today, but the ledger must name the mode and include it, especially at Flash's 2.32 GiB headroom. Exact fix: Add a named fallback-mode ledger row to each affected family (Qwen4/Mistral/Flash) with h_* sizes, page-table delta and host total (28.04/46.75/49.64 GiB); state the production 8 MiB mailbox and fallback 0.146/0.20/0.182 GiB are distinct; startup refusal if the fallback mode exceeds the cap. The fallback remains bring-up-only, not the production path. Blueprint patch: §2.4; §3.8 fallback host row; §10.1 fallback row; §12 C-22; §11 G-HW-13.

RT-12 — MEDIUM — Phase-1 one-card placement on x8 and stage-split time balance

Where: §3.2/§4.2/§8.2 (Phase 1 GPU0 x8); §2.6/§4.3 (stage splits). Evidence: 03_designs/design_B_helios_native.md line 498: "Configuration: GPU0 (x8)"; line 195: "The x8 GPU gets fewer layers only when that improves the measured balance; the cache-fraction and copy-burden tradeoff is explicit (the Flash and Mistral splits are cache-fraction-balanced, not equal-layer splits)." The x8 card is 6.90/7.08 GB/s H2D/D2H; the x16 card 13.51/14.13. The Phase-1 projection 67.62 is x8-derived. Splits: Flash 28/20, Mistral 22/18, Edge0 26/22 put more layers on x8. The blueprint says the splits are "not measured optima" but does not state the cache-fraction rationale or that x8 is expected to bottleneck C≥2 paired-lane. Mechanism: For C=1 the stages are sequential and the split does not change total work; for C≥2 the x8 stage carries more work and will likely bound the paired-lane pipeline. The one-card Gate A slice uses the slower card without a stated reason; the x16 card is idle. The choice is conservative but not the throughput-optimal placement and is not justified as a "worst-path burn-in." Exact fix: Either (a) move the Phase-1 one-card slice to GPU1 (x16) and recompute its projection, or (b) keep GPU0 x8 and label it a deliberate worst-path burn-in, publish the x16 alternate placement before Gate A, and state that the 67.62 projection is the x8 lower bound. For the splits, state they are cache-fraction-balanced, not time-balanced; stage 0 (x8) carries more layers for Mistral/Flash/Edge0; C≥2 is expected to be stage-0-bound; add a stage-time balance metric to P0-11/P0-12; do not imply x8/x16 time balance. Blueprint patch: §2.6 binding/split-balance paragraph; §4.3 caveat; §8.2 Phase-1 scope; §12 C-17.

RT-13 — LOW/MEDIUM — GPU0/GPU1 BDF binding not explicit

Where: §1.2; §2.6; §6.1. Evidence: 03_designs/design_B_helios_native.md line 26: "GPU0 0000:06:00.0 is behind an x8 path ... GPU1 0000:09:00.0 is x16"; host sysfs: 0000:06:00.0 behind 0000:00:02.2 (x8), 0000:09:00.0 behind 0000:00:03.0 (x16), both node 0. The blueprint's §1.2 listed the BDFs and paths but did not explicitly pair them; §2.6 said "stage 0 on GPU0 (x8)" and §6.1 says discover BDF/path width. If "GPU0" is read as a HIP ordinal, an enumeration-order change could swap the x8/x16 stages. Mechanism: Stage binding by ordinal is not physically stable; the Plan must bind the x8 BDF to stage 0 and the x16 BDF to stage 1 by sysfs path width. Exact fix: Add explicit mapping "GPU0 = 0000:06:00.0 behind 0000:00:02.2 (x8); GPU1 = 0000:09:00.0 behind 0000:00:03.0 (x16)" to §1.2; require startup binding by BDF/sysfs path width, never HIP ordinal; refuse if the discovered mapping differs from the expected x8/x16 roles or if either GPU is on a non-node-0 NUMA node. Blueprint patch: §1.2 BDF row; §2.6 binding paragraph; §6.1 discovery text.

RT-14 — MEDIUM — R8 calibration residual not explicitly recorded

Where: §9.3/§9.4; §11 G-ENG-12. Evidence: 01_research/R8_sim_results.json calibration.avalon_rx7900xt_cross_check: model-card row, no-MTP predicted 62.223 vs measured 62.4 (−0.28%), MTP-2 predicted 43.57819 vs measured 91.0 (−52.11%); README row MTP-2 predicted 46.842949 vs measured 98.4 (−52.4%). R8 text: "The model is NOT calibrated to reproduce the Avalon MTP number." The blueprint only says the 5.5 ms target-pass overhead is a cross-architecture calibration input; it does not state the failed absolute MTP fit or that no absolute MTP row is calibrated. Mechanism: The MTP-inclusive headline rows (67.62/81.98/31.96/29.68) depend on uncalibrated MTP acceptance and target-pass overhead; a reader could treat the 5.5 ms sensitivity as calibration evidence rather than a residual tuning input. The draft's own campaign log flags this residual. Exact fix: Add to §9.3 (and G-ENG-12) the exact residual: 43.58 vs 91.0 tok/s (−52.11%) for MTP-2; no-MTP within 0.28%; the 5.5 ms target-pass overhead is a residual input, not calibration; no absolute MTP/DFlash2 row is calibrated; P0-10 replaces acceptance/overhead inputs. Blueprint patch: §9.3; §11 G-ENG-12; §12 C-23.

RT-15 — LOW — Round-time component tables omit draft time and round overhead

Where: §4.2/§4.3 projection tables. Evidence: 04_reviews/sim_B_rebuttal.py scenarios: Qwen4 P1 draft_ms=1.494614, round_ms=32.890411, verify_ms=25.795296, target_overhead=5.5, table_misc=0.000501; Qwen4 P2 draft_ms=3.343343, round 27.127247, verify 18.183526; Mistral draft_ms=5.088543, round 69.146083, verify 58.455522; Flash draft_ms=4.319472, round 69.817412, verify 58.666202. The round times include a ~0.100 ms round overhead. The printed tables list GPU, CPU, PCIe, DDR, table, sync, target but not draft/overhead. Mechanism: The round time cannot be reconstructed from the table; the MTP draft cost (which is central to speculative decoding and miss-storm economics) is hidden. The "component maxima are not additive" note does not replace the missing sequential rows. Exact fix: Add "Draft ms" and "Round overhead ms" rows (or a reconstruction note) to the Qwen4 P1 and Phase-2 tables: Qwen4 P1 1.495 + 0.100; Qwen4 P2 3.343 + 0.101; Mistral 5.089 + 0.101; Flash 4.319 + 0.101; verify = GPU + sync; round = verify + draft + table + target + overhead. No tps change. Blueprint patch: §4.2/§4.3 notes.

RT-16 — LOW — Conditional MTP labels and DFlash2 sensitivity label missing in §9.2

Where: §9.2 table. Evidence: §3.3 says Mistral MTP-2 conditional on P0-09; §4.2 says Qwen4 MTP is Phase 1.5; §3.4 says DFlash2 K=4 is a sensitivity; the §9.2 table's primary/upper rows did not carry those labels. The B claims mistral status: "MTP conditional on P0-09"; qwen4_p1 Phase 1.5; flash DFlash2 K=4 sensitivity. Mechanism: A reader of the headline table could treat the MTP-inclusive rows as unconditional. This is a claim-labeling issue, not a numeric error. Exact fix: Add conditional labels: Mistral 31.96 conditional on P0-09 (plain 26.96); Qwen4 Phase 1 67.62 includes Phase-1.5 MTP K=2 (no separate no-draft figure; not a Gate A result); Flash 29.68 / Qwen4 Phase 2 81.98 MTP K=2 with P0-10 non-target inputs; Flash DFlash2 K=4 is a sensitivity; DeepSeek rows are refused/optimistic. Blueprint patch: §9.2 footnotes.

RT-17 — LOW — ReplaySSM test command does not cover m=0..A+1

Where: §8.5 command ./build/h9_test --gdn --replayssm --m 0..K --state-fp32. Evidence: Gate G-K-17 and blueprint §5.5/§5.8/P0-09 require bitwise ReplaySSM for every accepted length m=0..A+1; the command only covers 0..K. With A=K drafts kept, A+1 is one longer than the command's range. Mechanism: The validation harness would skip the maximum accepted length, which is the case most likely to expose a ReplaySSM/convolution rollback bug. Exact fix: Use --m 0..K+1 (A=K) or the named --accept 0..A+1; state the harness covers every accepted length plus the reject boundary. Blueprint patch: §8.5 command.

Verified non-defects / regressions checked (not new defects)

124.5/117/3.2: No current claim uses 124.5 GiB, 117 GiB, or 3.2 GB/s NVMe. The only 124.5 occurrence is the R8 legacy comment (01_research/R8_physics_simulator.py line 176), already recorded in CAMPAIGN_LOG.md; active constants/self-checks use 118.1012433/114.1012433 and 1.66/1.47/0.16. It is a cosmetic residue, not a new defect; 01_research/ was not edited.
No forbidden gfx900 opcodes: No v_dot2_f32_f16, v_dot4_i32_i8, v_fma_mix_f32, v_fmac_f32, v_pk_fmac_f16, v_xnor_b32, MFMA/WMMA/MMA, native BF16/FP8/E2M1, v_pk_fma_f16 FP32-accumulate, or v_cvt_pk_f16_f32 requirement; allowed list matches R3 (v_pk_fma_f16, v_mad_mix_f32, etc.).
Wave64/LDS/ballot: uint64_t ballots/activemask/reductions, no 32-bit ballot, 64 KiB LDS, 32 banks, 512 B allocation, 25.5 KiB rk8v4 K tile, Q in FP16 or 32-token tile, LGKM waits, no 128 B per-lane stride, VGPR occupancy cliffs present. No new bug found.
GDN CPU share: QSA/attention MoE only at 0.75; GDN/linear MoE 0 until P0-07/P0-09; Mistral linear layers 0; full-share 44.73/47.41 conditional. The Wave-4.5 hazard is not reintroduced.
IVFP/Codec basics: Q4_0 j/j+16, IQ4_NL 18 B/32/128-value PLE = four blocks, IQ3_S odd 1..15, Q8_0 −128, MXFP4 e=0/1/254/255, Mistral E4M3 power-of-two per 128, Qwen3.8-27B 16 full-attention layers. PQ2_0 is the only confirmed codec geometry defect (RT-06).
SMU −22/D-state: Treated as init/resume/firmware until preceding IP block says otherwise; runpm=0, mode1/KFD fixes, known firmware, watchdog, no retry, cold boot, quarantine ledger. No new trigger found.
Graphs/loaned memory: Graphs off Phase 1/2; Phase-3 graph only exact-shape/fixed-address/K-23 soak; no graph over loaned/remapped/dynamic memory; no graph-owned loanable memory. No regression.
Runtime pinning/pageable DMA: All host pools/registration at startup; no request-path hipHostMalloc/hipHostRegister/mlock/mmap/hipMalloc/hipFree/stream/event/io_uring growth; no large pageable H2D; no 64 KiB gfx906 threshold. No regression.
P2PDMA/mirror: No stock AMD provider; NVMe→pinned node-0 host→GPU; no mirror; no BIOS/ReBAR. No regression.
Production/soak: No production certification; ≥1 h dual-GPU+dual-CPU soak, fault injection, supervisor, runbook required. No regression.
64-request/block drafter: Block drafters C≤8; 64-active + block-drafter refused; no 64 full-context; no 64 active with block; no MTP all 64. The only regression is RT-03's mixed-mode wording.
R8 self-checks: Not treated as validation; no R8 main 122.33/64.27/78.47; no Edge0 h=0.85; no aggregate/tensor-split; no self-check pass as SLO. The R8 calibration residual is RT-14.
Vote/winner: No winner re-adjudication; B remains the conditional winner. No new automatic veto trigger (00_constitution/hard_gates.json not edited).
Round-2 next pass (concrete)

Re-run 04_reviews/sim_B_rebuttal.py (in a temp copy; do not overwrite 04_reviews/sim_B_rebuttal.json in this round) with (a) per-stage x8/x16 PCIe rates, (b) 48-row DeepSeek Engram, (c) a DFlash2-specific ledger/CP-3 rings, and (d) the 8-lane parking cap; compare against the corrected numbers in this blueprint.
Verify all 78 gate rows, especially G-HW-14, G-HW-16, G-K-15, G-ENG-04, G-ENG-12, G-ENG-14, G-ENG-15, after the RT-01..RT-17 patches; look for stale "Phase 2 fp16", "8–9 lanes", "drafts at most 8", "38 GiB arena", or "per-path" wording elsewhere.
Sweep the blueprint for other cross-design numbers (A/C/D) accidentally imported into B; the RT-04 57 GiB values were one; the 38/42.86 rows are now marked withdrawn.
Check the Phase-1 x16 alternate placement and whether the 67.62 x8 projection should be labelled lower bound; verify the stage-time balance metric is in P0-11/P0-12.
Check the MTP target-column cap for every family/width (Qwen4 6, Mistral 3, Flash 15, Edge0 3, DFlash2 7) and the Flash 9–32 one-token path; confirm C=32 gives 64 columns and C=33 is plain.
Check the R8 legacy 124.5 comment and all other 124.5/117/3.2 occurrences; ensure no current claim uses them.
Re-check the zero-idle idle bytes per family and whether any Phase-2 lending/vision reserve is actually included in a claim; do not let the disclosure become an implicit claim.
Re-check the PQ2_0 artifact status; if the artifact is pinned in P0-08, update RT-06 from unverified to a verified geometry (with the exact producer/sha).
Re-check the DFlash2 phase classification across §7.1/§8.3/§8.4/CP-3/§9.2 and the Flash/Qwen4 acceptance parentheticals; ensure no Qwen4 DFlash2 claim.
Re-check the fallback host totals (28.04/46.75/49.64 GiB) against the corrected per-lane/parking formulas and the 8 MiB production mailbox; add page-table deltas.
Do not modify 00_constitution/, 01_research/, 02_constraints/, 03_designs/, 04_reviews/, or 05_decision/; do not re-adjudicate the Wave-5 winner.
Round-1 conclusion

Round 1 returns continue, not complete. Four critical defects were confirmed and patched in the blueprint text: RT-01 (parking headroom, 9-lane Qwen4 over-admission), RT-02 (per-lane/parking formulas that would over-admit lanes), RT-03 (the 64-request/MTP mixed-mode contradiction), and RT-06 (frozen PQ2_0 geometry). High-severity defects RT-04 (Design D 57 GiB numbers) and RT-05 (equal-share 9.1346 GB/s used for unequal two-card splits) were also confirmed and patched. The read-only evidence/model still carries corrections that require named reruns (DeepSeek 48-row Engram, DFlash2-specific ledger, per-stage PCIe rates, R8 calibration); these are not resolved by editing the blueprint and must be verified in round 2/3. Round 3 may return complete only if zero critical defects remain after the round-2 checks and the critical claims no longer depend on an unresolved evidence rerun.

Round-1 verification actions performed

Re-read the constitution, agents contract, campaign log, hard gates, R8 and blueprint; parsed 05_decision/scorecard.json (B 4.9625, C 4.4000, A 4.3625, D 4.2188; raw B 4.8250), 04_reviews/rebuttal_B_claims.json, sim_B_rebuttal.json, and 03_designs/design_B_helios_native.md.
Rechecked host topology: both GPUs numa_node 0; 0000:06:00.0 behind 0000:00:02.2 x8, 0000:09:00.0 behind 0000:00:03.0 x16; GPU endpoints report x16; RAM 121.49967575 GiB; node-0 62.5113945 GiB; TTM 15,925,205 pages; node-0 workers CPUs 0–11 (siblings 24–35); NVMe one CT1000P1SSD8.
Rechecked the arithmetic of the six-family per-card/host ledgers and the headline projections; checked the headline values against rebuttal_B_claims.json/sim_B_rebuttal.json; found the formula/row/parking defects above.
Confirmed 04_reviews/rebuttal_B_claims.json still records Mistral text-only parking lane 2.875/headroom 5.2259 (the blueprint contradicted it) and Qwen4 Phase-2 headroom 23.8823/lane 2.7344 (8 lanes, not 9).
Confirmed the 57 GiB numbers in §3.4 originate in 04_reviews/rebuttal_D.md D-03; B's own statement is the 49 GiB arena + 8 GiB disk tail.
Confirmed the B simulator's 16-row charge for DeepSeek and its 16 rows vs 48 rows in the table model; recomputed the DeepSeek tps.
Confirmed the B design's line 80/195 disclosures (9.1346 equal-share; cache-fraction splits) were missing from the blueprint.
Confirmed the B simulator's SCEN DFlash2 uses LED["flash"] and R8's calibration −52.11% residual.
No file outside the two permitted blueprint files was modified.
Provenance

A pre-patch copy was used only for local diff and has been removed; it was not part of the deliverable. Only the two permitted blueprint files in the workspace remain changed.
04_reviews/sim_B_rebuttal.py was not executed in this round because it writes 04_reviews/sim_B_rebuttal.json (read-only by campaign rule); all citations are from source inspection and existing JSON.
The authoritative source files remain unchanged; where the blueprint and the sources conflict, the blueprint now carries the correction and points to the named evidence.
Round 2 of 3 - fresh-agent red-team pass

Round: 2 of 3. This section is appended; the round-1 records above are preserved unchanged. Scope of this round: the same binding inputs, plus a read-only audit of the B rebuttal/design feature matrix and a temporary-copy rerun of 04_reviews/sim_B_rebuttal.py with the round-2 sensitivities. No file under 00_constitution/, 01_research/, 02_constraints/, 03_designs/, 04_reviews/, or 05_decision/ was modified; no Wave-5 winner was re-adjudicated. Files changed in this round: 06_blueprint/MASTER_ARCHITECTURE_SPEC.md and this file only. Rerun method: All wrapper reruns were performed on a byte-identical temporary copy of 04_reviews/sim_B_rebuttal.py (and the R8/B source files) outside the workspace. The workspace 04_reviews/sim_B_rebuttal.py and 04_reviews/sim_B_rebuttal.json were not executed or overwritten. These are model reruns, not measurements; the authoritative B claims remain 04_reviews/rebuttal_B_claims.json.

Round-2 summary

ID	Severity	Area	Finding (one line)	Blueprint status
RT-18	HIGH	Two-card x8/x16	Per-stage x8/x16 rates lower Mistral/Flash/Edge0 primaries to 31.24/28.68/19.70; the round-1 "headline is not raised" was incomplete; the stage-0 imbalance is quantified; CE-02 still claimed per-path rates in the capacity/TTM ledgers	PATCHED
RT-19	MEDIUM	Phase-1 placement	x16 one-card alternate is 82.67/110.29 vs 67.62/84.82 on x8; 67.62 was not labelled the x8 lower bound	PATCHED
RT-20	MEDIUM	Residual round-1 fixes	CP-3 still "Phase 2 only"/"stage-exact"; PQ2_0 still had a 2 KiB half4 LUT; the "general 8-request cap" contradicted the Flash 9-32 one-token exception; the old-premise table still said "MTP drafts <=8"	PATCHED
RT-21	HIGH	Feature parity	B-rebuttal/design rows were missing: decode-paced/chunked prefill, dual-GPU streamed KV, DFlash, n-gram lookup/copy, quantized embeddings/LM head, UD-* mix, LoRA/Loop adapters; G-ENG-21 "every feature classified" was false	PATCHED
RT-22	MEDIUM	Device-only mode	Device-only Qwen4 variants have no host arena but the blueprint kept S_gpu <= S_host and did not scope them to the Phase-2 full-fit configuration; a Phase-1 32K device-only selection would put 88/256 experts on disk with no host refill	PATCHED
RT-23	MEDIUM	Staging ledger	The B-rebuttal staging/host-other derivation and generic-staging sensitivity (Flash 51.6064 GiB, 0.168 GiB headroom) were dropped from the blueprint	PATCHED
RT-24	MEDIUM	R8 honesty	R8 includes KV/index/state bytes but not attention QK/PV or indexer FLOPs; the blueprint did not disclose that the rows are byte/HBM decode projections, not prefill/compute-bound claims	PATCHED
RT-25	LOW	Flash refusal arithmetic	The 4.97 GiB pinned remainder total is 54.4341 GiB including the page-table delta; the blueprint used 54.4244 GiB	PATCHED
RT-26	MEDIUM	DFlash2 parking/state	The parking snapshot uses mtp_kv only; a DFlash2 request's 40 MiB state/ring is not in the parked snapshot, and the MTP/DFlash2 terms could be double-charged	PATCHED
RT-27	LOW	Stage-boundary wording	The blueprint said the stage boundary is a barrier "per layer/chunk"; it crosses once per verification token and once per prefill chunk	PATCHED
RT-18 - HIGH - Per-stage x8/x16 rate rerun lowers the two-card primary rows; stage 0 imbalance is quantified

Where: Section 1.3 CE-02; Section 4.3 "Equal-share and reconstruction caveats"; Section 9.1 scenario definition; Section 9.3 Qwen4/interpretation; Section 12 C-17; Section 11 G-HW-06/G-ENG-04; Section 0.3 invariant 14.

Evidence: The B wrapper (04_reviews/sim_B_rebuttal.py) uses r8.MI25_HOST for every two-card scenario; MI25_HOST.pcie_gbps_per_card = 9.134639882410584 is the harmonic mean of the x8/x16 H2D rates for equal stage shares. r8.layer_resources/timing_prec take one hw.pcie_bytes_per_card; there is no stage index. The published splits are unequal (Mistral 22/18, Flash 28/20, Edge0 26/22), and stage 0 is the x8 card. A round-2 rerun with stage 0 at 6.90 GB/s and stage 1 at 13.51 GB/s (same published splits, HBM 0.75, 5.5 ms target-pass, QSA-only CPU share) gives:

Scenario	B equal-share primary	Round-2 per-stage primary	B round ms	Round-2 round ms
Qwen4 Phase 2 196K	81.98	81.98	27.127	27.127
Mistral 262K	31.96	31.24	69.146	70.754
Flash 262K	29.68	28.68	69.817	72.258
Edge0 1M	19.88	19.70	50.293	50.755
Stage verify times change from [32.71, 25.75] to [38.17, 21.90] ms (Mistral), [34.67, 24.00] to [41.98, 19.12] (Flash), and [23.93, 20.35] to [27.54, 17.21] (Edge0). Qwen4 Phase 2 is h_gpu=1.0 and is unchanged. DeepSeek with the round-1 48-row correction is 5.153 tok/s under both rate assumptions (B claims 5.17 before that correction); GLM moves 0.545 to 0.546. The per-stage rerun is not a per-path claim and is not in rebuttal_B_claims.json. CE-02 still said "Per-path rates in the capacity/TTM ledgers and prefetch plan"; the capacity/TTM ledgers are byte-based and do not use PCIe rates, so that wording was false. Only the prefetch/transfer plan uses per-path rates.

Mechanism: The x8 stage carries more layers and more miss bytes in the Mistral/Flash/Edge0 splits. Using 9.1346 GB/s for both cards understates the x8 miss-transfer time. The round-1 errata correctly said the equal-share assumption does not raise the headline; it did not say it can lower it. The primary rows are optimistic for the x8-heavy families, and the "at C=1 the split does not change total work" framing is true of work but not of time: the C=1 sum rises because the x8 stage carries more miss traffic. No capacity or admission number changes; the claim is a disclosure/correctness issue.

Exact fix: Correct CE-02 to say the capacity/TTM ledgers are byte-based and rate-independent, the prefetch/transfer plan uses per-path rates, and the two-card timing projections use the equal-share rate; add Section 9.5 with the model-rerun table; state in Sections 4.3, 9.1 and 9.3 that the equal-share rows are GATE-basis and the per-stage rerun lowers the x8-heavy families; keep the authoritative B claims as the primary basis unless P0-11/P0-12 measure and adopt per-stage rates; require P0-11/P0-12 to publish per-stage H2D/D2H rates, t0/t1, and a time-balanced split; update C-17 and G-HW-06/G-ENG-04. No per-path claim until measured. The per-stage numbers in Section 9.5 are explicitly model reruns, not measurements.

Blueprint patch: Section 0.3 invariant 14; Section 1.2 row; Section 1.3 CE-02; Section 2.6 binding/split balance; Section 4.3; Section 8.1 P0-11/P0-12; Section 9.1; Section 9.2 footnote; Section 9.3 (+ per-stage sensitivity row); new Section 9.5; Section 12 C-17; Section 11 G-HW-06/G-ENG-04.

RT-19 - MEDIUM - Phase-1 x16 one-card alternate was not published; 67.62 is the x8 lower bound

Where: Section 3.2 Qwen4 Phase-1 paragraph; Section 8.2 Phase-1 scope; Section 9.2 footnote; Section 9.3 Qwen4 paragraph; Section 12.1; new Section 9.5.

Evidence: The B design put the Phase-1 slice on GPU0 (0000:06:00.0, x8) and called the x16 card the better alternate; the blueprint required the x16 variant to be measured before Gate A but published only the x8 projection. A temporary-copy rerun of the same Qwen4 Phase-1 32K scenario on GPU1 (x16) gives 82.67 tok/s primary (round 26.903 ms) and 110.29 upper (round 20.165 ms), versus 67.62/84.82 on x8. The x8 SDMA-off rerun is 62.50 tok/s; x16 SDMA-off is 65.96. These are model reruns, not Gate A results.

Mechanism: The x8 card is the slower path; the primary 67.62 is a worst-path burn-in lower bound, not the throughput-optimal placement. A reader could treat 67.62 as the best Phase-1 result and understate the x8/x16 asymmetry. The difference is large (~22% primary) because Qwen4 Phase 1 has host misses and is PCIe-sensitive.

Exact fix: Publish the x16 one-card projection in the Phase-1 paragraphs and Section 9.5; label 67.62/84.82 as the x8 lower bound; keep the x8 placement as the deliberate worst-path burn-in; require the x16 measurement before Gate A (P0-11/P0-X1); state that neither is a Gate A result or SLO.

Blueprint patch: Section 3.2; Section 8.2; Section 9.3; Section 9.5; Section 12.1.

RT-20 - MEDIUM - Round-1 fixes were incomplete in four places (CP-3, PQ2_0, 8-request cap, old-premise table)

Where: Section 2.9 CP-3 row; Section 2.3 DFlash2RingPlan row; Section 5.2 LDS bullet; Section 7.1 hard configuration gates; Section 10.2 old-premise table.

Evidence:

RT-08 concluded "Makes DFlash2 K=4 cache/max-C stage-exact" is false (the K=4 row uses the MTP ledger; the CP-3 rings are not in it) and the DFlash2 controller is Phase 2 while qualified claims are Phase 3/P0-10. The round-1 patch updated Sections 3.4/7.1/8.3/8.4/9.2 but left the CP-3 row saying "Qwen4/Flash DFlash2 Phase 2 only" and "Makes DFlash2 K=4 cache/max-C stage-exact"; the Section 2.3 row still said "Only Qwen4/Flash DFlash2".
RT-06 says PQ2_0 block geometry is unverified and no PQ2_0 kernel until the artifact/producer is pinned, but Section 5.2 still said "PQ2_0 uses 2 KiB half4".
RT-03 says MTP auto-plains above 8 with a Flash-Next one-token exception for 9-32, but Section 7.1 ended the gate sentence with "the general 8-request drafting cap still applies", which reintroduces the old global cap; Section 10.2 still said "MTP drafts <=8".
The B design's DFlash row is Phase 2 with width 1..15; the blueprint's DFlash width list omitted it (covered in RT-21).
Mechanism: These are direct contradictions inside the binding text. The CP-3 row could be read as a stage-exact DFlash2 claim; the PQ2_0 LUT size is a codec geometry claim without a pinned artifact; the "general cap" could reject the Flash 9-32 exception; the old-premise table still carries the old rule.

Exact fix: Update CP-3 to "controller Phase 2; qualified claims Phase 3/P0-10; the K=4 row is an MTP-ledger sensitivity, not stage-exact until the DFlash2-specific ledger/rings are in the row"; update the Section 2.3 row; remove the PQ2_0 LUT line and say no PQ2_0 LUT/kernel before pinning; replace "general 8-request cap still applies" with "the 8-request cap is on multi-token MTP; the Flash one-token 9-32 path is the sole exception" and state the K_effective formula applies for C<=8; update the Section 10.2 row to "MTP auto-plains >8 (Flash one-token 9-32)".

Blueprint patch: Section 2.3; Section 2.9; Section 5.2; Section 7.1; Section 10.2; Section 11 G-K-15/G-ENG-11/G-ENG-15.

RT-21 - HIGH - Feature parity rows dropped after the B rebuttal and design; G-ENG-21 "every feature classified" was false

Where: Section 7.1 per-family notes/widths; Section 7.8 phase classification and refused list; Section 8.3/8.4 scopes; Section 11 G-ENG-11/G-ENG-16/G-ENG-21/G-ENG-18; new Section 7.9; Section 12.2.

Evidence: The B rebuttal N2 (CONCEDE) says "Feature matrix rows added: concurrent decode-paced/chunked prefill (Phase 2, P0-11) and dual-GPU streamed KV (Phase 3, explicit refusal at target contexts until P0-09/P0-11). The G-ENG-21 'every spec feature classified' claim is corrected." The B rebuttal's G-ENG-21 after-update says the same and G-ENG-16 says "Dual-GPU streamed KV row added Phase 3". The blueprint did not carry either row; it mentioned "chunked prefill" only in P0-11/C-11 and had no dual-GPU streamed-KV row. The B design feature matrix also has: DFlash Phase 2 (Qwen4/Flash; 1..15; own ring), n-gram context lookup Phase 2 (1..63 single / <=15 multi), n-gram copy proposals Phase 2/3 (minimum match 12), quantized embeddings/LM head (--embedding-q4/q6, --lm-head-q4/q6) Phase 2, LoRA/Loop adapters Phase 3/refused, and the UD-* mix as an artifact mix. The blueprint's DFlash appeared only in the drafter list with no phase/width; n-gram only as "optional CPU n-gram lookup/copy" with no phase/width; the quantized-embedding row, LoRA row and UD-* naming were absent. The constitution's B.2 requires DFlash/DFlash2 and n-gram; B.3 requires quantized embeddings/LM head and lists UD-*; G-ENG-21 requires every feature classified. The blueprint's G-ENG-21 row said "Compliant" and Section 7.8 said "every constitution feature ... is listed"; both were false.

Mechanism: A dropped feature row is a parity/classification defect. The missing DFlash width can cause a family plugin to use the wrong block-drafter width; the missing n-gram width/limits can violate the 64-column cap; the missing quantized-embedding/LoRA rows drop NInfer features; the missing chunked-prefill and streamed-KV rows drop the two features the B rebuttal added after the Wave-4.5 review. No capacity over-admission is caused by the DFlash width if the startup total-column check is enforced, but the gate/feature claims are wrong.

Exact fix: Add Section 7.9 with the rows (DFlash, DSpine width, n-gram lookup, n-gram copy, concurrent decode-paced/chunked prefill, dual-GPU streamed KV, quantized embeddings/LM head, LoRA/Loop adapters, UD-* mixes) and their phases/limits; add DFlash to Section 7.1 widths/per-family notes; add the block-drafter total-column rule C x (K+1) <= 64 and the n-gram widths; add the rows to Section 8.3/8.4 scopes and Section 12.2; update Section 7.8, G-ENG-11, G-ENG-16, G-ENG-21, G-ENG-18, G-X-04; add /lora-adapters to the llama.cpp surface with no-adapter claim. No new measurement is claimed; DFlash/n-gram/quantized embeddings/LoRA are Phase 2/3 capabilities, not primary claims.

Blueprint patch: Section 7.1; Section 7.2; Section 7.5; Section 7.8; new Section 7.9; Section 8.3/8.4; Section 12.2; Section 11 G-ENG-11/G-ENG-16/G-ENG-18/G-ENG-21/G-X-04; Section 10.6.

RT-22 - MEDIUM - Device-only Qwen4 variants violate S_gpu <= S_host and were not scoped to the full-fit Phase-2 configuration

Where: Section 2.1 structural choice 3; Section 2.3 TierMap; Section 2.5 tier semantics; Section 3.2 PLE variants; Section 2.8 startup admission; Section 6.5 refusal conditions; Section 11 G-HW-13/G-HW-16/G-ENG-13.

Evidence: Section 3.2 says device-only variants "drop the host expert arena" and "no host expert arena; loses host refill"; Section 2.5 says S_gpu <= S_host and S_disk = E - S_host; Section 2.3 says the same invariant. The B design says device-only is the mode for "the one model whose full expert set fits VRAM" and is "not claimed before P0-05/P0-11" (design Section 2.9/4.2; rebuttal N8). At Qwen4 Phase 2 196K target, S_gpu=256=E; at Phase 1 32K, S_gpu=168<256. A device-only Phase-1 selection would have 88/256 experts per layer with no host arena; they would be a disk tail, not a host tier. The blueprint did not state the S_host=0 exception, the full-fit condition, or the Phase-1 refusal.

Mechanism: The device-only mode is an operator variant, not a primary claim; if admitted at 32K, the 88 experts per layer would trigger disk traffic (the exact opposite of the mode's intent) and violate the tier invariant. The host totals for the mode (11.561/39.034 GiB) are valid but only for the full-fit configuration.

Exact fix: State the exception: device-only modes have S_host=0, S_gpu=E, S_disk=E-S_gpu; admissible only when the full expert set fits the GPU cache at the admitted concurrency (Qwen4 Phase-2 196K target); not admissible at Phase-1 32K (S_gpu=168<256); not a primary claim and refused before P0-05/P0-11; startup refuses device-only with S_gpu<E. Update the two device-only table rows and the invariant rows.

Blueprint patch: Section 2.1; Section 2.3; Section 2.5; Section 2.8; Section 3.2; Section 6.5; Section 11 G-HW-13/G-HW-16/G-ENG-13.

RT-23 - MEDIUM - Staging/host-other derivation and generic-staging sensitivity were dropped

Where: Section 3.1 staging bullet; Section 3.4 Flash host plan; Section 11 G-HW-13.

Evidence: Review_B_engine N1 CONCEDE and the B rebuttal line 165: "Staging derivation: 0.25 GiB holds two chunk-boundary slots (64-80 MiB each), 64 MiB ingress, and metadata. Host-other 0.10 GiB covers AOT descriptors/route logs. If P0-04 finds more, startup refuses. With R8's generic 2.0/0.5 staging, Mistral text-only would be 48.8047 GiB (still fits); Flash would be 51.6064 GiB (only 0.168 GiB headroom), which is why the committed Flash plan uses the derived 0.25/0.10." The blueprint had only "the stage-boundary host bounce is inside the 0.25 GiB host staging ring" and the 64 MiB prefill chunk, with no derivation and no generic-staging sensitivity.

Mechanism: The Flash headroom (2.3202 GiB at the measured sample) and the Mistral overlay headroom (2.1699 GiB) depend on the reduced staging/host-other; if the 0.25/0.10 is not realized, the generic 2.0/0.5 accounting leaves Flash at 0.168 GiB and exhausts the overlay margin. P0-04 must reconcile the actual bytes; the blueprint's host totals are not self-auditing without the derivation.

Exact fix: Add the derivation and the generic-staging sensitivity to Section 3.1 and G-HW-13; keep P0-04 as the reconciliation gate; state that the plan refuses if the derived values are not realized. No host total changes at the committed values.

Blueprint patch: Section 3.1; Section 11 G-HW-13.

RT-24 - MEDIUM - R8 omits attention QK/PV and indexer FLOPs; the rows are not prefill/compute-bound claims

Where: Section 4.4 PROJECTION label; Section 9.1 scenario definition; Section 11 G-ENG-12.

Evidence: 01_research/R8_physics_simulator.py layer_resources includes dense/expert FLOPs (dense_f, hit_f, gpu_miss_f, cpu_f) and KV/index/state bytes (kvsel, index_b, state_b), but has no attention QK/PV or indexer FLOP term. Review_B_gfx900-kernel finding 8 says the omitted compute is small for Mistral/Flash relative to HBM but the design should state it and not use the projections for prefill/compute-bound claims. The blueprint said "every tok/s ... is R8 scenario output" but did not disclose the missing compute.

Mechanism: The rows are byte/HBM-dominated decode projections. A reader could treat them as a compute-bound or prefill validation; long-context/prefill or attention-heavy claims could be optimistic. The fix is a disclosure, not a numeric change.

Exact fix: State in Sections 4.4 and 9.1 that R8 includes dense/expert and selected KV/index/state bytes and dense/expert FLOPs, not attention QK/PV or indexer FLOPs; the rows are decode-only, not prefill or compute-bound claims; P0-09/P0-10 must measure. Update G-ENG-12.

Blueprint patch: Section 4.4; Section 9.1; Section 11 G-ENG-12.

RT-25 - LOW - Flash remainder-pinned host total omitted the page-table delta

Where: Section 3.4 Flash refusals/conditions; Section 12 C-08.

Evidence: The committed Flash host total is 49.4544 GiB (host_pre 49.358 + page table 0.0964). Pinning the 4.97 GiB remainder adds 4.97 GiB to host_pre and 4.97 x 2 MiB/GiB = 0.0097 GiB to the page-table charge, so the total is 54.4341 GiB, not 54.4244 GiB. The B rebuttal's 54.4244 omits the page-table delta. The refusal (>51.7746) is unchanged.

Mechanism: The blueprint's own host_total formula requires page tables on all pinned host bytes; using 54.4244 is an arithmetic error that understates the refusal total by 0.0097 GiB. It does not change the decision but is a silent arithmetic inconsistency.

Exact fix: Use 54.4341 GiB (49.4544 + 4.97 + 0.0097) in Section 3.4 and C-08; keep the refusal.

Blueprint patch: Section 3.4; Section 12 C-08.

RT-26 - MEDIUM - Host parking snapshot is not drafter-conditional; DFlash2 state/ring is missing

Where: Section 3.1 parking formula/bullets; Section 3.1 per-lane formula; Section 6.3 parking; Section 7.3 Host KV/state; Section 11 G-HW-13/G-ENG-14.

Evidence: Section 3.1/6.3 use kv_full + index_full + state_full + 0.0625 GiB state-image extra + mtp_kv for a parked lane; mtp_kv is the MTP KV. Section 7.3 StateImage includes "MTP/drafter state where applicable" and the B design gives DFlash2 a 40 MiB ring per sequence. DFlash2 is a block drafter whose controller is Phase 2; the blueprint's parking is Phase 2. The parking snapshot therefore omits the DFlash2 state/ring (40 MiB per lane) and could double-charge MTP KV + DFlash2 ring if both terms were used. The 40 MiB/lane is 0.039 GiB; for the 8-lane Qwen4 Phase-2 parking pool it adds 0.3125 GiB, still within the ~1.95 GiB remaining, so no current admission changes. DFlash2 parking is not a claim.

Mechanism: A parked DFlash2 request restored without its drafter state would corrupt the draft or fail to restore; the formula's mtp_kv term is wrong for a DFlash2 configuration. The fix is a state-correctness and admission-scope correction.

Exact fix: State that the parking snapshot is drafter-conditional: MTP charges MTP KV and no DFlash2 ring; DFlash2 charges the DFlash2 state/ring (40 MiB/lane for Qwen4/Flash) and no MTP KV; the two are never summed; DFlash2 host parking is refused until P0-10 or explicitly charged. Update the parenthetical in Section 3.1/6.3 and G-HW-13/G-ENG-14.

Blueprint patch: Section 3.1; Section 6.3; Section 7.3; Section 11 G-HW-13/G-ENG-14.

RT-27 - LOW - Stage boundary described as "per layer/chunk" instead of per token/chunk

Where: Section 4.3 stage-boundary paragraph.

Evidence: The B design line 517 says the hidden boundary is 32 KiB/token and the 8 us estimate is per token; the stage boundary is at one layer cut and crosses once per verification token (or prefill chunk), not once per layer. The blueprint said "The boundary is a real barrier per layer/chunk"; a reader could infer a per-layer boundary (40 times per token) and overstate the copy cost.

Mechanism: The stage boundary is one host-staged D2H/H2D per token/chunk; the per-layer barrier is the merge barrier, not the boundary. The wording could mislead the prefill/decode cost model.

Exact fix: Change to "once per verification token (decode) and once per prefill chunk"; keep the per-layer merge barrier in Section 4.1.

Blueprint patch: Section 4.3.

Round-2 verification actions performed

Re-ran 04_reviews/sim_B_rebuttal.py in a temporary byte-identical copy (not in the workspace) with: (a) per-stage x8/x16 H2D rates; (b) the 48-row DeepSeek Engram charge; (c) the x16 one-card Qwen4 Phase-1 alternate; (d) a DFlash2-specific Flash ledger (339 MiB weight + 40 MiB state + 16/24 MiB rings, vision 0.9 retained); and (e) the 8-lane Qwen4 Phase-2 parking cap. Key results: Mistral 31.24, Flash 28.68, Edge0 19.70, Qwen4 P2 81.98, DeepSeek 5.153/5.355, x16 one-card 82.67/110.29, DFlash2-specific sensitivity 28.62 tok/s. The DFlash2-specific rerun confirms the published 26.28 MTP-ledger sensitivity is conservative; no claim is promoted.
Verified the 8-lane Qwen4 Phase-2 parking cap: 8 x 2.734375 = 21.875 GiB; 9 x 2.734375 = 24.609375 > 23.882264 GiB headroom; the blueprint's "at most 8" is correct. The 8-lane pool plus page tables leaves ~1.95 GiB. Mistral text-only fits one 2.875 GiB lane; overlay fits none.
Verified the headline and component tables against rebuttal_B_claims.json and sim_B_rebuttal.json; the primary values 31.96/29.68/67.62/81.98 are still the authoritative B rows. The round-2 per-stage and x16 numbers are model reruns and are labelled as such.
Re-checked the host topology: both GPUs numa_node 0; root port 0000:00:02.2 x8, root port 0000:00:03.0 x16; GPU endpoints report x16; the root-port widths are the binding path widths; NVMe behind 0000:00:01.1 node 0; TTM 15,925,205 pages; RAM 121.49967575 GiB; MemAvailable sample 111.5774 GiB. The current node-0 free+reclaimable sample is ~55.23 GiB, lower than the gate's 55.7746 GiB sample; every family host total (max DeepSeek 50.226 GiB) still fits the resulting ~51.23 GiB dynamic cap, and startup re-read/refusal remains mandatory. No claim is changed by the sample drift.
Re-checked the 78 gate rows after RT-18..RT-27: no gate ID was removed; G-HW-06/G-HW-13/G-HW-16/G-ENG-04/G-ENG-11/G-ENG-12/G-ENG-13/G-ENG-14/G-ENG-15/G-ENG-16/G-ENG-18/G-ENG-21/G-K-15/G-X-04 now carry the round-2 corrections. The 38 automatic-veto triggers were not edited.
Re-checked no forbidden gfx900 instructions: no v_dot2_f32_f16, v_dot2_i32_i16, v_dot4_i32_i8, v_dot4_u32_u8, v_dot8_i32_i4, v_fma_mix_f32, v_fmac_f32, v_pk_fmac_f16, v_xnor_b32, v_cvt_pk_f16_f32, MFMA/WMMA/MMA, native BF16/FP8/E2M1, or gfx906/gfx10 code object. Wave64 uint64 ballots/masks, 64 KiB LDS, 32 banks, 512 B allocation, no 128 B stride, 25.5 KiB rk8v4 tile, and LGKM waits remain.
Re-checked codec geometry: Q4_0 low/high j/j+16; Q8_0 -128 handled/refused; IQ4_XS 136 B/256 and negative effective scales; IQ4_NL 18 B/32 and 128-value PLE = four blocks; MXFP4 e=0/1/254/255; IQ3_S odd 1..15, 9-bit index, 4-byte signs; Mistral E4M3 power-of-two per 128; Qwen3.8-27B 16 full-attention layers. PQ2_0 remains the only unverified geometry and has no LUT/kernel claim.
Re-checked GDN CPU share: QSA/attention MoE only at 0.75; linear/GDN MoE 0 until P0-07/P0-09; the Wave-4.5 hazard is not reintroduced. Re-checked SMU -22/D-state fail-closed, graphs off Phase 1/2, no graph over loans, no runtime pinning/pageable DMA, no P2PDMA, no mirror, production/soak requirements. No new trigger.
Re-checked 64-request/block-drafter rules: block drafters C<=8; 64 active + block drafter refused; MTP auto-plains above 8 except the Flash one-token 9-32 path; total target columns <=64; the RT-03 "general 8-request cap" residual is corrected.
Re-checked stale numbers: no active 124.5/117/3.2 GB/s NVMe claims; no active Design D 38 GiB/42.86 GiB Flash rows; no active "only Qwen4", "8-9 lanes", "drafts at most 8", "Phase 2 fp16", or "per-path rates in every ledger" wording. Occurrences are withdrawal/errata records.
Re-checked scorecard and winner: B 4.9625, C 4.4000, A 4.3625, D 4.2188; no winner re-adjudication; 00_constitution/, 01_research/, 02_constraints/, 03_designs/, 04_reviews/, 05_decision/ unchanged.
No critical (capacity/corruption/hard-veto) defect was confirmed in round 2. RT-18 and RT-21 are HIGH disclosure/gate defects, not capacity over-admissions; RT-22 and RT-26 are optional-mode/state gaps; all are patched or disclosed.
Round-3 next pass

Re-verify every RT-18..RT-27 patch against the B design/rebuttal and the temporary reruns; check the new Section 7.9 rows and G-ENG-21/G-ENG-16/G-ENG-11 for completeness and phase consistency.
Re-run the final grep sweep for "drafts at most 8", "MTP drafts <=8", "only Qwen4", "8-9 lanes", "38 GiB", "42.86", "54.4244", "Phase 2 only", "PQ2_0 uses", "2 KiB half4", "stage-exact", "general 8-request", and "per-path rates" in the blueprint; verify every hit is a negation or withdrawal.
Confirm the two-stage per-stage rerun's primary-stage numbers are labelled as model reruns and that no per-path claim is accidentally promoted; consider adding the per-stage upper-bound sensitivity in round 3 if it is needed for completeness (not required for a claim).
Re-check the device-only S_host=0 exception, the DFlash2 parking/CP-3 scope, the x16 one-card alternate, and the Flash 54.4341 arithmetic; ensure no new claim is implied by the caveats.
Re-check the node-0 dynamic cap at the current sample; all family totals still fit, but the startup refusal must be demonstrated in P0-04.
Return "complete" only if zero critical defects remain and no critical claim depends on an unresolved evidence rerun; otherwise return "blocked" with the exact persistent blocker. Do not modify files outside the two permitted blueprint files; do not re-adjudicate the winner.
Round-2 conclusion

Round 2 returns continue, not complete. The ten confirmed round-2 items are patched: RT-18 (per-stage x8/x16 rates lower the two-card primary rows and stage 0 is slower), RT-19 (x16 Phase-1 alternate is 82.67/110.29 vs 67.62/84.82), RT-20 (residual CP-3/PQ2_0/8-request/old-premise contradictions), RT-21 (dropped feature rows), RT-22 (device-only S_host=0/full-fit scope), RT-23 (staging derivation and generic-staging sensitivity), RT-24 (R8 omits QK/PV and indexer FLOPs), RT-25 (54.4341 not 54.4244), RT-26 (DFlash2 parking state/ring), and RT-27 (stage boundary once per token/chunk). No critical (capacity/corruption/hard-veto) defect was confirmed. RT-18 and RT-21 are HIGH disclosure/gate defects and are not capacity over-admissions; RT-22/RT-26 are optional-mode/state gaps. Round 3 may return complete only after the round-3 checks above; if a critical defect remains, return blocked with the exact blocker.

Round-2 provenance

The temporary simulator reruns were executed outside the workspace in a mirrored /tmp tree; the workspace evidence files were not modified. All rerun values are labelled MODEL RERUN / not in rebuttal_B_claims.json.
The only workspace files modified this round are 06_blueprint/MASTER_ARCHITECTURE_SPEC.md and this errata file.
No Wave-5 winner re-adjudication; scorecard unchanged; no file under the read-only campaign directories modified.
Round 3 of 3 — fresh-agent red-team pass

Round: 3 of 3. This section is appended; the round-1 and round-2 records above are preserved unchanged. Scope of this round: the same binding inputs, with a final host recheck and a final cross-check of the B design/rebuttal, R6 ReplaySSM geometry, hard-gate requirements, and the patched blueprint. No file under 00_constitution/, 01_research/, 02_constraints/, 03_designs/, 04_reviews/, or 05_decision/ was modified; no Wave-5 winner was re-adjudicated. Files changed in this round: 06_blueprint/MASTER_ARCHITECTURE_SPEC.md and this file only. Rerun method: The B rebuttal wrapper was rerun on a byte-identical temporary copy under /tmp (workspace 04_reviews/sim_B_rebuttal.py/json untouched). The baseline rerun reproduced the published primary rows (Qwen4 P1 67.62, Qwen4 P2 81.98, Mistral 31.96, Flash 29.68, Edge0 19.88, DeepSeek 5.17, GLM 0.55, DFlash2 26.28). This is a model rerun, not a measurement. The host recheck read sysfs directly.

Round-3 summary

ID	Severity	Area	Finding (one line)	Blueprint status
RT-28	HIGH	x8/x16 path width	Both MI25 endpoints report current_link_width=16; GPU0's x8 limit is its upstream root port 0000:00:02.2. The old host-freeze command read only endpoints and would print 16/16	PATCHED
RT-29	HIGH	KFD ceiling	Admission formula omitted current KFD system-memory usage of other tenants; the 4 GiB reserve is not an allowance for other KFD tenants	PATCHED
RT-30	MEDIUM	Phase 1.5 / ReplaySSM	Feature tables called Qwen4 MTP and ReplaySSM Phase 2 while the Phase-1.5 roadmap and the 67.62 row require them; the §9.2 caveat said Phase 1a/1b is no-draft	PATCHED
RT-31	MEDIUM	ReplaySSM record ledger	Qwen4/Flash record sizes and the 64 MiB-slab coverage from R6/B were dropped; the text asked for a second unledgered record charge	PATCHED
RT-32	LOW	Generic staging arithmetic	The B rebuttal's generic-staging sensitivity (Flash 51.6064/0.168; Mistral 48.8047) does not follow from its own 2.0/0.5 substitution	PATCHED
RT-33	LOW	Vision reserves	The Mistral text-only ledger's 0.2 GiB window and the DeepSeek research ledger's 0.77 GiB host overlay/0.2 GiB window were not labelled as reserved inactive resources	PATCHED
RT-28 — HIGH — x8/x16 path-width verification reads the endpoint that reports x16

Where: §0.3 invariant 2; §1.2 measured-host rows; §2.6 binding paragraph; §6.1 startup discovery; §8.1 P0-01; §8.5 host/topology-freeze commands; §11 G-HW-01/G-HW-06.

Evidence: Direct host reads on 2026-12-18:

/sys/bus/pci/devices/0000:06:00.0/current_link_width = 16; 0000:09:00.0/current_link_width = 16.
/sys/bus/pci/devices/0000:00:02.2/current_link_width = 8; 0000:00:03.0/current_link_width = 16; intermediate bridges 0000:05:00.0 and 0000:08:00.0 = 16.
The checked endpoints and root ports are numa_node 0. lspci -tv shows GPU0 behind 00:02.2 -> [04-06] -> 05 -> 06 and GPU1 behind 00:03.0 -> [07-09] -> 08 -> 09.
CAMPAIGN_LOG.md line 50 already records: "The GPU endpoint itself reports x16, but the path bottleneck for GPU 0 is x8."
Gate G-HW-06's veto condition explicitly includes "using endpoint x16 for GPU0."
Mechanism: The blueprint's prose named the root-port x8, but the executable host-freeze loop read current_link_width only for 0000:06:00.0 and 0000:09:00.0, so the evidence command would print x16/x16 and could not reproduce the required x8 path. An implementation that reads the endpoint would classify GPU0 as x16, use the wrong 13.51 GB/s rate, and violate the G-HW-06 veto. This is the exact "x8/x16 asymmetry" silent failure the campaign asked the tribunal to hunt.

Exact fix: Use the minimum current_link_width along the upstream root-port/bridge chain, never the endpoint value. Add root ports 0000:00:02.2 and 0000:00:03.0 and intermediate bridges to the freeze loop; expect GPU0 min(8,16,16)=8 and GPU1 min(16,16,16)=16. State the endpoint-16 hazard in §0.3, §1.2, §2.6, §6.1, P0-01, and the G-HW-01/G-HW-06 rows. Startup must refuse any effective width other than 8 (GPU0) and 16 (GPU1).

Blueprint patch: §0.3 invariant 2; §1.2 rows; §2.6; §6.1; §8.1 P0-01; §8.5 command block; §11 G-HW-01/G-HW-06.

RT-29 — HIGH — KFD admission omitted other-tenant KFD memory

Where: §0.3 invariant 3; §3.1 code block and bullets; §6.1 startup reads; §6.3 KFD bullet; §8.1 P0-04; §11 G-HW-02/G-HW-13; §12 C-02.

Evidence: Gate G-HW-02 requires the plan to be computed with "all other KFD tenants". The B design (§6.3, line 844) says the engine "subtracts current KFD counters and known other tenants at startup and re-checks during the soak." The blueprint's formula was host_total <= min(118.1012433 - 4, MemAvailable_start - 4, node0_available_proxy - 4) and §6.1 read KFD node properties but not current KFD system-memory counters. The node-0 cap is only 51.77 GiB while the global KFD cap is 118.10 GiB; another KFD tenant on node 1 could consume the global headroom while leaving node-0 headroom intact.

Mechanism: The 4 GiB reserve is an OS reserve, not an allowance for other KFD tenants. Without reading the current KFD counters and charging other tenants, the plan can pass the node-0 cap and exceed the global KFD ceiling. This is the "KFD pin-ceiling overflow" class; it is not a numeric error in the current (empty-tenant) sample, but it is a missing mandatory admission term.

Exact fix: Add other_kfd to the admission formula: host_total + other_kfd <= 118.1012433 - 4. Read current KFD system-memory usage of other tenants at startup, re-read after this plan's registration, and re-check during the soak. State that the 4 GiB reserve is not a substitute for other tenants, and refuse if the other-tenant charge cannot be read. Add the check to P0-04 and to the KFD gate rows.

Blueprint patch: §0.3 invariant 3; §3.1 formula and bullet; §6.1; §6.3; §8.1 P0-04; §11 G-HW-02/G-HW-13; §12 C-02.

RT-30 — MEDIUM — Qwen4 MTP K=2 / ReplaySSM Phase 1.5 contradicted the Phase-2 feature tables

Where: §7.1 per-family notes; §7.3 ReplaySSM row; §7.8 phase-classification paragraph; §9.2 conditional-label footnote; §8.2 Phase-1 scope and Gate A exit criteria; §11 G-ENG-11/G-ENG-21.

Evidence:

§4.2/§8.2/§9.2 already say Qwen4 Phase 1b/Phase 1.5 includes MTP K=2 + ReplaySSM, and the 67.62 row includes Phase-1.5 MTP K=2.
B rebuttal N9 puts "MTP/ReplaySSM is Phase 1.5" and narrows Gate A to the one-card forward + CPU-miss path + ledger; the B design (§8.5, line 904) says Phase 1b includes MTP K=2 + ReplaySSM (Phase 1.5). B claims' family row still says "Phase 1 one-card 32K", which is exactly the mismatch the blueprint must resolve.
The patched-before-round-3 §7.1 per-family note said "Qwen4 MTP Phase 2"; §7.3 said ReplaySSM "Phase 2 with MTP/DFlash2 over GDN"; §7.8 recognized only Phase 1, Phase 2, Refused; §9.2 said "Phase 1a/1b is no-draft".
The Gate A gate list did not include G-K-17.
Mechanism: A reader could infer that Qwen4 MTP and ReplaySSM are not part of Gate A/Phase 1.5, or that Phase 1b is entirely no-draft, and could therefore omit the bitwise ReplaySSM rollback required by G-K-17 while reporting the 67.62/84.82 MTP rows. That is a claim-scope and correctness-gate inconsistency, not a capacity over-admission.

Exact fix: Define Phase 1.5 as a late Phase-1 sub-gate counted under Phase 1 for G-ENG-21 (not a separate product phase). Set Qwen4 MTP K=2 and its ReplaySSM to Phase 1.5 (general MTP controller Phase 2); Mistral/Flash/DFlash2 ReplaySSM remains Phase 2. Separate the Phase-1a/base-1b no-draft path from Phase 1.5. Add to Gate A: if Phase 1.5 is enabled, bitwise ReplaySSM for m=0..A+1 and state rollback must pass before the 67.62/84.82 MTP rows are reported; otherwise only the no-draft base is reviewed. Add G-K-17 (Phase 1.5 only) to the Gate A gate list. Update G-ENG-11/G-ENG-21.

Blueprint patch: §7.1; §7.3; §7.8; §8.2; §9.2; §11 G-ENG-11/G-ENG-21.

RT-31 — MEDIUM — ReplaySSM record sizes and slab coverage were dropped

Where: §3.1 per-lane bullet; §5.5 ReplaySSM paragraph; §7.3 ReplaySSM row; §11 G-K-17; §12 C-09.

Evidence: R6 §7.2/§7.3 gives Qwen4 0.827637 MiB/token and Flash 1.278809 MiB/token, with Flash 3-row log 3.8364 MiB and 16-row log 20.4609 MiB. The B rebuttal §2.5 (line 132) explicitly adopts those sizes and says "The 64 MiB per-lane activation slab covers these workspace logs at the claimed widths." The blueprint's §5.5 instead said the "exact Qwen4/Flash record sizes are computed at P0-09" and "must be added to the per-lane/workspace ledger before MTP/ReplaySSM is claimed." That conflicts with the already-charged 64 MiB per-lane slab and could cause a second, unledgered or duplicate charge.

Mechanism: The 64 MiB per-lane activation slab is already in per_lane_cost; adding another record charge would reduce max C without a new cost source. Conversely, treating the primary MTP K=2 row as unledgered understates the proof that the claimed widths fit. Qwen4 K=2 (3 rows) is 2.4829 MiB and Flash 16 rows is 20.4609 MiB, both inside the charged slab. Mistral's unpublished three-Householder record remains conditional.

Exact fix: State the sizes (Qwen4 0.827637, Flash 1.278809 MiB/token), the 3-row/16-row logs (2.4829 / 3.8364 / 20.4609 MiB), and that the already-charged 64 MiB per-lane slab (and 32 MiB C=1 line) covers them; no second record charge. Mistral stays U-17/P0-09. P0-09 must verify sizes and rollback. Update G-K-17 and C-09.

Blueprint patch: §3.1; §5.5; §7.3; §11 G-K-17; §12 C-09.

RT-32 — LOW — Generic-staging sensitivity arithmetic is wrong in the B rebuttal

Where: §3.1 staging-derivation bullet; §10.6 RT-23 summary; §11 G-HW-13 (reference).

Evidence: From the B host ledger:

Flash base host_pre = arena 49.0 + staging 0.25 + host_other 0.10 + mailbox 0.008 = 49.358; base total 49.454402. With generic staging 2.0/host-other 0.5, host_pre = 51.508; page table 51.508 × 2/1024 = 0.1006015625; total 51.6086015625 GiB, headroom 0.1660337524 GiB. The B rebuttal states 51.6064 / 0.168.
Mistral base host_pre = 44.6 + 1.5 + 0.25 + 0.10 + 0.008 = 46.458; with generic staging, host_pre = 48.608; page table 0.0949375; total 48.7029375 GiB. The B rebuttal states 48.8047.
Mechanism: The sensitivity still fits (Mistral) or has thin margin (Flash) and no claim changes, but the blueprint quoted a B figure that is not reproducible from the B ledger's own host_pre and the 2 MiB/GiB page-table rule. A wrong margin is a silent arithmetic inconsistency in the evidence chain.

Exact fix: Use the recomputed Flash 51.6086 GiB (0.1660 headroom) and Mistral 48.7029 GiB in §3.1; mark the B rebuttal's 51.6064/48.8047 as arithmetically inconsistent; keep the committed 0.25/0.10 plan and P0-04 reconciliation. The B document itself is read-only and is not edited.

Blueprint patch: §3.1; §10.6 RT-23 summary; §11 G-HW-13 reference.

RT-33 — LOW — Mistral/DeepSeek text-only ledgers carry unlabelled reserved vision resources

Where: §3.3 Mistral stage-1 table and projection paragraph; §3.5 DeepSeek host table, per-card title, and research paragraph.

Evidence: The B wrapper sets Mistral text-only vision_window=0.2 on stage 1, and DeepSeek vision_window=0.2 on stage 1 plus vision_host=0.77 in the host plan. The B design says DeepSeek is "text-only; vision window 0.2 GiB on stage 1 in the capacity ledger"; DeepSeek vision is separately listed as Phase 3/refused. The blueprint called these rows "text-only" without saying the 0.2/0.77 GiB was a reserved, inactive overlay charge.

Mechanism: The rows remain conservative (the reserve is charged, not omitted), but a reader could think vision is active in the text-only claim or that the research projection includes vision compute. The DeepSeek host headroom of 1.55 GiB includes the 0.77 GiB reserve; the 5.17/5.38 rows include the 0.2 GiB stage-1 window in their capacity. This is a disclosure/label defect, not an over-admission.

Exact fix: Label the Mistral stage-1 0.20 GiB window as a reserved inactive overlay window in the text-only ledger; label the DeepSeek 0.77 GiB host overlay and 0.20 GiB stage-1 window as reserved inactive resources; state that no vision compute is in the 31.96/36.40 or 5.17/5.38 text-only rows and that DeepSeek vision remains Phase 3/refused. No numeric or phase change.

Blueprint patch: §3.3; §3.5.

Round-3 verification actions performed

Re-read all six binding inputs and the patched blueprint; re-checked the 78 gate IDs and the 38 automatic-veto triggers; ran python3 validate_campaign.py (0 errors, 0 warnings).
Re-read current host sysfs: both GPUs node 0; endpoints current_link_width 16/16; root port 0000:00:02.2 8; root port 0000:00:03.0 16; intermediate bridges 16; RAM 121.49967575 GiB; node-0 MemTotal 62.5113945 GiB; current node-0 proxy 55.21917 GiB; TTM 15,925,205 pages; runpm=-1 (the plan requires 0). The current dynamic node-0 plan cap is ~51.21917 GiB; the largest host plan (DeepSeek 50.225906 GiB) still fits.
Re-ran the B rebuttal wrapper in a temporary copy; baseline output reproduced 67.62/81.98/31.96/29.68, DFlash2 26.28, DeepSeek 5.17, GLM 0.55, Edge0 19.88. No workspace evidence file was written.
Recomputed the reported host/pre/page-table arithmetic for Qwen4 P1/P2, Mistral, Flash, DeepSeek, GLM, Edge0, the fallback rows, the parking caps, and the generic-staging sensitivity. The RT-31/RT-32 findings above were confirmed; the committed totals are unchanged.
Confirmed no forbidden gfx900 opcode, 32-bit ballot, LDS >64 KiB, 128 B stride, GDN CPU share, graph/loan, runtime-pin, pageable-DMA, P2PDMA, node-1, or 124.5/117/3.2-current-claim regression. The remaining 124.5/117/3.2 occurrences are withdrawals, errata, test descriptions, or the R8 legacy comment in 01_research/.
Confirmed the 64-request/block-drafter, MTP auto-plain, total-target-column, Flash 9–32 one-token, DFlash/DFlash2, and 8-request rules remain consistent with the gates.
Confirmed Phase-1 one-card x8 is explicitly a worst-path burn-in with the x16 alternate required; the two-stage splits are disclosed as unequal/cache-fraction-balanced with per-stage x8/x16 rerun and P0-11/P0-12 time-balancing.
Confirmed no Wave-5 winner re-adjudication; 05_decision/scorecard.json and the read-only campaign directories were not modified.
Round-3 conclusion

Round 3 returns complete. Six newly confirmed items (RT-28..RT-33) are patched. RT-28 (endpoint-16 path-width hazard) and RT-29 (other-KFD-tenant omission) are HIGH pre-existing gaps in the binding text, not new capacity claims; both are now closed by explicit rules and verification commands. RT-30 (Phase-1.5 classification) and RT-31 (ReplaySSM record coverage) close the last Phase-1/Gate A consistency gaps. RT-32 is a low-severity arithmetic correction to a sensitivity; RT-33 is a low-severity reserved-reserve label correction.

After the patches, no critical capacity, corruption, or hard-veto defect remains in the blueprint text: the host plans fit the dynamic node-0 cap at the current sample; the max host plan is below the KFD and TTM limits once other-tenant KFD memory is charged; no admitted path uses node 1, page cache, pageable DMA, P2PDMA, graphs over loans, runtime pinning, native gfx900 conversions, forbidden opcodes, GDN CPU share, or 64 full-context lanes. The 78 gate rows remain mapped and the validator passes. Residual items are the named Phase-0/Phase-1 measurements (P0-04/P0-05/P0-06/P0-09/P0-10/P0-11/P0-12/P0-13/P0-14/P0-15) already carried as conditions; no admitted claim is promoted to a measurement or SLO, and the Wave-5 winner is unchanged.

Round-3 provenance

The temporary baseline rerun was executed outside the workspace; the workspace evidence files were not modified. The reported rerun values are model outputs, not measurements.
The only workspace files modified this round are 06_blueprint/MASTER_ARCHITECTURE_SPEC.md and this errata file.
No Wave-5 winner re-adjudication; scorecard unchanged; no file under the read-only campaign directories modified.