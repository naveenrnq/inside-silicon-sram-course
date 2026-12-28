"""Gate-level blocks (predecoder, column decoder, control) placed and
routed with our own cells: a tiny digital flow.

  netlist of gates -> rows of cells (topological order, alternate rows
  mirrored so neighbours share a rail) -> routing channels between row
  pairs -> maze router for every net -> met3 power straps.

The gate netlist can be written by hand or produced by Yosys from
Verilog (see liberty() for the cell library description Yosys/ABC
uses to map logic onto these cells).
"""
import math
from collections import defaultdict

import gdstk

from . import cells as C
from . import cellgen as CG
from . import netlist as N
from .rules import snap
from .periphery import Assembly, _place, power_straps

ROW_H = 3.225
CHANNEL = 3.87     # routing channel between row pairs

TYPES = {
    "inv": (lambda: C.inv("inv"), ["A"], "Y"),
    "inv4": (lambda: C.inv("inv4", wn=1.04, wp=1.68), ["A"], "Y"),
    "nand2": (lambda: C.nand(2), ["A", "B"], "Y"),
    "nand3": (lambda: C.nand(3), ["A", "B", "C"], "Y"),
    "nand4": (lambda: C.nand(4), ["A", "B", "C", "D"], "Y"),
    "nor2": (lambda: C.nor(2), ["A", "B"], "Y"),
    "winv": (lambda: C.winv("winv"), ["A"], "Y"),
    "inv16": (lambda: C.inv("inv16", wn=4.16, wp=6.72), ["A"], "Y"),
    "inv64": (lambda: C.inv("inv64", wn=16.64, wp=26.88), ["A"], "Y"),
    "dinv": (lambda: C.inv("dinv", wn=0.42, wp=0.84, l=0.5), ["A"], "Y"),   # slow delay stage
}
_CELLS = {}


def lib_cell(t):
    if t not in _CELLS:
        text = TYPES[t][0]()
        c = list(N.parse(text).values())[0]
        _CELLS[t] = (CG.generate(c, style=CG.Style(height=ROW_H)), text)
    return _CELLS[t]


class Gate:
    def __init__(self, name, kind, ins, out):
        self.name, self.kind, self.ins, self.out = name, kind, list(ins), out


def levelize(gates, inputs):
    """Topological level of each gate (inputs are level 0)."""
    level = {n: 0 for n in inputs}
    lv = {}
    todo = list(gates)
    while todo:
        rest = []
        for g in todo:
            if all(i in level for i in g.ins):
                lv[g.name] = max(level[i] for i in g.ins) + 1
                level[g.out] = lv[g.name]
            else:
                rest.append(g)
        if len(rest) == len(todo):
            for g in rest:            # loops: just append them
                lv[g.name] = 99
                level[g.out] = 99
            break
        todo = rest
    return lv


