"""The rig: preflight, the DeepSeek key, a pinned dsh, the container images, model files, the llama.cpp reference tools."""
from __future__ import annotations

import hashlib
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

from . import util
from .gpu import HALT, SYS, Gpu, discover, native_rocm, rootctl
from .util import log, read_json, sh, write_json

HF = "https://huggingface.co"
# The rig already holds the 2026-12-07 revision ("Official Qwen4 MTP update"); the package was
# delivered pinned to 85a511 (2026-12-04), whose first shard differs. On this ~0.3 MB/s uplink
# that was a 24.7 GB, day-long download, so the owner pin follows the files already on the rig.
_U = f"{HF}/unsloth/Qwen4-35B-A3B-GGUF/resolve/400b9113d44de8dfb8541a690aebbeaf8f597d3b"
MODEL_FILES = {   # role -> (file name, url, bytes, sha256)
    "main": ("Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf", f"{_U}/UD-Q4_K_XL/Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf",
             24719106144, "df7f699db92f4950ec820c89925eb40d912ea6a4c3f0388610b37ffe8a9421e6"),
    "main2": ("Qwen4-35B-A3B-UD-Q4_K_XL-00002-of-00002.gguf", f"{_U}/UD-Q4_K_XL/Qwen4-35B-A3B-UD-Q4_K_XL-00002-of-00002.gguf",
              11520258240, "419b93856e79a6f2338160d98d3b6b75042c57786af92c3010405b7b808dc4b4"),
    "mtp": ("mtp-Qwen4-35B-A3B-1207-Q8_0.gguf", f"{HF}/Goldd1/Qwen4-35B-A3B-MTP-GGUF/resolve/main/mtp-Qwen4-35B-A3B-1207-Q8_0.gguf",
            915170816, "da9dd83a653cb3cc92aa60e8dee2feacc6ac3ea6204912f5480c2b093f8ae265"),
}


# ---- the key ---------------------------------------------------------------------------------------------------------
def find_key(cfg) -> tuple[str, str]:
    """(key, where it came from). Looks only where dsh itself keeps one, then in the campaign's own file."""
    k = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if k:
        return k, "environment"
    own = cfg.run / "secrets" / "deepseek.env"
    homes = [Path(os.environ["DSH_HOME"])] if os.environ.get("DSH_HOME") else []
    homes.append(Path.home() / ".dsh")
    for p in [own] + [h / ".env" for h in homes]:
        try:
            m = re.search(r"^\s*(?:export\s+)?DEEPSEEK_API_KEY\s*=\s*[\"']?([^\"'\s#]+)", p.read_text(), re.M)
        except OSError:
            continue
        if m:
            return m.group(1), str(p)
    for h in homes:
        p = h / ".credentials.yaml"
        try:
            m = re.search(r"^\s+DEEPSEEK_API_KEY:\s*[\"']?([^\"'\s#]+)", p.read_text(), re.M)
        except OSError:
            continue
        if m:
            return m.group(1), str(p)
    return "", ""


def find_named_key(cfg, name: str, secret_file: str) -> tuple[str, str]:
    """An additional provider's key, from the environment, the campaign's own secrets, or the dsh credential store.
    Used for the optional second route (for example OPENROUTER_API_KEY); find_key keeps its DeepSeek-specific rules."""
    k = os.environ.get(name, "").strip()
    if k:
        return k, "environment"
    own = cfg.run / "secrets" / secret_file
    homes = [Path(os.environ["DSH_HOME"])] if os.environ.get("DSH_HOME") else []
    homes.append(Path.home() / ".dsh")
    assign = re.compile(r"^\s*(?:export\s+)?" + re.escape(name) + r"\s*=\s*[\"']?([^\"'\s#]+)", re.M)
    for p in [own] + [h / ".env" for h in homes]:
        try:
            m = assign.search(p.read_text())
        except OSError:
            continue
        if m:
            return m.group(1), str(p)
    yaml = re.compile(r"^\s+" + re.escape(name) + r":\s*[\"']?([^\"'\s#]+)", re.M)
    for h in homes:
        p = h / ".credentials.yaml"
        try:
            m = yaml.search(p.read_text())
        except OSError:
            continue
        if m:
            return m.group(1), str(p)
    return "", ""


