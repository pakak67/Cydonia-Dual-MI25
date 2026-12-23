# T-169 CPU token-id frequency audit (draft vocab 65,536 and T-116 rare rows)

Generated 2026-12-21T02:21:04+00:00 (CPU only, no GPU, HALT untouched). Full data: `results/T-169-token-audit.json`; script: `bench/t169_token_audit.py` sha256 `f1171dcf67e52ecef50d149041e00c87fdfc37d6507ad1ecec9b7dc8653df74b`; engine tool: `tools/g9-toka.cpp` on branch `t/T-169` sha256 `7bf2e9a9a4236a5e68223d464c256dba1d75cb20a0a1667f2431bd8cb2264442`.

## Method and provenance

- Tokenizer: engine `g9::Text` (vendored llama.cpp, vocab-only) via `tools/g9-toka.cpp`; GGUF `/home/user/models/qwen4-udq4/UD-Q4_K_XL/Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf` sha256 `df7f699db92f4950ec820c89925eb40d912ea6a4c3f0388610b37ffe8a9421e6` (from `run/models.json`), n_vocab 248320, vocab dump sha256 `35feb8a51eec65417aae5d139728734067e5a738800c813ce1f6919f121da2eb`. Control/special tokens: 33 (ids 248044..248076).
- Chat prompts rendered with the model's own template (message role=user, add_generation_prompt=true, enable_thinking=false), same as `tools/g9-server.cpp prepare()`; plain prompt tokenized as `tools/g9-vbench.cpp:91` (`add_special=true, parse_special=true`); replies tokenized as plain text (`add_special=false, parse_special=false`).
- Validation: token counts match `run/logs/baseline/baseline-0-server.log` exactly: prompts code0/1 79/84, prose0/1 79/64, edit0 792, pp512 625/627/640/635, pp2048 2165/2165/2169/2167, pp8192 10279/10300; replies code0/1 480/480, prose0/1 420/420, edit0 744.
- Replies: golden greedy texts from `results/baseline.json` `runs[0].texts` (3 baseline runs identical, `texts_stable=true`). No sampled reply text is stored in baseline logs/results (logs give counts/cycles only); reply frequencies are canonical re-tokenizations of the stored golden text and an estimate for actual generated token ids. Sampled/soak replies are not measured.
- Files hashed (sha256): `bench/prompts/bench.json` `f78bf418a08c6f26e0589936958b8f5e023dcec476bd38c6f973c3571af32ad7` (4868 B); `bench/prompts/corpus.txt` `642dafe7350eeb4a32a63884f35458827ef61b91488360be1dcfd4d25950a818` (70817 B); `bench/prompts/kld-text.txt` `f9fb984076c42c5bd214df4eecf6804082c069e3c70ccb0f8511fe7434b15be6` (34068 B); `results/baseline.json` `6afe15a2592a6057ff3b00037897b6d63098fa511844d5f91586121b35c68fb7` (37574 B); `run/logs/baseline/baseline-0-server.log` `0c0567b03e668262f5d46d7d70f2cd0a6b24ef6835d21ab8a7d41f8e1cfa055f` (9039 B).
- T-116 ring simulation follows branch `t/T-116` commit `957ea37` (`qwen4_host.inc` `dml_setup`/`draft_mention`): initial rows 65536..66047, prompt tokens fed in `first()`, each emitted reply token fed after emission; ring capacity 512 distinct ids >= 65536. An emitted reply token is draftable by the head mentions only if its id is in the ring before it is emitted.

## Table 1 — fractions by metric class (pooled tokens)

| class | kind | tokens | id>=65536 | % | 65536..66047 | % | 65536..66048 | % | control tokens | non-control rare % | T-116 ring hits | % |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| code | prompt | 163 | 16 | 9.82 | 0 | 0.00 | 0 | 0.00 | 14 | 1.23 | 0 | - |
| code | reply | 960 | 21 | 2.19 | 0 | 0.00 | 0 | 0.00 | 0 | 2.19 | 8 | 0.833 |
| prose | prompt | 143 | 16 | 11.19 | 0 | 0.00 | 0 | 0.00 | 14 | 1.40 | 0 | - |
| prose | reply | 840 | 14 | 1.67 | 0 | 0.00 | 0 | 0.00 | 0 | 1.67 | 2 | 0.238 |
| edit | prompt | 792 | 29 | 3.66 | 0 | 0.00 | 0 | 0.00 | 7 | 2.78 | 0 | - |
| edit | reply | 744 | 23 | 3.09 | 0 | 0.00 | 0 | 0.00 | 0 | 3.09 | 22 | 2.96 |
| plain | prompt | 11607 | 166 | 1.43 | 3 | 0.026 | 3 | 0.026 | 0 | 1.43 | 0 | - |
| plain | reply | 0 | - | - | - | - | - | - | - | - | - | - |
| pp512 | prompt | 2527 | 69 | 2.73 | 0 | 0.00 | 0 | 0.00 | 28 | 1.62 | - | - |
| pp2048 | prompt | 8666 | 176 | 2.03 | 0 | 0.00 | 0 | 0.00 | 28 | 1.71 | - | - |
| pp8192 | prompt | 20579 | 369 | 1.79 | 2 | 0.010 | 2 | 0.010 | 14 | 1.73 | - | - |

