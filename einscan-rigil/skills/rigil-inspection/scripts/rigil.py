"""Local entry point for the EinScan Rigil inspection skills. Python 3.11+."""
from __future__ import annotations

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import subprocess
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import intake


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def project_root(requested):
    here = Path.cwd().resolve()
    choices = [requested.resolve()] if requested else [here, *here.parents]
    for path in choices:
        if all((path / file).is_file() for file in ("run.py", "config.yaml", "pipeline/native.py")):
            return path
    raise ValueError("Open the trusted inspection project or specify --project PATH.")


def unchanged(project, cache, digest):
    """Match the engine's input signature without updating the observation cache."""
    from pipeline.native import sha, signature

    path = cache / "observations" / project["uuid"] / "inputs.json"
    saved = read(path) if path.exists() else {}
    hashes = {}
    for file in project["files"]:
        stat = file.stat()
        entry = saved.get(file.name, {})
        stamp = [stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns]
        hashes[file.name] = entry["sha256"] if entry.get("stamp") == stamp else sha(file)
    return signature(hashes) == digest


def inventory(root):
    from pipeline.native import discover, sha
    from pipeline.reference_paths import model_dir

    inputs, out = root / "inputs", root / "outputs"
    projects_dir = inputs / "projects"
    if (projects_dir.is_dir() and not any(projects_dir.rglob("scan.proj"))
            and not any(projects_dir.rglob("projectgroup.conf"))):
        if any(projects_dir.iterdir()):
            raise ValueError("No complete native scan projects. Finish the EXScan transfer first.")
        return {}
    projects = discover(projects_dir)
    models = model_dir(inputs) if any((inputs / name).is_dir() for name in ("3d-models", "3D-models")) else inputs / "3d-models"
    drawings = inputs / "drawings"
    cache = out / "cache"
    registry = cache / "ids.json"
    ids = read(registry) if registry.exists() else {}
    if set(ids.values()) != {f"S{i+1:03d}" for i in range(len(ids))}:
        raise ValueError("Invalid scan ID registry. Restore the original mapping before proceeding.")
    existing = {p.stem for p in (out / "measurements").glob("S*.json")}
    if existing - set(ids.values()):
        raise ValueError("Saved scans lack registered IDs. Restore outputs/cache/ids.json first.")

    def published():
        path = out / "measurements/all.json"
        if path.is_file():
            for row in read(path)["scans"]:
                yield row["scan_id"], row

    records = dict(published())
    refs = {}
    items = {}
    for project in projects:
        uuid = project["uuid"]
        sid = ids.setdefault(uuid, f"S{len(ids)+1:03d}")
        item = {"id": sid, "project": project["key"], "state": "new", "uuid": uuid}
        if sid in items:
            raise ValueError("Duplicate native scan identity. Check the transferred project folders.")
        items[sid] = item
        if "error" in project:
            item.update(state="blocked", reason=project["error"])
            continue
        if sid not in existing:
            if sid in records or (out / "review" / (sid + ".json")).exists():
                item.update(state="incomplete", reason="Missing saved measurements")
            continue
        file = out / "measurements" / (sid + ".json")
        audit_path = out / "review" / file.name
        try:
            record = read(file)
            if record["scan_id"] != sid:
                raise ValueError("Saved measurement ID mismatch")
            audit = read(audit_path)
            if audit["scan_id"] != sid or audit["source"]["input_sha256"] != record["source_sha256"]:
                raise ValueError("Measurement and audit identities disagree")
            if not unchanged(project, cache, record["source_sha256"]):
                item.update(state="changed", reason="Native scan changed")
                continue
            for name, expected in audit["references"].items():
                if Path(name).name != name or Path(name).suffix.lower() not in (".step", ".dxf"):
                    raise ValueError("Invalid reference name")
                if name not in refs:
                    folder = drawings if name.lower().endswith(".dxf") else models
                    ref = folder / name
                    refs[name] = sha(ref) if ref.is_file() else None
                if refs[name] != expected:
                    item.update(state="changed", reason="Drawing or model changed")
                    break
            else:
                reports = [out / "Inspection.html", out / "reports/pdf/Inspection.pdf",
                           out / "reports/pdf" / (sid + ".pdf")]
                if records.get(sid) != record or not all(p.is_file() and p.stat().st_size for p in reports):
                    item.update(state="incomplete", reason="Incomplete publication")
                else:
                    item["state"] = "saved"
        except (KeyError, ValueError, OSError) as exc:
            item.update(state="incomplete", reason=str(exc))
    return items


