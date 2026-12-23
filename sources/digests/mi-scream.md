# MI-Scream, main at 8c872e7

MIT. A second engine written for two MI25.

- Qwen4-35B-A3B at 125 W: 92.5 tok/s decode, 1,162 tok/s prefill at 4K. Flash-Next at 150 W: 31.2 and 538.7.
- One conversation at a time.
- **Accuracy:** GSM8K 79.6 % against 84.0 % for llama.cpp. A fast engine can lose points; that is why this campaign measures accuracy.
- Its README says gfx900 has DP4A. It does not.

## Worth taking

- **`k_hc` without spills:** the hyper-connection mixer at 320 threads a block fits its registers and drops from 111 to 62 us a call. There are 81 calls a token.
- **`k_ring`**, its exchange: about 23 us each, 6.9 % of decode. Ours are in the same range; latency, not bandwidth, is the cost.
- Copies with a kernel, not SDMA, when the copy depends on another stream.
- Kernel parameters it recommends: `intel_iommu=on iommu=pt pcie_aspm=off`.
- `rocprofv3` 1.5.2 kernel traces work on gfx900. `rocprof-compute` refuses the card, and `--pmc` distorts the rates.
