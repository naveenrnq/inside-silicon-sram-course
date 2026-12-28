"""Switch-level logic evaluation of a hierarchical SPICE netlist (static CMOS).
Each leaf subcircuit (transistors only) is evaluated by finding, for every node,
which rail it is connected to through transistors that are on. Results are
memoised by (cell, input values), so a decoder with 512 identical rows costs
little. Cells with state (bitcells, latches) simply give None on their nodes.

Used with the schematic netlist: LVS has shown that the layout has exactly the
same netlist, so the logic that this proves holds for the layout too."""
from functools import lru_cache

RAIL1 = {"VDD", "VPWR", "vdd"}
RAIL0 = {"GND", "VSS", "VGND", "gnd", "0"}


def parse(text):
    S, cur, lines = {}, None, []
    for l in text.splitlines():
        if l.startswith("+") and lines:
            lines[-1] += " " + l[1:]
        else:
            lines.append(l)
    for l in lines:
        t = l.split()
        if not t:
            continue
        if t[0].lower() == ".subckt":
            cur = t[1]; S[cur] = dict(pins=t[2:], items=[])
        elif t[0].lower() == ".ends":
            cur = None
        elif cur and t[0][0] in "Xx":
            pos = [x for x in t[1:] if "=" not in x]
            S[cur]["items"].append((t[0], pos[:-1], pos[-1]))
    for c in S.values():
        c["leaf"] = all(m not in S for _, _, m in c["items"])
    return S


class Sim:
    def __init__(self, S, skip=()):
        self.S, self.skip = S, set(skip)
        self.memo = {}

    def leaf(self, cell, known):
        S = self.S[cell]
        val = {n: v for n, v in known.items() if v is not None}
        for n in list(val) + [n for d in S["items"] for n in d[1][:3]]:
            if n in RAIL1: val[n] = 1
            if n in RAIL0: val[n] = 0
        fets = [(nodes[0], nodes[1], nodes[2], "p" if "pfet" in m else "n") for _, nodes, m in S["items"]]
        fixed = set(val)
        for _ in range(12):                      # enough for a few stages in one cell
            adj = {}
            for d, g, s, k in fets:
                gv = val.get(g)
                if gv is None or (k == "n" and gv == 0) or (k == "p" and gv == 1):
                    continue
                adj.setdefault(d, []).append(s); adj.setdefault(s, []).append(d)
            new = dict((n, val[n]) for n in fixed)
            seen = set()
            for start in adj:
                if start in seen:
                    continue
                comp, stack = [], [start]
                seen.add(start)
                while stack:
                    u = stack.pop(); comp.append(u)
                    for w in adj.get(u, ()):
                        if w not in seen:
                            seen.add(w); stack.append(w)
                srcs = {val[n] for n in comp if n in fixed}
                if len(srcs) == 1:
                    v = srcs.pop()
                    for n in comp:
                        if n not in fixed:
                            new[n] = v
            if new == val:
                break
            val = new
        return val

    def cell(self, cell, known):
        key = (cell, tuple(sorted((k, v) for k, v in known.items() if v is not None)))
        if key in self.memo:
            return self.memo[key]
        S = self.S[cell]
        if S["leaf"]:
            res = (self.leaf(cell, known), {})
        else:
            val = {n: v for n, v in known.items() if v is not None}
            kids = {}
            for _ in range(len(S["items"]) + 2):
                changed = False
                for name, nets, model in S["items"]:
                    if model in self.skip or model not in self.S:
                        continue
                    pins = self.S[model]["pins"]
                    sub_in = {p: val.get(n) for p, n in zip(pins, nets)}
                    for p, n in zip(pins, nets):
                        if n in RAIL1: sub_in[p] = 1
                        if n in RAIL0: sub_in[p] = 0
                    sv, sk = self.cell(model, sub_in)
                    kids[name] = (sv, sk)
                    for p, n in zip(pins, nets):
                        if n not in val and sv.get(p) is not None:
                            val[n] = sv[p]; changed = True
                if not changed:
                    break
            res = (val, kids)
        self.memo[key] = res
        return res
