"""Synthetic, offline regression suite. Uses no customer drawings or scan data."""
from base64 import b64decode
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import pymupdf as pdf

SCRIPTS = Path(__file__).resolve().parents[1]/"einscan-rigil/skills/rigil-inspection/scripts"
sys.path.insert(0, str(SCRIPTS))
from industrial_data import load_job, measurement
from industrial_example import coupon
from industrial_panels import build_panels
from industrial_pdf import plan
from industrial_report import export


def row(**fields):
    return measurement(dict(dict(tag="X01", feature="Span", nominal=1, unit="in", values=[1]), **fields))


class Rules(unittest.TestCase):
    def test_limits_before_rounding(self):
        m = row(tolerance=.01, values=[.99, 1.01, .9899999, 1.0100001])
        self.assertEqual([v["violation"] for v in m["readings"]], ["", "", "low", "high"])
        self.assertEqual(m["readings"][2]["value"], "0.9900")
        self.assertTrue(m["callout"])

    def test_signed_deviation_from_nominal(self):
        m = row(nominal=4.21875, tolerance=.03125, values=[4.23645, 4.21875])
        self.assertEqual([v["deviation"] for v in m["readings"]], ["+0.0177", "0.0000"])
        self.assertEqual(m["nominal"], "4.21875 ± 0.03125")
        self.assertFalse(m["callout"])

    def test_angles_and_one_sided_limit(self):
        m = row(nominal=0, unit="deg", upper_limit=.1, values=[.1055, -.5])
        self.assertEqual(m["readings"][0]["deviation"], "+0.106°")
        self.assertEqual(m["readings"][1]["violation"], "")

    def test_reference_and_nulls(self):
        m = row(reference=True, values=[None, 42])
        self.assertTrue(m["missing"])
        self.assertFalse(m["callout"])
        self.assertEqual([v["tag"] for v in m["readings"]], ["X01.1", "X01.2"])
        self.assertEqual(m["readings"][0]["deviation"], "—")
        self.assertEqual(row(values=[])["readings"][0]["tag"], "X01")

    def test_asymmetric_metric_and_explicit_focus(self):
        m = row(unit="mm", minus=.2, plus=.1, values=[.8, 1.1], callout="Check seating.")
        self.assertEqual(m["nominal"], "1.0000 +0.1000 / -0.2000")
        self.assertEqual(m["callout"], "Check seating.")
        self.assertFalse(any(v["violation"] for v in m["readings"]))

    def test_offset_zone(self):
        for lo, hi, sign in [(20.01, 20.03, "+0.0200"), (19.97, 19.99, "-0.0200")]:
            m = row(unit="mm", nominal=20, lower_limit=lo, upper_limit=hi, values=[(lo+hi)/2])
            self.assertFalse(m["callout"])
            self.assertIn(" to ", m["nominal"])
            self.assertEqual(sign, m["readings"][0]["deviation"])

    def test_invalid_limits_or_data(self):
        for changes in [dict(tag="A.1"), dict(unit="cm"), dict(nominal=float("nan")), dict(values=[float("inf")]),
                        dict(plus=.2), dict(reference=True, lower_limit=0), dict(tolerance=-1),
                        dict(tolerance=.1, upper_limit=2), dict(lower_limit=2, upper_limit=1)]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                row(**changes)


