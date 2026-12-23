#!/usr/bin/env python3
"""Checks of the parts: python3 tests/test_units.py (seconds, no network, no GPU)."""
import json
import os
import re
import stat
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="hg9-units-"))
os.environ["HG9_RUN"] = str(TMP / "run")

from forge import agent, bench, config, engine, gguf, gitx, host, mergeconf, report, schema, tickets, util  # noqa: E402
from forge.campaign import AUTHORS, DOCS, EXPERTS, IMPLEMENTER  # noqa: E402
from forge.gpu import Gpu  # noqa: E402

CFG = config.Config(ROOT)
SCHEMAS = tickets.load_schemas(ROOT)


class Contracts(unittest.TestCase):
    def test_schema_subset(self):
        s = {"type": "object", "required": ["a"], "additionalProperties": False, "properties": {"a": {"type": "integer", "minimum": 1}, "b": {"type": "array", "minItems": 2, "items": {"enum": ["x", "y"]}}}}
        self.assertEqual(schema.validate({"a": 1, "b": ["x", "y"]}, s), [])
        for bad in ({}, {"a": 0}, {"a": True}, {"a": 1, "c": 2}, {"a": 1, "b": ["x"]}, {"a": 1, "b": ["x", "z"]}, []):
            self.assertTrue(schema.validate(bad, s), bad)

    def test_json_out_of_text(self):
        self.assertEqual(schema.extract_json('Here:\n```json\n{"a": [1, {"b": "}"}]}\n```\nDone.'), {"a": [1, {"b": "}"}]})
        self.assertIsNone(schema.extract_json("nothing here"))

    def test_seed_backlog(self):
        ts = json.loads((ROOT / "workflow/backlog.json").read_text())["tickets"]
        ids = [t["id"] for t in ts]
        self.assertEqual(len(ids), len(set(ids)))
        for t in ts:
            self.assertEqual(schema.validate(t, SCHEMAS["ticket"]), [], t["id"])
            self.assertTrue(set(t.get("depends", [])) <= set(ids), t["id"])
            if t["kind"] == "config":
                self.assertEqual(engine.config_errors({"env": {}, "args": [], **t["config_patch"]}), [], t["id"])
            if t["kind"] == "host":
                self.assertEqual(engine.config_errors({"env": {}, "args": [], "host": t["config_patch"]}), [], t["id"])

    def test_workflow_map_matches_the_code(self):
        w = json.loads((ROOT / "workflow/workflow.json").read_text())
        txt = json.dumps(w)
        code = "\n".join((ROOT / "forge" / f).read_text() for f in ("campaign.py", "release.py"))
        roles = {r.stem for r in (ROOT / "roles").glob("*.md")} - {"_common", "documents", "engine-AGENTS"}
        named = set(re.findall(r'"role": "([a-z-]+)"', txt)) | set(sum((x["roles"] for p in w["phases"] for x in p.get("loop", []) if "roles" in x), []))
        self.assertEqual(roles, named)
        for r in roles:
            self.assertTrue(f'"{r}"' in code or r in set(IMPLEMENTER.values()) or r.replace("expert-", "") in EXPERTS, r)
        for s in re.findall(r'"schema": "([a-z]+)"', txt):
            self.assertIn(s, SCHEMAS)
        for p in w["phases"]:
            self.assertTrue(p["id"] == "prepare" or f'"{p["id"]}"' in code, p["id"])
        self.assertEqual(sorted(sum(AUTHORS.values(), ["decisions.md"])), sorted(DOCS))
        self.assertEqual(w["harness"]["version"], config.DEFAULTS["DSH_VERSION"])

    def test_documents(self):
        self.assertEqual(report.lint_docs(ROOT / "docs", DOCS), [])

    def test_settings(self):
        for k in config.parse_env_file(ROOT / "config.env"):
            self.assertIn(k, config.DEFAULTS)
        self.assertLessEqual(CFG.POWER_CAP_W, 220)

    def test_launch_configuration(self):
        self.assertEqual(engine.config_errors(json.loads((ROOT / "workflow/launch.json").read_text())), [])
        for bad in ({"env": {"LD_PRELOAD": "x"}}, {"env": {"PATH": "/x"}}, {"env": {}, "args": ["--host", "0.0.0.0"]}, {"env": {}, "x": 1}, {"env": {}, "host": {"power-cap": "250"}}):
            self.assertTrue(engine.config_errors(bad), bad)


