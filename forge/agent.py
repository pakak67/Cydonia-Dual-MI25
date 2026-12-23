"""Runs agents: one `dsh headless` process each, DeepSeek Flash, with a wall clock, an idle clock, a JSON contract and
repair rounds in the same session. Nothing here decides what is true: agents propose, the gates in bench.py decide."""
from __future__ import annotations

import datetime as dt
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
from .schema import extract_json, validate
from .util import STOP, Stopped, atomic_write, log, now, read_json, write_json

# deepseek-flash, USD per 1M tokens off-peak (api-docs.deepseek.com, 2026-12-17); peak hours cost double
PRICE = {"input": 0.15, "cached": 0.003, "output": 0.60}
FATAL_API = {"AUTH", "QUOTA", "MISSING_CREDENTIAL"}
RETRY_API = {"RATE_LIMIT", "TRANSPORT", "MALFORMED_RESPONSE", "TIMEOUT", "OVERLOADED", "SERVER"}
# A second route that refuses a request must not hold the campaign: that agent falls back to the primary route.
ALT_FALLBACK = FATAL_API | {"UNKNOWN_MODEL", "INVALID_CREDENTIAL"}


def is_peak(t: float) -> bool:
    d = dt.datetime.fromtimestamp(t, dt.timezone.utc)
    return d.weekday() < 5 and (1 <= d.hour < 4 or 6 <= d.hour < 10)


class AgentResult:
    def __init__(self, label: str, dir: Path):
        self.label, self.dir = label, dir
        self.ok = False
        self.reason = ""
        self.data = None
        self.text = ""
        self.session = None
        self.seconds = 0.0
        self.queued = 0.0                    # of these, waiting for the GPUs or a build slot, or compiling
        self.usage = {"input": 0, "cached": 0, "output": 0, "usd": 0.0}

    def __repr__(self) -> str:
        return f"AgentResult({self.label}, ok={self.ok}, {self.reason}, {self.seconds:.0f}s, ${self.usage['usd']:.3f})"


def outer_env() -> dict:
    """Our environment without GIT_CONFIG_*: dsh hides every variable with KEY in its name from the shell, and git refuses a COUNT without its KEYs."""
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_CONFIG_")}


def reap_strays(agent_dir: str) -> None:
    """Kills what an agent left running (a hung build, a forgotten server): every descendant carries HG9_AGENT_DIR in its environment."""
    mark = f"HG9_AGENT_DIR={agent_dir}".encode()
    me = os.getpid()
    for p in Path("/proc").glob("[0-9]*"):
        try:
            if int(p.name) != me and mark in (p / "environ").read_bytes().split(b"\0"):
                os.kill(int(p.name), signal.SIGKILL)
        except (OSError, ValueError):
            continue


class ApiDown(Exception):
    """The API refuses the key or the balance is gone, and it stayed so for API_WAIT_HOURS."""


