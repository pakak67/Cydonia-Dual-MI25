# Hardware health and HALT/sensor audit — T-140

Audit time: **2026-12-20T11:35–11:39Z** (fresh snapshot at 11:38:44Z).  
Host boot: **2026-12-20T09:31:48Z** (`who -b` 09:31; uptime 2 h 03 m at 11:35Z).  
Kernel: `7.0.0-48-generic #48-Ubuntu SMP PREEMPT_DYNAMIC`.

**Scope:** read-only host audit. **No GPU lease was taken, no `hg9 gpu`, no
`rocminfo`/HIP query, no model was loaded, and HALT was not touched or removed.**
`run/gpu.lease.json` is absent; `run/gpu-hours.jsonl` ends at the 05:11:54Z
`gate CFG-06` entry; `run/gpu.want` is `gate DEC-01`. The only fresh reads were
files, systemd/journal, and read-only sysfs.

This revision supersedes the earlier 05:02/05:15Z audit of this file. The
current HALT is **05:11:53Z**, not the 02:03:32Z HALT in the ticket's initial
description. The history of all four HALT writes is kept below.

## Expectation before the 11:38Z read

Expected, from the files and prior logs: HALT still latched with
`2026-12-20T05:11:53Z 0000:09:00.0 mem unreadable`; `mi25-watchdog` active;
`study-halt-on-boot` disabled; campaign `thermal_trips=3`, `reboots=1`,
`gpu_halt` set and `gpu_dead` empty; `run/cap_w=140`; both cards bound on
`amdgpu` after the 09:31 boot with readable idle sensors; GPU0's minimum
upstream width x8 (platform root-port max x8); GPU1's root-port width x16 again
(the 05:02 audit had found it downgraded to x8).

Outcomes would mean:

- **Sensors readable at idle + both cards bound** → host recovered after the
  09:31 boot, but does **not** prove the 05:11 mem-unreadable fault is gone.
- **GPU1 root port back at 16/16** → the x8 downgrade seen at 05:02 was not
  permanent; still re-read after every boot. **Still x8** → the CFG-01
  x16/home-slot premise would remain broken.
- **Any missing card, driver unbind, unreadable sensor, or wrong root width** →
  safe-to-resume answer **NO** regardless of the other readings.

## Bottom line

- **Safe to resume GPU work now: NO.**
- **Owner HALT is still latched:** `/var/lib/study/HALT` =
  `2026-12-20T05:11:53Z 0000:09:00.0 mem unreadable` (mtime
  `2026-12-20 05:11:53.470176076 +0000`, 49 bytes).
  `mi25-watchdog.service` is **active** (since `Sun 2026-12-20 09:33:56 UTC`);
  `study-halt-on-boot.service` is **disabled**.
- **Both cards are present and bound now:** `0000:06:00.0` and `0000:09:00.0`
  on `/sys/bus/pci/drivers/amdgpu`, both NUMA node 0
  (`local_cpulist=0-11,24-35`), `/dev/dri/renderD128` and `renderD129` exist,
  KFD created two `1002:6860` devices in the current boot, and
  `/sys/class/kfd/kfd/proc` is empty (no current GPU holder; owner
  `g9-demo.service` stopped at 10:15:09Z).
- **Current sensors are readable and cool:** at 11:38:44Z
  `0000:06:00.0` edge/junction/mem = 22/24/24 °C and `0000:09:00.0` =
  23/28/26 °C. Watchdog `temps.log` over the last 15 minutes shows a tight
  idle spread (edge 21–24, junction 23–29, mem 24–26 °C).
- **Root-port widths currently match the expected 8/16:** GPU0's upstream
  minimum is x8 (`0000:00:02.2` 8/8 max; `04:00.0` 8/16; `05:00.0` 16/16;
  endpoint `06:00.0` 16/16). GPU1 is x16 end-to-end (`00:03.0`, `07:00.0`,
  `08:00.0`, `09:00.0` all 16/16). All links are 8.0 GT/s PCIe (Gen3).
  Endpoints advertise x16 even where the upstream port is x8; the minimum
  width along the upstream chain counts.
