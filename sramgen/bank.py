"""One SRAM bank: array + column periphery + row decoder + predecoders +
column decoder + control, with a met3/met4 power grid.

Floorplan (y up, the array's bottom-left corner at the origin):

            +-----------+----------------------------------+
            | row       |  bitcell array (R x C)           |   met4 power
            | decoder   |                                  |   rails on top
            +-----------+----------------------------------+
  routing   |  region R (maze routed: predecode bus,       | column groups
  region    |  SEL / PCHGB / SAE / WEN, EN, macro inputs)  | (C / 4 of them)
            +----------------------------------------------+
            | predecode groups | coldec | control |            met4 rails
            +----------------------------------------------+   at the bottom

Hierarchy is kept: the array, every column group, the decoder and each
logic block are separate cells, so Magic extracts and netgen compares
them one by one (hierarchical LVS).
"""
import math
from collections import defaultdict

import gdstk

from . import cellgen as CG
from . import logic as LG
from . import decoder as D
from . import periphery as P
from . import cells as C
from . import netlist as N
from .array import bitcell_array, array_spice
from .bitcell import bitcell, bitcell_spice
from .rules import snap
from .layers import DRAWING

M = 4   # column mux ratio used everywhere in this course


def _rect(cell, layer, x0, y0, x1, y1):
    l, d = DRAWING[layer]
    cell.add(gdstk.rectangle((snap(x0), snap(y0)), (snap(x1), snap(y1)), layer=l, datatype=d))


def _label(cell, layer, x, y, text):
    from .layers import LABEL, PIN
    for lt in (LABEL[layer], PIN[layer]):
        cell.add(gdstk.Label(text, (snap(x), snap(y)), layer=lt[0], texttype=lt[1]))


def _flatten_into(top, asm, dx, dy):
    for poly in asm.dw.cell.polygons:
        if poly.datatype in (5, 16) or (poly.layer, poly.datatype) == (235, 4):
            continue
        p = poly.copy(); p.translate(snap(dx), snap(dy)); top.add(p)


