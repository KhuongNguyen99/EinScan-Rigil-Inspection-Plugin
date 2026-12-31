"""Reconstruct measured CAD faces from reviewed native point selections.

All geometry is fitted in the scanner frame (mm). A drawing identifies a
feature and its endpoints. It never supplies a missing fit parameter.
"""
from __future__ import annotations

from hashlib import sha256
from itertools import count
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

import numpy as np
from scipy.optimize import least_squares
from scipy.spatial import ConvexHull

from intake import digest


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def local(root, name):
    path = (root / name).resolve()
    require(not Path(name).anchor and ":" not in name and path.is_relative_to(root.resolve())
            and path.is_file(), "Invalid local evidence path")
    return path


def positive(value):
    require(type(value) in (int, float) and np.isfinite(value) and value > 0, "Expected a positive finite limit")
    return float(value)


def observed(path, scan):
    # Only the original XYZ-only measured export from drawing_review.prepare.
    with path.open("rb") as stream:
        lines = [stream.readline(256).strip() for _ in range(8)]
        start = stream.tell()
    count = scan["count"]
    require(scan["units"] == "mm" and type(count) is int and count > 0 and
            lines == [b"ply", b"format binary_little_endian 1.0",
                      f"comment scanner XYZ millimeters; measured first {count}".encode(),
                      f"element vertex {count}".encode(), b"property float x", b"property float y",
                      b"property float z", b"end_header"] and path.stat().st_size == start+12*count,
            "Use the unchanged measured PLY from the drawing review")
    return np.memmap(path, dtype="<f4", mode="r", offset=start, shape=(count, 3))


def verify_references(project, index, plan):
    refs = {}
    for part, spec in plan["drawings"].items():
        name, rev = spec["file"], spec["revision"]
        matches = [d for d in index["drawings"] if d["file"] == name]
        require(len(matches) == 1 and isinstance(rev, str) and rev.strip() and
                digest(local(project / "inputs/drawings", name)) == spec["sha256"] == matches[0]["sha256"],
                "Drawing or revision changed. Recheck the source.")
        doc = matches[0]
        if "entities" in doc:
            texts = [e["text"].strip() for e in doc["entities"] if e["handle"] == spec["revision_handle"]
                     and e["kind"] in ("TEXT", "MTEXT")]
        else:
            texts = [p["text"] for p in doc["pages"] if p["page"] == spec["revision_page"]]
        # A raster page requires explicit visual review at a recorded title block.
        if "pages" in doc and texts and not texts[0].strip():
            require(spec.get("visual_revision") == rev and spec.get("revision_region"),
                    "Record the visually verified revision and title block on the raster sheet")
        else:
            pattern = r"(?i)(?:rev(?:ision)?\.?\s*[:#-]?\s*)?" + re.escape(rev) + r"\s*"
            require(any(re.fullmatch(pattern, line.strip()) for text in texts for line in text.splitlines()),
                    "The identified revision does not match the drawing")
        refs[part] = doc
    require(refs, "Missing drawing references")
    return refs


def indices(root, spec, count):
    ref = spec["indices"]
    if isinstance(ref, str):
        path = local(root, ref)
        require(digest(path) == spec["indices_sha256"], "Changed region mask")
        ids = np.load(path, allow_pickle=False)
    else:
        require(isinstance(ref, list) and all(type(n) is int for n in ref), "Invalid vertex selection")
        ids = np.asarray(ref, dtype=np.int64)
    require(ids.ndim == 1 and ids.dtype.kind in "iu" and
            np.all((ids >= 0) & (ids < count)), "Invalid vertex indices")
    return np.unique(ids)


class Unsupported(Exception):
    """Local coverage or stability failure. Leave just this location blank."""


def supported(ok, reason):
    if not ok:
        raise Unsupported(reason)


def unit(vec):
    norm = np.linalg.norm(vec)
    supported(np.isfinite(norm) and norm > 1e-10, "Undefined direction")
    return vec / norm