- **Cap is inconsistent across sources, and both cards are currently at 115 W:**
  `run/cap_w=140`; `results/host.json` recorded 150 W base / 260 W max at
  23:39Z; current hwmon `power1_cap=115000000` (115 W) on both cards. The
  owner's `g9-demo.service` ran `hg9-root power-cap 0000:06:00.0 115` and
  `0000:09:00.0 115` at 09:35:20Z. Agents must not change caps; the owner must
  verify/restore the intended cap before any rate measurement.
- **Reboot counters disagree:** campaign counter `reboots=1` (max 2 in
  `config.env`), while the root helper `/var/lib/hg9/reboots` reads `2`
  (mtime 05:19:50Z, after a helper reboot at 05:19:50Z). Owner recovery
  reconciles the helper file to the campaign count.
- **HALT cause is a GPU reset, not heat:** the 05:11:53Z latch says
  `0000:09:00.0 mem unreadable` after the CFG-06 trunk-arm crash at 05:11:34Z
  (illegal memory access in the pageable MTP upload, `qwen35.hip:4275`), which
  caused card-09's `VM_L2_PROTECTION_FAULT_STATUS:0x008013BB` and resets on
  both cards with `VRAM is lost`, `smu firmware loading failed`, `ret=-22`.
  Card 09 also faulted twice later in owner row-split runs (08:42:02Z and
  09:23:40Z) while HALT stayed latched.
- **Open risk:** the card-09 row-split fault cluster is unresolved (T-174,
  done CPU-only; T-112 hotfix `fb5aa18` is an owner hotfix, not gate-measured).
  Idle sensor readability does not clear that risk.

## Current raw state (11:38:44Z)

```text
$ date -u +%FT%TZ
2026-12-20T11:38:44Z

$ cat /var/lib/study/HALT
2026-12-20T05:11:53Z 0000:09:00.0 mem unreadable

$ stat -c '%y %s %n' /var/lib/study/HALT
2026-12-20 05:11:53.470176076 +0000 49 /var/lib/study/HALT

$ ls -l /var/lib/study/HALT*
-rw-r--r-- 1 root root 49 Dec 20 05:11 /var/lib/study/HALT
-rw-r--r-- 1 root root 49 Dec 19 20:33 /var/lib/study/HALT.cleared-20261219T210813Z
-rw-r--r-- 1 root root 52 Dec 20 02:03 /var/lib/study/HALT.cleared-20261220T050849Z

$ cat /var/lib/study/HALT.cleared-20261219T210813Z
2026-12-19T10:21:09Z 0000:09:00.0 mem unreadable
$ cat /var/lib/study/HALT.cleared-20261220T050849Z
2026-12-20T02:03:32Z 0000:09:00.0 mem 100 C >= 85 C

$ systemctl is-active mi25-watchdog
active
$ systemctl show mi25-watchdog -p ActiveState -p ExecMainStartTimestamp
ActiveState=active
ExecMainStartTimestamp=Sun 2026-12-20 09:33:56 UTC
$ systemctl is-enabled study-halt-on-boot.service mi25-watchdog.service
disabled
enabled

$ cat /home/user/helios900/helios-g9/run/cap_w
140

$ cat /var/lib/hg9/reboots
2

$ python3 -c 'import json;d=json.load(open(".../run/state/campaign.json"));print(d["counters"]);print(d["flags"])'
counters: gated=12 thermal_trips=3 reboots=1 accepted=2 ticket_no=179 orchestrations=1
flags: seeded=1 gpu_halt="2026-12-20T05:11:53Z 0000:09:00.0 mem unreadable. All GPU work waits until you remove /var/lib/study/HALT" gpu_dead="" orch_at=12
trunk: fb5aa18e6e6f841242c2d4e45f811b839143a35c

$ for b in 0000:06:00.0 0000:09:00.0; do
    printf '%s -> %s numa=%s local_cpulist=%s\n' "$b" \
      "$(readlink -f /sys/bus/pci/devices/$b/driver)" \
      "$(cat /sys/bus/pci/devices/$b/numa_node)" \
      "$(cat /sys/bus/pci/devices/$b/local_cpulist)"; done
0000:06:00.0 -> /sys/bus/pci/drivers/amdgpu numa=0 local_cpulist=0-11,24-35
0000:09:00.0 -> /sys/bus/pci/drivers/amdgpu numa=0 local_cpulist=0-11,24-35

$ for b in 0000:06:00.0 0000:09:00.0; do h=$(ls -d /sys/bus/pci/devices/$b/hwmon/hwmon*|head -1);
    printf '%s %s' "$b" "$(basename "$h")";
    for t in "$h"/temp*_input; do printf ' %s=%s' "$(cat "${t%_input}_label")" "$(cat "$t")"; done;
    printf ' cap=%s maxcap=%s power1=%s pwm1=%s fan1=%s\n' \
      "$(cat "$h/power1_cap")" "$(cat "$h/power1_cap_max")" \
      "$(cat "$h/power1_input")" "$(cat "$h/pwm1")" "$(cat "$h/fan1_input")"; done
0000:06:00.0 hwmon3 edge=22000 junction=24000 mem=24000 cap=115000000 maxcap=260000000 power1=25000000 pwm1=24 fan1=0
0000:09:00.0 hwmon4 edge=23000 junction=28000 mem=26000 cap=115000000 maxcap=260000000 power1=33000000 pwm1=24 fan1=0

$ cat /sys/module/amdgpu/parameters/runpm
-1
$ cat /sys/module/amdgpu/parameters/ppfeaturemask /sys/module/amdgpu/parameters/aspm /sys/module/amdgpu/parameters/mes
0xfff7bfff
-1
0
$ for b in 0000:06:00.0 0000:09:00.0; do printf '%s power/control=%s runtime_status=%s runtime_enabled=%s\n' \
    "$b" "$(cat /sys/bus/pci/devices/$b/power/control)" \
    "$(cat /sys/bus/pci/devices/$b/power/runtime_status)" \
    "$(cat /sys/bus/pci/devices/$b/power/runtime_enabled)"; done
0000:06:00.0 power/control=on runtime_status=active runtime_enabled=forbidden
0000:09:00.0 power/control=on runtime_status=active runtime_enabled=forbidden

$ ls -la /home/user/helios900/helios-g9/run/gpu.lease.json
ls: cannot access '/home/user/helios900/helios-g9/run/gpu.lease.json': No such file or directory
$ cat /home/user/helios900/helios-g9/run/gpu.want
gate DEC-01
$ tail -3 /home/user/helios900/helios-g9/run/gpu-hours.jsonl
{"t": "2026-12-20T02:01:21+00:00", "label": "gate HOST-01", "s": 416.0, "agent": null}
{"t": "2026-12-20T02:14:16+00:00", "label": "gate CFG-06", "s": 756.4, "agent": null}
{"t": "2026-12-20T05:11:54+00:00", "label": "gate CFG-06", "s": 184.3, "agent": null}
$ ls -A /sys/class/kfd/kfd/proc
(empty)
```