def has_login() -> bool:
    """A DeepSeek sign-in (no key) saved by the dsh app."""
    try:
        return "deepseek-account" in (Path.home() / ".dsh" / ".credentials.yaml").read_text()
    except OSError:
        return False


# ---- preflight -------------------------------------------------------------------------------------------------------
def preflight(cfg) -> list[tuple[str, str, str]]:
    out = []

    def add(name, ok, detail, warn=False):
        out.append((name, "PASS" if ok else ("WARN" if warn else "FAIL"), detail))
    u = platform.uname()
    add("os", u.system == "Linux" and u.machine == "x86_64", f"{u.system} {u.release} {u.machine}")
    add("python", sys.version_info >= (3, 10), platform.python_version())
    for t in ("git", "curl"):
        add(t, shutil.which(t) is not None, shutil.which(t) or "missing")
    cards = discover()
    add("gfx900 cards", len(cards) == 2, f"{len(cards)} found (two needed)")
    for c in cards:
        d = c.as_dict()
        add(f"gpu{c.index}", d["cus"] == 64 and d["vram_gib"] > 15.5,
            f"{c.bdf} {d['cus']} CUs, {d['vram_gib']:.1f} GiB, NUMA {c.numa}, path x{c.width} at {c.speed:g} GT/s, cap {d['power_cap_w']}/{d['power_cap_max_w']} W, VBIOS {c.vbios}", warn=d["cus"] >= 56)
        add(f"gpu{c.index} link", c.width >= 8 and c.speed >= 8, f"narrowest hop x{c.width} at {c.speed:g} GT/s (idle cards can report a lower speed)", warn=True)
        add(f"gpu{c.index} BAR", d["visible_vram_gib"] > 15, f"{d['visible_vram_gib']:.2f} GiB visible (a 256 MB BAR is slower: CSM off, Above 4G on)", warn=True)
        t = c.sensors()
        add(f"gpu{c.index} sensors", bool(t) and max([v for k, v in t.items() if k != "watts"] or [999]) < 75,
            ", ".join(f"{k} {v:.0f}{' W' if k == 'watts' else ' C'}" for k, v in t.items()) or "no temperature readings: nothing could protect this card", warn=bool(t))
    if len(cards) == 2:
        add("numa", cards[0].numa == cards[1].numa, f"cards on nodes {cards[0].numa} and {cards[1].numa}", warn=True)
    try:
        mem = int(re.search(r"MemTotal:\s+(\d+)", Path("/proc/meminfo").read_text()).group(1)) / 2**20
        add("ram", mem >= 60, f"{mem:.1f} GiB", warn=mem >= 44)
        flags = Path("/proc/cpuinfo").read_text()
        add("avx2", " avx2 " in flags, "AVX2 " + ("yes" if " avx2 " in flags else "no"))
    except (OSError, AttributeError):
        add("ram", False, "unreadable", warn=True)
    cfg.run.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(cfg.run).free / 1e9
    have = sum(1 for r in MODEL_FILES if _known(cfg, r))
    need = cfg.MIN_FREE_GB - (37 if have == len(MODEL_FILES) else 0)
    add("disk", free >= need, f"{free:.0f} GB free at {cfg.run} ({need:.0f} GB wanted)", warn=free >= need * 0.6)
    add("study halt", not Gpu.halted(), "none" if not Gpu.halted() else f"{HALT} exists: {Gpu.halted()} (a thermal or GPU fault latch only you may clear)")
    r = sh(["pgrep", "-af", r"(^|/| )(job\.sh|moebench|day1-packet\.sh)( |$)"], timeout=10)
    add("mi25 study", not r.out.strip() or cfg.sim, "not running" if not r.out.strip() else f"running: {r.out.strip().splitlines()[0][:120]}. Let it finish or stop it first: this campaign takes the GPUs")
    busy = [(p, (Path(f"/proc/{p}/cmdline").read_text() if Path(f"/proc/{p}/cmdline").exists() else "").replace("\0", " ").strip()[:90]) for p in Gpu.holders()]
    add("GPUs in use", not busy, "no" if not busy else "by " + "; ".join(f"pid {p} {c}" for p, c in busy[:4]) + ". Stopped at the start and written to run/stopped.json", warn=True)
    r = sh(["systemctl", "is-active", "mi25-watchdog"], timeout=10)
    if r.out.strip() == "active":
        add("mi25-watchdog", True, "active: kept as a second guard; the campaign trips 3 degrees before it, because its HALT needs you")
    add("root helper", rootctl().rc == 2 or cfg.sim, "hg9-root answers without a password", warn=True)
    key, where = find_key(cfg)
    add("deepseek key", bool(key) or has_login(), f"from {where}" if key else ("dsh sign-in" if has_login() else "none found"))
    r = sh(["docker", "info", "--format", "{{.ServerVersion}}"], timeout=30)
    nat = Path(native_rocm(cfg)) / "lib"
    add("docker", r.ok, f"server {r.out.strip()[:40]}" if r.ok else "not usable" + (f"; native ROCm at {nat.parent}" if nat.exists() else ""), warn=nat.exists())
    for name, url in (("huggingface", f"{HF}/api/models/unsloth/Qwen4-35B-A3B-GGUF"), ("npm", "https://registry.npmjs.org/@deepseek-ai%2fdsh"),
                      ("docker hub", "https://registry-1.docker.io/v2/"), ("deepseek api", "https://api.deepseek.com/")):
        r = sh(["curl", "-s", "-o", "/dev/null", "-m", "20", "-w", "%{http_code}", url], timeout=30)
        add(name, r.out.strip()[-3:].isdigit() and r.out.strip()[-3:] != "000", f"HTTP {r.out.strip()[-3:]}", warn=name in ("npm", "docker hub"))
    return out


