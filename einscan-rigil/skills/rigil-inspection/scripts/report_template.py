"""Rigil landscape Letter report, format 1. Run with a local report.json and output.pdf."""
from __future__ import annotations

import argparse
import json
import os
from collections import Counter
from datetime import date
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

import pymupdf as pdf

FORMAT = "rigil-letter-v1"
WIDTH, HEIGHT = 792, 612
UNITS = "Lengths in inches     /     Angles in degrees"
MONTHS = "January February March April May June July August September October November December".split()


def rgb(value):
    return tuple(v / 255 for v in bytes.fromhex(value))


INK, BODY, MUTED, TEAL = map(rgb, ("102D40", "203D50", "435F71", "006E71"))
GOOD, OUT, GRAY, WHITE = map(rgb, ("006B4B", "AE480F", "657B88", "FFFFFF"))
LINE, ALT, BAND, STRIPE, YELLOW = map(rgb, ("D6E3EA", "F2F6F8", "E7F0F3", "F7F9FA", "FFEE83"))
STATES = ("Within limits", "Outside limits", "No reading", "No limits")
COLORS = (GOOD, OUT, MUTED, GRAY)
FONT_FILES = {"regular": "segoeui", "bold": "segoeuib", "semi": "seguisb",
              "title": "calibrib", "date": "arial", "revision": "arialbd"}
FONT_DIR = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"


@lru_cache(None)
def font(style):
    file = FONT_DIR / (FONT_FILES[style] + ".ttf")
    if file.is_file():
        return "r" + style, file, pdf.Font(fontfile=str(file))
    face = "helv" if style in ("regular", "date") else "hebo"
    return face, None, pdf.Font(face)


def text(page, x, y, value, size=10.4, color=BODY, style="regular", align="left", width=None):
    value = str(value).replace("\u00c2\u00b7", "/").replace("\u00b7", "/").replace("\n", " ")
    if not value:
        return 0
    face, file, metric = font(style)
    if file is None:
        value = value.replace("\u201c", '"').replace("\u201d", '"').replace("\u2013", "-")
    run = metric.text_length(value, fontsize=size)
    if width and run > width:
        size *= width / run
        run = width
    if size < 6:
        raise ValueError("Shorten the report label to fit its column: " + value[:80])
    x -= run * {"left": 0, "center": .5, "right": 1}[align]
    page.insert_text((x, y), value, fontname=face, fontfile=str(file) if file else None,
                     fontsize=size, color=color)
    return run


def fill(p, x, y, w, h, color):
    p.draw_rect((x, y, x+w, y+h), color=None, fill=color)


def rule(p, y, x=34, right=758):
    p.draw_line((x, y), (right, y), width=.7, color=LINE)


def link(p, rect, target):
    p.insert_link({"kind": pdf.LINK_GOTO, "from": pdf.Rect(rect), "page": target-1,
                   "to": pdf.Point(0, 0)})


def jump(p, x, y, label, target, size=9.5, align="left", width=90):
    w = text(p, x, y, label, size, TEAL, "semi", align, width)
    x -= w * {"left": 0, "center": .5, "right": 1}[align]
    p.draw_line((x, y+2), (x+w, y+2), width=.4, color=rgb("8EB7B8"))
    link(p, (x-2, y-size-2, x+w+2, y+4), target)


def number(value):
    if value is None:
        return None
    n = Decimal(str(value))
    if not n.is_finite():
        raise ValueError("Non-finite measurement or limit")
    return n


def fixed(value, unit, signed=False):
    if value is None:
        return "-"
    return format(value, ("+" if signed else "") + (".3f" if unit == "deg" else ".4f"))


def tolerance(value):
    return format(value.quantize(Decimal("0.000000001")), "f").rstrip("0").rstrip(".") or "0"