All scored prompt+reply tokens in these tables are accounted by row: every token is either id<65536 (the rest, 100%-listed), id>=65536, or a control token (all control tokens are also id>=65536). No id equals 66048 in any measured item, so the 65536..66047 and 65536..66048 windows are identical everywhere. The scored plain metric is `g9-vbench` over `kld-text.txt` (no reply); prefill metrics pp512/pp2048/pp8192 generate only a 1-2 token 'done' reply which is not stored. Not measured: sampled/soak replies, GSM8K replies, long-prompt reply, warm-up prompt.

## Table 2 — per prompt/reply items

| class | item | kind | tokens | >=65536 | % | 65536..66047 | >=32768 | % | 32768..65535 | % | ring hits | % |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| code | p_code0 | prompt | 79 | 8 | 10.13 | 0 | 12 | 15.19 | 4 | 5.06 | - | - |
| code | p_code1 | prompt | 84 | 8 | 9.52 | 0 | 9 | 10.71 | 1 | 1.19 | - | - |
| prose | p_prose0 | prompt | 79 | 8 | 10.13 | 0 | 9 | 11.39 | 1 | 1.27 | - | - |
| prose | p_prose1 | prompt | 64 | 8 | 12.50 | 0 | 11 | 17.19 | 3 | 4.69 | - | - |
| edit | p_edit0 | prompt | 792 | 29 | 3.66 | 0 | 46 | 5.81 | 17 | 2.15 | - | - |
| plain | p_plain | prompt | 11607 | 166 | 1.43 | 3 | 514 | 4.43 | 348 | 3.00 | - | - |
| code | r_code0 | reply | 480 | 17 | 3.54 | 0 | 41 | 8.54 | 24 | 5.00 | 8 | 1.67 |
| code | r_code1 | reply | 480 | 4 | 0.833 | 0 | 8 | 1.67 | 4 | 0.833 | 0 | 0.00 |
| prose | r_prose0 | reply | 420 | 5 | 1.19 | 0 | 23 | 5.48 | 18 | 4.29 | 1 | 0.238 |
| prose | r_prose1 | reply | 420 | 9 | 2.14 | 0 | 26 | 6.19 | 17 | 4.05 | 1 | 0.238 |
| edit | r_edit0 | reply | 744 | 23 | 3.09 | 0 | 39 | 5.24 | 16 | 2.15 | 22 | 2.96 |

## Table 3 — top rare ids (id>=65536) by metric class

| class | top rare ids in replies (id:piece xcount) | top non-control rare ids in prompts |
|---|---|---|
| code | 84150:'_ttl' x4, 92085:'[float' x3, 71483:'."""' x3, 71093:'```' x2, 70953:'-live' x2, 75843:' TTL' x1 | 74455:'assistant' x2 |
| prose | 82507:' tidal' x2, 88546:' handwriting' x2, 85993:' rotates' x1, 86657:' quieter' x1, 94394:' narrowing' x1, 86249:' cork' x1 | 74455:'assistant' x2 |
| edit | 76753:'_attempts' x8, 70938:'.jobs' x7, 71093:'```' x2, 71483:'."""' x2, 72216:' nightly' x1, 76176:' Retry' x1 | 76753:'_attempts' x7, 70938:'.jobs' x6, 71093:'```' x2, 71483:'."""' x2, 72216:' nightly' x1, 92085:'[float' x1 |
| plain | (no reply; vbench pass only) | 159029:'.**' x16, 71093:'```' x16, 81726:' KV' x9, 75862:' UD' x8, 205931:' %)' x8, 75021:'.gg' x7, 73801:'_SPLIT' x7, 84209:' indexer' x6 |