def select(items, args):
    if getattr(args, "group", None):
        requested = set(intake.names(args.group))
        items = {sid: row for sid, row in items.items() if row["project"].split("/")[0] in requested}
        if {row["project"].split("/")[0] for row in items.values()} != requested:
            raise ValueError("Some exact group names are missing from the local inventory.")
        if args.action == "run" and any(row["state"] not in ("saved", "new") for row in items.values()):
            raise ValueError("Resolve incomplete, changed or blocked projects before inspecting the selected groups.")
    if args.scans:
        unknown = set(args.scans) - items.keys()
        if unknown:
            raise ValueError("Unknown scan IDs: " + ", ".join(sorted(unknown)))
        chosen = list(dict.fromkeys(args.scans))
    elif args.action in ("pdf", "html") and args.all:
        chosen = [sid for sid, row in items.items() if row["state"] == "saved"]
    elif args.new or (args.action == "run" and not args.all):
        chosen = [sid for sid, row in items.items() if row["state"] == "new"]
    elif args.action == "summary" and not args.all:
        chosen = [sid for sid, row in items.items() if row["state"] == "saved"]
    else:
        chosen = list(items)
    if args.action != "status":
        allowed = {"saved", "changed", "incomplete", "new"} if args.action == "run" else {"saved"}
        rejected = [s for s in chosen if items[s]["state"] not in allowed]
        if rejected:
            raise ValueError("Check status before proceeding with " + ", ".join(rejected))
    return chosen


def summary(out, sid):
    record = read(out / "measurements" / (sid + ".json"))
    rows = record["measurements"]
    missing = [r["tag"] for r in rows if r["measured"] is None]
    outside = [r["tag"] for r in rows if r.get("callout") == "Outside limits"]
    unlimited = [r["tag"] for r in rows if r["measured"] is not None
                 and (r.get("lower_limit") is None or r.get("upper_limit") is None)]
    audit = read(out / "review" / (sid + ".json"))
    return dict(scan=sid, part=record["part_number"], revision=record["revision"],
                measured=len(rows)-len(missing), total=len(rows), missing=missing,
                outside_limits=outside, without_both_limits=unlimited,
                review=record["review_state"], held_repairs=len(audit["held_repairs"]),
                pdf=f"reports/pdf/{sid}.pdf")


def verify_ui(folder):
    templates = Path(__file__).resolve().parent.parent / "templates"
    for name in ("index.html", "style.css", "app.js"):
        source = (templates / name).read_text(encoding="utf-8")
        if not (folder / name).is_file() or source != (folder / name).read_text(encoding="utf-8"):
            raise ValueError("Install the matching HTML viewer before using this report: " + name)


