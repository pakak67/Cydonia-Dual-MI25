# The rig, as measured

From the HELIOS campaign on this machine (`sources/helios/`), unless a line says otherwise. `results/host.json` holds what the controller read at kickoff; where the two differ, `results/host.json` wins.

## Cards

| | GPU0 | GPU1 |
|---|---|---|
| PCI address | 0000:06:00.0 | 0000:09:00.0 |
| Root port | 0000:00:02.2, **x8** | 0000:00:03.0, x16 |
| Host to device / device to host | 6.90 / 7.08 GB/s | 13.51 / 14.13 GB/s |
| With the copy engine off, host to device | 5.70 GB/s | 6.48 GB/s |

- Both are MI25: Vega 10, gfx900, 64 CUs, 15.984 GiB of HBM2, and both sit on NUMA node 0.
- **The card's own link registers lie.** The endpoint of GPU0 reports x16. The width that counts is the minimum along the upstream chain.
- HBM pure read: 379.6 to 413.3 GB/s a card, **mean 398.15**.
- FP16 multiply-add: 16.41 TFLOP/s a card. FP32: 9.16 to 9.49.
- Card to card through PCIe: 3.0 to 3.2 GB/s. Slower than through host memory for bulk data, but a flag or a small write may still be faster.
- A HIP kernel launch costs 2.8 to 3.1 us from the host's side.

## Host

- Two E5-2678 v3, 24 cores, 48 threads. Node 0 is CPUs 0-11 and 24-35; node 1 is 12-23 and 36-47. No AVX-512, no AMX.
- 121.5 GiB of DDR3: node 0 62.5 GiB (about 55 free), node 1 59.0 GiB. 12 threads read 54.5 GB/s locally, 17.4 GB/s over QPI.
- KFD limits: 118.1 GiB of host memory in all, 60.75 GiB a GPU.
- Model disk: one Crucial P1 1 TB (QLC): 1.66 GB/s sequential, 0.16 GB/s random 4K. Cold loads are slow; keep models in the page cache.
- PSU: CX750M. That is why the cards run capped. This campaign never raises a cap.
- A native ROCm (TheRock, HIP 7.14.60850, gfx900 rocBLAS) is at `/home/user/therock-gfx900`, not on PATH.

## What gfx900 does not have, and what follows

- **No dp4a** (`v_dot4`) and **no MFMA**. An int8 dot product costs about six instructions. MI-Scream's README says gfx900 has DP4A; it does not.
- Packed FP16 multiply-add (`v_pk_fma_f16`) does two products a lane and clock. It is the fast path, for prefill above all.
- Wave64 only. 256 VGPRs a lane at one wave a SIMD; 128 at two, 64 at four. 102 SGPRs.
- **32 KB of instruction cache, shared by up to three or four CUs.** Kernels larger than that fetch instead of computing. Roll loops; do not unroll them for their own sake.
- A spill inside a weight stream is worse than its size: the reload waits for the loads issued before it (they share `vmcnt`).
- 64 KB of LDS a CU. Compute units share L2 (4 MB), and host memory is uncached.
- `GPU_MAX_HW_QUEUES=16` fails on gfx900. A grid larger than the CU count faults under some schedulers (MI-Scream).
- SDMA copies that wait on another stream's event crawl. Use kernel copies, or copies that wait on nothing.

## Power and speed (other people's MI25s)

- Decode hardly follows the cap; prefill does. MI-Scream from 150 to 125 W: decode -1.7 %, prefill -27 %.
- ruby-gfx900's published numbers were taken at 250 W on a Dell 5820 with both cards at x16.
