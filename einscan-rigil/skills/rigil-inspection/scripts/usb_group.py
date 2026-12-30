"""Read a complete Rigil group through the local read-only USB driver, then compare with EXScan.

Run with Python 3.11+ on Windows, with EXScan closed and the scanner in wired mode.
The trusted driver directory must contain rigil_protocol.py and its USB dependencies.
This experiment does not start a dimensional inspection or edit the reference.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path, PurePosixPath
import struct
import sys
import uuid
from xml.etree import ElementTree as ET

from intake import digest, names, tree


def stat_reply(info, root):
    """Parse the driver's counted UTF-16BE file table. Reject partial or unrelated rows."""
    if len(info) < 4:
        raise ValueError("Incomplete file table")
    n, = struct.unpack_from(">I", info)
    if n > 100000:
        raise ValueError("No supported file table")
    pos = 4
    rows = {}
    for _ in range(n):
        if pos + 4 > len(info):
            raise ValueError("Missing file name")
        length, = struct.unpack_from(">I", info, pos)
        pos += 4
        if length == 0 or length % 2 or pos + length + 9 > len(info):
            raise ValueError("Invalid file name size")
        name = info[pos:pos+length].decode("utf-16-be")
        pos += length
        size, kind = struct.unpack_from(">QB", info, pos)
        pos += 9
        if name != root and not name.startswith(root + "/"):
            raise ValueError("Scanner returned an entry outside the requested group")
        if name in rows or kind not in (0, 1):
            raise ValueError("Ambiguous file table entry")
        rows[name] = size if kind else None
    if pos != len(info):
        raise ValueError("Unexpected extra data after file table")
    return rows


def device_info(rp, scanner, path):
    key = rp.block(path.encode("utf-16-be"))
    token = struct.pack(">Q", scanner.counter)
    scanner.counter += 1
    return scanner._file(51, key, token)


def stat_device(rp, scanner, path):
    return stat_reply(device_info(rp, scanner, path), path)


def fetch(rp, scanner, path, size, output):
    """Read bounded blocks and check the response identifier, offset, status, length and checksum."""
    key = rp.block(path.encode("utf-16-be"))
    output.parent.mkdir(parents=True, exist_ok=True)
    received = hashlib.sha256()
    with output.open("xb") as stream:
        for start in range(0, size, rp.BLOCK_SIZE):
            end = min(start + rp.BLOCK_SIZE, size) - 1
            uid = str(uuid.uuid4())
            token = f"{uid}|{path}|{start}|{end}".encode("utf-8")
            body = scanner._file(52, key + struct.pack(">QQ", start, end), token)
            ident = rp.block(uid.encode("utf-16-be"))
            header = len(ident) + 20
            if not body.startswith(ident) or len(body) != header + end - start + 1:
                raise ValueError("Incomplete scanner block or wrong transfer identifier")
            status, offset, length = struct.unpack_from(">QQI", body, len(ident))
            if status or offset != start or length != len(body) - header:
                raise ValueError("Mismatched device block")
            chunk = memoryview(body)[header:]
            received.update(chunk)
            if stream.write(chunk) != len(chunk):
                raise OSError("Short disk write")
    if output.stat().st_size != size or received.hexdigest() != digest(output):
        raise OSError("USB payload and local file differ")


def relative(remote, name):
    prefix = remote + "/"
    if not name.startswith(prefix):
        raise ValueError("Entry outside the selected group")
    parts = name[len(prefix):].split("/")
    for part in parts:
        names([part])
    return PurePosixPath(*parts).as_posix()


def list_group(rp, scanner, remote, initial=None):
    """The group reply already includes every descendant, including empty folders."""
    records = initial if initial is not None else stat_device(rp, scanner, remote)
    seen = {}
    for path, size in records.items():
        if path == remote:
            continue
        key = relative(remote, path)
        if len(key.split("/")) > 32:
            raise ValueError("Unexpected group depth")
        seen[key] = size
    if not seen:
        raise ValueError("No directory entries")
    return seen


