"""Export an immutable industrial PDF and a matching self-contained HTML viewer."""
from __future__ import annotations

from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from industrial_data import THEME, load_job, require
from industrial_panels import build_panels
from industrial_pdf import render


def viewer(job, panels, pdf_name, data):
    public = dict(job, pdf_name=pdf_name, pdf="data:application/pdf;base64,"+b64encode(data).decode("ascii"))
    public["components"] = []
    for c, group in zip(job["components"], panels, strict=True):
        copy = {k: c[k] for k in ("name", "part", "revision", "thumbnail", "paired", "measurements")}
        copy["drawing"] = {"svg": group[0].svg()}
        copy["scans"] = [dict(title=src["title"], svg=scene.svg())
                         for src, scene in zip(c["scans"], group[1:], strict=True)]
        public["components"].append(copy)
    html = (THEME / "viewer.html").read_text(encoding="utf-8")
    tokens = {"@@CSS@@": (THEME / "viewer.css").read_text(encoding="utf-8"),
              "@@JS@@": (THEME / "viewer.js").read_text(encoding="utf-8"),
              "@@DATA@@": json.dumps(public, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")}
    for k, v in tokens.items():
        require(html.count(k) == 1, "Check the HTML template token " + k)
        html = html.replace(k, v)
    return html.encode("utf-8")


def export(source: Path, output: Path):
    job = load_job(source)
    panels = [build_panels(c) for c in job["components"]]
    base = re.sub(r"[^A-Za-z0-9_-]+", "-", job["part"]+"-Dimensional-Check-Report-R"+job["report_revision"]+"-Industrial")
    require(len(base) <= 170, "Shorten part number or revision")
    pdf = render(job, panels)
    html = viewer(job, panels, base+".pdf", pdf)
    pair = {base+".pdf": pdf, base+".html": html}
    output = output.absolute()
    output.parent.mkdir(exist_ok=True, parents=True)
    if output.exists():
        require(output.is_dir() and not output.is_symlink() and set(x.name for x in output.iterdir()) == set(pair)
                and all((output/name).read_bytes() == buf for name, buf in pair.items()),
                "Choose a new output directory. Existing results left unchanged.")
    else:
        with TemporaryDirectory(dir=output.parent) as tmp:
            staging = Path(tmp)/"pair"
            staging.mkdir()
            for name, buf in pair.items():
                (staging/name).write_bytes(buf)
            staging.rename(output)
    return {str(output/name): sha256(buf).hexdigest() for name, buf in pair.items()}
