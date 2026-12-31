"""One display model for both industrial formats. Never import a previous report."""
from __future__ import annotations

from base64 import b64encode
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
import json
import math
from pathlib import Path
import re

from report_template import MONTHS, number

FORMAT = "rigil-industrial-v1"
MISSING = "—"
THEME = Path(__file__).resolve().parents[1] / "templates" / "industrial"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def field(data, key, default=None):
    raw = data.get(key, default)
    require(isinstance(raw, (str, int)) and not isinstance(raw, bool), "Invalid " + key)
    s = " ".join(str(raw).split())
    require(s or default == "", "Missing " + key)
    return s


def local(root, name):
    rel = Path(name)
    require(not rel.anchor and ":" not in str(name), "Relative asset path required")
    path = (root / rel).resolve()
    require(path.is_relative_to(root) and path.is_file(), "Invalid local asset " + str(name))
    return path


def asset(root, name):
    data = local(root, name).read_bytes()
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        kind = "png"
    elif data.startswith(b"\xff\xd8\xff"):
        kind = "jpeg"
    else:
        raise ValueError("PNG or JPEG required")
    return "data:image/" + kind + ";base64," + b64encode(data).decode("ascii")


def fmt(n, unit, *, signed=False, exact=False, suffix=True):
    if n is None:
        return MISSING
    places = 3 if unit == "deg" else 4
    # Decimal comparisons and subtractions happen before display rounding.
    s = format(n, "f") if exact else format(n.quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP), "f")
    if exact:
        whole, _, frac = s.partition(".")
        s = whole + "." + frac.rstrip("0").ljust(places, "0")
    if not Decimal(s):
        s = s.lstrip("-")
    if signed and Decimal(s) > 0:
        s = "+" + s
    return s + ("°" if suffix and unit == "deg" else "")


def measurement(raw):
    tag, unit = field(raw, "tag"), field(raw, "unit")
    require(re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,7}", tag), "Invalid base tag " + tag)
    require(unit in ("in", "mm", "deg"), tag + " needs in, mm or deg")
    n = number(raw["nominal"])
    require(n is not None, tag + " needs a nominal")
    feature = field(raw, "feature")
    ref = raw.get("reference", False)
    require(isinstance(ref, bool), tag + " reference must be a boolean")
    sym = number(raw.get("tolerance"))
    lo, hi = number(raw.get("lower_limit")), number(raw.get("upper_limit"))
    minus, plus = number(raw.get("minus")), number(raw.get("plus"))
    require(sum((sym is not None, minus is not None or plus is not None,
                 lo is not None or hi is not None, ref)) <= 1, tag + " conflicting limits")
    if sym is not None:
        minus = plus = sym
    if minus is not None or plus is not None:
        require(minus is not None and plus is not None and min(minus, plus) >= 0,
                tag + " needs nonnegative minus and plus")
        lo, hi = n - minus, n + plus
    require(lo is None or hi is None or lo <= hi, tag + " inverted limits")
    display = fmt(n, unit, exact=True)
    if lo is not None and hi is not None:
        if lo > n or hi < n:
            display += " [" + fmt(lo, unit, exact=True, suffix=False) + " to " + fmt(hi, unit, exact=True, suffix=False) + "]"
        elif n - lo == hi - n:
            display += " ± " + fmt(hi - n, unit, exact=True, suffix=False)
        else:
            display += " +" + fmt(hi-n, unit, exact=True, suffix=False) + " / -" + fmt(n-lo, unit, exact=True, suffix=False)
    elif lo is not None or hi is not None:
        display += "  " + ("min " if lo is not None else "max ") + fmt(lo if lo is not None else hi, unit, exact=True)
    if ref and "(ref" not in feature.lower():
        feature += " (ref.)"
    limits = ""
    if lo is not None or hi is not None:
        limits = " – ".join(fmt(v, unit, exact=True) for v in (lo, hi)) + ("" if unit == "deg" else " " + unit)
    vals = raw["values"]
    require(isinstance(vals, list), tag + " needs an ordered values array")
    vals = vals or [None]
    readings = []
    directions = set()
    for i, value in enumerate(vals, start=1):
        loc = tag if len(vals) == 1 else f"{tag}.{i}"
        v = number(value)
        bad = ""
        if v is not None:
            if lo is not None and v < lo:
                bad = "low"
            if hi is not None and v > hi:
                bad = "high"
            if bad:
                directions.add(bad)
        readings.append(dict(tag=loc, value=fmt(v, unit), missing=v is None,
                             deviation=fmt(v-n if v is not None else None, unit, signed=True), violation=bad))
    reason = raw.get("callout") or ""
    if reason is True:
        reason = field(raw, "reason", "") or "Check this feature."
    require(isinstance(reason, str), tag + " invalid callout")
    reason = " ".join(reason.split())
    if directions and not reason:
        if len(directions) == 2:
            reason = "Readings below and above limits."
        elif "low" in directions:
            reason = "Below minimum of " + fmt(lo, unit, exact=True) + ("" if unit == "deg" else " " + unit)
        else:
            reason = "Above maximum of " + fmt(hi, unit, exact=True) + ("" if unit == "deg" else " " + unit)
    return dict(tag=tag, feature=feature, nominal=display, unit=unit, limits=limits, readings=readings,
                missing=any(v is None for v in vals), callout=reason)


