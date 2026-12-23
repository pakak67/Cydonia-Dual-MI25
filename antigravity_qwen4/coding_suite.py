"""Separate supervised Qwen4 coding, sampled-decode, fresh-prefill, and reuse workload (PLAN.md §2).

Runs inside recovery/guard.py under an hg9 GPU lease. Uses fixed public/synthetic
fixtures, fixed seeds, explicit sampler settings (greedy, top-k 20, full-vocab),
and records per-turn decode tok/s, ms/token, TTFT, exact fresh prefill at 2048 / 8192 / 32768,
and prefix reuse/rewind at 64K.
"""

import hashlib
import json
import os
import re
import socket
import statistics
import subprocess as sp
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "recovery"))
from guard import require  # noqa: E402
import trial  # noqa: E402


TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "edit_file",
            "description": "Replace target text with replacement in a source file.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "target": {"type": "string"},
                    "replacement": {"type": "string"},
                },
                "required": ["path", "target", "replacement"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_tests",
            "description": "Execute unit tests.",
            "parameters": {"type": "object", "properties": {"cmd": {"type": "string"}}, "required": ["cmd"]},
        },
    },
]

CODING_FIXTURES = [
    (
        "code_lru",
        [{"role": "user", "content": "Write a clean C++17 LRU cache class with O(1) get and put and a small main() test."}],
        None,
        256,
    ),
    (
        "edit_patch",
        [
            {
                "role": "user",
                "content": (
                    "Refactor this Python token bucket into a thread-safe class RateLimiter with type annotations "
                    "and unit tests:\n\n"
                    "def allow(st, now, rate, cap):\n"
                    "    dt = max(0.0, now - st['t'])\n"
                    "    st['tok'] = min(cap, st['tok'] + dt * rate)\n"
                    "    st['t'] = now\n"
                    "    if st['tok'] >= 1.0:\n"
                    "        st['tok'] -= 1.0\n"
                    "        return True\n"
                    "    return False\n"
                ),
            }
        ],
        None,
        256,
    ),
    (
        "tool_call",
        [
            {"role": "system", "content": "You are a concise C++ engineer. Use tools to apply the requested fix."},
            {
                "role": "user",
                "content": (
                    "In src/ring.hpp line 12, `if (size > cap)` should be `if (size >= cap)`. "
                    "Apply the edit with edit_file now."
                ),
            },
        ],
        TOOLS,
        160,
    ),
]


def post_json(port, endpoint, body, timeout=480):
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/{endpoint}",
        json.dumps(body).encode(),
        {"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def post_stream_chat(port, body, timeout=480):
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/v1/chat/completions",
        json.dumps({**body, "stream": True}).encode(),
        {"Content-Type": "application/json"},
    )
    t0 = time.monotonic()
    ttft = None
    chunks = []
    finish = None
    timings = {}
    with urllib.request.urlopen(req, timeout=timeout) as r:
        for raw in r:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data: "):
                continue
            payload = line[6:]
            if payload == "[DONE]":
                break
            d = json.loads(payload)
            if "timings" in d:
                timings = d["timings"]
            ch = (d.get("choices") or [{}])[0]
            if ch.get("finish_reason"):
                finish = ch["finish_reason"]
            delta = ch.get("delta") or {}
            piece = (delta.get("content") or "") + (delta.get("reasoning_content") or "")
            if delta.get("tool_calls"):
                piece += json.dumps(delta["tool_calls"], sort_keys=True)
            if piece and ttft is None:
                ttft = time.monotonic() - t0
            chunks.append(piece)
    wall = time.monotonic() - t0
    text = "".join(chunks)
    return {
        "text": text,
        "sha": hashlib.sha256(text.encode()).hexdigest(),
        "wall_s": wall,
        "ttft_s": ttft if ttft is not None else wall,
        "finish": finish,
        "timings": timings,
    }


