"""Bitcell array built by placing cell *references* (hierarchy kept).

Rows alternate normal / mirrored about the x axis so that neighbouring
rows share the VDD rail and nwell (odd boundary) or sit word line to
word line (even boundary). A strap (well tap) column is inserted every
`strap_every` bit columns, and at both array edges.
"""
import gdstk

from .bitcell import bitcell, strap
from .rules import snap
from . import layers as L


def column_x(cols, strap_every, wc, ws):
    """x origin of every bit column, and of every strap column."""
    xs, straps = [], []
    x = 0.0
    for c in range(cols):
        if c % strap_every == 0:
            straps.append(snap(x)); x += ws
        xs.append(snap(x)); x += wc
    straps.append(snap(x)); x += ws
    return xs, straps, snap(x)


def bitcell_array(rows, cols, strap_every=8, name=None, sz=None):
    """Return (gdstk.Library, top cell name, info)."""
    bc, info = bitcell(sz)
    st, sinfo = strap(info)
    name = name or f"array_{rows}x{cols}"
    top = gdstk.Cell(name)
    H, wc, ws = info["H"], info["W"], sinfo["W"]
    xs, straps, W = column_x(cols, strap_every, wc, ws)

    def place(cell, x, r):
        if r % 2 == 0:
            top.add(gdstk.Reference(cell, (x, r * H)))
        else:
            top.add(gdstk.Reference(cell, (x, (r + 1) * H), x_reflection=True))

    for r in range(rows):
        for x in xs:
            place(bc.cell, x, r)
        for x in straps:
            place(st.cell, x, r)
    # top-level pin labels on the bit lines and rails
    lab = L.LABEL
    for c, x in enumerate(xs):
        for net, dx in (("BL", info["x_bl"]), ("BLB", info["x_blb"])):
            for lt in (lab["met1"], L.PIN["met1"]):
                top.add(gdstk.Label(f"{net}{c}", (snap(x + dx), snap(H / 2)),
                                    layer=lt[0], texttype=lt[1]))
    for r in range(rows):
        def yy(v):
            return snap(r * H + v) if r % 2 == 0 else snap((r + 1) * H - v)
        for net, v in ((f"WL{r}", info["y_wl"]), ("GND", info["y_gnd"]),
                       ("VDD", info["y_vdd"])):
            for lt in (lab["met2"], L.PIN["met2"]):
                top.add(gdstk.Label(net, (snap(straps[0] + ws / 2), yy(v)),
                                    layer=lt[0], texttype=lt[1]))
    lib = gdstk.Library(unit=1e-6, precision=1e-9)
    lib.add(top, bc.cell, st.cell)
    info2 = dict(info, rows=rows, cols=cols, W=W, Htot=snap(rows * H),
                 strap_W=ws, xs=xs, straps=straps)
    return lib, name, info2


def array_spice(rows, cols, name, cell="sram6t"):
    """Reference netlist of the array (bit cells only; straps hold no devices)."""
    pins = [f"BL{c}" for c in range(cols)] + [f"BLB{c}" for c in range(cols)]
    pins += [f"WL{r}" for r in range(rows)] + ["VDD", "GND"]
    lines = [f".subckt {name} " + " ".join(pins)]
    for r in range(rows):
        for c in range(cols):
            lines.append(f"X{r}_{c} BL{c} BLB{c} WL{r} VDD GND VDD GND {cell}")
    lines.append(f".ends {name}")
    return "\n".join(lines) + "\n"
