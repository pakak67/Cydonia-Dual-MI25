"""Reads a GGUF header and computes the ceilings: the bytes one decoded token must read, and the tokens a second that HBM allows."""
from __future__ import annotations

import re
import struct
import sys
from pathlib import Path

TYPES = {0: ("F32", 1, 4), 1: ("F16", 1, 2), 2: ("Q4_0", 32, 18), 3: ("Q4_1", 32, 20), 6: ("Q5_0", 32, 22), 7: ("Q5_1", 32, 24), 8: ("Q8_0", 32, 34),
         10: ("Q2_K", 256, 84), 11: ("Q3_K", 256, 110), 12: ("Q4_K", 256, 144), 13: ("Q5_K", 256, 176), 14: ("Q6_K", 256, 210),
         16: ("IQ2_XXS", 256, 66), 17: ("IQ2_XS", 256, 74), 18: ("IQ3_XXS", 256, 104), 19: ("IQ1_S", 256, 50), 20: ("IQ4_NL", 32, 18),
         21: ("IQ3_S", 256, 110), 22: ("IQ2_S", 256, 82), 23: ("IQ4_XS", 256, 136), 24: ("I8", 1, 1), 25: ("I16", 1, 2), 26: ("I32", 1, 4),
         27: ("I64", 1, 8), 28: ("F64", 1, 8), 29: ("IQ1_M", 256, 56), 30: ("BF16", 1, 2), 34: ("TQ1_0", 256, 54), 35: ("TQ2_0", 256, 66),
         39: ("MXFP4", 32, 17)}
_SC = {0: "B", 1: "b", 2: "H", 3: "h", 4: "I", 5: "i", 6: "f", 7: "?", 10: "Q", 11: "q", 12: "d"}

# what a class of tensors is, by name; the first match wins. `host`: looked up in RAM, not read from HBM
CLASSES = [
    ("host", r"per_layer_token_embd|^token_embd"), ("mtp", r"nextn|mtp"), ("experts", r"ffn_(gate|up|down|gate_up)_exps"), ("shared expert", r"_shexp"),
    ("router", r"ffn_gate_inp"), ("hc mixers", r"hc_"), ("indexer", r"indexer|index_"), ("ple", r"ple_"), ("gdn small", r"ssm_(alpha|beta|conv1d|dt|a|norm)"),
    ("lm head", r"^output\.weight"), ("norms", r"_norm|^output_norm"), ("gdn / attention projections", r"attn_|ssm_out|ssm_"), ("dense ffn", r"ffn_"),
]


def _str(f) -> str:
    return f.read(struct.unpack("<Q", f.read(8))[0]).decode("utf-8", "replace")


def _val(f, t: int):
    if t == 8:
        return _str(f)
    if t == 9:
        et, n = struct.unpack("<IQ", f.read(12))
        if et == 8:
            for _ in range(n):
                f.seek(struct.unpack("<Q", f.read(8))[0], 1)
            return f"[{n} strings]"
        size = struct.calcsize("<" + _SC[et])
        if n > 4096:
            f.seek(size * n, 1)
            return f"[{n} values]"
        return list(struct.unpack(f"<{n}{_SC[et]}", f.read(size * n)))
    return struct.unpack("<" + _SC[t], f.read(struct.calcsize("<" + _SC[t])))[0]


