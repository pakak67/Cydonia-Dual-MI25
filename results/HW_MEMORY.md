# HW_MEMORY — T-142/T-180: 196K release-config VRAM and node-0 host ledger

**Status: BLOCKED (no GPU run, no server started).** Snapshot taken 2026-12-21 ~01:34–01:39 UTC.
T-142 is a GPU measurement and `/var/lib/study/HALT` is still latched (`2026-12-20T05:11:53Z 0000:09:00.0 mem unreadable`).
**T-180 recheck 2026-12-21T02:16Z:** HALT is still latched; no GPU lease, no `g9-server`, no live measurement. See §8 for the fresh CPU-only snapshot and the changed node-0/page-cache baseline.
`docs/directive.md:9,11,29,37,39,58` forbids starting a GPU job while HALT exists; `forge/gpu.py:395-410` never grants a lease while it exists.
No hg9 GPU lease, no `g9-server`, no `rocminfo`/HIP call, no model load was run by this ticket.
The acceptance items that need the live 196K server (per-card used/free on both cards, node-0 delta, VmPin/smaps, KFD evicted_ms delta, peak temps after warmup/pp2048/128-decode) are **not measured** here.

What this file does contain: (1) the CPU-only read-only snapshot on this rig, (2) the existing observed baseline numbers with line references, (3) a source-derived ledger for the current release config, clearly labelled *derived/not observed*, and (4) the exact post-HALT measurement recipe. The observed baseline log is from build `7e7ba3f0af2f` with `G9_RSPLIT=0,1`; the current release `run/engine/hg9/config.json` is `G9_RSPLIT=1,0, G9_KV_HOST=1, ctx=196608, --mtp auto` and trunk `fb5aa18` also contains T-112. The current release config itself has not been observed in a live run.

## 1. Expectation stated before measuring, and what each outcome means

| item | expectation before measuring (source) | what the outcome would mean |
|---|---|---|
| per-card VRAM | ~15.0 GB of 17.2 GB used = 13.97 GiB used / 2.01 GiB free against 15.984 GiB visible, both cards (`run/logs/baseline/baseline-0-server.log:21`; `results/host.json:14-15,27-28`) | If both cards read ≤14.77 GiB used (baseline + 0.8 GiB cap), the current release config is within the growth cap with ≥1.2 GiB margin; if either card is >14.77 GiB, SPEC-01/SPEC-04/CFG-06/T-139/quant swaps must wait; if >15.984 GiB the config cannot hold 196K. |
| node-0 host | idle node0 MemFree 61.15 GiB today (`/sys/devices/system/node/node0/meminfo`); kickoff 61.25 GiB (`results/host.json:6`); plan cap 51.7746353 GiB (`sources/helios/architecture-spec.md:28,74`) | A process delta of ~5.2 GiB pinned host KV + 0.04 GiB TsComm + 0.03 GiB MTP staging + actual checkpoints + resident PLE pages + page tables. If charged host_total ≤51.77 GiB, the 196K slot is admissible under the cap; if the PLE file map and checkpoint pool push charged host over 51.77 GiB, T-137 must refuse 196K with `G9_KV_HOST=1` or T-136 must define the named-mmap mode. |
| PLE | 11.52 GB = 10.729 GiB read-only file mapping (`run/logs/baseline/baseline-0-server.log:10`; `run/models.json` main2 11,520,258,240 B); resident pages only those touched (`gguf_file.cpp:30-38`, `qwen4_host.inc:439-451`) | If smaps shows only a small resident fraction after 3 requests, charging all 10.73 GiB as resident overstates the node-0 delta; the mapping size must still be named and the pages are reclaimable page cache, unless a future mode pins them. |
| host KV | 2.768 GB/rank × 2 = 5.536 GB = 5.156 GiB/slot pinned (`baseline-0-server.log:13,19`; `qwen4_qsa.inc:636-652`) | VmPin should grow by ~5.16 GiB plus small pinned buffers and be tagged `hipHostMalloc`; the warning "host KV: X GB of it is movable memory" (`qwen4_qsa.inc:627`) must be absent, else those pages are mmap+hipHostRegister. |
| checkpoints | pool budget 4 GiB/slot (`g9-server.cpp:431-434`), allocated lazily in host pinned memory (`ckpt.cpp:51-62`); row split forces `n_vram_=0` (`ckpt.cpp:10`; `qwen35.hip:4064-4065`) | After warmup + pp2048 + 128-decode the actual checkpoint count × 66.81 MiB/checkpoint (derived below) should be reported, not the 4 GiB ceiling. A full 4 GiB allocation would nearly exhaust the 9.37 GiB node-0 headroom together with host KV. |
| KFD `evicted_ms` | 0 growth if no compaction stalls; owner demo earlier read 97 (`results/tickets/T-174.json:25,33`) | A positive delta would confirm compaction/movable-page stalls on this rig (T-113); 0 delta rules them out for this config. |
| peak temperatures | idle 13-17 C (`hwmon` read below); caps 140 W GPU0 / 115 W GPU1, below run/cap_w=140; effective trips 82/87/97 C (`docs/directive.md:75`) | T-141 stop thresholds 77/82/92 C (mem/edge/junction). Any trip means stop and report; heat is not expected for 3 short requests. |

