"""Multi-bank memories: bank wrappers, the shared data bus and the top level.

A bank keeps its own decoder, column circuits and control. To put several
banks on one chip, each bank gets a wrapper:

  * an I/O strip under the column groups: one tristate driver per data bit,
    so only the selected bank drives the shared DOUT bus (bus = !DOUT, and a
    keeper holds the bus while no bank drives it)
  * a small control block: the bank's clock is CLK AND SEL, so an unselected
    bank stays in precharge and its sense amps never fire
  * escape wires that bring every bank input down to the wrapper's bottom edge

The top level places wrappers side by side and joins their bottom pins with
straight bus wires in a channel (met4 horizontal tracks, met3 vertical stubs):
global routing by bus planning, the way memory compilers do it.
"""
import math
import os
from collections import defaultdict

import gdstk

from . import cellgen as CG
from . import cells as C
from . import netlist as N
from .periphery import Assembly, _place, power_straps
from .rules import snap

GX = CG.GX
SLICE_CH = 3.44           # routing channel above the tristate cell


def gup(v, g=GX):
    return snap(math.ceil(round(v / g, 6)) * g)


def tbuf_cell():
    c = list(N.parse(C.tbuf()).values())[0]
    return CG.generate(c, style=CG.Style(height=3.225), name="tbuf")


def io_slice(Wg, x_din, x_dout, name="io_slice"):
    """One data bit of the I/O strip, Wg wide, tiled under every column group.

    Top edge: DIN and DOUT arrive at x_din / x_dout (the group's pins).
    Bottom edge: DIN continues down, BUS leaves (the tristate output).
    EN / ENB run straight across in met1, so abutted slices join them.
    """
    tb = tbuf_cell()
    Hs = gup(3.225 + SLICE_CH)
    asm = Assembly(name, Wg, Hs)
    x_tb = gup(0.0)
    port = _place(asm, tb, x_tb, 0.0, {"A": "DOUT", "EN": "EN", "ENB": "ENB", "Y": "BUS",
                                      "VDD": "VDD", "GND": "GND"}, "tb")
    pins = defaultdict(set)
    for pn, net in (("A", "DOUT"), ("EN", "EN"), ("ENB", "ENB"), ("Y", "BUS")):
        pins[net] |= set(port(pn))
    # rails across the whole slice (abut into continuous rails)
    for y, net in ((0.0, "GND"), (3.225, "VDD")):
        asm.rect("met1", 0, y - CG.RAIL_H / 2, Wg, y + CG.RAIL_H / 2, net)
    # EN / ENB: full width met1 lines in the channel
    ys = {"EN": gup(3.225 + 0.86), "ENB": gup(3.225 + 1.505)}
    for net, y in ys.items():
        asm.rect("met1", 0, y - 0.07, Wg, y + 0.07, net)
        for k in range(1, int(Wg / GX)):
            pins[net].add(("met1", snap(k * GX), y))
    # top pads (from the column group) and bottom pads
    def pad(net, x, y):
        asm.rect("met2", x - 0.16, y - 0.215, x + 0.16, y + 0.215, net)
        pins[net].add(("met2", snap(x), snap(y)))
    pad("DIN", x_din, Hs - 0.215)
    pad("DOUT", x_dout, Hs - 0.215)
    pad("DIN", x_din, 0.215)
    x_bus = gup(5.16)                     # right of the tristate cell, away from DIN / DOUT
    pad("BUS", x_bus, 0.215)
    # met3 power straps at the same x as the column group's straps (0.2 / 0.86),
    # so the bank's power grid continues straight down into the strip
    power_straps(asm, {"VDD": 0.2, "GND": 0.86}, Hs)
    nets = {n: p for n, p in pins.items() if len(p) > 1 and n not in ("VDD", "GND")}
    failed = CG.route_with_retries(asm, nets)
    CG.fill_notches(asm)
    CG.fill_holes(asm)
    for net, (x, y) in (("DIN", (x_din, 0.215)), ("BUS", (x_bus, 0.215))):
        asm.label("met2", x, y, net)
    asm.label("met1", 0.3, ys["EN"], "EN")
    asm.label("met1", 0.3, ys["ENB"], "ENB")
    asm.label("met2", x_dout, Hs - 0.215, "DOUT")
    asm.label("met1", 0.3, 0.0, "GND")
    asm.label("met1", 0.3, 3.225, "VDD")
    info = dict(W=Wg, H=Hs, x_din=x_din, x_dout=x_dout, x_bus=x_bus, failed=failed, y_en=ys)
    return asm, info


def io_slice_spice(name="io_slice"):
    return C.tbuf() + (f".subckt {name} DIN DOUT BUS EN ENB VDD GND\n"
                       f"Xtb DOUT EN ENB BUS VDD GND tbuf\n.ends {name}\n")