def measurement(row):
    """Compare original evidence before rounding. Explicit flags are independent of status."""
    unit = row["unit"]
    if unit not in ("in", "deg"):
        raise ValueError("Expected inches or degrees")
    nominal, reading, lo, hi = (number(row.get(k)) for k in
                                 ("nominal", "measured", "lower_limit", "upper_limit"))
    if lo is not None and hi is not None and lo > hi:
        raise ValueError("Reversed limits for " + row["tag"])
    label = fixed(nominal, unit)
    if nominal is not None and unit == "in" and nominal != Decimal(label):
        label = tolerance(nominal)
    if unit == "deg" and nominal is not None:
        label += "\u00b0"
    if lo is not None and hi is not None:
        if nominal is not None and lo <= nominal <= hi:
            plus, minus = tolerance(hi-nominal), tolerance(nominal-lo)
            if plus == minus:
                digits = 3 if unit == "deg" else 4
                label += " \u00b1 " + (f"{Decimal(plus):.{digits}f}" if len(plus.partition(".")[2]) < digits else plus)
            else:
                label += f" +{plus} / -{minus}"
        else:
            label += f" [{tolerance(lo)}, {tolerance(hi)}]"
    elif lo is not None or hi is not None:
        label += " (incomplete limits)"
    amount = Decimal(0)
    if reading is None:
        state, comparison = 2, "-"
    elif lo is None or hi is None:
        state, comparison = 3, "No limits"
    elif lo <= reading <= hi:
        state, comparison = 0, "Within"
    else:
        state = 1
        amount = max(lo-reading, reading-hi)
        comparison = fixed(amount, unit)
        if Decimal(comparison) == 0:
            comparison = "<0.001" if unit == "deg" else "<0.0001"
        comparison += " below" if reading < lo else " above"
    flag = bool(row.get("callout")) or state == 1
    deviation = reading-nominal if reading is not None and nominal is not None else None
    name = row["feature"]
    if row.get("limit_sensitive"):
        name += "  /  Check with gauge"
    if reading is None and "held" in str(row.get("reason", "")).lower():
        name += "  /  Held for review"
    if flag and state != 1:
        comparison += " *"
    return dict(tag=row["tag"], feature=name, nominal=label, measured=fixed(reading, unit),
                deviation=fixed(deviation, unit, True), comparison=comparison, flag=flag,
                state=state, amount=amount, unit=unit, reading=reading,
                group=row.get("summary_group") or row["feature"])


def chunks(items, size):
    return [items[i:i+size] for i in range(0, len(items), size)] or [[]]


def tables(scan):
    items = [measurement(r) for r in scan["measurements"]]
    rows = {r["tag"]: r for r in items}
    tags = [tag for view in scan["views"] for tag in view["tags"]]
    if len(items) != len(rows) or sorted(tags) != sorted(rows):
        raise ValueError(scan["scan_id"] + " requires one view per unique tag")
    result, groups, used = [], [], 0
    for i, view in enumerate(scan["views"]):
        section = view.get("section", "")
        for subset in chunks(view["tags"], 23):
            if not subset:
                continue
            if groups and (used+1+len(subset) > 24 or section != groups[-1]["section"]):
                result.append(groups)
                groups, used = [], 0
            group = dict(title=view["title"], section=section, view=i, rows=[rows[t] for t in subset])
            groups.append(group)
            used += len(subset)+1
    if groups or not result:
        result.append(groups)
    return result, items