Previous `results/host.json` snapshot (2026-12-19T23:38:59Z; lines 10–33, 52–57):
GPU0 `0000:06:00.0` path_width=8, GPU1 `0000:09:00.0` path_width=16, both
`path_gts=8.0`, `vbios=113-D0513300-C104`, `power_cap_w=150`,
`power_cap_max_w=260`, `runpm=-1`, `ppfeaturemask=0xfff7bfff`,
`gttsize=""`, `vm_fragment_size=-1`, `aspm=-1`, `mes=0`;
`results/host.json` sensors edge/junction/mem 16/17/20 and 16/18/21 °C.
Current `gartsize`, `gttsize`, `moverate`, `vramlimit` parameter reads are
`Permission denied` (root-only); `runpm` itself reads `-1`.

## Sensor readability and spread

Direct sysfs labels are `temp1_label=edge`, `temp2_label=junction`,
`temp3_label=mem` on the `amdgpu` hwmon devices (hwmon3 = `0000:06:00.0`,
hwmon4 = `0000:09:00.0`). All six inputs are readable now. `sensors` is not
installed on this host, so the raw sysfs reads above are the source.

Watchdog `/var/lib/study/temps.log` (active, ~15 s logging interval) over the
15 minutes ending 11:39Z (63 lines):

| Card | edge °C | junction °C | mem °C |
|---|---:|---:|---:|
| `0000:06:00.0` | 21–22 | 23–24 | 24–25 |
| `0000:09:00.0` | 22–24 | 28–29 | 25–26 |

Last 60 min spread is edge 21–23 / 22–24, junction 23–24 / 28–29, mem 24–25 /
25–26 °C. This is idle with no KFD holder. **Do not infer the earlier
mem-unreadable fault is gone from idle readability:** the watchdog recorded
`TRIP 0000:09:00.0 mem unreadable` at 10:21:09Z, 21:50:21Z, and 05:11:53Z
after resets; at 05:12:24–05:14:25Z the logged lines had no sensor values at
all, and after the 08:42 and 09:23 card-09 resets only card 06 reported until
the host reboot.