class Merge(unittest.TestCase):
    def test_settings_merge_by_name(self):
        b = {"env": {"A": "1"}, "args": ["--x", "1"], "mtp": "mtp"}
        o = {"env": {"A": "1", "B": "2"}, "args": ["--x", "2"], "mtp": "mtp"}
        t = {"env": {"A": "1", "C": "3"}, "args": ["--x", "1", "--y", "1"], "mtp": None, "host": {"thp": "always"}}
        self.assertEqual(mergeconf.merge(b, o, t), {"env": {"A": "1", "B": "2", "C": "3"}, "args": ["--x", "2", "--y", "1"], "mtp": None, "host": {"thp": "always"}})
        one, two, base = {"env": {"A": "2"}}, {"env": {"A": "3"}}, {"env": {"A": "1"}}
        self.assertEqual(mergeconf.merge(base, one, two, True), two)
        self.assertEqual(mergeconf.merge(base, one, two, False), one)


class Git(unittest.TestCase):
    def setUp(self):
        self.r = Path(tempfile.mkdtemp(dir=TMP)) / "r"
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.r)], check=True)
        self.w("a.txt", "1\n2\n3\n4\n5\n6\n7\n8\n")

    def w(self, f, t):
        (self.r / f).write_text(t)
        gitx.commit_all(self.r, f)
        return gitx.head(self.r)

    def test_a_removed_change_does_not_come_back_with_a_branch(self):
        good = gitx.head(self.r)
        self.w("bad.txt", "bad\n")
        old = self.w("a.txt", "1\n2\n3\n4\n5\n6\n7\nBAD\n")
        gitx.git(self.r, "checkout", "-q", "-b", "t/x")
        self.w("a.txt", "ONE\n2\n3\n4\n5\n6\n7\nBAD\n")
        self.w("own.txt", "own\n")
        gitx.git(self.r, "checkout", "-q", "main")
        gitx.git(self.r, "reset", "-q", "--hard", good)
        self.w("c.txt", "newer trunk\n")
        cfg = SimpleNamespace(engine=self.r, run=self.r.parent)
        engine.revoke(cfg, old, good)
        self.assertEqual(engine.carries_revoked(cfg, "t/x"), old)
        self.assertEqual(engine.carries_revoked(cfg, "main"), "")
        self.assertEqual(gitx.merge_from(self.r, old, "t/x", "x"), (True, ""))
        self.assertEqual(sorted(p.name for p in self.r.iterdir()), [".git", "a.txt", "c.txt", "own.txt"])
        self.assertEqual((self.r / "a.txt").read_text().split(), ["ONE", "2", "3", "4", "5", "6", "7", "8"])

    def test_worktree_after_an_interrupted_add(self):
        p = self.r.parent / "wt"
        gitx.worktree_add(self.r, p, "t/a", "main")
        (self.r / ".git/worktrees/wt/locked").write_text("initializing\n")
        subprocess.run(["rm", "-r", str(p)], check=True)
        gitx.worktree_add(self.r, p, "t/a", "main")
        self.assertTrue((p / ".git").exists())