Control tokens in every chat prompt are 7 occurrences of 4 ids: `<|im_start|>` 248045 x3, `<|im_end|>` 248046 x2, `<think>` 248068 x1, `</think>` 248069 x1 (plus non-control rare id 74455 `assistant` x1 in each short chat prompt); they are >=65536 and enter the T-116 ring as prompt tokens. The 512 initial rows 65536..66047 match **zero** reply tokens in all five golden replies (0/2544) and zero non-control tokens in the five code/prose/edit chat prompts; the only scored tokens in the window are 3/11607 in `kld-text.txt` and 2/20579 in pp8192 prompts (prompt-only classes).

## T-116 upper bound (from measured ring-draftable rare fraction)

A rare reply token that cannot be drafted must be the single non-drafted next token of a cycle; making it draftable can remove at most one cycle per token. With C cycles for T tokens and unchanged cycle cost, throughput ratio <= C/(C-R). Using baseline-0 server-log cycles (code0 123/121/121, code1 95x3, prose0 177x3, prose1 234x3, edit0 58/57/57) and baseline rates `results/baseline.json` `runs[0].detail`:

| bound | code upper % | prose upper % | edit upper % | score upper % (decode weights) |
|---|---:|---:|---:|---:|
| ring | 3.28 | 0.504 | 0.00 | 0.724 |
| all_rare | 9.94 | 3.41 | 0.00 | 2.43 |

**ring** per-request detail:
- code: baseline metric 248.4 -> upper 256.556 tok/s (3.28%); code0 rep0 C=123 rate=224.6 R=17 Reff=8 upper=240.22 (6.96%); code0 rep1 C=121 rate=230.4 R=17 Reff=8 upper=246.71 (7.08%); code0 rep2 C=121 rate=228.2 R=17 Reff=8 upper=244.36 (7.08%); code1 rep0 C=95 rate=267.3 R=4 Reff=0 upper=267.3 (0.00%); code1 rep1 C=95 rate=267.5 R=4 Reff=0 upper=267.5 (0.00%); code1 rep2 C=95 rate=266.4 R=4 Reff=0 upper=266.4 (0.00%)
- prose: baseline metric 151.85 -> upper 152.616 tok/s (0.504%); prose0 rep0 C=177 rate=165.2 R=5 Reff=1 upper=166.14 (0.568%); prose0 rep1 C=177 rate=164.4 R=5 Reff=1 upper=165.33 (0.568%); prose0 rep2 C=177 rate=165.7 R=5 Reff=1 upper=166.64 (0.568%); prose1 rep0 C=234 rate=139.3 R=9 Reff=1 upper=139.9 (0.429%); prose1 rep1 C=234 rate=139.1 R=9 Reff=1 upper=139.7 (0.429%); prose1 rep2 C=234 rate=139.2 R=9 Reff=1 upper=139.8 (0.429%)
- edit: baseline metric 442.1 -> upper 442.1 tok/s (0.00%); edit0 rep0 C=58 rate=434.4 R=23 Reff=0 upper=434.4 (0.00%); edit0 rep1 C=57 rate=442.1 R=23 Reff=0 upper=442.1 (0.00%); edit0 rep2 C=57 rate=445.4 R=23 Reff=0 upper=445.4 (0.00%)

**all_rare** per-request detail:
- code: baseline metric 248.4 -> upper 273.086 tok/s (9.94%); code0 rep0 C=123 rate=224.6 R=17 Reff=17 upper=260.62 (16.04%); code0 rep1 C=121 rate=230.4 R=17 Reff=17 upper=268.06 (16.35%); code0 rep2 C=121 rate=228.2 R=17 Reff=17 upper=265.5 (16.35%); code1 rep0 C=95 rate=267.3 R=4 Reff=4 upper=279.05 (4.40%); code1 rep1 C=95 rate=267.5 R=4 Reff=4 upper=279.26 (4.40%); code1 rep2 C=95 rate=266.4 R=4 Reff=4 upper=278.11 (4.40%)
- prose: baseline metric 151.85 -> upper 157.026 tok/s (3.41%); prose0 rep0 C=177 rate=165.2 R=5 Reff=5 upper=170.0 (2.91%); prose0 rep1 C=177 rate=164.4 R=5 Reff=5 upper=169.18 (2.91%); prose0 rep2 C=177 rate=165.7 R=5 Reff=5 upper=170.52 (2.91%); prose1 rep0 C=234 rate=139.3 R=9 Reff=9 upper=144.87 (4.00%); prose1 rep1 C=234 rate=139.1 R=9 Reff=9 upper=144.66 (4.00%); prose1 rep2 C=234 rate=139.2 R=9 Reff=9 upper=144.77 (4.00%)
- edit: baseline metric 442.1 -> upper 442.1 tok/s (0.00%); edit0 rep0 C=58 rate=434.4 R=23 Reff=0 upper=434.4 (0.00%); edit0 rep1 C=57 rate=442.1 R=23 Reff=0 upper=442.1 (0.00%); edit0 rep2 C=57 rate=445.4 R=23 Reff=0 upper=445.4 (0.00%)