## 2. Blocker and read-only state (raw)

```
$ date -u
Mon Dec 21 01:38:09 AM UTC 2026
$ ls -l /var/lib/study/HALT; cat /var/lib/study/HALT
-rw-r--r-- 1 root root 49 Dec 20 05:11 /var/lib/study/HALT
2026-12-20T05:11:53Z 0000:09:00.0 mem unreadable
$ systemctl is-active mi25-watchdog
active
$ cat run/gpu.want; ls run/gpu.lease.json
gate DEC-01
ls: cannot access 'run/gpu.lease.json': No such file or directory
$ ls -A /sys/class/kfd/kfd/proc | wc -l
0
$ tail -2 run/gpu-hours.jsonl
{"t": "2026-12-20T02:14:16+00:00", "label": "gate CFG-06", "s": 756.4, "agent": null}
{"t": "2026-12-20T05:11:54+00:00", "label": "gate CFG-06", "s": 184.3, "agent": null}
$ tail -6 run/logs/owner-recovery.log
2026-12-20T05:08:47Z GPUs healthy: 2 gfx900 devices, 2 cards with readable cool sensors
2026-12-20T05:08:48Z disabled study-halt-on-boot.service so clean reboots can resume; mi25-watchdog stays active
2026-12-20T05:08:49Z reboot allowance reconciled: 2 -> 1 (actual campaign reboots)
2026-12-20T05:08:49Z archived /var/lib/study/HALT -> /var/lib/study/HALT.cleared-20261220T050849Z
2026-12-20T05:08:55Z hg9-campaign.service is active
```
`run/STATUS.txt` at 01:36:52: `GPUs free` and `WARNING gpu_halt: 2026-12-20T05:11:53Z 0000:09:00.0 mem unreadable. All GPU work waits until you remove /var/lib/study/HALT`. `run/logs/forge.log` last halt entry `2026-12-20T20:36:42+00:00 [halt] ...`; no lease since 05:11:54. `journalctl --list-boots` shows a new boot at 20:34:30 UTC (boot 0, current at 01:36); HALT persisted across it and no owner-recovery entry was written.

### Raw CPU-only snapshot 2026-12-21 01:36:56 UTC (copied from `/tmp/T142_snapshot.txt`)

```
--- HALT
-rw-r--r-- 1 root root 49 Dec 20 05:11 /var/lib/study/HALT
2026-12-20T05:11:53Z 0000:09:00.0 mem unreadable
--- watchdog
active
--- node0
Node 0 MemTotal:       65547948 kB
Node 0 MemFree:        64118748 kB
Node 0 MemUsed:         1429200 kB
Node 0 Unevictable:        9248 kB
Node 0 Mlocked:            9248 kB
Node 0 FilePages:        214316 kB
Node 0 Mapped:            88612 kB
Node 0 AnonPages:        126932 kB
Node 0 PageTables:         5288 kB
Node 0 SecPageTables:      3136 kB
--- meminfo
MemTotal:       127401640 kB
MemFree:        119202128 kB
MemAvailable:   122379656 kB
Unevictable:        9696 kB
Mlocked:            9696 kB
PageTables:        60172 kB
SecPageTables:      4180 kB
--- kfd proc
0
--- hwmon
0000:06:00.0 temp1(edge)=14000 temp2(junction)=15000 temp3(mem)=17000 power1_cap=140000000 power1_input=3000000 pwm1=24 fan1=0
0000:09:00.0 temp1(edge)=13000 temp2(junction)=14000 temp3(mem)=17000 power1_cap=115000000 power1_input=4000000 pwm1=24 fan1=0
--- vram sysfs
/sys/devices/pci0000:00/0000:00:02.2/0000:04:00.0/0000:05:00.0/0000:06:00.0 total=17163091968 used=8331264
/sys/devices/pci0000:00/0000:00:03.0/0000:07:00.0/0000:08:00.0/0000:09:00.0 total=17163091968 used=8331264
--- pcie
0000:00:02.2 8.0 GT/s PCIe x8/8
0000:04:00.0 8.0 GT/s PCIe x8/16
0000:05:00.0 8.0 GT/s PCIe x16/16
0000:06:00.0 8.0 GT/s PCIe x16/16
0000:00:03.0 8.0 GT/s PCIe x1/16
0000:07:00.0 8.0 GT/s PCIe x1/16
0000:08:00.0 8.0 GT/s PCIe x16/16
0000:09:00.0 8.0 GT/s PCIe x16/16
--- compaction_proactiveness
20
```