class Numbers(unittest.TestCase):
    def arm(self, k):
        return {m: 100.0 * k for m in bench.WEIGHTS}

    def test_weights(self):
        self.assertAlmostEqual(sum(bench.WEIGHTS.values()), 1.0)

    def ab(self, speed, seq=None):
        """bench.ab with scripted measurements."""
        it = iter(seq or [])
        orig = bench.measure
        bench.measure = lambda cfg, gpu, arm, label, logs: {**self.arm((next(it) if seq else 1.0) if arm.name == "trunk" else speed), "texts": {"a": "x"}, "widths_ms": {}, "temps_max": {}, "detail": {}}
        try:
            A = lambda n: SimpleNamespace(name=n, config={})
            return bench.ab(CFG, None, A("trunk"), A("T-1"), "t", TMP)
        finally:
            bench.measure = orig

    def test_decision(self):
        self.assertTrue(self.ab(1.02)["accept"])
        self.assertEqual(self.ab(1.02)["rounds"], 2)
        self.assertFalse(self.ab(1.002)["accept"])
        self.assertEqual(self.ab(0.95)["why"], "early stop: clearly slower")
        self.assertEqual(self.ab(0.95)["rounds"], 1)
        noisy = self.ab(1.01, [1.0, 1.06, 0.96, 1.03])
        self.assertFalse(noisy["accept"], noisy["why"])

    def test_kld_limits(self):
        k = lambda d, t=94.9: {m: {"kld": 0.02 + d, "top1": t, "ppl": 5.3} for m in ("decode", "prefill")}
        J = lambda *a, **q: bench.judge_kld(CFG, *a, **q)[0]
        self.assertTrue(J(k(0), k(0), k(0), True))
        self.assertFalse(J(k(1e-5), k(0), k(0), True))
        self.assertTrue(J(k(0.002), k(0), k(0), False))
        self.assertFalse(J(k(0.0035), k(0), k(0), False))
        self.assertTrue(J(k(0.0035), k(0), k(0), False, quant=True))
        self.assertFalse(J(k(0.008), k(0.007), k(0), False))
        self.assertTrue(J(k(0.008), k(0.007), k(0), False, had_quant=True))
        self.assertFalse(J(k(0, 94.0), k(0), k(0), False))

    def test_gguf_ceilings(self):
        s = lambda x: struct.pack("<Q", len(x)) + x.encode()
        kv = {"general.architecture": "qwen4exp", "qwen4exp.expert_count": 4, "qwen4exp.expert_used_count": 2}
        ts = [("token_embd.weight", [256, 100], 8), ("output.weight", [256, 1024], 14), ("blk.0.ffn_down_exps.weight", [256, 64, 4], 12), ("blk.0.attn_q.weight", [256, 256], 8), ("blk.1.nextn.x.weight", [256, 256], 8)]
        b = b"GGUF" + struct.pack("<IQQ", 3, len(ts), len(kv))
        for k, v in kv.items():
            b += s(k) + (struct.pack("<I", 8) + s(v) if isinstance(v, str) else struct.pack("<II", 4, v))
        for n, ne, t in ts:
            b += s(n) + struct.pack("<I", len(ne)) + struct.pack(f"<{len(ne)}Q", *ne) + struct.pack("<IQ", t, 0)
        (TMP / "m.gguf").write_bytes(b)
        r = gguf.ceilings(TMP / "m.gguf", 398.15)
        want = 256 * 1024 * 210 / 256 + 256 * 64 * 4 * 144 / 256 / 2 + 256 * 256 * 34 / 32      # head + used experts + attention; not embeddings, not MTP
        self.assertAlmostEqual(r["decode_plain_toks"], round(2 * 398.15e9 / want, 1), delta=1)
        self.assertGreater(r["decode_mtp90_toks"], r["decode_mtp78_toks"])

    def test_engine_output_formats(self):
        """The regular expressions against lines the engine's source prints (tools/g9-vbench.cpp, g9-kld.cpp, g9-api-test.cpp at the pinned commit)."""
        out = {"vb": "width 2: 10.91 ms a pass (median of 24; min 10.80)\n", "ck": "check width 24: 0 of 48 columns differ -> PASS\n"}
        self.assertEqual(re.findall(r"^width (\d+): ([\d.]+) ms a pass", out["vb"], re.M), [("2", "10.91")])
        self.assertEqual(re.findall(r"check width (\d+): (\d+) of (\d+) columns differ -> (PASS|FAIL)", out["ck"]), [("24", "0", "48", "PASS")])

    def test_prices(self):
        self.assertTrue(agent.is_peak(1766545200.0 + 0 * 86400) in (True, False))
        self.assertFalse(agent.is_peak(time.mktime((2026, 12, 19, 2, 0, 0, 0, 0, 0)) - time.timezone))      # a Saturday


class Machine(unittest.TestCase):
    @patch.dict(os.environ, HG9_SIM="1")
    @patch("forge.gpu.HALT", TMP / "simulated-HALT")
    def test_leases_first_come_first_served(self):
        cfg = config.Config(ROOT)
        cfg.run.mkdir(parents=True, exist_ok=True)
        g, order = Gpu(cfg), []

        def job(n, d):
            time.sleep(d)
            with g.lease(f"a{n}", 60):
                order.append(n)
                time.sleep(0.2)
        with g.lease("first", 60):
            ts = [threading.Thread(target=job, args=(i, 0.15 * i)) for i in range(4)]
            for t in ts:
                t.start()
            time.sleep(0.9)
            self.assertEqual(len(g.waiters()), 4)
        for t in ts:
            t.join(20)
        self.assertEqual(order, [0, 1, 2, 3])

    def test_cap_is_remembered_and_never_raised(self):
        cfg = config.Config(ROOT)
        cfg.run.mkdir(parents=True, exist_ok=True)
        g = Gpu(cfg)
        self.assertEqual(g.cap_target(), cfg.POWER_CAP_W)
        g.cap_file.write_text("150")
        self.assertEqual(g.cap_target(), 150)
        g.cap_file.write_text("400")
        self.assertEqual(g.cap_target(), cfg.POWER_CAP_W)
        g.cap_file.unlink()

    def test_key_is_found_where_dsh_keeps_it(self):
        h = TMP / "home"
        (h / ".dsh").mkdir(parents=True)
        old = {k: os.environ.get(k) for k in ("HOME", "DEEPSEEK_API_KEY", "DSH_HOME")}
        os.environ.pop("DEEPSEEK_API_KEY", None)
        os.environ.pop("DSH_HOME", None)
        os.environ["HOME"] = str(h)
        try:
            self.assertEqual(host.find_key(CFG), ("", ""))
            (h / ".dsh" / ".credentials.yaml").write_text("refs:\n  DEEPSEEK_API_KEY: sk-yaml\n")
            self.assertEqual(host.find_key(CFG)[0], "sk-yaml")
            (h / ".dsh" / ".env").write_text("X=1\nexport DEEPSEEK_API_KEY='sk-env'\n")
            self.assertEqual(host.find_key(CFG)[0], "sk-env")
        finally:
            for k, v in old.items():
                os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)

    def test_cpu_lists(self):
        self.assertEqual(util.cpuset("0-2,8,10-11"), {0, 1, 2, 8, 10, 11})
        self.assertEqual(util.cpuset(""), set())

    def test_timeouts_kill_the_whole_group(self):
        t0 = time.time()
        r = util.sh("sleep 60 & sleep 60", timeout=0.6)
        self.assertTrue(r.timed_out and time.time() - t0 < 12)