# ---- dsh -------------------------------------------------------------------------------------------------------------
def ensure_dsh(cfg) -> str:
    """A private, pinned dsh under run/toolchain: the owner's own install and its settings are never touched."""
    tc = cfg.toolchain
    dsh = tc / "node_modules" / ".bin" / "dsh"

    def env():
        p = os.environ.get("PATH", "")
        for d in (tc / "node_modules" / "node" / "bin", tc / "node" / "bin"):
            if d.exists():
                p = f"{d}:{p}"
        return {"PATH": p, "DSH_TELEMETRY_DISABLED": "1", "DSH_HOME": cfg.run / "dsh-home"}

    def works():
        if not dsh.exists():
            return False
        r = sh([dsh, "--version"], env=env(), timeout=60)
        return r.ok and cfg.DSH_VERSION in r.out
    if works():
        return str(dsh)
    tc.mkdir(parents=True, exist_ok=True)
    npm = shutil.which("npm")
    pk = [f"@deepseek-ai/dsh@{cfg.DSH_VERSION}"]
    if not npm:
        _node_tarball(cfg, tc)
        npm = str(tc / "node" / "bin" / "npm")
    else:                                   # its own Node too: the service does not see an nvm install
        pk.append(f"node@{cfg.NODE_VERSION}")
    for _ in range(3):
        r = sh([npm, "install", "--prefix", str(tc), "--no-fund", "--no-audit", "--loglevel", "error", *pk], env=env(), timeout=1200,
               cwd=tc, log_path=cfg.logs / "npm-install.log")
        if works():
            return str(dsh)
        util.sleep(5)
    raise RuntimeError(f"dsh {cfg.DSH_VERSION} did not install: {r.out[-800:]}")


