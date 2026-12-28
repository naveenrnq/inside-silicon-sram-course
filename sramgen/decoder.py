"""Row decoder: predecoded address bus + one decoder slice per row.

Predecoding splits the row address into groups of 2 or 3 bits. Each
group becomes 4 or 8 one-hot lines (P0_0..P0_7, P1_0..). A row is
selected when one line of every group is high, so the row slice is just
a k-input NAND (k = number of groups) followed by a sized inverter that
drives the word line: the classic "NAND + driver" decoder.

The slice is exactly one bitcell row tall, so rows stack with the same
mirroring as the array and every WL lands on the array's WL rail.
Bus lines are vertical met2 at a 0.43 um pitch on the left; the maze
router connects each slice's NAND inputs to its lines.
"""
import math

import gdstk

from . import cells as C
from . import cellgen as CG
from . import netlist as N
from . import rules as R
from .rules import snap
from .periphery import Assembly, _place, power_straps
from .bitcell import bitcell

BUS_PITCH = 0.43


def groups_for(nbits):
    """Split row-address bits into predecode groups of 2 or 3 bits."""
    table = {1: [1], 2: [2], 3: [3], 4: [2, 2], 5: [2, 3], 6: [3, 3],
             7: [2, 2, 3], 8: [2, 3, 3], 9: [3, 3, 3]}
    return table[nbits]


def bus_lines(groups):
    names = []
    for g, b in enumerate(groups):
        names += [f"P{g}_{i}" for i in range(2 ** b)]
    return names


def row_inputs(r, groups):
    """Which predecode line of every group selects row r."""
    out, shift = [], 0
    for g, b in enumerate(groups):
        out.append(f"P{g}_{(r >> shift) & (2 ** b - 1)}")
        shift += b
    return out


_CACHE = {}


def row_name(k, scale=1.0):
    return f"dec_row{k}" + ("" if scale == 1.0 else f"_x{scale:g}")


def row_netlist(k, scale=1.0):
    """Decoder slice netlist; scale sizes the word line driver (episode 14)."""
    return C.decoder_row(k, name=row_name(k, scale), wn_drv=round(1.04 * scale, 3),
                         wp_drv=round(2.52 * scale, 3))


def row_cell(k, scale=1.0):
    if (k, scale) not in _CACHE:
        c = list(N.parse(row_netlist(k, scale)).values())[0]
        _CACHE[(k, scale)] = CG.generate(c, style=CG.Style(height=bitcell()[1]["H"]))
    return _CACHE[(k, scale)]


def slice_layout(r, groups, name=None, scale=1.0):
    """One routed decoder slice for row r (not mirrored)."""
    bi = bitcell()[1]
    H = bi["H"]
    k = len(groups)
    cell = row_cell(k, scale)
    lines = bus_lines(groups)
    xb = snap(1.29)          # left margin holds the met3 power straps
    xs = {n: snap(xb + i * BUS_PITCH) for i, n in enumerate(lines)}
    x_cell = CG.gup(xb + len(lines) * BUS_PITCH + 0.215)
    W = snap(x_cell + cell.W + 0.645)
    a = Assembly(name or f"decslice_{r}", W, H)
    pins = {}
    ins = row_inputs(r, groups)
    ren = {"VDD": "VDD", "GND": "GND", "WL": "WL"}
    ren.update({"ABCD"[g]: ins[g] for g in range(k)})
    port = _place(a, cell, x_cell, 0.0, ren, "row")
    for g in range(k):
        pins.setdefault(ins[g], set()).update(port("ABCD"[g]))
    for n, x in xs.items():
        a.rect("met2", x - 0.07, 0, x + 0.07, H, n)
        if n in ins:
            for j in range(1, int(H / CG.GY)):
                pins[n].add(("met2", x, snap(j * CG.GY)))
    # WL pin on met2 at the right edge, at the array's WL rail height
    yw = bi["y_wl"]
    a.rect("met2", snap(W - 0.43), snap(yw - 0.13), W, snap(yw + 0.13), "WL")
    pins.setdefault("WL", set()).update(port("WL"))
    pins["WL"].update({("met2", snap(W - 0.215), snap(round(yw / CG.GY) * CG.GY))})
    # well filler from the decoder cell to the slice edge, so the nwell
    # merges with the array's (two wells 0.6 um apart would break nwell.2a)
    bi_vdd_well = bi["y_vdd"] - 0.21 - 0.18      # bitcell nwell bottom
    a.rect("nwell", snap(x_cell + cell.W - 0.01), min(cell.y["p0"] - 0.18, bi_vdd_well), W + 0.05, H)
    # rails over the bus region too
    for net, yy in (("GND", 0.0), ("VDD", H)):
        a.rect("met1", 0, yy - CG.RAIL_H / 2, x_cell, yy + CG.RAIL_H / 2, net)
    failed = CG.route_with_retries(a, pins)
    CG.fill_notches(a)
    CG.fill_holes(a)
    if failed:
        raise RuntimeError(f"decoder slice {r}: could not route {failed}")
    return a, dict(W=W, H=H, x_lines=xs, inputs=ins)


