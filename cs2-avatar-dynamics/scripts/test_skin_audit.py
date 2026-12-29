"""Synthetic, asset-free tests. Run with python -B test_skin_audit.py."""

import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
if __package__:
    from . import skin_audit
else:
    import skin_audit


def vertex(piece, weights, position=(0, 1, 2), **kw):
    return dict(piece=piece, source_id=7, position=list(position), weights=weights, **kw)


def sample():
    # Equal IDs across pieces, unsorted source influences and one displaced
    # outline plus a UV seam copy. Input and output order intentionally differ.
    src = {"vertices": [
        vertex("panel", {"a": 1, "b": 4, "c": 2, "d": 2, "e": 0.5},
               outline_offset=[0, 0, 0.1]),
        vertex("trim", {"joint_300": 1})]}
    w = {"d": 2/9, "a": 1/9, "c": 2/9, "b": 4/9}
    out = {"vertices": [
        vertex("trim", {"joint_300": 1}),
        vertex("panel", w.copy(), (0, 1, 2.1), shell=True),
        vertex("panel", w.copy()),
        vertex("panel", w.copy())]}
    return src, out


class SkinAudit(unittest.TestCase):
    def setUp(self):
        self.src, self.out = sample()
        self.rows = self.out["vertices"]

    def check(self, **kwargs):
        return skin_audit.audit(self.src, self.out, **kwargs)

    def test_four_influences_outline_and_seam(self):
        original = copy.deepcopy((self.src, self.out))
        r = self.check()
        self.assertTrue(r["passed"])
        self.assertEqual((r["source_vertices"], r["observed_base_rows"], r["observed_outline_rows"]), (2, 3, 1))
        self.assertAlmostEqual(r["max_discarded_source_fraction"], 0.5/9.5)
        self.assertEqual(r["source_vertices_over_four"], 1)
        self.assertEqual(original, (self.src, self.out))

    def test_every_copy_checked(self):
        self.rows[-1]["position"][0] = 0.125
        self.rows[1]["position"][2] = 2.0
        r = self.check(limit=1)
        self.assertEqual(r["issues"], {"position": 2})
        self.assertEqual(r["mismatched_observed_rows"], 2)
        self.assertEqual(len(r["examples"]), 1)
        self.assertEqual(r["max_error"]["position"], 0.125)

    def test_zero_outline_offset_still_requires_both_layers(self):
        self.src["vertices"][0]["outline_offset"] = [0, 0, 0]
        self.rows[1]["position"][2] = 2
        self.assertTrue(self.check()["passed"])
        del self.rows[2:]
        self.assertEqual(self.check()["issues"], {"missing_base": 1})
        self.rows.clear()
        self.assertEqual(self.check()["issues"], {"missing_base": 2, "missing_outline": 1})

    def test_missing_unknown_unexpected(self):
        self.rows[1]["source_id"] = 9
        self.rows[0]["shell"] = True
        self.assertEqual(self.check()["issues"], {"missing_base": 1, "missing_outline": 1,
                                                  "unknown_vertex": 1, "unexpected_outline": 1})

    def test_truncated_palette_identity(self):
        # Simulate a decoder that used an 8-bit index for palette entry 300.
        self.rows[0]["weights"] = {f"joint_{300 & 255}": 1}
        r = self.check()
        self.assertFalse(r["passed"])
        self.assertEqual(r["issues"], {"unexpected_bones": 1, "weight": 1})
        self.assertEqual(r["max_error"]["weight"], 1)

    def test_tiny_extra_weight_and_zero_padding(self):
        self.rows[-1]["weights"]["helper"] = 0.0
        self.assertTrue(self.check()["passed"])
        self.rows[-1]["weights"]["helper"] = 1e-9
        self.assertEqual(self.check()["issues"], {"too_many_influences": 1, "unexpected_bones": 1})

    def test_quantized_values_and_unrepaired_sum(self):
        self.src["vertices"][1]["weights"] = {"x": 0.5, "y": 0.5}
        self.rows[0]["weights"] = {"x": 127/255, "y": 128/255}
        self.assertEqual(self.check()["issues"], {"weight": 1})
        self.assertTrue(self.check(weight_tol=2/255)["passed"])
        self.rows[0]["weights"]["x"] = 128/255
        self.assertEqual(self.check(weight_tol=2/255)["issues"], {"weight_sum": 1})
        self.rows[0]["weights"] = {}
        self.assertIn("unweighted", self.check()["issues"])

    def test_stable_cutoff_tie(self):
        self.src["vertices"][1]["weights"] = {k: 0.2 for k in "zyxwv"}
        self.rows[0]["weights"] = {k: 0.25 for k in "wxyz"}
        self.assertTrue(self.check()["passed"])

    def test_bad_input(self):
        for field, value in [("source_id", -1), ("source_id", True), ("weights", {"x": -1}),
                             ("weights", {"x": float("nan")}), ("position", [0, 1]),
                             ("position", [0, 1, float("inf")]), ("shell", 1), ("piece", "")]:
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                src, out = sample()
                out["vertices"][0][field] = value
                skin_audit.audit(src, out)
        self.src["vertices"].append(self.src["vertices"][0])
        with self.assertRaises(ValueError):
            self.check()

    def test_cli_exit_codes_and_report(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            a, b, report = (root / name for name in ("source.json", "observed.json", "report.json"))
            a.write_text(json.dumps(self.src), encoding="utf-8-sig")
            b.write_text(json.dumps(self.out), encoding="utf-8")

            def run(*args):
                return subprocess.run([sys.executable, "-B", skin_audit.__file__, str(a), str(b), *args],
                                      capture_output=True, text=True)

            ok = run()
            self.assertEqual(ok.returncode, 0, ok.stderr)
            self.assertTrue(json.loads(ok.stdout)["passed"])
            self.rows[0]["position"][0] += 0.01
            b.write_text(json.dumps(self.out), encoding="utf-8")
            self.assertEqual(run("--output", str(report)).returncode, 1)
            self.assertEqual(json.loads(report.read_text(encoding="utf-8"))["issues"], {"position": 1})
            self.assertEqual(run("--position-tol", "0.02").returncode, 0)
            self.assertEqual(run("--weight-tol", "nan").returncode, 2)
            self.assertEqual(run("--sum-tol", "-1").returncode, 2)
            self.assertEqual(run("--output", str(a)).returncode, 2)
            b.write_text('{"vertices":[],"vertices":[]}', encoding="utf-8")
            self.assertEqual(run().returncode, 2)
            b.unlink()
            self.assertEqual(run().returncode, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
