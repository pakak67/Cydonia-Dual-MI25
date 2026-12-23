"""CPU-only unit tests for antigravity_qwen4/run_q4.py (PLAN.md §1 runner prerequisites)."""

import json
import subprocess as sp
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_q4  # noqa: E402


def _git(cwd, *args):
    return sp.check_output(["git", *args], cwd=cwd, text=True).strip()


class TestRunQ4(unittest.TestCase):
    def _init_fake_repo(self, root):
        wt_root = root / "wt"
        res_root = root / "res"
        wt_root.mkdir()
        res_root.mkdir()

        # Parent binary tree (recover-p2p) with a dummy binary + sha256 manifest
        p2p = wt_root / "recover-p2p"
        p2p.mkdir()
        _git(p2p, "init", "-q")
        _git(p2p, "config", "user.email", "t@t")
        _git(p2p, "config", "user.name", "t")
        (p2p / "hg9").mkdir()
        (p2p / "hg9/config.json").write_text(json.dumps({"ctx": 196608, "args": ["--mtp", "auto"], "env": run_q4.F0_ENV}))
        (p2p / "src.txt").write_text("base\n")
        _git(p2p, "add", ".")
        _git(p2p, "commit", "-q", "-m", "f0")
        f0_commit = _git(p2p, "rev-parse", "HEAD")
        short = _git(p2p, "rev-parse", "--short", "HEAD")
        (p2p / "build/bin").mkdir(parents=True)
        (p2p / "build/bin/g9-server").write_text("elf")
        sha = "".join(
            f"{run_q4.sha256_file(p2p / rel)}  {rel}\n"
            for rel in ("hg9/config.json", "build/bin/g9-server")
        )
        bdir = res_root / f"build-p2p-{short}"
        bdir.mkdir()
        (bdir / "commit").write_text(f0_commit + "\n")
        (bdir / "sha256").write_text(sha)

        # Clone into recover-hc4 with only hg9/config.json changed
        hc4 = wt_root / "recover-hc4"
        sp.check_call(["git", "clone", "-q", str(p2p), str(hc4)])
        _git(hc4, "config", "user.email", "t@t")
        _git(hc4, "config", "user.name", "t")
        (hc4 / "hg9/config.json").write_text(
            json.dumps({"ctx": 196608, "args": ["--mtp", "auto"], "env": {**run_q4.F0_ENV, "G9_HC_CS": "4"}})
        )
        _git(hc4, "add", "hg9/config.json")
        _git(hc4, "commit", "-q", "-m", "hc4")
        return wt_root, res_root, f0_commit, p2p, hc4

    def test_valid_config_candidate(self):
        with tempfile.TemporaryDirectory() as tmp:
            wt_root, res_root, f0_commit, _, _ = self._init_fake_repo(Path(tmp))
            with patch.object(run_q4, "F0_COMMIT", f0_commit):
                wt, srv, commit = run_q4.arm_candidate("hc4", wt_root=wt_root, result_root=res_root)
                self.assertEqual(wt.name, "recover-hc4")
                self.assertTrue(srv.is_file())
                self.assertNotEqual(commit, f0_commit)

    def test_rejects_dirty_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            wt_root, res_root, f0_commit, _, hc4 = self._init_fake_repo(Path(tmp))
            (hc4 / "untracked").write_text("x")
            with patch.object(run_q4, "F0_COMMIT", f0_commit):
                with self.assertRaisesRegex(RuntimeError, "dirty worktree"):
                    run_q4.arm_candidate("hc4", wt_root=wt_root, result_root=res_root)

    def test_rejects_extra_env_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            wt_root, res_root, f0_commit, _, hc4 = self._init_fake_repo(Path(tmp))
            (hc4 / "hg9/config.json").write_text(
                json.dumps({"ctx": 196608, "args": ["--mtp", "auto"], "env": {**run_q4.F0_ENV, "G9_HC_CS": "4", "G9_ROGUE": "1"}})
            )
            _git(hc4, "add", "hg9/config.json")
            _git(hc4, "commit", "-q", "-m", "bad env")
            with patch.object(run_q4, "F0_COMMIT", f0_commit):
                with self.assertRaisesRegex(RuntimeError, "unexpected candidate configuration"):
                    run_q4.arm_candidate("hc4", wt_root=wt_root, result_root=res_root)

    def test_rejects_source_edit_in_config_candidate(self):
        with tempfile.TemporaryDirectory() as tmp:
            wt_root, res_root, f0_commit, _, hc4 = self._init_fake_repo(Path(tmp))
            (hc4 / "src.txt").write_text("changed\n")
            _git(hc4, "add", "src.txt")
            _git(hc4, "commit", "-q", "-m", "src change")
            with patch.object(run_q4, "F0_COMMIT", f0_commit):
                with self.assertRaises(sp.CalledProcessError):
                    run_q4.arm_candidate("hc4", wt_root=wt_root, result_root=res_root)

    def test_rejects_wrong_base_ancestry(self):
        with tempfile.TemporaryDirectory() as tmp:
            wt_root, res_root, _, _, _ = self._init_fake_repo(Path(tmp))
            with patch.object(run_q4, "F0_COMMIT", "0" * 40):
                with self.assertRaises(sp.CalledProcessError):
                    run_q4.arm_candidate("hc4", wt_root=wt_root, result_root=res_root)

    def test_rejects_mismatched_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            wt_root, res_root, f0_commit, p2p, _ = self._init_fake_repo(Path(tmp))
            (p2p / "build/bin/g9-server").write_text("tampered")
            with patch.object(run_q4, "F0_COMMIT", f0_commit):
                with self.assertRaisesRegex(RuntimeError, "sha256 mismatch"):
                    run_q4.arm_candidate("hc4", wt_root=wt_root, result_root=res_root)

    def test_rejects_missing_prereq_and_stale_boot(self):
        with tempfile.TemporaryDirectory() as tmp:
            wt_root, res_root, f0_commit, _, _ = self._init_fake_repo(Path(tmp))
            with patch.object(run_q4, "F0_COMMIT", f0_commit), patch.object(run_q4.supervised, "boot_id", return_value="current-boot-id"):
                with self.assertRaisesRegex(RuntimeError, "missing pass"):
                    run_q4.require_prereq("s01", "hc4", "boundary", None, wt_root=wt_root, result_root=res_root)
                f0b = res_root / "s01-f0-boundary"
                f0b.mkdir()
                (f0b / "passed").write_text("1")
                (f0b / "boot").write_text("stale-boot-id")
                (f0b / "commit").write_text(f0_commit)
                (f0b / "aer-before.json").write_text("{}")
                (f0b / "aer-after.json").write_text("{}")
                with self.assertRaisesRegex(RuntimeError, "missing pass this boot"):
                    run_q4.require_prereq("s01", "hc4", "boundary", None, wt_root=wt_root, result_root=res_root)


if __name__ == "__main__":
    unittest.main()
