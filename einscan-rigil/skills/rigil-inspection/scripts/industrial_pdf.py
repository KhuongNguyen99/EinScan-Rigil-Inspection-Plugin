"""Industrial Letter master. All spaces and sizes are PDF points."""
from __future__ import annotations

import pymupdf as pdf

from industrial_data import MISSING, require
from industrial_panels import image_bytes, status
from report_template import (BODY, INK, MUTED, OUT, STRIPE, TEAL, WHITE, YELLOW,
                             FONT_FILES, fill, font, jump, link, rgb, rule, text as print_text)

FONT_FILES.update(mono="consola", monob="consolab")


def text(p, x, y, value, size=10.4, color=BODY, style="regular", align="left", width=None):
    if font(style)[1] is None:
        value = str(value).replace(MISSING, "-").replace("–", "-")
        if any(ord(ch) > 255 for ch in value):
            raise ValueError("This label requires a compatible installed font")
    return print_text(p, x, y, value, size, color, style, align, width)


PAPER, TINT, FINE, LESS, DARK = map(rgb, ("F0F6F7", "E4F1F0", "D3E2E5", "536D7C", "45494D"))


def line(p, x, y, u, v, color=FINE, width=.7):
    p.draw_line((x, y), (u, v), color=color, width=width)


def arrow(p, x, y):
    line(p, x-8, y, x, y, TEAL, 1)
    p.draw_polyline([(x-3, y-3), (x, y), (x-3, y+3)], color=TEAL, width=1.1)


def art(p, uri, box):
    p.insert_image(box, stream=image_bytes(uri), keep_proportion=True)


def grid(p, x, y, u, v):
    fill(p, x, y, u-x, v-y, PAPER)
    for a in range(x+21, u, 21):
        line(p, a, y, a, v, rgb("DFECEE"), .36)
    for b in range(y+21, v, 21):
        line(p, x, b, u, b, rgb("DFECEE"), .36)
    for a, b in [(x+11, y+11), (u-11, y+11), (x+11, v-11), (u-11, v-11)]:
        line(p, a-3.4, b, a+3.4, b, rgb("8DB5BA"))
        line(p, a, b-3.4, a, b+3.4, rgb("8DB5BA"))


def counts(rows):
    return len(rows), sum(bool(r["callout"]) for r in rows), sum(r["missing"] for r in rows)


def totals(rows):
    n, flags, missing = counts(rows)
    term = "incomplete" if any(r["missing"] and any(not v["missing"] for v in r["readings"]) for r in rows) else "not measured"
    return f"{n} dimension{'s' if n != 1 else ''}     /     {missing} {term}     /     {flags} callout{'s' if flags != 1 else ''}"


def chunks(rows, size):
    """Continue very long registers without renumbering locations or recalculating counts."""
    for r in rows:
        readings = r["readings"]
        if len(readings) <= size:
            yield r
        else:
            for offset in range(0, len(readings), size):
                yield dict(r, readings=readings[offset:offset+size])


def batches(rows, capacity, height):
    current, used = [], 0
    for r in rows:
        h = height(r)
        require(h <= capacity, "Too many locations for one row " + r["tag"])
        if used + h > capacity:
            yield current
            current, used = [], 0
        current.append(r)
        used += h
    if current:
        yield current


def summary_height(r):
    return max(41.5, 10 + 14 * len(r["readings"]))


def tag_batches(rows, locations):
    groups, current, line_no, used = [], [], 1, 0
    for row in rows:
        for val in row["readings"]:
            if val["tag"] not in locations:
                continue
            w = max(25, 5.4*len(val["tag"])+6)
            if used + w > 505:
                line_no += 1
                used = 0
            if line_no == 3:
                groups.append(current)
                current, line_no = [], 1
            current.append((line_no, w, row, val))
            used += w
    return groups + [current]


