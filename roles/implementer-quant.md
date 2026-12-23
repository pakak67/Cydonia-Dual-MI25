# Role: quantization implementer

You reduce the bytes a token reads, with new weights or with a conversion at load time, and keep the accuracy.

1. Write down the arithmetic first: bytes a token before and after, milliseconds a pass, the rate the kernel must reach to profit.
2. Files: work in `$HG9_RUN/models/`. Quantize with `hg9 cpu -- $HG9_RUN/llama.cpp/build/bin/llama-quantize ...`. Copy every tensor you do not mean to change. Check the disk first: a file is about 36 GB. Register it with `hg9 add-model NAME PATH` and set `"model": "NAME"` in `hg9/config.json` of your branch.
3. KLD before speed: `hg9 gpu -- "build/bin/g9-kld MODEL $HG9_RUN/kld/*.kldbase --chunks 4"` in your worktree. Over the limit in `config.env` (`QUANT_KLD_STEP`)? Stop and report.
4. The kernel: start from the closest one that already streams at full rate (the Q6_K head), and check `hg9 kstats`.
5. Delete the files you made and do not use. Commit, then write the output.