def projects_in(folder):
    root = ET.parse(folder / "projectgroup.conf").getroot()
    if root.tag != "ProjectsGroup":
        raise ValueError("Unexpected group manifest")
    members = names([p.findtext("name", "") for p in root.findall("./Projects/Project")])
    if not members:
        raise ValueError("Empty group manifest")
    return sorted(members)


def compare(reference, downloaded):
    ref, got = tree(reference), tree(downloaded)
    rows, directories = [], []
    for name in sorted(ref.keys() | got.keys()):
        a, b = ref.get(name), got.get(name)
        if a is None and b is None:
            if name not in ref or name not in got:
                directories.append(dict(directory=name, status="missing" if name in ref else "extra"))
            continue
        left = digest(reference / name) if a is not None else None
        right = digest(downloaded / name) if b is not None else None
        if name not in got:
            result = "missing"
        elif name not in ref:
            result = "extra"
        elif a is None or b is None:
            result = "type mismatch"
        elif a[0] != b[0]:
            result = "size mismatch"
        elif left != right:
            result = "content mismatch"
        else:
            result = "identical"
        rows.append(dict(file=name, status=result, exscan_bytes=a[0] if a else None,
                         python_bytes=b[0] if b else None, exscan_sha256=left, python_sha256=right))
    if tree(reference) != ref or tree(downloaded) != got:
        raise ValueError("Files changed during comparison. Close the projects and repeat.")
    return dict(counts=dict(Counter(r["status"] for r in rows)), directory_differences=directories,
                exscan_files=sum(v is not None for v in ref.values()),
                python_files=sum(v is not None for v in got.values()),
                exscan_bytes=sum(v[0] for v in ref.values() if v),
                python_bytes=sum(v[0] for v in got.values() if v),
                all_identical=bool(rows) and not directories and all(r["status"] == "identical" for r in rows), files=rows)