## Root-port widths (expected 8 for GPU0, 16 for GPU1)

Current read (11:38Z), root port → endpoint:

| BDF | Role | current/max width | current/max speed | Expected check |
|---|---|---:|---|---|
| `0000:00:02.2` | GPU0 root port | 8/8 | 8.0/8.0 GT/s | x8 platform max |
| `0000:04:00.0` | GPU0 bridge | 8/16 | 8.0/8.0 GT/s | upstream min x8 |
| `0000:05:00.0` | GPU0 bridge | 16/16 | 8.0/8.0 GT/s | |
| `0000:06:00.0` | GPU0 endpoint | 16/16 | 8.0/8.0 GT/s | endpoint advertises x16, lies |
| `0000:00:03.0` | GPU1 root port | 16/16 | 8.0/8.0 GT/s | **x16 OK** |
| `0000:07:00.0` | GPU1 bridge | 16/16 | 8.0/8.0 GT/s | |
| `0000:08:00.0` | GPU1 bridge | 16/16 | 8.0/8.0 GT/s | |
| `0000:09:00.0` | GPU1 endpoint | 16/16 | 8.0/8.0 GT/s | x16 OK |

**Check result: PASS for the expected 8/16** (GPU0 minimum upstream x8, GPU1
x16 end-to-end; all links 8.0 GT/s). Kernel boot also states:
`pci 0000:04:00.0: ... limited by 8.0 GT/s PCIe x8 link at 0000:00:02.2` and
the same limit for `0000:06:00.0`.

Historical link note: the 05:02Z audit (after the 02:03 resets and the 04:37
boot, before the 05:11 crash) found GPU1 root port `0000:00:03.0` and bridge
`0000:07:00.0` at x8 (max 16); read-only sysfs at 11:38Z after the 09:31 boot
reads x16 end-to-end. Re-read widths after every boot; endpoints alone report
x16 even when the upstream path is x8.

## HALT cause

The current HALT's immediate cause is **card 09's memory-temperature sensor
becoming unreadable during a GPU reset**, not a temperature threshold crossing:

1. Owner cleared the prior HALT at 05:08:49Z (`owner-recovery.log`); the
   controller restarted GPU work at 05:08:51Z (`forge.log:318`).
2. At 05:11:34Z the CFG-06 trunk arm hit an illegal memory access in the
   pageable MTP upload: `hipMemcpyAsync(mtpe_.p, up_rows(rows, n), ...)` at
   `qwen35.hip:4275` (`forge.log:383`), the T-112/R04 path.
3. Kernel at 05:11:34Z: card 09 `VM_L2_PROTECTION_FAULT_STATUS:0x008013BB`,
   `WALKER_ERROR: 0x5`, `PERMISSION_FAULTS: 0xb`, `MAPPING_ERROR: 0x1`, plus
   `sq_intr` errors on both cards. Card 09 reset began 05:11:43Z; card 06
   reset began 05:11:53Z.
4. Watchdog `mi25-watchdog` reads every `temp*_input` every 2 s. Its last
   normal reading at 05:11:33Z was card 06 41/52/45 °C and card 09 47/59/51 °C
   (below 87/97/82 °C effective limits); at 05:11:53Z it logged
   `TRIP 0000:09:00.0 mem unreadable` and wrote `/var/lib/study/HALT` with
   `2026-12-20T05:11:53Z 0000:09:00.0 mem unreadable`.
5. Both resets ended with `VRAM is lost due to GPU reset!`,
   `smu firmware loading failed`, and `GPU reset end with ret = -22`
   (card 06 05:12:34Z, card 09 05:12:48Z).

Thus the HALT string names the post-reset sensor symptom; the underlying event
is the card-09 fault/GPU reset, which is the same failure family as the earlier
10:21 and 21:50 resets. HALT was never cleared after 05:11:53Z.

## Timeline (all times UTC)