def basis(axis):
    u = unit(np.cross(axis, np.eye(3)[np.argmin(abs(axis))]))
    return np.column_stack([u, np.cross(axis, u)])


def cylinder(q, seed, limit):
    # Free center, radius AND two tilt angles. The seed chooses the basin only.
    B = basis(seed)
    xy = q @ B
    rhs = (xy*xy).sum(axis=1)
    v = np.linalg.lstsq(np.c_[2*xy, np.ones(len(q))], rhs, rcond=None)[0]
    def params(t):
        return B @ t[:2], unit(seed+B@t[2:4]), t[4]
    def residual(t):
        o, n, r = params(t)
        return np.linalg.norm(np.cross(q-o, n), axis=1)-r
    radius = np.sqrt(max(v[2]+v[:2]@v[:2], 0))
    ft = least_squares(residual, [*v[:2], 0., 0., radius], loss="soft_l1",
                       f_scale=limit, max_nfev=100)
    o, n, r = params(ft.x)
    supported(ft.success and r > 0 and n@seed > .90, "Cylinder axis or radius is ambiguous")
    return o-n*(n@o), n, float(r), ft.fun


def fit(q, spec):
    limit, span = positive(spec["max_rms_mm"]), positive(spec["min_span_mm"])
    kind = spec["kind"]
    require(kind in ("plane", "cylinder"), "Use a measured plane or cylinder")
    supported(len(q) >= 48, "Insufficient independent measured returns")
    center = q.mean(axis=0)
    q = q-center
    _, sv, vh = np.linalg.svd(q, full_matrices=False)
    supported(sv[1] > 1e-7, "No two-dimensional support")
    out = dict(kind=kind, count=len(q))
    if kind == "plane":
        n = vh[2]
        basis2 = vh[:2].T
        uv = q @ basis2
        central = np.quantile(uv, [.05, .95], axis=0)
        supported(np.min(central[1]-central[0]) >= span and sv[1] > 4*sv[2],
                  "Narrow or ambiguous plane patch")
        o = np.zeros(3)
        err = q @ n
        out.update(boundary=(center+uv[ConvexHull(uv).vertices]@basis2.T).tolist())
    else:
        seed = np.asarray(spec["axis_seed"], dtype=float)
        require(seed.shape == (3,) and np.isfinite(seed).all(), "Invalid axis seed")
        o, n, r, err = cylinder(q, unit(seed), limit)
        ax = (q-o) @ n
        low, high = np.quantile(ax, [.02, .98])
        supported(high-low >= span and np.std(ax) > 4*np.std(err), "Insufficient measured wall depth")
        uv = (q-o) @ basis(n)
        angles = np.arctan2(uv[:, 1], uv[:, 0]) % (2*np.pi)
        # Check both ends independently. A ring of points on an end face
        # or two narrow strips on opposite sides cannot define this wall.
        depth = (ax-low)/(high-low)
        for cut in (depth < .4, (depth >= .25) & (depth <= .75), depth > .6):
            bins = np.unique(np.floor(angles[cut]*24/(2*np.pi)))
            supported(len(bins) >= 10, "Insufficient angular coverage through the wall depth")
        ordered = np.sort(angles)
        gaps = np.diff(ordered, append=ordered[0]+2*np.pi)
        start = ordered[(gaps.argmax()+1) % len(ordered)]
        out.update(radius=r, axial=[float(low), float(high)], start=float(start),
                   sweep=float(2*np.pi-gaps.max()))
    rms = float(np.sqrt(np.mean(err**2)))
    supported(rms <= limit and np.quantile(abs(err), .95) <= 2.5*limit,
              "Residuals exceed the selected fit budget")
    out.update(origin=(center+o).tolist(), axis=n.tolist(), rms_mm=rms)
    return out