def retrieve(rp, scanner, group, dest, reference, use_reference_names=False):
    catalog, skipped = scanner.list_projects()
    selected = [p for p in catalog if p.group == group]
    if not selected or any(s.startswith(group + "/") for s in skipped):
        raise ValueError("The exact group was not found or contains unsupported projects.")
    parents = {item.path.rsplit("/", 1)[0] for item in selected}
    if len(parents) != 1:
        raise ValueError("Ambiguous group location")
    remote = parents.pop()
    if remote.rsplit("/", 1)[-1] != group:
        raise ValueError("Group path mismatch")
    members = sorted(p.name for p in selected)
    if reference is not None and members != projects_in(reference):
        raise ValueError("Live scanner project names and EXScan reference disagree")
    if not use_reference_names:
        info = device_info(rp, scanner, remote)
        (dest.parent / "device-directory.bin").write_bytes(info)
        try:
            entries = list_group(rp, scanner, remote, stat_reply(info, remote))
        except ValueError as error:
            if reference is None or str(error) not in ("Unexpected extra data after file table", "No directory entries"):
                raise
            print("Directory format unsupported. Checking each EXScan path directly over USB.", flush=True)
            use_reference_names = True
    scanner.reference_names_used = use_reference_names
    if use_reference_names:
        # Only file names come from the reference. Each payload and size must come from USB.
        entries = {}
        for key, metadata in tree(reference).items():
            path = remote + "/" + key
            relative(remote, path)
            if metadata is None:
                entries[key] = None
            else:
                record = stat_device(rp, scanner, path)
                if path not in record or record[path] is None:
                    raise ValueError(f"Device could not confirm the file {key}")
                entries[key] = record[path]
    if len(set(k.casefold() for k in entries)) != len(entries):
        raise ValueError("Case collision in device file names")
    for required in ["projectgroup.conf", *(p + "/scan.proj" for p in members)]:
        if not entries.get(required):
            raise ValueError(f"Device file list lacks {required}")
    import shutil
    if sum(n or 0 for n in entries.values()) > shutil.disk_usage(dest.parent).free:
        raise ValueError("Not enough local disk space for the full group")
    dest.mkdir()
    for idx, (key, size) in enumerate(sorted(entries.items()), 1):
        target = dest / key
        if not target.resolve().is_relative_to(dest.resolve()):
            raise ValueError("Unsafe destination")
        if size is None:
            target.mkdir(parents=True, exist_ok=True)
        else:
            print(f"[{idx}/{len(entries)}] {key} ({size} bytes)", flush=True)
            fetch(rp, scanner, remote + "/" + key, size, target)
    if projects_in(dest) != members:
        raise ValueError("Downloaded group manifest differs from scanner catalog")
    if not use_reference_names and list_group(rp, scanner, remote) != entries:
        raise ValueError("Group changed during USB transfer")
    return members


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--reference", type=Path, help="Existing EXScan native group folder")
    parser.add_argument("--output", type=Path, required=True, help="New separate local test folder")
    parser.add_argument("--driver-dir", type=Path, help="Trusted local folder containing rigil_protocol.py")
    parser.add_argument("--group", help="Exact name of one group on the scanner")
    parser.add_argument("--reference-names", action="store_true", help="Request only paths listed in the reference")
    parser.add_argument("--compare-only", type=Path, help="Compare a previously downloaded group without USB")
    args = parser.parse_args()
    if not args.reference and (args.compare_only or args.reference_names):
        parser.error("This mode needs an EXScan reference")
    ref = args.reference.resolve(strict=True) if args.reference else None
    out = args.output.resolve()
    if ref and (out.is_relative_to(ref) or ref.is_relative_to(out)):
        parser.error("The output and EXScan reference must be separate")
    if args.compare_only:
        download = args.compare_only.resolve(strict=True)
        if download.is_relative_to(ref) or ref.is_relative_to(download) or out.is_relative_to(download):
            parser.error("Use independent folders")
        members = projects_in(ref)
        mode = "existing folders only"
    else:
        if not args.group or not args.driver_dir:
            parser.error("USB retrieval requires --group and --driver-dir")
        names([args.group])
        driver = args.driver_dir.resolve(strict=True)
        if not (driver / "rigil_protocol.py").is_file():
            parser.error("Missing local USB driver module")
        sys.path.insert(0, str(driver))
        import rigil_protocol as rp
        download = out / args.group
        mode = "reference names, USB payloads" if args.reference_names else "device directory and USB payloads"
    baseline = tree(ref) if ref else None
    out.mkdir(parents=True, exist_ok=False)
    if not args.compare_only:
        with rp.connect() as scanner:
            members = retrieve(rp, scanner, args.group, download, ref, args.reference_names)
            args.reference_names = scanner.reference_names_used
            if args.reference_names:
                mode = "reference names, USB payloads"
    if ref is None:
        files = tree(download)
        manifest = {k: dict(bytes=v[0], sha256=digest(download / k)) for k, v in files.items() if v}
        if files != tree(download):
            raise ValueError("Download changed during hashing")
        receipt = out / "manifest.json"
        receipt.write_text(json.dumps(dict(mode=mode, projects=members, files=manifest), indent=2), encoding="utf-8")
        print(receipt)
        return 0
    if tree(ref) != baseline:
        raise ValueError("EXScan reference changed during retrieval")
    report = compare(ref, download)
    report.update(mode=mode, projects=members, independent_file_list=not (args.reference_names or args.compare_only))
    path = out / "comparison.json"
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "files"}))
    for row in report["files"]:
        if row["status"] != "identical":
            print(row["file"], row["status"], row["exscan_bytes"], "vs", row["python_bytes"])
    print(path)
    return 0 if report["all_identical"] else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, RuntimeError, ValueError, ImportError, ET.ParseError, EOFError) as error:
        sys.exit(f"Stopped: {error}. Keep partial downloads separate. For USB, close EXScan and check wired mode.")
