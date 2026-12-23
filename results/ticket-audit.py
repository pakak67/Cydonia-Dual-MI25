#!/usr/bin/env python3
"""T-159 read-only ticket audit generator.

Usage: python3 results/ticket-audit.py [SNAPSHOT_JSON] > results/ticket-audit.md
Reads a campaign.json snapshot and the trunk `git ls-files` plus package paths.
Never writes to run/state, forge/, workflow/, roles/ or the engine tree.
"""
import hashlib
import json
import os
import subprocess
import sys
import time
from collections import Counter, defaultdict

PKG = "/home/user/helios900/helios-g9"
ENGINE = os.path.join(PKG, "run/engine")
DEFAULT_SNAP = os.path.join(PKG, "run/state/campaign.json")
OPEN = ("queued", "implementing", "ready", "gating")
CLOSED_DEAD = ("accepted", "done")
COST_H = {"S": 1.0, "M": 2.5, "L": 6.0}
TIMEOUT_MIN = 150.0  # forge/config.py:12 AGENT_TIMEOUT_MIN

DECLARED_NEW = {
    "tools/quant_dense.py": "T-155 how: write new CPU script in worktree tools/; T-168 reuses it",
    "results/quant-ledger.md": "T-153 accept: new output",
    "results/quant-kld-slice.md": "T-154 how/accept: new output",
    "results/ceilings-note.md": "T-162 how/accept: new output",
    "results/ceilings-check.json": "T-162 how/accept: new output",
    "results/roles-audit.md": "T-166 accept: new output",
    "results/controller-workflow-defects.md": "T-167 how/accept: new output",
    "scripts/check_isa.sh": "T-138 how step 2: new script (after stripping run/engine/ prefix)",
    "results/controller-defects.md": "T-160 how/accept: new output (under-declared in files)",
    "results/HW_FP16.md": "T-141 accept: new output (under-declared in files)",
    "results/HW_MEMORY.md": "T-142 accept: new output (under-declared in files)",
    "results/HW_SDMA.md": "T-143 accept: new output (under-declared in files)",
    "results/kstats-trunk.md": "T-157 how/accept: new output (under-declared in files)",
    "results/profile/decode-valid.md": "T-158 how/accept: new output (under-declared in files)",
    "results/quant-release-parity.md": "T-165 accept: new output (under-declared in files)",
    "run/scratch/R08/kld_ladder.json": "T-124 how step 4/accept: new scratch output (under-declared in files)",
    "results/ab-noise.md": "T-133 report output path proposed by T-159 (ticket says 'a report', no path)",
    "results/token-id-freq.md": "T-169 table output path proposed by T-159 (ticket says results/ table)",
    "results/ticket-audit.md": "T-159 required output",
}