def build(rows, cols, name=None, pg_max_w=None, wl_scale=None, strong_ctl=None, strong_pre=None,
          tg=None):
    """Return (gdstk.Library, top name, info, reference SPICE text)."""
    assert cols % M == 0
    name = name or f"bank_{rows}x{cols}"
    bi = bitcell()[1]
    nrow = int(math.log2(rows))
    groups = D.groups_for(nrow)
    G = cols // M
    lib = gdstk.Library(unit=1e-6, precision=1e-9)

    # ---- sub-blocks -----------------------------------------------------
    alib, aname, ainfo = bitcell_array(rows, cols, strap_every=4)
    for c in alib.cells:
        lib.add(c)
    acell = next(c for c in lib.cells if c.name == aname)
    if pg_max_w is None:      # big banks use the compact floorplan from episode 20
        pg_max_w = 40.0 if rows >= 256 else 1000.0
    pc_w = 1.0 if rows >= 256 else 0.64       # tall columns: wider precharge (episode 11)
    if tg is None:      # from 64 rows the bit lines swing too little at sensing for an
        tg = rows >= 64  # NMOS-only mux: transmission-gate mux (found post layout, episode 21)
    grp, ginfo = P.column_group(M, pc_w=pc_w, tg=tg)
    gcell = grp.dw.cell
    lib.add(gcell)
    if wl_scale is None:
        wl_scale = 2.0 if cols >= 128 else 1.0  # long word lines: 2x driver (episode 14)
    dcell, dinfo = D.row_decoder(rows, scale=wl_scale)
    lib.add(dcell)
    blocks = []      # (asm, info, gates, ports, name)
    bit = 0
    for g, b in enumerate(groups):
        gated = (g == 0)
        bname = f"pg{b}{'g' if gated else 'u'}_{g}"
        if strong_pre is None:
            strong_pre = rows >= 256          # long predecode lines: tapered drivers (episode 25)
        gates, ins, outs = LG.predecode_group(g, b, bit, gated, strong=strong_pre)
        asm, inf = LG.place_and_route(bname, gates, ins, outs, max_w=pg_max_w, gap=1.29)
        blocks.append((asm, inf, gates, ins + outs, bname))
        bit += b
    gates, ins, outs = LG.column_decoder(2, selb=tg)
    asm, inf = LG.place_and_route("coldec", gates, ins, outs)
    blocks.append((asm, inf, gates, ins + outs, "coldec"))
    # sense delay grows with the bit line length (tuned in simulation, episode 15)
    if strong_ctl is None:
        strong_ctl = cols >= 128              # 32 column groups on PCHGB / SAE / WEN (episode 25)
    # small banks: 4 + rows / 32 stages (episode 15). Tall banks with the tapered
    # predecode drivers: 12 stages, tuned on the post-layout critical path (episode 25)
    stages = 4 + rows // 32 if rows < 256 else 12
    gates, ins, outs = LG.control(delay_stages=stages, strong=strong_ctl)
    asm, inf = LG.place_and_route("control", gates, ins, outs)
    blocks.append((asm, inf, gates, ins + outs, "control"))
    for asm, inf, *_ in blocks:
        if inf["failed"]:
            raise RuntimeError(f"{asm.name}: unrouted {inf['failed']}")
        lib.add(asm.dw.cell)

    # ---- floorplan --------------------------------------------------------
    Wd, Ha, Wa = dinfo["W"], snap(rows * bi["H"]), ainfo["W"]
    Hg = ginfo["H"]
    gap_b = 1.29
    W_blocks = sum(a.W for a, *_ in blocks) + gap_b * (len(blocks) - 1)
    W_R = CG.gup(max(W_blocks, Wd) + 2.58)          # routing region width
    H_R = CG.gup(Hg + 3.44)
    x_R = -W_R                                      # region spans [-W_R, 0]
    y_R = -H_R
    H_blk = max(a.st.height for a, *_ in blocks)
    y_blk = snap(y_R - H_blk)                       # blocks hang below R
    top = gdstk.Cell(name)
    top.add(gdstk.Reference(acell, (0, 0)))
    for g in range(G):
        top.add(gdstk.Reference(gcell, (snap(g * ginfo["W"]), snap(-Hg))))
    top.add(gdstk.Reference(dcell, (snap(-Wd), 0)))
    bx = snap(x_R + 2.58)
    bpos = {}
    for asm, inf, *_ in blocks:
        yb = snap(y_R - asm.st.height)
        top.add(gdstk.Reference(asm.dw.cell, (bx, yb)))
        bpos[asm.name] = (bx, yb)
        bx = snap(bx + asm.W + gap_b)

    # ---- routing region R ------------------------------------------------
    reg = P.Assembly(name + "_route", W_R, H_R)
    pins = defaultdict(set)

    def fixed(net, layer, x, y, w=0.32, h=0.43, side="top"):
        """A pin pad in region coordinates."""
        reg.rect(layer, x - w / 2, y - h / 2, x + w / 2, y + h / 2, net)
        pins[net].add((layer, snap(x), snap(y)))

    # neighbours' metal near the region edges becomes obstacles, so the
    # router keeps its spacing to them (decoder above, groups right,
    # logic blocks below)
    def obstacles(cell, dx, dy, keep):
        for poly in cell.get_polygons(apply_repetitions=True, include_paths=True, depth=None):
            if poly.datatype != 20:
                continue
            lname = {67: "li1", 68: "met1", 69: "met2"}.get(poly.layer)
            if not lname:
                continue
            (x0, y0), (x1, y1) = poly.bounding_box()
            box = (snap(x0 + dx - x_R), snap(y0 + dy - y_R), snap(x1 + dx - x_R), snap(y1 + dy - y_R))
            if keep(box):
                reg.shapes.append((lname, box, "__ext__"))
    obstacles(dcell, -Wd, 0, lambda b: b[1] < H_R + 0.6)
    obstacles(gcell, 0, -Hg, lambda b: b[0] < W_R + 0.6)
    for asm, inf, *_ in blocks:
        bx0, by0 = bpos[asm.name]
        obstacles(asm.dw.cell, bx0, by0, lambda b: b[3] > -0.6)
    # predecode bus stubs at the region top, under the decoder
    for n, xl in dinfo["x_lines"].items():
        xr = snap(xl - Wd - x_R)
        fixed(n, "met2", xr, snap(H_R - 0.215), w=0.14)
    # group control lines at the region's right edge
    for n, yl in ginfo["lines"].items():
        yr = snap(yl - Hg - y_R)
        reg.rect("met2", W_R - 0.645, yr - 0.16, W_R, yr + 0.16, n)
        pins[n].add(("met2", snap(W_R - 0.215), snap(yr)))
        pins[n].add(("met2", snap(W_R - 0.43), snap(yr)))
    # block ports (pads on each block's top edge = region bottom)
    for asm, inf, gates_, ports, bname in blocks:
        bx0, by0 = bpos[asm.name]
        for n, (layer, px, py) in inf["port_xy"].items():
            x = snap(bx0 + px - x_R)
            reg.rect("met2", x - 0.16, 0, x + 0.16, 0.43, n)
            pins[n].add(("met2", x, 0.215))
    # macro inputs on the region's left edge
    in_pins = [f"A{i}" for i in range(nrow)] + ["C0", "C1", "CLK", "WE"]
    for k, n in enumerate(in_pins):
        y = snap(0.86 + k * 0.645)
        reg.rect("met2", 0, y - 0.16, 0.43, y + 0.16, n)
        pins[n].add(("met2", 0.215, y))
    # outside metal that touches one of our pin pads belongs to that net
    pads = [(n, b) for (L, b, n) in reg.shapes if n in pins and L == "met2"]
    def touches(a, b):
        return a[0] <= b[2] + 1e-6 and b[0] <= a[2] + 1e-6 and a[1] <= b[3] + 1e-6 and b[1] <= a[3] + 1e-6
    for i, (L, b, n) in enumerate(reg.shapes):
        if n == "__ext__" and L == "met2":
            for pn, pb in pads:
                if touches(b, pb):
                    reg.shapes[i] = (L, b, pn)
                    break
    nets = {n: p for n, p in pins.items() if len(p) > 1}
    failed = CG.route_with_retries(reg, nets)
    CG.fill_notches(reg)
    CG.fill_holes(reg)
    if failed:
        raise RuntimeError(f"{name}: routing region failed {failed}")
    _flatten_into(top, reg, x_R, y_R)
    for k, n in enumerate(in_pins):
        _label(top, "met2", x_R + 0.215, y_R + 0.86 + k * 0.645, n)

    # ---- power grid: met3 side straps + met4 rails top and bottom --------
    y_bot = snap(y_blk - 3.0)
    for net, xs in (("VDD", x_R + 0.2), ("GND", x_R + 0.86)):
        _rect(top, "met3", xs - 0.15, y_bot, xs + 0.15, Ha)
    rails = {"VDD": (Ha - 1.5, Ha - 0.5), "GND": (Ha - 3.0, Ha - 2.0)}
    rails_b = {"VDD": (y_bot, y_bot + 1.0), "GND": (y_bot + 1.5, y_bot + 2.5)}
    x_end = snap(Wa)
    for net in ("VDD", "GND"):
        for (y0, y1) in (rails[net], rails_b[net]):
            _rect(top, "met4", x_R, y0, x_end, y1)
        _label(top, "met4", x_R + 1.0, (rails[net][0] + rails[net][1]) / 2, net)
    # via3 wherever a met3 strap crosses a met4 rail of its own net
    strap_x = {"VDD": [], "GND": []}
    for s in ainfo["straps"]:                         # array + groups straps
        strap_x["VDD"].append((s + 0.2, "top")); strap_x["GND"].append((s + 0.86, "top"))
    strap_x["VDD"].append((-Wd + 0.2, "top")); strap_x["GND"].append((-Wd + 0.86, "top"))
    for asm, *_ in blocks:
        bx0, by0 = bpos[asm.name]
        strap_x["VDD"].append((bx0 + 0.2, "bot")); strap_x["GND"].append((bx0 + 0.86, "bot"))
    strap_x["VDD"].append((x_R + 0.2, "both")); strap_x["GND"].append((x_R + 0.86, "both"))
    for net in ("VDD", "GND"):
        for x, where in strap_x[net]:
            spans = []
            if where in ("top", "both"):
                spans.append(rails[net])
            if where in ("bot", "both"):
                spans.append(rails_b[net])
            for (y0, y1) in spans:
                if where == "bot":    # extend block straps down to the rail
                    _rect(top, "met3", x - 0.15, y0, x + 0.15, by0_of(x, blocks, bpos))
                yc = snap((y0 + y1) / 2)
                _rect(top, "met3", x - 0.19, yc - 0.19, x + 0.19, yc + 0.19)
                _rect(top, "via3", x - 0.1, yc - 0.1, x + 0.1, yc + 0.1)
                _rect(top, "met4", x - 0.165, yc - 0.165, x + 0.165, yc + 0.165)
    # DIN / DOUT labels at each group's bottom pins
    for g in range(G):
        for n in ("DIN", "DOUT"):
            layer, x, y = _group_pin(grp, n)
            _label(top, "met2", g * ginfo["W"] + x, -Hg + y, f"{n}{g}")
    lib.add(top)
    info = dict(tg=tg, rows=rows, cols=cols, groups=groups, G=G, W=snap(x_end - x_R),
                H=snap(Ha - y_bot), area_um2=round((x_end - x_R) * (Ha - y_bot), 1),
                array_W=Wa, array_H=Ha, words=rows * M, bits=G, in_pins=in_pins,
                # geometry the wrapper and the top level need
                x0=snap(x_R), y0=snap(y_bot), x_R=snap(x_R), y_R=snap(y_R), Wg=ginfo["W"], Hg=Hg,
                in_xy={n: (snap(x_R + 0.215), snap(y_R + 0.86 + k * 0.645)) for k, n in enumerate(in_pins)},
                din_x=_group_pin(grp, "DIN")[1], dout_x=_group_pin(grp, "DOUT")[1],
                straps=list(ainfo["straps"]), rails_bot=rails_b, rails_top=rails)
    ref = reference(rows, cols, name, groups, blocks, dinfo, in_pins, pc_w=pc_w, gname=grp.name,
                    wl_scale=wl_scale, dname=dcell.name, tg=tg)
    return lib, name, info, ref