| Time | Event | Evidence |
|---|---|---|
| 2026-12-19 10:21:05 | Trip 1: GPU0 junction 100 C >= 97; cap lowered to 160 W. | `forge.log:108-109` |
| 10:21:09 | HALT `2026-12-19T10:21:09Z 0000:09:00.0 mem unreadable`; kernel resets card 06 10:20:54 / card 09 10:21:03. | `forge.log:110`; `HALT.cleared-20261219T210813Z`; boot -8 kernel |
| 10:33–10:35 | GPU check sees no device; reboot attempt fails `sudo: a password is required`. HALT later archived 21:08:13Z. | `forge.log:132-137`; `owner-recovery.log:1-3` |
| 21:50:17 | Trip 2: GPU0 junction 144 C >= 97; cap lowered to 150 W. | `forge.log:146-148` |
| 21:50:21 | HALT `2026-12-19T21:50:21Z 0000:09:00.0 mem unreadable`; resets 09 21:50:08 / 06 21:50:17; reset ends 21:51:00 (06) and 21:51:16 (09) with VRAM-lost/SMU-fail/ret=-22. | `forge.log:149,170-174`; boot -7 kernel |
| 21:52:17 | Campaign reboot requested; host rebooted, next boot 23:36:45Z. HALT persisted. | `forge.log:175-177`; `journalctl --list-boots` |
| 2026-12-20 01:54:26 | HALT cleared (`[halt-cleared]`). | `forge.log:248` |
| 02:03:32–02:03:40 | Trip 3: HALT `02:03:32Z 0000:09:00.0 mem 100 C >= 85 C`; GPU0 junction 100 C >= 97; cap lowered to 140 W. | `forge.log:262-264`; `temps.log:46031-46032` |
| 02:03–02:05 | Card 06 fault 02:03:19, resets 06 02:03:28 / 09 02:03:37; reset ends 02:04:44 (09) and 02:05:06 (06), both VRAM-lost/SMU-fail/ret=-22. | `forge.log:286-290`; boot -6 kernel |
| 02:15–02:17 | Reboot attempt times out (`Call to Reboot failed: Connection timed out`); `[reboot-failed]`, refunded by controller; campaign `reboots` stays 1. | `forge.log:291-294` |
| 04:16–04:37 | Host powered off at 04:16; boot at 04:37:49Z. HALT persists. | `HALT.cleared-20261220T050849Z`; journal boot -6 end / boot -5 start |
| 05:08:49–05:08:51 | Owner recovery: GPUs healthy, `study-halt-on-boot` disabled, reboot allowance 2→1, HALT archived, `[halt-cleared]`. | `owner-recovery.log:4-8`; `forge.log:318` |
| 05:11:34 | CFG-06 trunk arm crashes in pageable MTP upload `qwen35.hip:4275`; illegal memory access; card 09 fault/reset, card 06 reset 05:11:53. | `forge.log:319-383,388-391`; boot -5 kernel |
| 05:11:53 | Current HALT: `2026-12-20T05:11:53Z 0000:09:00.0 mem unreadable`. Reset ends 05:12:34 (06) / 05:12:48 (09), VRAM-lost/SMU-fail/ret=-22. | `HALT`; `temps.log:46204`; boot -5 kernel |
| 05:19:50 | `hg9-root reboot` called; helper count becomes 2; host shuts down at 05:19:50; next boot 07:09:55Z. | `journalctl -b -5`; `/var/lib/hg9/reboots` mtime 05:19:50 |
| 07:09:55, 07:26:30, 08:12:10 | Host boots; no owner-recovery log entry; HALT still latched. | `journalctl --list-boots`; `owner-recovery.log` last entry 05:08:55 |
| 08:42:02 | Owner row-split run (e02a9b2) faults card 09: `VM_L2...0x008013BB`; reset 08:42:11; end 08:43:02 ret=-22. No HALT rewrite (already latched). Next boot 08:48:18Z. | boot -2 kernel; `temps.log:46545-46551` |
| 09:23:40 | Owner row-split run (fb5aa18) faults card 09: `VM_L2...0x0084115B`; reset 09:23:49; end 09:24:39 ret=-22. Next boot 09:31:48Z. | boot -1 kernel; `temps.log:46683-46693` |
| 09:35:20 | Owner `g9-demo.service` sets both caps to 115 W. Service stops 10:15:09Z. | `journalctl -b 0` |
| 11:38:44 | This audit: HALT still latched; both cards bound, sensors readable, root widths 8/16, no KFD holder, no campaign GPU lease. | raw snapshot above |

