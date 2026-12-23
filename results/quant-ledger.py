#!/usr/bin/env python3
"""T-153: CPU-only per-class quantization and read-byte ledger for Qwen4-35B-A3B.

Reads the main UD-Q4_K_XL split GGUF and the separate 12-07 MTP head with
forge/gguf.py read_split() (read-only), applies the engine's row-split read
rules from source, and writes results/quant-ledger.json and
results/quant-ledger.md.

No GPU, no model edits, no forge edits.  Run from the package root:
    python3 results/quant-ledger.py
"""
from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "forge"))
import gguf  # noqa: E402  (read-only import)

MAIN = Path("/home/user/models/qwen4-udq4/UD-Q4_K_XL/Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf")
MTP = Path("/home/user/ruby red/assets/mtp-Qwen4-35B-A3B-1207-Q8_0.gguf")
HBM_CARD = 398.15  # GB/s, rig-facts.md:16
CARDS = 2
HBM_AGG = HBM_CARD * CARDS  # 796.3 GB/s
PASS_MS_W1 = 9.01  # trunk width-1 pass, task/table / run/state/campaign.json
DRAFT_VOCAB = 65536
N_VOCAB = 248320

# byte ratios from GGUF block sizes (forge/gguf.py TYPES)
BPW = {"F32": 4.0, "F16": 2.0, "BF16": 2.0, "Q8_0": 34 / 32, "Q6_K": 210 / 256,
       "Q5_K": 176 / 256, "Q4_K": 144 / 256, "IQ4_NL": 18 / 32}


def ratio(t_from: str, t_to: str) -> float:
    """Bytes of t_to divided by bytes of t_from (same weights)."""
    return BPW[t_to] / BPW[t_from]


def gb(b: float) -> float:
    return b / 1e9


def n(x: float, d: int = 6) -> float:
    return round(float(x), d)


def classify_row(name: str) -> str:
    if name.startswith("blk.40."):
        return "dead_blk40"
    base = re.sub(r"^blk\.\d+\.", "", name)
    if name in ("token_embd.weight", "per_layer_token_embd.weight"):
        return "host_embeddings"
    if name == "output.weight":
        return "lm_head"
    if base == "ffn_gate_inp.weight":
        return "router"
    if base == "ffn_gate_inp_shexp.weight":
        return "shared_expert"
    if base.startswith("output_hc_"):
        return "hc_output"
    if base.startswith("hc_"):
        if base.endswith("_up.weight"):
            return "hc_up"
        if base.endswith("_down_inject.weight"):
            return "hc_down_inject"
        if base.endswith("_norm.weight"):
            return "hc_norms"
        return "hc_other"
    if base == "attn_qkv_gate.weight":
        return "gdn_qkv_gate"
    if base == "ssm_out.weight":
        return "gdn_ssm_out"
    if base in ("attn_q.weight", "attn_k.weight", "attn_v.weight", "attn_output.weight"):
        return "attention"
    if base in ("attn_q_norm.weight", "attn_k_norm.weight"):
        return "norms"
    if "indexer." in base:
        return "indexer"
    if base.startswith("ple_"):
        return "ple"
    if base in ("ssm_beta_alpha.weight", "ssm_conv1d.weight", "ssm_dt.bias", "ssm_a", "ssm_norm.weight"):
        return "gdn_small"
    if re.match(r"ffn_(gate|up|down)_exps\.weight$", base):
        return "routed_experts"
    if re.match(r"ffn_(gate|up|down)_shexp\.weight$", base):
        return "shared_expert"
    return "other:" + base


def is_mat_tensor(t: dict) -> bool:
    """qwen35_is_mat (qwen35.hip:2239-2243) for Qwen4."""
    name = t["name"]
    if name.endswith("ffn_gate_inp.weight"):
        return False
    return (len(t["ne"]) >= 2 and "ssm_conv1d" not in name and "ple_conv1d" not in name and "norm" not in name)


def v4_mat_bytes(t: dict, N: int) -> int:
    """repack.cpp v4_layout bytes for one card: n_rg=(N+63)/64 (repack.cpp:44)."""
    # map type name back to (blck, bytes)
    inv = {v[0]: (v[1], v[2]) for v in gguf.TYPES.values()}
    blck, bs = inv[t["type"]]
    K = t["ne"][0]
    nmat = t["ne"][2] * t["ne"][3] if len(t["ne"]) > 3 else (t["ne"][2] if len(t["ne"]) > 2 else 1)
    if blck == 1:
        g = 128 // bs
    else:
        g = 1
        while (g * bs) % 4:
            g *= 2
    W = g * bs // 4
    nb = K // blck
    nsb_full = nb // g
    rem = nb % g
    W_tail = (rem * bs + 3) // 4
    n_rg = (N + 63) // 64
    rg_bytes = (nsb_full * W + W_tail) * 256
    return n_rg * rg_bytes * nmat