Derived from this snapshot:
- Node 0 MemTotal = 65,547,948 kB = 62.511 GiB; MemFree = 64,118,748 kB = 61.148 GiB; MemUsed = 1,429,200 kB = 1.363 GiB (1395.7 MiB); PageTables = 5.16 MiB. An earlier read at 01:34 was MemFree 64,136,128 kB = 61.165 GiB. Machine-wide MemAvailable = 122,379,656 kB = 116.710 GiB; MemTotal = 127,401,640 kB = 121.500 GiB; machine PageTables = 60,172 kB = 58.8 MiB.
- Headroom over the 51.7746353 GiB plan cap, if measured as node0 MemFree − cap: 61.148 − 51.775 = **9.374 GiB** (01:34 read: 9.390 GiB). Note node0 has no separate MemAvailable field in this kernel's `/sys/devices/system/node/node0/meminfo`; node0 FilePages was only 209 MiB idle.
- Visible VRAM per card: 17,163,091,968 B = **15.984375 GiB** (matches `results/host.json:14-15`). Idle VRAM used 8,331,264 B per card; no KFD process holds either card.
- Power caps now read 140 W (GPU0) and 115 W (GPU1); `run/cap_w` is 140. The controller re-applied GPU0 150→140 W at 2026-12-20T20:36:38 (`run/logs/forge.log`); `/var/lib/study/hw.log` logged root power 150 W for GPU0 at 20:34:53. GPU1 remained 115 W. Agents must not change caps.
- **PCIe width anomaly observed at idle 01:36:56 UTC:** GPU0 chain minimum x8 as before (`00:02.2` 8/8 max; `04:00.0` 8/16; `05:00.0`/`06:00.0` 16/16), but GPU1's root port `0000:00:03.0` and bridge `0000:07:00.0` read **x1/16** (endpoint `09:00.0` reports x16/16; `08:00.0` 16/16; all links 8.0 GT/s). T-140 read GPU1 x16 end-to-end at 11:38 UTC; the boot before the current one started 18:51:24 and the current one 20:34:30. Cause is **not known** (guess: idle link-width downshift or a retrain at boot; not verified under load). This is a read-only observation for the owner and T-137/T-141: verify GPU1 width and copy rate in the post-HALT bounded query; a startup admission check should read widths while the card is actually under load (or record both idle and active values).
- `vm.compaction_proactiveness` = 20 (kernel default).

## 3. Existing observed numbers on this rig (files/lines)

From `run/logs/baseline/baseline-0-server.log` (build `7e7ba3f0af2f`, `G9_RSPLIT=0,1`, `G9_KV_HOST=1`, ctx 196608, `--mtp auto`, `--mtp-file` 12-07 head; 2026-12-19):

| line | text | meaning |
|---:|---|---|
| 4 | `fit: weights 13.7 GB + buffers 3.2 GB + KV 1 KiB a token x 196608 tokens: 17.1 of 17.1 GB free (most that fits: --ctx 247808)` | fit.cpp prediction for one rank's device free; see §4 |
| 7,13 | `weights: 555 matrices + 325 arrays, 12.31 GB on the device` | trunk weights per rank (printed once per rank; 12.31 GB each) |
| 8,14 | `qwen4: n-gram table ... 11.52 GB (host mmap)` | PLE table, printed once per rank, one shared file mapping (file 2, 11,520,258,240 B) |
| 9,15 | `weights: 19 matrices + 11 arrays, 0.47 GB on the device` | MTP head weights per rank |
| 11,17,19 | `qwen4: host KV: 2.8 GB host RAM a slot (196608 ctx), VRAM ring 4096 rows + 12288 cached blocks a layer` | host KV per rank per slot; 2.8 GB = 2.76824064 GB each, 5.536 GB = 5.156 GiB for the pair |
| 20 | `g9-server: warm-up prefill 2.37 s` | one warmup exercise ran before the print |
| 21 | `g9-server: VRAM 15.0 of 17.2 GB in use` | one card's `hipMemGetInfo` after load+warmup: 15.0 GB used = 13.970 GiB; total 17,163,091,968 B = 17.163 GB printed 17.2; free = 2.163 GB = 2.015 GiB |

`results/host.json:2,6,14-15,27-28`: written 2026-12-19T23:38:59Z; node 0 free 62,723 MB = 61.25 GiB, node0 size 64,060 MB (numactl units; `/sys` total 65,547,948 kB = 62.511 GiB); visible VRAM 15.984 GiB/card; BDFs 0000:06:00.0 (hip 0) and 0000:09:00.0 (hip 1).

Caveats on line 21: `print_vram_use` calls `device_free_bytes()` on the **current HIP device only** (`fit.cpp:270-274`, `device.hip:5-9`) and is called once (`g9-server.cpp:2578`). In the baseline run `G9_RSPLIT=0,1`, so it reports the rank-0 card (`qwen35.hip:2406,2701`; row split sets current device back to `dev[0]`). `/metrics` also calls `hipMemGetInfo` once without switching devices (`g9-server.cpp:2725-2729`), so it reports only the current card too. The other card's VRAM is not independently observed in the baseline log; for a live measurement read `/sys/class/drm/card0/device/mem_info_vram_used` and `card1` (present on this rig) or switch devices in a HIP helper. Also, current release config is `G9_RSPLIT=1,0` (`hg9/config.json`), which swaps which card is rank 0, and trunk `fb5aa18` adds T-112's two pinned staging buffers (host only, `upload.h:18-32`; VRAM unchanged).

