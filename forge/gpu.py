"""The two MI25s: discovery from sysfs, one exclusive lease, container runs, thermal watchdog, fault recovery."""
from __future__ import annotations

import fcntl
import glob
import json
import os
import re
import shutil
import signal
import subprocess
import threading
import time
from pathlib import Path

from . import util
from .util import STOP, Stopped, log, now, read_json, sh, write_json

SYS = Path(os.environ.get("HG9_SYSFS", "/sys"))
ROOTCTL = "/usr/local/sbin/hg9-root"
HALT = Path(os.environ.get("HG9_HALT", "/var/lib/study/HALT"))      # the latch of the owner's mi25-watchdog (study kit): only the owner clears it


def _read(p, default=""):
    try:
        return Path(p).read_text().strip()
    except OSError:
        return default


def rootctl(*args: str, timeout: float = 60):
    """The only way to root after kickoff: a root-owned helper with a fixed verb list (systemd/hg9-root)."""
    return sh(["sudo", "-n", ROOTCTL, *map(str, args)], timeout=timeout)


class Card:
    def __init__(self, index: int, bdf: str, props: dict):
        self.index, self.bdf = index, bdf
        self.simd = int(props.get("simd_count", 0))
        self.render_minor = props.get("drm_render_minor")
        self.dev = SYS / "bus/pci/devices" / bdf
        hw = sorted(glob.glob(str(self.dev / "hwmon/hwmon*")))
        self.hwmon = Path(hw[0]) if hw else None
        self.numa = int(_read(self.dev / "numa_node", "-1") or -1)
        self.vram = int(_read(self.dev / "mem_info_vram_total", "0") or 0)
        self.vis_vram = int(_read(self.dev / "mem_info_vis_vram_total", "0") or 0)
        self.vbios = _read(self.dev / "vbios_version")
        self.width, self.speed = self._path_link()

    def _path_link(self):
        """The narrowest and slowest hop between the card and the root port. The endpoint alone lies: both report x16."""
        w, s = [], []
        p = self.dev.resolve()
        while p != p.parent and re.match(r"^[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]$", p.name):
            cw, cs = _read(p / "current_link_width"), _read(p / "current_link_speed")
            if cw.isdigit() and int(cw) > 0:
                w.append(int(cw))
            m = re.match(r"([\d.]+)", cs)
            if m:
                s.append(float(m.group(1)))
            p = p.parent
        return (min(w) if w else 0), (min(s) if s else 0.0)

    def sensors(self) -> dict:
        out = {}
        if not self.hwmon:
            return out
        for i in (1, 2, 3):
            v = _read(self.hwmon / f"temp{i}_input")
            if v.lstrip("-").isdigit():
                lab = _read(self.hwmon / f"temp{i}_label") or {1: "edge", 2: "junction", 3: "mem"}[i]
                out[lab] = int(v) / 1000
        for f in ("power1_average", "power1_input"):
            v = _read(self.hwmon / f)
            if v.isdigit():
                out["watts"] = int(v) / 1e6
                break
        return out

    def cap(self) -> tuple[int, int]:
        """(current cap, cap the card allows), watts; 0 when unreadable."""
        g = lambda f: int(_read(self.hwmon / f, "0") or 0) // 1_000_000 if self.hwmon else 0
        return g("power1_cap"), g("power1_cap_max")

    def as_dict(self) -> dict:
        c, m = self.cap()
        return {"hip_index": self.index, "bdf": self.bdf, "cus": self.simd // 4, "numa": self.numa, "vram_gib": round(self.vram / 2**30, 3),
                "visible_vram_gib": round(self.vis_vram / 2**30, 3), "path_width": self.width, "path_gts": self.speed, "vbios": self.vbios,
                "power_cap_w": c, "power_cap_max_w": m}


