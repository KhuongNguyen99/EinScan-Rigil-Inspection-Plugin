"""Synthetic report data for template regression tests. No scanner or customer files."""
from pathlib import Path
import importlib.util
from tempfile import TemporaryDirectory
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "einscan-rigil/skills/rigil-inspection/scripts/report_template.py"
spec = importlib.util.spec_from_file_location("report_template", SCRIPT)
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)


def example(count=2):
    scans = []
    for i in range(count):
        rows = []
        for j, (feature, size, value) in enumerate([
            ("Overall width", 8, 8.0021+i*.001), ("Overall height", 5, 4.9968-i*.001),
            ("Horizontal pitch", 6, 6.0132 if not i else 6.0034), ("Vertical pitch", 3, 2.9991),
            ("Hole diameter", .5, .5065), ("Hole diameter", .5, .5021),
            ("Hole diameter", .5, .4986 if i else .5014), ("Hole diameter", .5, .5052 if i else None)
        ]):
            rows.append(dict(tag=f"D{j+1:02d}", feature=feature, unit="in", nominal=size,
                             summary_group=("Overall dimensions", "Hole spacing", "Hole diameter")[min(2, j//2)],
                             measured=value, lower_limit=size-(.01 if j < 4 else 0),
                             upper_limit=size+(.01 if j < 4 else .0078125)))
        views = [dict(title="Front / overall dimensions and pitch", section="Plate dimensions and hole pattern",
                      tags=["D01", "D02", "D03", "D04"]),
                 dict(title="Front / four mounting holes", section="Plate dimensions and hole pattern",
                      tags=["D05", "D06", "D07", "D08"])]
        scans.append(dict(scan_id=f"T{i+1:03d}", part_number="DEMO-01", revision="A",
                          date="2000-01-01", inspector="Template preview", review_state="Illustration",
                          measurements=rows, views=views))
    return dict(company="Example", parts={"DEMO-01_A": {"name": "Mounting plate (synthetic example)"}}, scans=scans)


class ReportTests(unittest.TestCase):
    def test_reproducible(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"preview.pdf"
            self.assertEqual(report.render(example(), path), 9)
            first = path.read_bytes()
            report.render(example(), path)
            self.assertTrue(first == path.read_bytes(), "PDF bytes changed")

    def test_reference_pagination(self):
        job = example(5)
        for scan in job["scans"]:
            rows, views = [], []
            sample = scan["measurements"][0]
            for i, n in enumerate([7, 6, 8, 3, 1, 1, 6, 6]):
                tags = [f"D{j+1:02d}" for j in range(len(rows), len(rows)+n)]
                rows.extend(dict(sample, tag=t, measured=8.011 if t == "D09" else 8) for t in tags)
                views.append(dict(title=f"View {i+1}", tags=tags))
            scan.update(measurements=rows, views=views)
        layout, toc = report.plan(job)
        self.assertEqual(len(layout), 53)
        self.assertEqual([m[2] for m in toc if m[1].startswith("Scan ")], [4, 14, 24, 34, 44])
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"full.pdf"
            self.assertEqual(report.render(job, path), 53)
            with report.pdf.open(path) as doc:
                self.assertIn("190 checks", doc[2].get_text())
                self.assertIn("p. 53", doc[44].get_text())
                self.assertIn("Measurements", doc[52].get_text())

    def test_highlight_rules(self):
        job = example(1)
        rows = job["scans"][0]["measurements"]
        rows[0].update(measured=8.01)
        rows[1].update(measured=5.0100001)
        rows[2].update(measured=6, callout="Recheck")
        rows[3].update(upper_limit=None)
        rows[4].update(unit="deg", measured=.521)
        rows[5].update(measured=None, reason="Held for engineering review")
        rows[6].update(limit_sensitive=True)
        self.assertEqual([report.measurement(r)["state"] for r in rows], [0, 1, 0, 3, 1, 2, 0, 2])
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"ranges.pdf"
            report.render(job, path)
            with report.pdf.open(path) as doc:
                table = doc[3]
                self.assertIn("No limits", table.get_text())
                self.assertIn("Check with gauge", table.get_text())
                self.assertIn("Held for review", table.get_text())
                pix = table.get_pixmap()
                for y, h, _, row, _ in report.grid_rows(report.plan(job)[0][3]):
                    if row:
                        want = row["tag"] in ("D02", "D03", "D05")
                        for x in (35, 756):
                            r,g,b = pix.pixel(x, int(y+h/2))
                            self.assertEqual(r > 245 and g > 225 and b < 150, want)

    def test_overflow_and_bad_inputs(self):
        job = example(9)
        for i, row in enumerate(job["scans"][0]["measurements"]):
            row["summary_group"] = f"Type {i}"
        layout, _ = report.plan(job)
        self.assertEqual([p["kind"] for p in layout[:5]], ["cover","contents","contents","summary","summary"])
        job["scans"][0]["views"][0]["tags"].append("D02")
        with self.assertRaisesRegex(ValueError, "unique tag"):
            report.plan(job)
        row = example(1)["scans"][0]["measurements"][0]
        with self.assertRaises(ValueError):
            report.measurement(dict(row, measured=float("nan")))
        with self.assertRaises(ValueError):
            report.measurement(dict(row, upper_limit=0))