def row_decoder(rows, name=None, scale=1.0):
    """Stack `rows` slices (mirrored like the array) into one flat cell."""
    nbits = int(math.log2(rows))
    assert 2 ** nbits == rows
    groups = groups_for(nbits)
    H = bitcell()[1]["H"]
    name = name or f"rowdec_{rows}" + ("" if scale == 1.0 else f"_x{scale:g}")
    top = gdstk.Cell(name)
    W = None
    for r in range(rows):
        s, info = slice_layout(r, groups, scale=scale)
        W = info["W"]
        for poly in s.dw.cell.polygons:
            p = poly.copy()
            if r % 2:
                p.scale(1, -1); p.translate(0, (r + 1) * H)
            else:
                p.translate(0, r * H)
            top.add(p)
        yw = info and bitcell()[1]["y_wl"]
        y = r * H + yw if r % 2 == 0 else (r + 1) * H - yw
        top.add(gdstk.Label(f"WL{r}", (snap(W - 0.215), snap(y)), layer=69, texttype=5))
        top.add(gdstk.Label(f"WL{r}", (snap(W - 0.215), snap(y)), layer=69, texttype=16))
    lines = bus_lines(groups)
    for n, x in info["x_lines"].items():
        for lt in ((69, 5), (69, 16)):
            top.add(gdstk.Label(n, (x, snap(H / 2)), layer=lt[0], texttype=lt[1]))
    for net, y in (("GND", 0.0), ("VDD", H)):
        for lt in ((68, 5), (68, 16)):
            top.add(gdstk.Label(net, (0.2, y), layer=lt[0], texttype=lt[1]))
    stack_straps(top, {"GND": 0.86, "VDD": 0.2}, rows, H)
    top.add(gdstk.rectangle((0, 0), (W, rows * H), layer=235, datatype=4))
    return top, dict(W=W, H=rows * H, groups=groups, lines=lines, x_lines=info["x_lines"])


def _r(cell, lay, x0, y0, x1, y1):
    from .layers import DRAWING
    l, d = DRAWING[lay]
    cell.add(gdstk.rectangle((snap(x0), snap(y0)), (snap(x1), snap(y1)), layer=l, datatype=d))


def stack_straps(cell, xs, rows, H):
    """met3 power straps over a stack of rows. Row boundaries alternate
    GND (even multiples of H) and VDD (odd), each a met1 rail; a via
    stack (via1, via2) ties every rail to its strap."""
    for net, x in xs.items():
        _r(cell, "met3", x - 0.15, 0, x + 0.15, rows * H)
        for lt in ((70, 5), (70, 16)):
            cell.add(gdstk.Label(net, (x, snap(rows * H / 2)), layer=lt[0], texttype=lt[1]))
        for k in range(rows + 1):
            if (k % 2 == 0) != (net == "GND"):
                continue
            y = k * H
            _r(cell, "met1", x - 0.16, y - 0.13, x + 0.16, y + 0.13)
            _r(cell, "via", x - 0.075, y - 0.075, x + 0.075, y + 0.075)
            _r(cell, "met2", x - 0.185, y - 0.16, x + 0.185, y + 0.16)
            _r(cell, "via2", x - 0.1, y - 0.1, x + 0.1, y + 0.1)
            _r(cell, "met3", x - 0.165, y - 0.165, x + 0.165, y + 0.165)


def row_decoder_spice(rows, name=None, scale=1.0):
    nbits = int(math.log2(rows))
    groups = groups_for(nbits)
    k = len(groups)
    name = name or f"rowdec_{rows}" + ("" if scale == 1.0 else f"_x{scale:g}")
    lines = bus_lines(groups)
    out = [row_netlist(k, scale)]
    pins = lines + [f"WL{r}" for r in range(rows)] + ["VDD", "GND"]
    body = [f".subckt {name} " + " ".join(pins)]
    for r in range(rows):
        ins = row_inputs(r, groups)
        body.append(f"X{r} {' '.join(ins)} WL{r} VDD GND {row_name(k, scale)}")
    body.append(f".ends {name}")
    return "\n".join(out) + "\n" + "\n".join(body) + "\n"