def sample(feature, ids, xyz):
    require(isinstance(feature.get("evidence"), str) and feature["evidence"].strip(),
            "Describe the observed side, extent and mask")
    q = np.unique(xyz[ids].astype(float), axis=0)
    require(np.isfinite(q).all(), "Nonfinite observation")
    # Fixed, disjoint refits. Every point is held out of one fit.
    rng = np.random.default_rng(7103)
    q = q[rng.permutation(len(q))[:24000]]
    pairs = [fit(q[::2], feature), fit(q[1::2], feature)]
    primary = fit(q, feature)
    for f, test in zip(pairs, [q[1::2], q[::2]]):
        diff = test-np.asarray(f["origin"])
        normal = np.asarray(f["axis"])
        err = (diff @ normal if f["kind"] == "plane" else
               np.linalg.norm(np.cross(diff, normal), axis=1)-f["radius"])
        f["held_out_rms_mm"] = float(np.sqrt(np.mean(err**2)))
        supported(f["held_out_rms_mm"] <= feature["max_rms_mm"], "Independent points disagree with model")
    return primary, *pairs

# Measurement definitions apply to the analytic, fitted CAD entities. No STEP
# tessellation, reference geometry or target values enter the calculation.
KINDS = {"diameter": ("cylinder",), "axis_spacing": ("cylinder", "cylinder"),
         "axis_offset": ("cylinder", "plane"), "plane_angle": ("plane", "plane"),
         "plane_spacing": ("plane", "plane"), "unmeasured": ()}


def bounds(face, axis):
    o = np.asarray(face["origin"])
    if face["kind"] == "plane":
        t = np.asarray(face["boundary"]) @ axis
    else:
        t = o@axis+np.asarray(face["axial"])*(np.asarray(face["axis"])@axis)
    return min(t), max(t)


def measure(kind, faces):
    a = faces[0]
    if kind == "diameter":
        return 2*a["radius"]
    b = faces[1]
    p, q = (np.asarray(f["origin"]) for f in faces)
    n, m = (np.asarray(f["axis"]) for f in faces)
    angle = float(np.degrees(np.arctan2(np.linalg.norm(np.cross(n, m)), abs(n@m))))
    if kind == "plane_angle":
        return angle
    if kind == "axis_offset":
        supported(abs(angle-90) <= .5, "Axis is not parallel to the datum plane")
        direction, along = m, n
    else:
        supported(angle <= .5, "Nonparallel features need an observed measurement station")
        direction = unit(n+m if n@m >= 0 else n-m)
        along = direction
    if kind != "plane_spacing":
        spans = [bounds(f, along) for f in faces]
        lo, hi = max(s[0] for s in spans), min(s[1] for s in spans)
        supported(hi > lo, "No common measured axial span")
        # Evaluate at the midpoint of shared depth. A datum farther along
        # the axis cannot stand in for an unobserved local measurement.
        t = (lo+hi)/2
        p = p+n*((t-p@along)/(n@along))
        if kind == "axis_spacing":
            q = q+m*((t-q@along)/(m@along))
    delta = p-q
    distance = (np.linalg.norm(np.cross(delta, direction)) if kind == "axis_spacing"
                else abs(delta@direction))
    if kind != "axis_offset":
        supported(distance > max(1e-8, 3*(a["rms_mm"]+b["rms_mm"])),
                  "Cannot distinguish these two features")
    return float(distance)