Prior host observation while the owner's release-config server ran at 10:05 UTC (`docs/directive.md:73`, citing `/proc/16471` and node0 meminfo): node0 MemFree 26,040,484 kB = 24.83 GiB and PID 16471 VmRSS 28,583,772 kB = 27.26 GiB. That server held both cards from 09:35:20 to 10:15:09 (`docs/directive.md:75`) but no smaps/VmPin breakdown was taken; it shows the live host footprint is far larger than pinned host KV alone (file-backed mappings of the model files and/or checkpoints are in that RSS — must be split with smaps).

## 4. Source-derived ledger for the current release config (derived, NOT observed)

All numbers below are computed from source at trunk `fb5aa18`; they must be confirmed by the live run.

### 4.1 fit.cpp's prediction and why it differs

fit.cpp (unchanged since `7e7ba3f0`; `git -C run/engine diff 7e7ba3f0 fb5aa18 -- src/core/fit.cpp` empty):
- Calls `fit_qwen` with the full `c0` config (`fit.cpp:39-41,112`) and only subtracts half of `output.weight`, trunk `_exps.weight`, and trunk `attn_output`/`ssm_out` weights when `G9_RSPLIT` is set (`fit.cpp:114-123`). It never calls `rs_config` (`tsplit.inc:463-470`), so per-token KV, state, chunk row, `FW`, and QSA sizes use full `n_head=16`, `n_head_kv=2`, `ssm_v_heads=32`, `ssm_inner=4096` instead of the rank halves (`qwen4exp` metadata: 41 blocks, 40 trunk = 30 GDN + 10 attention; row-split rank config halves all five).
- With `G9_KV_HOST=1` it subtracts the whole K/V per-token term and re-adds only QSA pooled-index terms, which is why the log prints `KV 1 KiB a token` (`fit.cpp:69-70,78-82`): 11×128×2/4 + 64×4/4 + 8/4 + 16×4 = 834 B/token.
- The VRAM ring/cache term `host_slot` (`fit.cpp:82`) uses `H=2048` hardcoded (`fit.cpp:75`; `qsa_half` is 2048 at `G9_PCHUNK` default but 2072 at 2048, `qwen4_qsa.inc:542-546`), `S` defaults to 8192 (`fit.cpp:77`) instead of `qsa_slots()` = max(8192, NMAX×512) = **12288** (`qwen4_qsa.inc:547`; the baseline log prints 12288), and full `n_head_kv=2` instead of rank 1. It is charged into `p.per_slot`/device buffers, not host memory.
- `p.per_slot` counts `state × (1 + ckpt_per_slot)` VRAM checkpoints (`fit.cpp:88`, `ckpt_per_slot=4` at 1 slot from `g9-server.cpp:2565`). In row split, `state_regions()` adds the peer rank with its stream `s` set (`qwen35.hip:4064-4065`), so `CheckpointStore` forces `n_vram_=0` (`ckpt.cpp:10`) and all checkpoints go to host pinned memory; the fit charges 4 copies in VRAM that are never there.
- It omits PLE (`fit.cpp:51` skips it), omits the n_ctx-row host KV arrays, omits host checkpoints, page tables, node-0/KFD/TTM, and compares against `device_free_bytes()` (`fit.cpp:100`; `device.hip:5-9`).

Predicted: weights 13.7 GB + buffers 3.2 GB + KV ~0.2 GB = 17.1 GB of 17.1 GB free. Observed baseline used: 15.0 GB of 17.2 GB (13.97 GiB) → fit overpredicts used VRAM by ~2.1 GB (1.96 GiB) while reporting only ~0.2 GB KV; the real host charge is ~6+ GiB (see below), not zero.

### 4.2 Derived per-card VRAM ledger (row split, 1 slot, ctx 196608, f16 KV, G9_KV_HOST=1)

| component | bytes / size | source |
|---|---|---|
| trunk weights per rank | 12.31 GB (observed log line 7,13) | same tensor shapes per rank via `rs_slice` (`tsplit.inc:436-451`) |
| MTP head weights per rank | 0.47 GB (observed log line 9,15) | 12-07 head, Q8_0 experts/attn_output row-split (`tsplit.inc:429-435`) |
| VRAM KV, all 11 attention layers (10 trunk + blk.40) | `11 × 2 × (2·2048 + 4·12288) rows × 1 kv_head × 512 B = 599,785,472 B = 0.5998 GB (0.5586 GiB)` | `qsa_kv_rows` `qwen4_qsa.inc:558-560` = 53,248 rows/layer; alloc `qwen35.hip:2542-2550`; K+V and rank half `tsplit.inc:463-470`; f16 row `kv_rb_=2·head_dim` `qwen35.hip:2528` |
| GDN state per rank | `30 × (16·128·128·4 + 4096·3·4·2) = 34,406,400 B = 0.0344 GB` | alloc `qwen35.hip:2552-2553`; rank half heads/inner |
| logits buffer | `NB 1024 × vocab 248,320 × 4 = 1,017,118,720 B = 1.017 GB (0.947 GiB)` | `qwen35.hip:2602`, NB=max(NMAX,BMAX,pm=1024) `qwen35.hip:2574`; not separately counted by fit (MISC is 384 MiB) |
| QSA indexer caches (derived) | `ik_`: 11×4096×128×2 = 11.53 MB; `ip_`: 11×49,153×128×2 = 138.4 MB | `qwen4_qsa.inc:578-584` |
| other scratch / MoE rows / TsComm device stg / attention partials / runtime | **remainder** ≈ 15.0 − 12.31 − 0.47 − 0.600 − 0.034 − 1.017 = **0.569 GB** (before subtracting ik_/ip_ and other buffers); use live `mem_info_vram_used` per card to name it | remainder named, not guessed; some listed scratch above is inside it |
| **observed used (baseline run, one card)** | **15.0 GB = 13.970 GiB of 17.163 GB (15.984 GiB)** | `baseline-0-server.log:21`; total `mem_info_vram_total=17163091968` |
| free vs visible 15.984 GiB | **2.015 GiB** (log-rounded 2.05 GiB against 17.2) | 15.984 − 13.970 = 2.014 GiB |
| growth cap 0.8 GiB/card | allows up to **14.770 GiB** used; current ~13.97 GiB leaves ~0.80 GiB to the cap | `docs/directive.md:31,73` |
| v4 `down_inject` padding (VRAM only) | 41.78 MB/card | `reviews/ADJUDICATION.md` 22; directive line 31 |
| future SPEC-01/T-115 device embed table | +272.8 MiB/card, not in current config | directive line 31/73 |