def read(path) -> tuple[dict, list[dict]]:
    """(metadata, tensors) of one file."""
    with open(path, "rb") as f:
        if f.read(4) != b"GGUF":
            raise ValueError(f"{path}: not a GGUF file")
        _, nt, nk = struct.unpack("<IQQ", f.read(20))
        kv = {}
        for _ in range(nk):
            k = _str(f)
            kv[k] = _val(f, struct.unpack("<I", f.read(4))[0])
        ts = []
        for _ in range(nt):
            name = _str(f)
            nd = struct.unpack("<I", f.read(4))[0]
            ne = list(struct.unpack(f"<{nd}Q", f.read(8 * nd)))
            t, _off = struct.unpack("<IQ", f.read(12))
            n = 1
            for d in ne:
                n *= d
            tn, bl, by = TYPES.get(t, (f"type{t}", 1, 0))
            ts.append({"name": name, "ne": ne, "type": tn, "bytes": n // bl * by})
        return kv, ts


def read_split(path) -> tuple[dict, list[dict]]:
    """All parts of a ...-00001-of-0000N.gguf set."""
    p = Path(path)
    m = re.match(r"(.*)-(\d{5})-of-(\d{5})\.gguf$", p.name)
    if not m:
        return read(p)
    kv, ts = {}, []
    for i in range(1, int(m.group(3)) + 1):
        a, b = read(p.with_name(f"{m.group(1)}-{i:05d}-of-{m.group(3)}.gguf"))
        kv = {**a, **kv}
        ts += b
    return kv, ts


def classify(name: str) -> str:
    base = re.sub(r"^blk\.\d+\.", "", name)
    for c, pat in CLASSES:
        if re.search(pat, base):
            return c
    return "other"


def bytes_per_token(kv: dict, ts: list[dict]) -> dict:
    """What one plain decode step reads from HBM, by class, with each class's types."""
    g = lambda s: next((v for k, v in kv.items() if k.endswith(s)), None)
    used, total = g(".expert_used_count") or 0, g(".expert_count") or 0
    out: dict[str, dict] = {}
    for t in ts:
        c = classify(t["name"])
        if c in ("host", "mtp"):
            continue
        b = t["bytes"] * (used / total if c == "experts" and total else 1)
        o = out.setdefault(c, {"bytes": 0.0, "types": {}})
        o["bytes"] += b
        o["types"][t["type"]] = o["types"].get(t["type"], 0) + b
    # the recurrent state of a GDN layer: heads x d x d floats, read and written every token
    state = 0
    for t in ts:
        if re.search(r"^blk\.\d+\.ssm_a(\.weight)?$", t["name"]):
            il = t["name"].split(".")[1]
            norm = next((x for x in ts if x["name"] == f"blk.{il}.ssm_norm.weight"), None)
            d = norm["ne"][0] if norm else 128
            state += t["ne"][0] * d * d * 4 * 2
    if state:
        out["gdn state (read + write)"] = {"bytes": float(state), "types": {"F32": float(state)}}
    return out


def ceilings(path, hbm_gbs_per_card: float = 398.15, cards: int = 2, fp16_tflops_per_card: float = 16.41, gflop_per_prefill_token: float = 5.99) -> dict:
    kv, ts = read_split(path)
    by = bytes_per_token(kv, ts)
    gb = sum(v["bytes"] for v in by.values()) / 1e9
    plain = hbm_gbs_per_card * cards / gb if gb else 0

    # With drafts: a check reads the dense path once for all its columns, and the experts and the recurrent state again for each extra
    # column (15 % of the experts coincide); a draft step reads the MTP block and a reduced head, about 4.5 % of a token.
    extra = (0.85 * by.get("experts", {"bytes": 0})["bytes"] + by.get("gdn state (read + write)", {"bytes": 0})["bytes"]) / 1e9 / gb if gb else 0

    def mtp(p: float) -> float:
        return plain * max((1 + sum(p ** k for k in range(1, d + 1))) / (1 + d * (extra + 0.045)) for d in range(1, 8))
    return {"file": str(path), "gb_per_token": round(gb, 4), "by_class_gb": {k: round(v["bytes"] / 1e9, 4) for k, v in sorted(by.items(), key=lambda x: -x[1]["bytes"])},
            "types": {k: {t: round(b / 1e9, 4) for t, b in v["types"].items()} for k, v in by.items()}, "hbm_gbs": hbm_gbs_per_card * cards,
            "decode_plain_toks": round(plain, 1), "decode_mtp78_toks": round(mtp(0.78), 1), "decode_mtp90_toks": round(mtp(0.90), 1),
            "prefill_toks": round(fp16_tflops_per_card * cards * 1000 / gflop_per_prefill_token),
            "note": "upper bounds: every byte at the measured pure-read HBM rate, no latency, no launch gaps, no exchanges"}


def main(argv: list[str]) -> int:
    import json
    print(json.dumps(ceilings(argv[0], float(argv[1]) if len(argv) > 1 else 398.15), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
