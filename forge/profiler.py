"""The profile packet: where a decode pass and a prompt chunk spend their time on this rig. Reviewers and implementers read it."""
from __future__ import annotations

import csv
import re
import subprocess
from pathlib import Path

from . import bench, util
from .util import log, write_json


def kernel_table(trace_dir: Path) -> list[dict]:
    """rocprofv3 kernel-trace CSVs -> calls and time by kernel and card, longest first."""
    agg: dict[tuple, list] = {}
    for f in trace_dir.rglob("*kernel_trace.csv"):
        with open(f, newline="", errors="replace") as fh:
            for row in csv.DictReader(fh):
                n = row.get("Kernel_Name") or row.get("kernel_name") or "?"
                a = row.get("Agent_Id") or row.get("agent_id") or ""
                try:
                    d = int(row["End_Timestamp"]) - int(row["Start_Timestamp"])
                except (KeyError, ValueError):
                    continue
                e = agg.setdefault((n, a), [0, 0])
                e[0] += 1
                e[1] += d
    out = [{"kernel": short(n), "card": a, "calls": c, "ms": round(t / 1e6, 3), "us_each": round(t / 1e3 / c, 2)} for (n, a), (c, t) in agg.items()]
    return sorted(out, key=lambda r: -r["ms"])


def short(name: str) -> str:
    if name.startswith("_Z"):
        try:
            name = subprocess.run(["c++filt", name], capture_output=True, text=True, timeout=10).stdout.strip() or name
        except (OSError, subprocess.TimeoutExpired):
            pass
    name = re.sub(r"\(.*$", "", name.replace(".kd", ""))
    return re.sub(r"^(void )?(g9::)?", "", name)[:110]


def packet(cfg, gpu, arm, out: Path) -> dict:
    """Runs under the lease the caller holds. Each part may fail on its own: a missing profiler does not stop the campaign."""
    out.mkdir(parents=True, exist_ok=True)
    m = bench.model_path(cfg, arm.config.get("model", "main"))
    text = f"{cfg.root}/bench/prompts/kld-text.txt"
    env = bench.env_of(arm)
    res: dict = {"commit": arm.commit, "time": util.iso()}

    def part(name: str, script: str, extra: dict | None = None, timeout: float = 600):
        try:
            r = gpu.run(script, f"profile-{name}", timeout, env={**env, **(extra or {})}, log_path=out / f"{name}.log")
            if not r.ok:
                log(f"profile {name}: rc {r.rc}")
            return r.out
        except util.Stopped:
            raise
        except Exception as e:
            log(f"profile {name}: {e}")
            return ""
    o = part("parts", f"{arm.bin}/g9-vbench {m} -f {text} --ctx 4096 --reps 20 --widths 1,2,3,5,8,12,16", {"G9_PARTS": 1})
    res["parts"] = [l.strip() for l in o.splitlines() if l.startswith("parts:")]
    o = part("ffn", f"{arm.bin}/g9-vbench {m} -f {text} --ctx 4096 --reps 60 --widths 1,5,12", {"G9_FFN_TS": 1})
    res["ffn_phases"] = [l.strip() for l in o.splitlines() if re.search(r"k_ff[nm]|router|gate/up", l)][-12:]
    o = part("matrices", f"{arm.bin}/g9-vbench {m} --mv --widths 1,2,5,8", timeout=900)
    res["matrices"] = [l.strip() for l in o.splitlines() if "|" in l or l.startswith("all matrices")]
    for name, args in (("prefill2048", "--pp 2048"), ("decode1", f"-f {text} -n 64 --temp 0 --mtp 0 --mtp-file none")):
        d = out / f"trace-{name}"
        part(f"trace-{name}", f"command -v rocprofv3 >/dev/null && rocprofv3 --kernel-trace --output-format csv -d {d} -o t -- {arm.bin}/g9-gen {m} {args}", timeout=900)
        rows = kernel_table(d)
        if rows:
            res[name] = {"total_ms": round(sum(r["ms"] for r in rows), 2), "kernels": rows[:45]}
        for f in d.rglob("*.csv"):
            f.unlink(missing_ok=True)
    write_json(out / "profile.json", res)
    (out / "PROFILE.md").write_text(markdown(res), encoding="utf-8")
    return res