Host boot list (journal): `-8` 12-18 10:19 → 12-19 10:21; `-7` 12-19
20:33 → 21:52; `-6` 12-19 23:36 → 12-20 04:16; `-5` 04:37 → 05:19;
`-4` 07:09 → 07:25; `-3` 07:26 → 08:10; `-2` 08:12 → 08:47;
`-1` 08:48 → 09:30; `0` 09:31:48 → current.

## Kernel reset/SMU/VRAM lines (raw, filtered)

Current boot `-0` has **0** matches for `GPU reset begin`,
`smu firmware loading failed`, or `VRAM is lost`; both cards initialized with
`vega10_smu` and KFD added two `1002:6860` devices at 09:31:56–58Z. The
incident boots contain:

```text
Dec 19 10:20:45 kernel: amdgpu 0000:06:00.0: VM_L2_PROTECTION_FAULT_STATUS:0x00801031
Dec 19 10:20:54 kernel: amdgpu 0000:06:00.0: GPU reset begin!. Source:  4
Dec 19 10:21:03 kernel: amdgpu 0000:09:00.0: GPU reset begin!. Source:  4

Dec 19 21:49:59 kernel: amdgpu 0000:09:00.0: VM_L2_PROTECTION_FAULT_STATUS:0x008013BB
Dec 19 21:49:59 kernel: amdgpu 0000:09:00.0:          WALKER_ERROR: 0x5
Dec 19 21:49:59 kernel: amdgpu 0000:09:00.0:          PERMISSION_FAULTS: 0xb
Dec 19 21:49:59 kernel: amdgpu 0000:09:00.0:          MAPPING_ERROR: 0x1
Dec 19 21:50:08 kernel: amdgpu 0000:09:00.0: GPU reset begin!. Source:  4
Dec 19 21:50:17 kernel: amdgpu 0000:06:00.0: GPU reset begin!. Source:  4
Dec 19 21:51:00 kernel: amdgpu 0000:06:00.0: GPU reset succeeded, trying to resume
Dec 19 21:51:00 kernel: amdgpu 0000:06:00.0: VRAM is lost due to GPU reset!
Dec 19 21:51:00 kernel: amdgpu: smu firmware loading failed
Dec 19 21:51:00 kernel: amdgpu 0000:06:00.0: GPU reset end with ret = -22
Dec 19 21:51:16 kernel: amdgpu 0000:09:00.0: GPU reset succeeded, trying to resume
Dec 19 21:51:16 kernel: amdgpu 0000:09:00.0: VRAM is lost due to GPU reset!
Dec 19 21:51:16 kernel: amdgpu: smu firmware loading failed
Dec 19 21:51:16 kernel: amdgpu 0000:09:00.0: GPU reset end with ret = -22

Dec 20 02:03:19 kernel: amdgpu 0000:06:00.0: VM_L2_PROTECTION_FAULT_STATUS:0x008013BB
Dec 20 02:03:19 kernel: amdgpu 0000:06:00.0:          WALKER_ERROR: 0x5
Dec 20 02:03:19 kernel: amdgpu 0000:06:00.0:          PERMISSION_FAULTS: 0xb
Dec 20 02:03:19 kernel: amdgpu 0000:06:00.0:          MAPPING_ERROR: 0x1
Dec 20 02:03:28 kernel: amdgpu 0000:06:00.0: GPU reset begin!. Source:  4
Dec 20 02:03:37 kernel: amdgpu 0000:09:00.0: GPU reset begin!. Source:  4
Dec 20 02:04:44 kernel: amdgpu 0000:09:00.0: GPU reset succeeded, trying to resume
Dec 20 02:04:44 kernel: amdgpu 0000:09:00.0: VRAM is lost due to GPU reset!
Dec 20 02:04:44 kernel: amdgpu: smu firmware loading failed
Dec 20 02:04:44 kernel: amdgpu 0000:09:00.0: GPU reset end with ret = -22
Dec 20 02:05:06 kernel: amdgpu 0000:06:00.0: GPU reset succeeded, trying to resume
Dec 20 02:05:06 kernel: amdgpu 0000:06:00.0: VRAM is lost due to GPU reset!
Dec 20 02:05:06 kernel: amdgpu: smu firmware loading failed
Dec 20 02:05:06 kernel: amdgpu 0000:06:00.0: GPU reset end with ret = -22

Dec 20 05:11:34 kernel: amdgpu 0000:09:00.0: VM_L2_PROTECTION_FAULT_STATUS:0x008013BB
Dec 20 05:11:34 kernel: amdgpu 0000:09:00.0:          WALKER_ERROR: 0x5
Dec 20 05:11:34 kernel: amdgpu 0000:09:00.0:          PERMISSION_FAULTS: 0xb
Dec 20 05:11:34 kernel: amdgpu 0000:09:00.0:          MAPPING_ERROR: 0x1
Dec 20 05:11:43 kernel: amdgpu 0000:09:00.0: GPU reset begin!. Source:  4
Dec 20 05:11:53 kernel: amdgpu 0000:06:00.0: GPU reset begin!. Source:  4
Dec 20 05:12:34 kernel: amdgpu 0000:06:00.0: GPU reset succeeded, trying to resume
Dec 20 05:12:34 kernel: amdgpu 0000:06:00.0: VRAM is lost due to GPU reset!
Dec 20 05:12:34 kernel: amdgpu: smu firmware loading failed
Dec 20 05:12:34 kernel: amdgpu 0000:06:00.0: GPU reset end with ret = -22
Dec 20 05:12:48 kernel: amdgpu 0000:09:00.0: GPU reset succeeded, trying to resume
Dec 20 05:12:48 kernel: amdgpu 0000:09:00.0: VRAM is lost due to GPU reset!
Dec 20 05:12:48 kernel: amdgpu: smu firmware loading failed
Dec 20 05:12:48 kernel: amdgpu 0000:09:00.0: GPU reset end with ret = -22

Dec 20 08:42:02 kernel: amdgpu 0000:09:00.0: VM_L2_PROTECTION_FAULT_STATUS:0x008013BB
Dec 20 08:42:11 kernel: amdgpu 0000:09:00.0: GPU reset begin!. Source:  4
Dec 20 08:43:02 kernel: amdgpu 0000:09:00.0: GPU reset succeeded, trying to resume
Dec 20 08:43:02 kernel: amdgpu 0000:09:00.0: VRAM is lost due to GPU reset!
Dec 20 08:43:02 kernel: amdgpu: smu firmware loading failed
Dec 20 08:43:02 kernel: amdgpu 0000:09:00.0: GPU reset end with ret = -22

Dec 20 09:23:40 kernel: amdgpu 0000:09:00.0: VM_L2_PROTECTION_FAULT_STATUS:0x0084115B
Dec 20 09:23:49 kernel: amdgpu 0000:09:00.0: GPU reset begin!. Source:  4
Dec 20 09:24:39 kernel: amdgpu 0000:09:00.0: GPU reset succeeded, trying to resume
Dec 20 09:24:39 kernel: amdgpu 0000:09:00.0: VRAM is lost due to GPU reset!
Dec 20 09:24:39 kernel: amdgpu: smu firmware loading failed
Dec 20 09:24:39 kernel: amdgpu 0000:09:00.0: GPU reset end with ret = -22
```