# ---------------------------------------------------------------- bank wrapper
def bank_ctl():
    """Per-bank control: BCLK = CLK AND SEL (the bank's own clock), and the
    tristate enables EN = SEL, ENB = !SEL, buffered for G drivers."""
    from . import logic as LG
    G_ = LG.Gate
    gates = [G_("ck0", "nand2", ["CLK", "SEL"], "bclkb"), G_("ck1", "inv4", ["bclkb"], "BCLK"),
             G_("en0", "inv", ["SEL"], "selb"), G_("en1", "inv4", ["selb"], "EN"),
             G_("en2", "inv", ["EN"], "en_i"), G_("en3", "inv4", ["en_i"], "ENB")]
    return gates, ["CLK", "SEL"], ["BCLK", "EN", "ENB"]


def _rect(cell, layer, x0, y0, x1, y1):
    from .layers import DRAWING
    l, d = DRAWING[layer]
    cell.add(gdstk.rectangle((snap(x0), snap(y0)), (snap(x1), snap(y1)), layer=l, datatype=d))


def _label(cell, layer, x, y, text):
    from .layers import LABEL, PIN
    for lt in (LABEL[layer], PIN[layer]):
        cell.add(gdstk.Label(text, (snap(x), snap(y)), layer=lt[0], texttype=lt[1]))


def _via_stack(cell, x, y, lo, hi):
    """Square via stack from layer lo up to layer hi at (x, y)."""
    order = ["met1", "met2", "met3", "met4"]
    cut = {"met1": ("via", 0.15), "met2": ("via2", 0.2), "met3": ("via3", 0.2)}
    pad = {"met1": 0.16, "met2": 0.185, "met3": 0.19, "met4": 0.165}
    for L in order[order.index(lo):order.index(hi) + 1]:
        _rect(cell, L, x - pad[L], y - pad[L], x + pad[L], y + pad[L])
    for L in order[order.index(lo):order.index(hi)]:
        c, s = cut[L]
        _rect(cell, c, x - s / 2, y - s / 2, x + s / 2, y + s / 2)