# Ticket-specific corrections. Each key has structured text; 'files' is the full
# proposed corrected files list, 'depends' the full proposed corrected list, etc.
CORR = {
    "T-105": {
        "files": "['src/models/qwen4-35b-a3b/qwen4_rsplit.inc']",
        "files_why": "remove src/models/qwen4-35b-a3b/rs_ffn5.inc: not in trunk or package; it is an upstream-only reference (verified on branch upstream-pin: git -C run/engine ls-tree -r --name-only upstream-pin | grep rs_ffn5; ticket how text also cites upstream/main, but the local reference branch is upstream-pin)",
    },
    "T-109": {
        "depends": "['T-143', 'T-161']",
        "depends_why": "remove dangling R02-XCH-BLKS (minimum: []); copy-engine/two-stream work waits for T-143 SDMA audit and T-161 bounded waits (docs/decisions.md D-44)",
        "cost": "M bounded (<=150 min)",
        "cost_why": "L=360 min >150; split: keep two-stream kernel TsComm::xch/spt only, move copy-engine path after T-143 (D-32/D-44); gain cap ~0.4 %",
    },
    "T-115": {
        "depends": "['T-119', 'T-118', 'T-136', 'T-161']",
        "depends_why": "remove dangling R05-01; profile/tune first (T-119/T-118), fit +272.8 MiB/card (T-136), deadline (T-161); T-140 is done at snapshot (docs/decisions.md D-30/D-45)",
        "cost": "M bounded (<=150 min)",
        "cost_why": "L=360 min; merge/sequence with SPEC-01 as one lever (cap 1-1.5 % combined, never sum), first piece greedy single-slot device chain (D-32/D-45)",
    },
    "T-117": {
        "cost": "M bounded (<=150 min)",
        "cost_why": "L=360 min; keep S measurement first, then one arm only (32-row repack or two-lane); <=0.4 % non-exact cap; sequence after T-144/T-146 and coordinate k_hcw with T-104 (docs/decisions.md D-40)",
    },
    "T-121": {
        "files": "['src/kernels/mv_gfx900.hip', 'src/kernels/mv.hip', 'src/kernels/mv_fast.inc', 'src/models/qwen4-35b-a3b/qwen4_host.inc', 'src/models/qwen4-35b-a3b/qwen4_dec.inc', 'src/models/qwen4-35b-a3b/qwen4_rsplit.inc', 'src/models/qwen3.8-27b/qwen35.hip', 'src/kernels/gemm.hip', 'src/core/model.cpp', 'src/core/repack.cpp']",
        "files_why": "remove forbidden forge/gguf.py (read-only reference) and nonexistent tools/quantize/quantize.cpp (use $HG9_RUN/llama.cpp/build/bin/llama-quantize, verified executable; host copy /home/user/llama.cpp/build-vulkan/bin/llama-quantize also exists); add docs/env.md if new switch G9_DENSE_Q6/layout is added",
        "depends": "['T-124', 'T-155']",
        "depends_why": "live depends is None; add T-124 (12-chunk KLD ladder) and T-155 (byte-preserving weight builder) per D-19/D-32/D-36",
        "cost": "M bounded (<=150 min)",
        "cost_why": "L=360 min; reissue kernel-only after T-124/T-155 builds the GGUF (D-32); bundle mv.hip/mv_gfx900 rebuild with T-123/T-156 to pay ~26-min build once; cap ~1.4-1.7 %",
    },
    "T-122": {
        "depends": "['T-124', 'T-155', 'T-121']",
        "depends_why": "live depends is None; add T-124 + T-155 and sequence after T-121 (D-19/D-32/D-36)",
    },
    "T-123": {
        "files": "['src/kernels/mv_gfx900.hip', 'src/models/qwen3.8-27b/qwen35.hip', 'src/models/qwen4-35b-a3b/qwen4_host.inc', 'src/kernels/mv.hip', 'src/kernels/mv_row.inc']",
        "files_why": "remove forbidden forge/gguf.py and nonexistent tools/quantize/quantize.cpp (use llama-quantize binary)",
        "depends": "['T-124', 'T-155', 'T-121']",
        "depends_why": "live depends is None; add T-124, T-155, sequence after T-121 (D-19/D-32/D-36)",
    },
    "T-124": {
        "files": "['run/scratch/R08/kld_ladder.json']",
        "files_why": "remove forbidden forge/gguf.py and forge/bench.py (read-only imports/references) and nonexistent tools/quantize/quantize.cpp; add declared output run/scratch/R08/kld_ladder.json; src/core/model.cpp only if byte-copy/double-quant fallback is actually edited (accept: no kernel changes); ticket how still says --chunks 4/baseline 0.026472/0.0181 but the controller runs --chunks 12 with results/baseline.json 0.027525/0.030889 (forge/config.py:29-30, forge/bench.py:252-255, D-34)",
    },
    "T-126": {
        "depends": "['T-125', 'T-127', 'T-163']",
        "depends_why": "remove dangling R09-01 (minimum: []); sequence after T-125 and T-127, T-163 parity before acceptance (D-29; docs/orchestrator.md:42)",
        "cost": "M bounded (<=150 min)",
        "cost_why": "L=360 min; split/bound to token-parallel MTP prefill pairs only (boundary h row exchanges), low priority 33 (D-29/D-32)",
    },
    "T-130": {
        "depends": "['T-129']",
        "depends_why": "replace dangling R10-02 with T-129 (docs/decisions.md D-45)",
    },
    "T-133": {
        "files": "['results/ab-noise.md', 'results/baseline.json', 'results/tickets/']",
        "files_why": "remove forbidden forge/bench.py and forge/campaign.py (read-only); add explicit new report output results/ab-noise.md; baseline.json and results/tickets are read-only inputs",
    },
    "T-136": {
        "files": "['src/core/fit.cpp', 'src/models/qwen3.8-27b/tsplit.inc', 'src/models/qwen4-35b-a3b/qwen4_qsa.inc', 'tools/g9-server.cpp', 'src/models/qwen4-35b-a3b/qwen4_host.inc']",
        "files_why": "strip forbidden run/engine/ prefix; all 5 paths exist in trunk (HEAD fb5aa18)",
    },
    "T-137": {
        "files": "['src/core/fit.cpp', 'src/core/device.hip', 'src/core/ckpt.cpp', 'src/models/qwen4-35b-a3b/qwen4_rsplit.inc', 'src/models/qwen4-35b-a3b/qwen4_host.inc', 'src/models/qwen3.8-27b/qwen35.hip', 'tools/g9-server.cpp']",
        "files_why": "strip forbidden run/engine/ prefix; all 7 paths exist in trunk",
    },
    "T-138": {
        "files": "['src/kernels/gemm.hip', 'CMakeLists.txt', 'scripts/check_isa.sh']",
        "files_why": "strip forbidden run/engine/ prefix; src/kernels/gemm.hip and CMakeLists.txt exist in trunk; scripts/check_isa.sh is declared new by the ticket how ('Add scripts/check_isa.sh') and is not in trunk yet (do not call it missing)",
    },
    "T-139": {
        "files": "['hg9/config.json']",
        "files_why": "normalize forbidden run/engine/hg9/config.json -> hg9/config.json (exists in trunk); config_patch {env:{G9_KV:q8_0,G9_KV_HOST:0}} already carries the config change, so files may alternatively be omitted",
        "depends": "['T-136']",
        "depends_why": "replace dangling R14-01 with T-136 (fit ledger fix; D-32)",
    },
    "T-141": {
        "files": "['results/HW_FP16.md', 'results/profile/PROFILE.md', 'results/ceilings.json']",
        "files_why": "add accepted output results/HW_FP16.md (currently under-declared); keep existing package outputs/inputs",
        "depends": "['T-140']",
        "depends_why": "replace dangling HW-01 with T-140 (done at snapshot 048fa20); GPU rate measurement still waits for owner HALT clearance",
    },
    "T-142": {
        "files": "['results/HW_MEMORY.md', 'run/logs/baseline/baseline-0-server.log', 'results/host.json', 'src/core/fit.cpp']",
        "files_why": "add accepted output results/HW_MEMORY.md; normalize forbidden run/engine/src/core/fit.cpp -> src/core/fit.cpp (read-only reference; measure ticket)",
        "depends": "['T-140']",
        "depends_why": "replace dangling HW-01 with T-140 (done at snapshot); measurement still waits for owner HALT clearance",
    },
    "T-143": {
        "files": "['results/HW_SDMA.md', 'run/scratch/R09/pcie_r09b.out', 'sources/digests/rig-facts.md']",
        "files_why": "add accepted output results/HW_SDMA.md; keep existing read-only inputs",
        "depends": "['T-140']",
        "depends_why": "replace dangling HW-01 with T-140 (done at snapshot); measurement still waits for owner HALT clearance",
    },
    "T-155": {
        "kind": "measure (lane stays quant; 'code' is the allowed alternative)",
        "kind_why": "T-155 only builds a CPU tool/artifacts and changes no served weights; kind=quant makes campaign.had_quant() true (forge/campaign.py:663-664) and relaxes later non-quant total KLD budget 0.006 -> 0.010 (forge/bench.py:270) while gating a tool ticket (docs/decisions.md D-43/D-58)",
    },
    "T-156": {
        "depends": "['T-124', 'T-155', 'T-121']",
        "depends_why": "add T-155 (byte-preserving attention-Q6_K GGUF builder); keep T-124 and T-121 (D-19/D-32/D-36)",
        "cost": "split M + M (<=150 min each)",
        "cost_why": "L=360 min; split weight artifact/KLD piece (via T-155/T-124) from attn_mv9 mixed-type kernel piece; bundle mv.hip/mv_gfx900 rebuild with T-121/T-123 (D-32)",
    },
    "T-157": {
        "files": "['results/kstats-trunk.md', 'src/models/qwen3.8-27b/qwen35.hip', 'src/kernels/gemm.hip', 'src/kernels/mv_gfx900.hip']",
        "files_why": "add output results/kstats-trunk.md (named in how/accept); engine source paths are read-only compile inputs, no engine edit",
    },
    "T-158": {
        "files": "['results/profile/decode-valid.md', 'results/profile/PROFILE.md']",
        "files_why": "add declared new output results/profile/decode-valid.md (how/accept); PROFILE.md existing",
    },
    "T-159": {
        "files": "['results/ticket-audit.md']",
        "files_why": "workflow/backlog.json is the stale 36-ticket v1 seed (mtime 2026-12-19 03:18, sha256 655075ce...), not the live backlog; audit live run/state/campaign.json snapshot read-only and trunk git ls-files; output is results/ticket-audit.md",
    },
    "T-160": {
        "files": "['results/controller-defects.md', 'run/scratch/T-160/repro.py']",
        "files_why": "remove forbidden forge/release.py, forge/campaign.py, forge/gpu.py (read-only references in how); add accepted output results/controller-defects.md and scratch harness path (new)",
    },
    "T-165": {
        "files": "['results/quant-release-parity.md', 'tools/g9-kld.cpp', 'tools/g9-gen.cpp', 'src/models/qwen4-35b-a3b/qwen4_qsa.inc']",
        "files_why": "add accepted output results/quant-release-parity.md (currently under-declared); existing tools/source paths exist in trunk",
        "depends": "['T-140', 'T-124', 'T-151', 'T-155']",
        "depends_why": "add T-155: candidate GGUFs come from T-124/T-155 per ticket how and D-36; T-140 is done at snapshot",
    },
    "T-167": {
        "files": "['results/controller-workflow-defects.md', 'run/scratch/T-167/repro.py']",
        "files_why": "remove forbidden forge/campaign.py, forge/tickets.py, forge/agent.py (read-only references in how); workflow/schemas/* are currently maxItems 300/300 and are read-only unless a schema patch is intended (keep them only as inputs; controller restart required); add declared output results/controller-workflow-defects.md and scratch harness",
    },
    "T-168": {
        "files": "['tools/quant_dense.py', 'run/models.json', 'hg9/config.json']",
        "files_why": "normalize forbidden run/engine/hg9/config.json -> hg9/config.json (exists trunk); tools/quant_dense.py is the new T-155 tool (declared new); run/models.json is package tool-managed via hg9 add-model",
        "depends": "['T-119', 'T-124', 'T-155', 'T-115', 'T-140', 'SPEC-01']",
        "depends_why": "add SPEC-01 (host-serialization removal; D-43/D-58); T-140 is done at snapshot; T-115 remains open",
    },
    "T-169": {
        "files": "['results/token-id-freq.md', 'tools/token_id_audit.py', 'bench/prompts/', 'results/']",
        "files_why": "replace forbidden run/engine/tools/ prefix with engine worktree tools/ for a committed new script tools/token_id_audit.py; name output results/token-id-freq.md; bench/prompts/ and results/ are existing read-only input/output dirs (directory entries not file paths)",
        "depends": "[]",
        "depends_why": "remove T-140: CPU-only token-id audit uses no GPU (D-58); T-140 finished done at 11:42:30 snapshot, so no longer blocking, but dependency is still semantically wrong",
    },
    "T-178": {
        "depends": "['T-140', 'T-161']",
        "depends_why": "recommended sequencing: GPU row-split soak waits for T-140 (done at snapshot) and bounded waits T-161 (D-32/D-47)",
        "cost": "M bounded (<=150 min)",
        "cost_why": "L=360 min; split/bound first piece to tsplit symmetric P2P behind G9_RS_P2P=2 with exact check; long soak separate gate (D-32)",
    },
    "T-104": {
        "cost": "M bounded (<=150 min)",
        "cost_why": "L=360 min; first piece two-kernel 60/64-CU restructure after S measurement; add depends T-161 per D-47 and sequence after T-146/T-144; overlaps T-117 k_hcw work",
    },
    "DEC-07": {
        "cost": "M bounded (<=150 min)",
        "cost_why": "L=360 min; split/bound to first adjacent <12 us launch fusion group behind a switch; restart of further fusions separate; gain ceiling ~0.5 ms plain (D-32/D-40)",
    },
    "DEC-08": {
        "depends": "['T-173']",
        "depends_why": "DEC-03 is failed (status=failed): forge/tickets.py:107-110 auto-drops DEC-08 on next scan; retarget to T-173 (gates DEC-03 branch; T-173 queued) or remove DEC-03 and sequence after T-173",
    },
    "PF-04": {
        "depends": "['T-170', 'T-141']",
        "depends_why": "PF-02 is failed (auto-drop at forge/tickets.py:107-110); T-170 is the PF-02R replacement release profile and T-141 measures sustained rate at 150 W; sequence after T-128 (D-43); expected gain 8.0 stale, adjudicated cap ~0.8 % (0.5-1.0, D-43)",
        "cost": "split M + M (or M first shape)",
        "cost_why": "L=360 min; first M piece hand-written FP16 GEMM for one dominant shape behind switch, second piece other shape; cap gain ~0.8 %",
    },
    "PF-05": {
        "depends": "['T-170', 'T-141']",
        "depends_why": "PF-02 is failed (auto-drop); retarget to T-170/T-141; sequence after T-128/T-106; expected gain 4.0 stale, adjudicated ~0.8 % (D-40)",
        "cost": "M bounded (<=150 min)",
        "cost_why": "L=360 min; bound first piece to one-expert grouped matmul on high-token expert chunks for pp2048; rest separate",
    },
    "SPEC-01": {
        "depends": "['T-119', 'T-118', 'T-136', 'T-161']",
        "depends_why": "recommended sequencing from D-30/D-45/D-47: T-119/T-118 profiling and tuning first, T-136 fit for +272.8 MiB/card, T-161 bounded deadlines; merge/sequence with T-115 as one lever",
        "cost": "M bounded (<=150 min)",
        "cost_why": "L=360 min; split/bound to device acceptance -> follow piece, or merge/sequence with T-115 and cap combined MTP engine gain 1-1.5 % (never sum); expected gain 4.0 stale",
    },
    "SPEC-04": {
        "cost": "M bounded (<=150 min)",
        "cost_why": "L=360 min; bound first piece to drafter GGUF acquisition + single-card interface behind switch after T-136/T-142/T-134; keep low priority 30/speculative gain; expected gain 3.0 stale/low",
    },
    "T-162": {
        "depends": "split: geometry artifact depends ['T-153'], final rate update depends ['T-141']",
        "depends_why": "live ['T-141','T-153'] blocks CPU-only geometry on open T-141/T-153 (docs/orchestrator.md:41; D-58 note); if not split, at least document that CPU geometry may start before T-141; files results/ceilings-note.md + results/ceilings-check.json are valid declared-new outputs",
    },
}

