"""Small helpers: subprocesses with hard timeouts, atomic files, logging."""
from __future__ import annotations

import datetime as dt
import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

STOP = threading.Event()          # set on SIGTERM / `hg9 stop`: every wait in the controller watches it
_log_lock = threading.Lock()
_log_file = None


class Stopped(Exception):
    """The campaign was asked to stop."""


def now() -> float:
    return time.time()


def iso(t: float | None = None) -> str:
    return dt.datetime.fromtimestamp(now() if t is None else t).astimezone().isoformat(timespec="seconds")


def set_log_file(path: Path) -> None:
    global _log_file
    path.parent.mkdir(parents=True, exist_ok=True)
    _log_file = open(path, "a", buffering=1, encoding="utf-8")


def log(msg: str) -> None:
    line = f"{iso()} {msg}"
    with _log_lock:
        print(line, flush=True)
        if _log_file:
            _log_file.write(line + "\n")


def atomic_write(path: Path, text: str, mode: int | None = None) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        if mode is not None:
            os.fchmod(f.fileno(), mode)
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def write_json(path: Path, obj) -> None:
    atomic_write(Path(path), json.dumps(obj, indent=1, ensure_ascii=False, sort_keys=False) + "\n")


def read_json(path: Path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def tail(path: Path, n: int = 60, max_bytes: int = 200_000) -> str:
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - max_bytes))
            data = f.read().decode("utf-8", "replace")
    except OSError:
        return ""
    return "\n".join(data.splitlines()[-n:])


def sleep(seconds: float) -> None:
    """Sleep that ends at once (with Stopped) when the campaign is told to stop."""
    if STOP.wait(seconds):
        raise Stopped()


class Waiting:
    """Queueing for the GPUs or a build slot, and compiling. An agent's command says so in its agent directory (wait-PID): its runner
    takes that time neither for idleness nor, up to a limit, for the agent's own."""

    def __init__(self):
        d = os.environ.get("HG9_AGENT_DIR")
        self.f = Path(d) / f"wait-{os.getpid()}-{threading.get_ident()}" if d and Path(d).is_dir() else None
        self.before = float(self._read() or 0)
        self.t0, self.last = now(), 0.0

    def _read(self) -> str:
        try:
            return self.f.read_text() if self.f else ""
        except OSError:
            return ""

    def tick(self) -> None:
        if self.f and now() - self.last > 4:
            self.last = now()
            self.f.write_text(f"{self.before + now() - self.t0:.0f}")


def waited(agent_dir: Path) -> tuple[float, float]:
    """(seconds an agent's commands spent queueing, when one of them last said so)."""
    s = at = 0.0
    for f in Path(agent_dir).glob("wait-*"):
        try:
            s += float(f.read_text() or 0)
            at = max(at, f.stat().st_mtime)
        except (OSError, ValueError):
            continue
    return s, at


class Result:
    def __init__(self, rc: int, out: str, seconds: float, timed_out: bool = False, log_path: Path | None = None):
        self.rc, self.out, self.seconds, self.timed_out, self.log_path = rc, out, seconds, timed_out, log_path

    @property
    def ok(self) -> bool:
        return self.rc == 0 and not self.timed_out

    def __repr__(self) -> str:
        return f"Result(rc={self.rc}, timed_out={self.timed_out}, {self.seconds:.1f}s)"


def kill_group(p: subprocess.Popen, grace: float = 8.0) -> None:
    for sig, wait in ((signal.SIGTERM, grace), (signal.SIGKILL, 5.0)):
        try:
            os.killpg(p.pid, sig)
        except (ProcessLookupError, PermissionError):
            pass
        try:
            p.wait(wait)
            break
        except subprocess.TimeoutExpired:
            continue
    try:                              # a leader that is gone can leave children in its group
        os.killpg(p.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def sh(cmd, timeout: float = 600, cwd=None, env=None, log_path: Path | None = None, stdin: str | None = None,
       on_timeout=None, abort: threading.Event | None = None, quiet: bool = True, merge: bool = True, tick=None) -> Result:
    """Run a command in its own process group. Output goes to log_path (or memory). Never raises on failure:
    a timeout, an abort event or STOP kills the whole group."""
    t0 = now()
    shell = isinstance(cmd, str)
    if not quiet:
        log("$ " + (cmd if shell else " ".join(map(str, cmd))))
    own = None
    if log_path is None:
        import tempfile
        own = tempfile.NamedTemporaryFile(prefix="hg9-", suffix=".log", delete=False)
        path = Path(own.name)
        fh = own
    else:
        path = Path(log_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        fh = open(path, "ab")
        fh.write(("$ " + (cmd if shell else " ".join(map(str, cmd))) + "\n").encode())
        fh.flush()
    start = fh.tell()
    full_env = dict(os.environ)
    if env:
        full_env.update({k: str(v) for k, v in env.items()})
    timed_out = False
    try:
        try:
            p = subprocess.Popen(cmd if shell else [str(c) for c in cmd], shell=shell, cwd=cwd, env=full_env,
                                 executable="/bin/bash" if shell else None, stdout=fh,
                                 stderr=subprocess.STDOUT if merge else subprocess.DEVNULL,
                                 stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL, start_new_session=True)
        except OSError as e:
            return Result(127, f"{e}", now() - t0, False, path)
        if stdin is not None:
            def feed():
                try:
                    p.stdin.write(stdin.encode())
                    p.stdin.close()
                except OSError:
                    pass
            threading.Thread(target=feed, daemon=True).start()
        while True:
            try:
                rc = p.wait(0.25)
                break
            except subprocess.TimeoutExpired:
                if tick:
                    tick()
                over = now() - t0 > timeout
                if over or STOP.is_set() or (abort is not None and abort.is_set()):
                    timed_out = over
                    if on_timeout:
                        try:
                            on_timeout()
                        except Exception as e:        # cleanup must not hide the timeout
                            log(f"on_timeout: {e}")
                    kill_group(p)
                    rc = p.returncode if p.returncode is not None else -9
                    if rc == 0:
                        rc = -15
                    break
    finally:
        fh.flush()
        fh.close()
    with open(path, "rb") as f:
        f.seek(start)
        out = f.read()
    if len(out) > 4_000_000:
        out = out[:1_000_000] + b"\n...\n" + out[-3_000_000:]
    if own is not None:
        os.unlink(path)
        path = None
    if STOP.is_set():
        raise Stopped()
    return Result(rc, out.decode("utf-8", "replace"), now() - t0, timed_out, path)


def cpuset(s: str) -> set[int]:
    """"0-2,8" -> {0, 1, 2, 8}"""
    out: set[int] = set()
    for part in s.split(","):
        a, _, b = part.strip().partition("-")
        if a.isdigit():
            out |= set(range(int(a), int(b or a) + 1))
    return out


def human_bytes(n: float) -> str:
    for u in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1000 or u == "TB":
            return f"{n:.1f} {u}" if u != "B" else f"{int(n)} B"
        n /= 1000
    return f"{n}"


def die(msg: str, code: int = 1) -> None:
    print(f"hg9: {msg}", file=sys.stderr, flush=True)
    sys.exit(code)