def wrapper(rows, cols, name=None):
    """Bank + I/O strip + bank control + escapes. Returns (lib, name, info, ref spice)."""
    from . import bank as B
    from . import logic as LG
    name = name or f"bankw_{rows}x{cols}"
    blib, bname, bi, bref = B.build(rows, cols)
    lib = gdstk.Library(unit=1e-6, precision=1e-9)
    for c in blib.cells:
        lib.add(c)
    bcell = next(c for c in lib.cells if c.name == bname)
    G, Wg = bi["G"], bi["Wg"]
    sl, si = io_slice(Wg, bi["din_x"], bi["dout_x"])
    if si["failed"]:
        raise RuntimeError(f"io slice: {si['failed']}")
    lib.add(sl.dw.cell)
    gates, ins, outs = bank_ctl()
    ctl, ci = LG.place_and_route(f"{name}_ctl", gates, ins, outs)
    if ci["failed"]:
        raise RuntimeError(f"bank ctl: {ci['failed']}")
    lib.add(ctl.dw.cell)

    top = gdstk.Cell(name)
    top.add(gdstk.Reference(bcell, (0, 0)))
    y_bot, x_R, Hs = bi["y0"], bi["x_R"], si["H"]
    in_pins = [p for p in bi["in_pins"] if p != "CLK"]
    # ---- I/O strip under the column groups; the band also holds the control
    # block and a routing channel above it for the escapes
    chan = 3.87
    y_s = snap(CG.gup(y_bot - 0.645 - chan - max(Hs, ci["H"]), -GX) if False else
               y_bot - 0.645 - chan - CG.gup(max(Hs, ci["H"])))
    for g in range(G):
        top.add(gdstk.Reference(sl.dw.cell, (snap(g * Wg), y_s)))
    # DIN / DOUT drops from the group pins down to the strip, power straps bridged
    yg = snap(-bi["Hg"] + 0.215)
    for g in range(G):
        for x in (bi["din_x"], bi["dout_x"]):
            _rect(top, "met2", g * Wg + x - 0.07, y_s + Hs - 0.215, g * Wg + x + 0.07, yg)
        for net, dx in (("VDD", 0.2), ("GND", 0.86)):
            x = g * Wg + dx
            _rect(top, "met3", x - 0.15, y_s + Hs, x + 0.15, -bi["Hg"])
            r0, r1 = bi["rails_bot"][net]
            _via_stack(top, x, snap((r0 + r1) / 2), "met3", "met4")
    # ---- escapes: bank inputs leave the bank's left edge on met2, turn down on met3
    pitch = 0.645
    esc_x = {}
    for k, n in enumerate(bi["in_pins"]):
        x0, y0 = bi["in_xy"][n]
        xk = snap(x_R - 0.86 - k * pitch)
        esc_x[n] = xk
        _rect(top, "met2", xk - 0.185, y0 - 0.14, x0 + 0.16, y0 + 0.14)
        _via_stack(top, xk, y0, "met2", "met3")
    x_left = snap(min(esc_x.values()) - 1.29)
    # ---- control block and the routing region below the bank's left part
    # the control block's met3 straps go straight up to the bank's bottom rails;
    # slide the block right until they line up with (or keep clear of) the
    # bank's own met3 near those rails
    near = []
    for poly in bcell.get_polygons(depth=None, layer=70, datatype=20):
        (a0, b0), (a1, b1) = poly.bounding_box()
        if b0 <= y_bot + 2.5 and b1 >= y_bot - 0.01 and a1 < 0:
            near.append((a0, a1))
    def ok(bx):
        for dx in (0.2, 0.86):
            x = bx + dx
            for a0, a1 in near:
                if abs((a0 + a1) / 2 - x) < 1e-3:
                    continue
                if not (a1 + 0.3 <= x - 0.19 or x + 0.19 + 0.3 <= a0):
                    return False
        return True
    bx = snap(x_R + 1.29)
    while not ok(bx):
        bx = snap(bx + GX)
    by = y_s
    if bx + ctl.W > -1.72:
        raise RuntimeError("bank control block does not fit under the bank's left part")
    top.add(gdstk.Reference(ctl.dw.cell, (bx, by)))
    reg_x0, reg_x1 = x_left, snap(-1.505)
    reg_y0, reg_y1 = y_s, snap(y_bot - 0.645)
    Wr, Hr = snap(reg_x1 - reg_x0), snap(reg_y1 - reg_y0)
    if os.environ.get("NV_DEBUG"): print(f"[wrapper] x_R={x_R} y_bot={y_bot} y_s={y_s} ctl {ci['W']}x{ci['H']} at {bx} region x {reg_x0}..{reg_x1} y {reg_y0}..{reg_y1}")
    reg = Assembly(name + "_route", Wr, Hr)
    reg.use_met3 = True
    pins = defaultdict(set)
    def rp(net, layer, x, y, w=0.32, h=0.32):       # a pad in region coordinates
        xr, yr = snap(x - reg_x0), snap(y - reg_y0)
        reg.rect(layer, xr - w / 2, yr - h / 2, xr + w / 2, yr + h / 2, net)
        pins[net].add((layer, xr, yr))
    # obstacles: the control block (all metal), the power straps we add
    for poly in ctl.dw.cell.get_polygons(apply_repetitions=True, include_paths=True, depth=None):
        lname = {67: "li1", 68: "met1", 69: "met2", 70: "met3"}.get(poly.layer)
        if not lname or poly.datatype != 20:
            continue
        (a0, b0), (a1, b1) = poly.bounding_box()
        owner = "__ext__"               # a port's own metal belongs to that net
        for pn, (pl, px, py) in ci["port_xy"].items():
            # the pad and the stub stack under it (same column, near the top edge)
            if pl == lname and a0 - 1e-6 <= px <= a1 + 1e-6 and b1 >= py - 1.0 and b0 <= py + 1e-6:
                owner = pn
        reg.shapes.append((lname, (snap(a0 + bx - reg_x0), snap(b0 + by - reg_y0),
                                   snap(a1 + bx - reg_x0), snap(b1 + by - reg_y0)), owner))
    # control block power straps continue up to the bank's bottom met4 rails
    for net, dx in (("VDD", 0.2), ("GND", 0.86)):
        x = bx + dx
        _rect(top, "met3", x - 0.15, by, x + 0.15, bi["rails_bot"][net][1])   # up to its own rail
        reg.shapes.append(("met3", (snap(x - 0.15 - reg_x0), 0, snap(x + 0.15 - reg_x0), Hr), net))
        r0, r1 = bi["rails_bot"][net]
        _via_stack(top, x, snap((r0 + r1) / 2), "met3", "met4")
    # escapes arrive at the region's top edge (met3)
    for n, xk in esc_x.items():
        _rect(top, "met3", xk - 0.15, reg_y1 - 0.3, xk + 0.15, bi["in_xy"][n][1])
        net = "BCLK" if n == "CLK" else n
        rp(net, "met3", xk, reg_y1 - 0.215, w=0.3, h=0.43)
        reg.shapes.append(("met3", (snap(xk - 0.15 - reg_x0), snap(Hr - 0.3), snap(xk + 0.15 - reg_x0), Hr), net))
    # control block ports (pads on its top edge)
    for n, (layer, px, py) in ci["port_xy"].items():
        rp(n, "met2", bx + px, by + py)
    # EN / ENB: bridges from the region's right edge to the strip lines
    for n in ("EN", "ENB"):
        y = snap(y_s + si["y_en"][n])
        _rect(top, "met1", reg_x1 - 0.43, y - 0.07, 0.3, y + 0.07)
        rp(n, "met1", reg_x1 - 0.215, y, w=0.43, h=0.14)
    # wrapper inputs on the bottom edge, left of the control block
    bottom_pins = in_pins + ["CLK", "SEL"]
    bpin = {}
    for k, n in enumerate(bottom_pins):
        x = snap(reg_x0 + 0.43 + k * 0.645)
        if x > bx - 0.43:
            raise RuntimeError("not enough room for the wrapper pins left of the control block")
        rp(n, "met2", x, y_s + 0.215, w=0.32, h=0.43)
        bpin[n] = (x, snap(y_s + 0.215))
    # the top level brings met3 stubs up to the bottom pins (ending 0.02 under the
    # wrapper edge), so keep the region's met3 off the bottom edge
    reg.shapes.append(("met3", (0, 0, Wr, 0.05), "__ext__"))
    nets = {n: p for n, p in pins.items() if len(p) > 1}
    failed = CG.route_with_retries(reg, nets)
    CG.fill_notches(reg)
    CG.fill_holes(reg)
    if failed:
        raise RuntimeError(f"{name}: wrapper region failed {failed}")
    from .bank import _flatten_into
    _flatten_into(top, reg, reg_x0, reg_y0)
    # ---- labels: wrapper ports
    for n, (x, y) in bpin.items():
        _label(top, "met2", x, y, n)
    for g in range(G):
        _label(top, "met2", g * Wg + bi["din_x"], y_s + 0.215, f"DIN{g}")
        _label(top, "met2", g * Wg + si["x_bus"], y_s + 0.215, f"BUS{g}")
    for net, dx in (("VDD", 0.2), ("GND", 0.86)):
        _label(top, "met3", dx, snap(y_s + Hs / 2), net)
    lib.add(top)
    x0 = reg_x0
    info = dict(bank=bi, rows=rows, cols=cols, G=G, Wg=Wg, x0=x0, y0=y_s, x1=bi["array_W"], y1=bi["array_H"],
                W=snap(bi["array_W"] - x0), H=snap(bi["array_H"] - y_s), bottom_pins=bpin,
                din=[(snap(g * Wg + bi["din_x"]), snap(y_s + 0.215)) for g in range(G)],
                bus=[(snap(g * Wg + si["x_bus"]), snap(y_s + 0.215)) for g in range(G)],
                ports=bottom_pins + [f"DIN{g}" for g in range(G)] + [f"BUS{g}" for g in range(G)])
    info["area_um2"] = round(info["W"] * info["H"], 1)
    ref = wrapper_spice(name, bname, bref, bi, G, in_pins)
    return lib, name, info, ref


