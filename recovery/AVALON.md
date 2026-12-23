# Lessons from Avalon TM-TP0

Local sources are ~/wt/avalon-tm/docs/gfx900/tm/results.md and the tensor split code in commit 5faf62e7d. These observations belong to another engine, quantization and power configuration.

* The old trace counted about 80 reductions per step. At 150/110 W the all-reduce kernels accounted for 42% of card 06 time and 5% of card 09 time. Per-card median times were 144 and 21 microseconds. Waiting for a slow peer and transporting bytes are different costs. Record per-rank compute and synchronization time separately before changing ratios. Do not copy that split to a 115/115 W engine or infer a speedup.
* Packed expert views retained their original strides and gaps. The tensor layout occupied about 31.4 GiB versus 22.1 GiB for the underlying GPU weights. A 52/48 split already failed. Check actual allocations, row compactness and workspace high-water marks for both ranks before an asymmetric experiment. The old estimated memory saving does not transfer to HELIOS without evidence.
* The old MTP draft could neither reuse a meta-buffer head nor split SET_ROWS for KV writes correctly. Verify draft-head ownership and parity of KV writes after prefix reuse and rewind. Keep MTP off until the no-draft row path passes. The earlier KLD result on short contexts did not establish long-context correctness.
* Verify graph lifetime, including per-device pointers and host exchange buffers. The Avalon results do not establish the cause of the new GPU faults.

In the same IQ4K depth-zero run, tg32 was 41.99 tokens/s for layer split, 46.00 with host all-reduce, 41.76 with RCCL and 17.64 with tensor graph reuse disabled (results.md lines 397–406). This supports keeping graph-disabled troubleshooting apart from speed measurements. It does not rank the HELIOS paths. The later measurements appear under b06f577a1 in the Avalon worktree.