def place_and_route(name, gates, inputs, outputs, max_w=40.0, pin_side="top", channel=None,
                    gap=0.0):
    """Place gates in rows and route. Returns (Assembly, info).

    inputs / outputs: block ports; they get met2 pins on `pin_side`.
    """
    lv = levelize(gates, inputs)
    order = sorted(gates, key=lambda g: (lv[g.name], g.name))
    rows, cur, w = [], [], 0.0
    for g in order:
        cw = lib_cell(g.kind)[0].W + gap
        if cur and w + cw > max_w:
            rows.append(cur); cur, w = [], 0.0
        cur.append(g); w += cw
    if cur:
        rows.append(cur)
    margin = 1.29                     # left margin for the power straps
    W = snap(CG.gup(margin + max(sum(lib_cell(g.kind)[0].W + gap for g in r) for r in rows) + 0.43))
    ys, y = [], 0.0
    if channel is None:   # enough horizontal tracks for about half the nets
        nn = len({g.out for g in gates} | set(inputs))
        channel = max(CHANNEL, CG.gup(0.43 * (nn / 2 + 2)))
    for k in range(len(rows)):
        ys.append(y)
        y += ROW_H + channel          # a routing channel above every row
    n_ports = len(inputs) + len(outputs)
    top_band = snap(CG.gup(1.29))
    H = snap(CG.gup(y + top_band))
    W = max(W, snap(CG.gup(margin + n_ports * 0.645 + 0.86)))
    asm = Assembly(name, W, H)
    asm.use_met3 = True          # four routing layers for gate-level blocks
    pins = defaultdict(set)
    for k, row in enumerate(rows):
        x = margin
        for g in row:
            cell, _ = lib_cell(g.kind)
            ren = {"VDD": "VDD", "GND": "GND"}
            for pn, net in zip(TYPES[g.kind][1], g.ins):
                ren[pn] = net
            ren[TYPES[g.kind][2]] = g.out
            port = _place(asm, cell, x, ys[k], ren, g.name)
            for pn in TYPES[g.kind][1] + [TYPES[g.kind][2]]:
                pins[ren[pn]].update(port(pn))
            if gap:   # filler rails and well across the routing gap
                for yy, net in ((ys[k], "GND"), (ys[k] + ROW_H, "VDD")):
                    asm.rect("met1", x + cell.W, yy - CG.RAIL_H / 2, x + cell.W + gap,
                             yy + CG.RAIL_H / 2, net)
                asm.rect("nwell", x + cell.W - 0.01, ys[k] + cell.y["p0"] - 0.18,
                         x + cell.W + gap + 0.01, ys[k] + ROW_H)
            x += cell.W + gap
        # rails across the margin
        for yy, net in ((ys[k], "GND"), (ys[k] + ROW_H, "VDD")):
            asm.rect("met1", 0, yy - CG.RAIL_H / 2, margin, yy + CG.RAIL_H / 2, net)
    # block ports: met2 pads along the top edge
    port_xy = {}
    for i, n in enumerate(list(inputs) + list(outputs)):
        x = snap(margin + 0.43 + i * 0.645)
        asm.rect("met2", x - 0.16, H - 0.43, x + 0.16, H, n)
        pins[n].add(("met2", x, snap(H - 0.215)))
        asm.label("met2", x, snap(H - 0.215), n)
        port_xy[n] = ("met2", x, snap(H - 0.215))
    power_straps(asm, {"VDD": 0.2, "GND": 0.86}, H)
    asm.label("met3", 0.2, snap(H / 2), "VDD")
    asm.label("met3", 0.86, snap(H / 2), "GND")
    nets = {n: p for n, p in pins.items() if len(p) > 0 and n not in ("VDD", "GND")}
    order = sorted(nets, key=lambda n: -len({(p[1], p[2]) for p in nets[n]}))
    failed = CG.route_with_retries(asm, nets, first=order)
    CG.fill_notches(asm)
    CG.fill_holes(asm)
    CG.fill_min_area(asm)
    asm.dw.cell.add(gdstk.rectangle((0, 0), (W, H), layer=235, datatype=4))
    info = dict(W=W, H=H, rows=len(rows), gates=len(gates), failed=failed, port_xy=port_xy)
    return asm, info


def block_spice(name, gates, ports):
    kinds = sorted({g.kind for g in gates})
    out = [lib_cell(k)[1] for k in kinds]
    body = [f".subckt {name} " + " ".join(ports + ["VDD", "GND"])]
    for g in gates:
        pn = TYPES[g.kind][1]
        cellname = list(N.parse(lib_cell(g.kind)[1]).keys())[0]
        body.append(f"X{g.name} {' '.join(g.ins)} {g.out} VDD GND {cellname}")
    body.append(f".ends {name}")
    return "\n".join(out) + "\n" + "\n".join(body) + "\n"


# ---------------------------------------------------------------- blocks
def predecoder(groups, prefix="A", enable="EN"):
    """One-hot predecode lines P<g>_<i> from address bits A0..; group 0
    is gated by `enable` (the clock) so no word line rises while the
    bit lines precharge."""
    gates, inputs, bit = [], [enable], 0
    for g, b in enumerate(groups):
        bits = [f"{prefix}{bit + j}" for j in range(b)]
        inputs += bits
        for j, a in enumerate(bits):
            gates.append(Gate(f"ib{g}_{j}", "inv", [a], f"{a}_b"))
        for i in range(2 ** b):
            lits = [bits[j] if (i >> j) & 1 else f"{bits[j]}_b" for j in range(b)]
            if g == 0:
                lits = lits + [enable]
            k = len(lits)
            kind = {1: "inv", 2: "nand2", 3: "nand3", 4: "nand4"}[k]
            gates.append(Gate(f"n{g}_{i}", kind, lits, f"P{g}_{i}_b"))
            gates.append(Gate(f"d{g}_{i}", "inv4", [f"P{g}_{i}_b"], f"P{g}_{i}"))
        bit += b
    outputs = [f"P{g}_{i}" for g, b in enumerate(groups) for i in range(2 ** b)]
    return gates, inputs, outputs


