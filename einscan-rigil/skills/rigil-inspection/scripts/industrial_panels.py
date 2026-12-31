"""One vector overlay for the printable page and the offline viewer."""
from base64 import b64decode
from html import escape
from math import hypot

import pymupdf as pdf

from industrial_data import require
from report_template import fill, link, rgb, text

TEAL, INK, DARK, FLAG, WHITE, EDGE = "006E71", "102D40", "45494D", "FFEE83", "FFFFFF", "284E65"


def image_bytes(uri):
    return b64decode(uri.split(",", 1)[1])


def status(row, reading=None):
    missing = reading["missing"] if reading is not None else all(v["missing"] for v in row["readings"])
    if missing:
        return DARK, WHITE
    return (FLAG, INK) if row["callout"] else (WHITE, TEAL)


class Panel:
    """Positions are image fractions from the top left, never model coordinates."""
    def __init__(self, source, width, height):
        self.uri = source["image"]
        img = pdf.Pixmap(image_bytes(self.uri))
        scale = min(width / img.width, height / img.height)
        self.w, self.h = img.width * scale, img.height * scale
        self.lines, self.boxes, self.occupied = [], [], []

    def point(self, pair):
        require(len(pair) == 2 and all(0 <= t <= 1 for t in pair), "Anchor outside image")
        return float(pair[0])*self.w, float(pair[1])*self.h

    def line(self, a, b):
        self.lines.append((*a, *b))

    def span(self, kind, a, b, label):
        if kind == "horizontal":
            p, q = (a[0], label[1]), (b[0], label[1])
        elif kind == "vertical":
            p, q = (label[0], a[1]), (label[0], b[1])
        else:
            require(kind == "aligned", "Unknown dimension kind")
            p, q = a, b
        self.line(a, p)
        self.line(b, q)
        self.line(p, q)
        dx, dy = q[0]-p[0], q[1]-p[1]
        length = hypot(dx, dy)
        require(length > 0, "Zero dimension span")
        for end, sign in [(p, 1), (q, -1)]:
            u, v = sign*dx/length, sign*dy/length
            for side in (-1, 1):
                self.line(end, (end[0]+3*u+side*v, end[1]+3*v-side*u))
        if kind == "aligned" or not (min(p[0], q[0]) <= label[0] <= max(p[0], q[0])
                                     and min(p[1], q[1]) <= label[1] <= max(p[1], q[1])):
            self.line(((p[0]+q[0])/2, (p[1]+q[1])/2), label)

    def add(self, spec, row, reading=None, *, drawing=False):
        tag = spec["tag"]
        value = reading["value"] if not drawing and reading and not reading["missing"] else ""
        inline = spec.get("layout") == "inline"
        tw = max(21, 5*len(tag)+5)
        vw = max(36, 4.4*len(value)+4) if value else 0
        w = tw+vw if inline else max(tw, vw)
        h = 20 if value and not inline else 11
        x, y = self.point([spec["x"], spec["y"]] if drawing else spec["label"])
        require(w < self.w and h < self.h, "Image aspect ratio leaves no room for " + tag)
        # Resolve small conflicts deterministically. Reject a dense sheet rather than hiding data.
        for dx, dy in [(0, 0), (0, -h-1), (0, h+1), (-w-1, 0), (w+1, 0), (-w/2, -h-1), (w/2, h+1)]:
            cx = min(max(x+dx, w/2), self.w-w/2)
            cy = min(max(y+dy, h/2), self.h-h/2)
            rect = pdf.Rect(cx-w/2, cy-h/2, cx+w/2, cy+h/2)
            if not any(r.intersects(rect) for r in self.occupied):
                break
        else:
            raise ValueError("Separate crowded labels near " + tag)
        self.occupied.append(rect)
        if not drawing or "a" in spec:
            a = self.point(spec["a"])
            kind = spec.get("kind", "leader")
            if kind == "leader":
                self.line(a, (cx, cy))
            else:
                self.span(kind, a, self.point(spec["b"]), (cx, cy))
        elif abs(cx-x) > w/2 or abs(cy-y) > h/2:
            self.line((x, y), (cx, cy))
        bg, fg = status(row, reading)
        tagw, tagh = (tw if inline else w), (10 if value and not inline else 11)
        cells = [(rect.x0, rect.y0, tagw, tagh, bg, fg, tag, True)]
        if value:
            cells.append((rect.x0+tw if inline else rect.x0, rect.y0 if inline else rect.y0+10,
                          vw if inline else w, tagh, WHITE, INK, value, False))
        self.boxes.append((tag, row["tag"], rect, cells))

    def svg(self):
        out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w:.4f} {self.h:.4f}">',
               f'<image width="{self.w:.4f}" height="{self.h:.4f}" href="{self.uri}"/>']
        for x, y, u, v in self.lines:
            out.append(f'<path d="M{x:.3f} {y:.3f}L{u:.3f} {v:.3f}" fill="none" stroke="#{EDGE}" stroke-width=".55"/>')
        for tag, _, _, cells in self.boxes:
            out.append(f'<g data-tag="{escape(tag)}">')
            for x, y, w, h, bg, fg, val, bold in cells:
                out.append(f'<rect x="{x:.3f}" y="{y:.3f}" width="{w}" height="{h}" fill="#{bg}"/>')
                out.append(f'<text x="{x+w/2:.3f}" y="{y+h/2+2.7:.3f}" text-anchor="middle" '
                           f'font-family="Segoe UI,Arial,sans-serif" font-weight="{700 if bold else 600}" '
                           f'font-size="8" fill="#{fg}">{escape(val)}</text>')
            out.append('</g>')
        return "".join(out) + "</svg>"

    def draw(self, p, box, targets):
        x = (box[0]+box[2]-self.w)/2
        y = (box[1]+box[3]-self.h)/2
        p.insert_image((x, y, x+self.w, y+self.h), stream=image_bytes(self.uri))
        for a, b, c, d in self.lines:
            if (a, b) != (c, d):
                p.draw_line((x+a, y+b), (x+c, y+d), color=rgb(EDGE), width=.55)
        for tag, base, rect, cells in self.boxes:
            for u, v, w, h, bg, fg, val, bold in cells:
                fill(p, x+u, y+v, w, h, rgb(bg))
                text(p, x+u+w/2, y+v+h/2+2.7, val, 8, rgb(fg), "bold" if bold else "semi", "center", w-1)
            link(p, rect+(x, y, x, y), targets.get(tag, targets[base]))


