#!/usr/bin/env python3
"""T-157: reproduce trunk device compiles and run forge.profiler.kstats with absolute llvm-readelf.
Read-only w.r.t. forge/ and run/engine; writes only under run/scratch/T-157.
"""
import json
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

PACK = Path("/home/user/helios900/helios-g9")
WT = PACK / "run/wt/T-157"
OUT = PACK / "run/scratch/T-157"
RAW = OUT / "raw"
R = os.environ.get("ROCM_PATH", "/home/user/therock-gfx900/lib/python3.12/site-packages/_rocm_sdk_devel")
READELF = f"{R}/llvm/bin/llvm-readelf"
CLANG = f"{R}/llvm/bin/clang++"
sys.path.insert(0, str(PACK))
from forge.profiler import kstats  # read-only import

SOURCES = [
    "src/models/qwen3.8-27b/qwen35.hip",
    "src/kernels/gemm.hip",
    "src/kernels/mv_gfx900.hip",
]

OUT.mkdir(parents=True, exist_ok=True)
RAW.mkdir(parents=True, exist_ok=True)

nin = (WT / "build/build.ninja").read_text(errors="replace")

# readelf argv[0] check
with open(OUT / "readelf_path_check.txt", "w") as fh:
    for label, exe in (("bare", "llvm-readelf"), ("absolute", READELF)):
        r = subprocess.run([exe, "--version"], capture_output=True, text=True)
        fh.write(f"$ {exe} --version\nrc={r.returncode}\nstdout:\n{r.stdout}\nstderr:\n{r.stderr}\n")
        print(label, "readelf --version rc", r.returncode, r.stderr.strip().splitlines()[:1])

summary = {}
for src in SOURCES:
    name = Path(src).stem
    full = str((WT / src).resolve())
    m = re.search(r"^build [^\n]*: [^\n]*" + re.escape(full) + r"[ \n].*?\n((?:  [^\n]*\n)+)", nin, re.M)
    if not m:
        raise SystemExit(f"no build.ninja rule for {src}")
    fl = " ".join(
        re.search(rf"^  {k} = (.*)$", m.group(1), re.M).group(1)
        for k in ("DEFINES", "INCLUDES", "FLAGS")
        if re.search(rf"^  {k} = ", m.group(1), re.M)
    )
    co = OUT / f"{name}.co"
    cmd = [CLANG] + shlex.split(fl) + ["-x", "hip", "--cuda-device-only", "--no-gpu-bundle-output", "-o", str(co), full]
    cmdline = shlex.join(cmd)
    (OUT / f"{name}.co.cmd").write_text(cmdline + "\n")
    print(f"=== {src} ===")
    print(f"$ {cmdline}")
    t0 = time.time()
    p = subprocess.run(cmd, cwd=str(WT / "build"), capture_output=True, text=True)
    dt = time.time() - t0
    (OUT / f"{name}.co.log").write_text(
        f"cmd: {cmdline}\nrc: {p.returncode}\nseconds: {dt:.1f}\nstdout:\n{p.stdout}\nstderr:\n{p.stderr}\n"
    )
    print(f"compile rc={p.returncode} {dt:.1f}s log={OUT / (name + '.co.log')}")
    if p.returncode != 0:
        raise SystemExit(f"compile failed for {src}")
    # raw readelf outputs (same two calls kstats makes)
    for opt, suffix in (("--notes", "notes"), ("-sW", "syms")):
        rr = subprocess.run([READELF, opt, str(co)], capture_output=True, text=True)
        rp = RAW / f"{name}.{suffix}.txt"
        rp.write_text(rr.stdout)
        print(f"readelf {opt} -> {rp} ({rp.stat().st_size} B, rc={rr.returncode})")
    # broken default (bare argv[0]) vs absolute readelf
    bad = kstats(co)
    good = kstats(co, readelf=READELF)
    (OUT / f"default_kstats_{name}.json").write_text(json.dumps(bad))
    jp = OUT / f"kstats_{name}.json"
    jp.write_text(json.dumps(good, indent=1, sort_keys=True) + "\n")
    nt = len(good)
    total_code = sum(v["code"] for v in good.values())
    gt = sum(1 for v in good.values() if v["code"] > 32768)
    vsp = sum(1 for v in good.values() if v["vspill"] > 0)
    ssp = sum(1 for v in good.values() if v["sspill"] > 0)
    print(f"{src}: default_kstats={len(bad)} kernels; absolute_kstats={nt} kernels, code={total_code} B, >32KB={gt}, vspill>0={vsp}, sspill>0={ssp}")
    summary[name] = {
        "source": src,
        "commit": subprocess.run(["git", "-C", str(WT), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip(),
        "co_bytes": co.stat().st_size,
        "co_sha256": subprocess.run(["sha256sum", str(co)], capture_output=True, text=True).stdout.split()[0],
        "compile_seconds": round(dt, 1),
        "command": cmdline,
        "log": str(OUT / f"{name}.co.log"),
        "kstats_json": str(jp),
        "kernels": nt,
        "total_code_bytes": total_code,
        "gt32k": gt,
        "vspill_gt0": vsp,
        "sspill_gt0": ssp,
        "default_kstats_kernels": len(bad),
    }
(OUT / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")
print("summary:", OUT / "summary.json")
