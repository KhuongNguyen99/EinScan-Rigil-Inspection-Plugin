"""Offline export checks using unrelated synthetic jobs and tiny blank panels."""
from base64 import b64decode
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

import pymupdf as pdf

SCRIPTS = Path(__file__).resolve().parents[1] / "einscan-rigil/skills/rigil-inspection/scripts"
sys.path.insert(0, str(SCRIPTS))
import report_template
from industrial_report import export


def component(name, tag, unit, values, views=1):
    row = dict(tag=tag, feature="Seat angle" if unit == "deg" else "Slot width",
               nominal=5, tolerance=.1, unit=unit, values=values)
    locations = [tag if len(values) == 1 else f"{tag}.{i}"
                 for i, v in enumerate(values, 1) if v is not None]
    groups = [locations]
    if views > 1:
        # One location only on the last projection, another on both first and last.
        groups = [locations[:-1][i::views-1] for i in range(views-1)]
        groups.append([locations[-1], locations[0]])
    scans = []
    for i, group in enumerate(groups, 1):
        dims = []
        for j, location in enumerate(group):
            x, y = (j % 4 + .5) / 4, (j // 4 + .5) / 4
            dims.append(dict(tag=location, a=[x+.05, y+.05], label=[x, y]))
        scans.append(dict(title=f"Side {i}", image="scan.png", dimensions=dims))
    drawing = dict(image="sheet.png", tags=[dict(tag=tag, x=.5, y=.5)])
    return dict(name=name, part=f"FX{tag}", revision="C", measurements=[row],
                drawing=drawing, scans=scans)


def pages(doc, section):
    return [doc[num-1] for _, title, num in doc.get_toc() if title.startswith(section)]


def center(word):
    return pdf.Point((word[0]+word[2])/2, (word[1]+word[3])/2)


class Generality(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        panel = pdf.Pixmap(pdf.csRGB, pdf.IRect(0, 0, 96, 64), 0)
        for file, shade in [("sheet.png", 255), ("scan.png", 234)]:
            panel.clear_with(shade)
            panel.save(self.root / file)

    def pair(self, components, folder="export"):
        source = self.root / "job.json"
        job = dict(part="NX473", name="Indexing fixture", revision="G", components=components)
        source.write_text(json.dumps(job), encoding="utf-8")
        output = self.root / folder
        export(source, output)
        html = next(output.glob("*.html")).read_text(encoding="utf-8")
        data = json.JSONDecoder().raw_decode(html.split("const report = ", 1)[1])[0]
        contents = next(output.glob("*.pdf")).read_bytes()
        self.assertEqual(b64decode(data["pdf"].split(",", 1)[1]), contents)
        return data, pdf.open("pdf", contents)

    def test_private_recovery_only_fills_reviewed_supported_locations(self):
        item = component("Shaft", "X8", "mm", [5.01, 5.2, None, None])
        # Toggle the second location to a blank but retain its scan leader.
        item["measurements"][0]["values"][1] = None
        step = self.root/"as-built.step"
        step.write_bytes(b"synthetic step digest fixture")
        checks = [dict(tag="X8."+str(i), value=val, unit="mm", part=item["part"],
                       revision=item["revision"], reason="" if val else "Unseen",
                       features=["wall"], spread=.001, max_spread=.02)
                  for i, val in enumerate([5.2, None, 5.05], 2)]
        evidence = dict(format="rigil-as-built-v1", scan_sha256="1"*64,
                        step_sha256=sha256(step.read_bytes()).hexdigest(),
                        features={"wall": {"fits": [{}, {}, {}], "step_face": 1, "evidence": "private-crop-note"}},
                        checks=checks)
        file = self.root/"evidence.json"
        file.write_text(json.dumps(evidence), encoding="utf-8")
        spec = dict(file=file.name, sha256=sha256(file.read_bytes()).hexdigest(),
                    scan_sha256="1"*64, reviewed=["X8.2"])
        job = dict(part=item["part"], revision="C", name="Shaft", components=[item], reconstruction=spec)
        def render():
            src = self.root/"job.json"
            src.write_text(json.dumps(job), encoding="utf-8")
            export(src, self.root/"result")
        render()
        html = next((self.root/"result").glob("*.html")).read_text(encoding="utf-8")
        report = json.JSONDecoder().raw_decode(html.split("const report = ", 1)[1])[0]
        rows = report["components"][0]["measurements"][0]["readings"]
        self.assertEqual([r["value"] for r in rows], ["5.0100", "5.2000", "—", "—"])
        self.assertEqual(rows[1]["deviation"], "+0.2000")
        self.assertTrue(rows[1]["violation"])
        self.assertNotIn("private-crop-note", html)
        self.assertNotIn(spec["sha256"], html)
        with pdf.open(next((self.root/"result").glob("*.pdf"))) as doc:
            self.assertIn("5.2000", pages(doc, "Measurements /")[0].get_text())
        for wrong in [dict(reviewed=["X8.3"]), dict(reviewed=["X8.8"]),
                      dict(scan_sha256="2"*64), dict(sha256="3"*64)]:
            with self.subTest(wrong=wrong), patch.dict(spec, wrong), self.assertRaises(ValueError):
                render()
        with patch.dict(item, {"revision": "F"}), self.assertRaisesRegex(ValueError, "revision"):
            render()
        with patch.dict(item["measurements"][0], {"values": [5.01, 5.00, None, None]}), self.assertRaisesRegex(ValueError, "blank"):
            render()
        step.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "model changed"):
            render()

    def assert_location_links(self, section, targets):
        for p in section:
            links = p.get_links()
            for word in p.get_text("words"):
                if word[4] in targets:
                    hits = [a["page"] for a in links if center(word) in a["from"]]
                    self.assertEqual(hits, [targets[word[4]]], f"page {p.number+1}, {word[4]}")

    def test_repeated_locations_paginate_and_link_to_their_first_projection(self):
        for tag, count, unit, views in [("P7", 27, "mm", 3), ("Bx_4", 33, "in", 5)]:
            with self.subTest(tag=tag):
                item = component("Guide track", tag, unit, [5.01] * (count-1) + [5.2], views)
                expected = [f"{tag}.{j}" for j in range(1, count+1)]
                data, doc = self.pair([item], tag)
                with doc:
                    rows = data["components"][0]["measurements"]
                    self.assertEqual(len(rows), 1)
                    self.assertTrue(rows[0]["callout"])
                    self.assertEqual([v["tag"] for v in rows[0]["readings"]], expected)
                    summaries = pages(doc, "Measurement summary")
                    tables = pages(doc, "Measurements /")
                    projections = pages(doc, "Drawing & scan /")
                    self.assertGreaterEqual(len(summaries), 2)
                    self.assertGreaterEqual(len(tables), 2 if count == 33 else 1)
                    self.assertGreaterEqual(len(projections), (views+1)//2)
                    for section in (summaries, tables):
                        printed = [w[4] for p in section for w in p.get_text("words")
                                   if w[4].startswith(tag + ".")]
                        self.assertEqual(printed, expected)
                    # Read the actual right-hand projection, excluding the drawing
                    # and the footer register, which can list other locations.
                    first = {}
                    for p in projections:
                        for word in p.get_text("words", clip=pdf.Rect(398, 120, 758, 510)):
                            if word[4] in expected:
                                first.setdefault(word[4], p.number)
                    self.assertEqual(set(first), set(expected))
                    self.assertEqual(first[expected[0]], projections[0].number)
                    self.assertGreater(first[expected[-1]], projections[0].number)
                    self.assert_location_links(tables, first)
                    table_for = {w[4]: p.number for p in tables for w in p.get_text("words")
                                 if w[4] in first}
                    self.assert_location_links(summaries + projections, table_for)

    def test_partial_readings_color_only_the_null_drawing_marker_gray(self):
        item = component("Stop collar", "K8", "deg", [5.25, None, 4.99])
        colors = {"K8.1": "#FFEE83", "K8.2": "#45494D", "K8.3": "#FFEE83"}
        item["drawing"]["tags"] = [dict(tag=t, x=x, y=.5) for t, x in zip(colors, [.2, .5, .8])]
        data, doc = self.pair([item])
        with doc:
            self.assertTrue(data["partial"])
            svg = ElementTree.fromstring(data["components"][0]["drawing"]["svg"])
            self.assertEqual({g.get("data-tag"): g.find("{*}rect").get("fill")
                              for g in svg.findall(".//{*}g[@data-tag]")}, colors)
            page = pages(doc, "Drawing & scan /")[0]
            fills = [d for d in page.get_drawings() if d["fill"]]
            badges = {}
            for word in page.get_text("words", clip=pdf.Rect(34, 121, 375, 507)):
                if word[4] in colors:
                    color = next(d["fill"] for d in fills if center(word) in d["rect"])
                    badges[word[4]] = "#" + bytes(round(c*255) for c in color).hex().upper()
            self.assertEqual(badges, colors)

    def test_location_only_drawing_must_include_all_siblings(self):
        item = component("Flange ring", "Q", "mm", [5, None, 5])
        for omitted in ("Q.2", "Q.3"):
            with self.subTest(omitted=omitted):
                item["drawing"]["tags"] = [dict(tag=f"Q.{n}", x=.25*n, y=.5)
                                           for n in range(1, 4) if f"Q.{n}" != omitted]
                with self.assertRaisesRegex(ValueError, "Missing drawing tags"):
                    self.pair([item], omitted)
                self.assertFalse((self.root / omitted).exists())

    def test_five_components_without_optional_metadata(self):
        items = [component(name, tag, unit, [5] * n) for name, tag, unit, n in [
            ("Split guide", "T4", "in", 1), ("Idler arm", "k9_a", "deg", 2),
            ("Retaining tab", "V-8", "in", 3), ("Guard", "Q", "in", 1),
            ("Datum key", "LM02", "deg", 4)]]
        data, doc = self.pair(items)
        with doc:
            for key in ("date", "inspector", "project", "company", "logo", "model"):
                self.assertFalse(data.get(key))
            self.assertEqual(data["report_revision"], "1")
            indexes = pages(doc, "Component index")
            self.assertEqual(len(indexes), 2)
            self.assertIn("No callouts", pages(doc, "Measurement summary")[0].get_text())
            tables, views = pages(doc, "Measurements /"), pages(doc, "Drawing & scan /")
            for i, (item, emitted, table, view) in enumerate(zip(items, data["components"], tables, views, strict=True)):
                for key in ("part", "name"):
                    self.assertEqual(emitted[key], item[key])
                    for p in (indexes[i//4], table, view):
                        self.assertIn(item[key], p.get_text().replace("\u2010", "-"))
                self.assertEqual(emitted["measurements"][0]["tag"], item["measurements"][0]["tag"])
            self.assertNotIn("DEMO-", "".join(p.get_text() for p in doc))

    def test_builtin_font_missing_values_are_dashes(self):
        item = component("Bushing", "Z3", "mm", [None])
        with patch.object(report_template, "FONT_DIR", self.root / "empty-fonts"):
            report_template.font.cache_clear()
            try:
                data, doc = self.pair([item])
            finally:
                report_template.font.cache_clear()
        with doc:
            reading = data["components"][0]["measurements"][0]["readings"][0]
            table = pages(doc, "Measurements /")[0]
            words = [w[4] for w in table.get_text("words", clip=pdf.Rect(475, 142, 755, 567))]
            self.assertEqual(len(words), 2)
            for mark in [*words, reading["value"], reading["deviation"]]:
                self.assertIn(mark, ("-", "\u2014"))
            self.assertNotIn("\u00b7", "".join(p.get_text() for p in doc))


if __name__ == "__main__":
    unittest.main()