def _node_tarball(cfg, tc: Path) -> None:
    v = cfg.NODE_VERSION
    base, name = f"https://nodejs.org/dist/v{v}", f"node-v{v}-linux-x64.tar.xz"
    f = tc / name
    for url, dst in ((f"{base}/{name}", f), (f"{base}/SHASUMS256.txt", tc / "SHASUMS256.txt")):
        r = sh(["curl", "-fsSL", "--retry", "5", "-o", str(dst), url], timeout=900)
        if not r.ok:
            raise RuntimeError(f"cannot download {url}: {r.out[-300:]}")
    want = next((l.split()[0] for l in (tc / "SHASUMS256.txt").read_text().splitlines() if l.endswith(name)), "")
    if hashlib.sha256(f.read_bytes()).hexdigest() != want:
        raise RuntimeError(f"{name}: wrong sha256")
    (tc / "node").mkdir(exist_ok=True)
    r = sh(["tar", "-xJf", str(f), "-C", str(tc / "node"), "--strip-components", "1"], timeout=300)
    if not r.ok:
        raise RuntimeError(r.out[-300:])


# ---- containers ------------------------------------------------------------------------------------------------------
def ensure_images(cfg, gpu) -> str:
    """Pulls the ROCm 6.3.4 image and builds the build image on it. Falls back to a native ROCm when Docker cannot be used."""
    rt = cfg.run / "runtime.json"
    if cfg.RUNTIME == "native":
        write_json(rt, {"runtime": "native", "rocm": native_rocm(cfg)})
        return "native"
    if not sh(["docker", "info"], timeout=60).ok:
        rootctl("install-docker", timeout=1200)
    if sh(["docker", "info"], timeout=60).ok:
        have = lambda i: sh(["docker", "image", "inspect", i], timeout=60).ok
        for k in range(6):
            if have(cfg.RUN_IMAGE) or sh(["docker", "pull", "-q", cfg.RUN_IMAGE], timeout=7200, log_path=cfg.logs / "docker.log").ok:
                break
            util.sleep(1 if cfg.sim else 30 * (k + 1))
        if not have(cfg.BUILD_IMAGE):
            r = sh(["docker", "build", "-t", cfg.BUILD_IMAGE, "--build-arg", f"BASE={cfg.RUN_IMAGE}", "-f", str(cfg.root / "systemd" / "Dockerfile.build"),
                    str(cfg.root / "systemd")], timeout=3600, log_path=cfg.logs / "docker.log")
            if not r.ok:
                raise RuntimeError(f"build image: {r.out[-1500:]}")
        write_json(rt, {"runtime": "docker", "image": cfg.RUN_IMAGE,
                        "digest": sh(["docker", "image", "inspect", "-f", "{{index .RepoDigests 0}}", cfg.RUN_IMAGE], timeout=60).out.strip()})
        return "docker"
    rocm = Path(native_rocm(cfg))
    if cfg.RUNTIME == "auto" and (rocm / "lib").exists() and shutil.which("cmake") and shutil.which("ninja"):
        log(f"Docker is not usable: building natively with {rocm}")
        write_json(rt, {"runtime": "native", "rocm": str(rocm)})
        return "native"
    raise RuntimeError("no usable Docker daemon, and no native ROCm with cmake and ninja")


# ---- models ----------------------------------------------------------------------------------------------------------
def sha256_file(p: Path) -> str:
    r = subprocess.run(["sha256sum", str(p)], capture_output=True, text=True)
    if r.returncode == 0:
        return r.stdout.split()[0]
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 24), b""):
            h.update(b)
    return h.hexdigest()


def _known(cfg, role: str) -> Path | None:
    f = (read_json(cfg.run / "models.json", {}) or {}).get("files", {}).get(role)
    if f and Path(f["path"]).exists() and Path(f["path"]).stat().st_size == f["bytes"]:
        return Path(f["path"])
    return None


