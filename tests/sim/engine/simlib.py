"""The pretend engine: speeds, texts and errors come from sim/*.json in the engine tree, as the build stub froze them."""
import json, os, random, sys


def load():
    s = dict(SIM)      # noqa: F821 (the build stub writes SIM above this text)
    e = os.environ
    s["decode"] *= {"1,0": 1.02}.get(e.get("G9_RSPLIT", ""), 1.0) * (1.012 if e.get("HSA_ENABLE_INTERRUPT") == "0" else 1.0) * (0.97 if e.get("G9_RS_DMA") == "32" else 1.0)
    try: host = json.load(open(os.environ["HG9_RUN"] + "/simstate/host.json"))
    except (OSError, ValueError, KeyError): host = {}
    s["decode"] *= 1.012 if host.get("aspm") == "performance" else 1.0
    s["prefill"] *= 1.05 if e.get("G9_PCHUNK") == "2048" else 1.0
    if s["crash"]:
        print("Memory access fault by GPU node-1", file=sys.stderr)
        sys.exit(134)
    return s


def jitter():
    return 1 + random.uniform(-0.0015, 0.0015)
