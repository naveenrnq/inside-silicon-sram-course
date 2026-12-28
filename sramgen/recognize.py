"""Recognise circuit structures in a transistor netlist.

A layout engineer looks at a schematic and sees "two inverters,
cross coupled, with two pass gates": a bitcell. This module does the
same from the netlist graph, so the generator can pick a placement
style for each block:

  inverter       nfet + pfet, same gate, same drain, sources on rails
  cross_coupled  two inverters, each one's output drives the other's input
  pass_gate      nfet between a storage node and a port, gate on a control
  series_stack   chain of same-type devices (NAND pull down, NOR pull up)
  equalizer      pfet joining two complementary lines (BL / BLB)

classify() names the whole cell: bitcell, sense_amp, precharge,
inverter, nand<N>, nor<N>, write_driver, column_mux or unknown.
"""
from collections import Counter

from .netlist import Circuit

RAILS_P = {"VDD", "VPWR", "vdd", "vpwr"}
RAILS_N = {"GND", "VSS", "VGND", "gnd", "vss", "vgnd", "0"}


def _rail(net, kind):
    return net in (RAILS_N if kind == "nfet" else RAILS_P)


def _src_drain(dev, rails):
    """Return (rail side, other side) of a device, or None if neither is a rail."""
    if dev.s in rails:
        return dev.s, dev.d
    if dev.d in rails:
        return dev.d, dev.s
    return None


def inverters(c: Circuit):
    """List of dicts {n, p, inp, out} for every static CMOS inverter."""
    out = []
    ns = [d for d in c.devices if d.kind == "nfet"]
    ps = [d for d in c.devices if d.kind == "pfet"]
    for n in ns:
        sd_n = _src_drain(n, RAILS_N)
        if not sd_n:
            continue
        for p in ps:
            sd_p = _src_drain(p, RAILS_P)
            if sd_p and p.g == n.g and sd_p[1] == sd_n[1] and n.g != sd_n[1]:
                out.append(dict(n=n.name, p=p.name, inp=n.g, out=sd_n[1]))
    return out


def loose_inverters(c: Circuit):
    """nfet + pfet with the same gate and the same drain, sources anywhere
    (a sense amplifier latch has its NMOS sources on a switched tail)."""
    out = []
    for n in (d for d in c.devices if d.kind == "nfet"):
        for p in (d for d in c.devices if d.kind == "pfet"):
            if n.g == p.g:
                for dn in (n.d, n.s):
                    if dn in (p.d, p.s) and dn != n.g and dn not in RAILS_N | RAILS_P:
                        out.append(dict(n=n.name, p=p.name, inp=n.g, out=dn))
    return out


def cross_coupled(c: Circuit, loose=False):
    """Pairs of inverters forming a latch (out of one = in of the other)."""
    invs = loose_inverters(c) if loose else inverters(c)
    pairs = []
    for i, a in enumerate(invs):
        for b in invs[i + 1:]:
            if a["out"] == b["inp"] and b["out"] == a["inp"]:
                pairs.append((a, b))
    return pairs


def pass_gates(c: Circuit, nodes):
    """nfets with one terminal on a storage node and the other elsewhere,
    whose gate is not one of the storage nodes."""
    res = []
    for d in c.devices:
        if d.kind != "nfet" or d.g in nodes:
            continue
        for a, b in ((d.d, d.s), (d.s, d.d)):
            if a in nodes and b not in nodes and b not in RAILS_N:
                res.append(dict(dev=d.name, node=a, line=b, ctrl=d.g))
    return res


def series_stacks(c: Circuit, kind):
    """Longest chains of `kind` devices connected drain-to-source through
    internal nets (nets touching exactly two devices of this chain and
    nothing else). Used to spot NAND (nfet stack) and NOR (pfet stack)."""
    nets = c.nets()
    devs = {d.name: d for d in c.devices if d.kind == kind}
    internal = {n for n, conns in nets.items()
                if all(dn in devs and t in "sd" for dn, t in conns) and len(conns) == 2
                and n not in c.pins}
    adj = {k: set() for k in devs}
    for n in internal:
        a, b = [dn for dn, _ in nets[n]]
        adj[a].add(b); adj[b].add(a)
    seen, chains = set(), []
    for k in devs:
        if k in seen:
            continue
        comp, todo = [], [k]
        while todo:
            x = todo.pop()
            if x in seen:
                continue
            seen.add(x); comp.append(x); todo.extend(adj[x])
        chains.append(sorted(comp))
    return [ch for ch in chains if len(ch) > 1]