class RootHelper(unittest.TestCase):
    """The real script with /sys and /var/lib/hg9 moved into a sandbox."""

    def setUp(self):
        self.d = Path(tempfile.mkdtemp(dir=TMP))
        c = self.d / "sys/bus/pci/devices/0000:06:00.0"
        for p, v in {c / "vendor": "0x1002", c / "hwmon/hwmon3/power1_cap": "220000000", c / "power_dpm_force_performance_level": "auto", c / "power/control": "auto",
                     self.d / "sys/devices/system/cpu/cpu0/cpufreq/scaling_governor": "schedutil", self.d / "sys/devices/system/cpu/cpu1/cpufreq/scaling_governor": "schedutil"}.items():
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(v + "\n")
        self.cap = c / "hwmon/hwmon3/power1_cap"
        t = (ROOT / "systemd/hg9-root").read_text().replace("/sys/", f"{self.d}/sys/").replace("/var/lib/hg9", f"{self.d}/var")
        for k, v in {"@USER@": "u", "@GROUP@": "u", "@HOME@": "/h", "@ROOT@": "/r", "@MAX_REBOOTS@": "2"}.items():
            t = t.replace(k, v)
        self.s = self.d / "hg9-root"
        self.s.write_text(t)
        self.s.chmod(self.s.stat().st_mode | stat.S_IXUSR)

    def run_(self, *a):
        return subprocess.run([str(self.s), *a], capture_output=True, text=True)

    def test_caps_go_down_only(self):
        self.assertEqual(self.run_("power-cap", "0000:06:00.0", "170").returncode, 0)
        self.assertEqual(self.cap.read_text().strip(), "170000000")
        for bad in (("power-cap", "0000:06:00.0", "200"), ("power-cap", "0000:06:00.0", "300"), ("power-cap", "0000:07:00.0", "150"), ("power-cap", "../../x", "150"), ("perf", "0000:06:00.0", "manual"),
                    ("governor", "x;id"), ("stop-unit", "ssh.service", "1"), ("restore", "cap"), ("rm", "-rf"), ()):
            self.assertEqual(self.run_(*bad).returncode, 2, bad)
        self.assertEqual(self.cap.read_text().strip(), "170000000")

    def test_restore_one_setting_or_all(self):
        gov = self.d / "sys/devices/system/cpu/cpu1/cpufreq/scaling_governor"
        self.run_("power-cap", "0000:06:00.0", "170")
        self.run_("governor", "performance")
        self.run_("perf", "0000:06:00.0", "high")
        self.assertEqual(gov.read_text().strip(), "performance")
        self.run_("restore", "governor")
        self.assertEqual((gov.read_text().strip(), self.cap.read_text().strip()), ("schedutil", "170000000"))
        self.run_("restore", "perf")
        self.assertEqual((self.d / "sys/bus/pci/devices/0000:06:00.0/power_dpm_force_performance_level").read_text().strip(), "auto")
        self.run_("restore")
        self.assertEqual(self.cap.read_text().strip(), "220000000")


if __name__ == "__main__":
    r = unittest.main(exit=False, verbosity=1).result
    subprocess.run(["rm", "-rf", str(TMP)])
    sys.exit(0 if r.wasSuccessful() else 1)
