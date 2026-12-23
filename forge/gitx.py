"""Git plumbing. Two repositories: the campaign (docs, research, reviews, results) and the engine (code)."""
from __future__ import annotations

import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

_lock = threading.RLock()
IDENT = ["-c", "user.name=cydonia forge", "-c", "user.email=forge@cydonia.local", "-c", "commit.gpgsign=false",
         "-c", "core.hooksPath=/dev/null", "-c", "gc.auto=0"]


class GitError(RuntimeError):
    pass


def git(repo: Path, *args: str, check: bool = True, timeout: float = 900) -> str:
    p = subprocess.run(["git", "-C", str(repo), *IDENT, *args], capture_output=True, text=True, errors="replace",
                       timeout=timeout, stdin=subprocess.DEVNULL)
    if check and p.returncode:
        raise GitError(f"git {' '.join(args)[:200]} in {repo}: {(p.stderr or p.stdout).strip()[:1500]}")
    return p.stdout.strip() if not p.returncode else ""


def rc(repo: Path, *args: str) -> int:
    return subprocess.run(["git", "-C", str(repo), *IDENT, *args], capture_output=True, stdin=subprocess.DEVNULL).returncode


def head(repo: Path, ref: str = "HEAD") -> str:
    return git(repo, "rev-parse", "--verify", f"{ref}^{{commit}}")


def commit_all(repo: Path, msg: str, paths: list[str] | None = None) -> str | None:
    """Commits the given paths (default: everything). Returns the new commit, None when nothing changed."""
    with _lock:
        git(repo, "add", "-A", "--", *(paths or ["."]))
        if rc(repo, "diff", "--cached", "--quiet") == 0:
            return None
        git(repo, "commit", "-q", "-m", msg)
        return head(repo)


def tag(repo: Path, name: str, ref: str, msg: str) -> None:
    git(repo, "tag", "-f", "-a", name, ref, "-m", msg)


def worktree_add(repo: Path, path: Path, branch: str, base: str) -> None:
    with _lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        worktree_remove(repo, path)
        git(repo, "worktree", "add", "-f", "-q", "-B", branch, str(path), base)


def worktree_remove(repo: Path, path: Path) -> None:
    """Also when an interrupted `worktree add` left its entry locked ("initializing"), which neither remove nor prune touches."""
    with _lock:
        git(repo, "worktree", "unlock", str(path), check=False)
        git(repo, "worktree", "remove", "--force", "--force", str(path), check=False)
        shutil.rmtree(path, ignore_errors=True)
        git(repo, "worktree", "prune", check=False)


def merge_from(repo: Path, base: str, branch: str, msg: str) -> tuple[bool, str]:
    """Three-way merge of branch into HEAD with a given base, recorded as an ordinary commit on HEAD: the branch's history stays out."""
    with _lock:
        git(repo, "read-tree", "-m", "--aggressive", "-u", base, "HEAD", branch)
        ok = rc(repo, "merge-index", "-o", "git-merge-one-file", "-a") == 0
        files = git(repo, "diff", "--name-only", "--diff-filter=U", check=False)
        if not ok or files:
            return False, files or "merge-index failed"
        if rc(repo, "diff", "--cached", "--quiet"):
            git(repo, "commit", "-q", "-m", msg)
        return True, ""


def unlock(repo: Path) -> None:
    """Removes the lock files of git commands that a crash or a power cut ended. Only at a start, when no git runs here."""
    d = Path(repo) / ".git"
    for p in [*d.glob("*.lock"), *d.glob("refs/**/*.lock"), *d.glob("worktrees/*/*.lock")]:
        try:
            if time.time() - p.stat().st_mtime > 5:
                p.unlink()
        except OSError:
            pass


def dirty(repo: Path) -> bool:
    return bool(git(repo, "status", "--porcelain", "--untracked-files=no"))


def try_merge(repo: Path, branch: str, msg: str, prefer: str = "ours") -> tuple[bool, str]:
    """Merges branch into the checked-out branch. On conflict the tree is left conflicted for a resolver. `prefer` settles a
    setting of hg9/config.json that both sides changed (forge/mergeconf.py)."""
    with _lock:
        p = subprocess.run(["git", "-C", str(repo), *IDENT, "merge", "--no-ff", "-m", msg, branch],
                           capture_output=True, text=True, stdin=subprocess.DEVNULL, env={**os.environ, "HG9_MERGE_PREFER": prefer})
        if p.returncode == 0:
            return True, ""
        files = git(repo, "diff", "--name-only", "--diff-filter=U", check=False)
        return False, files or (p.stdout + p.stderr).strip()[-1500:]
