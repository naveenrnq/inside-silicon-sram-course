"""Transistor netlists of every SRAM building block (the "schematics").

Each function returns SPICE text of one subcircuit. Sizes are in um and
are the knobs the episodes turn (logical effort, ratios, folding).
NMOS bodies go to GND and PMOS bodies to VDD (the cells carry taps).
"""
NF = "sky130_fd_pr__nfet_01v8"
PF = "sky130_fd_pr__pfet_01v8"


def _n(name, d, g, s, w, l=0.15):
    return f"X{name} {d} {g} {s} GND {NF} w={w:g} l={l:g}"


def _p(name, d, g, s, w, l=0.15):
    return f"X{name} {d} {g} {s} VDD {PF} w={w:g} l={l:g}"


def _sub(name, pins, lines):
    return f".subckt {name} {' '.join(pins)}\n" + "\n".join(lines) + f"\n.ends {name}\n"


def inv(name="inv", wn=0.52, wp=0.84, l=0.15):
    return _sub(name, ["A", "Y", "VDD", "GND"],
                [_n("N", "Y", "A", "GND", wn, l), _p("P", "Y", "A", "VDD", wp, l)])


def nand(k=2, name=None, wn=0.52, wp=0.42):
    """k-input NAND: series NMOS stack, parallel PMOS."""
    name = name or f"nand{k}"
    ins = "ABCD"[:k]
    lines, prev = [], "Y"
    for i, a in enumerate(ins):
        nxt = "GND" if i == k - 1 else f"n{i}"
        lines.append(_n(f"N{i}", prev, a, nxt, wn))
        prev = nxt
    for i, a in enumerate(ins):
        lines.append(_p(f"P{i}", "Y", a, "VDD", wp))
    return _sub(name, list(ins) + ["Y", "VDD", "GND"], lines)


def nor(k=2, name=None, wn=0.42, wp=0.84):
    name = name or f"nor{k}"
    ins = "ABCD"[:k]
    lines, prev = [], "Y"
    for i, a in enumerate(ins):
        lines.append(_n(f"N{i}", "Y", a, "GND", wn))
    for i, a in enumerate(ins):
        nxt = "VDD" if i == k - 1 else f"p{i}"
        lines.append(_p(f"P{i}", prev, a, nxt, wp))
        prev = nxt
    return _sub(name, list(ins) + ["Y", "VDD", "GND"], lines)


def decoder_row(k=2, name=None, wn_drv=1.04, wp_drv=2.52):
    """Row decoder slice: k-input NAND then a sized inverter driving WL."""
    name = name or f"dec_row{k}"
    ins = "ABCD"[:k]
    lines, prev = [], "nb"
    for i, a in enumerate(ins):
        nxt = "GND" if i == k - 1 else f"n{i}"
        lines.append(_n(f"N{i}", prev, a, nxt, 0.52))
        prev = nxt
    for i, a in enumerate(ins):
        lines.append(_p(f"P{i}", "nb", a, "VDD", 0.42))
    lines += [_n("ND", "WL", "nb", "GND", wn_drv), _p("PD", "WL", "nb", "VDD", wp_drv)]
    return _sub(name, list(ins) + ["WL", "VDD", "GND"], lines)


def precharge(name="precharge", w=0.64):
    """Pull BL and BR to VDD and equalise them while PCHGB is low."""
    return _sub(name, ["BL", "BR", "PCHGB", "VDD"],
                [_p("P1", "BL", "PCHGB", "VDD", w), _p("P2", "BR", "PCHGB", "VDD", w),
                 _p("PE", "BL", "PCHGB", "BR", w)])


def colmux(name="colmux", w=0.52):
    """One column of the column multiplexer: BL/BR to the shared DL/DR."""
    return _sub(name, ["BL", "BR", "SEL", "DL", "DR", "GND"],
                [_n("N1", "BL", "SEL", "DL", w), _n("N2", "BR", "SEL", "DR", w)])