def _drive(gates, name, src, out, strong):
    """Output driver for a heavily loaded line: one inv4, or for long lines a
    tapered inv -> inv4 -> inv16 chain (three inversions, logical effort)."""
    if not strong:
        gates.append(Gate(name, "inv4", [src], out))
        return
    gates += [Gate(name + "a", "inv", [src], out + "_c1"),
              Gate(name + "b", "inv4", [out + "_c1"], out + "_c2"),
              Gate(name + "c", "inv16", [out + "_c2"], out)]


def predecode_group(g, b, first_bit, gated, prefix="A", enable="EN", strong=False):
    """One predecode group as its own small block: b address bits ->
    2^b one-hot lines P<g>_<i>, optionally gated by the clock."""
    gates, inputs = [], ([enable] if gated else [])
    bits = [f"{prefix}{first_bit + j}" for j in range(b)]
    inputs += bits
    for j, a in enumerate(bits):
        gates.append(Gate(f"ib{g}_{j}", "inv", [a], f"{a}_b"))
    for i in range(2 ** b):
        lits = [bits[j] if (i >> j) & 1 else f"{bits[j]}_b" for j in range(b)]
        if gated and b + 1 <= 3:
            lits = lits + [enable]
            gated_here = False
        else:
            gated_here = gated
        kind = {1: "inv", 2: "nand2", 3: "nand3"}[len(lits)]
        if gated_here:
            # 3 address bits + clock would need a NAND4 (hard to reach its
            # pins); gate in a second stage instead: nand3 -> inv -> nand2(EN)
            gates.append(Gate(f"n{g}_{i}", kind, lits, f"Q{g}_{i}_b"))
            gates.append(Gate(f"q{g}_{i}", "inv", [f"Q{g}_{i}_b"], f"Q{g}_{i}"))
            gates.append(Gate(f"e{g}_{i}", "nand2", [f"Q{g}_{i}", enable], f"P{g}_{i}_b"))
        else:
            gates.append(Gate(f"n{g}_{i}", kind, lits, f"P{g}_{i}_b"))
        _drive(gates, f"d{g}_{i}", f"P{g}_{i}_b", f"P{g}_{i}", strong)
    return gates, inputs, [f"P{g}_{i}" for i in range(2 ** b)]


def column_decoder(nbits=2, prefix="C", selb=False):
    """Static one-hot column select SEL0..SEL(2^n - 1).
    selb=True also drives the complements SELB for a transmission-gate mux."""
    gates, inputs = [], [f"{prefix}{j}" for j in range(nbits)]
    for j in range(nbits):
        gates.append(Gate(f"cb{j}", "inv", [f"{prefix}{j}"], f"{prefix}{j}_b"))
    for i in range(2 ** nbits):
        lits = [f"{prefix}{j}" if (i >> j) & 1 else f"{prefix}{j}_b" for j in range(nbits)]
        kind = {1: "inv", 2: "nand2", 3: "nand3"}[len(lits)]
        gates.append(Gate(f"cs{i}", kind, lits, f"SEL{i}_b"))
        gates.append(Gate(f"cd{i}", "inv4", [f"SEL{i}_b"], f"SEL{i}"))
        if selb:
            gates.append(Gate(f"cdb{i}", "inv4", [f"SEL{i}"], f"SELB{i}"))
    outs = [f"SEL{i}" for i in range(2 ** nbits)]
    return gates, inputs, outs + ([f"SELB{i}" for i in range(2 ** nbits)] if selb else [])