class Export(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.root = Path(cls.tmp.name)
        cls.fixture = coupon(cls.root/"assets")
        cls.original = json.loads(cls.fixture.read_text(encoding="utf-8"))

    def setUp(self):
        self.data = deepcopy(self.original)

    def source(self):
        src = self.fixture.with_name("trial.json")
        src.write_text(json.dumps(self.data), encoding="utf-8")
        return src

    def test_two_fresh_processes_and_html_pdf_equality(self):
        pairs = []
        for i in (11, 62):
            folder = self.root/f"fresh-{i}"
            cmd = [sys.executable, "-B", str(SCRIPTS/"rigil.py"), "report",
                   "--job", str(self.fixture), "--output", str(folder)]
            subprocess.run(cmd, check=True, capture_output=True, cwd=self.root, env=dict(os.environ, PYTHONHASHSEED=str(i)))
            pairs.append({p.suffix: p.read_bytes() for p in folder.iterdir()})
        self.assertEqual(pairs[0], pairs[1])
        html = pairs[0][".html"].decode()
        data = json.JSONDecoder().raw_decode(html.split("const report = ", 1)[1])[0]
        self.assertEqual(b64decode(data["pdf"].split(",")[1]), pairs[0][".pdf"])
        self.assertEqual(data["format"], "rigil-industrial-v1")
        self.assertIn('data-tag="D03.2"', data["components"][0]["scans"][0]["svg"])
        with pdf.open("pdf", pairs[0][".pdf"]) as doc:
            self.assertEqual(len(doc), 5)
            self.assertEqual(len(doc[0].get_links()), 0)
            self.assertIn("D03.2", doc[2].get_text())
            self.assertIn("+0.0080", doc[3].get_text())
            self.assertTrue(all(a["page"] == 4 for a in doc[3].get_links() if a["from"].y0 in range(88, 90)))
            self.assertIn("D03.2", doc[4].get_text())
            self.assertIn(3, [a["page"] for a in doc[4].get_links()])

    def test_safe_markup_and_output_guard(self):
        self.data["name"] = "</script><b>Test</b>"
        self.data["scan_id"] = "never-display"
        self.data.pop("points")
        out = self.root/"safe"
        first = export(self.source(), out)
        self.assertEqual(export(self.source(), out), first)
        web = next(out.glob("*.html")).read_text(encoding="utf-8")
        self.assertNotIn("</script><b>Test", web)
        self.assertNotIn("never-display", web)
        self.data["report_revision"] = "3"
        with self.assertRaises(ValueError):
            export(self.source(), out)
        self.assertEqual(web, next(out.glob("*.html")).read_text(encoding="utf-8"))

    def test_outside_job_assets_rejected(self):
        (self.root/"other.png").write_bytes((self.fixture.parent/"front.png").read_bytes())
        self.data["logo"] = "../other.png"
        with self.assertRaises(ValueError):
            load_job(self.source())

    def test_duplicate_tag_and_mixed_units_rejected(self):
        self.data["components"][0]["measurements"][0]["unit"] = "mm"
        with self.assertRaises(ValueError):
            load_job(self.source())
        self.data = deepcopy(self.original)
        self.data["components"].append(self.data["components"][0])
        with self.assertRaises(ValueError):
            load_job(self.source())

    def test_unknown_incomplete_and_offscreen_labels(self):
        for change in ("unknown", "missing", "offscreen", "no_scan_label", "zero_span"):
            c = deepcopy(load_job(self.fixture)["components"][0])
            dims = c["scans"][0]["dimensions"]
            if change == "unknown":
                dims[0]["tag"] = "X"
            if change == "missing":
                c["drawing"]["tags"].pop()
            if change == "offscreen":
                dims[0]["label"] = [1.01, .4]
            if change == "no_scan_label":
                dims.pop()
            if change == "zero_span":
                dims[0]["a"] = dims[0]["b"]
            with self.subTest(change=change), self.assertRaises(ValueError):
                build_panels(c)

    def test_overflow_pages_and_target_links(self):
        c = self.data["components"][0]
        c["measurements"], c["drawing"]["tags"], c["scans"][0]["dimensions"] = [], [], []
        for j in range(35):
            tag = f"K{j:02d}"
            c["measurements"].append(dict(tag=tag, feature="Position", unit="mm", nominal=10, values=[None], callout="Check datum."))
            c["drawing"]["tags"].append(dict(tag=tag, x=.12+(j%7)*.125, y=.15+(j//7)*.16))
        self.data.pop("points")
        out = self.root/"long"
        export(self.source(), out)
        spec = plan(load_job(self.source()))
        with pdf.open(next(out.glob("*.pdf"))) as doc:
            self.assertEqual(sum(kind == "summary" for kind, _, _ in spec["pages"]), 4)
            self.assertEqual(sum(kind == "table" for kind, _, _ in spec["pages"]), 2)
            for tag, target in spec["targets"].items():
                self.assertIn(tag, doc[target-1].get_text())
            self.assertEqual(spec["views"][0], 9)
            self.assertEqual(spec["first"][0], 7)

    def test_more_than_four_components_and_empty_summary(self):
        job = load_job(self.fixture)
        c = job["components"][0]
        job["components"] = [deepcopy(c) for _ in range(5)]
        for j, item in enumerate(job["components"]):
            item["measurements"] = [row(tag=f"R{j}", values=[0])]
        spec = plan(job)
        self.assertEqual(spec["summary"], 4)
        self.assertEqual(spec["pages"][3][2], [])
        self.assertEqual(spec["targets"]["R4"], 9)
        self.assertEqual(spec["views"][4], 14)


if __name__ == "__main__":
    unittest.main()