def plan(job):
    """Allocate all page numbers before printing. Input array order is authoritative."""
    scans = job["scans"]
    if not scans or len({s["scan_id"] for s in scans}) != len(scans):
        raise ValueError("Expected unique scan IDs and at least one scan")
    groups = {}
    for scan in scans:
        key = tuple(scan[k] for k in ("part_number", "revision", "date", "inspector"))
        groups.setdefault(key, []).append(scan)
    pages, toc = [], []
    for (part, revision, day, inspector), batch in groups.items():
        d = date.fromisoformat(day)
        info = job.get("parts", {}).get(part+"_"+revision, {})
        section = dict(part=part, revision=revision, date=f"{MONTHS[d.month-1]} {d.day}, {d.year}",
                       inspector=inspector, name=info.get("name") or batch[0].get("part_name") or "",
                       reference=info.get("reference"), contents=len(pages)+2, checks=[], scans=[])
        index = {}
        for scan in batch:
            grids, rows = tables(scan)
            entry = dict(scan=scan, grids=grids, rows=rows, sid=scan["scan_id"], by_tag={})
            section["scans"].append(entry)
            section["checks"].extend(rows)
            for row in rows:
                index.setdefault((row["group"], row["unit"]), []).append((entry, row))
        contents = chunks(section["scans"], 8)
        summaries = chunks(list(index.items()), 6)
        section["summary"] = section["contents"] + len(contents)
        def add(kind, **data):
            pages.append(dict(kind=kind, section=section, number=len(pages)+1, **data))
        toc.extend([[1, "Cover", len(pages)+1], [1, "Table of contents", section["contents"]],
                    [1, "Inspection summary", section["summary"]]])
        add("cover")
        for batch_rows in contents:
            add("contents", entries=batch_rows)
        for summary in summaries:
            add("summary", features=summary)
        for entry in section["scans"]:
            scan = entry["scan"]
            first = len(pages)+1
            views = first + len(entry["grids"])
            entry.update(first=first, views=views, last=views+len(scan["views"])-1)
            toc.extend([[1, "Scan " + entry["sid"], first], [2, "Measurements", first]])
            for i, grid in enumerate(entry["grids"]):
                title = (grid[0]["section"] if grid else "") or (
                    grid[0]["title"] if len(grid) == 1 else section["name"] or part)
                toc.append([3, f"{i+1}. {title}", len(pages)+1])
                add("table", entry=entry, grid=grid, title=title)
                for group in grid:
                    for row in group["rows"]:
                        entry["by_tag"][row["tag"]] = (first+i, views+group["view"])
            if scan["views"]:
                toc.append([2, "Drawings and scans", views])
            for view in scan["views"]:
                toc.append([3, view["title"], len(pages)+1])
                add("view", entry=entry, view=view, title=view["title"])
    return pages, toc


def counts(rows):
    return Counter(row["state"] for row in rows)


def picture(p, rect, asset):
    if isinstance(asset, bytes):
        p.insert_image(rect, stream=asset)
    else:
        p.insert_image(rect, filename=str(asset))


def caption(s):
    n = len(s["scans"])
    return f"{n} scan{'s' if n != 1 else ''}     /     {len(s['checks'])} checks"


def cover(p, job, s):
    black = (0, 0, 0)
    if job.get("logo"):
        picture(p, (43.2, 39.6, 266.4, 114.48), job["logo"])
    else:
        text(p, 43.2, 91, job.get("company", ""), 27, black, "title", width=420)
    text(p, 43.2, 239.9, s["date"], 15.1, black, "date")
    text(p, 43.2, 286.2, s["part"] + (" - " + s["name"] if s["name"] else ""), 31.9, black, "title", width=700)
    text(p, 43.2, 341.2, "Dimensional inspection report", 36, black, "title")
    text(p, 43.2, 385.6, "Revision " + (s["revision"] or "-"), 18, black, "revision")
    link(p, (42, 303, 522, 353), s["contents"])


