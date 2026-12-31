"""Offline package and command contract checks. No inspection engine required."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
from types import SimpleNamespace
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "einscan-rigil"
SCRIPT = PLUGIN / "skills/rigil-inspection/scripts/rigil.py"
spec = importlib.util.spec_from_file_location("rigil", SCRIPT)
rigil = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rigil)


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def options(action="run", **kwargs):
    return SimpleNamespace(**dict(dict(action=action, scans=None, new=False, all=False,
                                       require_ai=False), **kwargs))


class Package(unittest.TestCase):
    def test_hosts_share_one_plugin(self):
        portable = rigil.read(PLUGIN / "plugin.json")
        for folder in (".codex-plugin", ".claude-plugin"):
            host = rigil.read(PLUGIN / folder / "plugin.json")
            self.assertEqual(host["name"], portable["name"])
            self.assertEqual(host["version"], portable["version"])
        codex = rigil.read(ROOT / ".agents/plugins/marketplace.json")
        claude = rigil.read(ROOT / ".claude-plugin/marketplace.json")
        self.assertEqual(codex["name"], claude["name"])
        self.assertEqual(ROOT / codex["plugins"][0]["source"]["path"], PLUGIN)
        self.assertEqual(ROOT / claude["plugins"][0]["source"], PLUGIN)
        skills = list(PLUGIN.glob("skills/*/SKILL.md"))
        self.assertEqual(len(skills), 10)
        for file in skills:
            header = file.read_text(encoding="utf-8").split("---", 2)[1]
            self.assertIn("name: " + file.parent.name + "\n", header)
            self.assertIn("description: ", header)

    def test_html_template(self):
        folder = SCRIPT.parent.parent / "templates"
        rigil.verify_ui(folder)
        html = (folder / "index.html").read_text(encoding="utf-8")
        self.assertIn('data-template="rigil-html-v1"', html)
        self.assertIn('id="summaryDialog"', html)
        self.assertIn('id="inspector"></strong>', html)
        self.assertIn('--flag:#ffee83', (folder / "style.css").read_text(encoding="utf-8"))
        with TemporaryDirectory() as tmp, self.assertRaises(ValueError):
            rigil.verify_ui(Path(tmp))

    def test_private_files_excluded(self):
        for file in PLUGIN.rglob("*"):
            if file.is_file() and "__pycache__" not in file.parts:
                self.assertIn(file.name, {"plugin.json", "openai.yaml", "SKILL.md", "rigil.py", "usb_group.py", "drawing_review.py", "intake.py", "report_template.py", "index.html", "app.js", "style.css",
                    "industrial_data.py", "industrial_pdf.py", "industrial_panels.py", "industrial_report.py",
                    "industrial_example.py", "viewer.html", "viewer.js", "viewer.css", "rules.md",
                    "reconstruct.py", "reconstruction.md"})


class Workflow(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.out = self.root / "outputs"
        self.sid = "S900"
        self.items = {self.sid: dict(state="new", uuid="synthetic")}
        models = self.root / "inputs/3d-models"
        for p in [models / "test.step", self.root / "inputs/drawings/test.dxf"]:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"fixture")
        drawing = patch.object(rigil.intake, "drawings", return_value=([p], []))
        drawing.start()
        self.addCleanup(drawing.stop)
        self.models = models
        fake = {"pipeline": SimpleNamespace(),
                "pipeline.native": SimpleNamespace(discover=None, sha=None),
                "pipeline.reference_paths": SimpleNamespace(model_dir=lambda _: models)}
        mocks = patch.dict(sys.modules, fake)
        mocks.start()
        self.addCleanup(mocks.stop)
        output = contextlib.redirect_stdout(io.StringIO())
        output.__enter__()
        self.addCleanup(output.__exit__, None, None, None)

    def test_empty_workspace(self):
        (self.root / "inputs/projects").mkdir()
        self.assertEqual(rigil.execute(self.root, options("status")), 0)
        self.assertFalse(self.out.exists())

    def test_only_new_by_default(self):
        rows = {"S900": {"state": "new"}, "S901": {"state": "changed"},
                "S902": {"state": "saved"}, "S903": {"state": "blocked"}}
        self.assertEqual(rigil.select(rows, options()), ["S900"])
        with self.assertRaises(ValueError):
            rigil.select(rows, options(scans=["S999"]))
        with self.assertRaises(ValueError):
            rigil.select(rows, options("retry", scans=["S901"]))
        with self.assertRaises(ValueError):
            rigil.select(rows, options(all=True))

    def test_scoped_group(self):
        rows = {"S900": dict(state="new", project="A/one"), "S901": dict(state="new", project="B/one")}
        self.assertEqual(rigil.select(rows, options(group=["A"])), ["S900"])
        with self.assertRaises(ValueError):
            rigil.select(rows, options(group=["C"]))

    def test_recursive_usb_directory(self):
        import usb_group as usb
        import struct
        root = "/demo"
        body = struct.pack(">I", 2)
        for path, size, kind in [("/demo/f", 4096, 0), ("/demo/f/data", 123, 1)]:
            encoded = path.encode("utf-16-be")
            body += struct.pack(">I", len(encoded)) + encoded + struct.pack(">QB", size, kind)
        self.assertEqual(usb.list_group(None, None, root, usb.stat_reply(body, root)),
                         {"f": None, "f/data": 123})
        with self.assertRaises(ValueError):
            usb.stat_reply(body[:-1], root)
        with self.assertRaises(ValueError):
            usb.relative(root, "/demo/../file")

    def test_compare_files(self):
        import usb_group as usb
        a, b = self.root.resolve() / "a", self.root.resolve() / "b"
        for folder in a, b:
            folder.mkdir()
            (folder / "data").write_bytes(b"abc")
        self.assertTrue(usb.compare(a, b)["all_identical"])
        (b / "data").write_bytes(b"abd")
        (a / "lost").touch()
        (b / "extra").touch()
        self.assertEqual(usb.compare(a, b)["counts"], {"content mismatch": 1, "missing": 1, "extra": 1})

    def test_saved_noop(self):
        self.items[self.sid]["state"] = "saved"
        with patch.object(rigil, "inventory", return_value=self.items), patch("subprocess.run") as run:
            self.assertEqual(rigil.execute(self.root, options()), 0)
            run.assert_not_called()

    def test_offline_and_explicit_review(self):
        write(self.out / "cache/ids.json", {"synthetic": self.sid})
        write(self.out / "logs/validation.json", {"scans": [{"scan_id": self.sid, "status": "ok"}]})
        after = {self.sid: dict(state="saved", uuid="synthetic")}
        for online in (False, True):
            with patch.object(rigil, "inventory", side_effect=[self.items, after]), \
                    patch.object(rigil, "summary", return_value={}), patch("subprocess.run") as run:
                self.assertEqual(rigil.execute(self.root, options(require_ai=online)), 0)
                commands = [call.args[0] for call in run.call_args_list]
                self.assertEqual([cmd[3] for cmd in commands], ["inspect", "run", "validate"])
                self.assertEqual(commands[1][4], "--require-ai" if online else "--no-ai")
                self.assertTrue(all(cmd[-2:] == ["--scans", self.sid] for cmd in commands))

    def test_preflight_failure_stops_run(self):
        with patch.object(rigil, "inventory", return_value=self.items), \
                patch("subprocess.run", side_effect=subprocess.CalledProcessError(1, [])) as run:
            with self.assertRaises(subprocess.CalledProcessError):
                rigil.execute(self.root, options())
            self.assertEqual(run.call_count, 1)

    def test_identity_mismatch_stops_run(self):
        write(self.out / "cache/ids.json", {"synthetic": "S901"})
        with patch.object(rigil, "inventory", return_value=self.items), patch("subprocess.run") as run:
            with self.assertRaisesRegex(ValueError, "inventory changed"):
                rigil.execute(self.root, options())
            self.assertEqual(run.call_count, 1)

    def test_hold_blocks_full_rerun(self):
        write(self.out / "measurements/S900.json", {"measurements": [{"held": True}]})
        self.items[self.sid]["state"] = "saved"
        with patch.object(rigil, "inventory", return_value=self.items), patch("subprocess.run") as run:
            with self.assertRaisesRegex(ValueError, "held measurements"):
                rigil.execute(self.root, options(scans=[self.sid]))
            run.assert_not_called()

    def test_readings_are_not_approvals(self):
        rows = [{"tag": "A", "measured": None},
                {"tag": "B", "measured": 0},
                {"tag": "C", "measured": 2, "lower_limit": 0, "upper_limit": 1, "callout": "Outside limits"}]
        write(self.out / "measurements/S900.json", dict(measurements=rows, part_number="test",
                                                        revision="demo", review_state="Pending"))
        write(self.out / "review/S900.json", {"held_repairs": []})
        result = rigil.summary(self.out, self.sid)
        self.assertEqual((result["measured"], result["total"]), (2, 3))
        self.assertEqual(result["missing"], ["A"])
        self.assertEqual(result["without_both_limits"], ["B"])
        self.assertEqual(result["outside_limits"], ["C"])
        self.assertEqual(result["review"], "Pending")


if __name__ == "__main__":
    unittest.main()
