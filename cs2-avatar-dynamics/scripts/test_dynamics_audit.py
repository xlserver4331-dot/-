"""Run with python -B -m unittest discover -s scripts -p test_dynamics_audit.py."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
import json
import math
from pathlib import Path
import unittest
from unittest.mock import patch

if __package__:
    from . import dynamics_audit as da
else:
    import dynamics_audit as da


# Synthetic KV3 subset with deliberately reordered guards on one controller.
PHYS = """
{
    m_nNodeCount = 3
    m_nStaticNodes = 1
    m_CtrlName = ["anchor", "joint_a", "joint_b",]
    m_JiggleBones = [
        {
            m_nNode = 1
            m_nJiggleParent = 4294967295
            m_jiggleBone = {
                m_nFlags = 817
                m_flLength = 3.2
                m_flTipMass = 0.417296
                m_flYawStiffness = 169.611707
                m_flPitchStiffness = 169.611707
                m_flYawDamping = 16.242917
                m_flPitchDamping = 16.242917
                m_flAngleLimit = 0.436332
                m_flRadius0 = 0.4
                m_flRadius1 = 0.4
                m_vPoint0 = [0,0,0]
                m_vPoint1 = [0,3.2,0]
                m_nCollisionMask = 1
            }
        },
        {
            m_nNode = 2
            m_nJiggleParent = 0
            m_jiggleBone = {
                m_nFlags = 33
                m_flLength = 2.4
                m_flTipMass = 0.388933
                m_flYawStiffness = 224.159051
                m_flPitchStiffness = 224.159051
                m_flYawDamping = 18.433455
                m_flPitchDamping = 18.433455
                m_flAngleLimit = 0
                m_flRadius0 = 1
                m_flRadius1 = 1
                m_nCollisionMask = 0
            }
        },
    ]
    m_TaperedCapsuleRigids = [
        { vSphere = [[0,0,0,1],[0,1,0,0.5],] nNode = 0 nCollisionMask = 1 },
    ]
    m_SphereRigids = [
        { vSphere = [0,1,2,0.4] nNode = 0 nCollisionMask = 1 },
        { vSphere = [0,1,0,0.4] nNode = 0 nCollisionMask = 1 },
    ]
}
"""


class DynamicsAuditTests(unittest.TestCase):
    def setUp(self):
        self.source = da.example()
        sphere = dict(parent="anchor", kind="ClothShapeSphere", layer=1, radius=.4)
        self.source["shape_records"] = [
            dict(sphere, a=[0, 1, 0]), dict(sphere, a=[0, 1, 2]),
            dict(parent="anchor", kind="ClothShapeCapsule", layer=1,
                 a=[0, 0, 0], b=[0, 1, 0], radius0=1, radius1=.5),
        ]
        self.export = da.fit(deepcopy(self.source))

    def test_fit_and_scope(self):
        a, b = self.export["segments"]
        self.assertAlmostEqual(a["length"], 3.2)
        self.assertAlmostEqual(a["radius"], .4)
        self.assertAlmostEqual(a["damping"], 16.24291662)
        self.assertTrue(a["has_angle_constraint"])
        self.assertFalse(b["has_angle_constraint"])
        self.assertFalse(b["allow_flex_length"])
        b.pop("angle")  # no numeric constraint is required for this row
        self.export["segments"].reverse()
        result = da.audit(self.source, self.export)
        self.assertEqual(result["status"], "PASS_EXPORT_ONLY")
        self.assertIsNone(result["compiled"])
        self.assertFalse(result["runtime_verified"])

    def test_multiplier_and_zero_radius(self):
        row = self.source["segments"][0]
        row.update(t=.5, curves={"radius": [[0, 0, 0, 1], [1, 1, 1, 0]],
                                   "maxAngleX": [[0, 1, 0, 0], [1, .5, 0, 0]]})
        segment = da.fit(self.source)["segments"][0]
        self.assertAlmostEqual(segment["radius"], .2)
        self.assertAlmostEqual(segment["angle"], 18.75)
        row["t"] = 0
        self.assertEqual(da.fit(self.source)["segments"][0]["radius"], 0)
        row["curves"]["radius"][1][0] = 0
        with self.assertRaisesRegex(ValueError, "times"):
            da.fit(self.source)

    def test_integration_and_motion_modes(self):
        first, second = self.source["segments"]
        first["params"]["stiffness"] = 1
        second["params"]["stiffness"] = 1
        a, b = da.fit(self.source)["segments"]
        self.assertEqual(a["stiffness"], self.export["segments"][0]["stiffness"])
        self.assertGreater(b["stiffness"], self.export["segments"][1]["stiffness"])
        first["params"].update(immobileType=0, gravityFalloff=1)
        changed = da.fit(self.source)["segments"][0]
        self.assertGreater(changed["stiffness"], a["stiffness"])
        self.assertLess(changed["mass"], a["mass"])

    def test_invalid_inputs(self):
        for key, value in (("limitType", 2), ("integrationType", 3), ("maxSquish", .2),
                           ("radius", -.1), ("spring", math.nan), ("pull", True)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                source = deepcopy(self.source)
                source["segments"][0]["params"][key] = value
                da.fit(source)
        self.source["segments"][0]["parent"] = "joint_b"
        with self.assertRaisesRegex(ValueError, "Cyclic"):
            da.fit(self.source)

    def test_manifest_mismatches(self):
        for key, value in (("length", 3.5), ("radius", .2), ("target", "joint_c"),
                           ("source", "strand_b"), ("allow_flex_length", True),
                           ("has_angle_constraint", False), ("angle", 19), ("mass", math.inf),
                           ("contact_mask", 2), ("damping", 99), ("stiffness", 0)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                export = deepcopy(self.export)
                export["segments"][0][key] = value
                da.audit(self.source, export)
        self.export["segments"].pop()
        with self.assertRaises(ValueError):
            da.audit(self.source, self.export)

    def test_phys_and_repeated_guards(self):
        report = da.audit(self.source, self.export, PHYS)
        self.assertEqual(report["status"], "PASS_EXPORT_AND_PHYS")
        self.assertEqual(report["limited"], 1)
        self.assertEqual(report["unlimited"], 1)
        self.assertEqual(report["compiled"], {
            "jiggles": 2, "roots": 1, "verified_parent_links": 2,
            "verified_local_points": 2, "verified_guards": 3,
            "verified_radius_pairs": 1, "inactive_radius_pairs_skipped": 1,
        })
        self.assertFalse(report["runtime_verified"])

    def test_biased_axis(self):
        self.source["segments"][0]["point1"] = [1.92, 2.56, 0]
        export = da.fit(self.source)
        da.audit(self.source, export, PHYS.replace("[0,3.2,0]", "[1.92,2.56,0]"))
        with self.assertRaisesRegex(ValueError, "point1"):
            da.audit(self.source, export, PHYS)

    def test_reject_damaged_phys(self):
        for old, new in (
                ("[0,1,2,0.4]", "[0,1,0,0.4]"), ("[0,1,0,0.5]", "[0,1,0,0.6]"),
                ("m_nFlags = 33", "m_nFlags = 49"), ("817", "785"),
                ("m_nJiggleParent = 0", "m_nJiggleParent = -1"),
                ("m_nCollisionMask = 1", "m_nCollisionMask = 4"),
                ("m_flRadius1 = 0.4", "m_flRadius1 = 0.2"),
                ("m_flLength = 3.2", "m_flLength = 3.1"),
                ("m_nNode = 2", "m_nNode = 1"), ("0.436332", "25"),
                ("0.417296", "0.817296"), ("16.242917", "16.3"),
                ("m_flPitchStiffness = 224.159051", "m_flPitchStiffness = 223"),
                ("m_CtrlName", "m_unknown"), ("m_nNodeCount = 3", "m_nNodeCount = 4"),
                ("m_SphereRigids", "m_missing"), ("joint_a", "joint_b")):
            with self.subTest(old=old), self.assertRaises(ValueError):
                da.audit(self.source, self.export, PHYS.replace(old, new, 1))
        with self.assertRaisesRegex(ValueError, "Expected one"):
            da.audit(self.source, self.export, PHYS + PHYS)

    def test_cli_round_trip_and_errors_without_files(self):
        stdout = StringIO()
        with redirect_stdout(stdout):
            self.assertEqual(da.main(["example"]), 0)
        data = stdout.getvalue()
        out = StringIO()
        with patch.object(Path, "read_text", return_value=data), redirect_stdout(out):
            self.assertEqual(da.main(["fit", "samples.json"]), 0)
        with patch.object(Path, "read_text", side_effect=[PHYS, data, out.getvalue()]):
            report = StringIO()
            with redirect_stdout(report):
                code = da.main(["audit", "samples.json", "export.json", "--phys", "phys.txt"])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(report.getvalue())["status"], "PASS_EXPORT_AND_PHYS")
        with redirect_stderr(StringIO()), patch.object(Path, "read_text", return_value="{}"):
            self.assertEqual(da.main(["fit", "samples.json"]), 1)
            self.assertEqual(da.main(["fit", "samples.json", "-o", "samples.json"]), 1)


if __name__ == "__main__":
    unittest.main()