def merge_parallel(c: Circuit):
    """Fold parallel fingers back into one device: same type, same gate,
    same pair of source/drain nets and same body. Widths add up.
    Extracted layout reports each finger separately; the schematic does not."""
    groups = {}
    for d in c.devices:
        key = (d.kind, d.g, frozenset((d.d, d.s)), d.b, round(d.l, 4))
        groups.setdefault(key, []).append(d)
    devs = []
    for ds in groups.values():
        d0 = ds[0]
        devs.append(type(d0)(name=d0.name, kind=d0.kind, model=d0.model, d=d0.d, g=d0.g, s=d0.s,
                             b=d0.b, w=round(sum(x.w * x.m for x in ds), 4), l=d0.l,
                             nf=sum(x.nf * x.m for x in ds), m=1))
    return Circuit(c.name, list(c.pins), devs)


def classify(c: Circuit):
    """Name the cell from its structure. Returns (kind, details)."""
    c = merge_parallel(c)
    kinds = Counter(d.kind for d in c.devices)
    cc = cross_coupled(c) or cross_coupled(c, loose=True)
    if cc:
        a, b = cc[0]
        nodes = {a["out"], b["out"]}
        pg = pass_gates(c, nodes)
        ctrls = {p["ctrl"] for p in pg}
        latch_devs = {a["n"], a["p"], b["n"], b["p"]}
        if len(pg) == 2 and len(ctrls) == 1 and len(c.devices) == 6:
            return "bitcell", dict(latch=(a, b), pass_gates=pg, wordline=ctrls.pop(),
                                   bitlines=[p["line"] for p in pg])
        extra = [d for d in c.devices if d.name not in latch_devs]
        tails = [d for d in extra if d.kind == "nfet"
                 and (d.s in RAILS_N or d.d in RAILS_N) and d.g not in nodes]
        if tails:
            return "sense_amp", dict(latch=(a, b), enable=tails[0].g,
                                     others=[d.name for d in extra])
    ps = [d for d in c.devices if d.kind == "pfet"]
    if ps and kinds["nfet"] == 0:
        gates = {d.g for d in ps}
        eq = [d for d in ps if d.s not in RAILS_P and d.d not in RAILS_P]
        if len(gates) == 1 and eq:
            return "precharge", dict(enable=gates.pop(), equalizer=eq[0].name,
                                     lines=[eq[0].d, eq[0].s])
    invs = inverters(c)
    if len(c.devices) == 2 and len(invs) == 1:
        return "inverter", invs[0]
    nst, pst = series_stacks(c, "nfet"), series_stacks(c, "pfet")
    if nst and kinds["pfet"] == kinds["nfet"] == len(nst[0]):
        return f"nand{len(nst[0])}", dict(stack=nst[0])
    if pst and kinds["pfet"] == kinds["nfet"] == len(pst[0]):
        return f"nor{len(pst[0])}", dict(stack=pst[0])
    if nst and invs and kinds["pfet"] == kinds["nfet"] == len(nst[0]) + 1:
        return f"decoder_row{len(nst[0])}", dict(stack=nst[0], driver=invs[-1])
    if kinds["pfet"] == 0 and kinds["nfet"] >= 2:
        gates = Counter(d.g for d in c.devices)
        if all(v == 2 for v in gates.values()):
            return "column_mux", dict(selects=sorted(gates))
    if invs and any(d.kind == "nfet" and d.g not in {i["inp"] for i in invs}
                    for d in c.devices):
        return "write_driver", dict(inverters=invs)
    return "unknown", {}


def describe(c: Circuit):
    """Text for the videos: what the recogniser sees."""
    n_raw = len(c.devices)
    c = merge_parallel(c)
    kind, info = classify(c)
    merged = f", {n_raw} before merging fingers" if n_raw != len(c.devices) else ""
    lines = [f"cell {c.name}: {len(c.devices)} transistors "
             f"({sum(d.kind == 'nfet' for d in c.devices)} NMOS, "
             f"{sum(d.kind == 'pfet' for d in c.devices)} PMOS{merged}) -> {kind}"]
    for inv in inverters(c):
        lines.append(f"  inverter {inv['n']}/{inv['p']}: {inv['inp']} -> {inv['out']}")
    for a, b in cross_coupled(c):
        lines.append(f"  latch: {a['out']} <-> {b['out']}")
    if kind == "bitcell":
        for p in info["pass_gates"]:
            lines.append(f"  pass gate {p['dev']}: {p['node']} <-> {p['line']} (gate {p['ctrl']})")
    elif kind == "sense_amp":
        a, b = info["latch"]
        if not cross_coupled(c):
            lines.append(f"  latch (tail switched): {a['out']} <-> {b['out']}")
        lines.append(f"  enable: {info['enable']} (tail transistor to ground)")
    elif kind == "precharge":
        lines.append(f"  precharge on {info['enable']}, equaliser {info['equalizer']} joins {info['lines'][0]} and {info['lines'][1]}")
    elif kind == "column_mux":
        lines.append(f"  select lines: {', '.join(info['selects'])}")
    for k in ("nfet", "pfet"):
        for st in series_stacks(c, k):
            lines.append(f"  {'NMOS' if k == 'nfet' else 'PMOS'} series stack: {' - '.join(st)}")
    return "\n".join(lines)
