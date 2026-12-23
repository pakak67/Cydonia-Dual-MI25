"""Workloads and checks run by the recovery harness under hg9."""

import hashlib
import json
import re
import subprocess as sp
import sys
import time
import urllib.request

from guard import ROOT, require

sys.path.insert(0, str(ROOT))
from forge import bench, config


def log(out, name, data):
    with (out / name).open("a") as f:
        print(json.dumps(data), file=f, flush=True)


def boundary(port, out, extended=False):
    def post(endpoint, body):
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/" + endpoint,
            json.dumps(body).encode(),
            {"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=650) as r:
            return json.load(r)

    def tokens(text):
        return post("tokenize", dict(content=text, add_special=True, parse_special=False))["tokens"]

    def sized(n, index):
        # Start each independent prompt with a different prefix. Keep a common
        # query at its end and use the installed tokenizer to verify length.
        prefix = f"{chr(65 + index)}. Read the following text.\n"
        suffix = "\nReply with exactly the word done.\nAnswer:"
        corpus = (ROOT / "bench/prompts/corpus.txt").read_text()
        text = prefix + (corpus * ((n * 3) // len(corpus) + 1))[: n * 2]
        count = len(tokens(text + suffix))
        while count > n:
            text = text[: max(1, int(len(text) * 0.8))]
            count = len(tokens(text + suffix))
        extra = n - count
        for _ in range(4):
            prompt = text + " x" * extra + suffix
            seen = len(tokens(prompt))
            if seen == n:
                return prompt
            extra += n - seen
        raise ValueError("bad prompt length")

    targets = (
        [49151, 49152, 49153, 51199, 51200, 51201, 196480]
        if extended
        else [512, 513, 514, 1024, 1025, 2048, 8192, 27823, 549]
    )
    cases = [(n, i, "fresh") for i, n in enumerate(targets)]
    if not extended:
        cases.extend([(549, 8, "repeat"), (1025, 8, "extend"), (549, 8, "rewind")])
    initial = None
    for n, i, kind in cases:
        prompt = sized(n, i)
        if kind == "extend":
            prompt = sized(549, i) + " x" * (1025 - 549)
            require(len(tokens(prompt)) == n, "length of extended prompt")
        t = time.monotonic()
        r = post(
            "api/generate",
            dict(
                model="hg9",
                prompt=prompt,
                raw=True,
                stream=False,
                options=dict(num_predict=16, temperature=0),
            ),
        )
        require(
            r.get("prompt_eval_count") == n and r.get("eval_count", 0) > 0 and r.get("done"),
            f"bad response for {n}",
        )
        row = dict(
            n=n,
            kind=kind,
            generated=r["eval_count"],
            time_s=time.monotonic() - t,
            sha=hashlib.sha256(r["response"].encode()).hexdigest(),
        )
        seen = re.findall(r"prompt (\d+) \((\d+) reused\)", (out / "server.log").read_text())
        require(seen and int(seen[-1][0]) == n, "missing prompt log")
        row["reused"] = int(seen[-1][1])
        log(out, "lengths.jsonl", row)
        if kind == "fresh" and n == 549:
            initial = row["sha"]
        if kind in ("repeat", "rewind"):
            require(initial == row["sha"], "repeat or rewind output changed")
        if kind in ("repeat", "extend"):
            require(row["reused"] > 0, "no prefix reuse")
        print(n, round(row["time_s"], 2), flush=True)

    # Exercise sampling separately from greedy text parity.
    if not extended:
        reply = post(
            "api/generate",
            dict(
                model="hg9",
                prompt="Give two simple words.",
                raw=True,
                stream=False,
                options=dict(num_predict=16, temperature=0.7, seed=42),
            ),
        )
        require(reply.get("done") and reply.get("eval_count", 0) > 0, "sampled response")
        log(out, "sampled.jsonl", dict(generated=reply["eval_count"]))


def gsm(server, out):
    cfg = config.Config(ROOT)
    items = [json.loads(s) for s in (ROOT / "bench/gsm8k-200.jsonl").read_text().splitlines() if s.strip()]
    require(len(items) == cfg.GSM8K_N == 200, "unexpected GSM8K suite")
    right = []
    for q in items:
        a = bench.Server.chat(
            server,
            [
                {
                    "role": "user",
                    "content": q["question"]
                    + "\n\nSolve it step by step in a few short lines. End with a line that says: Answer: <number>",
                }
            ],
            700,
        )
        got = [
            x.replace(",", "").rstrip(".") for x in bench._NUM.findall(a["text"].split("Answer:")[-1])
        ] or ["nan"]
        try:
            right.append(abs(float(got[0]) - float(q["answer"])) < 1e-6)
        except ValueError:
            right.append(False)
        log(out, "gsm-progress.jsonl", dict(i=len(right), correct=right[-1]))
    data = dict(
        n=len(right),
        right=sum(right),
        acc_pct=100 * sum(right) / len(right),
        items="".join("1" if x else "0" for x in right),
    )
    (out / "gsm.json").write_text(json.dumps(data))
    passed, why = bench.judge_gsm8k(
        cfg, data, json.loads((ROOT / "results/baseline.json").read_text())["baseline_gsm8k"]
    )
    print(why)
    require(passed, why)


def tools(mode, bindir, out):
    model = json.loads((ROOT / "run/models.json").read_text())["files"]["main"]["path"]

    def run(name, args, ok_rcs=(0,)):
        with (out / (name + ".log")).open("w") as f:
            res = sp.run(args, stdout=f, stderr=sp.STDOUT)
        require(res.returncode in ok_rcs, f"{name} exited {res.returncode}")
        return (out / (name + ".log")).read_text()

    if mode in ("widths", "latency"):
        args = [
            str(bindir / "g9-vbench"),
            model,
            "-f",
            str(ROOT / "bench/prompts/kld-text.txt"),
            "--ctx",
            "4096",
            "--widths",
            ",".join(map(str, range(1, 25))),
        ]
        if mode == "widths":
            s = run(mode, args + ["--check"])
            got = re.findall(r"check width (\d+): 0 of (\d+) columns differ -> PASS", s)
            require([int(k) for k, n in got if int(n) > 0] == list(range(1, 25)), "width mismatch")
        else:
            s = run(mode, args + ["--reps", "24"])
            vals = {int(k): float(v) for k, v in re.findall(r"^width (\d+): ([\d.]+) ms a pass", s, re.M)}
            require(
                set(vals) == set(range(1, 25)) and min(vals.values()) > 0, "latency measurement incomplete"
            )
            (out / "latency.json").write_text(json.dumps(vals))
        return
    require(mode == "kld", "unknown tool")
    cfg = config.Config(ROOT)
    data = {}
    reference = ROOT / "run/kld" / f"Qwen4-35B-A3B-UD-Q4_K_XL-{cfg.KLD_CHUNKS}.kldbase"
    for name, opt in [("decode", []), ("prefill", ["--prefill"])]:
        # g9-kld returns 2 when its built-in mean<=0.01 gate trips even on the baseline;
        # judge_kld() below enforces the campaign's relative KLD / top-1 thresholds.
        s = run(
            name,
            [str(bindir / "g9-kld"), model, str(reference), "--chunks", str(cfg.KLD_CHUNKS), *opt],
            ok_rcs=(0, 2),
        )
        data[name] = {
            k: float(re.search(p, s).group(1))
            for k, p in [
                ("kld", r"Mean KLD:\s*([\d.eE+-]+)"),
                ("top1", r"Same top p:\s*([\d.]+)"),
                ("ppl", r"PPL\(ours\)\s*([\d.]+)"),
            ]
        }
    (out / "kld.json").write_text(json.dumps(data))
    ref = json.loads((ROOT / "results/baseline.json").read_text())
    passed, why = bench.judge_kld(cfg, data, ref["trunk_kld"], ref["baseline_kld"], False)
    print(why)
    require(passed, why)