def frame(p, job, page, total):
    s, entry, kind = page["section"], page.get("entry"), page["kind"]
    text(p, 34, 30, job.get("company") or "Inspection", 12, INK, "bold", width=109)
    fill(p, 146, 21, .8, 11, LINE)
    text(p, 159, 30, s["part"]+"   /   "+(s["revision"] or "-"), 10.2, MUTED, "semi",
         width=133 if kind == "table" else 290)
    rule(p, 41)
    fill(p, 34, 40, 68, 2, TEAL)
    if entry:
        if kind == "table":
            tally = counts(entry["rows"])
            if not tally[3]:
                text(p, 300, 30, "Scan totals", 9.3, MUTED, "semi")
            for i, (x, label) in enumerate(zip((365, 431, 506, 300), ("within", "outside", "no reading", "no limits"))):
                if i < 3 or tally[i]:
                    text(p, x, 30, f"{tally[i]} {label}", 9.5, COLORS[i], "semi", width=61)
        text(p, 691, 31, "SCAN "+entry["sid"], 13.2, TEAL, "bold", "right", 112)
        fill(p, 704, 19, .8, 14, LINE)
        ordinal = page["number"]-entry["first"]+1
        text(p, 758, 30, f"{ordinal} of {entry['last']-entry['first']+1}", 10, MUTED, "semi", "right", 48)
        name = ("Measurements   /   " if kind == "table" else "") + page["title"]
        text(p, 33, 70, name, 19.4, INK, "bold", width=510 if kind == "table" else 620)
        text(p, 758, 69, UNITS if kind == "table" else "Drawing and scan", 10.4, MUTED, "semi", "right", 204)
    else:
        text(p, 758, 30, "DIMENSIONAL INSPECTION", 9.1, TEAL, "bold", "right")
        text(p, 33, 78, "Table of contents" if kind == "contents" else "Inspection summary", 26, INK, "bold")
        text(p, 758, 78, (s["name"] or s["part"]) if kind == "contents" else caption(s), 10.4, MUTED, "semi", "right", 396)
    rule(p, 573)
    w = text(p, 34, 592, s["inspector"], 9.2, BODY, "semi", width=101)
    text(p, max(114, 39+w), 592, " /   Inspector", 9, MUTED)
    text(p, 200, 592, s["date"], 9.2, MUTED)
    if entry and entry["scan"].get("review_state"):
        text(p, 451, 592, entry["scan"]["review_state"], 8.6, MUTED, width=67)
    if kind == "view":
        target = entry["by_tag"][page["view"]["tags"][0]][0] if page["view"]["tags"] else entry["first"]
        jump(p, 445, 592, "Measurements   p. "+str(target), target, align="right", width=119)
    if kind != "contents" or page["number"] != s["contents"]:
        jump(p, 526, 592, "Contents", s["contents"], width=57)
    if kind != "summary" or page["number"] != s["summary"]:
        jump(p, 592, 592, "Summary", s["summary"], width=57)
    text(p, 758, 592, f"Page {page['number']} of {total}", 9.2, MUTED, "semi", "right", 97)


def span(a, b):
    return str(a) if a == b else f"{a} - {b}"


def contents(p, page):
    s = page["section"]
    fill(p, 34, 100, 724, 41, rgb("EDF4F4"))
    text(p, 46, 125, "Inspection summary", 13, INK, "bold")
    text(p, 250, 125, caption(s), 10.4, MUTED, "semi")
    text(p, 744, 125, "Page "+str(s["summary"]), 11.5, TEAL, "bold", "right")
    link(p, (34, 100, 758, 141), s["summary"])
    text(p, 34, 174, "Scan sections", 15.3, INK, "bold")
    text(p, 758, 174, "Each scan starts with its measurements, followed by the drawings and scan views.", 10, MUTED, align="right", width=465)
    fill(p, 34, 192, 465, 28, INK)
    for x, label in zip((44, 163, 289, 426), ("Scan ID", "Readings", "Measurements", "Drawings & scans")):
        text(p, x, 210, label, 10.2, WHITE, "semi", "left" if x == 44 else "center")
    for i, e in enumerate(page["entries"]):
        y = 220 + 38*i
        if i % 2:
            fill(p, 34, y, 465, 38, ALT)
        rule(p, y+38, 34, 499)
        text(p, 44, y+22.5, e["sid"], 11.2, TEAL, "bold", width=74)
        n = len(e["rows"])
        text(p, 163, y+22.5, f"{n-counts(e['rows'])[2]} of {n}", 10.5, MUTED, align="center", width=86)
        jump(p, 289, y+22.5, span(e["first"], e["views"]-1), e["first"], 11.1, "center")
        if e["views"] <= e["last"]:
            jump(p, 426, y+22.5, span(e["views"], e["last"]), e["views"], 11.1, "center")
        else:
            text(p, 426, y+22.5, "-", align="center")
    if s["reference"]:
        picture(p, (520, 221.5, 752, 360.5), s["reference"])
    text(p, 636, 389, s["name"] or s["part"], 12, BODY, "semi", "center", 226)
    if s["reference"]:
        text(p, 636, 407, "Design reference", 9.4, MUTED, align="center")