def plan(job):
    cs = job["components"]
    rows = [r for c in cs for r in c["measurements"]]
    pages = [("cover", None, None)]
    for i in range(0, len(cs), 4):
        pages.append(("index", i, cs[i:i+4]))
    summary = len(pages)+1
    flagged = [r for r in rows if r["callout"]]
    for group in list(batches(chunks(flagged, 26), 380, summary_height)) or [[]]:
        pages.append(("summary", None, group))
    first, targets, views = {}, {}, {}
    for i, c in enumerate(cs):
        first[i] = len(pages)+1
        for part in batches(chunks(c["measurements"], 32), 426, lambda r: max(17, 2.5+13*len(r["readings"]))):
            for r in part:
                targets.setdefault(r["tag"], len(pages)+1)
                for reading in r["readings"]:
                    targets[reading["tag"]] = len(pages)+1
            pages.append(("table", i, part))
    destinations = {}
    for i, c in enumerate(cs):
        views[i] = len(pages)+1
        remaining = {v["tag"] for r in c["measurements"] for v in r["readings"]}
        present = {d["tag"] for s in c["scans"] for d in s["dimensions"]}
        for start in range(0, len(c["scans"]), 2):
            pair = c["scans"][start:start+2]
            tags = {d["tag"] for s in pair for d in s["dimensions"]}
            if start == 0:
                tags |= remaining - present
            for labels in tag_batches(c["measurements"], tags):
                for _, _, _, v in labels:
                    destinations.setdefault(v["tag"], len(pages)+1)
                pages.append(("view", i, (start, labels)))
    return dict(pages=pages, rows=rows, partial=job["partial"], first=first, targets=targets, views=views,
                destinations=destinations, summary=summary)


def row_links(p, r, dest, top, h, step):
    targets = [dest[v["tag"]] for v in r["readings"]]
    if len(set(targets)) == 1:
        link(p, (34, top, 758, top+h), targets[0])
    else:
        y = top + (h-len(targets)*step)/2
        for i, target in enumerate(targets):
            lo = top if not i else y+i*step
            hi = top+h if i+1 == len(targets) else y+(i+1)*step
            link(p, (34, lo, 758, hi), target)


def cover(p, job):
    if job["logo"]:
        art(p, job["logo"], (33, 27, 169, 77))
    else:
        # Neutral drawing mark when a private company logo was not supplied.
        for radius in [19, 9]:
            p.draw_circle((60, 52), radius, width=1.5, color=TEAL)
        line(p, 33, 52, 87, 52, INK, 1)
        line(p, 60, 25, 60, 79, INK, 1)
    text(p, 758, 43, (job["company"] or job["name"]).upper(), 10.3, INK, "bold", "right", 524)
    text(p, 758, 63, job["project"], 12.6, LESS, "regular", "right", 524)
    line(p, 34, 94, 758, 94, FINE, 1)
    fill(p, 34, 92.7, 72, 2.6, TEAL)
    grid(p, 391, 115, 758, 456)
    art(p, job["hero"], (413, 127, 736, 444))
    text(p, 34, 197, job["part"], 16, TEAL, "monob", width=340)
    text(p, 32, 260, "Dimensional", 48, INK, "title")
    text(p, 32, 306, "Check Report", 48, INK, "title", width=346)
    text(p, 34, 352, job["name"], 23, INK, "semi", width=340)
    text(p, 35, 384, "Revision "+job["report_revision"], 14, TEAL, "semi", width=335)
    line(p, 34, 480, 758, 480, INK, 1.1)
    for x, label, key in [(34, job["date_label"], "date"), (285, "INSPECTOR", "inspector"), (527, "DRAWING REVISION", "revision")]:
        if x != 34:
            line(p, x-15, 496, x-15, 540)
        text(p, x, 508, label, 8.6, LESS, "bold")
        text(p, x, 534, job[key] or MISSING, 13, INK, "semi", width=217)
    rule(p, 558)
    if job["model"]:
        text(p, 34, 582, "MODEL", 8.6, TEAL, "bold")
        text(p, 86, 582, job["model"], 10.4, LESS, width=620)
    text(p, 758, 582, "01", 11.2, INK, "monob", "right")


def legend(p, x, y):
    for a, label, color in ((x, "Callout", YELLOW), (x+69, "Unmeasured", DARK)):
        fill(p, a, y-9, 11, 11, color)
        text(p, a+17, y, label, 9.8, INK, "semi")


