"""Offline, synthetic scan-to-CAD checks. No inspection engine or customer inputs."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "einscan-rigil/skills/rigil-inspection/scripts"
sys.path.insert(0, str(SCRIPTS))

try:
    import numpy as np
    import scipy
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_Reader
except ImportError as exc:
    unavailable = f"Reconstruction runtime unavailable: {exc}"
else:
    unavailable = ""
    from reconstruct import build


def write_json(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ply(path, xyz):
    n = len(xyz)
    header = ("ply\nformat binary_little_endian 1.0\n"
              f"comment scanner XYZ millimeters; measured first {n}\n"
              f"element vertex {n}\nproperty float x\nproperty float y\nproperty float z\n"
              "end_header\n")
    path.write_bytes(header.encode("ascii") + np.ascontiguousarray(xyz, "<f4").tobytes())


def wall(x, radius, sweep=360):
    a, z = np.meshgrid(np.deg2rad(np.linspace(0, sweep, 64, endpoint=False)),
                       np.linspace(-9, 9, 21))
    return np.column_stack((x + radius*np.cos(a.ravel()), radius*np.sin(a.ravel()), z.ravel()))


@unittest.skipIf(unavailable, unavailable)
class Reconstruction(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.review = self.root / "outputs/drawing-review/trial"
        self.review.mkdir(parents=True)
        self.drawing = self.root / "inputs/drawings/fixture.dxf"
        self.drawing.parent.mkdir(parents=True)
        self.cloud = self.review / "S735.ply"
        self.plan = self.root / "plan.json"
        # The control dimensions deliberately differ from the simulated as-built geometry.
        self.nominal = "10.0"
        y, z = np.meshgrid(np.linspace(-14, 14, 31), np.linspace(-10, 10, 31))
        side = np.column_stack((np.zeros(y.size), y.ravel(), z.ravel()))
        self.points = {"near": side + [-17, 0, 0], "far": side + [46.5, 0, 0],
                       "top": side[:, [1, 0, 2]] + [0, 16, 0],
                       "left": wall(0, 4.4, 300), "right": wall(25.4, 4.85)}
        self.checks = []
        self.add("A1", "diameter", ["left"])
        self.add("A2", "plane_spacing", ["near", "far"], "in")
        self.add("A3", "plane_angle", ["near", "top"], "deg")
        self.add("A4", "plane_angle", ["near", "far"], "deg")
        self.add("A5", "axis_offset", ["left", "near"])
        self.add("A6", "axis_spacing", ["left", "right"])

    def add(self, tag, kind, features, unit="mm", **kw):
        self.checks.append(dict(part="Fixture", tag=tag, kind=kind,
                                features=features, handle=f"{100+len(self.checks):X}",
                                unit=unit, max_spread=.06, **kw))

    def prepare(self, rotation=None, translation=0):
        if rotation is None:
            rotation = np.eye(3)
        features, offset = {}, 0
        for key, xyz in self.points.items():
            feature = dict(kind="plane", indices=list(range(offset, offset + len(xyz))),
                           max_rms_mm=.025, min_span_mm=1.5, evidence=f"Observed patch {key}")
            if key in ("left", "right"):
                feature.update(kind="cylinder", axis_seed=rotation[:, 2].tolist())
            features[key] = feature
            offset += len(xyz)
        xyz = np.vstack(list(self.points.values())) @ rotation.T + translation
        ply(self.cloud, xyz)
        entities = [dict(handle="REV", kind="TEXT", layout="Model", text="C")]
        entities.extend(dict(handle=row["handle"], kind="DIMENSION", layout="Model",
                             text=self.nominal) for row in self.checks)
        # review.json is the pre-extracted DXF index. Only its digest requires a file.
        self.drawing.write_text(json.dumps(entities), encoding="ascii")
        drawing = dict(file=self.drawing.name, sha256=digest(self.drawing))
        scan = dict(file=self.cloud.name, sha256=digest(self.cloud), units="mm", count=len(xyz),
                    input_sha256="1"*64, bounds=[xyz.min(axis=0).tolist(), xyz.max(axis=0).tolist()])
        write_json(self.review/"review.json",
                   dict(state="Pending feature identification", scans={"S735": scan},
                        drawings=[dict(drawing, entities=entities)]))
        return dict(scan="S735", scan_sha256=scan["sha256"], features=features,
                    drawings={"Fixture": dict(drawing, revision="C", revision_handle="REV")},
                    checks=deepcopy(self.checks))

    def run_build(self, plan, folder="cad"):
        write_json(self.plan, plan)
        output = self.root / folder
        build(self.root, self.review, self.plan, output)
        record = json.loads((output/"evidence.json").read_text(encoding="utf-8"))
        self.assertEqual(record["scan_sha256"], digest(self.cloud))
        self.assertTrue(set(plan["features"]).issubset(record["features"]))
        self.assertEqual(len(record["checks"]), len(plan["checks"]))
        by_tag = {c["tag"]: c for c in record["checks"]}
        for row in plan["checks"]:
            self.assertEqual(by_tag[row["tag"]]["part"], row["part"])
            self.assertEqual(by_tag[row["tag"]]["revision"], "C")
            self.assertEqual(by_tag[row["tag"]]["unit"], row["unit"])
        return by_tag

    def test_recovered_dimensions_and_step_readback(self):
        plan = self.prepare()
        result = self.run_build(plan)
        self.assertEqual(result, self.run_build(plan, "repeat"))
        for filename in ("as-built.step", "evidence.json"):
            self.assertEqual(digest(self.root/"cad"/filename), digest(self.root/"repeat"/filename))
        for tag, expected in zip(("A1", "A2", "A3", "A4", "A5", "A6"),
                                 (8.8, 2.5, 90, 0, 17, 25.4)):
            with self.subTest(tag=tag):
                self.assertAlmostEqual(result[tag]["value"], expected, places=4)
        reader = STEPControl_Reader()
        self.assertEqual(reader.ReadFile(str(self.root/"cad/as-built.step")), IFSelect_RetDone)
        self.assertGreater(reader.TransferRoots(), 0)
        self.assertFalse(reader.OneShape().IsNull())

    def test_pose_and_nominal_cannot_set_the_reading(self):
        first = self.run_build(self.prepare())
        self.nominal = "27.9"
        rotation = np.array([[.8, 0, .6], [0, 1, 0], [-.6, 0, .8]])
        second = self.run_build(self.prepare(rotation, [34, -16, 9]), "rotated")
        for tag, row in first.items():
            self.assertAlmostEqual(row["value"], second[tag]["value"], places=4)

    def test_hidden_side_short_arc_and_explicit_gap_stay_empty(self):
        self.points["far"] = np.empty((0, 3))
        self.points["right"] = wall(25.4, 4.85, 12)
        self.add("Q1", "diameter", ["right"])
        self.add("Q2", "unmeasured", [], reason="No observed internal step")
        rows = self.run_build(self.prepare())
        self.assertAlmostEqual(rows["A1"]["value"], 8.8, places=4)
        for tag in ("A2", "A4", "A6", "Q1", "Q2"):
            with self.subTest(tag=tag):
                self.assertIsNone(rows[tag]["value"])
                self.assertTrue(rows[tag]["reason"].strip())

    def test_a_second_feature_requires_independent_support(self):
        plan = self.prepare()
        plan["features"]["right"]["indices"] = plan["features"]["left"]["indices"]
        row = self.run_build(plan)["A6"]
        self.assertIsNone(row["value"])
        self.assertTrue(row["reason"].strip())

    def test_ring_on_a_face_cannot_supply_a_bore_wall(self):
        self.add("K7", "diameter", ["right"])
        z = self.points["right"][:, 2]
        for case, levels in (("one_rim", 0), ("two_rims", np.where(z < 0, -9, 9))):
            with self.subTest(case=case):
                z[:] = levels
                rows = self.run_build(self.prepare(), case)
                for tag in ("K7", "A6"):
                    self.assertIsNone(rows[tag]["value"])
                    self.assertTrue(rows[tag]["reason"].strip())

    def test_isolated_outliers_cannot_turn_a_thin_line_into_a_datum(self):
        far = self.points["far"]
        far[:, 1] *= .004
        far[::125, 1] = 9
        rows = self.run_build(self.prepare())
        for tag in ("A2", "A4"):
            self.assertIsNone(rows[tag]["value"])
            self.assertTrue(rows[tag]["reason"].strip())

    def test_plane_angle_is_fitted_without_enforcing_parallelism(self):
        self.points["far"][:, 0] += np.tan(np.deg2rad(3)) * self.points["far"][:, 1]
        rows = self.run_build(self.prepare())
        self.assertAlmostEqual(rows["A4"]["value"], 3, places=4)
        self.assertIsNone(rows["A2"]["value"])
        self.assertTrue(rows["A2"]["reason"].strip())

    def test_axis_spacing_requires_common_measured_depth(self):
        self.points["right"][:, 2] += 40
        self.add("K3.1", "diameter", ["left"])
        self.add("K3.2", "diameter", ["right"])
        rows = self.run_build(self.prepare())
        self.assertAlmostEqual(rows["K3.1"]["value"], 8.8, places=4)
        self.assertAlmostEqual(rows["K3.2"]["value"], 9.7, places=4)
        self.assertIsNone(rows["A6"]["value"])
        self.assertTrue(rows["A6"]["reason"].strip())

    def test_retried_location_cannot_borrow_the_other_wall(self):
        self.points["right"] = np.empty((0, 3))
        self.add("Z4.1", "diameter", ["left"])
        self.add("Z4.2", "diameter", ["right"])
        plan = self.prepare()
        plan["checks"][-1]["handle"] = plan["checks"][-2]["handle"]
        rows = self.run_build(plan)
        self.assertAlmostEqual(rows["Z4.1"]["value"], 8.8, places=4)
        self.assertIsNone(rows["Z4.2"]["value"])
        self.assertTrue(rows["Z4.2"]["reason"].strip())

    def test_same_wall_cannot_count_as_two_holes_under_a_shared_leader(self):
        self.add("X9.1", "diameter", ["left"])
        self.add("X9.2", "diameter", ["copy"])
        plan = self.prepare()
        plan["features"]["copy"] = deepcopy(plan["features"]["left"])
        plan["features"]["copy"]["indices"].reverse()
        plan["checks"][-1]["handle"] = plan["checks"][-2]["handle"]
        rows = self.run_build(plan)
        self.assertAlmostEqual(rows["X9.1"]["value"], 8.8, places=4)
        self.assertIsNone(rows["X9.2"]["value"])
        self.assertTrue(rows["X9.2"]["reason"].strip())

    def test_modified_masks_and_interpolated_points_are_rejected(self):
        plan = self.prepare()
        feature = plan["features"]["left"]
        mask = self.root/"wall.npy"
        np.save(mask, np.array(feature["indices"], dtype=np.int64))
        feature.update(indices=mask.name, indices_sha256=digest(mask))
        result = self.run_build(plan)
        self.assertAlmostEqual(result["A1"]["value"], 8.8, places=4)
        np.save(mask, np.array([1, 2, 3], dtype=np.int64))
        with self.assertRaises(ValueError):
            self.run_build(plan, "changed")

        # The PLY in this second package has a valid digest but contains repairs.
        plan = self.prepare()
        review_path = self.review/"review.json"
        review = json.loads(review_path.read_text(encoding="utf-8"))
        scan = review["scans"][plan["scan"]]
        self.cloud.write_bytes(self.cloud.read_bytes().replace(
            f"measured first {scan['count']}".encode(), b"measured first 0", 1))
        scan["sha256"] = plan["scan_sha256"] = digest(self.cloud)
        write_json(review_path, review)
        with self.assertRaises(ValueError):
            self.run_build(plan, "repaired")

    def test_invalid_identity_or_data_is_rejected_before_export(self):
        for failure in ("stale_scan", "changed_ply", "changed_drawing", "duplicate_tag",
                        "wrong_handle", "wrong_revision"):
            with self.subTest(failure=failure):
                plan = self.prepare()
                if failure == "stale_scan":
                    plan["scan_sha256"] = "0"*64
                elif failure == "changed_ply":
                    self.cloud.write_bytes(self.cloud.read_bytes() + b"x")
                elif failure == "changed_drawing":
                    self.drawing.write_text("revised", encoding="ascii")
                elif failure == "duplicate_tag":
                    plan["checks"][1]["tag"] = plan["checks"][0]["tag"]
                elif failure == "wrong_handle":
                    plan["checks"][0]["handle"] = "DEAD"
                elif failure == "wrong_revision":
                    plan["drawings"]["Fixture"]["revision"] = "D"
                write_json(self.plan, plan)
                with self.assertRaises(ValueError):
                    build(self.root, self.review, self.plan, self.root/failure)
                self.assertFalse((self.root/failure/"evidence.json").exists())


if __name__ == "__main__":
    unittest.main()