def summary(p, page):
    s = page["section"]
    text(p, 34, 117, s["name"] or s["part"], 18, INK, "bold", width=460)
    if s["reference"]:
        picture(p, (506, 92, 746, 194), s["reference"])
        text(p, 626, 207, "Design reference", 9, MUTED, align="center")
    # Ranges require the same physical tag and nominal across at least two scans.
    series = {}
    for row in s["checks"]:
        if row["reading"] is not None:
            key = row["tag"], row["feature"], row["unit"], row["nominal"]
            series.setdefault(key, []).append(row["reading"])
    lines = []
    for (tag, name, unit, _), values in series.items():
        if len(values) > 1:
            lines.append(f"{name} ({tag}) ranged from {fixed(min(values), unit)} to {fixed(max(values), unit)} {unit}.")
    if not lines:
        lines = [f"{len(s['checks'])-counts(s['checks'])[2]} of {len(s['checks'])} checks have readings."]
    for i, line in enumerate(lines[:2]):
        text(p, 34, 144+24*i, line, 11.4, width=450)
    tally = counts(s["checks"])
    cols = 4 if tally[3] else 3
    x = 34
    for i, shade in enumerate(("07845F", "DD7733", "9BAFBD", "586E80")):
        if tally[i]:
            w = 724*tally[i]/len(s["checks"])
            fill(p, x, 225, w, 6.5, rgb(shade))
            if x > 34:
                fill(p, x, 225, min(1, w/4), 6.5, WHITE)
            x += w
    for i, x in enumerate((34, 276, 526) if cols == 3 else (34, 215, 396, 577)):
        width = text(p, x, 265, tally[i], 23, COLORS[i], "bold", width=78)
        text(p, x+width+10, 263, STATES[i], 12, BODY, "semi")
    fill(p, 34, 288, 724, 29, INK)
    positions = (251, 316, 393) if cols == 3 else (205, 262, 326, 399)
    text(p, 45, 306.5, "Feature", 10.2, WHITE, "semi")
    for x, label in zip(positions, ("Within", "Outside", "No reading", "No limits")):
        text(p, x, 306.5, label, 10.2, WHITE, "semi", "center")
    text(p, 457, 306.5, "Largest deviation", 10.2, WHITE, "semi")
    for x, label in ((653, "Scan ID"), (719, "Tag")):
        text(p, x, 306.5, label, 10.2, WHITE, "semi", "center")
    pitch = 175/max(3, len(page["features"]))
    for i, ((name, unit), pairs) in enumerate(page["features"]):
        top = 317+i*pitch
        if i % 2:
            fill(p, 34, top, 724, pitch, ALT)
        rule(p, top+pitch)
        y = top+pitch/2+4
        text(p, 45, y, name, 11.2, BODY, "semi", width=positions[0]-80)
        stats = counts(row for _, row in pairs)
        for j, x in enumerate(positions):
            text(p, x, y, stats[j], 11.5, COLORS[j], "semi", "center")
        e, worst = max(pairs, key=lambda pair: pair[1]["amount"])
        if worst["amount"]:
            delta, side = worst["comparison"].split()
            w = text(p, 457, y, delta+" "+unit, 10.9, INK, "semi", width=71)
            text(p, 467+w, y, "below minimum" if side == "below" else "above maximum", 10.2, MUTED, width=81)
            target, view = e["by_tag"][worst["tag"]]
            jump(p, 653, y, e["sid"], target, 10.8, "center", 55)
            jump(p, 719, y, worst["tag"], view, 10.8, "center", 56)
        else:
            text(p, 457, y, "-", 10.9, MUTED)
    if not page["features"]:
        text(p, 45, 358, "No checks available. Review required.", 12, MUTED)
    for i, line in enumerate((
        "Largest deviation is the greatest amount above the maximum or below the minimum for each row.",
        "A dash means no reading was outside the limits or no reading was recorded.",
        "The scan ID links to the measurement table. The tag links to the drawing and scan.")):
        text(p, 34, 517+20*i, line, 10.3, MUTED)


def grid_rows(page):
    grid = page["grid"]
    count = sum(len(g["rows"]) for g in grid)
    pitch = min(27, (416-19*len(grid))/max(1, count))
    y = 114
    for g in grid:
        yield y, 19, g, None, 0
        y += 19
        for i, row in enumerate(g["rows"]):
            yield y, pitch, g, row, i
            y += pitch