# advisories attached to rows that otherwise have no field defect
ADVISORY = {
    "T-102": "seq: add T-161 before new spin kernel (D-47); qwen4_rsplit chain T-101 -> T-102 -> T-145 -> T-103 -> T-105",
    "T-108": "seq: after T-125; T-163 parity before acceptance (D-29)",
    "T-132": "cost M =150 min at limit; bound with unchanged-.co control and per-family timeouts (D-32/D-47)",
    "T-145": "seq: qwen4_rsplit chain T-101 -> T-102 -> T-145 -> T-103 -> T-105",
    "T-103": "seq: qwen4_rsplit chain T-101 -> T-102 -> T-145 -> T-103 -> T-105; add depends T-145? sequence per D-32/D-35",
    "T-101": "seq: qwen4_rsplit chain head; overlaps T-102/T-145/T-103/T-105",
    "T-174": "done; kept live priority 100/source owner at its close (was owner-added)",
    "T-177": "depends T-161 (open) is valid; live priority 0.0 vs intended 80",
}

# live intended priorities from docs/decisions.md D-58/D-72 / reviews/ADJUDICATION.md
INTENDED_PRIORITY = {
    "T-168": 12, "T-169": 20, "T-170": 91, "T-171": 78, "T-172": 86,
    "T-173": 88, "T-175": 90, "T-176": 90, "T-177": 80, "T-178": 75,
    "T-179": 65,
}
STALE_GAIN = [
    ("DEC-07", "~0.5 ms plain ceiling (~1 % absolute max)", "D-40"),
    ("DEC-08", "<=0.7 %", "D-40"),
    ("PF-04", "~0.8 % (0.5-1.0)", "D-43"),
    ("PF-05", "~0.8 %", "D-40"),
    ("SPEC-01", "1-1.5 % merged with T-115", "D-45"),
    ("SPEC-04", "keep low; DFlash2 GGUF absent", "adjudication 41"),
    ("T-104", "0.4-0.7 % (live 0.6 within cap)", "D-40"),
    ("T-106", "1.5-2.0 % (cap)", "D-36/D-43"),
    ("T-109", "~0.4 %", "D-40"),
    ("T-115", "1-1.5 % combined with SPEC-01", "D-45"),
    ("T-117", "<=0.4 % non-exact", "D-40"),
    ("T-121", "~1.4-1.7 %", "D-36"),
    ("T-122", "~0.5-0.85 %", "D-36"),
    ("T-123", "~0.5-0.6 % borderline", "D-36"),
    ("SPEC-02", "premise (adaptive controller) wrong; low", "adjudication 30"),
]

