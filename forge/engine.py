"""The engine repository: trunk, worktrees, container builds. Trunk is always a build that passed every gate."""
from __future__ import annotations

import contextlib
import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path

from . import gitx, mergeconf, util
from .util import read_json, write_json

TRUNK = "hg9/trunk"
TARGETS = "g9-server g9-gen g9-kld g9-vbench g9-api-test"
BINS = TARGETS.split()
CONFIG = "hg9/config.json"
HOST_KEYS = ("governor", "thp", "aspm", "perf")       # host settings a ticket may try; the root helper knows how to undo each
_trunk_lock = threading.RLock()


def ensure_repo(cfg) -> Path:
    """Clones the engine from the bundle in the package (so the pinned source cannot disappear), creates trunk, adds our two files."""
    e = cfg.engine
    if not (e / ".git").exists():
        shutil.rmtree(e, ignore_errors=True)
        e.parent.mkdir(parents=True, exist_ok=True)
        src = cfg.root / "sources" / "engine.bundle"
        r = subprocess.run(["git", "clone", "-q", "--no-checkout", str(src if src.exists() else cfg.ENGINE_REPO), str(e)], capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError(f"engine clone: {r.stderr[-800:]}")
        if src.exists():
            gitx.git(e, "fetch", "-q", str(src), "+refs/*:refs/bundle/*", check=False)
            gitx.git(e, "remote", "set-url", "origin", cfg.ENGINE_REPO)
        gitx.git(e, "remote", "add", "upstream", cfg.UPSTREAM_REPO, check=False)
        gitx.git(e, "config", "core.autocrlf", "false")
        gitx.git(e, "checkout", "-q", "-B", TRUNK, cfg.ENGINE_COMMIT)
        if cfg.UPSTREAM_COMMIT:
            gitx.git(e, "branch", "-f", "upstream-pin", cfg.UPSTREAM_COMMIT, check=False)
        for ref in gitx.git(e, "for-each-ref", "--format=%(refname)", "refs/bundle/heads/seed", check=False).split():
            gitx.git(e, "branch", "-f", ref.replace("refs/bundle/heads/", ""), ref, check=False)
        (e / "hg9").mkdir(exist_ok=True)
        shutil.copy(cfg.root / "workflow" / "launch.json", e / CONFIG)
        shutil.copy(cfg.root / "roles" / "engine-AGENTS.md", e / "AGENTS.md")
        ex = e / ".git" / "info" / "exclude"
        ex.write_text(ex.read_text() + "\n/build/\n/build-*/\n*.kldbase\n/kcheck/\n" if ex.exists() else "/build/\n")
        gitx.commit_all(e, "hg9: launch configuration and agent guide", ["hg9", "AGENTS.md"])
    # settings merge by name, in every worktree: tickets that each add one do not conflict
    (e / ".git" / "info").mkdir(exist_ok=True)
    (e / ".git" / "info" / "attributes").write_text(f"{CONFIG} merge=hg9config\n")
    gitx.git(e, "config", "merge.hg9config.name", "hg9/config.json by setting")
    gitx.git(e, "config", "merge.hg9config.driver", f'"{sys.executable}" "{cfg.root}/forge/mergeconf.py" %O %A %B')
    return e


def fetch_remotes(cfg) -> str:
    """Newer commits of the fork and of upstream, for the scouts; trunk stays on the pinned commit."""
    out = []
    for r in ("origin", "upstream"):
        p = subprocess.run(["git", "-C", str(cfg.engine), "fetch", "-q", "--no-tags", r], capture_output=True, text=True, timeout=900, stdin=subprocess.DEVNULL,
                           env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
        out.append(f"{r}: {'ok' if p.returncode == 0 else 'not reachable (' + ' '.join(p.stderr.split())[:120] + ')'}")
    return "; ".join(out)


def trunk_head(cfg) -> str:
    return gitx.head(cfg.engine, TRUNK)


def worktree(cfg, name: str, branch: str, base: str = TRUNK) -> Path:
    p = cfg.worktrees / name
    gitx.worktree_add(cfg.engine, p, branch, base)
    return p


def load_config(tree: Path) -> dict:
    d = read_json(tree / CONFIG, {}) or {}
    d.setdefault("env", {})
    d.setdefault("args", [])
    return d


def config_errors(d: dict) -> list[str]:
    """What a launch configuration may hold. Anything that could reach outside the container is refused."""
    errs = []
    if not isinstance(d.get("env"), dict) or not all(isinstance(k, str) and isinstance(v, (str, int)) for k, v in d.get("env", {}).items()):
        errs.append("env must be an object of strings")
    else:
        for k in d["env"]:
            if not re.match(r"^(G9|HSA|ROC|ROCR|GPU|HIP|AMD|OMP|ROCBLAS|TENSILE|GOMP|MALLOC)_[A-Z0-9_]+$", k):
                errs.append(f"env {k} is not an engine, ROCm, OpenMP or malloc variable")
    if not isinstance(d.get("args", []), list) or not all(isinstance(a, str) for a in d.get("args", [])):
        errs.append("args must be a list of strings")
    elif any(a in ("--host", "--port", "--api-key", "--api-key-file", "--alias") for a in d.get("args", [])):
        errs.append("args may not set host, port, key or alias")
    for k in d:
        if k not in ("env", "args", "ctx", "model", "mtp", "cpus", "host", "note"):
            errs.append(f"unknown key {k}")
    for k, v in (d.get("host") or {}).items():
        if k not in HOST_KEYS:
            errs.append(f"host.{k} is not a host setting the root helper knows")
    return errs


def build_script(cfg, jobs: int, targets: str = TARGETS) -> str:
    return (
        'set -e; R=${ROCM_PATH:-/opt/rocm}; L=; if command -v ccache >/dev/null; then L="-DCMAKE_CXX_COMPILER_LAUNCHER=ccache -DCMAKE_HIP_COMPILER_LAUNCHER=ccache '
        '-DCMAKE_C_COMPILER_LAUNCHER=ccache"; fi; '
        'if [ ! -f build/build.ninja ]; then cmake -S . -B build -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_COMPILER=$R/llvm/bin/clang -DCMAKE_CXX_COMPILER=$R/llvm/bin/clang++ '
        '-DCMAKE_HIP_COMPILER=$R/llvm/bin/clang++ -DCMAKE_PREFIX_PATH=$R -DGPU_TARGETS=gfx900 $L > build-cmake.log 2>&1 || { tail -60 build-cmake.log; exit 1; }; fi; '
        f"cmake --build build -j {jobs} --target {targets}")


@contextlib.contextmanager
def build_slot(cfg):
    """One of BUILD_JOBS places, shared by the controller and every agent's `hg9 build`: each build runs 8 compilers of up to 4 GB."""
    d, wait, fd = cfg.run / "build.slots", util.Waiting(), None
    d.mkdir(parents=True, exist_ok=True)
    while fd is None:
        for i in range(max(1, int(cfg.BUILD_JOBS))):
            f = os.open(d / str(i), os.O_CREAT | os.O_RDWR, 0o644)
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                fd = f
                break
            except OSError:
                os.close(f)
        else:
            wait.tick()
            util.sleep(0.2 if cfg.sim else 1)
    try:
        yield
    finally:
        os.close(fd)


def build(cfg, gpu, tree: Path, label: str, log_path: Path | None = None, timeout: float = 4 * 3600) -> tuple[bool, str]:
    """Builds the tree in place (tree/build/bin). ccache is shared by every worktree. The first build takes about an hour: mv.hip is one
    large file on one core."""
    lp = log_path or cfg.logs / "build" / f"{label}.log"
    (cfg.run / "ccache").mkdir(parents=True, exist_ok=True)
    env = {"CCACHE_BASEDIR": str(tree), "CCACHE_NOHASHDIR": "1", "CCACHE_COMPILERCHECK": "content", "CCACHE_MAXSIZE": "30G",
           "CCACHE_SLOPPINESS": "time_macros,include_file_mtime,include_file_ctime"}
    with build_slot(cfg):
        r = gpu.run(build_script(cfg, 8), f"build-{label}", timeout, env=env, log_path=lp, workdir=tree, gpu=False, tick=util.Waiting().tick)
    ok = r.ok and all((tree / "build" / "bin" / b).exists() for b in BINS)
    return ok, errors_of(r.out) if not ok else ""


def errors_of(out: str, n: int = 60) -> str:
    """The compiler's errors, or the end of the log when there are none to find."""
    lines = out.splitlines()
    hit = [i for i, l in enumerate(lines) if re.search(r"\berror:|fatal error|undefined reference|FAILED:|ld\.lld: error|CMake Error", l)]
    if not hit:
        return "\n".join(lines[-n:])
    keep: list[int] = []
    for i in hit[:14]:
        keep += range(max(0, i - 1), min(len(lines), i + 6))
    return "\n".join(lines[i] for i in sorted(set(keep)))[:12000]


class Arm:
    """What a benchmark runs: binaries plus a launch configuration."""

    def __init__(self, name: str, bin: Path, config: dict, commit: str = ""):
        self.name, self.bin, self.config, self.commit = name, Path(bin), config, commit


def store_build(cfg, tree: Path, commit: str) -> Path:
    """Keeps the binaries of a committed state under run/builds/<commit>/bin."""
    d = cfg.builds / commit[:12] / "bin"
    if not all((d / b).exists() for b in BINS):
        d.mkdir(parents=True, exist_ok=True)
        for b in BINS:
            shutil.copy2(tree / "build" / "bin" / b, d / b)
    return d


def config_at(cfg, commit: str) -> dict:
    """The launch configuration of a committed state."""
    d = json.loads(gitx.git(cfg.engine, "show", f"{commit}:{CONFIG}"))
    d.setdefault("env", {})
    d.setdefault("args", [])
    return d


def only_config_changed(cfg, commit: str, base: str) -> bool:
    files = gitx.git(cfg.engine, "diff", "--name-only", base, commit).split()
    return all(f == CONFIG or f.startswith("docs/") or f.endswith(".md") for f in files)


def trunk_arm(cfg, gpu) -> Arm:
    """Trunk's binaries and configuration; builds them when they are not stored yet."""
    with _trunk_lock:
        h = trunk_head(cfg)
        d = cfg.builds / h[:12] / "bin"
        conf = config_at(cfg, h)
        if not all((d / b).exists() for b in BINS):
            t = worktree(cfg, "_trunk", "hg9/_trunk-build", h)
            ok, err = build(cfg, gpu, t, f"trunk-{h[:8]}")
            if not ok:
                raise RuntimeError(f"trunk {h[:12]} does not build:\n{err}")
            store_build(cfg, t, h)
        return Arm("trunk", d, conf, h)


def revoke(cfg, old: str, good: str) -> None:
    """Remembers that trunk went back from old to good: branches cut in between still carry what was removed."""
    p = cfg.run / "state" / "revoked.json"
    write_json(p, (read_json(p, []) or []) + [[old, good]])


def carries_revoked(cfg, branch: str) -> str:
    """The newest removed trunk commit inside a branch, or "". Merged the normal way, the branch would bring the removed change back."""
    for old, good in reversed(read_json(cfg.run / "state" / "revoked.json", []) or []):
        mb = gitx.git(cfg.engine, "merge-base", branch, old, check=False)
        if mb and gitx.rc(cfg.engine, "merge-base", "--is-ancestor", mb, good):
            return mb
    return ""


def three_way(cfg, tree: Path, base: str, theirs: str, msg: str) -> tuple[bool, str]:
    """The change from base to theirs, on top of the tree's HEAD and without the history of theirs."""
    conf = [json.loads(gitx.git(tree, "show", f"{x}:{CONFIG}", check=False) or "{}") for x in (base, "HEAD", theirs)]
    ok, detail = gitx.merge_from(tree, base, theirs, msg)
    if not ok and detail != CONFIG:
        return False, detail
    write_config(tree, mergeconf.merge(*conf, True))
    gitx.commit_all(tree, msg)
    return True, ""


def by_hand(base: str, theirs: str, files: str) -> str:
    return (f"Trunk went back to an earlier state, because an accepted change lost accuracy, and your branch was cut from what is gone. Your own work is `git diff {base[:12]} {theirs[:12]}`. "
            f"It does not apply cleanly to today's trunk in: {files}\n\nIn your worktree: `git reset --hard {TRUNK}`, `git diff {base[:12]} {theirs[:12]} | git apply --3way`, resolve, build, test, commit. "
            "Do not merge your old commits.")


def replay(cfg, tid: str, merged: str, good: str) -> str:
    """After a rollback: an accepted ticket's own change, taken from its merge commit, becomes its branch again, on the restored trunk.
    Returns "" or what its author has to do."""
    w = worktree(cfg, f"{tid}-merge", f"t/{tid}", good)
    own = gitx.git(cfg.engine, "rev-parse", f"{merged}^1")
    ok, detail = three_way(cfg, w, own, merged, f"{tid}: again on {good[:12]}")
    if not ok:
        gitx.git(w, "reset", "-q", "--hard", good)
    drop_worktree(cfg, f"{tid}-merge")
    return "" if ok else by_hand(own, merged, detail)


def candidate(cfg, gpu, tid: str, branch: str) -> tuple[Arm | None, str, str]:
    """Merges trunk + branch in a fresh worktree and builds it. Returns (arm, kind of failure, detail)."""
    h = trunk_head(cfg)
    t = worktree(cfg, f"{tid}-merge", f"hg9/merge/{tid}", h)
    gone = carries_revoked(cfg, branch)
    if gone:
        ok, detail = three_way(cfg, t, gone, branch, f"{tid}: {branch} without the removed changes")
        if not ok:
            return None, "revoked", by_hand(gone, gitx.head(cfg.engine, branch), detail)
    else:
        ok, detail = gitx.try_merge(t, branch, f"{tid}: merge {branch}", prefer="theirs")
        if not ok:
            return None, "conflict", detail
    c = gitx.head(t)
    if c == h or gitx.rc(t, "diff", "--quiet", h, c) == 0:
        return None, "empty", "trunk already holds everything in this branch"
    conf = load_config(t)
    errs = config_errors(conf)
    if errs:
        return None, "config", "; ".join(errs)
    if only_config_changed(cfg, c, h):
        return Arm(tid, trunk_arm(cfg, gpu).bin, conf, c), "", ""
    ok, err = build(cfg, gpu, t, f"{tid}-merge")
    if not ok:
        return None, "build", err
    return Arm(tid, store_build(cfg, t, c), conf, c), "", ""


def advance_trunk(cfg, commit: str, tag: str, msg: str) -> None:
    with _trunk_lock:
        gitx.git(cfg.engine, "checkout", "-q", "-f", TRUNK)
        gitx.git(cfg.engine, "merge", "-q", "--ff-only", commit)
        gitx.tag(cfg.engine, tag, commit, msg)


def clean(cfg, keep: set[str]) -> None:
    """Drops stored builds and finished worktrees nobody needs (a build tree is about 1 GB)."""
    for d in cfg.builds.glob("*"):
        if d.name not in {k[:12] for k in keep}:
            shutil.rmtree(d, ignore_errors=True)


def drop_worktree(cfg, name: str) -> None:
    gitx.worktree_remove(cfg.engine, cfg.worktrees / name)


def write_config(tree: Path, conf: dict) -> None:
    write_json(tree / CONFIG, conf)


def patch_config(tree: Path, patch: dict) -> dict:
    """Applies {"env": {...}, "args": [...], ...}; a null value removes a key."""
    d = load_config(tree)
    for k, v in patch.items():
        if k in ("env", "host"):
            cur = d.setdefault(k, {})
            for a, b in v.items():
                if b is None:
                    cur.pop(a, None)
                else:
                    cur[a] = str(b)
        elif v is None:
            d.pop(k, None)
        else:
            d[k] = v
    write_config(tree, d)
    return d

