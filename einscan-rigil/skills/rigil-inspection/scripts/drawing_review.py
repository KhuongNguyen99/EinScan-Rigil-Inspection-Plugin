"""Build CAD-independent evidence for agent-assisted dimensional checks."""
from __future__ import annotations

import json
from pathlib import Path
import sys

from intake import digest


def reference(file):
    item = {"file": file.name, "sha256": digest(file)}
    if file.suffix.lower() == ".pdf":
        import pymupdf
        with pymupdf.open(file) as doc:
            item["pages"] = [
                dict(page=p.number + 1, words=p.get_text("words"), size=list(p.rect))
                for p in doc
            ]
    else:
        import ezdxf
        doc = ezdxf.readfile(file)
        item["entities"] = [
            dict(layout=layout.name, handle=e.dxf.handle, kind=e.dxftype(),
                 text=e.plain_text() if e.dxftype() == "MTEXT" else e.dxf.get("text", ""))
            for layout in doc.layouts for e in layout.query("DIMENSION TEXT MTEXT")
        ]
    return item


def prepare(out, refs, scans):
    from pipeline.native import FUSED, dump, read, write_ply
    from pipeline.locking import exclusive
    import numpy as np
    import uuid

    folder = out / "drawing-review" / uuid.uuid4().hex
    with exclusive(out / "logs/pipeline.lock"):
        folder.mkdir(parents=True)
        index = {"state": "Pending feature identification", "drawings": [reference(f) for f in refs], "scans": {}}
        registry = read(out / "cache/ids.json")
        for sid, uid in scans.items():
            if registry.get(uid) != sid:
                raise ValueError("Native scan registry changed during reconstruction.")
            cache = out / "cache/observations" / uid
            meta = read(cache / "source.json")
            raw = cache / "source.bin"
            if digest(raw) != meta["source_digest"] or raw.stat().st_size != meta["dense_points"] * FUSED.itemsize:
                raise ValueError("Incomplete scan reconstruction")
            samples = np.memmap(raw, mode="r", dtype=FUSED)
            xyz = samples["xyz"]
            file = folder / (sid + ".ply")
            write_ply(file, xyz)
            index["scans"][sid] = dict(file=file.name, sha256=digest(file), input_sha256=meta["input_sha256"],
                                       units="mm", count=len(xyz), bounds=[xyz.min(axis=0).tolist(), xyz.max(axis=0).tolist()])
        dump(folder / "review.json", index)
    print("Drawing-only mode. Observed points and drawing evidence are ready for feature mapping.")
    print("Scanner coordinates may include fixtures and markers. No automatic disposition or validated full report.")
    print(folder / "review.json")


def measure(points, row):
    """Fit only points inside reviewed finite scan regions, in scanner millimetres."""
    import numpy as np
    from pipeline.metro_fit import fit_cylinder, fit_plane

    kind = row["kind"]
    if kind not in ("diameter", "plane-spacing") or len(row["regions"]) != (1 if kind == "diameter" else 2):
        raise ValueError("Expected one observed bore or two observed plane regions.")
    fits = []
    for region in row["regions"]:
        f = {name: np.asarray(region[name], dtype=float) for name in ("lo", "hi", "p", "n")}
        if (any(v.shape != (3,) or not np.isfinite(v).all() for v in f.values())
                or (f["lo"] >= f["hi"]).any() or not np.isclose(np.linalg.norm(f["n"]), 1)):
            raise ValueError("Invalid finite bounds or unit normal.")
        q = points[np.all((points >= f["lo"]) & (points <= f["hi"]), axis=1)]
        if kind == "diameter":
            f["radius"] = float(region["radius"])
            if not np.isfinite(f["radius"]) or f["radius"] <= 0:
                raise ValueError("Invalid observed radius seed.")
            fit = fit_cylinder(q, f)
        else:
            fit = fit_plane(q, f)
        if fit is None:
            return {"measured_mm": None, "reason": "Insufficient measured support"}
        fits.append(fit)
    if kind == "diameter":
        value = 2 * fits[0]["radius"]
    else:
        a, b = fits
        sign = float(a["n"] @ b["n"])
        lo, hi = [np.array([r[k] for r in row["regions"]]) for k in ("lo", "hi")]
        if abs(sign) < np.cos(np.deg2rad(0.5)) or not np.any(hi.min(axis=0) < lo.max(axis=0)):
            return {"measured_mm": None, "reason": "Planes must be separate and parallel"}
        normal = a["n"] + np.sign(sign) * b["n"]
        value = abs((b["p"] - a["p"]) @ normal) / np.linalg.norm(normal)
    return dict(measured_mm=float(value), support=[int(f["support"]) for f in fits],
                rms_mm=[float(f["rms"]) for f in fits])


def check(root, folder, plan):
    from pipeline.native import read, points
    index = read(folder / "review.json")
    results = []
    for row in read(plan):
        scan = index["scans"][row["scan"]]
        drawing = next((f for f in index["drawings"] if f["file"] == row["drawing"]), None)
        if not drawing or any(not str(row[k]).strip() for k in ("callout", "revision", "evidence")):
            raise ValueError("Supply a traceable drawing callout, revision and feature evidence.")
        if "pages" in drawing and row.get("page") not in [p["page"] for p in drawing["pages"]]:
            raise ValueError("Missing or invalid drawing page.")
        if "entities" in drawing and row.get("handle") not in [e["handle"] for e in drawing["entities"]]:
            raise ValueError("Missing or invalid drawing handle.")
        if Path(scan["file"]).name != scan["file"] or Path(drawing["file"]).name != drawing["file"]:
            raise ValueError("Invalid evidence filename")
        file = folder / scan["file"]
        if digest(file) != scan["sha256"] or digest(root / "inputs/drawings" / drawing["file"]) != drawing["sha256"]:
            raise ValueError("Evidence changed. Regenerate the review package.")
        results.append(dict(plan=row, review="Pending", **measure(points(file), row)))
    if not results:
        raise ValueError("Empty measurement plan")
    print(json.dumps(results, allow_nan=False))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("From the project root, pass the review folder and the local measurement plan JSON.")
    sys.path.insert(0, str(Path.cwd()))
    check(Path.cwd(), Path(sys.argv[1]), Path(sys.argv[2]))
