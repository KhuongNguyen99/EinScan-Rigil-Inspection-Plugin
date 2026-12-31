"""Create a fictional two-hole coupon and its worked report in a new directory."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pymupdf as pdf

from industrial_report import export

INK = (.06, .18, .25)


def coupon(folder):
    folder.mkdir(parents=True, exist_ok=False)
    with pdf.open() as doc:
        p = doc.new_page(width=400, height=340)

        def stroke(a, b):
            p.draw_line(a, b, color=INK, width=.65)

        def span(a, b, label, x, y):
            stroke(a, b)
            for u, v in (a, b):
                stroke((u-3, v+3), (u+3, v-3))
            p.insert_text((x, y), label, fontsize=11, color=INK)

        p.draw_rect((80, 96, 320, 216), color=INK)
        p.draw_rect((80, 272, 320, 287), color=INK)
        for x in (140, 260):
            p.draw_circle((x, 156), 15, color=INK)
            stroke((x-20, 156), (x+20, 156))
            stroke((x, 135), (x, 224))
        for x in (80, 320):
            stroke((x, 60), (x, 92))
        for y in (96, 216):
            stroke((324, y), (365, y))
        span((80, 65), (320, 65), "4.000 ± 0.010", 164, 57)
        span((359, 96), (359, 216), "2.000", 364, 160)
        p.insert_text((364, 172), "±.010", fontsize=10, color=INK)
        span((140, 231), (260, 231), "(2.000)", 181, 246)
        for x in (140, 260):
            stroke((x+11, 145), (200, 118))
        p.insert_text((150, 113), "2x Ø0.500 ± 0.005", fontsize=11, color=INK)
        stroke((257, 282), (285, 311))
        p.insert_text((287, 315), "0.250 ± 0.010", fontsize=11, color=INK)
        p.get_pixmap(matrix=pdf.Matrix(4, 4)).save(folder/"drawing.png")

        # A synthetic sample of the front face only. No back-face evidence.
        scan = doc.new_page(width=400, height=340)
        cloud = []
        for j in range(90):
            for i in range(180):
                x, y = (i+.5)*4.004/180, (j+.5)*2.001/90
                if any((x-a)**2+(y-1)**2 < r*r for a, r in [(1, .2505), (3.002, .254)]):
                    continue
                point = [round(x*25.4, 4), round(y*25.4, 4), 0]
                cloud.append(point)
        # Batch points by color for a compact, deterministic vector projection.
        for k in range(4):
            shape = scan.new_shape()
            for x, y, _ in cloud[k::4]:
                a, b = 80+x*60/25.4, 96+y*60/25.4
                shape.draw_rect((a-.62, b-.62, a+.62, b+.62))
            shape.finish(color=None, fill=(.17+.028*k, .34+.03*k, .45+.028*k))
            shape.commit()
        scan.get_pixmap(matrix=pdf.Matrix(4, 4), alpha=True).save(folder/"front.png")
        (folder/"points.json").write_text(json.dumps(cloud), encoding="ascii")
    rows = [
        dict(tag="D01", feature="Length", nominal=4, tolerance=.010, values=[4.004]),
        dict(tag="D02", feature="Width", nominal=2, tolerance=.01, values=[2.001]),
        dict(tag="D03", feature="Bore diameter", nominal=.5, tolerance=.005, values=[.501, .508]),
        dict(tag="D04", feature="Bore pitch", nominal=2, reference=True, values=[2.002]),
        dict(tag="D05", feature="Thickness", nominal=.25, tolerance=.01, values=[None])
    ]
    for row in rows:
        row["unit"] = "in"
    tags = [dict(tag=r["tag"], x=x, y=y) for r, (x, y) in zip(rows,
            [(.5, .105), (.945, .403), (.36, .376), (.38, .718), (.685, .94)], strict=True)]
    dims = [
        dict(tag="D01", kind="horizontal", a=[.2, .282], b=[.8, .282], label=[.5, .135], layout="inline"),
        dict(tag="D02", kind="vertical", a=[.8, .282], b=[.8, .635], label=[.91, .46]),
        dict(tag="D03.1", kind="leader", a=[.312, .459], label=[.14, .46]),
        dict(tag="D03.2", kind="leader", a=[.674, .422], label=[.71, .222]),
        dict(tag="D04", kind="horizontal", a=[.35, .459], b=[.65, .459], label=[.5, .805], layout="inline")
    ]
    part = dict(name="Mounting coupon", part="DEMO-PLATE", revision="A")
    component = dict(**part, measurements=rows, drawing=dict(image="drawing.png", tags=tags),
                     scans=[dict(image="front.png", title="Front", dimensions=dims)])
    job = dict(**part, report_revision="1", project="Synthetic example", company="Example Works",
               date="2000-01-01", inspector="Example", points="points.json", hero="front.png", components=[component])
    source = folder/"job.json"
    source.write_text(json.dumps(job, indent=2), encoding="utf-8")
    return source


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    root = cli.parse_args().directory
    print(json.dumps(export(coupon(root), root/"report"), indent=2))