The current release config (`G9_RSPLIT=1,0`, trunk `fb5aa18`) has not been run in this ticket; T-112 changes host staging only (`upload.h:18-32`), and rank swap does not change the formulas above, but per-card VRAM must still be measured on both cards.

### 4.3 Derived node-0 host ledger (one 196K slot)

| component | bytes / size | disposition | source |
|---|---|---|---|
| PLE n-gram table | 11,520,258,240 B = 11.520 GB = **10.729 GiB** (file 2) | read-only `MAP_SHARED` file mmap (`gguf_file.cpp:30-38,68`); resident pages are page cache, not pinned; touch pattern `madvise(WILLNEED)` 16 rows/token (`qwen4_host.inc:423-427,439-451`); mapping size 10.729 GiB, resident Rss unknown until smaps | `run/models.json` main2 bytes; `baseline-0-server.log:10`; `qwen35.hip:2523` |
| host KV (both ranks, 1 slot) | per rank `11 × 196,608 × (2·1·512 + 128·2) = 2,768,240,640 B = 2.768 GB (2.578 GiB)`; pair = **5,536,481,280 B = 5.536 GB = 5.156 GiB** | `hipHostMallocDefault` (pinned) when `g9_pinned_room() ≥ n + 1536 MiB`, else mmap+`hipHostRegister` counted movable and logged (`qwen4_qsa.inc:610-629`); per layer K, V, raw-key ring (`qwen4_qsa.inc:636-652`); **pinned vs movable not yet measured** | `baseline-0-server.log:13,19`; `qwen4_qsa.inc:541-548,558-560,636-652` |
| checkpoints | host budget = `4 GiB / n_slots` = **4 GiB** for 1 slot; row split `n_vram_=0`, host pinned lazily (`ckpt.cpp:10,51-62`); derived bytes per checkpoint = 2 ranks × [30×(1,048,576+98,304) + 32,768 + 589,824] = **70,057,984 B = 66.81 MiB** → budget allows up to 61 checkpoints | actual bytes = count × 66.81 MiB, must be measured after warmup + pp2048 + 128-decode; pool cap is not preallocated | `g9-server.cpp:431-434`; `qwen35.hip:2552-2553,2617,2630-2632,4055-4067`; `ckpt.cpp:8-16,51-62` |
| TsComm pinned host all-reduce buffers | rbuf 2,097,152 + rflg 16,384 + lbuf 33,554,432 + lflg 524,288 + buf 4,194,304 + flags 4,096 + err 64 = **40,390,720 B = 38.5 MiB** | `hipHostMalloc` coherent/portable/mapped at construction (`tsplit.inc:258-273`) | `tsplit.inc:219-273` |
| T-112 MTP upload staging | pair of pinned buffers per rank: `2 × max(24,1024) × 2048 × 4 = 16,777,216 B` per rank; if both ranks allocate = 33.55 MB = 32.0 MiB | pinned host only (`upload.h:18-32`; `qwen35.hip:4282-4287`) | `qwen35.hip:4282-4287`, `upload.h:18-32` |
| page tables | ~2 MiB per GiB registered host memory (HELIOS estimate) | for ~9.23 GiB (host KV + 4 GiB ckpt + TsComm + staging) ≈ 18 MiB; node0 PageTables idle 5.16 MiB; delta at runtime | `sources/helios/architecture-spec.md:28,236,264` |
| node-0 headroom | idle MemFree 61.148 GiB − plan cap 51.7746 GiB = **9.374 GiB**; charged host KV + full 4 GiB checkpoint budget + TsComm + staging = 5.156 + 4.000 + 0.038 + 0.031 = 9.225 GiB, leaving **0.149 GiB** for page tables before the cap (if the cap is applied as host_total over free headroom; note the HELIOS cap is a total-host cap, not a free-delta cap) | PLE 10.729 GiB as named-mmap page cache is *not* pinned but would move node0 free heavily when resident; earlier owner server node0 free 24.83 GiB and VmRSS 27.26 GiB (`docs/directive.md:73`) | `results/host.json:6`; `sources/helios/architecture-spec.md:28,74`; directive line 31/73 |