def resolve(row, refs, plan, models, masks):
    kind, tag, part, names = (row[k] for k in ("kind", "tag", "part", "features"))
    unit_name = row["unit"]
    require(kind in KINDS and isinstance(names, list) and len(names) == len(KINDS[kind]),
            "Invalid dimension definition")
    require(unit_name in ("in", "mm", "deg") and
            (kind == "unmeasured" or (kind == "plane_angle") == (unit_name == "deg")), "Wrong dimension unit")
    require(part in refs and isinstance(tag, str) and re.fullmatch(r"[\w-]+(?:\.[1-9]\d*)?", tag),
            "Unknown component or tag")
    doc = refs[part]
    if "entities" in doc:
        require(any(e["handle"] == row["handle"] and e["kind"] == "DIMENSION"
                    for e in doc["entities"]), "Missing DXF dimension")
        source = dict(handle=row["handle"])
    else:
        require(row.get("region") and any(p["page"] == row["page"] for p in doc["pages"]),
                "Missing PDF page or callout region")
        source = dict(page=row["page"], region=row["region"])
    item = dict(part=part, tag=tag, revision=plan["drawings"][part]["revision"], unit=unit_name,
                kind=kind, features=names, source=source, value=None, reason="")
    if kind == "unmeasured":
        require(isinstance(row.get("reason"), str) and row["reason"].strip(), "Record why the location is blank")
        item["reason"] = row["reason"]
        return item
    maximum = positive(row["max_spread"])
    try:
        for name, expect in zip(names, KINDS[kind]):
            require(name in models and plan["features"][name]["kind"] == expect, "Unknown or incompatible feature")
            supported("reason" not in models[name], models[name].get("reason", "Insufficient coverage"))
        if len(names) == 2:
            supported(not np.intersect1d(*[masks[k] for k in names], assume_unique=True).size,
                      "Measurement uses the same observed points twice")
        values = [measure(kind, [models[name]["fits"][i] for name in names]) /
                  (25.4 if unit_name == "in" else 1.) for i in range(3)]
        item.update(spread=max(values)-min(values), max_spread=maximum)
        supported(item["spread"] <= maximum, "Independent refits disagree")
        item.update(value=values[0], refits=values[1:])
    except Unsupported as exc:
        item["reason"] = str(exc)
    return item


def write_step(path, models):
    """Export only fitted face patches. Auxiliary boundaries are not edges for inspection."""
    from OCP.BRep import BRep_Builder
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.gp import gp_Ax3, gp_Cylinder, gp_Dir, gp_Pln, gp_Pnt
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.Message import Message, Message_Warning
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Reader, STEPControl_Writer
    from OCP.TopoDS import TopoDS_Compound

    compound, builder = TopoDS_Compound(), BRep_Builder()
    builder.MakeCompound(compound)
    number = 0
    for model in models.values():
        if "fits" not in model:
            continue
        f = model["fits"][0]
        axis = np.array(f["axis"])
        frame = gp_Ax3(gp_Pnt(*f["origin"]), gp_Dir(*axis), gp_Dir(*basis(axis)[:, 0]))
        if f["kind"] == "plane":
            wire = BRepBuilderAPI_MakePolygon()
            for point in f["boundary"]:
                wire.Add(gp_Pnt(*point))
            wire.Close()
            face = BRepBuilderAPI_MakeFace(gp_Pln(frame), wire.Wire(), True).Face()
        else:
            cyl = gp_Cylinder(frame, f["radius"])
            face = BRepBuilderAPI_MakeFace(cyl, f["start"], f["start"]+f["sweep"], *f["axial"]).Face()
        require(BRepCheck_Analyzer(face).IsValid(), "Invalid reconstructed face")
        builder.Add(compound, face)
        number += 1
        model["step_face"] = number
    if not number:
        return None
    # Keep the command's JSON output free of transfer statistics.
    printers = [(p, p.GetTraceLevel()) for p in Message.DefaultMessenger_s().Printers()]
    try:
        for printer, _ in printers:
            printer.SetTraceLevel(Message_Warning)
        writer = STEPControl_Writer()
        require(writer.Transfer(compound, STEPControl_AsIs) == IFSelect_RetDone
                and writer.Write(str(path)) == IFSelect_RetDone, "Could not write STEP")
    finally:
        for printer, level in printers:
            printer.SetTraceLevel(level)
    # Remove the exporter clock and process-dependent name before hashing.
    data = path.read_bytes()
    data = re.sub(rb"FILE_NAME\([^;]*\);", b"FILE_NAME('as-built.step','2000-01-01T00:00:00',"
                  b"(''),(''),'Open CASCADE','Open CASCADE','');", data, count=1)
    data = re.sub(rb"'Open CASCADE STEP translator [0-9.]+ [0-9]+", b"'Reconstructed surfaces", data)
    occurrence = count(1)
    data = re.sub(rb"NEXT_ASSEMBLY_USAGE_OCCURRENCE\('\d+'",
                  lambda _: f"NEXT_ASSEMBLY_USAGE_OCCURRENCE('{next(occurrence)}'".encode(), data)
    path.write_bytes(data)
    reader = STEPControl_Reader()
    require(reader.ReadFile(str(path)) == IFSelect_RetDone and reader.TransferRoots() > 0 and
            BRepCheck_Analyzer(reader.OneShape()).IsValid(), "Reconstructed STEP failed readback")
    return digest(path)