def control(delay_stages=6, strong=False):
    """Clocking: CLK low = precharge, CLK high = access.

      PCHGB = CLK (buffered)        precharge PMOS on while CLK is low
      EN    = CLK (buffered)        gates the predecoder -> word line
      SAE   = CLK delayed AND !WE   sense after the bit lines split
      WEN   = CLK AND WE            write drivers on during the access
    The delay chain stands in for a replica bit line; its length is
    tuned in simulation (episode 15)."""
    # strong drivers: PCHGB and EN reach every column / the predecoders across
    # the whole bank, and post-layout wiring made inv4 drivers far too slow
    def big(name, src, out):
        # one inv16, or for wide banks (32 column groups) inv4 -> inv16 -> inv64
        if not strong:
            return [Gate(name, "inv16", [src], out)]
        return [Gate(name + "a", "inv4", [src], out + "_c1"), Gate(name + "b", "inv16", [out + "_c1"], out + "_c2"),
                Gate(name + "c", "inv64", [out + "_c2"], out)]
    g = [Gate("pb0", "inv4", ["CLK"], "clkb")] + big("pb1", "clkb", "PCHGB") + \
        [Gate("en1", "inv16", ["clkb"], "EN"), Gate("web", "inv", ["WE"], "web")]
    prev = "clkb"
    for i in range(delay_stages):
        out = f"dl{i}"
        g.append(Gate(f"dly{i}", "dinv", [prev], out))
        prev = out
    # clkb through an even number of inverters is still inverted: flip it
    if delay_stages % 2 == 0:
        g.append(Gate("dlyx", "inv", [prev], "clkd"))   # back to CLK polarity
        prev = "clkd"
    g += [Gate("sa0", "nand2", [prev, "web"], "saeb")] + big("sa1", "saeb", "SAE") + \
         [Gate("we0", "nand2", ["CLK", "WE"], "wenb")] + big("we1", "wenb", "WEN")
    return g, ["CLK", "WE"], ["PCHGB", "EN", "SAE", "WEN"]


# ---------------------------------------------------------------- Yosys link
FUNCS = {"inv": "!A", "inv4": "!A", "inv16": "!A", "inv64": "!A", "nand2": "!(A&B)", "nand3": "!(A&B&C)",
         "nand4": "!(A&B&C&D)", "nor2": "!(A|B)"}


def liberty(kinds=("inv", "nand2", "nand3", "nor2"), name="nv_cells"):
    """A minimal Liberty file describing our generated cells (function and
    area from the real layouts) so Yosys/ABC can map logic onto them.
    No timing tables: ABC then optimises for area and gate count."""
    out = [f"library({name}) {{", "  delay_model : table_lookup;", "  time_unit : \"1ns\";",
           "  voltage_unit : \"1V\";", "  capacitive_load_unit (1,pf);", "  nom_voltage : 1.8;"]
    for k in kinds:
        cell, _ = lib_cell(k)
        area = round(cell.W * ROW_H, 3)
        out.append(f"  cell({k}) {{")
        out.append(f"    area : {area};")
        for p in TYPES[k][1]:
            out += [f"    pin({p}) {{", "      direction : input;", "      capacitance : 0.002;", "    }"]
        out += [f"    pin(Y) {{", "      direction : output;", f"      function : \"{FUNCS[k]}\";", "    }", "  }"]
    out.append("}")
    return "\n".join(out) + "\n"


def from_yosys_json(path, top):
    """Read a Yosys JSON netlist (mapped onto our cells) into Gate objects."""
    import json
    d = json.load(open(path))["modules"][top]
    bit = {}
    for n, info in d["netnames"].items():
        for i, b in enumerate(info["bits"]):
            if isinstance(b, int):
                nm = n if len(info["bits"]) == 1 else f"{n}{i}"
                if b not in bit or info.get("hide_name", 0) == 0:
                    bit[b] = nm.replace("$", "_").replace("\\", "").replace(".", "_")
    ports = d["ports"]
    for n, info in ports.items():
        for i, b in enumerate(info["bits"]):
            bit[b] = n if len(info["bits"]) == 1 else f"{n}{i}"
    gates = []
    for k, (cname, c) in enumerate(d["cells"].items()):
        t = c["type"]
        ins = [bit[c["connections"][p][0]] for p in TYPES[t][1]]
        out = bit[c["connections"]["Y"][0]]
        gates.append(Gate(f"y{k}", t, ins, out))
    inputs = [(n if len(i["bits"]) == 1 else f"{n}{j}") for n, i in ports.items() if i["direction"] == "input"
              for j in range(len(i["bits"]))]
    outputs = [(n if len(i["bits"]) == 1 else f"{n}{j}") for n, i in ports.items() if i["direction"] == "output"
               for j in range(len(i["bits"]))]
    return gates, inputs, outputs
