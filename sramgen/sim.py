"""Bitcell characterisation with ngspice: SNM, write margin, read current.

Works on any netlist of the cell, the schematic one or the one Magic
extracts from the layout (with parasitic capacitors). The recogniser
finds the two cross-coupled inverters, and we open the loop by giving
each inverter its own input node. That is the classic butterfly test:

    hold : WL = 0,   BL = BLB = VDD
    read : WL = VDD, BL = BLB = VDD   (the pass gates pull on Q / QB)

SNM = side of the largest square that fits in the smaller lobe.
"""
import math
import os
import re

import numpy as np

from . import netlist as N
from . import recognize as RC
from . import verify as V

VDD = 1.8


def _open_loop(text, cell):
    """Return (subckt text with the latch opened, info).

    Gate terminals of inverter A get node XA, of inverter B node XB.
    Two extra pins XA XB are appended to the subckt.
    """
    c = N.parse(text)[cell]
    kind, info = RC.classify(c)
    assert kind == "bitcell", f"{cell} is not a bitcell ({kind})"
    a, b = info["latch"]
    gate_new = {a["n"]: "XA", a["p"]: "XA", b["n"]: "XB", b["p"]: "XB"}
    out, inside = [], False
    for line in _join(text):
        low = line.lower()
        if low.startswith(".subckt") and line.split()[1] == cell:
            inside = True
            out.append(line + f" XA XB {a['out']} {b['out']}")
            continue
        if inside and low.startswith(".ends"):
            inside = False
        if inside and line.split()[0] in gate_new:
            t = line.split()
            t[2] = gate_new[t[0]]          # X d g s b model ...
            line = " ".join(t)
        out.append(line)
    pins = c.pins + ["XA", "XB", a["out"], b["out"]]
    return "\n".join(out) + "\n", dict(qa=a["out"], qb=b["out"], wl=info["wordline"],
                                       bl=info["bitlines"], pins=pins)


def _join(text):
    lines = []
    for raw in text.splitlines():
        if raw.startswith("+") and lines:
            lines[-1] += " " + raw[1:].strip()
        else:
            lines.append(raw.rstrip())
    return lines


def _inst(pins, cell, mapping, extra=""):
    """Instance line; pins not in mapping connect to a node of the same name."""
    return f"X1 {' '.join(mapping.get(p, p) for p in pins)} {extra} {cell}"


def butterfly(text, cell, mode="read", corner="tt", temp=27, workdir="out/sim", tag=""):
    """Run the open-loop DC sweep. Returns dict(v, qa, qb, snm, lobes)."""
    sub, info = _open_loop(text, cell)
    wl = VDD if mode == "read" else 0.0
    m = {"VDD": "vdd", "GND": "0", "VPB": "vdd", "VSUBS": "0", info["wl"]: "wl",
         info["bl"][0]: "vdd", info["bl"][1]: "vdd", info["qa"]: "qa", info["qb"]: "qb"}
    pins = info["pins"]
    name = f"bfly_{mode}_{corner}_{temp}{tag}"
    deck = f"""* butterfly {mode}
.lib {{LIB}} {corner}
{sub}
.temp {temp}
VDD vdd 0 {VDD}
VWL wl 0 {wl}
VX xs 0 0
EA XA 0 xs 0 1
EB XB 0 xs 0 1
{_inst(pins, cell, m)}
.control
dc VX 0 {VDD} 0.005
wrdata {os.path.abspath(workdir)}/{name}.txt v(qa) v(qb)
.endc
.end
"""
    V.ngspice(deck, workdir, name)
    d = np.loadtxt(os.path.join(workdir, name + ".txt"))
    v, qa, qb = d[:, 0], d[:, 1], d[:, 3]
    snm, lobes = snm_from(v, qa, qb)
    return dict(v=v, qa=qa, qb=qb, snm=snm, lobes=lobes, mode=mode,
                corner=corner, temp=temp)


def _probe(node):
    """ngspice path of an internal node of instance X1."""
    return "x1." + node.lower().replace("#", "#")


def snm_from(v, fa, fb):
    """Largest square between y = fa(x) and x = fb(y) (Seevinck)."""
    s2 = math.sqrt(2)
    ua, va = (v - fa) / s2, (v + fa) / s2          # curve A: (x=v, y=fa)
    ub, vb = (fb - v) / s2, (fb + v) / s2          # curve B: (x=fb, y=v)
    ob = np.argsort(ub)
    ub, vb = ub[ob], vb[ob]
    u = np.linspace(max(ua.min(), ub.min()), min(ua.max(), ub.max()), 2000)
    d = np.interp(u, ua, va) - np.interp(u, ub, vb)
    lobes = (float(d.max()) / s2, float(-d.min()) / s2)
    return min(lobes), lobes


def write_margin(text, cell, corner="tt", temp=27, workdir="out/sim", tag=""):
    """Slowly pull BL down with WL high and Q = 1; the BL voltage at
    which Q falls through VDD/2 is the write margin (bigger = easier)."""
    sub, info = _open_loop(text, cell)
    # closed loop this time: tie XA/XB back to the real nodes
    m = {"VDD": "vdd", "GND": "0", "VPB": "vdd", "VSUBS": "0", info["wl"]: "vdd",
         info["bl"][0]: "bl", info["bl"][1]: "vdd", "XA": "qb", "XB": "qa",
         info["qa"]: "qa", info["qb"]: "qb"}
    pins = info["pins"]
    name = f"wm_{corner}_{temp}{tag}"
    qa, qb = info["qa"], info["qb"]
    deck = f"""* write margin
.lib {{LIB}} {corner}
{sub}
.temp {temp}
VDD vdd 0 {VDD}
VBL bl 0 PWL(0 {VDD} 20n {VDD} 1020n 0)
{_inst(pins, cell, m)}
.ic v(qa)={VDD} v(qb)=0
.control
tran 1n 1020n uic
meas tran nv_t when v(qa)={VDD / 2} fall=1
let nv_wm = {VDD} - (nv_t - 20n) / 1000n * {VDD}
echo NV wm $&nv_wm
.endc
.end
"""
    out = V.ngspice(deck, workdir, name)
    return V.parse_nv(out).get("wm")


def read_current(text, cell, corner="tt", temp=27, workdir="out/sim", tag=""):
    """Cell read current: Q = 0, WL = VDD, BL held at VDD."""
    sub, info = _open_loop(text, cell)
    m = {"VDD": "vdd", "GND": "0", "VPB": "vdd", "VSUBS": "0", info["wl"]: "vdd",
         info["bl"][0]: "bl", info["bl"][1]: "blb", "XA": "qb", "XB": "qa",
         info["qa"]: "qa", info["qb"]: "qb"}
    pins = info["pins"]
    qa, qb = info["qa"], info["qb"]
    name = f"iread_{corner}_{temp}{tag}"
    deck = f"""* read current
.lib {{LIB}} {corner}
{sub}
.temp {temp}
VDD vdd 0 {VDD}
VBL bl 0 {VDD}
VBLB blb 0 {VDD}
{_inst(pins, cell, m)}
.ic v(qa)=0 v(qb)={VDD}
.control
tran 0.1n 20n uic
meas tran nv_i find i(VBL) at=19n
echo NV iread $&nv_i
.endc
.end
"""
    out = V.ngspice(deck, workdir, name)
    i = V.parse_nv(out).get("iread")
    return -i if isinstance(i, float) else i