class Runner:
    def __init__(self, cfg, state, key: str, alt_key: str = ""):
        self.cfg, self.state, self.key = cfg, state, key
        self.alt_key = alt_key
        self.alt = bool(alt_key and not cfg.sim and cfg.ALT_SHARE > 0 and cfg.ALT_PROVIDER == "openrouter" and cfg.ALT_MODEL)
        self.slots = threading.BoundedSemaphore(cfg.MAX_AGENTS)
        self.patch = cfg.run / "dsh" / "forge.patch.yml"
        self.home = cfg.run / "dsh-home"
        self.live: dict[str, dict] = {}
        self.cancel = threading.Event()        # set when the build loop ends: running agents are stopped
        self._api_lock = threading.Lock()
        self._api_bad_since: float | None = None
        self._route_lock = threading.Lock()
        self._routes: dict[str, str] = {}
        self._route_acc = 0.0
        self._write_patch()

    # ---- dsh configuration -------------------------------------------------------------------------------------------
    def _write_patch(self) -> None:
        c = self.cfg
        login = "" if self.key else (
            "# no API key was found: use the sign-in saved by the dsh app\n"
            f"- id: credentials\n  disabled: false\n  config:\n    path: {Path.home()}/.dsh/.credentials.yaml\n"
            "- id: authorization\n  disabled: false\n- id: deepseek-account\n  disabled: false\n")
        second = "" if not self.alt else (
            "# second agent route (config.env ALT_*): DeepSeek Flash through OpenRouter\n"
            "- id: llm-pi-ai\n"
            "  config:\n"
            "    providers:\n"
            "      openrouter:\n"
            "        apiKeyEnv: OPENROUTER_API_KEY\n"
            "        retryPolicy:\n"
            "          mode: normal\n"
            "          maxRetries: 12\n"
            "          backoff:\n"
            "            initialDelayMs: 2000\n"
            "            maxDelayMs: 60000\n"
            "            jitterRatio: 0.3\n")
        atomic_write(self.patch, f"""# written by the forge at every start; edit config.env instead
- id: agent-default-model
  config:
    provider: !!js process.env.FORGE_PROVIDER || '{c.PROVIDER}'
    model: !!js process.env.FORGE_MODEL || '{c.MODEL}'
    reasoningEffort: !!js process.env.FORGE_EFFORT ?? '{c.EFFORT}'
- id: llm-deepseek
  config:
    apiKeyEnv: DEEPSEEK_API_KEY
    retryPolicy:
      mode: normal
      maxRetries: 12
      backoff:
        initialDelayMs: 2000
        maxDelayMs: 60000
        jitterRatio: 0.3
- id: bash-sandbox
  config:
    timeoutMs: 7200000
    maxTimeoutMs: 14400000
{second}{login}""")

    # ---- two routes: primary, and an optional share through OpenRouter -------------------------------------------------
    def route(self, label: str) -> str | None:
        """The OpenRouter route for this agent, or None for the primary. The assignment stays fixed for the agent's label."""
        if not self.alt or label.startswith("_"):
            return None
        with self._route_lock:
            r = self._routes.get(label)
            if r is None:
                self._route_acc += float(self.cfg.ALT_SHARE)
                if self._route_acc >= 1.0:
                    self._route_acc -= 1.0
                    r = "alt"
                else:
                    r = "primary"
                self._routes[label] = r
            return self.cfg.ALT_PROVIDER if r == "alt" else None

    def _primary(self, label: str) -> None:
        with self._route_lock:
            self._routes[label] = "primary"

    def env(self, label: str, effort: str | None, extra: dict | None = None) -> dict:
        c = self.cfg
        path = f"{c.root}/bin:{os.environ.get('PATH', '')}"
        node = c.toolchain / "node_modules" / "node" / "bin"
        alt = c.toolchain / "node" / "bin"
        if alt.exists():
            path = f"{alt}:{path}"
        if node.exists():
            path = f"{node}:{path}"
        e = {"PATH": path, "DSH_HOME": self.home, "DSH_TELEMETRY_DISABLED": "1", "FORGE_EFFORT": effort or c.EFFORT,
             "HG9_ROOT": c.root, "HG9_RUN": c.run, "HG9_AGENT": label, "HIP_VISIBLE_DEVICES": "-1", "PYTHONPATH": "",
             "GIT_AUTHOR_NAME": "cydonia agent", "GIT_AUTHOR_EMAIL": "agent@cydonia.local",
             "GIT_COMMITTER_NAME": "cydonia agent", "GIT_COMMITTER_EMAIL": "agent@cydonia.local", "GIT_EDITOR": "true"}
        if self.key:
            e["DEEPSEEK_API_KEY"] = self.key
        if self.alt:
            e["OPENROUTER_API_KEY"] = self.alt_key
        if self.route(label) == "openrouter":
            e["FORGE_PROVIDER"] = "openrouter"
            e["FORGE_MODEL"] = c.ALT_MODEL
        e.update(extra or {})
        return {k: str(v) for k, v in e.items()}

    def dsh(self) -> str:
        p = self.cfg.toolchain / "node_modules" / ".bin" / "dsh"
        return str(p) if p.exists() else (shutil.which("dsh") or "dsh")

    # ---- prompts -----------------------------------------------------------------------------------------------------
    def role_text(self, role: str) -> str:
        p = self.cfg.root / "roles" / f"{role}.md"
        return p.read_text(encoding="utf-8") if p.exists() else ""

    def compose(self, role: str, task: str, schema: dict | None, out: Path) -> str:
        parts = [self.role_text("_common"), self.role_text(role), "# Task\n\n" + task.strip()]
        if schema is not None:
            parts.append(
                "# Output contract\n\n"
                f"Write one JSON document to `{out}` (with the write tool or a script). A program reads it, not a person: it is "
                "checked against this schema and you get it back if it does not fit. Write the file last, when the work is "
                "done, then end with one short sentence.\n\n```json\n" + json.dumps(schema, indent=1) + "\n```")
        return "\n\n".join(p.strip() for p in parts if p and p.strip()) + "\n"

    # ---- one process -------------------------------------------------------------------------------------------------
    def _once(self, res: AgentResult, prompt: str, cwd: Path, n: int, timeout: float, effort: str | None, extra_env: dict | None):
        c = self.cfg
        cmd = [self.dsh(), "headless", "--patch", str(self.patch), "--json", "--permission-mode", "danger-full-access",
               "--approval-policy", "never"]
        if res.session:
            cmd += ["--session-id", res.session]
        cmd.append("-")
        atomic_write(res.dir / f"prompt-{n}.md", prompt)
        ev_path, err_path = res.dir / f"events-{n}.jsonl", res.dir / f"stderr-{n}.log"
        last = {"t": now()}
        final: dict = {}
        with open(ev_path, "wb") as ev, open(err_path, "wb") as er:
            try:
                p = subprocess.Popen(cmd, cwd=cwd, env={**outer_env(), **self.env(res.label, effort, extra_env), "HG9_AGENT_DIR": str(res.dir)}, stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=er, start_new_session=True)
            except OSError as e:
                return {"kind": "error", "error": {"code": "SPAWN", "message": str(e)}}

            def feed():
                try:
                    p.stdin.write(prompt.encode())
                    p.stdin.close()
                except OSError:
                    pass

            def pump():
                for line in p.stdout:
                    last["t"] = now()
                    ev.write(line)
                    ev.flush()
                    try:
                        d = json.loads(line)
                    except ValueError:
                        continue
                    k = d.get("type")
                    if k == "session":
                        res.session = d.get("sessionId") or res.session
                    elif k == "status" and d.get("phase") == "step_end" and d.get("usage"):
                        u = d["usage"]
                        a = {"input": u.get("inputTokens", 0) + u.get("cacheWriteTokens", 0), "cached": u.get("cacheReadTokens", 0),
                             "output": u.get("outputTokens", 0)}
                        f = 2.0 if is_peak(now()) else 1.0
                        for kk, vv in a.items():
                            res.usage[kk] += vv
                            res.usage["usd"] += f * vv * PRICE[kk] / 1e6
                    elif k == "tool_call":
                        inp = d.get("input") or {}
                        self.live.get(res.label, {}).update(step=str(inp.get("description") or d.get("tool"))[:90])
                    elif k == "final":
                        final.update(d)
            threading.Thread(target=feed, daemon=True).start()
            t = threading.Thread(target=pump, daemon=True)
            t.start()
            t0, why = now(), None
            w0, queued, look = util.waited(res.dir)[0], 0.0, 0.0
            while p.poll() is None:
                if now() - look > 5:                  # queueing and compiling is not the agent's time, up to as much again as it has
                    look = now()
                    s, at = util.waited(res.dir)
                    queued, last["t"] = min(s - w0, timeout), max(last["t"], at)
                if STOP.wait(0.5):
                    why = "STOPPED"
                elif self.cancel.is_set():
                    why = "CANCELLED"
                elif now() - t0 - queued > timeout:
                    why = "WALL_CLOCK"
                elif now() - last["t"] > c.AGENT_IDLE_MIN * 60:
                    why = "IDLE"
                if why:
                    util.kill_group(p, grace=10)
                    break
            t.join(10)
            reap_strays(str(res.dir))
            res.queued += util.waited(res.dir)[0] - w0
        if why in ("STOPPED", "CANCELLED"):
            raise Stopped()
        if why:
            return {"kind": "error", "error": {"code": why, "message": f"no result after {now() - t0:.0f} s"}}
        res.text = final.get("text") or res.text
        r = final.get("reason")
        if r:
            return r
        return {"kind": "error", "error": {"code": "CRASH", "message": f"exit {p.returncode}: " + util.tail(err_path, 5)}}

    # ---- the API as a whole ------------------------------------------------------------------------------------------
    def probe(self) -> tuple[bool, str]:
        """One tiny request through dsh itself, so the same path is tested that the agents use."""
        d = self.cfg.agents / "_probe"
        d.mkdir(parents=True, exist_ok=True)
        r = AgentResult("_probe", d)
        why = self._once(r, "Reply with the single word READY. Do not use any tool.\n", d, 0, 240, "low", None)
        if why.get("kind") == "completed":
            return True, (r.text or "").strip()[:60]
        e = why.get("error", {})
        return False, f"{e.get('code')}: {e.get('message')}"

    def _wait_api(self, code: str, msg: str) -> None:
        """Key refused or balance empty: hold this agent, probe every 5 minutes, give up after API_WAIT_HOURS."""
        with self._api_lock:
            if self._api_bad_since is None:
                self._api_bad_since = now()
                self.state.event("api-down", f"{code}: {msg}. Agents hold; the API is probed every 5 minutes")
                self.state.flag("api_down", f"{code}: {msg}")
        while True:
            util.sleep(30 if self.cfg.sim else 300)
            with self._api_lock:
                if self._api_bad_since is None:
                    return
                ok, detail = self.probe()
                if ok:
                    self._api_bad_since = None
                    self.state.flag("api_down", "")
                    self.state.event("api-up", "the API answers again")
                    return
                if now() - self._api_bad_since > self.cfg.API_WAIT_HOURS * 3600:
                    raise ApiDown(detail)

    # ---- one agent, start to verified output -------------------------------------------------------------------------
    def run(self, role: str, label: str, task: str, schema: dict | None = None, cwd: Path | None = None, timeout: float | None = None,
            effort: str | None = None, check=None, repairs: int = 3, session: str | None = None, extra_env: dict | None = None) -> AgentResult:
        """check(data) -> list of problems beyond the schema (wrong file, missing commit ...): sent back like schema errors."""
        c = self.cfg
        stamp = time.strftime("%m%d-%H%M%S")
        d = c.agents / f"{stamp}-{re.sub(r'[^A-Za-z0-9_.-]', '_', label)}"
        n = 1
        while d.exists():
            n += 1
            d = d.with_name(f"{d.name.split('~')[0]}~{n}")
        d.mkdir(parents=True)
        out = d / "out.json"
        res = AgentResult(label, d)
        res.session = session
        cwd = Path(cwd or d)
        timeout = timeout or c.AGENT_TIMEOUT_MIN * 60
        t0 = now()
        prompt = self.compose(role, task, schema, out)
        with self.slots:
            if STOP.is_set():
                raise Stopped()
            self.live[label] = {"role": role, "since": now(), "dir": str(d), "step": "starting"}
            try:
                backoff, fixes, k, hung = 30.0, 0, 0, 0
                while True:
                    k += 1
                    left = timeout - (now() - t0 - min(res.queued, timeout))
                    if left < 60:
                        res.reason = res.reason or "out of time"
                        break
                    why = self._once(res, prompt, cwd, k, left, effort, extra_env)
                    if why.get("kind") != "completed":
                        e = why.get("error") or {}
                        code, msg = str(e.get("code") or why.get("kind")), str(e.get("message") or "")[:400]
                        res.reason = f"{code}: {msg}"
                        if code in ALT_FALLBACK and self.route(res.label) == "openrouter":
                            # never let a refused second route hold the campaign: this agent finishes on the primary
                            self._primary(res.label)
                            self.state.event("api", f"{res.label}: {code} on {self.cfg.ALT_PROVIDER}; this agent continues on {self.cfg.PROVIDER}")
                        elif code in FATAL_API:
                            h0 = now()
                            self._wait_api(code, msg)
                            t0 += now() - h0               # the hold is not the agent's time
                        elif code in RETRY_API or code == "CRASH" and k < 6:
                            util.sleep(1 if c.sim else backoff)
                            backoff = min(backoff * 2, 600)
                        elif code == "IDLE" and res.session and hung < 2:
                            hung += 1
                            prompt = (f"Your last command printed nothing for {c.AGENT_IDLE_MIN:.0f} minutes and was killed, with everything it started. Do not run it again the same way: "
                                      "give it a time limit, or find out why it hangs. Then finish the task, including the JSON output file if the task asks for one.\n")
                            continue
                        else:
                            break
                        if res.session:
                            prompt = ("Your run was interrupted by an API or process error. Check what you already did (files, commits), "
                                      "then continue and finish the task, including the JSON output file if the task asks for one.\n")
                        continue
                    if schema is None:
                        res.ok, res.reason = True, "completed"
                        break
                    data = read_json(out)
                    if data is None and not out.exists():
                        data = extract_json(res.text)
                    errs = ["no valid JSON at " + str(out)] if data is None else validate(data, schema)
                    if not errs and check:
                        errs = check(data) or []
                    if not errs:
                        res.ok, res.reason, res.data = True, "completed", data
                        break
                    res.reason = "contract: " + "; ".join(errs[:4])
                    res.data = data
                    fixes += 1
                    if fixes > repairs:
                        break
                    prompt = ("Your output does not meet the contract yet:\n\n- " + "\n- ".join(errs[:20]) +
                              f"\n\nFix the cause (do real work if something is missing, do not paper over it) and write the corrected "
                              f"JSON to `{out}`.\n")
            finally:
                self.live.pop(label, None)
        res.seconds = now() - t0
        self.state.add_usage(role, res.usage)
        write_json(d / "result.json", {"label": label, "role": role, "ok": res.ok, "reason": res.reason, "seconds": round(res.seconds),
                                       "queued_s": round(res.queued), "session": res.session, "usage": res.usage, "data": res.data})
        if not res.ok:
            log(f"agent {label}: {res.reason[:300]}")
        return res