def wrapper_spice(name, bname, bref, bi, G, in_pins):
    from . import logic as LG
    gates, ins, outs = bank_ctl()
    ctl_txt = LG.block_spice(f"{name}_ctl", gates, ins + outs)
    pins = in_pins + ["CLK", "SEL"] + [f"DIN{g}" for g in range(G)] + [f"BUS{g}" for g in range(G)] + ["VDD", "GND"]
    bank_pins = bi["in_pins"] + [f"DIN{g}" for g in range(G)] + [f"DOUT{g}" for g in range(G)] + ["VDD", "GND"]
    bank_conn = [("BCLK" if p == "CLK" else p) for p in bi["in_pins"]] + [f"DIN{g}" for g in range(G)] + \
                [f"DOUT{g}" for g in range(G)] + ["VDD", "GND"]
    lines = [f".subckt {name} " + " ".join(pins),
             f"Xbank {' '.join(bank_conn)} {bname}",
             f"Xctl CLK SEL BCLK EN ENB VDD GND {name}_ctl"]
    for g in range(G):
        lines.append(f"Xio{g} DIN{g} DOUT{g} BUS{g} EN ENB VDD GND io_slice")
    lines.append(f".ends {name}")
    return bref + ctl_txt + io_slice_spice() + "\n".join(lines) + "\n"


# ---------------------------------------------------------------- top level
def select_gates(k, nb):
    """Bank select decoder: BA[k-1:0] -> SEL0..SEL{nb-1} (one-hot)."""
    from . import logic as LG
    G_ = LG.Gate
    g = [G_(f"bi{b}", "inv", [f"BA{b}"], f"bab{b}") for b in range(k)]
    lit = lambda b, v: f"BA{b}" if v else f"bab{b}"       # literal that is 1 when bit b == v
    nlit = lambda b, v: f"bab{b}" if v else f"BA{b}"      # its complement
    if k == 1:
        g += [G_("bb0", "inv", ["bab0"], "SEL1"), G_("bs0", "inv", ["BA0"], "SEL0")]
    elif k == 2:
        for i in range(nb):
            g.append(G_(f"s{i}", "nor2", [nlit(0, i & 1), nlit(1, i >> 1 & 1)], f"SEL{i}"))
    elif k == 4:
        for j in range(4):
            g.append(G_(f"pa{j}", "nor2", [nlit(0, j & 1), nlit(1, j >> 1 & 1)], f"pa{j}"))
            g.append(G_(f"pb{j}", "nor2", [nlit(2, j & 1), nlit(3, j >> 1 & 1)], f"pb{j}"))
        for i in range(nb):
            g.append(G_(f"sn{i}", "nand2", [f"pa{i & 3}", f"pb{i >> 2}"], f"seln{i}"))
            g.append(G_(f"s{i}", "inv", [f"seln{i}"], f"SEL{i}"))
    else:
        raise ValueError(k)
    return g


def topctl(k, nb, bits):
    """Top control: bank select decoder, and per data bit the output inverter
    (DOUT = !BUS) plus a weak inverter back onto the bus: together a keeper."""
    from . import logic as LG
    G_ = LG.Gate
    gates = select_gates(k, nb)
    for b in range(bits):
        gates.append(G_(f"o{b}", "inv", [f"BUS{b}"], f"DOUT{b}"))
        gates.append(G_(f"k{b}", "winv", [f"DOUT{b}"], f"BUS{b}"))
    ins = [f"BA{b}" for b in range(k)] + [f"BUS{b}" for b in range(bits)]
    outs = [f"SEL{i}" for i in range(nb)] + [f"DOUT{b}" for b in range(bits)]
    return gates, ins, outs