Optimistic upper bounds. For each reply, R is the count of reply tokens that T-116's ring would hold before the token is emitted (ring mode) or all id>=65536 reply tokens (all_rare mode, unattainable for first occurrences). A rare token that cannot be drafted must be the one non-drafted 'next' token of a cycle, so making it draftable can remove at most one cycle per token; with C cycles and unchanged cycle cost the throughput ratio is at most C/(C-R). Metric upper is the median of the six per-rep baseline rates (three reps x two prompts) after applying each prompt's bound; score upper uses decode weights only (plain 0.20, code 0.20, prose 0.15, edit 0.05) and assumes plain, prefill and verify cost are unchanged. Actual gain is lower: head must propose the rare id as top-1/2, DraftStop may stop earlier, and wider verification/draft chains cost more. Edit mode uses R_effective=0 in both modes: all 22 edit ring-hit rare tokens are in the prompt and already draftable by the Qwen4 lookup path; the one other rare edit token is a first occurrence not in the ring before emission; edit0 averages 12.83 tokens/cycle, already above the head-only max of 7, and 57 cycles is below the head-only floor ceil(744/7)=107, so head mentions have no unique draftable token on edit0.

Reading: the 512-row window 65536..66047 itself contributes 0 on every golden reply. Only the dynamic ring earns coverage: repeated rare ids in code0 (8/480 = 1.67%; prose 2/840 = 0.24%) and 22 prompt-shared rare ids in edit0 (2.96%, already draftable by the lookup path, R_effective=0). The optimistic ring-mode upper bound is 3.28% code, 0.504% prose, 0.00% edit, 0.724% score; actual gain is lower because the head must propose the rare id, DraftStop may stop, and wider verify columns cost more. The unattainable all-rare ceiling (assuming T-116 could draft first occurrences too) is 2.43% score.

## Feed for T-120 (`G9_MTP_VOCAB=32768`)

| class | reply tokens | [32768,65535] | % | [16384,32767] | % | >=65536 | % | top ids in [32768,65535] replies |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| code | 960 | 28 | 2.92 | 3.125 | 3.12 | 21 | 2.19 | 40889:' misses' x4, 51425:' OrderedDict' x3, 53269:'-safe' x2, 34810:'RU' x2, 45668:'-entry' x2 |
| prose | 840 | 35 | 4.17 | 7.262 | 7.26 | 14 | 1.67 | 51393:' oceans' x2, 40554:' tide' x2, 54517:' harbor' x2, 55965:'ighthouse' x2, 36541:' Imagine' x1 |
| edit | 744 | 16 | 2.15 | 5.645 | 5.64 | 23 | 3.09 | 53152:'.handlers' x4, 51338:' Callable' x3, 58558:' retries' x1, 51372:' pathlib' x1, 39619:'=list' x1 |

G9_MTP_VOCAB=32768 removes draftability of ids 32768..65535. Measured reply-token fractions in that range are 2.92% (code), 4.17% (prose), 2.15% (edit); under a uniform per-position model a conditional acceptance probability p~0.85 would drop by ~p*g = 2.5/3.5/1.8 percentage points, above R07's 0.82 pp break-even for the ~0.073 ms/step draft-head saving (research/R07.json:213; run/scratch/R07/spec_arith_r07.out:242-245). This is a histogram risk bound, not a measured acceptance drop.

## Limits

- Golden replies are 5 short greedy outputs (2,544 reply tokens total); reply token distributions vary with sampling, prompt and model, and sampled/soak reply text is not stored, so all reply fractions are estimates for those classes.
- Reply token ids are canonical tokenizations of the stored content text; token counts equal the server's `predicted_n` exactly (480/480/420/420/744), but the exact generated id sequence was not logged, so boundary ids could differ marginally.
- No accuracy or speed claim beyond the histogram and cycle-count arithmetic upper bound; no GPU was used and HALT was not read or touched.