def frame(p, job, spec, num, kind, idx):
    fill(p, 34, 19, 5, 13, TEAL)
    text(p, 47, 29.6, job["company"] or "Inspection", 10.7, INK, "bold", width=103)
    line(p, 157, 20, 157, 31, FINE, 1)
    text(p, 170, 29.8, "Dimensional Check Report", 10.2, LESS, "semi")
    text(p, 346, 29.8, "REV  "+job["report_revision"], 9.3, TEAL, "monob", width=78)
    text(p, 758, 29.8, job["part"]+"   /   DRAWING REV "+job["revision"], 10, INK, "monob", "right", 308)
    rule(p, 42)
    if kind in ("table", "view"):
        label = "MEASUREMENTS" if kind == "table" else "DRAWING & SCAN"
        text(p, 34, 69, label, 9.1, TEAL, "bold")
        line(p, 136, 57, 136, 72, FINE, 1)
        text(p, 148, 72, job["components"][idx]["name"], 22, INK, "bold", width=451)
        if kind == "view":
            a = spec["views"][0]
            text(p, 758, 69, f"Sheet {num-a+1} of {len(spec['pages'])-a+1}", 10.5, MUTED, "semi", "right")
        else:
            legend(p, 615, 70)
    else:
        text(p, 33, 82, "Component index" if kind == "index" else "Measurement summary", 27, INK, "bold")
        text(p, 758, 79, job["name"], 12, TEAL, "semi", "right", 355)
    rule(p, 573)
    text(p, 34, 593, job["inspector"], 9.4, INK, "semi", width=93)
    text(p, 132, 593, job["date"], 9.3, LESS, width=143)
    if kind == "view":
        target = spec["first"][idx]
        jump(p, 435, 593, "Measurements   p. "+str(target), target, 9.7, "right", 122)
    if kind != "index":
        jump(p, 476, 593, "Contents", 2, 9.7, "left", 65)
    if kind != "summary":
        jump(p, 551, 593, "Summary", spec["summary"], 9.7, "left", 70)
    text(p, 758, 594, f"{num:02d} / {len(spec['pages']):02d}", 11.2, INK, "monob", "right")


def header(p, top, fields):
    fill(p, 34, top, 724, 30, INK)
    for x, label, align in fields:
        text(p, x, top+19, label, 10, WHITE, "semi", align)


def index(p, spec, start, group):
    fill(p, 34, 104, 724, 56, TINT)
    text(p, 48, 128, "Measurement summary", 13.7, INK, "bold")
    text(p, 48, 146, totals(spec["rows"]), 10.1, BODY, "semi")
    text(p, 718, 137, "Page "+str(spec["summary"]), 11.8, TEAL, "semi", "right")
    arrow(p, 741, 133)
    link(p, (34, 104, 758, 160), spec["summary"])
    header(p, 178, [(48, "Component", "left"), (303, "Dimensions", "center"), (393, "Callouts", "center"),
                    (477, "Incomplete" if spec["partial"] else "Unmeasured", "center"), (579, "Measurements", "center"), (697, "Drawing & scan", "center")])
    for j, c in enumerate(group):
        top = 208 + 86*j
        mid = top + 43
        if j % 2:
            fill(p, 34, top, 724, 86, STRIPE)
        art(p, c["thumbnail"], (47, mid-30, 107, mid+30))
        text(p, 122, mid-3, c["name"], 12.8, INK, "bold", width=137)
        text(p, 122, mid+14, c["part"]+"  /  Rev "+c["revision"], 9.5, LESS, "mono", width=136)
        n, flags, missing = counts(c["measurements"])
        text(p, 303, mid+4, str(n), 12, INK, "semi", "center")
        for x, count, bg, fg in [(393, flags, YELLOW, INK), (477, missing, DARK, WHITE)]:
            if count:
                fill(p, x-12, mid-10, 24, 20, bg)
            text(p, x, mid+4, str(count) if count else MISSING, 11.1, fg if count else LESS, "semi", "center")
        for x, target in [(579, spec["first"][start+j]), (697, spec["views"][start+j])]:
            text(p, x-3, mid+4, "p. "+str(target), 11, TEAL, "semi", "center")
            arrow(p, x+28, mid+.6)
            link(p, (x-49, top+5, x+49, top+81), target)
        line(p, 34, top+86, 758, top+86)


def summary(p, job, spec, group):
    text(p, 34, 112, totals(spec["rows"]), 12, INK, "semi")
    text(p, 34, 139, job["units"], 10.4, TEAL, "semi")
    legend(p, 615, 139)
    header(p, 152, [(46, "Tag", "left"), (103, "Feature", "left"), (335, "Value", "right"),
                    (468, "Deviation from nominal", "right"), (489, "Review focus", "left"), (733, "Page", "center")])
    top = 182
    if not group:
        text(p, 46, top+26, "No callouts", 11, MUTED, "semi")
    for i, r in enumerate(group):
        target = spec["targets"][r["readings"][0]["tag"]]
        h = summary_height(r)
        mid = top + h/2
        if i % 2:
            fill(p, 34, top, 724, h, STRIPE)
        text(p, 103, mid+3.5, r["feature"], 10.4, BODY, "semi", width=158)
        for j, v in enumerate(r["readings"]):
            y = mid+3.6 + (j-(len(r["readings"])-1)/2)*14
            bg, fg = status(r, v)
            fill(p, 43, y-10.6, 46, 14, rgb(bg))
            text(p, 66, y, v["tag"], 10.3, rgb(fg), "bold", "center", 44)
            text(p, 335, y, v["value"], 10.4, INK, "semi", "right", 68)
            bad = v["violation"]
            text(p, 468, y, v["deviation"], 10.6, OUT if bad else BODY, "bold" if bad else "regular", "right", 112)
        reason = r["callout"]
        parts = [reason]
        if len(reason) > 42:
            at = min([i for i, ch in enumerate(reason) if ch == " "] or [len(reason)], key=lambda i: abs(i-len(reason)/2))
            parts = (reason[:at], reason[at:].strip())
        for j, s in enumerate(parts):
            text(p, 489, mid+3.4+(j-(len(parts)-1)/2)*13.5, s, 10.2, BODY, width=211)
        if len({spec["targets"][v["tag"]] for v in r["readings"]}) > 1:
            for j, v in enumerate(r["readings"]):
                y = mid+3.5 + (j-(len(r["readings"])-1)/2)*14
                text(p, 729, y, str(spec["targets"][v["tag"]]), 10.6, TEAL, "bold", "center")
        else:
            text(p, 729, mid+3.5, str(target), 10.6, TEAL, "bold", "center")
            arrow(p, 747, mid)
        line(p, 34, top+h, 758, top+h)
        row_links(p, r, spec["targets"], top, h, 14)
        top += h