Sum check against the ticket's 19.89 GiB minimum charge: PLE 10.73 + host KV 5.16 + checkpoints 4.00 = 19.89 GiB before page tables (`docs/directive.md:31,73`). With 9.37 GiB free headroom over the 51.77 GiB cap today, the PLE treatment (resident/charged vs named-mmap page cache) and actual checkpoint bytes are the two decisions the live run must settle.

## 5. Comparison to spec v1 (14.2 GiB/card, 55 GiB) and fit.cpp

- Spec v1 said base uses 14.2 GiB/card and node 0 has ~55 GiB free (`git show f3adf30:docs/spec.md:88`; overruled in `docs/decisions.md:171,383`). Current measured facts: visible VRAM is 15.984 GiB/card (`results/host.json:14-15,27-28`; sysfs total 17,163,091,968 B); baseline server used **13.97 GiB** (not 14.2) with **2.01 GiB** free against visible; node 0 is **61.15 GiB** free today (61.25 GiB at kickoff, not 55; the 55.7746 GiB is the HELIOS sampled "upper available" in `sources/helios/architecture-spec.md:74`, whose plan cap is 51.7746 GiB). Current docs v2 already carry 13.97/15.984 and 61.25/51.77 (`docs/spec.md:156-160`).
- fit.cpp wrong: predicted 17.1 GB of 17.1 GB (would fail ctx 196608 if truthful, says most that fits 247808), actual 15.0 of 17.2 GB; predicted zero host charge, actual has 10.73 GiB PLE map + 5.16 GiB pinned host KV + up to 4 GiB host checkpoint pool + exchange/staging/page tables. KV_SLOTS actual 12288 vs fit 8192; rank KV heads actual 1 vs fit 2; row-split state/row/buffer sizes use full c0; checkpoints counted in VRAM though row split puts them in host RAM; no node-0 cap, KFD/TTM or page-table check.

## 6. Not measured (blocked by HALT; needed to close T-142)

1. Per-card VRAM used/free on **both** cards while the release-config server holds the GPUs (use `/sys/class/drm/card0/device/mem_info_vram_used` and `card1`, or `hipMemGetInfo` after `hipSetDevice(0/1)`; `/metrics` and `print_vram_use` only print the current device).
2. `/proc/<pid>/status` VmRSS/VmPin/Threads and `/proc/<pid>/smaps_rollup` Pss/Rss at load, after warmup, after pp2048, after 128-token decode; smaps ranges for the two GGUF file mappings (PLE file2 11,520,258,240 B; main file1 24,719,106,144 B) vs anonymous space (hipHostMalloc host KV, checkpoints, TsComm, staging) and page count per checkpoint; confirm no "movable memory" host-KV warning.
3. Node-0 MemFree/MemUsed/FilePages/AnonPages/PageTables delta before server, at load, after warmup, after pp2048, after 128-decode, after exit; headroom vs 51.7746 GiB cap.
4. KFD `/sys/class/kfd/kfd/proc/<pid>/stats_*/evicted_ms` (and page_in/page_out/faults) before, during, after; peak hwmon edge/junction/mem/power along the run; stop at 77/82/92 C.
5. Warmup + one pp2048 + one 128-token decode, one slot, ctx 196608, `G9_RSPLIT=1,0`, `G9_KV_HOST=1`, under `hg9 gpu --max 300` only; no allocation/slot changes; stop on heat.

### Exact post-HALT recipe for the follow-up

Only after the owner clears HALT, runs the recovery sequence, and the bounded `./hg9 gpu --max 120` query passes (`docs/directive.md:9,109`):
- Build/use the release `g9-server` (`run/engine/build/bin/g9-server` or `run/builds/<trunk>`), launch it through `hg9 gpu --max 300` with `run/engine/hg9/config.json` env and args plus `--mtp-file "$(python3 -c 'import json;print(json.load(open("run/models.json"))["files"]["mtp"]["path"])')"`, `--host 127.0.0.1 --port 18080 --alias hg9 --ctx 196608 --slots 1`, in the background of one bash script so the lease owns it; do not leave it running.
- Snapshot node0 meminfo, `/proc/meminfo`, DRM `mem_info_vram_used/total` for card0 and card1, `/proc/$pid/status`, `smaps_rollup`, `smaps` mapping summary, `find /sys/class/kfd/kfd/proc/$pid -name evicted_ms -exec ...`, hwmon temps at: before start; after `/health` returns (model loaded, before requests); after a short warmup chat; after a ~2K prompt (bench pp2048 prompt); after a 128-token greedy decode. Sample hwmon and KFD stats at 1 Hz throughout.
- Server stderr to a log; use `/metrics` only as a secondary check (it reports one device). Compute deltas and write them into this file.
- Stop immediately if any temp reaches 77 (mem) / 82 (edge) / 92 (junction) C, if the server exits, or any kernel GPU error appears; do not restart on a trip.