def build(project: Path, review: Path, plan_path: Path, output: Path):
    """Create a new private model and receipt. Leave the engine's jobs and inputs intact."""
    review = review.resolve()
    output = output.resolve()
    require(not output.exists() and not output.is_relative_to((project / "inputs").resolve()),
            "Choose a new model folder outside project inputs")
    index = read(review / "review.json")
    plan = read(plan_path)
    sid = plan["scan"]
    require(sid in index["scans"], "Scan is not in the review package")
    scan = index["scans"][sid]
    path = local(review, scan["file"])
    require(path.name == sid+".ply" and digest(path) == scan["sha256"] == plan["scan_sha256"],
            "Scan changed or wrong observed export")
    xyz = observed(path, scan)
    refs = verify_references(project, index, plan)
    models, masks = {}, {}
    for name, spec in plan["features"].items():
        ids = indices(plan_path.parent, spec, len(xyz))
        masks[name] = ids
        model = dict(kind=spec["kind"], evidence=spec["evidence"], selected=len(ids),
                     mask_sha256=sha256(ids.astype("<i8").tobytes()).hexdigest())
        try:
            model["fits"] = sample(spec, ids, xyz)
        except (Unsupported, np.linalg.LinAlgError) as exc:
            model["reason"] = str(exc)
        models[name] = model
    tags = [row["tag"] for row in plan["checks"]]
    require(len(tags) == len(set(tags)), "Duplicate measurement location")
    checks = []
    used = set()
    for row in plan["checks"]:
        item = resolve(row, refs, plan, models, masks)
        # A repeated datum is fine. An identical set of observed entities
        # cannot stand in for a second physical location of the same check.
        if item["value"] is not None:
            signature = (row["part"], row["tag"].split(".")[0], row["kind"],
                         tuple(sorted(models[k]["mask_sha256"] for k in row["features"])))
            if signature in used:
                item.update(value=None, reason="Same observations as a previous location")
                item.pop("refits", None)
            used.add(signature)
        checks.append(item)
    result = dict(format="rigil-as-built-v1", scan=sid, scan_sha256=scan["sha256"],
                  plan_sha256=digest(plan_path), drawings=plan["drawings"], features=models, checks=checks)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp)/"model"
        stage.mkdir()
        result["step_sha256"] = write_step(stage / "as-built.step", models)
        receipt = stage / "evidence.json"
        receipt.write_text(json.dumps(result, indent=2, allow_nan=False)+"\n", encoding="utf-8")
        result_hash = digest(receipt)
        stage.rename(output)
    return dict(file=str(output/"evidence.json"), sha256=result_hash, scan_sha256=scan["sha256"],
                faces=sum("fits" in v for v in models.values()),
                recovered=[i["tag"] for i in checks if i["value"] is not None],
                blank={i["tag"]: i["reason"] for i in checks if i["value"] is None})