def _search_roots(cfg) -> list[Path]:
    r = [cfg.models, Path.home(), Path("/models"), Path("/data"), Path("/mnt"), Path("/srv"), Path("/opt"), Path("/media")]
    return [p for i, p in enumerate(r) if p.exists() and p not in r[:i]]


def ensure_models(cfg) -> dict:
    """Finds each file by size and sha256 anywhere sensible on the rig, else downloads it (resumable) and checks it."""
    mf = cfg.run / "models.json"
    files = (read_json(mf, {}) or {}).get("files", {})
    missing = [r for r in MODEL_FILES if not _known(cfg, r)]
    if missing:
        by_size: dict[int, list[Path]] = {}
        for root in _search_roots(cfg):
            q = sh(["find", str(root), "-xdev", "-maxdepth", "7", "-name", "*.gguf", "-size", "+500M", "-not", "-path", "*/.Trash*"], timeout=180, merge=False)
            for line in q.out.splitlines():
                try:
                    by_size.setdefault(Path(line).stat().st_size, []).append(Path(line))
                except OSError:
                    pass
        for role in missing:
            name, url, size, want = MODEL_FILES[role]
            hit = None
            for p in by_size.get(size, []):
                if cfg.sim or sha256_file(p) == want:
                    hit = p.resolve()
                    log(f"model {role}: using {hit}")
                    break
            if not hit:
                hit = cfg.models / name
                _download(cfg, url, hit, size, want)
            files[role] = {"path": str(hit), "bytes": size, "sha256": want}
            write_json(mf, {"files": files})
    if Path(files["main"]["path"]).parent != Path(files["main2"]["path"]).parent:      # the loader wants both parts side by side
        d = cfg.run / "models"
        d.mkdir(exist_ok=True)
        for r in ("main", "main2"):
            src, dst = Path(files[r]["path"]), d / MODEL_FILES[r][0]
            if src != dst and not dst.exists():
                try:
                    os.link(src, dst)
                except OSError:
                    shutil.copyfile(src, dst)
            files[r]["path"] = str(dst)
        write_json(mf, {"files": files})
    return files


def _download(cfg, url: str, dst: Path, size: int, want: str) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    part = dst.with_suffix(dst.suffix + ".part")
    for k in range(8):
        if part.exists() and part.stat().st_size > size:
            part.unlink()
        log(f"downloading {dst.name} ({util.human_bytes(size)}), try {k + 1}")
        sh(["curl", "-fL", "--retry", "20", "--retry-delay", "10", "--retry-all-errors", "-C", "-", "-sS", "-o", str(part), url], timeout=12 * 3600,
           log_path=cfg.logs / "download.log")
        if part.exists() and part.stat().st_size == size:
            got = sha256_file(part)
            if got == want:
                part.rename(dst)
                return
            log(f"{dst.name}: sha256 {got}, wanted {want}: downloading again")
            part.unlink()
        util.sleep(1 if cfg.sim else 20)
    raise RuntimeError(f"cannot download {url}")


# ---- llama.cpp, CPU only: the KLD reference and the quantizer --------------------------------------------------------
def ensure_llama(cfg, gpu) -> Path:
    src = cfg.run / "llama.cpp"
    out = src / "build" / "bin" / "llama-perplexity"
    if out.exists() and (src / "build" / "bin" / "llama-quantize").exists():
        return out.parent
    if not (src / ".git").exists():
        for k in range(4):
            shutil.rmtree(src, ignore_errors=True)
            if sh(["git", "clone", "-q", "--filter=blob:none", "--no-checkout", cfg.LLAMACPP_REPO, str(src)], timeout=1800, log_path=cfg.logs / "llama.log").ok:
                break
            util.sleep(1 if cfg.sim else 20 * (k + 1))
    r = sh(["git", "-C", str(src), "checkout", "-q", cfg.LLAMACPP_COMMIT], timeout=900, log_path=cfg.logs / "llama.log")
    if not r.ok:
        raise RuntimeError(f"llama.cpp checkout: {r.out[-500:]}")
    r = gpu.run("cmake -S . -B build -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_COMPILER=gcc -DCMAKE_CXX_COMPILER=g++ -DGGML_NATIVE=ON -DLLAMA_CURL=OFF "
                "-DLLAMA_OPENSSL=OFF -DLLAMA_BUILD_SERVER=OFF -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF && "
                f"cmake --build build -j {cfg.BUILD_JOBS * 2} --target llama-perplexity llama-quantize", "llama-build", 5400, workdir=src, gpu=False,
                log_path=cfg.logs / "llama.log")
    if not out.exists():
        raise RuntimeError(f"llama.cpp build: {r.out[-2000:]}")
    return out.parent


