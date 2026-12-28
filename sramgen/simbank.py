"""Transistor-level read/write test of a bank in ngspice.

The same testbench runs on the schematic netlist (pre-layout) and on
the netlist Magic extracts from the GDS (post-layout, with parasitic
capacitance). Each CLK cycle: low half = precharge, high half = access.

A test is a list of operations ("W", addr, data) / ("R", addr, expect).
Address bits: low two select the column (C0, C1), the rest the row.
"""
import os
import re

from . import verify as V

VDD = 1.8


def pwl_bits(values, period, t_edge=0.1e-9, t_in=0.0):
    """PWL text for a digital input that changes t_in after each cycle start
    (the clock's falling edge): t_in is the hold time the inputs are given."""
    pts, t = [], 0.0
    prev = values[0]
    pts.append(f"0 {VDD * prev}")
    for k, v in enumerate(values):
        tk = k * period + (t_in if k else 0.0)
        if v != prev:
            pts.append(f"{tk:.4e} {VDD * prev}")
            pts.append(f"{tk + t_edge:.4e} {VDD * v}")
            prev = v
    return "PWL(" + " ".join(pts) + ")"


def testbench(netlist_path, top, ports, rows, bits, ops, period=10e-9, corner="tt",
              temp=27, cload=10e-15, t_in=0.0, extra=None, wrfile=None):
    nrow = (rows - 1).bit_length()
    n = len(ops)
    def addr_bits(a):
        col, row = a & 3, a >> 2
        return {**{f"C{j}": (col >> j) & 1 for j in range(2)},
                **{f"A{j}": (row >> j) & 1 for j in range(nrow)}}
    seq = {p: [] for p in ports}
    for op, a, d in ops:
        ab = addr_bits(a)
        for p in ports:
            if p in ab:
                seq[p].append(ab[p])
            elif p == "WE":
                seq[p].append(1 if op == "W" else 0)
            elif p.startswith("DIN"):
                seq[p].append((d >> int(p[3:])) & 1 if op == "W" else 0)
    # nominal corner from the fast library (same models, one copy of the bins);
    # the node name GND is ground itself in ngspice, so no source is needed for it
    from . import fastlib
    lib = fastlib.build(corner)
    lines = [f"* bank test {top}", f".include {lib}", f".include {os.path.abspath(netlist_path)}",
             f".temp {temp}", f"VDD VDD 0 {VDD}"]
    half = period / 2
    lines.append(f"VCLK CLK 0 PULSE(0 {VDD} {half:.4e} 50p 50p {half - 50e-12:.4e} {period:.4e})")
    for p, vals in seq.items():
        if vals:
            lines.append(f"V{p} {p} 0 {pwl_bits(vals, period, t_in=t_in)}")
    for b in range(bits):
        lines.append(f"CL{b} DOUT{b} 0 {cload}")
    lines.append(f"XBANK {' '.join(ports)} {top}")
    # control block: run, then measure each output at the end of the access
    # phase (now that the fast library keeps memory small, this is cheap)
    meas = []
    for k, (op, a, d) in enumerate(ops):
        if op != "R":
            continue
        t = k * period + period - 0.3e-9          # end of the CLK-high access phase
        for b in range(bits):
            meas.append(f"meas tran r{k}_b{b} find v(DOUT{b}) at={t:.4e}")
    # access time: CLK rise to DOUT rising through VDD/2, for each bit that reads 1
    tmeas = []
    for k, (op, a, d) in enumerate(ops):
        if op != "R":
            continue
        t0 = k * period + period / 2 - 0.2e-9
        for b in range(bits):
            if (d >> b) & 1:
                tmeas.append(f"ta{k}_b{b}")
                meas.append(f"meas tran ta{k}_b{b} trig v(CLK) val=0.9 rise=1 td={t0:.4e} "
                            f"targ v(DOUT{b}) val=0.9 rise=1 td={t0:.4e}")
    # supply energy per cycle: average current over each cycle
    for k in range(n):
        meas.append(f"meas tran iavg{k} avg i(VDD) from={k * period:.4e} to={(k + 1) * period:.4e}")
        tmeas.append(f"iavg{k}")
    save = " ".join(f"v(DOUT{b})" for b in range(bits)) + " i(VDD)"
    lines.append(".options rshunt=1e12")
    ex = " ".join(extra or [])
    lines += [".control", f"save v(CLK) {save} {ex}", f"tran 20p {n * period:.4e} 0 50p"] + meas
    if wrfile:
        lines.append(f"wrdata {wrfile} v(CLK) {ex}")
    for k, (op, a, d) in enumerate(ops):
        if op == "R":
            for b in range(bits):
                lines.append(f"echo NV r{k}_b{b} $&r{k}_b{b}")
    for m in tmeas:
        lines.append(f"echo NV {m} $&{m}")
    lines += [".endc", ".end"]
    return "\n".join(lines) + "\n"


def run(netlist_path, top, ports, rows, bits, ops, workdir, name, **kw):
    deck = testbench(netlist_path, top, ports, rows, bits, ops, **kw)
    out = V.ngspice(deck, workdir, name)
    vals = V.parse_nv(out)
    results = []
    for k, (op, a, d) in enumerate(ops):
        if op != "R":
            continue
        got = 0
        for b in range(bits):
            v = vals.get(f"r{k}_b{b}")
            if not isinstance(v, float):
                got = None; break
            got |= (1 if v > VDD / 2 else 0) << b
        ta = [vals.get(f"ta{k}_b{b}") for b in range(bits) if (d >> b) & 1]
        ta = [x for x in ta if isinstance(x, float)]
        results.append(dict(cycle=k, addr=a, expect=d, got=got, ok=(got == d),
                            t_access_ps=round(max(ta) * 1e12, 1) if ta else None))
    per = kw.get("period", 10e-9)
    energy = [round(-vals[f"iavg{k}"] * VDD * per * 1e12, 3) if isinstance(vals.get(f"iavg{k}"), float) else None
              for k in range(len(ops))]
    for k, e in enumerate(energy):
        if k < len(results) + len(ops):
            pass
    run.energy_pj = [dict(cycle=k, op=ops[k][0], energy_pj=e) for k, e in enumerate(energy)]
    return results, out