class _Composite:
    def __init__(self, cell):
        class D: pass
        self.dw = D(); self.dw.cell = cell


def build_select(name, k, nb):
    from . import logic as LG
    sel = select_gates(k, nb)
    s_ins, s_outs = [f"BA{b}" for b in range(k)], [f"SEL{i}" for i in range(nb)]
    for mw, gp in ((40.0, 0.43), (60.0, 0.43), (40.0, 0.86), (80.0, 0.86)):
        sc, si = LG.place_and_route(f"{name}_sel", sel, s_ins, s_outs, max_w=mw, gap=gp)
        if not si["failed"]:
            break
    return sc, si


def topctl_layout(name, k, nb, bits, place_slices=None, prebuilt_sel=None):
    """Top control as a row of small blocks instead of one big routed block:
    the bank select decoder, then one 'dout slice' per data bit (DOUT = !BUS and
    the weak keeper inverter), each routed once and repeated. All blocks are
    aligned at the top edge, where their ports are; two met4 bars tie their
    met3 power straps together, and the decoder's straps (x = 0.2 / 0.86) are the
    ones the top level connects."""
    from . import logic as LG
    G_ = LG.Gate
    sel = select_gates(k, nb)
    s_ins, s_outs = [f"BA{b}" for b in range(k)], [f"SEL{i}" for i in range(nb)]
    sc, si = prebuilt_sel or build_select(name, k, nb)
    dc, di = LG.place_and_route("dout_slice", [G_("o", "inv", ["BUS"], "DOUT"), G_("k", "winv", ["DOUT"], "BUS")],
                                ["BUS"], ["DOUT"], max_w=40.0, gap=0.43)
    blocks = [(sc.dw.cell, si, {})] + [(dc.dw.cell, di, {"BUS": f"BUS{b}", "DOUT": f"DOUT{b}"}) for b in range(bits)]
    H = max(b[1]["H"] for b in blocks)
    cell = gdstk.Cell(f"{name}_ctl")
    sel_W = si["W"]
    # x of every block: the decoder at 0; the slices either in a row after it, or
    # where place_slices puts them (under the banks, clear of the banks' stubs)
    if place_slices is None:
        xs_b, x = [0.0], snap(CG.gup(sel_W + 0.86))
        for b in range(bits):
            xs_b.append(x); x = snap(x + CG.gup(di["W"] + 0.86))
    else:
        offs = [px for n, (layer, px, py) in sorted(di["port_xy"].items())]
        xs_b = [0.0] + list(place_slices(offs, di["W"]))
    port_xy, xs, x = {}, [], 0.0
    for (c, inf, ren), bx in zip(blocks, xs_b):
        y0 = snap(H - inf["H"])
        cell.add(gdstk.Reference(c, (bx, y0)))
        for n, (layer, px, py) in inf["port_xy"].items():
            port_xy[ren.get(n, n)] = (layer, snap(bx + px), snap(y0 + py))
        xs.append((bx, y0))
        x = max(x, snap(bx + CG.gup(inf["W"] + 0.86)))
    W = snap(x - 0.86)
    for n, (layer, px, py) in port_xy.items():     # named pins, so LVS matches them by name
        _label(cell, layer, px, py, n)
    hmin = min(b[1]["H"] for b in blocks)
    bars = {"VDD": snap(H - 0.35 * hmin), "GND": snap(H - 0.65 * hmin)}
    for net, sx in (("VDD", 0.2), ("GND", 0.86)):
        yb = bars[net]
        _rect(cell, "met4", 0.2 - 0.25 if net == "VDD" else 0.86 - 0.25, yb - 0.3, W, yb + 0.3)
        for bx, by in xs:
            xc = snap(bx + sx)
            _rect(cell, "met3", xc - 0.16, yb - 0.19, xc + 0.16, yb + 0.19)
            _rect(cell, "via3", xc - 0.1, yb - 0.1, xc + 0.1, yb + 0.1)
    failed = list(si["failed"]) + list(di["failed"])
    ti = dict(W=W, H=H, sel_W=sel_W, port_xy=port_xy, failed=failed, blocks=len(blocks))
    spice = (LG.block_spice(f"{name}_sel", sel, s_ins + s_outs) +
             LG.block_spice("dout_slice", [G_("o", "inv", ["BUS"], "DOUT"), G_("k", "winv", ["DOUT"], "BUS")], ["BUS", "DOUT"]))
    body = [f".subckt {name}_ctl " + " ".join(s_ins + [f"BUS{b}" for b in range(bits)] + s_outs +
                                                [f"DOUT{b}" for b in range(bits)] + ["VDD", "GND"])]
    body.append(f"Xsel {' '.join(s_ins + s_outs)} VDD GND {name}_sel")
    for b in range(bits):
        body.append(f"Xd{b} BUS{b} DOUT{b} VDD GND dout_slice")
    body.append(f".ends {name}_ctl")
    return _Composite(cell), ti, [sc.dw.cell, dc.dw.cell], spice + "\n".join(body) + "\n"