def table(p, page):
    fill(p, 34, 88, 724, 26, INK)
    for x, label, align in ((44, "Tag", "left"), (108, "Feature", "left"),
                            (266, "Nominal \u00b1 tolerance", "left"), (467, "Measured", "right"),
                            (567, "From nominal", "right"), (644, "Limit comparison", "center"),
                            (733, "View", "center")):
        text(p, x, 105, label, 9.6, WHITE, "semi", align)
    flagged = False
    for top, h, g, row, i in grid_rows(page):
        y = top+h/2+3.4
        if row is None:
            fill(p, 34, top, 724, h, BAND)
            text(p, 44, y, g["title"], 9.6, BODY, "bold", width=695)
            continue
        if row["flag"] or i % 2:
            fill(p, 34, top, 724, h, YELLOW if row["flag"] else STRIPE)
        flagged |= row["flag"]
        target = page["entry"]["views"] + g["view"]
        shade = COLORS[row["state"]]
        text(p, 44, y, row["tag"], 10.4, TEAL, "semi", width=59)
        text(p, 108, y, row["feature"], 10.4, BODY, width=151)
        text(p, 266, y, row["nominal"], 10.4, BODY, width=127)
        text(p, 467, y, row["measured"], 10.4, shade, "bold", "right", 68)
        text(p, 567, y, row["deviation"], 10.4, BODY, "regular", "right", 86)
        text(p, 644, y, row["comparison"], 9.9, shade, "semi", "center", 125)
        text(p, 733, y, f"p. {target}", 9.8, TEAL, "semi", "center", 44)
        link(p, (34, top, 758, top+h), target)
    if not page["grid"]:
        text(p, 44, 155, "No checks available. Review required.", 12, MUTED)
    text(p, 34, 553, '"From nominal" shows the difference from the drawing value. "Above" and "below" refer to the limits.',
         9.2, MUTED, width=450)
    if flagged:
        fill(p, 512, 542, 14, 13, YELLOW)
        text(p, 532, 553, "Callout", 9.2, BODY, "semi")
    text(p, 758, 553, "A dash means no reading.", 9.2, MUTED, align="right")


def comparison(p, page, draw):
    e, view = page["entry"], page["view"]
    text(p, 34, 550, UNITS, 9.7, MUTED)
    tags = view["tags"]
    lines = chunks(tags, 16) if tags else []
    if len(lines) > 3:
        raise ValueError("Split the drawing into views of at most 48 tags")
    for i, subset in enumerate(lines):
        y = 550 + (i - (len(lines)-1)/2)*14
        metric = font("semi")[2]
        label = "   ".join(subset)
        w = text(p, 758, y, label, 10.3, TEAL, "semi", "right", 496)
        scale = w / metric.text_length(label)
        x = 758-w
        for tag in subset:
            end = x+scale*metric.text_length(tag)
            link(p, (x, y-10, end, y+3), e["by_tag"][tag][0])
            x = end+scale*metric.text_length("   ")
    if draw:
        draw(p, e["scan"], view)
        return
    for key, label, x in (("drawing", "DRAWING DETAIL", 34), ("scan", "SCAN PROJECTION", 407)):
        text(p, x, 117, label+"  /  "+view["title"].upper(), 6.4, TEAL, "bold", width=351)
        if view.get(key):
            picture(p, (x, 126, x+351, 515), view[key])
        else:
            text(p, x, 158, "Evidence unavailable", 11, MUTED)