def ensure_kldbase(cfg, gpu) -> Path:
    """llama.cpp's log-probs over KLD_CHUNKS x 512 tokens, one token at a time, on the CPU: the same file format Ruby's own gate reads."""
    base = cfg.run / "kld" / f"Qwen4-35B-A3B-UD-Q4_K_XL-{cfg.KLD_CHUNKS}.kldbase"
    ok = base.with_suffix(".ok")
    if base.exists() and ok.exists():
        return base
    b = ensure_llama(cfg, gpu)
    files = ensure_models(cfg)
    base.parent.mkdir(parents=True, exist_ok=True)
    r = gpu.run(f"{b}/llama-perplexity -m {files['main']['path']} -t 12 -ngl 0 -fa 1 -f {cfg.root}/bench/prompts/kld-text.txt -c 512 --chunks {cfg.KLD_CHUNKS} -b 512 -ub 1 "
                f"--kl-divergence-base {base}", "kldbase", 3 * 3600, gpu=False, log_path=cfg.logs / "kldbase.log", cpus=gpu.build_cpus)
    m = re.search(r"Final estimate:.*", r.out)
    if not r.ok or not base.exists() or not (m or cfg.sim):
        raise RuntimeError(f"llama-perplexity: {r.out[-1500:]}")
    ok.write_text((m.group(0) if m else "sim") + "\n")
    return base


def host_snapshot(cfg, gpu) -> dict:
    """Read-only facts for the research swarm and the report."""
    g = lambda c, t=20: sh(c, timeout=t).out.strip()[:6000]
    def sysread(rel: str) -> str:
        try:
            return (SYS / rel).read_text().strip()
        except OSError:
            return ""                                  # some module parameters are root-only (gttsize on this rig)
    return {
        "time": util.iso(), "uname": " ".join(platform.uname()), "os": g("grep PRETTY_NAME /etc/os-release"), "cpu": g("lscpu | head -40"),
        "numa": g("numactl -H 2>/dev/null || cat /sys/devices/system/node/node*/meminfo | grep -E 'MemTotal|MemFree'"), "mem": g("free -b"),
        "cards": [c.as_dict() for c in gpu.cards], "sensors": gpu.temps(), "cmdline": util.tail(Path("/proc/cmdline"), 1),
        "amdgpu": {p: sysread(f"module/amdgpu/parameters/{p}") for p in ("runpm", "ppfeaturemask", "gttsize", "vm_fragment_size", "aspm", "mes")},
        "amdgpu_version": sysread("module/amdgpu/version"), "aspm": sysread("module/pcie_aspm/parameters/policy"),
        "governor": sysread("devices/system/cpu/cpu0/cpufreq/scaling_governor"), "thp": sysread("kernel/mm/transparent_hugepage/enabled"),
        "disk": g("df -B1 . | tail -1; lsblk -d -o NAME,MODEL,SIZE,ROTA"), "runtime": read_json(cfg.run / "runtime.json", {}),
        "helios_campaign": g("ls -d ~/*/hard_gates.json ~/*/02_constraints/hard_gates.json ~/*/*/02_constraints/hard_gates.json 2>/dev/null | head -5"),
    }