def colmux_p(name="colmux_p", w=0.84):
    """PMOS half of the transmission-gate column mux for banks of 64 rows or more (episode 21).

    An NMOS pass device cannot pass a bit line that has dropped only a
    few hundred millivolts below VDD: with its gate at VDD it stays off
    until the bit line falls below VDD - Vt. This PMOS row (gate SELB)
    sits next to the NMOS mux row and passes the small read swing; the
    NMOS row still passes the write driver's 0.
    """
    return _sub(name, ["BL", "BR", "SELB", "DL", "DR", "VDD"],
                [_p("P1", "BL", "SELB", "DL", w), _p("P2", "BR", "SELB", "DR", w)])


def sense_amp(name="sense_amp", dummy=True):
    """Latch-type sense amplifier with PMOS isolation and output buffer.

    dummy=True adds a load inverter on sl that mirrors the output inverter on sr.

    While SAE is low the latch nodes follow the data lines through the
    isolation PMOS. When SAE rises the tail switch turns on, the latch
    regenerates the small difference to full swing, and the isolation
    devices cut the heavy data lines off.
    """
    return _sub(name, ["DL", "DR", "SAE", "DOUT", "VDD", "GND"], [
        _p("PL", "sl", "sr", "VDD", 0.84), _p("PR", "sr", "sl", "VDD", 0.84),
        _n("NL", "sl", "sr", "tail", 1.0), _n("NR", "sr", "sl", "tail", 1.0),
        _n("NT", "tail", "SAE", "GND", 2.0),
        _p("IL", "DL", "SAE", "sl", 0.84), _p("IR", "DR", "SAE", "sr", 0.84),
        _n("NO", "DOUT", "sr", "GND", 0.52), _p("PO", "DOUT", "sr", "VDD", 0.84)]
        # a dummy inverter on sl gives both latch nodes the same load; without it
        # the output inverter's gate capacitance on sr alone skews every decision
        + ([_n("NB", "doutb", "sl", "GND", 0.52), _p("PB", "doutb", "sl", "VDD", 0.84)] if dummy else []))


def write_driver(name="write_driver", w=0.64):
    """Pulls DL or DR to ground while WEN is high, depending on DIN.
    w: width of the four stack transistors (tall columns need more, episode 13)."""
    return _sub(name, ["DIN", "WEN", "DL", "DR", "VDD", "GND"], [
        _n("NI", "dinb", "DIN", "GND", 0.52), _p("PI", "dinb", "DIN", "VDD", 0.84),
        _n("WL1", "DL", "WEN", "a", w), _n("WL2", "a", "dinb", "GND", w),
        _n("WR1", "DR", "WEN", "b", w), _n("WR2", "b", "DIN", "GND", w)])


def tbuf(name="tbuf", wn=0.52, wp=0.84):
    """Tristate inverter for the shared data bus: Y = !A while EN = 1 (ENB = 0),
    floating otherwise. Series stacks: VDD - P(ENB) - P(A) - Y - N(A) - N(EN) - GND."""
    return _sub(name, ["A", "EN", "ENB", "Y", "VDD", "GND"], [
        _p("PE", "pm", "ENB", "VDD", wp), _p("PA", "Y", "A", "pm", wp),
        _n("NA", "Y", "A", "nm", wn), _n("NE", "nm", "EN", "GND", wn)])


def winv(name="winv", w=0.42, l=1.0):
    """Weak (long channel) inverter: the feedback half of a bus keeper."""
    return _sub(name, ["A", "Y", "VDD", "GND"],
                [_n("N", "Y", "A", "GND", w, l), _p("P", "Y", "A", "VDD", w, l)])


def keeper(name="keeper", w=0.42, l=1.0):
    """Bus holder: two weak inverters in a loop keep a floating bus at its last value."""
    return _sub(name, ["BUS", "VDD", "GND"], [
        _n("N1", "kb", "BUS", "GND", w, l), _p("P1", "kb", "BUS", "VDD", w, l),
        _n("N2", "BUS", "kb", "GND", w, l), _p("P2", "BUS", "kb", "VDD", w, l)])