def discover() -> list[Card]:
    """gfx900 cards in KFD order, which is HIP's device order."""
    cards, idx = [], 0
    nodes = sorted(glob.glob(str(SYS / "class/kfd/kfd/topology/nodes/*")), key=lambda p: int(p.rsplit("/", 1)[1]))
    for n in nodes:
        props = dict(l.split(None, 1) for l in _read(Path(n) / "properties").splitlines() if " " in l)
        if int(props.get("simd_count", 0) or 0) == 0:
            continue
        if props.get("gfx_target_version", "").strip() == "90000":
            loc, dom = int(props.get("location_id", 0)), int(props.get("domain", 0) or 0)
            bdf = f"{dom:04x}:{loc >> 8 & 0xff:02x}:{loc >> 3 & 0x1f:02x}.{loc & 7}"
            cards.append(Card(idx, bdf, {k: v.strip() for k, v in props.items()}))
        idx += 1
    return cards


def cpulist(node: int) -> str:
    return _read(SYS / f"devices/system/node/node{node}/cpulist")


class Gpu:
    def __init__(self, cfg, state=None):
        self.cfg, self.state = cfg, state
        self.lock_path = cfg.run / "gpu.lock"
        self.lease_path = cfg.run / "gpu.lease.json"
        self.want = cfg.run / "gpu.want"
        self.hold = cfg.run / "HOLD"
        self.pause = cfg.run / "PAUSE"
        self.queue = cfg.run / "gpu.queue"
        self.cap_file = cfg.run / "cap_w"          # the cap in force: POWER_CAP_W, less 10 W for every thermal trip
        self.cards = discover()
        self.abort = threading.Event()      # set by the watchdog: running GPU work is killed
        self.trip_reason = ""
        self.maxima: dict[str, float] = {}
        # mi25-watchdog trips at the same temperatures and then latches HALT: act 3 degrees before it
        self.margin = 3 if sh(["systemctl", "is-active", "mi25-watchdog"], timeout=10).out.strip() == "active" else 0
        node = self.cards[0].numa if self.cards else -1
        both = {c.numa for c in self.cards}
        online = _read(SYS / "devices/system/cpu/online")
        local = cpulist(node) if node >= 0 and len(both) == 1 else online
        other = next((cpulist(n) for n in range(8) if n != node and cpulist(n)), "") if node >= 0 and len(both) == 1 else ""
        self.bench_cpus = cfg.BENCH_CPUS if cfg.BENCH_CPUS != "auto" else local
        self.build_cpus = cfg.BUILD_CPUS if cfg.BUILD_CPUS != "auto" else (other or online)

    # ---- who uses the cards ------------------------------------------------------------------------------------------
    @staticmethod
    def holders() -> list[int]:
        return [int(Path(p).name) for p in glob.glob(str(SYS / "class/kfd/kfd/proc/*")) if Path(p).name.isdigit()]

    def clear(self, why: str) -> list[dict]:
        """Stops whatever holds the GPUs (an old LLM server, a stale container) by the right means, and records it."""
        done = []
        for pid in self.holders():
            cg = _read(f"/proc/{pid}/cgroup")
            cmd = _read(f"/proc/{pid}/cmdline").replace("\0", " ").strip()[:300]
            m = re.search(r"(?:docker[-/])([0-9a-f]{64})", cg)
            rec = {"pid": pid, "cmd": cmd, "why": why, "t": util.iso()}
            if m:
                cid = m.group(1)
                q = sh(["docker", "inspect", "-f", "{{.Name}}|{{.HostConfig.RestartPolicy.Name}}|{{index .Config.Labels \"hg9\"}}", cid], timeout=30)
                name, policy, ours = (q.out.strip().split("|") + ["", "", ""])[:3]
                if ours == "1":
                    sh(["docker", "kill", cid], timeout=60)
                    continue
                rec.update(kind="container", name=name.lstrip("/"), restart=policy, id=cid)
                sh(["docker", "stop", "-t", "20", cid], timeout=90)
            else:
                u = re.findall(r"/([^/\n]+\.service)", cg)
                unit = u[-1] if u and not u[-1].startswith(("user@", "hg9-")) else None
                if unit and "/user@" in cg:
                    rec.update(kind="user-unit", name=unit)
                    sh(["systemctl", "--user", "stop", unit], timeout=90)
                elif unit:
                    rec.update(kind="unit", name=unit)
                    rootctl("stop-unit", unit, str(pid), timeout=120)
                else:
                    rec.update(kind="process")
                    try:
                        os.kill(pid, signal.SIGTERM)
                        time.sleep(5)
                        os.kill(pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    except PermissionError:
                        rootctl("kill-kfd", str(pid))
            done.append(rec)
            log(f"GPU cleared: stopped {rec.get('kind')} {rec.get('name', '')} pid {pid}: {cmd[:120]}")
        if done:
            p = self.cfg.run / "stopped.json"
            write_json(p, (read_json(p, []) or []) + done)
        t0 = now()
        while self.holders() and now() - t0 < 60:
            time.sleep(1)
        return done

    # ---- the lease ---------------------------------------------------------------------------------------------------
    def lease(self, label: str, max_s: float, gate: bool = False, wait_s: float = 6 * 3600):
        return Lease(self, label, max_s, gate, wait_s)

    def waiters(self) -> list[Path]:
        """Agents' commands that queue for the cards, oldest first. Places of dead processes are removed."""
        out = []
        for p in sorted(self.queue.glob("*-*-*")) if self.queue.exists() else []:
            try:
                os.kill(int(p.name.split("-")[1]), 0)
                out.append(p)
            except PermissionError:
                out.append(p)
            except (OSError, ValueError):
                p.unlink(missing_ok=True)
        return out

    # ---- containers --------------------------------------------------------------------------------------------------
    def mounts(self) -> list[str]:
        m = self.cfg.run / "models.json"
        dirs = {str(self.cfg.run)}
        for f in (read_json(m, {}) or {}).get("files", {}).values():
            dirs.add(str(Path(f["path"]).resolve().parent))
        out = ["-v", f"{self.cfg.root}:{self.cfg.root}:ro", "-v", f"{self.cfg.run}:{self.cfg.run}"]
        for d in sorted(dirs - {str(self.cfg.run)}):
            if not d.startswith(str(self.cfg.run) + "/"):
                out += ["-v", f"{d}:{d}:ro"]
        return out

    def command(self, script: str, name: str, env: dict | None = None, cpus: str | None = None, workdir: Path | None = None, gpu: bool = True,
                image: str | None = None) -> list[str]:
        """The argv that runs a bash script in the ROCm container (or natively with RUNTIME=native)."""
        c = self.cfg
        env = {k: str(v) for k, v in (env or {}).items()}
        if runtime(c) == "native":
            rocm = native_rocm(c)
            pre = {"ROCM_PATH": rocm, "HIP_PATH": rocm, "CMAKE_PREFIX_PATH": rocm, "LD_LIBRARY_PATH": f"{rocm}/lib:{rocm}/lib64:{rocm}/llvm/lib",
                   "CCACHE_DIR": str(c.run / "ccache"), **env}
            argv = ["env", "-u", "HIP_VISIBLE_DEVICES"] + [f"{k}={v}" for k, v in pre.items()] + [f"PATH={rocm}/bin:{rocm}/llvm/bin:{os.environ.get('PATH', '')}"]
            if cpus:
                argv = ["taskset", "-c", cpus] + argv
            return argv + ["bash", "-c", f"cd {str(workdir or c.run)!r} && {script}"]
        a = ["docker", "run", "--rm", "--init", "--name", name, "--label", "hg9=1", "--label", f"hg9gpu={int(gpu)}", "--network", "host",
             "--ipc", "host", "--ulimit", "memlock=-1", "--ulimit", "core=0", "--security-opt", "seccomp=unconfined", "--user", f"{os.getuid()}:{os.getgid()}",
             "-e", "HOME=/tmp", "-e", f"CCACHE_DIR={c.run}/ccache"]
        if gpu:
            a += ["--device", "/dev/kfd", "--device", "/dev/dri"]
            import grp
            for g in ("video", "render"):
                try:
                    a += ["--group-add", str(grp.getgrnam(g).gr_gid)]
                except KeyError:
                    pass
        if cpus:
            a += ["--cpuset-cpus", cpus]
        for k, v in env.items():
            a += ["-e", f"{k}={v}"]
        return a + self.mounts() + ["-w", str(workdir or c.run), image or (c.RUN_IMAGE if gpu else c.BUILD_IMAGE), "bash", "-c", "export PATH=$PATH:/opt/rocm/bin; " + script]

    def run(self, script: str, label: str, timeout: float, env: dict | None = None, log_path: Path | None = None, workdir: Path | None = None,
            cpus: str | None = None, gpu: bool = True, image: str | None = None, tick=None) -> util.Result:
        """GPU runs must hold the lease (bench.py and `hg9 gpu` do)."""
        name = "hg9-" + re.sub(r"[^A-Za-z0-9_.-]", "-", label)[:60] + f"-{os.getpid()}-{int(now() * 1000) % 10**8}"
        argv = self.command(script, name, env, cpus or (self.bench_cpus if gpu else self.build_cpus), workdir, gpu, image)

        def reap():
            if argv[0] == "docker":
                subprocess.run(["docker", "kill", name], capture_output=True, timeout=60)
        r = sh(argv, timeout=timeout, log_path=log_path, on_timeout=reap, abort=self.abort if gpu else None, tick=tick)
        if gpu and self.abort.is_set():
            r.rc = r.rc or 1
        return r

    def spawn(self, script: str, label: str, env: dict | None, log_path: Path, workdir: Path | None = None, cpus: str | None = None):
        """A server in the background; returns (Popen, stop function)."""
        name = "hg9-" + re.sub(r"[^A-Za-z0-9_.-]", "-", label)[:60] + f"-{os.getpid()}-{int(now() * 1000) % 10**8}"
        argv = self.command(script, name, env, cpus or self.bench_cpus, workdir, True)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        fh = open(log_path, "ab")
        fh.write(("$ " + " ".join(argv) + "\n").encode())
        fh.flush()
        p = subprocess.Popen(argv, stdout=fh, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)

        def stop():
            if argv[0] == "docker":
                subprocess.run(["docker", "stop", "-t", "15", name], capture_output=True, timeout=90)
            util.kill_group(p, grace=20)
            fh.close()
        return p, stop

    def kill_ours(self) -> None:
        if not shutil.which("docker"):
            return                                      # a native-ROCm rig may have no Docker at all
        r = subprocess.run(["docker", "ps", "-q", "--filter", "label=hg9gpu=1"], capture_output=True, text=True)
        ids = r.stdout.split()
        if ids:
            subprocess.run(["docker", "kill", *ids], capture_output=True, timeout=90)

    @staticmethod
    def halted() -> str:
        """Why the owner's own watchdog has latched the GPUs, or ""."""
        return (_read(HALT)[:300] or "no reason given") if HALT.exists() else ""

    # ---- temperature -------------------------------------------------------------------------------------------------
    def temps(self) -> list[dict]:
        return [c.sensors() for c in self.cards]

    def over_limit(self) -> str:
        c = self.cfg
        lim = {"mem": c.TRIP_HBM_C, "edge": c.TRIP_EDGE_C, "junction": c.TRIP_JUNCTION_C}
        for card, s in zip(self.cards, self.temps()):
            for k, v in s.items():
                if k != "watts":
                    self.maxima[f"gpu{card.index}.{k}"] = max(v, self.maxima.get(f"gpu{card.index}.{k}", 0))
                if k in lim and v >= lim[k] - self.margin:
                    return f"GPU{card.index} {card.bdf} {k} {v:.0f} C >= {lim[k] - self.margin} C"
        return ""

    def wait_cool(self, limit: float | None = None, max_s: float = 240) -> None:
        limit = limit or self.cfg.COOL_HBM_C
        t0 = now()
        while now() - t0 < max_s:
            t = [s.get("mem", s.get("junction", 0)) for s in self.temps()]
            if not t or max(t) <= limit:
                return
            util.sleep(3)

    def cool_down(self, limit: float = 55, max_s: float = 1800) -> None:
        """After a trip: until both cards are well under the limit."""
        t0 = now()
        while not STOP.is_set() and now() - t0 < max_s:
            t = [s.get("mem", s.get("junction", 0)) for s in self.temps()]
            if not t or max(t) < limit:
                return
            time.sleep(1 if self.cfg.sim else 5)

    # ---- power -------------------------------------------------------------------------------------------------------
    def cap_target(self) -> int:
        v = _read(self.cap_file)
        return min(int(v), self.cfg.POWER_CAP_W) if v.isdigit() else self.cfg.POWER_CAP_W

    def lower_cap(self, by: int = 10) -> int:
        """After a thermal trip. Remembered over restarts and reboots, also by the finished server."""
        have = [x.cap()[0] for x in self.cards if x.cap()[0]]
        new = max(120, min([self.cap_target(), *have]) - by)
        self.cap_file.write_text(str(new))
        self.apply_caps()
        return new

    def awake(self) -> None:
        """Caps on, cards kept awake. Both are lost at a reboot, so every start of the campaign and of the server does this."""
        self.apply_caps()
        for c in self.cards:
            rootctl("runtime-pm", c.bdf, "on")

    def apply_caps(self) -> dict:
        """Lowers the cap to cap_target() where it is higher. Never raises one: the PSU is a CX750M and the caps are the owner's."""
        want = self.cap_target()
        out = {}
        for c in self.cards:
            cur, mx = c.cap()
            if cur and cur > want:
                r = rootctl("power-cap", c.bdf, str(want))
                cur2 = c.cap()[0]
                out[c.bdf] = {"was": cur, "now": cur2, "max": mx, "ok": r.ok}
                log(f"power cap {c.bdf}: {cur} -> {cur2} W")
            else:
                out[c.bdf] = {"was": cur, "now": cur, "max": mx, "ok": True}
        return out

    # ---- health ------------------------------------------------------------------------------------------------------
    def kernel_faults(self, since: float) -> str:
        pat = re.compile(r"amdgpu.*(ring .* timeout|GPU reset|reset\(|device lost|wedged|VM_L2_PROTECTION_FAULT|failed to (?:resume|suspend)|SMU.*(?:fail|timeout))", re.I)
        r = sh(["journalctl", "-k", "--no-pager", "-o", "short-unix", "--since", f"@{int(since)}"], timeout=30)
        lines = [l for l in r.out.splitlines() if pat.search(l)]
        if not r.ok:
            lines = [l for l in rootctl("kmsg").out.splitlines() if pat.search(l)]
        return "\n".join(lines[-8:])

    def healthy(self) -> tuple[bool, str]:
        if self.cfg.sim:
            return True, "sim"
        if len(discover()) < 2:
            return False, "fewer than two gfx900 nodes in the KFD topology"
        r = self.run("rocminfo 2>/dev/null | grep -c 'Name: *gfx900'", "health", 90)
        n = re.findall(r"^\s*(\d+)\s*$", r.out, re.M)
        if r.ok and n and int(n[-1]) >= 2:
            return True, "both cards answer"
        return False, f"rocminfo sees {n[-1] if n else 'nothing'} (rc {r.rc}{', timed out' if r.timed_out else ''})"


class Lease:
    """`with gpu.lease("name", 900):` one GPU job at a time, over all processes of the campaign. Gates go first; agents queue in the
    order they came, and the build loop leaves them a slice after every gate (Campaign.agents_turn)."""

    def __init__(self, gpu: Gpu, label: str, max_s: float, gate: bool, wait_s: float):
        self.g, self.label, self.max_s, self.gate, self.wait_s = gpu, label, max_s, gate, wait_s
        self.fd = None

    def __enter__(self):
        g = self.g
        g.lock_path.parent.mkdir(parents=True, exist_ok=True)
        self.fd = os.open(g.lock_path, os.O_CREAT | os.O_RDWR, 0o644)
        t0, place, wait = now(), None, util.Waiting()
        if self.gate:
            g.want.write_text(self.label)
        else:
            g.queue.mkdir(exist_ok=True)
            place = g.queue / f"{t0:017.3f}-{os.getpid()}-{threading.get_ident()}"
            place.write_text(self.label)
        try:
            while True:
                if STOP.is_set():
                    raise Stopped()
                if HALT.exists():
                    t0 = now()                       # however long it takes the owner: nothing is given up meanwhile
                blocked = HALT.exists() or g.hold.exists() or g.pause.exists() or (not self.gate and (g.want.exists() and now() - g.want.stat().st_mtime < 3 * 3600 or g.waiters()[:1] != [place]))
                if not blocked:
                    try:
                        fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        break
                    except OSError:
                        pass
                if now() - t0 > self.wait_s:
                    raise TimeoutError(f"no GPU lease for {self.label} after {self.wait_s / 60:.0f} min")
                wait.tick()
                time.sleep(0.5)
        except BaseException:
            os.close(self.fd)
            raise
        finally:
            if self.gate:
                g.want.unlink(missing_ok=True)
            if place:
                place.unlink(missing_ok=True)
        stray = [p for p in g.holders()]
        if stray and not g.cfg.sim:
            g.clear(f"at the start of lease {self.label}")
        g.abort.clear()
        self.t0 = now()
        write_json(g.lease_path, {"label": self.label, "pid": os.getpid(), "since": self.t0, "max_s": self.max_s, "agent": os.environ.get("HG9_AGENT")})
        return self

    def __exit__(self, *exc):
        g = self.g
        try:
            g.lease_path.unlink(missing_ok=True)
            with open(g.cfg.run / "gpu-hours.jsonl", "a") as f:
                f.write(json.dumps({"t": util.iso(), "label": self.label, "s": round(now() - self.t0, 1), "agent": os.environ.get("HG9_AGENT")}) + "\n")
        finally:
            fcntl.flock(self.fd, fcntl.LOCK_UN)
            os.close(self.fd)
        return False


class Watchdog(threading.Thread):
    """Reads both cards every second while a lease is out. Over a limit: every GPU container is killed, the cards cool down, the
    power cap drops by 10 W, and the job is run again. A lease that outlives its time is killed too."""

    def __init__(self, gpu: Gpu, state):
        super().__init__(daemon=True, name="watchdog")
        self.g, self.state = gpu, state
        self.halt = ""

    def run(self):
        g = self.g
        while not STOP.is_set():
            lease = read_json(g.lease_path)
            time.sleep(1 if lease else 4)
            try:
                h = g.halted()
                if h != self.halt:
                    self.halt = h
                    self.state.flag("gpu_halt", f"{h}. All GPU work waits until you remove {HALT}" if h else "")
                    self.state.event("halt" if h else "halt-cleared", f"{HALT}: {h}. Only the owner may clear it; GPU work waits" if h else "GPU work goes on")
                over = g.over_limit()
                if over:
                    self.trip(over)
                elif lease and now() - lease["since"] > lease["max_s"] + 120:
                    self.state.event("lease-overrun", f"{lease['label']} held the GPUs for {now() - lease['since']:.0f} s: killed")
                    g.kill_ours()
                    time.sleep(10)
            except Exception as e:                     # the watchdog never dies
                log(f"watchdog: {type(e).__name__}: {e}")
                time.sleep(5)

    def trip(self, why: str):
        g = self.g
        g.hold.write_text(why)
        g.abort.set()
        g.trip_reason = why
        g.kill_ours()
        n = self.state.count("thermal_trips")
        self.state.event("thermal-trip", f"{why}. GPU work killed (trip {n}); cooling down")
        self.state.event("power-cap", f"cap lowered to {g.lower_cap()} W after the trip")
        g.cool_down()
        g.hold.unlink(missing_ok=True)


def runtime(cfg) -> str:
    r = read_json(cfg.run / "runtime.json", {}) or {}
    if cfg.RUNTIME in ("docker", "native"):
        return cfg.RUNTIME
    return r.get("runtime", "docker")


def native_rocm(cfg) -> str:
    if cfg.NATIVE_ROCM:
        return cfg.NATIVE_ROCM
    for p in (Path.home() / "therock-gfx900", Path("/opt/rocm")):
        if not (p / "lib").exists():
            continue
        # A TheRock SDK installed into a venv keeps the real ROCm root under
        # site-packages/_rocm_sdk_devel; the venv root itself has no HIP CMake package.
        if not (p / "lib/cmake/hip-lang").exists():
            for d in sorted(p.glob("lib/python*/site-packages/_rocm_sdk_devel")):
                if (d / "lib/cmake/hip-lang").exists():
                    return str(d)
        return str(p)
    return "/opt/rocm"