def table(p, c, spec, idx, group):
    target = spec["destinations"][group[0]["readings"][0]["tag"]]
    fill(p, 34, 88, 724, 24, TINT)
    text(p, 45, 103.5, c["part"]+"    /    Rev "+c["revision"], 10.2, INK, "monob", width=206)
    n = len(c["measurements"])
    text(p, 264, 103.5, f"{n} dimension{'s' if n != 1 else ''}", 10, BODY, "semi")
    text(p, 725, 103.5, "Drawing & scan     p. "+str(target), 10.2, TEAL, "semi", "right")
    arrow(p, 746, 100)
    link(p, (548, 88, 758, 112), target)
    header(p, 112, [(45, "Tag", "left"), (109, "Feature", "left"), (443, "Nominal ± tolerance", "right"),
                    (584, "Value", "right"), (744, "Deviation from nominal", "right")])
    count = sum(len(r["readings"]) for r in group)
    lead = min(14.8, (426-2.5*len(group))/count)
    pad = min(17, (426-lead*count)/len(group))
    top = 142
    for i, r in enumerate(group):
        flag = bool(r["callout"])
        n = len(r["readings"])
        h = pad + lead*n
        y = top+h/2+3.6
        if flag or i % 2:
            fill(p, 34, top, 724, h, YELLOW if flag else STRIPE)
        if flag:
            fill(p, 34, top, 2.8, h, rgb("D2A318"))
        text(p, 109, y, r["feature"], 10.7, BODY, width=187)
        text(p, 443, y, r["nominal"], 10.6, BODY, "regular", "right", 138)
        for j, v in enumerate(r["readings"]):
            yy = y+(j-(n-1)/2)*lead
            if v["missing"]:
                w = min(55, max(26, 6.1*len(v["tag"])+5))
                fill(p, 42, yy-9.9, w, 12.5, DARK)
                text(p, 42+w/2, yy, v["tag"], 9.7, WHITE, "semi", "center", w-2)
            else:
                text(p, 45, yy, v["tag"], 10.9, INK if flag else TEAL, "bold", width=54)
            text(p, 584, yy, v["value"], 10.9, MUTED if v["missing"] else INK, "semi", "right", 120)
            bad = v["violation"]
            text(p, 744, yy, v["deviation"], 10.9, OUT if bad else BODY, "bold" if bad else "regular", "right", 62 if bad else 120)
            if bad:
                o = -1 if bad == "high" else 1
                p.draw_polyline([(674, yy-3.6+o*3), (670.5, yy-3.6-o*2.5), (677.5, yy-3.6-o*2.5)],
                                closePath=True, color=None, fill=OUT)
        line(p, 37 if flag else 34, top+h, 758, top+h, rgb("E0CCA0") if flag else FINE, .42)
        row_links(p, r, spec["destinations"], top, h, lead)
        top += h
    if top < 375 and group[-1] is c["measurements"][-1]:
        for i, detail in enumerate(c["details"]):
            x = 34+i*370
            u = x + (355 if len(c["details"]) == 2 else 724)
            y = max(291, int(top)+49)
            text(p, x, y-12, detail["title"].upper(), 9.4, TEAL, "bold", width=u-x)
            grid(p, x, y, u, 553)
            art(p, detail["image"], (x+18, y+9, u-18, 544))