TRACK = 1.29          # channel track pitch: met4 0.3 wide, two-cut via3 pads on neighbouring stubs stay 0.3 apart


def _via2_pair(cell, x, ytop):
    """Two via2 cuts in a column, met2 above / met3 below; returns the bottom y."""
    c0, c1 = snap(ytop - 0.185), snap(ytop - 0.585)
    _rect(cell, "met2", x - 0.16, ytop - 0.77, x + 0.16, ytop)
    _rect(cell, "met3", x - 0.165, ytop - 0.77 + 0.02, x + 0.165, ytop - 0.02)
    for c in (c0, c1):
        _rect(cell, "via2", x - 0.1, c - 0.1, x + 0.1, c + 0.1)
    return snap(ytop - 0.77)


def _via3_pair(cell, x, y):
    """Two via3 cuts stacked across a met4 track at height y."""
    for c in (y - 0.2, y + 0.2):
        _rect(cell, "via3", x - 0.1, c - 0.1, x + 0.1, c + 0.1)
    # Magic merges the two cuts into one contact 0.38 x 0.78: cover it on both layers
    _rect(cell, "met3", x - 0.19, y - 0.42, x + 0.19, y + 0.42)
    _rect(cell, "met4", x - 0.22, y - 0.39, x + 0.22, y + 0.39)


def top_row(rows, cols, nb, name=None):
    """nb banks side by side, joined by a bus channel below them."""
    return top_grid(rows, cols, nb, 1, name=name)


M5_W = 4.0          # met5 power strap width
M5_PITCH = 60.0     # strap pitch over the banks (alternating VDD / GND)


def _via4_pair(cell, x, y):
    """Two via4 cuts side by side on a horizontal met4 rail (rail centre y)."""
    for c in (x - 0.8, x + 0.8):
        _rect(cell, "via4", c - 0.4, y - 0.4, c + 0.4, y + 0.4)
    _rect(cell, "met4", x - 1.39, y - 0.59, x + 1.39, y + 0.59)