## Counters, caps, reboots — accounting

- **Thermal trips / HALT:** `run/state/campaign.json:4187-4193` has
  `thermal_trips=3`, `reboots=1`, `gated=12`, `accepted=2`, `ticket_no=179`;
  `flags.gpu_halt` is set to the 05:11:53Z string, `gpu_dead` is empty
  (`campaign.json:4415-4419`). Four HALT write events appear in `forge.log`
  (10:21:09, 21:50:21, 02:03:32, 05:11:53); only the last is still latched.
  Two archived `HALT.cleared-*` files exist (for 10:21:09 and 02:03:32).
  `mi25-watchdog.service` remains active; `study-halt-on-boot.service` disabled.
- **Cap:** `run/cap_w=140` (mtime 02:03:40Z after trip 3). `results/host.json`
  recorded `power_cap_w=150`, `power_cap_max_w=260` for both cards at
  23:38:59Z. Current hwmon reads `power1_cap=115000000` (115 W) on both cards,
  max 260 W. Current boot journal shows `mi25-caps.service` requested GPU0
  150 W / GPU1 115 W at 09:32:11Z, the controller lowered GPU0 150→140 W at
  09:33:56Z (`forge.log:436`), and the owner's `g9-demo.service` ran
  `hg9-root power-cap 0000:06:00.0 115` and `0000:09:00.0 115` at 09:35:20Z;
  the demo service stopped at 10:15:09Z. `run/cap_w` therefore exceeds the
  actual 115 W caps by 25 W; owner must verify/restore caps before rate work.