def read_cloud(root, name):
    if not name:
        return []
    path = local(root, name)
    points = json.loads(path.read_text(encoding="utf-8"))
    require(len(points) > 0, "Empty point set")
    step = max(1, math.ceil(len(points) / 48000))
    out = []
    for pt in points[::step]:
        require(len(pt) == 3 and all(math.isfinite(float(v)) for v in pt), "Invalid 3D point")
        out.append([round(float(v), 4) for v in pt])
    return out


def apply_reconstruction(root, raw):
    """Bind reviewed CAD recoveries privately, before formatting or comparing limits."""
    spec = raw["reconstruction"]
    path = local(root, spec["file"])
    content = path.read_bytes()
    require(sha256(content).hexdigest() == spec["sha256"], "Reconstruction evidence changed")
    record = json.loads(content, parse_float=Decimal)
    require(record["format"] == "rigil-as-built-v1" and record["scan_sha256"] == spec["scan_sha256"],
            "Reconstruction belongs to a different scan")
    if record["step_sha256"]:
        step = local(path.parent, "as-built.step")
        require(sha256(step.read_bytes()).hexdigest() == record["step_sha256"], "Reconstructed model changed")
    targets = {}
    for c in raw["components"]:
        for row in c["measurements"]:
            for i in range(len(row["values"])):
                key = row["tag"] if len(row["values"]) == 1 else f"{row['tag']}.{i+1}"
                require(key not in targets, "Ambiguous location " + key)
                targets[key] = (c, row, i)
    require(isinstance(spec["reviewed"], list), "List the reviewed recovered locations")
    selected = set(spec["reviewed"])
    seen = set()
    for item in record["checks"]:
        key = item["tag"]
        require(key in targets and key not in seen, "Unmatched reconstruction location " + key)
        seen.add(key)
        c, row, i = targets[key]
        require(item["part"] == c["part"] and item["revision"] == str(c["revision"])
                and item["unit"] == row["unit"], "Check drawing, revision and units for " + key)
        require(row["values"][i] is None, "Reconstruction may only target a blank location: " + key)
        if key in selected:
            require(record["step_sha256"] and not item["reason"] and item["value"] is not None
                    and item["features"] and item["spread"] <= item["max_spread"]
                    and all(len(record["features"][k].get("fits", [])) == 3
                            and record["features"][k].get("step_face") for k in item["features"]),
                    "Unsupported reconstruction for " + key)
            row["values"][i] = item["value"]
    require(selected <= seen, "Reviewed tag absent from reconstruction")


def load_job(source):
    root = source.resolve().parent
    raw = json.loads(source.read_text(encoding="utf-8-sig"), parse_float=Decimal)
    if "reconstruction" in raw:
        apply_reconstruction(root, raw)
    job = {k: field(raw, k) for k in ("part", "name", "revision")}
    job.update({k: field(raw, k, "") for k in ("company", "project", "inspector", "model")})
    job["report_revision"] = field(raw, "report_revision", "1")
    job["date"] = ""
    job["date_label"] = "INSPECTION DATE"
    stamp = raw.get("date")
    if not stamp and raw.get("capture_time_utc"):
        stamp = raw["capture_time_utc"][:10]
        job["date_label"] = "SCAN DATE (UTC)"
    if stamp:
        d = date.fromisoformat(stamp)
        job["date"] = f"{MONTHS[d.month-1]} {d.day}, {d.year}"
    job["cloud"] = read_cloud(root, raw.get("points"))
    job["logo"] = asset(root, raw["logo"]) if raw.get("logo") else ""
    components, seen, units = [], set(), set()
    for c in raw["components"]:
        item = {k: field(c, k) for k in ("part", "name", "revision")}
        rows = [measurement(r) for r in c["measurements"]]
        require(rows, "A component needs dimensions")
        for row in rows:
            require(row["tag"] not in seen, "Repeated tag " + row["tag"])
            seen.add(row["tag"])
            units.add(row["unit"])
        require(c["scans"], "Missing scan view")
        item.update(measurements=rows, paired=bool(c.get("paired", False)),
                    thumbnail=asset(root, c.get("thumbnail") or c["scans"][0]["image"]),
                    details=[dict(title=field(v, "title"), image=asset(root, v["image"])) for v in c.get("details", [])])
        require(len(item["details"]) <= 2, "Use up to two context panels")
        item["drawing"] = dict(c["drawing"], image=asset(root, c["drawing"]["image"]))
        item["scans"] = [dict(v, title=field(v, "title"), image=asset(root, v["image"])) for v in c["scans"]]
        components.append(item)
    require(components and not {"in", "mm"} <= units, "Use one length unit per report")
    job["components"] = components
    job["partial"] = any(r["missing"] and any(not v["missing"] for v in r["readings"])
                         for c in components for r in c["measurements"])
    job["hero"] = asset(root, raw["hero"]) if raw.get("hero") else components[0]["thumbnail"]
    job["units"] = "     /     ".join(v for k, v in (("in", "Lengths in inches (in)"), ("mm", "Lengths in millimeters (mm)"),
                                                     ("deg", "Angles in degrees (°)")) if k in units)
    job["format"] = FORMAT
    return job