def make_exact_prompt(port, n, idx, corpus):
    def tok_len(text):
        return len(post_json(port, "tokenize", {"content": text, "add_special": True, "parse_special": False})["tokens"])

    prefix = f"[CASE-{idx}-{n}] Inspect the document below.\n"
    suffix = "\nReply with exactly the word done.\nAnswer:"
    text = prefix + (corpus * ((n * 4) // len(corpus) + 2))[: n * 3]
    c = tok_len(text + suffix)
    while c > n:
        text = text[: max(1, int(len(text) * 0.85))]
        c = tok_len(text + suffix)
    extra = n - c
    for _ in range(6):
        prompt = text + " x" * extra + suffix
        seen = tok_len(prompt)
        if seen == n:
            return prompt
        extra += n - seen
    raise RuntimeError(f"could not construct exact {n}-token prompt")


def parse_last_prompt_reused(log_path):
    matches = re.findall(r"prompt (\d+) \((\d+) reused\)", log_path.read_text())
    return (int(matches[-1][0]), int(matches[-1][1])) if matches else (0, 0)


def run_suite(port, out, log_path):
    corpus = (ROOT / "bench/prompts/corpus.txt").read_text()
    records = []

    def record(row):
        records.append(row)
        with (out / "coding.jsonl").open("a") as f:
            print(json.dumps(row), file=f, flush=True)

    # Warmup
    post_stream_chat(port, {"model": "hg9", "messages": [{"role": "user", "content": "Say ok."}], "max_tokens": 16, "temperature": 0})

    # 1. Greedy, sampled top-k=20, and sampled full-vocab coding/edit/tool-call
    sampler_arms = [
        ("greedy", {"temperature": 0.0, "seed": 11}),
        ("sampled_topk20", {"temperature": 0.6, "top_k": 20, "top_p": 0.95, "seed": 42}),
        ("sampled_fullvocab", {"temperature": 0.6, "top_k": 0, "top_p": 0.95, "seed": 77}),
    ]
    for arm_name, sp_cfg in sampler_arms:
        for fix_name, msgs, tools, max_tok in CODING_FIXTURES:
            body = {"model": "hg9", "messages": msgs, "max_tokens": max_tok, **sp_cfg}
            if tools:
                body["tools"] = tools
            res = post_stream_chat(port, body)
            tm = res["timings"]
            pred_n = tm.get("predicted_n", 0)
            pred_ms = tm.get("predicted_ms", 0.0)
            tps = 1000.0 * pred_n / pred_ms if pred_ms > 0 else 0.0
            row = {
                "section": "coding",
                "arm": arm_name,
                "fixture": fix_name,
                "prompt_n": tm.get("prompt_n", 0),
                "cache_n": tm.get("cache_n", 0),
                "predicted_n": pred_n,
                "predicted_ms": round(pred_ms, 2),
                "tok_s": round(tps, 2),
                "ms_per_tok": round(pred_ms / pred_n, 3) if pred_n > 0 else 0.0,
                "ttft_s": round(res["ttft_s"], 3),
                "wall_s": round(res["wall_s"], 3),
                "finish": res["finish"],
                "sha": res["sha"],
            }
            record(row)
            print(f"coding {arm_name} {fix_name}: {row['tok_s']} tok/s ttft={row['ttft_s']}s n={pred_n}", flush=True)

    # 2. Fresh exact-length prefill (2048, 8192, 32768) verifying 0 reused tokens
    for idx, n in enumerate((2048, 8192, 32768)):
        prompt = make_exact_prompt(port, n, idx, corpus)
        t0 = time.monotonic()
        r = post_json(
            port,
            "api/generate",
            {"model": "hg9", "prompt": prompt, "raw": True, "stream": False, "options": {"num_predict": 16, "temperature": 0}},
        )
        wall = time.monotonic() - t0
        p_logged, reused = parse_last_prompt_reused(log_path)
        require(r.get("prompt_eval_count") == n and p_logged == n, f"fresh prefill length mismatch {n}")
        require(reused == 0, f"expected 0 reused for fresh {n}, got {reused}")
        prompt_s = r["prompt_eval_duration"] / 1e9 if r.get("prompt_eval_duration") else wall
        eval_s = r["eval_duration"] / 1e9 if r.get("eval_duration") else 0.0
        row = {
            "section": "fresh_prefill",
            "n": n,
            "reused": reused,
            "prompt_s": round(prompt_s, 3),
            "pp_tok_s": round(n / prompt_s, 2) if prompt_s > 0 else 0.0,
            "decode_n": r.get("eval_count", 0),
            "decode_tok_s": round(r.get("eval_count", 0) / eval_s, 2) if eval_s > 0 else 0.0,
            "wall_s": round(wall, 3),
            "sha": hashlib.sha256(r.get("response", "").encode()).hexdigest(),
        }
        record(row)
        print(f"fresh_prefill {n}: {row['pp_tok_s']} tok/s ({row['prompt_s']}s) reused={reused}", flush=True)

    # 3. 64K prefix reuse + incremental appends (31, 128, 512) + sampled 256-tok decode at 64K
    base64 = make_exact_prompt(port, 65536, 9, corpus)
    r0 = post_json(
        port,
        "api/generate",
        {"model": "hg9", "prompt": base64, "raw": True, "stream": False, "options": {"num_predict": 256, "temperature": 0.6, "top_k": 20, "seed": 42}},
    )
    p0, re0 = parse_last_prompt_reused(log_path)
    p0_s = r0["prompt_eval_duration"] / 1e9
    e0_s = r0["eval_duration"] / 1e9
    record({
        "section": "ctx64k",
        "step": "cold_65536_sampled256",
        "n": p0,
        "reused": re0,
        "pp_tok_s": round((p0 - re0) / p0_s, 2) if p0_s > 0 else 0.0,
        "decode_n": r0.get("eval_count", 0),
        "decode_tok_s": round(r0.get("eval_count", 0) / e0_s, 2) if e0_s > 0 else 0.0,
    })
    print(f"ctx64k cold: pp={round((p0 - re0)/p0_s, 1)} tok/s decode={round(r0['eval_count']/e0_s, 1)} tok/s", flush=True)

    cur = base64
    for add in (31, 128, 512):
        cur = cur + " a" * add
        t0 = time.monotonic()
        ra = post_json(
            port,
            "api/generate",
            {"model": "hg9", "prompt": cur, "raw": True, "stream": False, "options": {"num_predict": 32, "temperature": 0}},
        )
        pa, rea = parse_last_prompt_reused(log_path)
        require(rea >= 65500, f"64K append +{add} lost prefix reuse: reused={rea}")
        record({
            "section": "ctx64k_append",
            "add": add,
            "n": pa,
            "reused": rea,
            "fresh": pa - rea,
            "wall_s": round(time.monotonic() - t0, 3),
        })
        print(f"ctx64k append +{add}: reused={rea}/{pa} fresh={pa - rea}", flush=True)

    # Summary
    coding_rows = [r for r in records if r["section"] == "coding"]
    summary = {}
    for arm in ("greedy", "sampled_topk20", "sampled_fullvocab"):
        sub = [r for r in coding_rows if r["arm"] == arm]
        summary[arm] = {
            "mean_tok_s": round(statistics.mean(r["tok_s"] for r in sub), 2),
            "median_ttft_s": round(statistics.median(r["ttft_s"] for r in sub), 3),
        }
    (out / "coding_summary.json").write_text(json.dumps(summary, indent=2) + "\n")


def main():
    out = Path(os.environ["RECOVERY_OUTPUT"])
    server_bin = sys.argv[1]
    (out / "mode").write_text("coding")
    conf = json.loads(Path("hg9/config.json").read_text())
    trial.validate_config(conf, os.environ)
    (out / "config.json").write_text(json.dumps(conf, indent=2))
    M = json.loads((ROOT / "run/models.json").read_text())["files"]
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    args = [
        server_bin,
        M["main"]["path"],
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "--alias",
        "hg9",
        "--ctx",
        str(conf["ctx"]),
        *conf["args"],
        "--mtp-file",
        M["mtp"]["path"],
    ]
    log = out / "server.log"
    start = time.monotonic()
    with log.open("w") as f:
        proc = sp.Popen(args, stdout=f, stderr=f)
        try:
            while True:
                require(proc.poll() is None and time.monotonic() - start < 200, "server startup failed")
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2) as r:
                        if r.status == 200:
                            break
                except OSError:
                    time.sleep(0.5)
            s = log.read_text()
            require(f"(ctx {conf['ctx']} a slot, 1 slots, mtp {trial.expected_mtp_depth(conf)})" in s, "wrong ctx / MTP")
            require(s.count("writes its halves and flags into card") == 2, "symmetric P2P failed")
            print("ready", round(time.monotonic() - start, 1), flush=True)
            run_suite(port, out, log)
            require(proc.poll() is None, "server exited early")
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=20)
            except sp.TimeoutExpired:
                proc.kill()
                proc.wait()
                raise


if __name__ == "__main__":
    main()