def view(p, c, spec, panels, bundle):
    start, labels = bundle
    scans = c["scans"][start:start+2]
    text(p, 34, 102, "DRAWING DETAIL    /    "+c["part"]+"    /    REV "+c["revision"], 9.2, TEAL, "bold", width=340)
    rule(p, 111)
    line(p, 385, 121, 385, 519)
    panels[0].draw(p, (34, 121, 375, 507), spec["targets"])
    for j, scan in enumerate(scans):
        if len(scans) == 1:
            box = (400, 121, 757, 507)
        elif c["paired"]:
            x = 400+184*j
            box = (x, 121, x+173, 507)
        else:
            y = 121+210*j
            box = (400, y, 757, y+176)
            if j:
                line(p, 400, 303, 757, 303)
        text(p, box[0], box[1]-(19 if box[1] == 121 else 11), "SCAN PROJECTION    /    "+scan["title"].upper(),
             9.2, TEAL, "bold", width=box[2]-box[0])
        panels[1+start+j].draw(p, box, spec["targets"])
    rule(p, 529)
    legend(p, 34, 550)
    for k in [1, 2]:
        row = [entry for entry in labels if entry[0] == k]
        x = 758 - sum(entry[1] for entry in row)
        for _, w, r, v in row:
            y = 551 if labels[-1][0] == 1 else 543+16.5*(k-1)
            bg, fg = status(r, v)
            fill(p, x+1, y-11, w-2, 14.5, rgb(bg))
            text(p, x+w/2, y, v["tag"], 9.7, rgb(fg), "semi", "center", w-3)
            link(p, (x, y-11, x+w, y+4), spec["targets"][v["tag"]])
            x += w


def render(job, panels):
    spec = plan(job)
    pages = spec["pages"]
    with pdf.open() as doc:
        for _ in pages:
            doc.new_page(width=792, height=612)
        toc = []
        for num, (kind, idx, group) in enumerate(pages, 1):
            p = doc[num-1]
            if kind == "cover":
                cover(p, job)
                continue
            frame(p, job, spec, num, kind, idx)
            if kind == "index":
                title = "Component index"
                index(p, spec, idx, group)
            elif kind == "summary":
                title = "Measurement summary"
                summary(p, job, spec, group)
            else:
                c = job["components"][idx]
                title = ("Measurements" if kind == "table" else "Drawing & scan")+" / "+c["name"]
                if kind == "table":
                    table(p, c, spec, idx, group)
                else:
                    view(p, c, spec, panels[idx], group)
            toc.append([1, title, num])
        doc.set_toc(toc)
        doc.set_metadata({"title": job["part"]+" | Dimensional Check Report", "creator": job["format"]})
        doc.subset_fonts()
        data = doc.tobytes(garbage=4, deflate=True, no_new_id=True)
    verify(data, spec)
    return data


def verify(data, spec):
    with pdf.open("pdf", data) as doc:
        require(len(doc) == len(spec["pages"]), "Page mismatch")
        for p, (kind, _, group) in zip(doc, spec["pages"], strict=True):
            require(p.rect == pdf.Rect(0, 0, 792, 612), "Unexpected page size")
            links = p.get_links()
            require(kind == "cover" or links, "Missing page links")
            require(all(0 <= a["page"] < len(doc) for a in links), "Invalid page link")
            if kind != "table":
                continue
            # Check the actual line for each location, including blanks. A matching
            # number elsewhere on the page must never satisfy a different reading.
            spans = [(x, y, s["text"].strip().replace("\u2010", "-").replace("\u2212", "-"))
                     for b in p.get_text("dict")["blocks"] for ln in b.get("lines", [])
                     for s in ln["spans"] for x, y in [s["origin"]] if 142 < y < 570]
            labels = {label: y for x, y, label in spans if x < 102}
            for r in group:
                for v in r["readings"]:
                    tag = v["tag"]
                    require(tag in labels, "Missing PDF location "+tag)
                    y = labels[tag]
                    found = [s for x, top, s in sorted(spans) if x > 450 and abs(top-y) < .5]
                    expected = [v["value"], v["deviation"]]
                    if v["missing"] and font("regular")[1] is None:
                        expected = ["-", "-"]
                    require(found == expected, "PDF readings do not match "+tag)
                    require(any((50, y-3.6) in a["from"] and a["page"]+1 == spec["destinations"][tag]
                                for a in links), "Incorrect projection link for "+tag)
            flags = [d for d in p.get_drawings() if d["rect"].width >= 723 and d["fill"]
                     and all(abs(a-b) < .001 for a, b in zip(d["fill"], YELLOW))]
            require(len(flags) == sum(bool(r["callout"]) for r in group), "Highlight mismatch")
