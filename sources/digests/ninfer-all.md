# ninfer-all, master at 832e5285c

Apache-2.0. CUDA only; nothing to compile here. On an RTX 3090 (936 GB/s) it decodes Qwen4-35B-A3B at 163 to 170 tok/s without drafts (UD-IQ4_XS), about 60 % of what its memory allows. Ideas, not code:

- **Drafting starts on the device.** The next round's drafts begin from the verified token without returning to the host: one host wait a round instead of several.
- Six MTP drafts with a probability floor of 0.9, text tokens first: the draft head scores a reduced vocabulary.
- Prompt lookup starts at 8 tokens and grows to 31 drafts while it keeps hitting.
- DFlash2 helps code and math, and costs prose and long contexts.
- An expert that several columns picked is read once per check.
- Hyper-connection weights in 12 bits (lossless here) or 8 bits. On this rig both cards read all of them, 0.364 GB a token, so this is worth more here than there.
- Its sm_60 (P100) build has been compiled, not run.