def build_panels(component):
    rows = {r["tag"]: r for r in component["measurements"]}
    lookup = {v["tag"]: (r, v) for r in rows.values() for v in r["readings"]}
    drawing = component["drawing"]
    p = Panel(drawing, 341, 386)
    marked = set()
    for spec in drawing["tags"]:
        tag = spec["tag"]
        base = tag.split(".")[0]
        require(tag in rows or tag in lookup, "Unmatched drawing tag " + tag)
        if tag in rows:
            marked.update(v["tag"] for v in rows[tag]["readings"])
            p.add(spec, rows[base], drawing=True)
        else:
            marked.add(tag)
            p.add(spec, *lookup[tag], drawing=True)
    require(marked == set(lookup), "Missing drawing tags " + str(sorted(set(lookup)-marked)))
    panels = [p]
    scans = component["scans"]
    shown = set()
    for i, scan in enumerate(scans):
        pair = len(scans) - i + i % 2 >= 2
        paired = pair and component["paired"]
        p = Panel(scan, 173 if paired else 357, 176 if pair and not paired else 386)
        for spec in scan["dimensions"]:
            tag = spec["tag"]
            require(tag in lookup, "Unknown scan location " + tag)
            shown.add(tag)
            p.add(spec, *lookup[tag])
        panels.append(p)
    needed = {key for key, (_, reading) in lookup.items() if not reading["missing"]}
    require(needed <= shown, "Missing scan labels " + str(sorted(needed-shown)))
    return panels