def verify(doc, pages, toc):
    if len(doc) != len(pages) or doc.get_toc() != toc:
        raise ValueError("Report page count or bookmarks differ from the plan")
    for p, data in zip(doc, pages):
        if tuple(p.rect) != (0, 0, WIDTH, HEIGHT):
            raise ValueError("Expected landscape Letter")
        targets = [a.get("page", -1)+1 for a in p.get_links()]
        section = data["section"]
        if data["kind"] == "cover":
            wanted = [section["contents"]]
        else:
            wanted = []
            if data["kind"] == "view":
                e, tags = data["entry"], data["view"]["tags"]
                wanted.append(e["by_tag"][tags[0]][0] if tags else e["first"])
            if data["number"] != section["contents"]:
                wanted.append(section["contents"])
            if data["number"] != section["summary"]:
                wanted.append(section["summary"])
            if data["kind"] == "contents":
                wanted.append(section["summary"])
                for entry in data["entries"]:
                    wanted.append(entry["first"])
                    if entry["views"] <= entry["last"]:
                        wanted.append(entry["views"])
            elif data["kind"] == "summary":
                for _, pairs in data["features"]:
                    entry, worst = max(pairs, key=lambda pair: pair[1]["amount"])
                    if worst["amount"]:
                        wanted.extend(entry["by_tag"][worst["tag"]])
            elif data["kind"] == "view":
                wanted.extend(e["by_tag"][tag][0] for tag in tags)
            elif data["kind"] == "table":
                wanted.extend(data["entry"]["views"]+g["view"] for g in data["grid"] for _ in g["rows"])
        if targets != wanted or any(not 1 <= n <= len(doc) for n in targets):
            raise ValueError(f"Invalid navigation on page {p.number+1}")
        if data["kind"] == "table":
            rects = [d["rect"] for d in p.get_drawings() if d["fill"] and d["rect"].width > 700
                     and max(abs(a-b) for a,b in zip(d["fill"], YELLOW)) < .002]
            words = p.get_text("words")
            for top, h, g, row, _ in grid_rows(data):
                if row is None:
                    continue
                cells = [w for w in words if top < (w[1]+w[3])/2 < top+h]
                for start, end, value in ((40, 105, row["tag"]), (395, 470, row["measured"]),
                                          (474, 570, row["deviation"]), (579, 709, row["comparison"])):
                    actual = " ".join(w[4] for w in cells if start <= w[0] < end)
                    if actual.replace("\u2010", "-") != value:
                        raise ValueError(f"Page {p.number+1} {row['tag']} expected {value!r}, found {actual!r}")
                yellow = any(abs(r.y0-top)<.05 and abs(r.height-h)<.05 for r in rects)
                if yellow != row["flag"]:
                    raise ValueError("Incorrect callout highlight for "+row["tag"])


def render(job, path, draw=None):
    pages, toc = plan(job)
    with pdf.open() as doc:
        for _ in pages:
            doc.new_page(width=WIDTH, height=HEIGHT)
        for p, data in zip(doc, pages):
            if data["kind"] == "cover":
                cover(p, job, data["section"])
            else:
                frame(p, job, data, len(pages))
                if data["kind"] == "view":
                    comparison(p, data, draw)
                else:
                    {"table": table, "summary": summary, "contents": contents}[data["kind"]](p, data)
            p.clean_contents()
        doc.set_toc(toc)
        doc.set_metadata({"title": "Dimensional inspection report", "creator": FORMAT})
        doc.subset_fonts()
        data = doc.tobytes(garbage=4, deflate=True, no_new_id=True)
    with pdf.open(stream=data, filetype="pdf") as check:
        verify(check, pages, toc)
    path = Path(path)
    tmp = path.with_suffix(path.suffix+".part")
    tmp.write_bytes(data)
    tmp.replace(path)
    return len(pages)


def load_job(path):
    job = json.loads(path.read_text(encoding="utf-8-sig"))
    def resolve(obj, key):
        if obj.get(key):
            file = (path.parent / obj[key]).resolve(strict=True)
            if not file.is_relative_to(path.parent.resolve()) or file.suffix.lower() not in (".png", ".jpg", ".jpeg"):
                raise ValueError("Report images must be local PNG or JPEG assets inside the job")
            obj[key] = file
    resolve(job, "logo")
    for part in job.get("parts", {}).values():
        resolve(part, "reference")
    for scan in job["scans"]:
        for view in scan["views"]:
            resolve(view, "drawing")
            resolve(view, "scan")
    return job


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.suffix.lower() != ".pdf":
        parser.error("Provide an output .pdf")
    print(FORMAT, render(load_job(args.job), args.output), "pages")