def markdown(p: dict) -> str:
    L = [f"# Profile of trunk {p['commit'][:12]} ({p['time']})", ""]
    if p.get("parts"):
        L += ["## Decode and check passes by part (`G9_PARTS=1`; graphs off, so slightly slower than a real pass)", "", "```", *p["parts"], "```", ""]
    if p.get("ffn_phases"):
        L += ["## `k_ffn` / `k_ffm` phases (`G9_FFN_TS`)", "", "```", *p["ffn_phases"], "```", ""]
    if p.get("matrices"):
        L += ["## Matvecs by type and shape (`g9-vbench --mv`, microseconds by width)", "", "```", *p["matrices"], "```", ""]
    for k, title in (("prefill2048", "Prefill of 2048 tokens, by kernel (rocprofv3, includes one warm run)"), ("decode1", "Decode without drafts, by kernel (includes the prompt)")):
        if p.get(k):
            L += [f"## {title}", "", f"Total kernel time {p[k]['total_ms']} ms over both cards.", "", "| kernel | card | calls | ms | us each |", "|---|---|---:|---:|---:|"]
            L += [f"| `{r['kernel']}` | {r['card']} | {r['calls']} | {r['ms']} | {r['us_each']} |" for r in p[k]["kernels"][:30]] + [""]
    return "\n".join(L) + "\n"


# ---- static facts about compiled kernels -----------------------------------------------------------------------------
def kstats(code_object: Path, readelf: str = "llvm-readelf") -> dict[str, dict]:
    """Registers, spills, LDS and code size of every kernel in a device code object."""
    notes = subprocess.run([readelf, "--notes", str(code_object)], capture_output=True, text=True).stdout
    out: dict[str, dict] = {}
    for m in re.finditer(r"\.group_segment_fixed_size:\s*(\d+).*?(?=\.group_segment_fixed_size|amdhsa\.target|\Z)", notes, re.S):
        b = m.group(0)

        def g(k):
            x = re.search(rf"\.{k}:\s*(\S+)", b)
            return x.group(1) if x else "0"
        out[g("name")] = {"vgpr": int(g("vgpr_count")), "vspill": int(g("vgpr_spill_count")), "sgpr": int(g("sgpr_count")), "sspill": int(g("sgpr_spill_count")),
                          "scratch": int(g("private_segment_fixed_size")), "lds": int(m.group(1)), "code": 0}
    sym = subprocess.run([readelf, "-sW", str(code_object)], capture_output=True, text=True).stdout
    for l in sym.splitlines():
        p = l.split()
        if len(p) >= 8 and p[3] == "FUNC" and p[7] in out:
            out[p[7]]["code"] = int(p[2], 0)
    return out


def kstats_diff(new: dict, old: dict | None) -> str:
    """The kernels that differ (or all, without an old set), worst first. Over 32 KB of code a kernel no longer fits the instruction cache."""
    rows = []
    for k, v in new.items():
        o = (old or {}).get(k)
        if old is not None and o == v:
            continue
        rows.append((v["vspill"] * 1000 + v["code"], k, v, o))
    rows.sort(reverse=True)
    L = [f"{len(new)} kernels, {len(rows)} {'changed or new' if old is not None else 'listed'} (vgpr / vgpr spills / scratch bytes / LDS / code bytes)"]
    for _, k, v, o in rows[:60]:
        was = f"   was {o['vgpr']}/{o['vspill']}/{o['scratch']}/{o['lds']}/{o['code']}" if o else ("   new" if old is not None else "")
        flag = " SPILLS" if v["vspill"] else ""
        flag += " >32KB" if v["code"] > 32768 else ""
        L.append(f"{v['vgpr']}/{v['vspill']}/{v['scratch']}/{v['lds']}/{v['code']}{flag}  {short(k)}{was}")
    return "\n".join(L)