def esc(x):
    return str(x).replace("|", "\\|").replace("\n", " ")


def classify_file(f, tracked):
    if f.startswith("forge/"):
        exists = os.path.exists(os.path.join(PKG, f))
        return f"FORBIDDEN forge/ edit target: {f} (package {'exists' if exists else 'missing'}; read-only reference)"
    if f.startswith("run/engine/"):
        stripped = f[len("run/engine/"):]
        if stripped in tracked:
            return f"run/engine prefix: {f} -> {stripped} (exists trunk)"
        if stripped.endswith("/"):
            return f"run/engine prefix: {f} -> {stripped} (dir; normalize/remove)"
        if stripped in DECLARED_NEW or stripped.endswith("scripts/check_isa.sh"):
            return f"run/engine prefix: {f} -> {stripped} (declared new, not in trunk yet)"
        return f"run/engine prefix: {f} -> {stripped} (underlying not in trunk)"
    if f.startswith("run/state/") or f in ("run/state", "config.env") or f.startswith("systemd/"):
        return f"FORBIDDEN package path: {f} (state/config/systemd; read-only reference)"
    if f in tracked:
        return f"exists trunk: {f}"
    p = os.path.join(PKG, f)
    if os.path.exists(p):
        kind = "dir" if os.path.isdir(p) else "file"
        return f"package exists ({kind}): {f}"
    if f in DECLARED_NEW:
        return f"declared new: {f} ({DECLARED_NEW[f]})"
    return f"MISSING: {f}"


def classify_dep(d, ts, tid):
    if d not in ts:
        return f"DANGLING {d} (not a ticket id)"
    st = ts[d]["status"]
    if st in OPEN:
        extra = ""
        if tid == "T-169" and d == "T-140":
            extra = " (was open at 11:34; done at snapshot but CPU-only dependency should be removed)"
        return f"{d} ({st}{extra})"
    if st in CLOSED_DEAD:
        return f"{d} (settled:{st})"
    return f"{d} (DEAD:{st}; auto-drops per forge/tickets.py:107-110)"


