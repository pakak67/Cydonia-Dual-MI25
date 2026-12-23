# Row-split GPU crash on card 09: evidence, 2026-12-20

Host: mi25-host. Card 06 = 0000:06:00.0, card 09 = 0000:09:00.0. Written from the owner's test session. Scripts and logs: /home/user/g9-bios-test/

**Status: open.** T-112 (fb5aa18, pinned MTP prefill uploads) does not fix it. A 20-minute pass is not evidence of a fix.

| Build, mode (64 CU on both cards) | Caps 06/09 | Result |
|---|---|---|
| e02a9b2, layer split (G9_SPLIT=1,0), MTP on | 140/115 W | pass, 10 min, 82 requests |
| compute check (maths, LDS, VRAM), all 64 units | 140/115 W | pass, 3 min, 0 errors |
| e02a9b2, row split (G9_RSPLIT=1,0), MTP on | 140/115 W | card 09 fault after ~9 min (08:42:02), reading a ~2K prompt |
| fb5aa18, row split, MTP on, synthetic load | 115/115 W | pass, 20 min, 270 requests, 0 differing outputs |
| fb5aa18, row split, MTP on, Qwen Code, 196608 ctx | 115/115 W | card 09 fault after ~4.5 min (09:23:40) |

Row split on card 09's 56-CU BIOS hangs at warm-up without a GPU fault (kernels need 60/64 co-resident blocks).

## Second fault (fb5aa18)
- The server had just read a 27,823-token prompt (0 reused), then served one 549-token request; the fault came ~20 s later.
- Kernel: sq_intr err_type 2, priv 1, on several SEs, then a gfxhub0 no-retry page fault at 0x00007128aa1c9000 (UTCL2).
- Host: `HIP error unspecified launch failure at ../src/models/qwen4-35b-a3b/qwen4_host.inc:319: hipEventSynchronize(pin_ev_)`. This is where the error surfaced, not necessarily its cause.
- GPU reset ended with ret = -22; the card needed a power cycle. Earlier faults were often SQC (inst) at 0xffffffbf0000.
- Peak temperatures stayed near 60 C in these tests, so heat is unlikely.

## Not established
- Cause. priv 1 is consistent with a fault in the trap handler during queue preemption or context save, but that is an inference.
- Whether the BIOS flash contributes. Logged boots before the 2026-12-17 23:26 flash show no GPU resets; each of the 14 boots after it had at least one.
- Layer split has only had 10-minute runs.

## Leads that need no GPU
1. Other pageable (unpinned) uploads that could cause userptr evictions: qwen35.hip near 3517, 3778, 3856, 3935, 4023; qwen4_host.inc near 334 and 465.
2. Lifetime and bounds of the host-KV staging and pin_ev_ path with long prompts at 196608 ctx.
3. Related tickets: T-113 (KFD evicted_ms), T-161 (bounded barriers and waits).

## GPU rules
/var/lib/study/HALT is the owner's. Do not clear it or work around it.
