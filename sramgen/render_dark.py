"""Render a GDS cell to a dark PNG for the video screens (cairo, no matplotlib).

    python -m sramgen.render_dark file.gds out.png [--cell NAME] [--window x0 y0 x1 y1]
           [--layers met1,met2] [--size 1600x900] [--labels]

Big layouts: references are flattened once and polygons are culled to the
window, so a 64 Kb bank renders in seconds when you zoom into a corner.
"""
import argparse
import os

import gdstk
try:
    import cairo
except ImportError:
    import cairocffi as cairo

from . import layers as L

NAVY = (0.03, 0.045, 0.09)
# drawing order (bottom to top): name, rgb, fill alpha, outline alpha
STYLE = [
    ("nwell", (0.35, 0.75, 0.45), 0.10, 0.6),
    ("diff", (0.25, 0.85, 0.35), 0.55, 0.0),
    ("tap", (0.75, 0.55, 0.25), 0.60, 0.0),
    ("poly", (1.00, 0.30, 0.35), 0.65, 0.0),
    ("licon1", (0.95, 0.95, 0.95), 0.85, 0.0),
    ("li1", (0.35, 0.55, 1.00), 0.40, 0.0),
    ("mcon", (0.80, 0.85, 1.00), 0.85, 0.0),
    ("met1", (0.75, 0.40, 1.00), 0.35, 0.0),
    ("via", (1.00, 1.00, 1.00), 0.70, 0.0),
    ("met2", (1.00, 0.60, 0.20), 0.35, 0.0),
    ("via2", (1.00, 0.95, 0.70), 0.70, 0.0),
    ("met3", (0.25, 0.90, 1.00), 0.25, 0.0),
    ("via3", (0.80, 1.00, 1.00), 0.70, 0.0),
    ("met4", (1.00, 0.85, 0.30), 0.22, 0.0),
]


def _polys(cell, keep, window=None):
    key = {v: k for k, v in L.DRAWING.items()}
    by = {}
    for p in cell.get_polygons():
        name = key.get((p.layer, p.datatype))
        if name not in keep:
            continue
        if window:
            (x0, y0), (x1, y1) = p.bounding_box()
            if x1 < window[0] or x0 > window[2] or y1 < window[1] or y0 > window[3]:
                continue
        by.setdefault(name, []).append(p.points)
    return by


def render(gds, png, cell=None, window=None, layers=None, size=(1600, 900), labels=False, title=None):
    lib = gdstk.read_gds(gds)
    top = lib[cell] if cell else lib.top_level()[0]
    keep = set(layers) if layers else {s[0] for s in STYLE}
    by = _polys(top, keep, window)
    if window is None:
        (x0, y0), (x1, y1) = top.bounding_box()
    else:
        x0, y0, x1, y1 = window
    Wp, Hp = size
    pad = 30
    s = min((Wp - 2 * pad) / (x1 - x0), (Hp - 2 * pad) / (y1 - y0))
    ox = (Wp - s * (x1 - x0)) / 2 - s * x0
    oy = (Hp + s * (y1 - y0)) / 2 + s * y0
    surf = cairo.ImageSurface(cairo.FORMAT_RGB24, Wp, Hp)
    ctx = cairo.Context(surf)
    ctx.set_source_rgb(*NAVY)
    ctx.paint()
    ctx.rectangle(pad, pad, Wp - 2 * pad, Hp - 2 * pad)
    ctx.clip()
    for name, c, fa, la in STYLE:
        for pts in by.get(name, []):
            ctx.move_to(ox + s * pts[0][0], oy - s * pts[0][1])
            for x, y in pts[1:]:
                ctx.line_to(ox + s * x, oy - s * y)
            ctx.close_path()
            if fa:
                ctx.set_source_rgba(*c, fa)
                ctx.fill_preserve()
            if la:
                ctx.set_source_rgba(*c, la)
                ctx.set_line_width(1.2)
                ctx.stroke_preserve()
            ctx.new_path()
    if labels:
        ctx.select_font_face("DejaVu Sans", 0, 1)
        ctx.set_font_size(max(10, min(22, s * 0.25)))
        seen = set()
        for lb in top.get_labels(apply_repetitions=False, depth=0):
            x, y = lb.origin
            if window and not (window[0] <= x <= window[2] and window[1] <= y <= window[3]):
                continue
            k = (lb.text, round(x), round(y))
            if k in seen:
                continue
            seen.add(k)
            ctx.set_source_rgba(1, 1, 1, 0.9)
            ctx.move_to(ox + s * x + 3, oy - s * y - 3)
            ctx.show_text(lb.text)
    if title:
        ctx.reset_clip()
        ctx.select_font_face("DejaVu Sans", 0, 1)
        ctx.set_font_size(26)
        ctx.set_source_rgba(0.93, 0.95, 1.0, 0.9)
        ctx.move_to(pad + 6, pad + 28)
        ctx.show_text(title)
    surf.write_to_png(png)
    return png


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("gds")
    ap.add_argument("png")
    ap.add_argument("--cell")
    ap.add_argument("--window", nargs=4, type=float)
    ap.add_argument("--layers")
    ap.add_argument("--size", default="1600x900")
    ap.add_argument("--labels", action="store_true")
    ap.add_argument("--title")
    a = ap.parse_args()
    w, h = (int(v) for v in a.size.split("x"))
    render(a.gds, a.png, a.cell, a.window, a.layers.split(",") if a.layers else None, (w, h), a.labels, a.title)


if __name__ == "__main__":
    main()