def top_grid(rows, cols, nbx, nby, name=None, m5=True):
    """nbx x nby banks. Every row of banks has a bus channel under it (met4
    tracks, met3 stubs, two-cut vias); vertical met3 trunks at the left join
    the channels, and two wide met3 trunks carry VDD / GND to every row."""
    from . import logic as LG
    nb = nbx * nby
    k = {2: 1, 4: 2, 16: 4}[nb]
    lib, wname, wi, wref = wrapper(rows, cols)
    wcell = next(c for c in lib.cells if c.name == wname)
    G = wi["G"]
    name = name or (f"sram_{nb}x{rows}x{cols}" if nby == 1 else f"sram_{nbx}x{nby}x{rows}x{cols}")
    gates, ins, outs = topctl(k, nb, G)
    top = gdstk.Cell(name)
    bank_in = [p for p in wi["bottom_pins"] if p != "SEL"]
    shared = bank_in + [f"DIN{g}" for g in range(G)] + [f"BUS{g}" for g in range(G)]
    sel = lambda r: [f"SEL{r * nbx + c}" for c in range(nbx)]
    # nets carried by each channel
    ch_nets = []
    for r in range(nby):
        if r == 0:
            n0 = bank_in + [f"BA{b}" for b in range(k)] + [f"SEL{i}" for i in range(nb)] + \
                 [f"DIN{g}" for g in range(G)] + [f"BUS{g}" for g in range(G)] + [f"DOUT{g}" for g in range(G)]
        else:
            n0 = shared + sel(r)
        ch_nets.append(n0)
    gap = 2.58
    pitch_w = snap(CG.gup(wi["W"] + gap))
    X = [snap(c * pitch_w) for c in range(nbx)]
    # rows bottom-up: channel r sits right under row r
    ch_h = lambda r: snap(1.72 + len(ch_nets[r]) * TRACK + 1.29)
    Y = []
    y = 0.0
    for r in range(nby):
        if r > 0:
            y = snap(y + wi["H"] + gap + ch_h(r))
        Y.append(y)
    y_tr = [{n: snap(Y[r] - 1.72 - t * TRACK) for t, n in enumerate(ch_nets[r])} for r in range(nby)]
    dx = lambda c: snap(X[c] - wi["x0"])
    dy = lambda r: snap(Y[r] - wi["y0"])
    for r in range(nby):
        for c in range(nbx):
            top.add(gdstk.Reference(wcell, (dx(c), dy(r))))
    # ---- stubs: (row, net, x, direction)
    stubs = []
    for r in range(nby):
        for c in range(nbx):
            i = r * nbx + c
            for n, (x, yy) in wi["bottom_pins"].items():
                stubs.append((r, f"SEL{i}" if n == "SEL" else n, snap(x + dx(c)), "down"))
            for g, (x, yy) in enumerate(wi["din"]):
                stubs.append((r, f"DIN{g}", snap(x + dx(c)), "down"))
            for g, (x, yy) in enumerate(wi["bus"]):
                stubs.append((r, f"BUS{g}", snap(x + dx(c)), "down"))
    y_ctl_top = snap(min(y_tr[0].values()) - 1.72)
    # the top control: bank select decoder at the left, one output slice per bit
    # under the bank row, each moved right until its two ports are clear of every
    # bank stub that comes down into channel 0
    taken = sorted(x for r, n, x, d in stubs if r == 0)
    holder = {}
    def place_slices(offs, sw):
        x_ctl_ = holder["x_ctl"]
        out, cur = [], 0.0
        for b in range(G):
            xa = cur
            while any(abs(xa + o - t) < 1.29 for o in offs for t in taken):
                xa = snap(xa + 0.215)
            out.append(snap(xa - x_ctl_))
            cur = snap(xa + CG.gup(sw + 0.86))
        return out
    sel_built = build_select(name, k, nb)
    sel_probe = sel_built[1]
    holder["x_ctl"] = snap(-CG.gup(sel_probe["W"] + 4.3))
    tc, ti, subs, ctl_spice = topctl_layout(name, k, nb, G, place_slices=place_slices, prebuilt_sel=sel_built)
    if ti["failed"]:
        raise RuntimeError(f"top ctl: {ti['failed']}")
    have = {c.name for c in lib.cells}
    for c in subs + [tc.dw.cell]:
        if c.name not in have:
            lib.add(c); have.add(c.name)
    x_ctl = holder["x_ctl"]
    if abs(ti["sel_W"] - sel_probe["W"]) > 1e-6:
        raise RuntimeError("select block size changed between probe and build")
    y_ctl = snap(y_ctl_top - ti["H"])
    top.add(gdstk.Reference(tc.dw.cell, (x_ctl, y_ctl)))
    for n, (layer, px, py) in ti["port_xy"].items():
        stubs.append((0, n, snap(x_ctl + px), "up"))
    for r, n, x, d in stubs:
        yt = y_tr[r][n]
        y0 = Y[r]
        if d == "down":
            yb = _via2_pair(top, x, y0)
            _rect(top, "met2", x - 0.16, y0 - 0.01, x + 0.16, y0 + 0.43)
            _rect(top, "met3", x - 0.15, yt, x + 0.15, yb + 0.02)
        else:
            ytop = snap(y_ctl_top + 0.77)
            _rect(top, "met2", x - 0.16, y_ctl_top - 0.43, x + 0.16, ytop)
            _via2_pair(top, x, ytop)
            _rect(top, "met3", x - 0.15, ytop - 0.75, x + 0.15, yt)
        _via3_pair(top, x, yt)
    # ---- trunks between channels (left of the control block)
    trunk_nets = [n for n in ch_nets[0] if any(n in ch_nets[r] for r in range(1, nby))]
    x_t0 = snap(x_ctl - 2.58)
    x_trunk = {n: snap(x_t0 - j * 0.645) for j, n in enumerate(trunk_nets)}
    x_left = snap((min(x_trunk.values()) if x_trunk else x_t0) - 1.29)
    for n in trunk_nets:
        rs = [r for r in range(nby) if n in ch_nets[r]]
        ya, yb = y_tr[min(rs)][n], y_tr[max(rs)][n]
        x = x_trunk[n]
        _rect(top, "met3", x - 0.15, ya, x + 0.15, yb)
        for r in rs:
            _via3_pair(top, x, y_tr[r][n])
    # ---- tracks
    xs = defaultdict(list)
    for r, n, x, d in stubs:
        xs[(r, n)].append(x)
    for r in range(nby):
        for n in ch_nets[r]:
            pts = xs[(r, n)] + ([x_trunk[n]] if n in x_trunk else [])
            xa = x_left if r == 0 else min(pts) - 0.22
            xb = max(pts) + 0.22 if pts else x_left + 1.0
            _rect(top, "met4", xa, y_tr[r][n] - 0.15, xb, y_tr[r][n] + 0.15)
            if r == 0 and not n.startswith(("SEL", "BUS")):     # chip pins only
                _label(top, "met4", x_left + 0.3, y_tr[r][n], n)
    # ---- power: met3 trunks at the far left; every row's met4 rails bridge to them
    bi = wi["bank"]
    pw = 3.0
    x_pg = {"GND": snap(x_left - 1.29 - pw / 2), "VDD": snap(x_left - 1.29 - pw - 1.29 - pw / 2)}
    y_lo = y_ctl
    y_hi = snap(Y[-1] - wi["y0"] + bi["rails_top"]["VDD"][1])
    for net, x in x_pg.items():
        _rect(top, "met3", x - pw / 2, y_lo, x + pw / 2, y_hi)
        _label(top, "met3", x, snap((y_lo + y_hi) / 2), net)
    def rail_vias(x, y0, y1, w):
        """via3 array where a met3 trunk / strap crosses a met4 rail."""
        n = max(1, int((w - 0.2) // 0.4))
        ny = max(1, int((y1 - y0 - 0.2) // 0.4))
        x0 = snap(x - (n - 1) * 0.2)
        yc0 = snap((y0 + y1) / 2 - (ny - 1) * 0.2)
        for a in range(n):
            for b in range(ny):
                cx, cy = snap(x0 + a * 0.4), snap(yc0 + b * 0.4)
                _rect(top, "via3", cx - 0.1, cy - 0.1, cx + 0.1, cy + 0.1)
    for r in range(nby):
        for net in ("VDD", "GND"):
            for (r0, r1) in (bi["rails_top"][net], bi["rails_bot"][net]):
                ya, yb = snap(r0 + dy(r)), snap(r1 + dy(r))
                for c in range(nbx):
                    xa = snap(x_pg[net] - pw / 2) if c == 0 else snap(X[c - 1] + wi["W"] - 0.5)
                    xb = snap(dx(c) + bi["x_R"] + 0.5)
                    _rect(top, "met4", xa, ya, xb, yb)
                rail_vias(x_pg[net], ya, yb, pw)
                _rect(top, "met3", x_pg[net] - pw / 2, ya, x_pg[net] + pw / 2, yb)
    # GND bridge passes over the VDD trunk? no: VDD trunk is further left, and
    # GND rails start at the GND trunk. VDD rails cross the GND trunk on met4 (no via).
    # the control block's straps: down from row 0's bottom rails, as before
    for net, ddx in (("VDD", 0.2), ("GND", 0.86)):
        x = snap(x_ctl + ddx)
        r0, r1 = bi["rails_bot"][net]
        yc = snap((r0 + r1) / 2 + dy(0))
        _rect(top, "met3", x - 0.15, y_ctl, x + 0.15, snap(r1 + dy(0)))
        _via_stack(top, x, yc, "met3", "met4")
    # ---- met5 power grid: vertical straps over every bank column, two via4
    # cuts onto every met4 rail of their own net, in every bank row
    straps5 = []
    if m5:
        y_top5 = snap(y_hi + 1.0)          # covers the via4 on the top rail
        for c in range(nbx):
            xa = snap(dx(c) + bi["x_R"] + 6.0)
            xb = snap(dx(c) + bi["x1"] - 6.0) if "x1" in bi else snap(dx(c) + bi["array_W"] - 6.0)
            j = 0
            x = xa
            while x <= xb:
                net = "VDD" if j % 2 == 0 else "GND"
                _rect(top, "met5", x - M5_W / 2, y_ctl, x + M5_W / 2, y_top5)
                straps5.append((net, x))
                for r in range(nby):
                    for (r0, r1) in (bi["rails_top"][net], bi["rails_bot"][net]):
                        _via4_pair(top, x, snap((r0 + r1) / 2 + dy(r)))
                j += 1
                x = snap(x + M5_PITCH / 2)
    lib.add(top)
    W = snap(X[-1] + wi["W"] - (x_pg["VDD"] - pw / 2))
    H = snap(Y[-1] + wi["H"] - y_ctl)
    info = dict(nb=nb, nbx=nbx, nby=nby, k=k, rows=rows, cols=cols, bits=G, words=nb * bi["words"],
                kbits=nb * rows * cols // 1024, W=W, H=H, area_um2=round(W * H, 1),
                tracks=[len(c) for c in ch_nets], trunks=len(trunk_nets), m5_straps=len(straps5),
                pg=dict(trunk_x=x_pg, trunk_w=pw, y_lo=y_ctl, y_hi=y_hi, m5_w=M5_W, straps5=straps5,
                        rails=[dict(row=r, net=net, which=wh, y0=snap(rr[0] + dy(r)), y1=snap(rr[1] + dy(r)))
                               for r in range(nby) for net in ("VDD", "GND")
                               for wh, rr in (("top", bi["rails_top"][net]), ("bot", bi["rails_bot"][net]))],
                        banks=[dict(row=r, col=c, x0=snap(dx(c) + bi["x_R"]), x1=snap(dx(c) + bi["array_W"]),
                                    straps=[snap(dx(c) + sx) for sx in bi["straps"]])
                               for r in range(nby) for c in range(nbx)]),
                wrapper=dict((a, wi[a]) for a in ("W", "H", "area_um2")), ctl=dict(W=ti["W"], H=ti["H"]))
    ref = top_spice(name, wname, wref, wi, nb, k, G, gates, ins, outs, bank_in, ctl=ctl_spice)
    return lib, name, info, ref


def top_spice(name, wname, wref, wi, nb, k, G, gates, ins, outs, bank_in, ctl=None):
    from . import logic as LG
    ctl = ctl or LG.block_spice(f"{name}_ctl", gates, ins + outs)
    pins = bank_in + [f"BA{b}" for b in range(k)] + [f"DIN{g}" for g in range(G)] + \
           [f"DOUT{g}" for g in range(G)] + ["VDD", "GND"]
    lines = [f".subckt {name} " + " ".join(pins)]
    wp = wi["ports"]
    for i in range(nb):
        conn = [f"SEL{i}" if p == "SEL" else p for p in wp]
        lines.append(f"Xb{i} {' '.join(conn)} VDD GND {wname}")
    lines.append(f"Xctl {' '.join(ins + outs)} VDD GND {name}_ctl")
    lines.append(f".ends {name}")
    return wref + ctl + "\n".join(lines) + "\n"