def by0_of(x, blocks, bpos):
    for asm, *_ in blocks:
        bx0, by0 = bpos[asm.name]
        if bx0 <= x <= bx0 + asm.W:
            return by0 + 0.5
    return 0


def _group_pin(grp, net):
    for layer, b, n in grp.shapes:
        if n == net and layer == "met2" and b[1] <= 0.001:
            return layer, snap((b[0] + b[2]) / 2), 0.215
    raise KeyError(net)


def reference(rows, cols, name, groups, blocks, dinfo, in_pins, pc_w=0.64, gname=None,
              wl_scale=1.0, dname=None, tg=False):
    """Hierarchical reference netlist of the bank (for netgen)."""
    defs = {}
    def add(text):
        for sub, c in N.parse(text).items():
            pass
        # keep each .subckt block once
        cur, buf = None, []
        for line in text.splitlines():
            low = line.lower()
            if low.startswith(".subckt"):
                cur, buf = line.split()[1], [line]
            elif cur:
                buf.append(line)
                if low.startswith(".ends"):
                    defs.setdefault(cur, "\n".join(buf)); cur = None
    G = cols // M
    aname = f"array_{rows}x{cols}"
    add(bitcell_spice() + array_spice(rows, cols, aname))
    add(P.column_group_spice(M, pc_w=pc_w, tg=tg))
    add(D.row_decoder_spice(rows, scale=wl_scale))
    for asm, inf, gates, ports, bname in blocks:
        add(LG.block_spice(bname, gates, ports))
    pins = in_pins + [f"DIN{g}" for g in range(G)] + [f"DOUT{g}" for g in range(G)] + ["VDD", "GND"]
    body = [f".subckt {name} " + " ".join(pins)]
    a_pins = [f"BL{c}" for c in range(cols)] + [f"BLB{c}" for c in range(cols)]
    a_pins += [f"WL{r}" for r in range(rows)] + ["VDD", "GND"]
    body.append("XARR " + " ".join(a_pins) + f" {aname}")
    for g in range(G):
        bl = [f"BL{4 * g + k}" for k in range(M)] + [f"BLB{4 * g + k}" for k in range(M)]
        sel = " SEL0 SEL1 SEL2 SEL3" + (" SELB0 SELB1 SELB2 SELB3" if tg else "")
        body.append(f"XG{g} " + " ".join(bl) + sel + " PCHGB SAE WEN "
                    f"DIN{g} DOUT{g} VDD GND {gname}")
    lines = D.bus_lines(groups)
    body.append("XDEC " + " ".join(lines + [f"WL{r}" for r in range(rows)] + ["VDD", "GND"])
                + f" {dname}")
    for asm, inf, gates, ports, bname in blocks:
        body.append(f"X{bname} " + " ".join(ports + ["VDD", "GND"]) + f" {bname}")
    body.append(f".ends {name}")
    return "\n\n".join(defs.values()) + "\n\n" + "\n".join(body) + "\n"