- **Reboots:** `config.env:13-14` allows `MAX_REBOOTS=2`; campaign counter is
  `reboots=1` (`campaign.json:4190`). The root helper
  `/var/lib/hg9/reboots` reads `2` (mtime 05:19:50Z) because `hg9-root reboot`
  was invoked at 05:19:50Z (`journalctl -b -5`, host down 05:19:50→07:09:55Z);
  owner recovery previously reconciled it 2→1 at 05:08:49Z
  (`owner-recovery.log`), but the 05:19 event consumed the second allowance.
  Failed attempts: 10:35:40Z `sudo: a password is required` (`forge.log:137`);
  02:15–02:17Z `Call to Reboot failed: Connection timed out`, marked
  `[reboot-failed]` (`forge.log:291-294`, controller refunds it so campaign
  counter stays 1). No campaign `[reboot]` events appear after 02:15:17Z, and
  `owner-recovery.log` has no entry after 05:08:55Z. Host boots at 07:09:55,
  07:26:30, 08:12:10, 08:48:18, 09:31:48Z were not owner-recovery events;
  the 08:48 and 09:31 boots followed the 08:42 and 09:23 card-09 faults.
  Agents must not reboot or reconcile the helper; owner run of
  `run/recover-and-resume.sh` does that.

## Safe-first-job checklist

**Safe to resume GPU work now: NO.** HALT is still latched and the card-09
fault/sensor/unverified-query/cap items below are open.

- [ ] **Owner clears HALT** only after verification (agents never remove it or
      reboot). Current state: latched since 05:11:53Z.
- [ ] **Order the first job after clearance:** `run/gpu.want` already holds
      `gate DEC-01`, which can start as soon as HALT disappears. Stop/hold the
      controller so the bounded health query runs before any gate/model load.
- [ ] **Run the bounded device query** only after clearance:
      `./hg9 gpu --max 120 -- ...` with no model load, confirming both gfx900
      devices, BDFs (`0000:06:00.0`, `0000:09:00.0`), root-port/endpoint widths
      and sensor readability. **Not run in this audit** because HALT remains
      latched. Stop on any anomaly.
- [ ] **Re-read root-port widths** (currently PASS: GPU0 min x8/root max x8,
      GPU1 x16 end-to-end; endpoints report 16/16) and re-check after every
      boot. Record both host copy rates in the same allowed query/health step.
- [ ] **Verify/restore caps** (owner only): `run/cap_w=140` but both cards read
      115 W; confirm intended 140/150 W before rate measurements. Watchdog
      active; owner thresholds in `config.env:10-12` are mem 85, edge 90,
      junction 100 C.
- [ ] **Confirm no non-campaign GPU holders** before the first lease: currently
      `/sys/class/kfd/kfd/proc` is empty and `g9-demo.service` stopped at
      10:15:09Z; repeat the check.
- [ ] **Reconcile reboot allowance** before relying on the helper: campaign
      counter 1/2 vs helper file 2; owner recovery script reconciles to 1.
      No agent reboot.
- [ ] **Owner decision on card-09 row-split fault** (T-174/T-112 hotfix
      `fb5aa18` not gate-measured, 08:42 and 09:23 resets at ~60 C) before any
      sustained row-split or heavy config gate; start with the bounded query
      and T-141 rate measurement at the actual caps, then T-142 memory ledger.
- [ ] **Do not trust idle sensors alone:** earlier `mem unreadable` episodes
      occurred during resets even when the prior readings were cool; watch
      both cards continuously on the first post-clear job and stop on heat,
      unreadable sensors, or reset lines.

## Owner handoff (owner only; agents do not run)

1. Stop/hold the controller or otherwise prevent the waiting `gate DEC-01`
   (`run/gpu.want`) from starting ahead of the health query.
2. Verify both cards, sensors, link widths, caps, and reconcile/clear HALT via
   `sudo bash /home/user/helios900/helios-g9/run/recover-and-resume.sh` or the
   owner's equivalent procedure.
3. Run the bounded `./hg9 gpu --max 120` device query (no model load) and only
   then resume GPU tickets/gates, with the card-09 row-split fault decision
   recorded.