def main():
    snap = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_SNAP
    raw = open(snap, "rb").read()
    sha = hashlib.sha256(raw).hexdigest()
    mtime = time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime(os.stat(snap).st_mtime))
    d = json.loads(raw)
    ts = d["tickets"]
    tracked = set(subprocess.check_output(["git", "-C", ENGINE, "ls-files"], text=True).splitlines())
    head = subprocess.check_output(["git", "-C", ENGINE, "rev-parse", "HEAD"], text=True).strip()
    tree = subprocess.check_output(["git", "-C", ENGINE, "rev-parse", "HEAD^{tree}"], text=True).strip()
    open_ids = [k for k, v in ts.items() if v["status"] in OPEN]
    open_ids.sort(key=lambda k: (OPEN.index(ts[k]["status"]), k))
    counts = Counter(v["status"] for v in ts.values())
    op_counts = Counter(ts[k]["status"] for k in open_ids)
    cost_counts = Counter(ts[k]["cost"] for k in open_ids)
    out = []
    A = out.append

    A("# T-159 open-ticket audit (live campaign snapshot)")
    A("")
    A(f"Snapshot: `{snap}` (source `/home/user/helios900/helios-g9/run/state/campaign.json`), "
      f"mtime {mtime}, sha256 `{sha}`, {len(raw)} bytes, {len(ts)} tickets.")
    A(f"Trunk: `git -C /home/user/helios900/helios-g9/run/engine` HEAD `{head}`, tree `{tree}`, "
      f"`git ls-files` = {len(tracked)} tracked files. READ-ONLY audit: no ticket, state, forge/, workflow/, roles/ or engine edit.")
    A("")
    A("Snapshot drift during the audit: at 11:34:42 UTC the live file was sha256 "
      "`dbfe31f7fd919d352b5d4f3c6c204d04fe754f9c95551c6c6c46a8042edbf05d` (115 tickets; 66 queued, 17 ready, 10 implementing, 1 gating; T-140 implementing, T-161 queued). "
      "By capture 11:42:33 UTC T-140 finished done (lo 11:42:30), T-161 moved to implementing, giving 93 open tickets (65 queued, 17 ready, 10 implementing, 1 gating). "
      "This report audits the 11:42:33 UTC snapshot `048fa206...`; T-140's record defect is listed in the closed-during-audit note below. "
      "Other agents may change state after this snapshot.")
    A("")
    A("`workflow/backlog.json` is the stale v1 seed (36 tickets, mtime 2026-12-19 03:18:03, sha256 `655075ce...`); "
      "`workflow/backlog.v2.json` is also stale (93 tickets: 76 queued + 17 ready, 22 live ids absent including closed tickets and T-106 etc.; mtime 2026-12-20 11:34:38). "
      "The live source is `run/state/campaign.json` (115 tickets), as required by the review note.")
    A("")
    A("## Method and reproduction command")
    A("")
    A("- Script: `/home/user/helios900/helios-g9/results/ticket-audit.py` (new, written by T-159; reads only). "
      f"sha256 `{hashlib.sha256(open(__file__,'rb').read()).hexdigest()}`.")
    A(f"- Command used: `cp /home/user/helios900/helios-g9/run/state/campaign.json /tmp/t159-campaign-snapshot.json && "
      f"python3 /home/user/helios900/helios-g9/results/ticket-audit.py /tmp/t159-campaign-snapshot.json > /home/user/helios900/helios-g9/results/ticket-audit.md`")
    A("- Definitions: open statuses = `('queued','implementing','ready','gating')` (`forge/tickets.py:11`); "
      "cost S/M/L = 60/150/360 min (`forge/tickets.py:13` COST_H 1.0/2.5/6.0); agent timeout = 150 min (`forge/config.py:12` AGENT_TIMEOUT_MIN=150.0). "
      "Existence = path in `git -C run/engine ls-files` at trunk HEAD, else package path exists at `/home/user/helios900/helios-g9`, else declared new if ticket how/accept says create it, else missing.")
    A("- Forbidden paths: `forge/`, `run/engine/` prefix (main checkout), `run/state/`, `systemd/`, `config.env` (roles/_common; T-159 limits). "
      "`forge/tickets.py:101-104` silently ignores missing depends ids; `forge/tickets.py:105-110` auto-drops a ticket on next scan if a depends ticket is closed non-accepted/done.")
    A("")
    A("## Summary")
    A("")
    A(f"- Open tickets at snapshot: **{len(open_ids)}** = " + ", ".join(f"{st} {op_counts[st]}" for st in OPEN if op_counts[st]) + ".")
    A(f"- All 115 statuses: " + ", ".join(f"{s} {counts[s]}" for s in sorted(counts)) + ".")
    A(f"- Cost of open tickets: S {cost_counts.get('S',0)} (60 min), M {cost_counts.get('M',0)} (150 min = limit, no headroom), "
      f"L {cost_counts.get('L',0)} (360 min >150 min; **defect**).")
    A("- Dangling depends: **8 tickets** (T-109 `R02-XCH-BLKS`, T-115 `R05-01`, T-126 `R09-01`, T-130 `R10-02`, "
      "T-139 `R14-01`, T-141 `HW-01`, T-142 `HW-01`, T-143 `HW-01`).")
    A("- Dead depends (closed failed, auto-drop on next scan): **3 tickets** (DEC-08 <- DEC-03 failed; PF-04 <- PF-02 failed; PF-05 <- PF-02 failed).")
    A("- Forbidden `forge/` paths in files: **6 tickets / 12 entries / 7 unique files** (T-121, T-123, T-124, T-133, T-160, T-167).")
    A("- `run/engine/` prefix in files: **7 tickets / 19 entries** (T-136, T-137, T-138, T-139, T-142, T-168, T-169).")
    A("- Nonexistent edit paths: **4 entries** — `tools/quantize/quantize.cpp` in T-121/T-123/T-124 (does not exist in engine or package; use verified `$HG9_RUN/llama.cpp/build/bin/llama-quantize`), and `src/models/qwen4-35b-a3b/rs_ffn5.inc` in T-105 (upstream-only reference on branch `upstream-pin`).")
    A("- Other path defects: T-159 `files` names stale `workflow/backlog.json` (must be `results/ticket-audit.md`); T-159/T-124/T-133/T-141/T-142/T-143/T-157/T-158/T-160/T-165 under-declare accepted output files; T-169 uses directory entries and `run/engine/tools/` prefix.")
    A("- Kind/lane: **T-155 kind=quant (lane quant) is wrong** -> `kind=measure` (or code), lane stays quant; no open `kind=code/lane=quant` ticket remains (QNT-01 is dropped); all 20 open config/host tickets have `config_patch`.")
    A("- Missing sequencing depends: T-121/T-122/T-123/T-156 lack T-124/T-155; T-165 lacks T-155; T-168 lacks SPEC-01; T-169 carries CPU-irrelevant T-140; T-162's CPU geometry is blocked by T-141/T-153.")
    A("- Priorities: 11 follow-up/added tickets have ignored live priorities; stale seed `expected_gain_pct` values remain uncapped. See live-state defects.")
    A("")
    A("## 1. Dangling depends (all 8; every missing id)")
    A("")
    A("| ticket | status | kind/lane | live depends | correction |")
    A("|---|---|---|---|---|")
    for k, v in sorted(ts.items()):
        if v["status"] not in OPEN:
            continue
        for dep in (v.get("depends") or []):
            if dep not in ts:
                c = CORR.get(k, {}).get("depends", "remove dangling id / map to real ticket")
                A(f"| {k} | {v['status']} | {v['kind']}/{v['lane']} | `{dep}` (missing) | {esc(c)} |")
    A("")
    A("All eight were confirmed in the live snapshot; source lines: `forge/tickets.py:101-104` silently `continue`s when `self.all.get(d) is None`. "
      "Mappings follow docs/decisions.md D-32/D-44/D-45: T-141/142/143 -> T-140; T-130 -> T-129; T-139 -> T-136; remove/sequence T-109 R02-XCH-BLKS, T-115 R05-01, T-126 R09-01.")
    A("")
    A("## 2. Dead depends (closed failed; would auto-drop)")
    A("")
    A("| ticket | status | kind/lane | live depends | correction |")
    A("|---|---|---|---|---|")
    for k in ("DEC-08", "PF-04", "PF-05"):
        v = ts[k]
        c = CORR[k]["depends"] + " — " + CORR[k]["depends_why"]
        A(f"| {k} | {v['status']} | {v['kind']}/{v['lane']} | {esc(v.get('depends'))} | {esc(c)} |")
    A("")
    A("`forge/tickets.py:105-110`: if any depends ticket is closed in `failed/dropped/rejected`, `next()` calls `close(tid, 'dropped', ...)` on the next scan. "
      "These three are not dangling (ids exist) but are dead dependencies; fix or drop deliberately.")
    A("")
    A("## 3. Other depends problems and sequencing dependencies")
    A("")
    A("| ticket | live depends -> status | defect / proposed correction |")
    A("|---|---|---|")
    for k in ("T-121", "T-122", "T-123", "T-156", "T-165", "T-168", "T-169", "T-162", "T-102", "T-104", "T-115", "SPEC-01", "T-178"):
        v = ts[k]
        deps = v.get("depends")
        depstr = ", ".join(classify_dep(x, ts, k) for x in deps) if deps else ("none" if deps is None else "[]")
        if k in CORR:
            c = (CORR[k].get("depends", "") + " — " + CORR[k].get("depends_why", "")).strip(" —")
        else:
            c = ADVISORY.get(k, "—")
        A(f"| {k} | {esc(depstr)} | {esc(c)} |")
    A("")
    A("Open-dep waits (valid, status check for every open ticket): " + "; ".join(
        f"{k} <- {d}({ts[d]['status']})" for k in sorted(open_ids)
        for d in (ts[k].get("depends") or []) if d in ts and ts[d]["status"] in OPEN) + ".")
    A("")
    A("## 4. Forbidden, missing and wrong-scope file paths")
    A("")
    A("### 4a. `forge/` path offenders in `files` (6 tickets, 12 entries; read-only references, never edit targets)")
    A("")
    A("| ticket | status | forge path(s) | proposed corrected files list |")
    A("|---|---|---|---|")
    for k, v in sorted(ts.items()):
        if v["status"] not in OPEN:
            continue
        fs = [f for f in (v.get("files") or []) if f.startswith("forge/")]
        if fs:
            A(f"| {k} | {v['status']} | {esc(', '.join(fs))} | `{esc(CORR[k]['files'])}` — {esc(CORR[k]['files_why'])} |")
    A("")
    A("Unique forge paths: `forge/gguf.py` (T-121, T-123, T-124), `forge/bench.py` (T-124, T-133), "
      "`forge/campaign.py` (T-133, T-160, T-167), `forge/release.py` (T-160), `forge/gpu.py` (T-160), "
      "`forge/tickets.py` (T-167), `forge/agent.py` (T-167). All 7 exist in the package but are forbidden edits; move them to read-only prose references.")
    A("")
    A("### 4b. `run/engine/` prefix offenders in `files` (7 tickets, 19 entries)")
    A("")
    A("| ticket | status | live files | proposed normalized files | note |")
    A("|---|---|---|---|---|")
    for k, v in sorted(ts.items()):
        if v["status"] not in OPEN:
            continue
        fs = [f for f in (v.get("files") or []) if f.startswith("run/engine/")]
        if fs:
            why = CORR[k]["files_why"]
            A(f"| {k} | {v['status']} | {esc(', '.join(fs))} | `{esc(CORR[k]['files'])}` | {esc(why)} |")
    A("")
    A("Mapping note: `run/engine/hg9/config.json` maps to tracked `hg9/config.json` in the engine worktree; "
      "`run/engine/scripts/check_isa.sh` maps to declared-new `scripts/check_isa.sh` (not in trunk); "
      "`run/engine/tools/` in T-169 is a directory prefix and maps to worktree `tools/` for a new script.")
    A("")
    A("### 4c. Nonexistent paths in `files`")
    A("")
    A("| ticket | status | missing path | classification | correction |")
    A("|---|---|---|---|---|")
    for k, f in [("T-105", "src/models/qwen4-35b-a3b/rs_ffn5.inc")]:
        A(f"| {k} | {ts[k]['status']} | `{f}` | not in trunk/package; upstream-only reference (`git -C run/engine ls-tree -r --name-only upstream-pin | grep rs_ffn5` lists it) | {esc(CORR[k]['files'])}: remove it; edit target is qwen4_rsplit.inc; how should cite upstream-pin, not upstream/main |")
    for k in ("T-121", "T-123", "T-124"):
        A(f"| {k} | {ts[k]['status']} | `tools/quantize/quantize.cpp` | not in engine trunk/package (`find /home/user/helios900/helios-g9 -name quantize.cpp` finds only llama.cpp internal source, not an editable engine file) | remove; use `$HG9_RUN/llama.cpp/build/bin/llama-quantize` (verified executable; also /home/user/llama.cpp/build-vulkan/bin/llama-quantize) |")
    A("")
    A("### 4d. Under-declared declared-new outputs (named in how/accept but absent from `files`)")
    A("")
    A("| ticket | status | declared new path(s) to add |")
    A("|---|---|---|")
    for k, paths in [("T-124", "run/scratch/R08/kld_ladder.json"), ("T-133", "results/ab-noise.md (proposed explicit report path)"),
                     ("T-141", "results/HW_FP16.md"), ("T-142", "results/HW_MEMORY.md"), ("T-143", "results/HW_SDMA.md"),
                     ("T-157", "results/kstats-trunk.md"), ("T-158", "results/profile/decode-valid.md"),
                     ("T-160", "results/controller-defects.md (and run/scratch/T-160/repro.py)"),
                     ("T-165", "results/quant-release-parity.md"), ("T-169", "results/token-id-freq.md; tools/token_id_audit.py (proposed explicit paths)")]:
        if k in ts:
            A(f"| {k} | {ts[k]['status']} | {esc(paths)} |")
    A("")
    A("### 4e. Valid declared-new files already present in `files`")
    A("")
    A("| ticket | status | declared new path(s) | evidence |")
    A("|---|---|---|---|")
    by_new = defaultdict(list)
    for k, v in ts.items():
        if v["status"] not in OPEN:
            continue
        for f in (v.get("files") or []):
            if f in DECLARED_NEW and not f.startswith("run/engine/") and f not in ("results/ab-noise.md", "results/token-id-freq.md", "results/ticket-audit.md"):
                by_new[k].append(f)
    for k in sorted(by_new):
        fs = by_new[k]
        A(f"| {k} | {ts[k]['status']} | {esc(', '.join(fs))} | {esc('; '.join(DECLARED_NEW[f] for f in fs))} |")
    A("")
    A("### 4f. Closed-during-audit / recent record path defects (T-140, now done)")
    A("")
    A("T-140 status moved implementing -> done at 11:42:30 UTC (snapshot 048fa20); its delivered audit is `results/HW_HEALTH.md` (26,389 B, mtime 2026-12-20 11:41). "
      "Its `files` list still contains forbidden `run/state/campaign.json` (read-only reference), omits its output `results/HW_HEALTH.md`, and lists runtime inputs. "
      "Proposed corrected files for the record (no state mutation by T-159): `['results/HW_HEALTH.md', 'run/logs/forge.log', 'results/host.json', 'run/cap_w']` "
      "(first is output; others read-only inputs; remove `run/state/campaign.json`). T-140 completion settles live dependencies T-161, T-165, T-168, T-169; "
      "after fixing dangling HW-01, T-141/T-142/T-143 also point to done T-140.")
    A("")
    A("## 5. Kind/lane and config_patch audit")
    A("")
    A("| ticket | live kind/lane | issue | proposed correction |")
    A("|---|---|---|---|")
    A("| T-155 | quant/quant | Only builds a CPU tool/artifacts; changes no served weights. kind=quant makes campaign.had_quant() true (forge/campaign.py:663-664) and relaxes later non-quant KLD total 0.006 -> 0.010 (forge/bench.py:270), and routes a tool ticket through quant gates. | kind -> measure (or code), lane stays quant (docs/decisions.md D-43/D-58) |")
    A("")
    A("Checks on all 93 open tickets: all kind and lane enum values valid; all 20 open config/host tickets (CFG-03..12, HOST-02..04, T-107, T-110, T-120, T-139) have config_patch; "
      "all kind=quant/lane=quant open tickets (T-121, T-122, T-123, T-155, T-156, T-168) except T-155 do change served weights; "
      "no open kind=code/lane=quant mismatch remains (QNT-01 was dropped). T-107/T-110/T-139 list existing engine source/config paths as references; T-139's forbidden prefix is fixed in section 4b.")
    A("")
    A("## 6. Size / cost against the 150-minute agent limit")
    A("")
    A(f"Open tickets: S=60 min ({cost_counts.get('S',0)}), M=150 min ({cost_counts.get('M',0)}; equal to limit, no headroom), "
      f"L=360 min ({cost_counts.get('L',0)}; 2.4x limit, **defect**). The 13 L tickets are all queued:")
    A("")
    A("| ticket | status | kind/lane | live cost | proposed split/cap |")
    A("|---|---|---|---|---|")
    l_ids = ["DEC-07", "PF-04", "PF-05", "SPEC-01", "SPEC-04", "T-104", "T-109", "T-115", "T-117", "T-121", "T-126", "T-156", "T-178"]
    for k in l_ids:
        v = ts[k]
        A(f"| {k} | {v['status']} | {v['kind']}/{v['lane']} | L=360 >150 | {esc(CORR[k]['cost_why'])} |")
    A("")
    A("M tickets (24 open) are exactly at the 150-minute limit; scope them to finish within one agent run. T-132 (M) is explicitly named for bounding in D-32.")
    A("")
    A("## 7. File overlaps and sequencing")
    A("")
    A("### 7a. Shared path appearances among open tickets (all kinds; measure tickets may read only)")
    A("")
    A("| # open tickets | path | tickets |")
    A("|---|---|---|")
    byfile = defaultdict(list)
    for k in open_ids:
        for f in (ts[k].get("files") or []):
            if not f.startswith(("forge/", "run/engine/")):
                byfile[f].append(k)
    for f, ids in sorted(byfile.items(), key=lambda x: (-len(x[1]), x[0])):
        if len(ids) >= 2:
            A(f"| {len(ids)} | `{f}` | {esc(', '.join(ids))} |")
    A("")
    A("### 7b. Required/known sequencing and bundling (docs/decisions.md D-32/D-35/D-43/D-47)")
    A("")
    A("- `src/models/qwen4-35b-a3b/qwen4_rsplit.inc`: T-101 -> T-102 -> T-145 -> T-103 -> T-105 (D-32/D-35); do not run concurrently. "
      "DEC-01 is gating on rsplit/tsplit; T-144 implementing touches rsplit/mixn/g9_dot.h; T-136 implementing touches tsplit/qsa/host; T-161 implementing touches mixn/rsplit/tsplit/qwen35.hip; coordinate T-137/T-175/T-178/T-109/T-121 after those land.")
    A("- `src/kernels/mv.hip`: T-121, T-123, T-156 all edit it (plus mv_gfx900.hip/mv_fast.inc/mv_row.inc): bundle to pay the ~26-min mv.hip rebuild once (D-32; AGENTS.md warns mv.hip/headers are long builds). "
      "T-122 edits mv_gfx900.hip; T-132/T-157 read mv_gfx900.hip for measurement.")
    A("- `src/models/qwen4-35b-a3b/qwen4_host.inc`: T-136 (implementing) lands first; T-125 before T-108/T-126/T-127 (D-29); "
      "T-145 overlaps rsplit/host; T-104/T-117 both rewrite k_hcw up half (overlapping same lever; sequence, do not sum gains); "
      "T-121/T-122/T-123 quant touch host for layout/load; T-149 cancels long prefill; T-178 P2P.")
    A("- `src/models/qwen3.8-27b/qwen35.hip`: T-106 implementing touches mmqk_pk/qwen35.hip; T-119/T-146/T-157 are implementing read/audit tickets; "
      "T-125 -> T-108/T-126/T-127 chain; T-161 deadlines before new spin kernels; T-136/T-137 fit/startup; T-156/T-121/T-123 quant; T-173/T-175 gates after T-140/owner approval.")
    A("- `src/kernels/gemm.hip`: T-146/T-157 (implementing measure) first for evidence; T-128 first concrete GEMM step (D-43); then T-129 -> T-130 (T-130 depends T-129); "
      "PF-04/PF-05 after T-128/T-170/T-141; T-110 is a config A/B (no code change per how); T-138 measures G9_GEMM_I8 and adds ISA script.")
    A("- `src/models/qwen4-35b-a3b/qwen4_mixn.inc`: T-144 implementing code-pf budgets first; T-146 measure; T-104 and T-117 overlap k_hcw up-half rewrite; T-161 deadlines; T-122 Q6_K mixer; T-177 barrier deadlines.")
    A("- `tools/g9-server.cpp`: T-136 implementing first; T-119 implementing measure profiles MTP step; then SPEC-01/SPEC-02/SPEC-04/T-115/T-116/T-118/T-149/T-150/T-125; D-45/D-30 cap SPEC-01+T-115 1-1.5 % combined.")
    A("- `src/models/qwen4-35b-a3b/qwen4_qsa.inc`: T-136 implementing fit first; T-172/T-176/T-179 after; T-115/T-151/T-165 parity/measure; T-132 bounded hang isolation.")
    A("- `src/models/qwen3.8-27b/tsplit.inc`: DEC-01 gating then T-136 implementing; T-161 deadlines; T-178 P2P after; T-108/T-109/T-171; T-107 config A/B no code change.")
    A("- `results/profile/PROFILE.md`: T-141/T-158/T-170 write/update; serialize. `results/host.json`: T-140 done/T-142 read or update. "
      "`results/ceilings.json`: T-141 updates/reads and T-162 publishes ceilings-note/check (T-141 before final T-162 rate).")
    A("- Model registration (`run/models.json`, `hg9/config.json`): T-121/T-123/T-156/T-168; only one registered derivative GGUF is allowed at a time (D-03) and model swaps wait for T-136 fit/T-142 memory ledger/T-165 parity.")
    A("")
    A("## 8. Live-state observations for adjudicator/orchestrator (not mutated)")
    A("")
    A("| item | live snapshot value | expected / evidence |")
    A("|---|---|---|")
    A("| T-155 kind | quant/quant | measure (or code)/quant; had_quant relaxes KLD budget (D-43/D-58) |")
    A("| T-140 | done at 11:42:30; priority 100 | was implementing at 11:34; audit results/HW_HEALTH.md delivered 11:41; record still lists forbidden run/state/campaign.json |")
    A("| T-161 | implementing, priority 100 | started from queued at ~11:42; depends T-140 now settled done |")
    A("| T-174 | done, priority 100, source owner | kept live priority 100/source owner |")
    for k in ("T-168", "T-169", "T-170", "T-171", "T-172", "T-173", "T-175", "T-176", "T-177", "T-178", "T-179"):
        v = ts[k]
        A(f"| {k} priority | {v.get('priority')} | intended {INTENDED_PRIORITY[k]} (D-58/D-72); follow-up priority ignored when added |")
    A("| expected_gain_pct | seed values still live | adjudicated caps not applied; see table below (D-40/D-57) |")
    A("| counters.gated | 12 | last gate dir `run/logs/gates/CFG-06-1220-044004` at 05:10; 7 gate dirs exist (CFG-01 x3, CFG-02, CFG-06 x2, HOST-01); stopped DEC-01 gate at 09:58 counted gated (forge/campaign.py:986-1006) |")
    A("| workflow/backlog.json | 36-ticket v1 seed, 2026-12-19 03:18 | stale; not the live backlog; T-159 files should not name it |")
    A("| T-124 how text | says `--chunks 4`, baseline 0.026472/0.0181 | controller uses KLD_CHUNKS=12 with results/baseline.json 0.027525/0.030889 (forge/config.py:29-30; forge/bench.py:252-255; D-34) |")
    A("")
    A("Stale live `expected_gain_pct` vs adjudicated cap:")
    A("")
    A("| ticket | live expected_gain_pct | adjudicated cap/status | source |")
    A("|---|---|---|---|")
    for k, cap, src in STALE_GAIN:
        if k in ts:
            A(f"| {k} | {ts[k].get('expected_gain_pct')} | {esc(cap)} | {esc(src)} |")
    A("")
    A("## 9. One row per open ticket (93 at snapshot 048fa206)")
    A("")
    A("Legend: Q=queued, R=ready, I=implementing, G=gating; files cell says exists trunk / package exists / declared new / MISSING / FORBIDDEN / run/engine prefix for every listed path; "
      "depends cell gives id(status); correction column gives concrete proposed corrected files/depends/kind/cost for each defect (full lists).")
    A("")
    A("| id | status | kind/lane | cost vs 150m | files (per-path classification) | depends (exists & status) | proposed correction / defect |")
    A("|---|---|---|---|---|---|---|")
    for k in open_ids:
        v = ts[k]
        st = v["status"]
        ab = {"queued": "Q queued", "ready": "R ready", "implementing": "I implementing", "gating": "G gating"}[st]
        cost = v["cost"]
        cstr = {"S": "S 60m", "M": "M 150m (=limit)", "L": "**L 360m >150m**"}[cost]
        fl = v.get("files") or []
        fcell = "<br>".join(esc(classify_file(f, tracked)) for f in fl) if fl else ("none (config_patch)" if v.get("config_patch") else "none")
        deps = v.get("depends")
        if deps is None:
            dcell = "none"
        elif deps == []:
            dcell = "[]"
        else:
            dcell = "<br>".join(esc(classify_dep(x, ts, k)) for x in deps)
        c = CORR.get(k)
        parts = []
        if c:
            for fld, label in (("files", "files"), ("depends", "depends"), ("kind", "kind"), ("cost", "cost")):
                if fld in c:
                    parts.append(f"**{label} ->** `{c[fld]}`: {c.get(fld+'_why','')}")
        adv = ADVISORY.get(k)
        if adv and not c:
            parts.append(adv)
        elif adv and c:
            parts.append("advisory: " + adv)
        ccell = "<br>".join(esc(x) for x in parts) if parts else "—"
        A(f"| {k} | {ab} | {v['kind']}/{v['lane']} | {cstr} | {fcell} | {dcell} | {ccell} |")
    A("")
    A("## 10. Closed-during-audit note (T-140) and non-open records")
    A("")
    A("- T-140 (done at 11:42:30 UTC): at start snapshot it was open (implementing); its `files` contained forbidden `run/state/campaign.json` and omitted output `results/HW_HEALTH.md`. "
      "Proposed record cleanup: `['results/HW_HEALTH.md', 'run/logs/forge.log', 'results/host.json', 'run/cap_w']`. Its completion makes pending dangling mappings to T-140 settle once applied.")
    A("- No ticket/state/workflow/forge/roles file was modified by this audit; only new files `results/ticket-audit.md` and `results/ticket-audit.py` (plus agent out.json) were written.")
    A("")
    sys.stdout.write("\n".join(out) + "\n")


if __name__ == "__main__":
    main()