def main() -> int:
    kv, ts = gguf.read_split(MAIN)
    mkv, mts = gguf.read_split(MTP)
    used = int(kv["qwen4exp.expert_used_count"])
    total_exp = int(kv["qwen4exp.expert_count"])
    exp_scale = used / total_exp
    n_layer = int(kv["qwen4exp.block_count"]) - int(kv["qwen4exp.nextn_predict_layers"])

    R = defaultdict(lambda: {"count": 0, "file_bytes": 0, "unique_bytes": 0, "read_bytes": 0,
                             "types_file": defaultdict(int), "types_read": defaultdict(float),
                             "types_unique": defaultdict(float), "pad_card_bytes": 0, "tensors": []})

    for t in ts:
        name = t["name"]
        b = t["bytes"]
        row = classify_row(name)
        base = re.sub(r"^blk\.\d+\.", "", name)
        il = int(name.split(".")[1]) if name.startswith("blk.") else -1
        mat = is_mat_tensor(t)
        elems = 1
        for d in t["ne"]:
            elems *= d
        if row == "dead_blk40" or row == "host_embeddings":
            ub = b
            rb = 0.0
            per_card_pad = 0
        elif row == "routed_experts":
            ub = b * exp_scale
            rb = b * exp_scale  # split rows/columns; 8/256 active across both cards
            per_card_pad = 0
        elif base in ("ffn_gate_shexp.weight", "ffn_up_shexp.weight", "ffn_down_shexp.weight"):
            ub = b
            rb = b  # VRAM mirrored, k_ffm reads half rows/K per card -> once aggregate
            per_card_pad = 0
        elif base in ("ffn_gate_inp.weight", "ffn_gate_inp_shexp.weight"):
            ub = b
            rb = b  # BF16 copy on both cards = F32 unique bytes (half per card * 2 cards)
            per_card_pad = 0
        elif base in ("attn_qkv_gate.weight", "ssm_out.weight", "attn_q.weight", "attn_k.weight",
                      "attn_v.weight", "attn_output.weight") or name == "output.weight":
            ub = b
            rb = b  # split, read once aggregate
            per_card_pad = 0
        elif base in ("ssm_beta_alpha.weight", "ssm_conv1d.weight", "ssm_dt.bias", "ssm_a"):
            ub = b
            rb = b  # split/partitioned, once aggregate (non-mat F32 same size)
            per_card_pad = 0
        elif base == "ple_conv1d.weight":
            ub = b  # F16 file 65,536 B
            rb = 2 * (elems * 4)  # model.cpp:52-53 loads F32 buffer on both cards
            per_card_pad = 0
        else:
            # mirrored: mats read file bytes/card; non-mat loaded F32/card
            if mat:
                ub = b
                rb = 2 * b
                per_card_pad = max(0, v4_mat_bytes(t, t["ne"][1]) - b)
            else:
                ub = b
                rb = 2 * (elems * 4)
                per_card_pad = 0
        r = R[row]
        r["count"] += 1
        r["file_bytes"] += b
        r["unique_bytes"] += ub
        r["read_bytes"] += rb
        r["types_file"][t["type"]] += b
        r["types_read"][t["type"]] += rb
        r["types_unique"][t["type"]] += ub
        r["pad_card_bytes"] += per_card_pad
        r["tensors"].append((name, t["type"], b, ub, rb))

    # GDN recurrent state (forge/gguf.py:105-114): F32 read+write per token
    state = 0
    state_layers = 0
    for t in ts:
        if re.match(r"^blk\.\d+\.ssm_a(\.weight)?$", t["name"]) and not t["name"].startswith("blk.40."):
            il = t["name"].split(".")[1]
            norm = next(x for x in ts if x["name"] == f"blk.{il}.ssm_norm.weight")
            d = norm["ne"][0]
            state += t["ne"][0] * d * d * 4 * 2
            state_layers += 1
    R["gdn_state"] = {"count": state_layers, "file_bytes": 0, "unique_bytes": state, "read_bytes": state,
                      "types_file": defaultdict(int), "types_read": defaultdict(float, {"F32": state}),
                      "types_unique": defaultdict(float, {"F32": state}), "pad_card_bytes": 0, "tensors": []}

    live_excluded = ("dead_blk40", "host_embeddings")
    total_unique = sum(r["unique_bytes"] for k, r in R.items() if k not in live_excluded)
    total_read = sum(r["read_bytes"] for k, r in R.items() if k not in live_excluded)
    total_file_live = sum(r["file_bytes"] for k, r in R.items() if k not in live_excluded)
    pad_card_live = sum(r["pad_card_bytes"] for k, r in R.items() if k not in live_excluded)

    # baseline ceilings.json cross-check
    ceil = json.loads((ROOT / "results" / "ceilings.json").read_text())
    ceil_ts = [t for t in ts if not t["name"].startswith("blk.40.")]
    by_no_blk = gguf.bytes_per_token(kv, ceil_ts)
    ceil_no_blk = sum(v["bytes"] for v in by_no_blk.values())

    # ---- MTP head per-draft-step read ----
    MR = defaultdict(lambda: {"count": 0, "file_bytes": 0, "unique_bytes": 0, "read_bytes": 0,
                              "types_file": defaultdict(int), "types_read": defaultdict(float)})
    for t in mts:
        name = t["name"]
        b = t["bytes"]
        base = re.sub(r"^blk\.\d+\.", "", name)
        if base in ("attn_q.weight", "attn_k.weight", "attn_v.weight", "attn_output.weight"):
            cat, ub, rb = "mtp_attn", b, b  # Q8_0 rs_mtp split (tsplit.inc:441,444)
        elif base in ("ffn_gate_exps.weight", "ffn_up_exps.weight", "ffn_down_exps.weight"):
            cat, ub, rb = "mtp_experts", b * exp_scale, b * exp_scale  # split + 8/256
        elif base in ("ffn_gate_shexp.weight", "ffn_up_shexp.weight", "ffn_down_shexp.weight"):
            cat, ub, rb = "mtp_shared", b, b  # k_ffn half rows/K per card
        elif base in ("ffn_gate_inp.weight", "ffn_gate_inp_shexp.weight"):
            cat, ub, rb = "mtp_router", b, b  # BF16 copy both cards = F32 unique
        elif base.startswith("hc_") or base.startswith("nextn.hc_head"):
            cat, ub, rb = "mtp_hc", b, 2 * b  # mirrored
        elif base == "nextn.eh_proj.weight":
            cat, ub, rb = "mtp_nextn", b, 2 * b  # mirrored
        elif base == "indexer.q_proj.weight":
            cat, ub, rb = "mtp_indexer_qproj", b, 2 * b  # BF16 mirrored, only past lim
        elif "indexer." in base:
            cat, ub, rb = "mtp_indexer", b, 2 * b
        else:
            cat, ub, rb = "mtp_norms", b, 2 * b  # F32 norms mirrored (non-mat)
        m = MR[cat]
        m["count"] += 1
        m["file_bytes"] += b
        m["unique_bytes"] += ub
        m["read_bytes"] += rb
        m["types_file"][t["type"]] += b
        m["types_read"][t["type"]] += rb
    mtp_block_short = sum(m["read_bytes"] for k, m in MR.items() if k != "mtp_indexer_qproj")
    mtp_block_long = mtp_block_short + MR["mtp_indexer_qproj"]["read_bytes"]
    mtp_file = sum(t["bytes"] for t in mts)
    out_row_bytes = next(t["bytes"] for t in ts if t["name"] == "output.weight")
    draft_lm_rows = out_row_bytes * DRAFT_VOCAB / N_VOCAB
    mtp_q8_read = sum(m["read_bytes"] for k, m in MR.items()
                      if k in ("mtp_attn", "mtp_experts", "mtp_shared", "mtp_nextn")) + \
                  MR["mtp_hc"]["read_bytes"] - 2 * (2 * 32768 + 32768)  # minus F32 hc/head norms read
    # (hc Q8 only: layer up/down + head up/down; F32 norms excluded)

    # ---- effective rates from PROFILE parts width 1 and measured lm9 ----
    per_card = {k: r["read_bytes"] / 2 for k, r in R.items()}
    mix_card = sum(per_card[k] for k in ("hc_up", "hc_down_inject", "hc_norms", "hc_output"))
    prof_mix_ms_card1, prof_mix_ms_card0 = 2.079, 2.028  # PROFILE.md:6,14
    prof_ffn_ms_card1, prof_ffn_ms_card0 = 2.580, 2.611
    ffn_card = sum(per_card[k] for k in ("routed_experts", "shared_expert", "router"))
    eff_mix_rate = gb(mix_card) / (prof_mix_ms_card1 / 1000)  # GB/s/card
    eff_mix_rate0 = gb(mix_card) / (prof_mix_ms_card0 / 1000)
    eff_ffn_rate = gb(ffn_card) / (prof_ffn_ms_card1 / 1000)
    eff_ffn_rate0 = gb(ffn_card) / (prof_ffn_ms_card0 / 1000)
    lm_card = per_card["lm_head"]
    lm_eff_rate = 378.0  # GB/s/card, commit 5a5d470 / R08#6 (0.552 ms for 208.6 MB/card)
    pass_eff_agg = gb(total_read) / (PASS_MS_W1 / 1000)  # 406.9 GB/s aggregate amortized
    pass_eff_card = pass_eff_agg / 2

    # ---- metadata per ledger row ----
    def save(x_gb: float, tf: str, tt: str) -> float:
        return x_gb * (1 - ratio(tf, tt))

    expert_save_q4 = 0.0
    for name, typ, b, ub, rb in R["routed_experts"]["tensors"]:
        expert_save_q4 += rb * (1 - ratio(typ, "Q4_K"))
    rs = R["shared_expert"]["read_bytes"]
    shared_q8 = sum(b for name, typ, b, ub, rb in R["shared_expert"]["tensors"] if typ == "Q8_0") * 1.0
    # shared Q8 read bytes = its file bytes (read once); F32 shexp read = 40*8192
    shared_f32_read = R["shared_expert"]["read_bytes"] - shared_q8
    ple_kv_read = sum(rb for name, typ, b, ub, rb in R["ple"]["tensors"] if name.endswith(("key.weight", "value.weight")))
    indexer_bf_read = sum(rb for name, typ, b, ub, rb in R["indexer"]["tensors"] if typ == "BF16")
    router_read = R["router"]["read_bytes"]
    qkv_q8 = R["gdn_qkv_gate"]["read_bytes"]
    ssmout_q8 = R["gdn_ssm_out"]["read_bytes"]
    attn_q8 = R["attention"]["read_bytes"]
    hcup_q8 = R["hc_up"]["read_bytes"]
    hcdown_q8 = R["hc_down_inject"]["read_bytes"]
    hcout_q8 = sum(rb for name, typ, b, ub, rb in R["hc_output"]["tensors"] if typ == "Q8_0")
    lm_q6 = R["lm_head"]["read_bytes"]
    gdn_small_ba = sum(rb for name, typ, b, ub, rb in R["gdn_small"]["tensors"] if name.endswith("ssm_beta_alpha.weight"))

    META = {
        "gdn_qkv_gate": {
            "label": "GDN projections: attn_qkv_gate",
            "formula": "30 x blk.*.attn_qkv_gate.weight Q8_0 26,738,688 B = 802,160,640 B; split rows half/card (tsplit.inc:447,506), read once aggregate",
            "best_smaller": "Q6_K", "saved_gb": save(gb(qkv_q8), "Q8_0", "Q6_K"),
            "alt_smaller": "Q5_K saves 35.29% (283.1 MB; KLD higher, Unsloth UD-IQ4_XS/IQ3_S recipe)",
            "kld": "+0.0005..+0.0014 whole-model (guess; bound from Unsloth UD-Q5_K_M 0.0292 vs UD-Q5_K_XL 0.0278 vs BF16, also includes expert cut; R08#4)",
            "kld_label": "guess/bound",
            "kernel": "new gfx900 v4 Q6_K dense matvec K=2048/4096, NT 1..24 read once, <32 KB code; no v4 Q6_K dense matvec exists (mv.hip:331-353 picks ROW; q4_qkvz_mat rejects ROW qwen4_host.inc:898-899)",
            "template": "decode NO; prefill YES (k_dq/gemm dq_supported Q6_K, gemm.hip:373,410)",
            "why": "Unsloth ships attn_qkv_gate Q6_K in UD-Q5_K_M; largest single byte saving 182.8 MB/token (ADJUDICATION 42); T-121",
            "sources": ["tsplit.inc:447,506", "tsplit.inc:436-451", "R08#4", "ADJUDICATION 42", "qwen4_host.inc:892-918", "mv.hip:331-353"],
        },
        "gdn_ssm_out": {
            "label": "GDN projections: ssm_out",
            "formula": "30 x blk.*.ssm_out.weight Q8_0 8,912,896 B = 267,386,880 B; split K columns half/card (tsplit.inc:444,509), read once aggregate",
            "best_smaller": "Q6_K", "saved_gb": save(gb(ssmout_q8), "Q8_0", "Q6_K"),
            "alt_smaller": "Q5_K saves 94.4 MB; Unsloth lowers ssm_out to Q5_K only at UD-IQ3_S (whole-model KLD 0.0664 vs BF16)",
            "kld": "+0.0005..+0.002 (guess; no isolated public recipe; Unsloth keeps ssm_out Q8_0 through UD-IQ4_XS, Q6_K is between Q8_0 and shipped Q5_K at IQ3_S; R08#4)",
            "kld_label": "guess",
            "kernel": "same new v4 Q6_K dense matvec K=4096 NT 1..24 as T-121",
            "template": "decode NO; prefill YES (Q6_K dq)",
            "why": "T-121, second half of GDN Q6_K pair; 61.0 MB/token",
            "sources": ["tsplit.inc:444,509", "R08#4", "ADJUDICATION 42"],
        },
        "attention": {
            "label": "Attention projections q/k/v/out",
            "formula": "10 layers x (attn_q 17,825,792 + attn_k 1,114,112 + attn_v 1,114,112 + attn_output 8,912,896) B Q8_0 = 289,669,120 B; split (tsplit.inc:441,444; ts_slice:502-504), read once",
            "best_smaller": "Q6_K", "saved_gb": save(gb(attn_q8), "Q8_0", "Q6_K"),
            "alt_smaller": "Q5_K saves 102.2 MB, higher KLD",
            "kld": "+0.001..+0.004 (guess, high; Unsloth lowers attention to Q6_K only at UD-IQ3_S, whole-model KLD 0.0664 vs 0.0375 UD-Q4_K_XL; R08#4)",
            "kld_label": "guess",
            "kernel": "needs v4 Q6_K dense matvec AND attn_mv9 mixed-type extension; attn_mv9 fuses Q8_0 q/k/v + BF16 indexer in one launch (qwen35.hip:2945-2960); losing fusion costs ~0.09 ms/pass vs 0.083 ms byte ceiling (R08#5)",
            "template": "decode NO (attn_mv9 requires mv9_ok_q8/mv9_ok_bf); prefill YES (dq)",
            "why": "No net win at 1 col without mixed-type attn_mv9; low priority T-156",
            "sources": ["tsplit.inc:441,444", "qwen35.hip:2945-2960", "R08#5", "ADJUDICATION 42"],
        },
        "hc_up": {
            "label": "hc mixers: up (layer)",
            "formula": "80 x blk.*.hc_{attn,ffn}_up.weight Q8_0 2,228,224 B = 178,257,920 B/card; mirrored x2 (tsplit.inc:436-451 no slice; qwen4_host.inc:61-70) = 356,515,840 B aggregate",
            "best_smaller": "Q6_K", "saved_gb": save(gb(hcup_q8), "Q8_0", "Q6_K"),
            "alt_smaller": "down_inject Q8_0 kept; output_hc_up separately in hc_output row",
            "kld": "+0.0005..+0.0015 (guess; Unsloth ships hc_attn_up/hc_ffn_up Q6_K in UD-IQ4_XS/UD-IQ3_S, not isolated; R08#7)",
            "kld_label": "guess",
            "kernel": "Q6_K decoder in 16.8-24 KB mixer kernels k_q4_hcf/hcdown/hcup, k_hcw, k_hcfn, k_hcx; up K=256 is one 53-word Q6_K block in v4 tail layout; keep <32 KB code; prefill dq_supported Q6_K",
            "template": "decode NO (qwen4_host.inc:68-70 requires Wd/Wu Q8_0; qwen4_mixn.inc hardcodes q8v4_load/hcw_dot); prefill YES via gemm_->run_h",
            "why": "T-122; 81.3 MB/token aggregate saving; effective rate ~0.23 ms at PROFILE mixer rate",
            "sources": ["tsplit.inc:436-451", "qwen4_host.inc:61-70", "qwen4_mixn.inc:53,193,463,501,784,796", "R08#2,#7", "ADJUDICATION 42"],
        },
        "hc_down_inject": {
            "label": "hc mixers: down_inject (layer)",
            "formula": "80 x blk.*.hc_{attn,ffn}_down_inject.weight Q8_0 2,263,040 B real (N=260) = 181,043,200 B/card; mirrored x2 = 362,086,400 B aggregate; v4 N=260->320 rows pads 41,779,200 B/card VRAM only, not read (repack.cpp:44; qwen4_mixn.inc:53,501; gemm.hip:348)",
            "best_smaller": "Q6_K", "saved_gb": save(gb(hcdown_q8), "Q8_0", "Q6_K"),
            "alt_smaller": "Q5_K saves 127.8 MB, no public recipe; Unsloth keeps down_inject Q8_0 even at UD-IQ3_S",
            "kld": "+0.001..+0.003 (guess; no public recipe below Q8_0; R08#7; ADJUDICATION 42)",
            "kld_label": "guess",
            "kernel": "same Q6_K mixer decoder as hc_up; no extra launch for padded tail rows",
            "template": "decode NO (Q8_0-only fused mixer qwen4_host.inc:68-70); prefill YES (dq bounds rows>=N gemm.hip:348)",
            "why": "82.5 MB/token only if KLD passes; padding is VRAM 41.78 MB/card not HBM (T-152 dropped)",
            "sources": ["repack.cpp:39-47", "qwen4_mixn.inc:53,501", "gemm.hip:348", "qwen4_host.inc:68-70", "ADJUDICATION 5"],
        },
        "hc_output": {
            "label": "hc mixers: output_hc (up+down+norm)",
            "formula": "output_hc_up Q8_0 2,228,224 + output_hc_down Q8_0 2,228,224 + output_hc_norm F32 32,768 B per card; mirrored x2 = 8,978,432 B aggregate",
            "best_smaller": "Q6_K", "saved_gb": save(gb(hcout_q8), "Q8_0", "Q6_K"),
            "alt_smaller": "output_hc_down Q6_K same unpublished down recipe; norm F32 unchanged",
            "kld": "+0.0005..+0.0015 (guess; same mixer recipe; tiny bytes)",
            "kld_label": "guess",
            "kernel": "same Q6_K mixer decoder as hc_up",
            "template": "decode NO; prefill YES",
            "why": "tiny 2.0 MB saving if up+down converted; included for completeness",
            "sources": ["tsplit.inc:436-451", "qwen4_host.inc:61-70"],
        },
        "hc_norms": {
            "label": "hc mixers: norms (layer)",
            "formula": "80 x blk.*.hc_{attn,ffn}_norm.weight F32 32,768 B = 2,621,440 B/card; non-mat loaded F32 (model.cpp:52-53), mirrored x2 = 5,242,880 B aggregate",
            "best_smaller": "none (F32)", "saved_gb": 0.0,
            "alt_smaller": "F16 file would still load F32 vector (model.cpp:52-53) unless loader changes: max 2.6 MB",
            "kld": "n/a (keep F32; negligible bytes)",
            "kld_label": "n/a",
            "kernel": "none recommended; non-mat loader converts to F32",
            "template": "existing F32 vectors",
            "why": "0.14% of token bytes; not worth risk",
            "sources": ["model.cpp:52-53,92-98", "qwen35.hip:2239-2243"],
        },
        "lm_head": {
            "label": "LM head output.weight",
            "formula": "output.weight Q6_K 417,177,600 B; split rows {1,2} half/card (tsplit.inc:439), read once aggregate = 208,588,800 B/card",
            "best_smaller": "Q5_K", "saved_gb": save(gb(lm_q6), "Q6_K", "Q5_K"),
            "alt_smaller": "Q4_K saves 131.1 MB (0.165 ms ceiling / 0.174 ms at 378 GB/s/card); IQ4_XS saves 147.0 MB; KLD risk",
            "kld": "Q5_K +0.001..+0.003 (guess; unpublished, Unsloth never ships output.weight <Q6_K even UD-IQ3_S; llama.cpp boosts output 3x); Q4_K +0.003..+0.006 may exceed +0.004 step",
            "kld_label": "guess",
            "kernel": "extend lm9_pack/lm9/lm9_ok to Q5_K/Q4_K for NT 1..24 one read (currently lm9_ok requires row Q6_K K=2048 N%64==0, mv_gfx900.hip:452); keep rolled decode <32 KB; generic ROW splits >4 cols (mv.hip:559-567) re-reading head",
            "template": "decode NO for lm9 Q5_K/Q4_K (Q6_K only); prefill YES (dq)",
            "why": "T-123; 67.5 MB/token ceiling; measured lm9 378 GB/s/card gives 0.089 ms; borderline +0.5% gate",
            "sources": ["tsplit.inc:439", "mv_gfx900.hip:452-468", "mv.hip:558-567", "R08#6", "ADJUDICATION 42"],
        },
        "shared_expert": {
            "label": "Shared expert",
            "formula": "40 x 3 x *_shexp Q8_0 1,114,112 B =133,693,440 B + 40 x ffn_gate_inp_shexp F32 8,192 B=327,680 B; VRAM mirrored (tsplit.inc:436-451) but k_ffm reads half rows gate/up (qwen4_rsplit.inc:761,783-812) and half K down (:928,1010-1032): read once =134,021,120 B; shexp F32 read by BF16 copy half/card both cards =327,680 B",
            "best_smaller": "Q6_K", "saved_gb": save(gb(shared_q8), "Q8_0", "Q6_K"),
            "alt_smaller": "Q5_K saves 47.2 MB; shared Q5_K accepted only by q4_moe non-row path, not q4_moe_rs",
            "kld": "+0.0003..+0.001 (guess; Unsloth lowers shared expert to Q6_K only at UD-IQ3_S; no isolated recipe)",
            "kld_label": "guess",
            "kernel": "add Q6_K shared branch to k_ffn/k_ffm or route shared through Q6_K matvec; q4_moe_rs ok(shared) accepts only Q8_0 (qwen4_rsplit.inc:1163-1164), q4_moe accepts shared Q8_0 or Q5_K (qwen4_host.inc:823-826); prefill dq supports Q6_K",
            "template": "decode NO for Q6_K shared; prefill YES",
            "why": "30.5 MB/token; half-rows/card read once not doubled; ADJUDICATION 42",
            "sources": ["qwen4_rsplit.inc:761,783-812,928,1010-1032,1160-1165", "qwen4_host.inc:823-826", "R08#9"],
        },
        "routed_experts": {
            "label": "Routed experts",
            "formula": "40 layers x gate/up_exps Q4_K/Q5_K + down_exps Q5_K/Q6_K file bytes x expert_used_count/expert_count=8/256; split rows gate/up, columns down (tsplit.inc:445-446, rs_fcol:425-427) = 668,467,200 B aggregate (8 active experts, half/card)",
            "best_smaller": "all-Q4_K", "saved_gb": gb(expert_save_q4),
            "alt_smaller": "16 layers Q4_K/Q5_K, 16 Q5_K/Q6_K, 8 Q4_K/Q6_K; all-Q4_K changes 16 gate/up Q5_K->Q4_K and 24 down (16 Q5_K, 8 Q6_K)->Q4_K",
            "kld": "+0.003..+0.010, GSM8K risk high (guess; UD recipes boost 5/6-bit down and keep experts mixed; unpublished all-Q4_K)",
            "kld_label": "guess",
            "kernel": "instantiate k_ffn/k_ffm<Q4_K,Q4_K>: current instantiations only Q4_K/Q5_K, Q4_K/Q6_K, Q5_K/Q5_K, Q5_K/Q6_K (qwen4_rsplit.inc:1176-1180,1245-1249); fm_kq<Q4_K> already exists; prefill mmqk_pk supports Q4_K",
            "template": "decode NO for Q4_K down (template instantiation missing); prefill YES",
            "why": "Largest single bytes-per-token class 0.668 GB; all-Q4_K saves 102 MB but high accuracy/GSM8K risk; measure T-124 first",
            "sources": ["tsplit.inc:445-446", "qwen4_rsplit.inc:1176-1180,1245-1249", "R08", "ADJUDICATION 42"],
        },
        "router": {
            "label": "Router (ffn_gate_inp)",
            "formula": "40 x ffn_gate_inp.weight F32 2,097,152 B =83,886,080 B; q4_moe_rs reads BF16 copy both cards: 2 x 256x2048x2 B/layer =83,886,080 B = F32 unique (qwen4_rsplit.inc:1193-1210); mirrors x2 not applied to HBM because copy is half size",
            "best_smaller": "keep BF16 copy (Q8_0 hypothetical)", "saved_gb": 0.0,
            "alt_smaller": "Q8_0 router would save 39.3 MB/token (46.9% of BF16 read) but route ties/accuracy risk high and no template; ADJUDICATION 42 says keep router BF16",
            "kld": "Q8_0 guess +0.001..+0.005 and top-8 route flips; keep exact BF16 copy (note BF16 copy is already exact because router weights are BF16-valued)",
            "kld_label": "guess/keep",
            "kernel": "none for BF16 copy (existing k_bf16_pack + k_ffn router); Q8_0 would need new router kernel",
            "template": "existing BF16 path YES; quantized router NO",
            "why": "0.0839 GB already half of hypothetical F32 mirrored; no standalone ticket",
            "sources": ["qwen4_rsplit.inc:1193-1210,1200-1206", "qwen35.hip:3367-3397", "ADJUDICATION 42"],
        },
        "ple": {
            "label": "PLE (layer 1 key/value + tiny conv/norms)",
            "formula": "ple_key BF16 33,554,432 B + ple_value BF16 8,388,608 B per card, mirrored x2 =83,886,080 B; ple_conv1d F16 file 65,536 B loaded as F32 131,072 B/card (model.cpp:52-53) x2=262,144 B; 3 F32 norms 32,768 B/card x2=196,608 B; total 84,344,832 B aggregate (file-basis 84,213,760 B)",
            "best_smaller": "Q8_0 key/value (not recommended)", "saved_gb": save(gb(ple_kv_read), "BF16", "Q8_0"),
            "alt_smaller": "conv/norm non-mat F32 read unaffected by file type; PLE table per_layer_token_embd is host mmap",
            "kld": "unknown, guess +0.001..+0.005 (PLE feeds layer input; no public recipe; Unsloth keeps PLE BF16/F32)",
            "kld_label": "guess",
            "kernel": "new Q8 PLE matvec / mv9 extension (current PLE uses mv_f32 and ple_mv9 requires mv9_ok_bf, qwen35.hip:2963-2966); breaks 2-matrix fusion",
            "template": "decode NO for Q8; current BF16 YES (mv_f32/ple_mv9); prefill GEMM dq",
            "why": "0.084 GB mirrored; no standalone ticket (ADJUDICATION 42); PLE host gather is separate 0.0158 ms/token measured",
            "sources": ["tsplit.inc:436-451", "model.cpp:52-53,92-98", "qwen4_host.inc:470-474,483-497", "qwen35.hip:2963-2966", "R14#8"],
        },
        "indexer": {
            "label": "Indexer (QSA projections)",
            "formula": "10 x (q_proj BF16 2,097,152 + k_proj BF16 524,288 + q/k F32 norms 1,024) B =26,224,640 B unique; mirrored x2 =52,449,280 B aggregate (tsplit.inc:436-451; qwen4_host.inc:522; qwen4_qsa.inc:861). Release ctx 196608>lim=2051 sets idx_on_ (qwen4_qsa.inc:568-572); q_proj read only at pos>lim (mtp/long context)",
            "best_smaller": "Q8_0 q/k (not recommended)", "saved_gb": save(gb(indexer_bf_read), "BF16", "Q8_0"),
            "alt_smaller": "at pos<=lim q_proj (41.94 MB aggregate) not read: total 3.62446 GB/token; ctx<=2051 QSA off: indexer 0, total 3.61396 GB/token",
            "kld": "unknown, guess not measured; indexer accuracy sensitive; Unsloth keeps BF16",
            "kld_label": "guess",
            "kernel": "new Q8 indexer matvec and mixed-type attn_mv9 (attn_mv9 requires mv9_ok_bf for indexer, qwen35.hip:2949-2952); breaks 5-matrix fusion",
            "template": "decode NO for Q8; current BF16 YES in attn_mv9/mv_f32",
            "why": "0.0524 GB steady-state long context (0.0419 q_proj + 0.0105 k_proj); keep BF16; q_proj inclusion is why 3.6666 already covers QSA long context",
            "sources": ["tsplit.inc:436-451", "qwen4_qsa.inc:568-572,827-861", "qwen4_host.inc:519-533", "qwen35.hip:2943-2960"],
        },
        "gdn_state": {
            "label": "GDN state (read+write)",
            "formula": "30 layers x ssm_a.ne0=32 x ssm_norm.ne0=128^2 x 4 B x 2 (read+write) =125,829,120 B aggregate (forge/gguf.py:105-114); row split halves ssm heads/card (tsplit.inc:463-468), per-card 62,914,560 B",
            "best_smaller": "FP16/BF16 state (not recommended)", "saved_gb": gb(state / 2),
            "alt_smaller": "halves read+write (0.0629 GB aggregate, 0.079 ms ceiling); architecture spec FP32; accuracy drift long generation unmeasured",
            "kld": "unknown/high (architecture spec FP32; R08 open question; no measurement)",
            "kld_label": "guess",
            "kernel": "requires F16/BF16 state storage and changes to k_gdn_head / GDN prefill scan kernels (state allocated F32 qwen35.hip:2552)",
            "template": "NO (state fixed F32)",
            "why": "125.8 MB read+write; keep F32 (ADJUDICATION 42 no standalone ticket)",
            "sources": ["forge/gguf.py:105-114", "qwen35.hip:2552", "tsplit.inc:463-468", "R08 open question"],
        },
        "gdn_small": {
            "label": "GDN small (alpha/beta, conv1d, a, dt, norm)",
            "formula": "30 x (ssm_beta_alpha Q8_0 139,264 B split + ssm_conv1d F32 131,072 B split + ssm_a 128 B split + ssm_dt.bias 128 B split + ssm_norm F32 512 B mirrored F32 buffer) =8,148,480 B aggregate (unique 8,133,120 B; non-mat F32 loader model.cpp:52-53)",
            "best_smaller": "Q6_K beta_alpha only", "saved_gb": save(gb(gdn_small_ba), "Q8_0", "Q6_K"),
            "alt_smaller": "conv1d F32->F16 file does not reduce read because non-mat loader buffers F32; total possible <=0.003 GB",
            "kld": "guess beta/alpha gates sensitive; conv precision moderate; no public recipe; keep",
            "kld_label": "guess",
            "kernel": "widen beta_alpha type support / gdn_ab_raw; negligible gain",
            "template": "decode NO for Q6 beta_alpha; current Q8_0/F32 YES",
            "why": "0.0081 GB total; not worth kernel work",
            "sources": ["model.cpp:52-53", "tsplit.inc:447,506-508", "qwen35.hip:3186-3215", "forge/gguf.py:20,105-114"],
        },
        "norms": {
            "label": "Norms (attn q/k RMS gammas)",
            "formula": "20 x attn_q_norm/attn_k_norm F32 1,024 B =20,480 B unique; non-mat loaded F32, mirrored x2 =40,960 B aggregate (tsplit.inc:447; model.cpp:52-53)",
            "best_smaller": "none (F32)", "saved_gb": 0.0,
            "alt_smaller": "F16 file would still load F32 vector; max saving <0.02 MB",
            "kld": "n/a (keep F32)",
            "kld_label": "n/a",
            "kernel": "none recommended",
            "template": "existing F32 vectors",
            "why": "0.041 MB; negligible",
            "sources": ["model.cpp:52-53", "tsplit.inc:447", "qwen35.hip:2239-2243"],
        },
        "dead_blk40": {
            "label": "Dead blk.40 (old built-in MTP block)",
            "formula": "30 x blk.40.* file 593,886,208 B; skipped when --mtp-file loads separate 12-07 head (qwen35.hip:2429-2430,2475; docs/mtp-head.md:12); ceilings-counted contribution 0.048815104 GB; HBM read 0 B/token",
            "best_smaller": "removed/dead", "saved_gb": 0.0,
            "alt_smaller": "file bytes 0.5939 GB unused; ceilings.json still counts its 48.8 MB/token (lumped into classes)",
            "kld": "n/a (not loaded)",
            "kld_label": "n/a",
            "kernel": "none",
            "template": "n/a",
            "why": "Excluding it is the main correction vs ceilings.json 3.2803 GB/token",
            "sources": ["qwen35.hip:2429-2430,2475", "docs/mtp-head.md:10-12,31-34", "results/ceilings.json"],
        },
        "host_embeddings": {
            "label": "Host embeddings (token_embd + per_layer_token_embd)",
            "formula": "token_embd IQ4_NL 286,065,920 B + per_layer_token_embd IQ4_NL 11,520,257,984 B, file 11.806 GB host mmap; embedding/ngram row lookups on host, no HBM weight stream (forge/gguf.py:19,99)",
            "best_smaller": "n/a host", "saved_gb": 0.0,
            "alt_smaller": "not in HBM token budget",
            "kld": "n/a",
            "kld_label": "n/a",
            "kernel": "host gather (PLE host gather 0.0158 ms/token measured)",
            "template": "existing host lookup",
            "why": "Excluded from 3.6664 GB/token HBM budget by forge/gguf.py:99 and engine host mmap",
            "sources": ["forge/gguf.py:18-19,99", "qwen4_host.inc:434-466", "R14#8"],
        },
    }

    # effective-rate assignment per row
    eff_ideal = {}
    for k, r in R.items():
        if k in live_excluded:
            continue
        per_card_gb = r["read_bytes"] / 2 / 1e9
        ideal = per_card_gb / HBM_CARD * 1000  # = aggregate/796.3
        ideal_agg = r["read_bytes"] / 1e9 / HBM_AGG * 1000
        if k in ("hc_up", "hc_down_inject", "hc_norms", "hc_output"):
            rate, src = eff_mix_rate, f"PROFILE parts width1 mixers {prof_mix_ms_card1} ms/{gb(mix_card):.3f} GB/card = {eff_mix_rate:.1f} GB/s/card (card0 {eff_mix_rate0:.1f})"
            meff = per_card_gb / eff_mix_rate * 1000
        elif k == "lm_head":
            rate, src = lm_eff_rate, "measured lm9 0.552 ms for 208.6 MB/card = 378 GB/s/card (commit 5a5d470; R08#6)"
            meff = per_card_gb / rate * 1000
        elif k in ("routed_experts", "shared_expert", "router"):
            rate, src = eff_ffn_rate, f"PROFILE parts width1 FFN {prof_ffn_ms_card1} ms/{gb(ffn_card):.3f} GB/card = {eff_ffn_rate:.1f} GB/s/card (card0 {eff_ffn_rate0:.1f}); bucket includes k_ffm xswap/underuse, not pure HBM"
            meff = per_card_gb / rate * 1000
        else:
            rate, src = pass_eff_rate_card, f"amortized whole-pass width1 9.01 ms: {pass_eff_agg:.1f} GB/s aggregate = {pass_eff_rate_card:.1f} GB/s/card; no valid PROFILE GDN/attention bucket (negative)"
            meff = per_card_gb / rate * 1000
        eff_ideal[k] = {"ms_ideal_39815_card": ideal, "ms_ideal_7963_agg": ideal_agg,
                        "eff_rate_card_gbs": rate, "eff_rate_source": src, "ms_eff": meff}

    # ---- build JSON rows ----
    row_order = ["gdn_qkv_gate", "gdn_ssm_out", "attention", "hc_up", "hc_down_inject", "hc_output", "hc_norms",
                 "lm_head", "shared_expert", "routed_experts", "router", "ple", "indexer", "gdn_state",
                 "gdn_small", "norms", "dead_blk40", "host_embeddings"]
    out_rows = []
    for k in row_order:
        r = R[k]
        m = META[k]
        row = {
            "id": k, "label": m["label"], "tensors": r["count"],
            "file_gb": n(gb(r["file_bytes"])), "unique_read_gb": n(gb(r["unique_bytes"])),
            "read_gb_aggregate": n(gb(r["read_bytes"])),
            "read_gb_per_card": n(gb(r["read_bytes"] / 2)),
            "excluded_from_plain_total": k in live_excluded,
            "types_file_gb": {t: n(gb(b)) for t, b in sorted(r["types_file"].items())},
            "types_read_gb": {t: n(gb(b)) for t, b in sorted(r["types_read"].items())},
            "v4_padding_vram_gb_per_card": n(gb(r["pad_card_bytes"])),
            "formula": m["formula"],
            "best_smaller": m["best_smaller"], "bytes_saved_gb": n(m["saved_gb"]),
            "alt_smaller": m["alt_smaller"],
            "kld_expectation": m["kld"], "kld_source_label": m["kld_label"],
            "kernel_needed": m["kernel"], "existing_template_accepts": m["template"],
            "why": m["why"], "sources": m["sources"],
        }
        if k in eff_ideal:
            row.update({
                "ms_pass_39815_gbs_card": n(eff_ideal[k]["ms_ideal_39815_card"]),
                "ms_pass_7963_gbs_agg": n(eff_ideal[k]["ms_ideal_7963_agg"]),
                "ms_saved_ideal_7963": n(gb(m["saved_gb"]) / HBM_AGG * 1000),
                "ms_pass_effective": n(eff_ideal[k]["ms_eff"]),
                "effective_rate_gbs_card": n(eff_ideal[k]["eff_rate_card_gbs"]),
                "effective_rate_source": eff_ideal[k]["eff_rate_source"],
            })
        out_rows.append(row)

    # ---- MTP JSON rows ----
    mtp_meta = {
        "mtp_attn": ("MTP head: attention q/k/v/out", "4 Q8_0 tensors 28,966,912 B; rs_mtp splits rows/cols (tsplit.inc:429-434,441,444) read once", "Q6_K", save(gb(MR['mtp_attn']['read_bytes']), "Q8_0", "Q6_K"), "5.3% of block read; part of T-168"),
        "mtp_experts": ("MTP head: routed experts (8/256 active)", "3 x 285,212,672 B Q8_0 x 8/256 =26,738,688 B; split rows/cols (tsplit.inc:443-446; rs_mtp 429-434)", "Q6_K", save(gb(MR['mtp_experts']['read_bytes']), "Q8_0", "Q6_K"), "25.0% of block read; active 8 experts/step"),
        "mtp_shared": ("MTP head: shared expert", "3 x 1,114,112 B Q8_0 read once by k_ffn half rows/K (qwen4_rsplit.inc:274,306-308,364,495)", "Q6_K", save(gb(MR['mtp_shared']['read_bytes']), "Q8_0", "Q6_K"), "3.1% of block read"),
        "mtp_hc": ("MTP head: hc mixers + nextn.hc_head (mirrored)", "9 tensors (hc layer up/down/norms + nextn.hc_head down/up/norm) Q8_0/F32: 13,537,280 B/card, mirrored x2 =27,074,560 B; N=260 down wraps tail (qwen4_mixn.inc:53,501)", "Q6_K", save(gb(MR['mtp_hc']['read_bytes'] - 2 * (2 * 32768 + 32768)), "Q8_0", "Q6_K"), "25.3% of block read (mirrored)"),
        "mtp_nextn": ("MTP head: nextn.eh_proj (mirrored)", "blk.40.nextn.eh_proj.weight Q8_0 8,912,896 B; rs_slice default mirrored (tsplit.inc:436-451), both cards read =17,825,792 B", "Q6_K", save(gb(MR['mtp_nextn']['read_bytes']), "Q8_0", "Q6_K"), "16.6% of block read"),
        "mtp_router": ("MTP head: router + shexp vector", "ffn_gate_inp F32 2,097,152 + shexp F32 8,192 B; BF16 copies both cards =2,105,344 B (qwen4_rsplit.inc:1193-1210)", "keep BF16", 0.0, "1.9% of block read; exact BF16 copy"),
        "mtp_indexer": ("MTP head: indexer k_proj + norms", "k_proj BF16 524,288 B + q/k F32 norms 1,024 B; BF16/F32 not Q8_0 -> mirrored x2 =1,050,624 B (qwen4_host.inc:522)", "keep BF16", 0.0, "0.9% of block read; read whenever idx_on_"),
        "mtp_indexer_qproj": ("MTP head: indexer q_proj (past lim)", "q_proj BF16 2,097,152 B mirrored x2 =4,194,304 B; read only pos0+1>lim=2051 via attn_mv9/q4_attn (qwen35.hip:2955-2959; qwen4_qsa.inc:830,861)", "keep BF16", 0.0, "3.9% extra when past lim; release long context"),
        "mtp_norms": ("MTP head: attn/enorm/hnorm F32 norms", "attn_q/k_norm 1,024+1,024 + nextn.enorm 8,192 + nextn.hnorm 32,768 =43,008 B/card; non-mat F32 mirrored x2 =86,016 B", "none (F32)", 0.0, "0.08% of block read"),
    }
    mtp_rows = []
    for k, (label, formula, best, sav, why) in mtp_meta.items():
        m = MR[k]
        mtp_rows.append({
            "id": k, "label": label, "tensors": m["count"],
            "file_gb": n(gb(m["file_bytes"])), "read_gb_draft_step": n(gb(m["read_bytes"])),
            "read_gb_per_card_draft_step": n(gb(m["read_bytes"] / 2)),
            "formula": formula, "best_smaller": best, "bytes_saved_gb_per_step": n(sav),
            "ms_at_7963_gbs_per_step": n(gb(m["read_bytes"]) / HBM_AGG * 1000),
            "ms_at_39815_gbs_card_per_step": n(gb(m["read_bytes"] / 2) / HBM_CARD * 1000),
            "ms_saved_7963_per_step": n(gb(sav) / HBM_AGG * 1000),
            "kld_expectation": "Q6_K/Q5_K head guess +0.0005..+0.005 (unpublished; Unsloth Q5_K/Q6_K 605 MB head slower on MI50 173.8 vs 177.8 tok/s Q8_0, docs/mtp-head.md:82-83); T-168 gates",
            "kld_source_label": "guess", "why": why,
            "kernel_needed": "routed Q5_K/Q6_K templates accepted (k_ffn/k_ffm qwen4_rsplit.inc:1176-1180); attention/mixer Q6_K depend T-121/T-122; shared must stay Q8_0 for q4_moe_rs (qwen4_rsplit.inc:1163); e8 branch is Q8_0-only (qwen4_host.inc:817-818)",
            "existing_template_accepts": "partial: routed gate Q4_K/Q5_K + down Q5_K/Q6_K accepted; Q8_0 shared accepted; attention/mixer Q6_K not accepted; all-Q5_K shared needs q4_moe_rs change",
        })
    mtp_summary = {
        "file_gb": n(gb(mtp_file)),
        "file_sha256": "da9dd83a653cb3cc92aa60e8dee2feacc6ac3ea6204912f5480c2b093f8ae265",
        "q8_0_read_gb_per_step": n(gb(mtp_q8_read)),
        "block_gb_per_step_short_ctx_no_qproj": n(gb(mtp_block_short)),
        "block_gb_per_step_long_ctx_with_qproj": n(gb(mtp_block_long)),
        "draft_lm_rows_gb_per_step": n(gb(draft_lm_rows)),
        "total_gb_per_step_short": n(gb(mtp_block_short + draft_lm_rows)),
        "total_gb_per_step_long": n(gb(mtp_block_long + draft_lm_rows)),
        "ms_block_short_7963": n(gb(mtp_block_short) / HBM_AGG * 1000),
        "ms_block_long_7963": n(gb(mtp_block_long) / HBM_AGG * 1000),
        "ms_lm_rows_7963": n(gb(draft_lm_rows) / HBM_AGG * 1000),
        "ms_lm_rows_measured_378_card": n(gb(draft_lm_rows / 2) / lm_eff_rate * 1000),
        "total_ms_short_7963": n(gb(mtp_block_short + draft_lm_rows) / HBM_AGG * 1000),
        "total_ms_long_7963": n(gb(mtp_block_long + draft_lm_rows) / HBM_AGG * 1000),
        "draft_lm_q5_save_gb_step": n(gb(save(draft_lm_rows, "Q6_K", "Q5_K"))),
        "draft_lm_q5_save_ms_7963": n(gb(save(draft_lm_rows, "Q6_K", "Q5_K")) / HBM_AGG * 1000),
        "draft_lm_q5_save_ms_378": n(gb(save(draft_lm_rows, "Q6_K", "Q5_K") / 2) / lm_eff_rate * 1000),
        "draft_lm_q4_save_gb_step": n(gb(save(draft_lm_rows, "Q6_K", "Q4_K"))),
        "q6_all_q8_save_gb_step": n(gb(save(gb(mtp_q8_read), "Q8_0", "Q6_K"))),
        "q5_all_q8_save_gb_step": n(gb(save(gb(mtp_q8_read), "Q8_0", "Q5_K"))),
        "unsloth_q5q6_head_measured": "605 MB file vs 915 MB; measured 173.8 tok/s vs 177.8 Q8_0 on MI50 (other machine; docs/mtp-head.md:82-83)",
        "note": "per single-pair MTP draft step (q4_mtp want_logits=true): head block read once + draft lm rows (output.weight rows 0..65535); draft0 multi-pair call reads head weights once and one lm row set. Head block 0.10719 GB (no q_proj) / 0.11138 GB (q_proj active past lim=2051). Adjudication quotes ~0.109 GB block + 0.110 GB rows = 0.219 GB; exact 0.21729 (short) / 0.22149 (long). Stale ticket how 0.085 GB omitted nextn.eh_proj/nextn.hc_head/mirroring.",
    }

    # ---- crosschecks ----
    # ceilings
    ceilings_delta = gb(total_read) - ceil_no_blk  # extra mirror etc from unique no-blk
    extra_mirror = {
        "hc_mirror": gb(R["hc_up"]["read_bytes"] + R["hc_down_inject"]["read_bytes"] + R["hc_norms"]["read_bytes"] + R["hc_output"]["read_bytes"]) - gb(R["hc_up"]["unique_bytes"] + R["hc_down_inject"]["unique_bytes"] + R["hc_norms"]["unique_bytes"] + R["hc_output"]["unique_bytes"]),
        "ple_mirror_plus_f32_conv": gb(R["ple"]["read_bytes"]) - gb(R["ple"]["unique_bytes"]),
        "indexer_mirror": gb(R["indexer"]["read_bytes"]) - gb(R["indexer"]["unique_bytes"]),
        "norms_mirror": gb(R["norms"]["read_bytes"]) - gb(R["norms"]["unique_bytes"]),
        "gdn_small_mirror": gb(R["gdn_small"]["read_bytes"]) - gb(R["gdn_small"]["unique_bytes"]),
    }
    cross = {
        "ceilings_json": {
            "file": "results/ceilings.json",
            "gb_per_token_reported": ceil["gb_per_token"],
            "gb_per_token_exact_from_header": n(gb(getattr(gguf, "bytes_per_token")(kv, ts).get("x", {"bytes": 0}))) if False else n(sum(v["bytes"] for v in gguf.bytes_per_token(kv, ts).values()) / 1e9),
            "no_blk40_unique_gb": n(gb(ceil_no_blk)),
            "dead_blk40_ceilings_contribution_gb": n(gb(sum(v["bytes"] for v in gguf.bytes_per_token(kv, ts).values()) - ceil_no_blk)),
            "our_read_gb": n(gb(total_read)),
            "our_extra_over_ceilings_gb": n(ceilings_delta),
            "extra_mirror_gb": {k: n(v) for k, v in extra_mirror.items()},
            "explanation": "ceilings.json counts unique file bytes 3.2803 (incl. dead blk.40 0.048815 and nextn-skipped mtp class) and no mirrored extra; our read = 3.231494656 unique live main + 0.434910208 extra mirror/F32-conv = 3.666404864 GB/token. ceilings.json by_class also lumps GDN+attention and includes blk.40 in classes; types omit blk.40? blk.40 Q5_K appears in types.",
        },
        "r01": {
            "reported_per_card_gb": 1.76,
            "our_per_card_gb": n(gb(total_read / 2)),
            "r01_components_mb": {"mixers": 405.5, "MoE": 413.0, "GDN": 539.0, "attention": 150.1, "PLE": 41.9, "LM_head": 208.6, "state": 0.0},
            "reconciliation_mb": {
                "mixers": n(gb(R["hc_up"]["read_bytes"] + R["hc_down_inject"]["read_bytes"] + R["hc_norms"]["read_bytes"] + R["hc_output"]["read_bytes"]) / 2 * 1000, 3),
                "moe_experts_shared_router": n(gb(R["routed_experts"]["read_bytes"] + R["shared_expert"]["read_bytes"] + R["router"]["read_bytes"]) / 2 * 1000, 3),
                "gdn_proj_plus_small": n(gb(R["gdn_qkv_gate"]["read_bytes"] + R["gdn_ssm_out"]["read_bytes"] + R["gdn_small"]["read_bytes"]) / 2 * 1000, 3),
                "attention_plus_indexer": n(gb(R["attention"]["read_bytes"] + R["indexer"]["read_bytes"]) / 2 * 1000, 3),
                "ple": n(gb(R["ple"]["read_bytes"]) / 2 * 1000, 3),
                "lm_head": n(gb(R["lm_head"]["read_bytes"]) / 2 * 1000, 3),
                "gdn_state": n(gb(R["gdn_state"]["read_bytes"]) / 2 * 1000, 3),
            },
            "deltas_mb": {
                "mixers": "+39.125 MB over (R01 counted v4 padding +41.779 MB but omitted hc norms 2.654 MB)",
                "moe": "+30.187 MB under (R01 used one Q4_K/Q5_K layer tuple for all 40; actual 16 Q4/Q5, 16 Q5/Q6, 8 Q4/Q6 -> +30.15 MB experts; rounded shared/router ~0.04 MB)",
                "gdn": "-0.152 MB (R01 ~539 rounded; actual 538.848 MB)",
                "attention": "+20.959 MB under (R01 counted indexer k_proj 5.24 MB/card only; omitted q_proj 20.97 MB/card read past lim=2051)",
                "ple": "+0.272 MB (R01 41.9 approx; engine reads F32 conv buffer: 42.172 MB/card)",
                "lm_head": "-0.011 MB (rounding)",
                "gdn_state": "+62.915 MB omitted by R01 (state read+write 125.829 MB aggregate)",
            },
            "explanation": "R01 stated components sum 1,758.1 MB/card; our exact 1,833.20 MB/card. Net +75.0 MB: +62.9 state, +21.0 indexer q_proj, +30.2 expert tuples, -39.1 padding/norms, +0.3 PLE, small rounding. R01's 1.76 GB/card is weight-only/approx and not the HBM ledger.",
        },
        "r08": {
            "r08_unique_file_gb_full_blk40": 3.2803,
            "unique_no_blk40_gb": n(gb(ceil_no_blk)),
            "matching_unique_rows": "R08 per-class file sums match our unique_read_gb (no blk40): gdn/attn 1.359217, experts 0.668467, lm 0.417178, hc 0.366412, shared 0.134021, state 0.125829, router 0.083886, PLE 0.042107, indexer 0.026225, gdn small 0.008133, norms 0.000020",
            "read_vs_unique_differences": {
                "hc_mirrored_x2": n(extra_mirror["hc_mirror"]),
                "ple_mirrored_x2_plus_f32_conv": n(extra_mirror["ple_mirror_plus_f32_conv"]),
                "indexer_mirrored_x2": n(extra_mirror["indexer_mirror"]),
                "norms_mirrored_x2": n(extra_mirror["norms_mirror"]),
                "gdn_small_ssm_norm_mirror": n(extra_mirror["gdn_small_mirror"]),
                "router_bf16_copy_is_same_as_f32_unique": 0.0,
                "shared_read_once_same_as_unique": 0.0,
                "padding_not_read": "0 (41.779 MB/card VRAM only)",
            },
            "explanation": "R08's per-class sums are correct unique file bytes (3.2315 live without blk.40; 3.2803 including blk40); the engine reads 3.666405 GB/token because hc/PLE/indexer/norms mirrored and PLE conv F16 buffers F32. R08 did not count router BF16 copy separately (equals F32 unique) and correctly noted shared read once.",
        },
        "profile_effective": {
            "decode_kernel_profile": "INVALID: PROFILE.md:67-76 decode section has only 4 rocclr copy/fill kernels, 6.64 ms total from failed ctx-4096 run; no per-class weight kernel profile (ADJUDICATION 16; T-158)",
            "parts_width1_card1_ms": 8.662, "parts_width1_card0_ms": 8.708,
            "mixers_bucket_ms": {"card1": prof_mix_ms_card1, "card0": prof_mix_ms_card0},
            "mixers_bytes_gb_per_card": n(gb(mix_card)),
            "mixers_effective_gbs_card": {"card1": n(eff_mix_rate, 2), "card0": n(eff_mix_rate0, 2)},
            "ffn_bucket_ms": {"card1": prof_ffn_ms_card1, "card0": prof_ffn_ms_card0},
            "ffn_bytes_gb_per_card": n(gb(ffn_card)),
            "ffn_effective_gbs_card": {"card1": n(eff_ffn_rate, 2), "card0": n(eff_ffn_rate0, 2)},
            "lm_head_measured_gbs_card": lm_eff_rate,
            "whole_pass_amortized_gbs_agg": n(pass_eff_agg, 2),
            "whole_pass_amortized_gbs_card": n(pass_eff_card, 2),
            "invalid_buckets": "gdn -0.011 ms, attention -0.004 ms at width1 (PROFILE.md:6,14; qwen35.hip:3044-3078 inner part events); cannot derive GDN/attention/state/indexer effective rates. FFN bucket includes k_ffm xswap exchange; mixer bucket includes k_hcw swaps and underuse; effective rates for underutilized kernels are unproven (ADJUDICATION 14; risk note).",
        },
        "task_how_stale": {
            "task_how_text": "~3.76 GB/token, ~212 tok/s stream bound",
            "review_note_and_adjudication": "3.6666 GB/token, 217.2 tok/s floor; unique main 3.2315 without blk.40",
            "our_measured": f"{gb(total_read):.6f} GB/token, {HBM_AGG / gb(total_read):.2f} tok/s",
            "explanation": "The 3.76/212 figure came from quant r1 counting the v4-padded hc down_inject rows (83.558 MB aggregate) as HBM traffic; kernel r2 and ADJUDICATION 5 proved default kernels wrap lane&3 and prefill k_dq_q8v4 bounds rows (qwen4_mixn.inc:53,501,784,796; gemm.hip:348), so padding is VRAM-only and T-152 was dropped. 3.6664 + 0.0836 = 3.7500, close to 3.76; refuse 3.76/212 per ADJUDICATION 5. The 0.085 GB MTP block in how is also stale (omitted nextn.eh_proj/nextn.hc_head/mirroring): measured 0.10719 GB short / 0.11138 GB long + 0.11010 lm rows = 0.21729/0.22149 GB/draft step (review_note 0.219).",
        },
    }

    # proposed forge/gguf.py change text
    proposal = {
        "no_edit_made": True,
        "summary": "Controller should revise forge/gguf.py (read-only in this ticket) and regenerate results/ceilings.json",
        "changes": [
            "Exclude all blk.<n_layer>.* tensors (il >= block_count - nextn_predict_layers = 40) from bytes_per_token when the separate --mtp-file head is used; report dead blk.40 file bytes (593,886,208 B) and its old ceiling contribution (0.048815 GB/token) separately.",
            "Split CLASSES into ledger classes: gdn_qkv_gate, gdn_ssm_out, attention (q/k/v/out), hc_up, hc_down_inject, hc_output, hc_norms, lm_head, shared_expert (incl. ffn_gate_inp_shexp F32), routed_experts, router (ffn_gate_inp only), ple, indexer, gdn_state (synthetic formula), gdn_small, norms; keep host/mtp excluded.",
            "Apply row-split read rules from tsplit.rs_slice/ts_slice: mirrored classes hc_*, ple_*, indexer.*, attn/hc/ple/indexer/ssm norms, gdn small ssm_norm read twice aggregate; split classes (attn projections incl. attn_qkv_gate/ssm_out, lm head, routed experts) read once aggregate; shared expert VRAM mirrored but k_ffm reads half rows/card and half K/card so count once; router reads BF16 copy on both cards = F32 unique bytes (not 2x F32); experts scaled expert_used_count/expert_count=8/256.",
            "Compute v4 padding n_rg=(N+63)/64 and rg_bytes per repack.cpp:39-47 per card as VRAM-only field; do NOT add padded rows to HBM read bytes (default kernels wrap tail rows: qwen4_mixn.inc:53,501,784,796; gemm.hip:348).",
            "For non-matrix tensors, model.cpp:52-53 loads vectors as F32 (elements*4 bytes) and mirrors them; this adds 131,072 B aggregate for ple_conv1d F16 vs file bytes and uses F32 buffer size for norms.",
            "Indexer: release ctx 196608 > lim=2051 sets idx_on_ (qwen4_qsa.inc:568-572); read mirrored q_proj+k_proj at positions >lim (3.666405 GB/token), omit q_proj at positions <=lim (3.624462 GB/token) or entire indexer when ctx<=2051/QSA off (3.613956 GB/token); report condition explicitly.",
            "Add separate MTP-head ledger from read_split(mtp path): apply rs_mtp split for Q8_0 attn_q/k/v/output and routed experts scaled 8/256; mirrored hc, nextn.eh_proj, nextn.hc_head, router BF16 copy, BF16 indexer, F32 norms; shared expert read once; add draft lm rows = draft_vocab/n_vocab * output.weight bytes (65536/248320*417,177,600 = 0.110100480 GB); report 0.107190 GB block short / 0.111385 GB long (q_proj) + 0.110100 GB rows = 0.217291/0.221485 GB per draft step, not added to main token bytes.",
            "Update ceilings: gb_per_token = engine read 3.666405 (not unique 3.2803); plain tok/s = 2*398.15/3.666405 = 217.19 for long-context steady state; keep unique-file ideal separately (3.231495 without blk40); for MTP estimates replace hardcoded 4.5% draft cost (gguf.py:125,129) with separate head cost 0.217291..0.221485 GB per draft step and corrected expert/state extra; ms columns at 398.15/796.3 GB/s and measured effective rates.",
            "Keep prefill hardcoded 5.99/16.41 until T-162/T-141; do not touch forge/ in this ticket.",
        ],
    }

    # ---- write JSON ----
    summary = {
        "ticket": "T-153",
        "generated_by": "results/quant-ledger.py (CPU-only, read-only forge/gguf.py import)",
        "files": {
            "main": {"path": str(MAIN), "parts": 2, "main_bytes": 36239364384,
                     "note": "read_split reads both -00001-of-00002 and -00002-of-00002"},
            "mtp": {"path": str(MTP), "bytes": mtp_file,
                    "sha256": "da9dd83a653cb3cc92aa60e8dee2feacc6ac3ea6204912f5480c2b093f8ae265"},
            "ceiling_json": "results/ceilings.json",
            "profile": "results/profile/PROFILE.md",
        },
        "aggregate_plain_token": {
            "unique_main_no_blk40_gb": n(gb(ceil_no_blk)),
            "unique_main_no_blk40_ceilings_style": n(gb(total_unique)),
            "read_gb_aggregate": n(gb(total_read)),
            "read_gb_per_card": n(gb(total_read / 2)),
            "ms_at_39815_gbs_card": n(gb(total_read / 2) / HBM_CARD * 1000),
            "ms_at_7963_gbs_agg": n(gb(total_read) / HBM_AGG * 1000),
            "stream_bound_toks": n(HBM_AGG / gb(total_read), 2),
            "measured_width1_pass_ms": PASS_MS_W1,
            "measured_pass_ratio_to_floor": n(PASS_MS_W1 / (gb(total_read) / HBM_AGG * 1000), 3),
            "floor_pct_of_pass": n((gb(total_read) / HBM_AGG * 1000) / PASS_MS_W1 * 100, 1),
            "early_token_pos_le_2051_no_qproj_gb": n(gb(total_read - sum(rb for name, typ, b, ub, rb in R["indexer"]["tensors"] if name.endswith("indexer.q_proj.weight")))),
            "qsa_off_ctx_le_2051_gb": n(gb(total_read - R["indexer"]["read_bytes"])),
            "v4_padding_vram_only_gb_per_card": n(gb(pad_card_live)),
            "dead_blk40_file_gb": n(gb(R["dead_blk40"]["file_bytes"])),
            "host_embeddings_file_gb": n(gb(R["host_embeddings"]["file_bytes"])),
            "total_check_unique_plus_extra": n(gb(ceil_no_blk) + sum(extra_mirror.values())),
        },
        "hc_mixers_total": {
            "read_gb_aggregate": n(gb(R["hc_up"]["read_bytes"] + R["hc_down_inject"]["read_bytes"] + R["hc_norms"]["read_bytes"] + R["hc_output"]["read_bytes"])),
            "read_gb_per_card": n(gb((R["hc_up"]["read_bytes"] + R["hc_down_inject"]["read_bytes"] + R["hc_norms"]["read_bytes"] + R["hc_output"]["read_bytes"]) / 2)),
            "v4_padding_vram_only_gb_per_card": n(gb(pad_card_live)),
        },
        "rows": out_rows,
        "mtp": {"rows": mtp_rows, "summary": mtp_summary},
        "crosschecks": cross,
        "proposed_forge_gguf_py_change": proposal,
        "sources": {
            "gguf_parser": "forge/gguf.py:46-81 read_split/read, 92-115 bytes_per_token, 118-134 ceilings",
            "split_rules": "src/models/qwen3.8-27b/tsplit.inc:414-451 rs_ko/rs_fcol/rs_mtp/rs_slice, 494-518 ts_slice (run/engine)",
            "v4_padding": "src/core/repack.cpp:39-47 n_rg=(N+63)/64; qwen4_dec.inc:62 down_inject 260->320",
            "tail_wrap": "src/models/qwen4-35b-a3b/qwen4_mixn.inc:53,501,784,796; src/kernels/gemm.hip:348",
            "shared_read_once": "src/models/qwen4-35b-a3b/qwen4_rsplit.inc:761,783-812,928,1010-1032",
            "router_bf16": "src/models/qwen4-35b-a3b/qwen4_rsplit.inc:1193-1210",
            "mtp_head_load": "src/models/qwen3.8-27b/qwen35.hip:2429-2430,2431,2475,2533-2541; docs/mtp-head.md:10-12,31-34",
            "mtp_draft": "src/models/qwen4-35b-a3b/qwen4_host.inc:742-793; src/models/qwen3.8-27b/qwen35.hip:4160-4174,4342-4351; docs/mtp-head.md:82-83; src/core/mtp_head.cpp:25,117-119",
            "indexer": "src/models/qwen4-35b-a3b/qwen4_qsa.inc:568-572,827-861; qwen4_host.inc:519-533; qwen35.hip:2943-2960",
            "rig_rate": "sources/digests/rig-facts.md:16 398.15 GB/s/card; results/profile/PROFILE.md:6,14; results/ceilings.json",
            "research": "research/R01.json summary; research/R08.json #0-#9; research/RESEARCH.md:106-117,183-189",
        },
    }
    (ROOT / "results" / "quant-ledger.json").write_text(json.dumps(summary, indent=1) + "\n")

    # ---- markdown ----
    def f(x, d=4):
        return f"{x:.{d}f}"

    md = []
    md.append("# T-153: Qwen4-35B-A3B per-class quantization and read-byte ledger\n")
    md.append("CPU-only measurement generated by `results/quant-ledger.py` (imports `forge/gguf.py` read-only; no GPU, no model/forge edits). "
              "Source of every number is the GGUF headers parsed with `forge/gguf.py read_split` plus the engine's row-split read rules in "
              "`run/engine/src/models/qwen3.8-27b/tsplit.inc:436-451`, `repack.cpp:44`, `qwen4_rsplit.inc`, `qwen4_mixn.inc`, `model.cpp`; "
              "rates 398.15 GB/s/card (796.3 GB/s aggregate) from `sources/digests/rig-facts.md:16`.\n")
    md.append(f"**Headline (dense plain token, release long-context steady state > lim=2051):** "
              f"**{f(gb(total_read),6)} GB/token** aggregate two-card read "
              f"({f(gb(total_read/2),6)} GB/card), **{f(gb(total_read)/HBM_AGG*1000,4)} ms/pass at 796.3 GB/s** "
              f"(= at 398.15 GB/s per card), stream floor **{f(HBM_AGG/gb(total_read),2)} tok/s**. "
              f"Measured width-1 pass is {PASS_MS_W1} ms: {f(PASS_MS_W1/(gb(total_read)/HBM_AGG*1000),2)}x the floor, floor is "
              f"{f((gb(total_read)/HBM_AGG*1000)/PASS_MS_W1*100,1)} % of the pass. "
              f"Unique main-file bytes without dead `blk.40` are **{f(gb(ceil_no_blk),6)} GB/token** (ceilings.json says 3.2803 incl. dead blk.40).\n")
    md.append(f"**Correction to the ticket's stale `how` text (~3.76 GB/token, ~212 tok/s):** the review note and ADJUDICATION 5 adopt "
              f"3.6666 GB/token / 217.2 tok/s. This script measures {f(gb(total_read),6)} / {f(HBM_AGG/gb(total_read),2)}. "
              f"The stale 3.76/212 comes from counting v4-padded `hc_*_down_inject` rows (260->320 rows, 41.779 MB/card = 83.558 MB aggregate) as HBM reads; "
              f"default kernels wrap the tail with `lane&3` (`qwen4_mixn.inc:53,501,784,796`) and prefill `k_dq_q8v4` returns at `r0+lane>=N` (`gemm.hip:348`), "
              f"so the padding is VRAM-only (T-152 dropped by ADJUDICATION 5). 3.666405 + 0.083558 = 3.749963, close to the stale 3.76. "
              f"The stale `how` MTP block 0.085 GB is also corrected below (0.10719/0.11138 GB block + 0.11010 GB lm rows).\n")
    md.append("## 1. Per-class ledger (plain token, aggregate two cards; ms ideal and effective)\n")
    md.append("`GB/token read` is aggregate two-card HBM traffic including the row-split mirror/copy rules; `per-card` = read/2. "
              "`unique` is the unique-file count after removing dead `blk.40` (matches ceilings.json 3.2315). `ms @398.15/card` and `ms @796.3/agg` "
              "are equal for balanced halves; `ms @eff` uses the measured class rate where available (mixers/FFN from PROFILE parts width 1, "
              "lm head from 378 GB/s/card, others amortized whole-pass 407 GB/s aggregate because PROFILE GDN/attention buckets are invalid).\n")
    md.append("| Class | Tensors | File GB | Unique GB | GB/token read (agg) | GB/card | ms @398.15/card | ms @796.3/agg | ms @eff (rate/source) | best smaller | bytes saved GB | ms saved @796.3 | KLD expectation (label) | kernel needed | template accepts? | formula/source |")
    md.append("|---|---:|---:|---:|---:|---:|---:|---:|---|---|---:|---:|---|---|---|---|")
    for row in out_rows:
        if row["excluded_from_plain_total"]:
            ms1 = ms2 = mse = "—"
        else:
            ms1 = f(row["ms_pass_39815_gbs_card"])
            ms2 = f(row["ms_pass_7963_gbs_agg"])
            mse = f"{f(row['ms_pass_effective'],4)} @ {f(row['effective_rate_gbs_card'],1)} GB/s/card"
        md.append(f"| {row['label']} (`{row['id']}`) | {row['tensors']} | {f(row['file_gb'])} | {f(row['unique_read_gb'])} | "
                  f"{f(row['read_gb_aggregate'])} | {f(row['read_gb_per_card'])} | {ms1} | {ms2} | {mse} | "
                  f"{row['best_smaller']} | {f(row['bytes_saved_gb'])} | {f(row['ms_saved_ideal_7963'],4) if not row['excluded_from_plain_total'] else '—'} | "
                  f"{row['kld_expectation']} [{row['kld_source_label']}] | {row['kernel_needed']} | {row['existing_template_accepts']} | {row['formula']} |")
    md.append("")
    md.append(f"**Total rows excluding dead blk.40 and host embeddings:** file {f(gb(total_file_live),6)} GB; unique per-token {f(gb(ceil_no_blk),6)} GB; "
              f"**read {f(gb(total_read),6)} GB/token aggregate / {f(gb(total_read/2),6)} GB/card**; "
              f"ms @398.15/card = ms @796.3/agg = {f(gb(total_read/2)/HBM_CARD*1000,4)}; stream bound {f(HBM_AGG/gb(total_read),2)} tok/s. "
              f"hc mixers total = {f(gb(R['hc_up']['read_bytes']+R['hc_down_inject']['read_bytes']+R['hc_norms']['read_bytes']+R['hc_output']['read_bytes']),6)} GB/token "
              f"({f(gb((R['hc_up']['read_bytes']+R['hc_down_inject']['read_bytes']+R['hc_norms']['read_bytes']+R['hc_output']['read_bytes'])/2),6)} GB/card). "
              f"VRAM-only v4 padding on live hc down_inject = {f(gb(pad_card_live),6)} GB/card ({pad_card_live:,} B/card), not HBM.\n")
    md.append("### 1.1 Additional notes per class\n")
    for row in out_rows:
        md.append(f"- **{row['label']}**: {row['why']} Alt smaller: {row['alt_smaller']}. Sources: {', '.join(row['sources'])}.")
        if row["v4_padding_vram_only_gb_per_card"] > 0:
            md.append(f"  - v4 padding VRAM-only: {row['v4_padding_vram_only_gb_per_card']:.6f} GB/card.")
    md.append("")
    md.append("### 1.2 MTP head: separate 12-07 head per draft step (not added to plain token)\n")
    md.append(f"File `mtp-Qwen4-35B-A3B-1207-Q8_0.gguf`: {mtp_file:,} B ({f(gb(mtp_file),6)} GB), 30 tensors `blk.40.*`: "
              f"Q8_0 matrices 910,299,136 B, F32 router/norms 2,247,680 B, BF16 indexer 2,621,440 B (docs/mtp-head.md:10-12; sha256 in run/models.json). "
              f"`--mtp-file` replaces the model's built-in blk.40 (`qwen35.hip:2429-2430,2475`). One single-pair draft step (`q4_mtp` want_logits=true) reads:\n")
    md.append("| MTP row | Tensors | File GB | Read GB/draft step (agg) | GB/card | ms @796.3/agg | ms @398.15/card | best smaller | bytes saved/step | formula/source |")
    md.append("|---|---:|---:|---:|---:|---:|---:|---|---:|---|")
    for m in mtp_rows:
        md.append(f"| {m['label']} (`{m['id']}`) | {m['tensors']} | {f(m['file_gb'])} | {f(m['read_gb_draft_step'])} | {f(m['read_gb_per_card_draft_step'])} | "
                  f"{f(m['ms_at_7963_gbs_per_step'],4)} | {f(m['ms_at_39815_gbs_card_per_step'],4)} | {m['best_smaller']} | {f(m['bytes_saved_gb_per_step'])} | {m['formula']} |")
    md.append("")
    md.append(f"**MTP summary:** head block **{f(summary['mtp']['summary']['block_gb_per_step_short_ctx_no_qproj'],6)} GB/step** without indexer q_proj (pos<=lim) and "
              f"**{f(summary['mtp']['summary']['block_gb_per_step_long_ctx_with_qproj'],6)} GB/step** with q_proj active (pos>lim=2051, release long-context decode); "
              f"draft LM head rows = 65,536/248,320 x output.weight Q6_K = **{f(summary['mtp']['summary']['draft_lm_rows_gb_per_step'],6)} GB/step** "
              f"({f(summary['mtp']['summary']['ms_lm_rows_7963'],4)} ms at 796.3 GB/s; {f(summary['mtp']['summary']['ms_lm_rows_measured_378_card'],4)} ms at measured 378 GB/s/card). "
              f"Total **{f(summary['mtp']['summary']['total_gb_per_step_short'],6)} GB/step** short / **{f(summary['mtp']['summary']['total_gb_per_step_long'],6)} GB/step** long "
              f"({f(summary['mtp']['summary']['total_ms_short_7963'],4)} / {f(summary['mtp']['summary']['total_ms_long_7963'],4)} ms at 796.3 GB/s). "
              f"Adjudication quotes ~0.109 + 0.110 = 0.219 GB/step: exact is 0.21729 short / 0.22149 long (0.109 is between our 0.10719 and 0.11138). "
              f"Q6_K all-Q8 matrices saves {f(summary['mtp']['summary']['q6_all_q8_save_gb_step'],6)} GB/step; Q5_K all-Q8 saves "
              f"{f(summary['mtp']['summary']['q5_all_q8_save_gb_step'],6)} GB/step. Draft lm rows Q6_K->Q5_K saves {f(summary['mtp']['summary']['draft_lm_q5_save_gb_step'],6)} GB/step "
              f"({f(summary['mtp']['summary']['draft_lm_q5_save_ms_7963'],4)} ms at 796.3; {f(summary['mtp']['summary']['draft_lm_q5_save_ms_378'],4)} ms at 378/card). "
              f"Unsloth's Q5_K/Q6_K 605 MB head measured slower on MI50 (173.8 vs 177.8 tok/s, docs/mtp-head.md:82-83); no draft saving is credited before T-119/T-115/T-168. "
              f"KLD for MTP head change: guess +0.0005..+0.005 / acceptance unpublished.\n")
    md.append("## 2. Cross-checks and differences\n")
    c = cross["ceilings_json"]
    md.append("### 2.1 results/ceilings.json (3.2803 GB/token)\n")
    md.append(f"- `ceilings.json` reports `gb_per_token=3.2803` ({c['gb_per_token_exact_from_header']} exact from `forge/gguf.py` on the same header). "
              f"Sum of its `by_class` = 3.28030976 GB: it includes **dead blk.40 = {c['dead_blk40_ceilings_contribution_gb']} GB/token** (593,886,208 B file; "
              f"scaled experts 17.302 MB + dense/mixers/shared/router/indexer/attn/norms 31.513 MB; `nextn` 8.724 MB skipped by `forge/gguf.py:99`), "
              f"counts mirrored tensors once, lumps GDN+attention, and includes no MTP head row.")
    md.append(f"- Removing dead blk.40 gives **{c['no_blk40_unique_gb']} GB/token** unique main (matches ADJUDICATION 5's 3.2315). "
              f"Our read **{c['our_read_gb']} GB/token** = 3.231494656 + "
              + " + ".join(f"{k} {v}" for k, v in c["extra_mirror_gb"].items())
              + f" = {f(c['our_read_gb'],6)}; delta over ceilings.json = **{c['our_extra_over_ceilings_gb']:+.6f} GB/token** "
                f"(-0.048815 dead blk.40 + mirror/F32-conv extras).")
    r = cross["r01"]
    md.append("\n### 2.2 R01's 1.76 GB/card\n")
    md.append(f"R01 summary: ~1.76 GB/card weight stream (mixers 405.5, MoE 413.0, GDN ~539, attention 150.1, PLE 41.9, LM head 208.6 MB/card; state omitted). "
              f"Our exact per-card read is **{r['our_per_card_gb']} GB/card**. Reconciliation (MB/card):\n")
    md.append("| R01 item | R01 MB | Our read MB/card | delta | why |")
    md.append("|---|---:|---:|---:|---|")
    rr = r["reconciliation_mb"]
    d = r["deltas_mb"]
    md.append(f"| mixers | 405.5 (405.537 formula) | {rr['mixers']} | -39.1 | R01 counted 41.779 MB v4 padding; omitted 2.654 MB hc norms; padding is VRAM-only |")
    md.append(f"| MoE (experts+shared+router) | 413.0 | {rr['moe_experts_shared_router']} | +30.2 | R01 used one Q4_K/Q5_K layer tuple for all 40 layers; actual 16 Q4_K/Q5_K, 16 Q5_K/Q6_K, 8 Q4_K/Q6_K -> +30.15 MB experts |")
    md.append(f"| GDN projections+small | ~539 | {rr['gdn_proj_plus_small']} | -0.15 | rounding |")
    md.append(f"| attention+indexer | 150.1 | {rr['attention_plus_indexer']} | +21.0 | R01 counted indexer k_proj only (5.24 MB/card); release pos>2051 adds mirrored q_proj 20.97 MB/card |")
    md.append(f"| PLE | 41.9 | {rr['ple']} | +0.27 | engine loads F16 conv as F32 buffer on both cards (+0.13 MB agg) + norms |")
    md.append(f"| LM head | 208.6 | {rr['lm_head']} | -0.01 | rounding |")
    md.append(f"| GDN state read+write | omitted | {rr['gdn_state']} | +62.9 | state formula 125.829 MB aggregate |")
    md.append(f"| **sum** | **~1758.1** | **{f(r['our_per_card_gb']*1000,1)}** | **+75.0** | R01 stated components sum 1758.1; exact per-card 1833.20 |")
    md.append("")
    md.append("### 2.3 R08 per-class sums\n")
    md.append(f"- R08 per-class file sums match our `unique` column exactly after removing blk.40 (3.231495 GB): "
              f"gdn/attn 1.359217, experts 0.668467, lm head 0.417178, hc 0.366412 (real Q8_0), shared 0.134021, state 0.125829, "
              f"router 0.083886, PLE 0.042107, indexer 0.026225, gdn small 0.008133, norms 0.000020 GB. "
              f"R08's 3.2803 includes dead blk.40 (0.048815) in its `by_class`; its per-class matrix sums (attn_qkv_gate 802.16 MB, ssm_out 267.39, "
              f"attention 289.67, lm 417.18, hc 363.76 Q8_0, shared 133.69 Q8_0, router 83.89 F32, PLE 41.94 BF16, indexer 26.21 BF16) are unique live bytes.")
    md.append(f"- Read vs unique differs only by mirroring: hc mirror +{c['extra_mirror_gb']['hc_mirror']:.6f}, PLE mirror + F32 conv +{c['extra_mirror_gb']['ple_mirror_plus_f32_conv']:.6f}, "
              f"indexer mirror +{c['extra_mirror_gb']['indexer_mirror']:.6f}, norms mirror +{c['extra_mirror_gb']['norms_mirror']:.6f}, gdn small mirror +{c['extra_mirror_gb']['gdn_small_mirror']:.6f} GB/token. "
              f"Router BF16 copy on both cards equals F32 unique (no extra), shared expert is read once across cards, padding is VRAM-only. "
              f"R08's shared 133.69 MB is Q8_0 only (excluding 0.328 MB F32 shexp scalar); engine read of shared incl. shexp is 134.021 MB.")
    md.append("\n### 2.4 PROFILE effective rates\n")
    p = cross["profile_effective"]
    md.append(f"- **Decode kernel profile in `results/profile/PROFILE.md:67-76` is invalid** (failed ctx-4096 run; only four rocclr copy/fill kernels, total 6.64 ms over both cards; ADJUDICATION 16). No per-class decode weight effective rate comes from it.")
    md.append(f"- `G9_PARTS` width 1 (graphs off; PROFILE.md:6,14): card1 total 8.662 ms, card0 8.708 ms. Use only usable buckets: "
              f"mixers {p['mixers_bucket_ms']} ms for {p['mixers_bytes_gb_per_card']} GB/card -> **{p['mixers_effective_gbs_card']['card1']} GB/s/card** (card0 {p['mixers_effective_gbs_card']['card0']}); "
              f"FFN {p['ffn_bucket_ms']} ms for {p['ffn_bytes_gb_per_card']} GB/card -> **{p['ffn_effective_gbs_card']['card1']} GB/s/card** (card0 {p['ffn_effective_gbs_card']['card0']}); "
              f"lm head measured 378 GB/s/card (0.552 ms for 208.6 MB/card, commit 5a5d470/R08#6); whole-pass amortized 9.01 ms -> **{p['whole_pass_amortized_gbs_agg']} GB/s aggregate** ({p['whole_pass_amortized_gbs_card']} GB/s/card).")
    md.append(f"- GDN (-0.011 ms) and attention (-0.004 ms) buckets are negative from inner `part()` attribution (qwen35.hip:3044-3078; T-148), so GDN/attention/state/indexer effective rates are **not measured**; the `ms @eff` column uses the amortized whole-pass rate for those rows and is labelled. FFN bucket also contains `k_ffm` xswap and underuse; mixer bucket contains underuse/barriers. Effective rates for underutilized kernels are unproven (risk note in ticket), so ms@eff is a rough cross-check, not a bound.")
    md.append("\n## 3. Proposed `forge/gguf.py` change for the controller (no forge edit made)\n")
    md.append("The controller owns `forge/gguf.py`; this ticket reads it read-only. Proposed changes (details in `results/quant-ledger.json`):\n")
    for i, ch in enumerate(proposal["changes"], 1):
        md.append(f"{i}. {ch}")
    md.append("")
    md.append("## 4. Verification / reproducibility\n")
    md.append("- Command: `cd /home/user/helios900/helios-g9 && python3 results/quant-ledger.py` (CPU only; no GPU, no model edits, no forge edits).")
    md.append("- Outputs: `results/quant-ledger.md`, `results/quant-ledger.json`; this script `results/quant-ledger.py`; `research/RESEARCH.md` updated to point to this ledger and correct the stale 3.52/226 passage.")
    md.append(f"- Checks: unique live main from header = 3.231494656 GB (matches adjudication 3.2315); read = {f(gb(total_read),6)} GB (adjudication 3.6666, delta 0.0002 due to rounded shared/PLE components); "
              f"stream floor = {f(HBM_AGG/gb(total_read),2)} tok/s (adjudication 217.2); S = {f(gb(total_read)/HBM_AGG*1000,4)} ms/pass at 796.3 GB/s (adjudication 4.605).")
    (ROOT / "results" / "quant-ledger.md").write_text("\n".join(md) + "\n")
    print(f"wrote results/quant-ledger.json and results/quant-ledger.md: read={gb(total_read):.6f} GB/token, "
          f"{HBM_AGG/gb(total_read):.2f} tok/s, unique_no_blk40={gb(ceil_no_blk):.6f} GB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