## 7. Owner / follow-up notes

- GPU1's link width read x1 on root port 00:03.0 and bridge 07:00.0 at 01:36:56 UTC idle (GPU0 still min x8). Re-check under load during the bounded query; T-137 startup admission must not assume x16 without reading it while the card is active (and must handle dynamic-width idle behavior if that is what this is).
- `/metrics` `ruby_vram_used_bytes` and `print_vram_use` are single-card (current device) readings; a both-card ledger gate needs DRM sysfs or per-device `hipMemGetInfo`.
- Append the requested measurement once the owner clears HALT; this file currently satisfies only the CPU-only evidence portion of the acceptance.

## 8. T-180 recheck — 2026-12-21T02:16Z (blocked by HALT)

**Status: BLOCKED.** `/var/lib/study/HALT` still exists (`-rw-r--r-- 1 root root 49 Dec 20 05:11`, content `2026-12-20T05:11:53Z 0000:09:00.0 mem unreadable`) at 02:16:12Z and 02:17:22Z. No `hg9` command, GPU lease, `g9-server`, or model load was run by T-180. The live items in §6 remain **not measured**. Since T-142's 01:36:56Z snapshot, the only material change is a large reclaimable page cache on node 0 (and node 1), plus the always-present GPU1 x1 idle link width.

### 8.1 Raw CPU-only snapshot 2026-12-21T02:16:12Z (full text `/tmp/T180_snapshot.txt`)

```
$ date -u; uptime; who -b
Mon Dec 21 02:16:12 AM UTC 2026
 02:16:12 up  5:41,  0 users,  load average: 7.29, 6.45, 8.09
         system boot  2026-12-20 20:34
$ ls -l /var/lib/study/HALT; cat /var/lib/study/HALT
-rw-r--r-- 1 root root 49 Dec 20 05:11 /var/lib/study/HALT
2026-12-20T05:11:53Z 0000:09:00.0 mem unreadable
$ systemctl is-active mi25-watchdog
active
$ cat run/gpu.want; ls -l run/gpu.lease.json
gate DEC-01ls: cannot access 'run/gpu.lease.json': No such file or directory
$ ls -A /sys/class/kfd/kfd/proc | wc -l
0
$ tail -3 run/gpu-hours.jsonl
{"t": "2026-12-20T02:01:21+00:00", "label": "gate HOST-01", "s": 416.0, "agent": null}
{"t": "2026-12-20T02:14:16+00:00", "label": "gate CFG-06", "s": 756.4, "agent": null}
{"t": "2026-12-20T05:11:54+00:00", "label": "gate CFG-06", "s": 184.3, "agent": null}
$ tail -2 run/logs/owner-recovery.log
2026-12-20T05:08:49Z archived /var/lib/study/HALT -> /var/lib/study/HALT.cleared-20261220T050849Z
2026-12-20T05:08:55Z hg9-campaign.service is active
$ journalctl --list-boots | tail -2
 -1 521970f6bc3a4d428e05d4595849826b Sun 2026-12-20 18:51:24 UTC Sun 2026-12-20 20:30:12 UTC
  0 bd1d73e29be34aa0949a20ac95533cb4 Sun 2026-12-20 20:34:30 UTC Mon 2026-12-21 02:16:12 UTC
$ cat /sys/devices/system/node/node0/meminfo (selected)
Node 0 MemTotal:       65547948 kB
Node 0 MemFree:         6766088 kB
Node 0 MemUsed:        58781860 kB
Node 0 Inactive(file): 56662492 kB
Node 0 FilePages:      57015364 kB
Node 0 AnonPages:        553272 kB
Node 0 PageTables:        11188 kB
Node 0 Unevictable:        8444 kB
Node 0 Mlocked:            8444 kB
$ /proc/meminfo (selected)
MemTotal:       127401640 kB
MemFree:         7509344 kB
MemAvailable:   121014780 kB
Unevictable:        8828 kB
Mlocked:            8828 kB
PageTables:        65404 kB
$ for c in /sys/class/drm/card{0,1}/device/mem_info_vram_{used,total}; ...
/sys/class/drm/card0/device/mem_info_vram_used 8331264
/sys/class/drm/card0/device/mem_info_vram_total 17163091968
/sys/class/drm/card1/device/mem_info_vram_used 8331264
/sys/class/drm/card1/device/mem_info_vram_total 17163091968
$ hwmon
0000:06:00.0 hwmon3 temp1_input=15000 temp2_input=15000 temp3_input=18000 power1_cap=140000000 power1_input=3000000 pwm1=24 fan1_input=0
0000:09:00.0 hwmon4 temp1_input=15000 temp2_input=15000 temp3_input=19000 power1_cap=115000000 power1_input=4000000 pwm1=24 fan1_input=0
$ pcie chain width/speed
0000:00:02.2 speed=8.0 GT/s PCIe width=8/8
0000:04:00.0 speed=8.0 GT/s PCIe width=8/16
0000:05:00.0 speed=8.0 GT/s PCIe width=16/16
0000:06:00.0 speed=8.0 GT/s PCIe width=16/16
0000:00:03.0 speed=8.0 GT/s PCIe width=1/16
0000:07:00.0 speed=8.0 GT/s PCIe width=1/16
0000:08:00.0 speed=8.0 GT/s PCIe width=16/16
0000:09:00.0 speed=8.0 GT/s PCIe width=16/16
```

