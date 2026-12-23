"""Configuration: defaults < config.env < environment (HG9_<KEY>)."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(os.environ.get("HG9_ROOT") or Path(__file__).resolve().parent.parent)

DEFAULTS: dict[str, object] = {
    # campaign
    "DEADLINE_HOURS": 48.0, "STALL_CANDIDATES": 18, "STALL_MIN_HOURS": 20.0, "RELEASE_RESERVE_HOURS": 3.0, "FRESH_HOURS": 6.0,
    "MAX_AGENTS": 24, "MAX_IMPLEMENTERS": 6, "AGENT_TIMEOUT_MIN": 150.0, "AGENT_IDLE_MIN": 45.0, "API_WAIT_HOURS": 6.0,
    "PROVIDER": "deepseek-official", "MODEL": "deepseek-flash", "EFFORT": "max", "DSH_VERSION": "0.3.0-rc.4",
    # optional second agent route (owner setting): a share of agents runs DeepSeek Flash through OpenRouter instead
    "ALT_PROVIDER": "openrouter", "ALT_MODEL": "~deepseek/deepseek-flash-latest", "ALT_SHARE": 0.0,
    "NODE_VERSION": "24.24.0",
    # hardware limits (agents cannot change them: the controller reads them once, at kickoff)
    "POWER_CAP_W": 170, "TRIP_HBM_C": 85, "TRIP_EDGE_C": 90, "TRIP_JUNCTION_C": 100, "COOL_HBM_C": 68,
    "ALLOW_REBOOT": 1, "MAX_REBOOTS": 2, "MIN_FREE_GB": 130, "GPU_LEASE_MAX_S": 1500, "AGENT_GPU_S": 600, "AGENT_GPU_TOTAL_S": 4500, "AGENT_SLICE_S": 900,
    "BENCH_CPUS": "auto", "BUILD_CPUS": "auto",
    # engine
    "ENGINE_REPO": "https://github.com/vega-bench/ruby-gfx900", "ENGINE_BRANCH": "gfx900-mi25",
    "ENGINE_COMMIT": "bf79ba3dfa83c6241f5c762ed565e30eaa41311c",
    "UPSTREAM_REPO": "https://github.com/G0ldd1/ruby-gfx906", "UPSTREAM_COMMIT": "a6a15b8eaf7ec9cfb6f6ff5bb16fb8317e71892e",
    "LLAMACPP_REPO": "https://github.com/ggml-org/llama.cpp", "LLAMACPP_COMMIT": "15dd330d5529f7fbb158f2b0a9e93cec5fbcf548",
    "RUNTIME": "auto", "RUN_IMAGE": "rocm/dev-ubuntu-24.04:6.3.4-complete", "BUILD_IMAGE": "hg9-build:6.3.4",
    "NATIVE_ROCM": "", "MODELS_DIR": "", "BUILD_JOBS": 6,
    # gates and scoring
    "ACCEPT_GAIN": 0.005, "ACCEPT_REGRESS": 0.010, "KLD_CHUNKS": 12, "KLD_STEP": 0.003, "KLD_TOTAL": 0.006, "TOP1_DROP": 0.8,
    "QUANT_KLD_STEP": 0.004, "QUANT_KLD_TOTAL": 0.010, "AUDIT_EVERY": 6,
    "GSM8K_N": 200, "GSM8K_DROP_PP": 2.0, "SOAK_MIN": 30,
    # lanes
    "LANE_QUANT": 1, "LANE_FLASHNEXT": 0,
    # release
    "SERVE": 1, "SERVE_HOST": "127.0.0.1", "SERVE_PORT": 8080, "SERVE_CTX": 196608, "BENCH_PORT": 18080,
}


def parse_env_file(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not path.exists():
        return out
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        v = v.split(" #", 1)[0].strip().strip('"').strip("'")
        out[k.strip()] = os.path.expanduser(os.path.expandvars(v))
    return out


def _cast(default, value: str):
    if isinstance(default, bool):
        return value.lower() in ("1", "true", "yes", "on")
    if isinstance(default, int):
        return int(float(value))
    if isinstance(default, float):
        return float(value)
    return value


class Config:
    def __init__(self, root: Path = ROOT, overrides: dict | None = None):
        self.root = Path(root)
        self.run = Path(os.environ.get("HG9_RUN") or self.root / "run")
        vals = dict(DEFAULTS)
        for k, v in parse_env_file(self.root / "config.env").items():
            if k in DEFAULTS and v != "":
                vals[k] = _cast(DEFAULTS[k], v)
        for k in DEFAULTS:
            v = os.environ.get("HG9_" + k)
            if v:
                vals[k] = _cast(DEFAULTS[k], v)
        vals.update(overrides or {})
        self._v = vals

    def __getattr__(self, k):
        try:
            return self.__dict__["_v"][k]
        except KeyError:
            raise AttributeError(k) from None

    def as_dict(self) -> dict:
        return dict(self._v)

    # where things live
    @property
    def engine(self) -> Path: return self.run / "engine"
    @property
    def worktrees(self) -> Path: return self.run / "wt"
    @property
    def builds(self) -> Path: return self.run / "builds"
    @property
    def agents(self) -> Path: return self.run / "agents"
    @property
    def logs(self) -> Path: return self.run / "logs"
    @property
    def toolchain(self) -> Path: return self.run / "toolchain"
    @property
    def models(self) -> Path:
        return Path(self._v["MODELS_DIR"]).expanduser() if self._v["MODELS_DIR"] else self.run / "models"
    @property
    def sim(self) -> bool: return os.environ.get("HG9_SIM") == "1"
