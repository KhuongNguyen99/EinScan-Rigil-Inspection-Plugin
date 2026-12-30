"""Check wired scanner readiness, then verify native group imports made with EXScan."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import stat
import subprocess
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET


def usb_status():
    """Presence of the Windows USB interface is separate from live EXScan access."""
    if os.name != "nt":
        return "unverified"
    try:
        tool = Path(os.environ["SystemRoot"]) / "System32" / "pnputil.exe"
        device = r"USB\VID_2207&PID_001F&MI_02"
        result = subprocess.run([str(tool), "/enum-devices", "/connected", "/deviceid", device],
                                capture_output=True, timeout=15, check=True)
        text = result.stdout.decode("utf-8", "replace").upper()
        count = text.count(device)
        if count > 1:
            return "multiple"
        if count == 1:
            return "detected" if re.search(r"STATUS:\s*STARTED", text) else "verify-in-exscan"
        return "not-detected"
    except (OSError, KeyError, subprocess.SubprocessError):
        return "unverified"


def names(values):
    seen = set()
    for name in values:
        if (not name.strip() or name[-1] in ". " or name in (".", "..")
                or re.search(r'[\x00-\x1f\\/:*?"<>|]', name)
                or PureWindowsPath(name).is_reserved() or name.casefold() in seen):
            raise ValueError("Use unique exact group or project names, without paths or wildcards.")
        seen.add(name.casefold())
    return values


def drawings(root):
    folder = root / "inputs/drawings"
    preferred, rejected = {}, []
    if not folder.is_dir():
        return [], []
    for f in sorted(folder.iterdir(), key=lambda p: (p.suffix.lower() != ".dxf", p.name.casefold())):
        if f.suffix.lower() not in (".pdf", ".dxf") or not f.is_file():
            continue
        try:
            if f.resolve() != f or not f.stat().st_size:
                raise ValueError("Missing, empty or linked drawing")
            if f.suffix.lower() == ".pdf":
                import pymupdf
                with pymupdf.open(f) as pdf:
                    if not pdf.is_pdf or pdf.needs_pass or not pdf.page_count:
                        raise ValueError("Unreadable or encrypted PDF")
                    if not any(page.get_contents() for page in pdf):
                        raise ValueError("Empty PDF")
            else:
                import ezdxf
                doc = ezdxf.readfile(f)
                if not any(len(layout) for layout in doc.layouts):
                    raise ValueError("Empty DXF")
            preferred.setdefault(f.stem.casefold(), f)
        except Exception as error:
            rejected.append({"file": f.name, "reason": str(error)})
    return list(preferred.values()), rejected


def prepare(root, groups):
    device = usb_status()
    refs, rejected = drawings(root)
    missing = []
    if device != "detected":
        missing.append("Verify one Rigil in EXScan. If disconnected, start EXScan Rigil, open Connection "
                       "on the scanner, select wired mode and reconnect the USB-C data cable.")
    if not refs:
        missing.append("Provide the drawing files (DXF preferred or readable PDF). CAD models are optional.")
    if not groups:
        missing.append("Which exact project group name or names are shown on the scanner?")
    names(groups)
    print(json.dumps(dict(usb=device, groups=groups, drawings=[f.name for f in refs], rejected=rejected,
                          missing=missing, next_step="Resolve missing items" if missing else
                          "Verify the live EXScan connection, drawing coverage and exact device group cards before import.")))
    return 2 if missing else 0


def digest(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def tree(folder):
    """Include sidecars, hidden entries and empty directories. Never follow links."""
    if not folder.is_dir() or folder.resolve() != folder:
        raise ValueError(f"Missing or linked directory: {folder.name}")
    result = {}
    pending = [folder]
    while pending:
        for f in pending.pop().iterdir():
            info = f.lstat()
            if (stat.S_ISLNK(info.st_mode)
                    or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                raise ValueError("The group contains linked data.")
            key = f.relative_to(folder).as_posix()
            if stat.S_ISDIR(info.st_mode):
                pending.append(f)
                result[key] = None
            elif stat.S_ISREG(info.st_mode):
                result[key] = (info.st_size, info.st_mtime_ns, info.st_ino)
            else:
                raise ValueError("Unexpected special file in the project group.")
    return result


def validate_group(folder, expected):
    from pipeline.native import discover, chunks, saved
    try:
        xml = ET.parse(folder / "projectgroup.conf").getroot()
    except ET.ParseError as error:
        raise ValueError(f"Invalid group manifest in {folder.name}") from error
    members = names([entry.findtext("name", "") for entry in xml.findall("./Projects/Project")])
    actual = {p.relative_to(folder).parent.as_posix() for p in folder.rglob("scan.proj")}
    if xml.tag != "ProjectsGroup" or not members or set(members) != actual or len(members) != expected:
        raise ValueError(f"{folder.name}: device count, group manifest and scan folders must agree.")
    projects = discover(folder)
    if len(projects) != expected:
        raise ValueError(f"{folder.name}: incomplete native group")
    for project in projects:
        if "error" in project:
            raise ValueError(f"{folder.name}/{project['key']}: {project['error']}. Preserve the full export for review.")
        chunks(project)
        saved(project)
    return {p["uuid"] for p in projects}


def extract(root, source, groups, counts):
    """Verify a completed EXScan transfer before exposing any selected group to the engine."""
    if not groups or len(groups) != len(counts) or any(n < 1 for n in counts):
        raise ValueError("Supply each exact --group with its corresponding --count from the device catalog.")
    names(groups)
    if not drawings(root)[0]:
        raise ValueError("Supply a readable DXF or PDF drawing before importing groups.")
    source = source.resolve(strict=True)
    inputs = root / "inputs"
    target = inputs / "projects"
    if target.resolve() != target or source.is_relative_to(target) or target.is_relative_to(source):
        raise ValueError("Use a separate EXScan staging folder outside the active projects tree.")
    available = {p.name for p in source.iterdir() if p.is_dir()}
    if not set(groups) <= available:
        raise ValueError("Some requested group names do not match the EXScan export exactly.")
    target.mkdir(parents=True, exist_ok=True)
    from pipeline.locking import exclusive
    from pipeline.native import discover
    with exclusive(root / "outputs/logs/pipeline.lock"), TemporaryDirectory(dir=inputs, prefix=".intake-") as tmp:
        existing = {f.name.casefold(): f for f in target.iterdir()}
        current = discover(target) if any(target.rglob("scan.proj")) else []
        known = {p["uuid"] for p in current if "error" not in p}
        before = {g: tree(source / g) for g in groups}
        need = sum(s[0] for g, files in before.items() if g.casefold() not in existing
                   for s in files.values() if s)
        if need > shutil.disk_usage(inputs).free:
            raise ValueError("Insufficient free space for the selected complete groups.")
        ready, receipts = [], []
        for g, count in zip(groups, counts):
            original = source / g
            prior = existing.get(g.casefold())
            if prior and prior.name != g:
                raise ValueError("An existing group differs only in case. Resolve the name.")
            copy = prior or Path(tmp) / g
            if not prior:
                shutil.copytree(original, copy, symlinks=True)
            files = tree(copy)
            if files.keys() != before[g].keys():
                raise ValueError(f"{g}: incomplete copy or conflicting group. Existing files preserved.")
            for key, stamp in before[g].items():
                if stamp is None:
                    if files[key] is not None:
                        raise ValueError("Directory mismatch")
                elif not files[key] or stamp[0] != files[key][0] or digest(original / key) != digest(copy / key):
                    raise ValueError(f"{g}: file contents differ. Existing files preserved.")
            ids = validate_group(copy, count)
            if len(ids) != count or (not prior and ids & known):
                raise ValueError(f"{g}: duplicate project identity")
            if not prior:
                ready.append(g)
                known.update(ids)
            receipts.append(dict(group=g, projects=count, files=sum(s is not None for s in files.values()),
                                 bytes=sum(s[0] for s in files.values() if s),
                                 status="unchanged" if prior else "imported"))
        if any(tree(source / g) != before[g] for g in groups):
            raise ValueError("EXScan export changed during verification. Wait for completion.")
        moved = []
        try:
            for g in ready:
                if (target / g).exists():
                    raise ValueError("A group appeared during import. Check the destination.")
                (Path(tmp) / g).rename(target / g)
                moved.append(g)
        except BaseException:
            for g in reversed(moved):
                (target / g).rename(Path(tmp) / g)
            raise
    print(json.dumps({"verified_groups": receipts}))
    return 0