def execute(root, args):
    if args.action == "prepare":
        return intake.prepare(root, args.group)
    if args.action == "extract":
        return intake.extract(root, args.source, args.group, args.count)
    items = inventory(root)
    ids = select(items, args)
    out = root / "outputs"
    counts = dict(Counter(r["state"] for r in items.values()))
    print(json.dumps({"inventory": counts, "selected": len(ids)}), flush=True)
    if not items:
        print("No local projects. Start with prepare, the scanner group names and DXF or PDF drawings.")
        return 0 if args.action in ("status", "run") and not args.all else 1
    if args.action == "status":
        for sid in ids:
            print(json.dumps({k: v for k, v in items[sid].items() if k != "uuid"}))
        return 0
    attention = [sid for sid, item in items.items() if item["state"] in {"blocked", "changed", "incomplete"}]
    if attention:
        print("Check status for: " + ", ".join(attention), flush=True)
    if not ids:
        print("No matching scans. No reports changed.")
        return 1 if attention else 0

    def invoke(action, *options):
        command = [sys.executable, "-B", str(root / "run.py"), action, *options, "--scans", *ids]
        subprocess.run(command, cwd=root, check=True)

    if args.action in ("pdf", "html"):
        # The engine rebuilds the entire publication. Never widen a partial selection.
        saved = read(out / "measurements/all.json")["scans"]
        if not args.all or set(ids) != {s["scan_id"] for s in saved}:
            raise ValueError("Report refresh requires the complete, unchanged saved set and --all.")
        from pipeline import pdf_report
        template = getattr(pdf_report, "template", None)
        if not template or Path(template.__file__).read_text(encoding="utf-8") != Path(__file__).with_name("report_template.py").read_text(encoding="utf-8"):
            raise ValueError("Install the matching PDF adapter and template in this project before refresh.")
        verify_ui(root / "pipeline/viewer")
        invoke("portable" if args.action == "html" else "pdf", "--no-ai")
    if args.action in ("run", "retry"):
        refs, rejected = intake.drawings(root)
        if not refs:
            raise ValueError("Provide a readable DXF or PDF drawing. CAD is optional.")
        if rejected:
            print(json.dumps({"unreadable_drawings": rejected}))
        model_path = root / "inputs/3d-models"
        if not model_path.exists() and not (root / "inputs/3D-models").exists():
            model_path.mkdir()
        from pipeline.reference_paths import model_dir
        models = {re.sub(r"\s*\(\d+\)$", "", f.stem).casefold()
                  for f in model_dir(root / "inputs").glob("*.step") if f.is_file() and f.stat().st_size}
        guided = getattr(args, "drawing_only", False) or not any(
            f.suffix.lower() == ".dxf" and f.stem.casefold() in models for f in refs)
        if guided and args.action == "retry":
            raise ValueError("Retry needs the original inspection references. Use run --drawing-only for a separate review.")
        if guided and args.require_ai:
            raise ValueError("Required engine API review is unavailable in drawing-only mode. No job started.")
        # The engine also regenerates the combined publication from other saved records.
        unsafe = [s for s in attention if s not in ids and (out / "measurements" / (s + ".json")).exists()]
        if unsafe and not guided:
            raise ValueError("Combined report would include stale or incomplete scans: " + ", ".join(unsafe))
        if args.action == "run":
            for sid in ids:
                saved = out / "measurements" / (sid + ".json")
                if saved.exists():
                    prior = read(saved)
                    if any(r.get("held") or r.get("hold") or "held" in str(r.get("reason")).lower()
                           for r in prior["measurements"]):
                        raise ValueError(f"{sid} has held measurements. Use retry or review the hold first.")
        # Preflight reserves the native IDs before any metrology or API requests.
        invoke("inspect", "--no-ai")
        mapping = read(out / "cache/ids.json")
        if any(mapping.get(items[s]["uuid"]) != s for s in ids):
            raise ValueError("Scan inventory changed during preflight. Check status again.")
        if any(items[s]["state"] == "new" and (out / "measurements" / (s + ".json")).exists() for s in ids):
            raise ValueError("Another inspection wrote measurements. Check status again.")
        if guided:
            import drawing_review
            invoke("reconstruct", "--no-ai")
            drawing_review.prepare(out, refs, {s: items[s]["uuid"] for s in ids})
            return 0
        invoke(args.action, "--require-ai" if args.require_ai else "--no-ai")
    if args.action != "summary":
        invoke("validate", "--no-ai")
        checks = read(out / "logs/validation.json")["scans"]
        if {row["scan_id"] for row in checks} != set(ids) or any(row["status"] != "ok" for row in checks):
            raise ValueError("Validation did not cover the requested scans.")
        current = inventory(root)
        if any(current[s]["state"] != "saved" or current[s]["uuid"] != items[s]["uuid"] for s in ids):
            raise ValueError("Source, references or report changed. Check status before using these results.")
        if (root / "pipeline/viewer").is_dir():
            verify_ui(root / "pipeline/viewer")
            manifest = read(out / "reports/index.json")
            if manifest.get("template") != "rigil-html-v1":
                raise ValueError("Report uses an older HTML template. Refresh the saved job.")
        print("Report validation succeeded for the selected scans. Review dimensional exceptions separately.")
    for sid in ids:
        print(json.dumps(summary(out, sid)))
    print("Combined reports may include previously saved scans:")
    print(out / "Inspection.html")
    print(out / "reports/pdf/Inspection.pdf")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("action", choices=["prepare", "extract", "status", "run", "reconstruct", "validate", "summary", "retry", "pdf", "html", "report"])
    parser.add_argument("--group", action="append", default=[], help="One exact device group name. Repeat for multiple groups.")
    parser.add_argument("--count", action="append", default=[], type=int, help="Project count observed in EXScan, once per group in order")
    parser.add_argument("--source", type=Path, help="EXScan staging parent or observed drawing-review folder")
    parser.add_argument("--drawing-only", action="store_true", help="Prepare observed data and drawings for guided measurement")
    parser.add_argument("--project", type=Path, help="Trusted pipeline folder containing run.py")
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--new", action="store_true", help="Unprocessed projects only (default for run)")
    selection.add_argument("--scans", nargs="+", metavar="ID", type=str.upper)
    selection.add_argument("--all", action="store_true", help="Include existing projects")
    parser.add_argument("--require-ai", action="store_true", help="Use billable OpenAI review of selected evidence")
    parser.add_argument("--job", type=Path, help="Private reconstruction plan or reviewed report manifest")
    parser.add_argument("--output", type=Path, help="New directory for the model or report pair")
    args = parser.parse_args()
    if args.action == "report":
        if not args.job or not args.output:
            parser.error("Use report --job FILE --output NEW_DIRECTORY")
        if any((args.project, args.group, args.count, args.source, args.drawing_only,
                args.new, args.scans, args.all, args.require_ai)):
            parser.error("Report accepts only --job and --output")
        from industrial_report import export
        print(json.dumps(export(args.job, args.output), indent=2))
        return 0
    if args.action == "reconstruct":
        if not (args.job and args.source and args.output) or any((args.group, args.count, args.drawing_only,
                args.new, args.scans, args.all, args.require_ai)):
            parser.error("Use reconstruct --source REVIEW_FOLDER --job PLAN --output NEW_DIRECTORY [--project PATH]")
        root = project_root(args.project)
        python = root / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        if python.is_file() and Path(sys.prefix).resolve() != root / ".venv":
            return subprocess.call([str(python), "-B", str(Path(__file__).resolve()), *sys.argv[1:]])
        from reconstruct import build
        print(json.dumps(build(root, args.source, args.job, args.output), indent=2))
        return 0
    if args.job or args.output:
        parser.error("--job and --output apply only to report and reconstruct")
    if args.action in ("prepare", "extract") and (args.new or args.all or args.scans):
        parser.error("Supply exact group names for intake, never a scan selector.")
    if args.action == "extract" and not args.source:
        parser.error("Use --source with the parent of the complete EXScan transfers.")
    if args.action != "extract" and (args.source or args.count):
        parser.error("--source and --count apply only to extract")
    if args.group and (args.scans or args.all):
        parser.error("--group cannot be combined with --all or --scans")
    if args.drawing_only and args.action != "run":
        parser.error("--drawing-only applies only to run")
    if args.scans and any(not re.fullmatch(r"S[0-9]{3,}", sid) for sid in args.scans):
        parser.error("Expected a scan ID such as S900")
    if args.new and args.action not in ("status", "run"):
        parser.error("--new applies to status or run")
    if args.action in ("pdf", "html") and not args.all:
        parser.error("Use pdf --all or html --all only to refresh the complete saved report set.")
    if args.action == "retry" and not (args.scans or args.all):
        parser.error("Select saved scans with --scans or --all for retry")
    if args.require_ai and args.action not in ("run", "retry"):
        parser.error("--require-ai applies to run or retry")
    root = project_root(args.project)
    venv = root / ".venv"
    python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if python.is_file() and Path(sys.prefix).resolve() != venv:
        return subprocess.call([str(python), "-B", str(Path(__file__).resolve()), *sys.argv[1:]])
    sys.path.insert(0, str(root))
    return execute(root, args)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except subprocess.CalledProcessError as exc:
        print(f"Pipeline {exc.cmd[3]} failed. Check outputs/logs before using any reports.", file=sys.stderr)
        sys.exit(1)
    except (OSError, ValueError, KeyError, TypeError, ImportError) as exc:
        print(f"Inspection stopped: {exc}", file=sys.stderr)
        sys.exit(1)