### 8.2 Deltas since 01:36:56Z and consequences for the live run

| item | 01:36:56Z (T-142) | 02:16:12Z (T-180) | interpretation |
|---|---:|---:|---|
| node0 MemFree | 64,118,748 kB = 61.148 GiB | 6,766,088 kB = **6.453 GiB** | raw MemFree fell 54.70 GiB |
| node0 MemUsed | 1,429,200 kB = 1.363 GiB | 58,781,860 kB = **56.059 GiB** | mostly reclaimable page cache |
| node0 FilePages | 214,316 kB = 0.204 GiB | 57,015,364 kB = **54.374 GiB** | +54.17 GiB; MemFree + FilePages = 60.83 GiB, close to the earlier 61.15 GiB free |
| node0 PageTables | 5,288 kB = 5.16 MiB | 11,188 kB = 10.93 MiB | other agents' processes/builds, not a GPU server (none exists) |
| machine MemAvailable | 122,379,656 kB = 116.710 GiB | 121,014,780 kB = 115.41 GiB | still reclaimable; no allocation failure |
| visible VRAM/card | 17,163,091,968 B = 15.984 GiB | same | unchanged |
| idle VRAM used/card | 8,331,264 B | 8,331,264 B | unchanged; KFD proc empty |
| GPU1 min link width (idle) | x1/16 on 00:03.0 and 07:00.0 | x1/16 on 00:03.0 and 07:00.0 | anomaly persists idle; must be measured under load |
| GPU0 min link width | x8 (00:02.2) | x8 (00:02.2) | unchanged |
| temps edge/junction/mem | 14/15/17 C, 13/14/17 C | 15/15/18 C, 15/15/19 C | cool |
| caps | 140 W, 115 W | 140 W, 115 W | unchanged; `run/cap_w`=140 |

`fincore` at 02:16:41Z shows the node-0 page cache is dominated by the concurrent T-122 quant candidate:

```
$ fincore run/models/T-122/T-122-hc-up-q6k.gguf main-00001 main-00002
  RES   PAGES  SIZE FILE
32.7G 8563662 33.7G /home/user/helios900/helios-g9/run/models/T-122/T-122-hc-up-q6k.gguf
 13.9M    3551   23G /home/user/models/qwen4-udq4/UD-Q4_K_XL/Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf
 256K      64 10.7G /home/user/models/qwen4-udq4/UD-Q4_K_XL/Qwen4-35B-A3B-UD-Q4_K_XL-00002-of-00002.gguf
```

- **Consequence for the cap arithmetic:** raw `node0 MemFree - 51.7746353 GiB = -45.32 GiB` at 02:16Z is an artifact of reclaimable page cache (Inactive(file) 54.04 GiB), not a pinned host allocation. `MemFree + FilePages = 60.83 GiB` is still above the HELIOS measured upper-available sample 55.7746 GiB (`sources/helios/architecture-spec.md:74,240`), whose plan cap remains 51.7746353 GiB. The live measurement must take its baseline immediately before server start and report **both** raw MemFree and reclaimable FilePages/page-cache, and should express the server's charge as deltas from that baseline plus pinned VmPin; comparing absolute MemFree to the cap while other agents fill page cache would falsely fail T-137 admission.
- The concurrent T-122/T-123 quant files and builds also make the machine non-idle (load average ~7-9); HALT still forbids any GPU job, so this snapshot is read-only and no `hg9`/HIP process was started.
- `run/engine/build/bin/g9-server` does not exist (no build in the main checkout). `run/builds/fb5aa18e6e6f/bin/g9-server` exists (109,894,416 B, mtime 2026-12-20 05:14); `run/release/current -> green-0001-CFG-01` is commit `e02a9b25d433`, not `fb5aa18`. The post-HALT recipe must therefore use `run/builds/fb5aa18e6e6f/bin/g9-server` for trunk `fb5aa18` + T-112, or build the current trunk first.
- Source arithmetic rechecked with Python at 02:16Z from `fb5aa18`: PLE 11,520,258,240 B = 10.7291 GiB; host KV 11 layers × (2·196,608·512 + 196,608·256) = 2,768,240,640 B/rank = 5.5365 GB pair = 5.15625 GiB; VRAM KV 11 × 2 × (2·2048 + 4·12288) × 1 × 512 B = 599,785,472 B (0.5586 GiB; 600,326,144 B if `qsa_half=2072`); logits 1,017,118,720 B = 0.9473 GiB; checkpoint = 2 × 35,028,992 B = 70,057,984 B = 66.8125 MiB, so 4 GiB budget = 61 checkpoints. `fit.cpp:97` also overwrites the earlier `p.fixed +=` QSA term at line 79 rather than adding to it (in addition to the bugs in §4.1).
