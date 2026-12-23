"""CPU-only tests. No GPU lease or network."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import guard
import report
import supervised
import trial
import watch


class Recovery(unittest.TestCase):
    def setUp(self):
        self.links = {b: [8 if i < 4 else 16, "8.0 GT/s PCIe"] for i, b in enumerate(guard.PORTS)}

    def test_healthy(self):
        guard.require_full_link(self.links)

    def test_narrow_upstream(self):
        for b in guard.PORTS:
            with self.subTest(port=b), self.assertRaises(RuntimeError):
                guard.require_full_link({**self.links, b: [1, "8.0 GT/s PCIe"]})

    def test_low_speed(self):
        self.links["07:00.0"][1] = "5.0 GT/s PCIe"
        with self.assertRaises(RuntimeError):
            guard.require_full_link(self.links)

    def test_probe(self):
        raw = guard.read(supervised.RESULT / "link-01.log")
        samples = [{"links": self.links}] * 4
        with self.assertRaises(RuntimeError):
            supervised.verify_probe(raw, samples)
        good = raw.replace("0.881", "7.123").replace("0.848", "7.456")
        supervised.verify_probe(good, samples)
        with self.assertRaises(RuntimeError):
            supervised.verify_probe(good.replace("cu=64", "cu=56"), samples)
        with self.assertRaises(RuntimeError):
            supervised.verify_probe(good, samples[:1])

    def test_halt(self):
        with patch("guard.HALT") as halt:
            halt.exists.return_value = True
            with self.assertRaisesRegex(RuntimeError, "HALT"):
                guard.sensors()

    def test_kernel(self):
        for msg in ["amdgpu: GPU reset", "sq_intr: error", "ring gfx timeout", "PCIe Bus Error", "ret = -22"]:
            self.assertRegex(msg, guard.FAULT)

    def test_handoff(self):
        event = {
            "type": "event_msg",
            "payload": {
                "type": "token_count",
                "rate_limits": {
                    "limit_id": "codex",
                    "primary": {"used_percent": 80, "window_minutes": 300, "resets_at": 100},
                },
            },
        }
        r = watch.usage(json.dumps(event).encode())
        self.assertTrue(watch.trigger(r, 100, 99))
        self.assertFalse(watch.trigger(r, 100, 101))
        self.assertFalse(watch.trigger(r, 101, 99))
        self.assertFalse(watch.trigger((79, 100), 100, 99))
        event["payload"]["rate_limits"]["primary"]["window_minutes"] = 10080
        self.assertIsNone(watch.usage(json.dumps(event).encode()))
        self.assertIsNone(watch.usage(b"{}"))

    def test_no_regression_trade(self):
        a = {k: 100 for k in report.WEIGHTS}
        b = {k: 103 for k in a}
        res = report.judge([report.score(a, b)] * 2)
        self.assertTrue(res["speed_pass"])
        self.assertEqual(res["pairs"], 2)
        b["edit"] = 98
        self.assertFalse(report.judge([report.score(a, b)] * 2)["speed_pass"])
        self.assertFalse(report.judge([report.score(a, a)] * 2)["speed_pass"])
        # High variance where mean gain is above 0.5% but below SE must fail.
        c = {k: 100 for k in report.WEIGHTS}
        d_hi = {k: 105 for k in c}
        d_lo = {k: 97 for k in c}
        self.assertFalse(report.judge([report.score(c, d_hi), report.score(c, d_lo)])["speed_pass"])
        with self.assertRaises(RuntimeError):
            report.judge([report.score(a, b)])

    def test_trial_config_and_expected_depth(self):
        base = {
            "ctx": 196608,
            "env": {"G9_SPLIT": "1,0:23", "G9_QSA_QG": "24", "G9_KV_HOST": "1"},
            "args": ["--mtp", "auto"],
        }
        trial.validate_config(base, dict(base["env"]))
        self.assertEqual(trial.expected_mtp_depth(base), 6)

        rate_cfg = {
            "ctx": 196608,
            "env": {"G9_RSPLIT": "1,0", "G9_QSA_QG": "24", "G9_KV_HOST": "1", "G9_SPEC_RATE": "1"},
            "args": ["--mtp", "auto"],
        }
        trial.validate_config(rate_cfg, dict(rate_cfg["env"]))
        self.assertEqual(trial.expected_mtp_depth(rate_cfg), 23)

        joint_off = {
            "ctx": 196608,
            "env": {"G9_SPLIT": "1,0:23", "G9_QSA_QG": "24", "G9_KV_HOST": "1", "G9_MTP_JOINT": "0"},
            "args": ["--mtp", "auto"],
        }
        self.assertEqual(trial.expected_mtp_depth(joint_off), 4)

        fixed = {
            "ctx": 196608,
            "env": {"G9_SPLIT": "1,0:23", "G9_QSA_QG": "24", "G9_KV_HOST": "1", "G9_SPEC_ADAPT": "0"},
            "args": ["--other", "x", "--mtp", "4"],
        }
        trial.validate_config(fixed, dict(fixed["env"]))
        self.assertEqual(trial.expected_mtp_depth(fixed), 4)

        with self.assertRaisesRegex(RuntimeError, "unexpected G9"):
            trial.validate_config(base, {**base["env"], "G9_EXTRA": "1"})
        with self.assertRaisesRegex(RuntimeError, "config mismatch"):
            trial.validate_config(base, {**base["env"], "G9_SPLIT": "1,0:22"})
        with self.assertRaisesRegex(RuntimeError, "G9_SPEC_ADAPT"):
            bad_auto = {**base, "env": {**base["env"], "G9_SPEC_ADAPT": "0"}}
            trial.validate_config(bad_auto, dict(bad_auto["env"]))
        with self.assertRaisesRegex(RuntimeError, "missing --mtp"):
            trial.expected_mtp_depth({**base, "args": []})

    def test_compare_single_and_double_abba(self):
        def make_trial(root, name, commit, cfg, rate, ts, boot="boot-1", sha_suffix="", aer_after=None):
            d = root / name
            d.mkdir()
            (d / "passed").write_text(str(ts))
            (d / "commit").write_text(commit)
            (d / "boot").write_text(boot)
            (d / "mode").write_text("full")
            (d / "config.json").write_text(json.dumps(cfg))
            aer = {"00:02.2": {"aer_dev_correctable": "0"}}
            (d / "aer-before.json").write_text(json.dumps(aer))
            (d / "aer-after.json").write_text(json.dumps(aer if aer_after is None else aer_after))
            (d / "latency.json").write_text(json.dumps({str(w): 1000.0 / rate for w in range(1, 25)}))
            rows = []
            for kind, n in [("code", 6), ("prose", 6), ("edit", 3), ("pp512", 4), ("pp2048", 4), ("pp8192", 2)]:
                for j in range(n):
                    rows.append(
                        json.dumps(
                            dict(
                                kind=kind,
                                i=0,
                                j=j,
                                rate=rate,
                                sha=f"sha-{kind}-{j}{sha_suffix}",
                                predicted_n=32 if not kind.startswith("pp") else 2,
                                finish="stop",
                            )
                        )
                    )
            (d / "samples.jsonl").write_text("\n".join(rows) + "\n")
            return d

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ca = {"env": {"G9_SPLIT": "1,0:23"}}
            cb = {"env": {"G9_RSPLIT": "1,0"}}
            dirs = [
                make_trial(root, "r1-a1", "aaa", ca, 100.0, 1.0),
                make_trial(root, "r1-b1", "bbb", cb, 103.0, 2.0),
                make_trial(root, "r1-b2", "bbb", cb, 103.0, 3.0),
                make_trial(root, "r1-a2", "aaa", ca, 100.0, 4.0),
            ]
            res4 = report.compare(dirs)
            self.assertTrue(res4["speed_pass"])
            self.assertEqual(res4["pairs"], 2)
            self.assertEqual(res4["output_differences"], 0)

            dirs8 = dirs + [
                make_trial(root, "r2-a1", "aaa", ca, 100.0, 5.0),
                make_trial(root, "r2-b1", "bbb", cb, 103.0, 6.0),
                make_trial(root, "r2-b2", "bbb", cb, 103.0, 7.0),
                make_trial(root, "r2-a2", "aaa", ca, 100.0, 8.0),
            ]
            res8 = report.compare(dirs8)
            self.assertTrue(res8["speed_pass"])
            self.assertEqual(res8["pairs"], 4)

            # Out-of-order timestamps must be rejected.
            with self.assertRaisesRegex(RuntimeError, "out of order"):
                report.compare([dirs[0], dirs[1], dirs[3], dirs[2]])

            # Chronological ABAB (not ABBA) must be rejected.
            abab = [
                make_trial(root, "abab-1", "aaa", ca, 100.0, 10.0),
                make_trial(root, "abab-2", "bbb", cb, 103.0, 11.0),
                make_trial(root, "abab-3", "aaa", ca, 100.0, 12.0),
                make_trial(root, "abab-4", "bbb", cb, 103.0, 13.0),
            ]
            with self.assertRaisesRegex(RuntimeError, "ABBA"):
                report.compare(abab)

            # Different boot ID must be rejected.
            bad_boot = make_trial(root, "bad-boot", "aaa", ca, 100.0, 4.5, boot="boot-2")
            with self.assertRaisesRegex(RuntimeError, "different boots"):
                report.compare([dirs[0], dirs[1], dirs[2], bad_boot])

            # AER delta must be rejected.
            bad_aer = make_trial(
                root, "bad-aer", "aaa", ca, 100.0, 4.6, aer_after={"00:02.2": {"aer_dev_correctable": "1"}}
            )
            with self.assertRaisesRegex(RuntimeError, "AER"):
                report.compare([dirs[0], dirs[1], dirs[2], bad_aer])


if __name__ == "__main__":
    unittest.main()
