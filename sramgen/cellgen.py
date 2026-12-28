"""Automatic transistor-level cell generator (netlist in, layout out).

This is the "layout engineer" of the course. Given a small transistor
netlist (an inverter, a NAND, a sense amplifier...) it:

  1. folds wide transistors into fingers that fit the row height,
  2. pairs NMOS and PMOS fingers that share a gate into one column
     (one poly line feeds both, as in every CMOS gate),
  3. orders the columns and flips each finger so neighbours share a
     source/drain (diffusion sharing; an Euler-path search),
  4. draws diffusion, poly, contacts, implants, well, rails and taps,
  5. routes every net with a maze router on li1, met1 and met2,
  6. labels the ports, so Magic + netgen can prove layout == netlist.

Cell template (y up), the same style as standard cells:

    VDD rail (met1, on the top edge, shared with the mirrored neighbour)
    P row  (PMOS fingers, in the nwell)
    gate contact rows G2 / G1 (staggered: two pads 0.43 apart would
                               violate poly spacing)
    N row  (NMOS fingers)
    GND rail (met1, on the bottom edge)

Every x position sits on a 0.215 um grid: half of the contacted gate
pitch (gate 0.15 + 2 x 0.055 + contact 0.17 = 0.43).
"""
import heapq
import itertools
import math
from dataclasses import dataclass, field

import gdstk

from . import rules as R
from .rules import snap
from .geom import Drawing
from . import netlist as N

GX = 0.215                      # placement / routing grid
GY = 0.215
H_LICON = R.LICON / 2
LI_PAD = R.LICON + 2 * R.LI_ENC_LICON_1D   # 0.33
RAIL_H = 0.24                   # met1 rail height (half in this cell)
RAIL_H2 = 0.32                  # met2 rail: via1 needs 0.085 enclosure
PAD = {"li1": (0.17, 0.33), "met1": (0.32, 0.32), "met2": (0.32, 0.32), "met3": (0.34, 0.34)}
PAD_VIA2 = {"met2": (0.37, 0.37), "met3": (0.34, 0.34)}   # via2 needs more met2
WIRE = {"li1": 0.17, "met1": 0.14, "met2": 0.14, "met3": 0.30,
        "mcon": 0.17, "via": 0.15, "via2": 0.20}
SPACE = {"li1": R.LI_S, "met1": R.M1_S, "met2": R.M2_S, "met3": R.M3_S,
         "mcon": R.MCON_S, "via": R.VIA_S, "via2": R.VIA2_S}
TRACKED = ("li1", "met1", "met2", "met3", "mcon", "via", "via2")
CUT = {("li1", "met1"): ("mcon", R.MCON), ("met1", "met2"): ("via", R.VIA),
       ("met2", "met3"): ("via2", R.VIA2)}
LAYERS = ["li1", "met1", "met2", "met3"]


def gup(v, g=GX):
    return snap(math.ceil(round(v / g, 6)) * g)


@dataclass
class Fin:
    """One finger: device, gate net, left net, right net, width, length."""
    dev: str
    gate: str
    left: str
    right: str
    w: float
    l: float

    def flipped(self):
        return Fin(self.dev, self.gate, self.right, self.left, self.w, self.l)


@dataclass
class Style:
    height: float = 3.225
    wn_max: float = 0.52
    wp_max: float = 0.84
    gnd: str = "GND"
    vdd: str = "VDD"
    taps: bool = True
    min_width: float = 0.0
    rail_layer: str = "met1"
    width: float = None     # force the cell width (pitch-matched cells)
    x0: float = None        # first contact centre (default by taps)
    mirror: list = None     # net pairs routed as mirror images, e.g. [("sl", "sr")]
    route_first: list = None  # with mirror: nets routed before the mirrored pairs
    seed: int = 0           # >0 shuffles the first routing order (a different, equally valid try)
    plan: list = None       # explicit column plan [(nmos dev or None, pmos dev or None), ...]
                            # a device named k times gets k fingers; used for symmetric /
                            # common centroid cells (sense amplifier)


# ---------------------------------------------------------------- placement
def fold(devs, wmax):
    """Split each device into nf fingers of width <= wmax (folding)."""
    out = []
    for d in devs:
        nf = max(1, math.ceil(round(d.w / wmax, 6)))
        wf = snap(d.w / nf)
        for k in range(nf):
            l, r = (d.s, d.d) if k % 2 == 0 else (d.d, d.s)
            out.append(Fin(d.name, d.g, l, r, wf, d.l))
    return out


def pair_columns(nf, pf):
    """Columns of (nmos finger or None, pmos finger or None), same gate."""
    cols, pleft = [], list(pf)
    for n in nf:
        m = next((p for p in pleft if p.gate == n.gate), None)
        if m:
            pleft.remove(m)
        cols.append((n, m))
    cols += [(None, p) for p in pleft]
    return cols


def _row_cost(fins):
    """Minimum diffusion breaks for an ordered row; returns (cost, oriented)."""
    # dynamic programming over finger orientation
    best = {None: (0, [])}
    for f in fins:
        nb = {}
        for prev_right, (c, seq) in best.items():
            if f is None:
                key = None
                cand = (c + (1 if prev_right is not None else 0), seq + [None])
                if key not in nb or cand[0] < nb[key][0]:
                    nb[key] = cand
                continue
            for g in (f, f.flipped()):
                brk = 0 if (prev_right is not None and g.left == prev_right[0]
                            and abs(g.w - prev_right[1]) < 1e-6) else 1
                if prev_right is None and seq and seq[-1] is None:
                    brk = 1
                if not seq:
                    brk = 0
                cand = (c + brk, seq + [g])
                key = (g.right, g.w)
                if key not in nb or cand[0] < nb[key][0]:
                    nb[key] = cand
        best = nb
    return min(best.values(), key=lambda t: t[0])


def _breaks(row):
    """Diffusion breaks in an already oriented row."""
    b, prev = 0, None
    for f in row:
        if f is not None and prev is not None and not (prev.right == f.left and abs(prev.w - f.w) < 1e-6):
            b += 1
        if f is None and prev is not None:
            b += 1
        prev = f
    return b


def order_columns(cols, exhaustive=7):
    """Choose a column order with the fewest diffusion breaks.

    Small cells: try every order. Larger: greedy chain + pairwise swaps.
    Cost = breaks(N) + breaks(P); ties broken by a short wire estimate.
    """
    def cost(order):
        cn, sn = _row_cost([c[0] for c in order])
        cp, sp = _row_cost([c[1] for c in order])
        return cn + cp, list(zip(sn, sp))

    if len(cols) <= exhaustive:
        seen, best = set(), None
        for perm in itertools.permutations(range(len(cols))):
            key = tuple(_sig(cols[i]) for i in perm)
            if key in seen:
                continue
            seen.add(key)
            c, oriented = cost([cols[i] for i in perm])
            if best is None or c < best[0]:
                best = (c, oriented)
        return best
    order = list(cols)
    c0, o0 = cost(order)
    improved = True
    while improved:
        improved = False
        for i in range(len(order)):
            for j in range(i + 1, len(order)):
                order[i], order[j] = order[j], order[i]
                c, o = cost(order)
                if c < c0:
                    c0, o0, improved = c, o, True
                else:
                    order[i], order[j] = order[j], order[i]
    return c0, o0


def _sig(col):
    n, p = col
    f = lambda x: None if x is None else (x.gate, frozenset((x.left, x.right)), x.w, x.l)
    return (f(n), f(p))


# ---------------------------------------------------------------- the cell
class Cell:
    def __init__(self, circuit, style=None, ports=None, fixed=None, name=None):
        self.c = circuit
        self.st = style or Style()
        self.name = name or circuit.name
        self.ports = ports or [p for p in circuit.pins]
        self.fixed = fixed or {}          # net -> (layer, x, y) port position
        self.dw = Drawing(self.name)
        self.shapes = []                  # (layer, box, net) for routing
        self.pins = {}                    # net -> set of nodes
        self.log = []

    def has_rail(self, net):
        """A rail is drawn when the net is a cell port or a device uses it."""
        return net in self.ports or any(net in (d.s, d.d, d.g) for d in self.c.devices) \
            or self.st.taps

    # -------------------------------------------------- geometry helpers
    def rect(self, layer, x0, y0, x1, y1, net=None):
        b = self.dw.rect(layer, x0, y0, x1, y1, net)
        if layer in TRACKED:
            self.shapes.append((layer, b, net))
        return b

    def build(self):
        st = self.st
        ns = [d for d in self.c.devices if d.kind == "nfet"]
        ps = [d for d in self.c.devices if d.kind == "pfet"]
        if st.plan:
            breaks, placed, nf, pf = self._planned(st.plan)
        else:
            nf, pf = fold(ns, st.wn_max), fold(ps, st.wp_max)
            cols = pair_columns(nf, pf)
            breaks, placed = order_columns(cols)
        self.breaks, self.placed = breaks, placed
        self.log.append(f"{len(nf)} NMOS + {len(pf)} PMOS fingers in "
                        f"{len(placed)} columns, {breaks} diffusion breaks")
        self._geometry(placed)
        self._route()
        self._ports()
        return self

    def _planned(self, plan):
        """Columns in the given order; only finger orientation is optimised."""
        devs = {d.name: d for d in self.c.devices}
        count = {}
        for col in plan:
            for dn in col:
                if dn:
                    count[dn] = count.get(dn, 0) + 1
        seen = {}
        cols = []
        for col in plan:
            row = []
            for dn in col:
                if not dn:
                    row.append(None); continue
                d = devs[dn]; k = seen.get(dn, 0); seen[dn] = k + 1
                l, r = (d.s, d.d) if k % 2 == 0 else (d.d, d.s)
                row.append(Fin(d.name, d.g, l, r, snap(d.w / count[dn]), d.l))
            cols.append(tuple(row))
        missing = set(devs) - set(count)
        if missing:
            raise ValueError(f"{self.name}: plan leaves out {sorted(missing)}")
        cn, sn = _row_cost([c[0] for c in cols])
        cp, sp = _row_cost([c[1] for c in cols])
        if self.st.mirror:
            # right half = mirror image of the left half: a finger whose partner
            # has its source on the left gets its source on the right
            n = len(cols)
            for row in (sn, sp):
                for k in range(n - n // 2, n):
                    j = n - 1 - k
                    fj, fk = row[j], row[k]
                    if fj is None or fk is None:
                        continue
                    dj, dk = devs[fj.dev], devs[fk.dev]
                    src_left = fj.left == dj.s
                    want = Fin(fk.dev, fk.gate, dk.d, dk.s, fk.w, fk.l) if src_left else \
                           Fin(fk.dev, fk.gate, dk.s, dk.d, fk.w, fk.l)
                    row[k] = want
            cn = _breaks([c for c in sn]); cp = _breaks([c for c in sp])
        nf = [c[0] for c in cols if c[0]]; pf = [c[1] for c in cols if c[1]]
        return cn + cp, list(zip(sn, sp)), nf, pf

    def _geometry(self, placed):
        st = self.st
        H = st.height
        wn = max([c[0].w for c in placed if c[0]] or [0.42])
        wp = max([c[1].w for c in placed if c[1]] or [0.42])
        y_n0 = 0.24
        y_n1 = snap(y_n0 + wn)
        y_g1 = gup(y_n1 + 0.305, GY)          # li strip top + li.3 + pad
        y_g2 = snap(y_g1 + 3 * GY)
        y_p0 = snap(y_g2 + H_LICON + R.PLICON_PSDM_S + R.SDM_ENC_DIFF)
        y_p1 = snap(y_p0 + wp)
        if y_p1 > H - 0.235:
            raise ValueError(f"{self.name}: rows need {y_p1 + 0.235:.3f} um > height {H}")
        self.y = dict(n0=y_n0, n1=y_n1, g1=y_g1, g2=y_g2, p0=y_p0, p1=y_p1)

        # ---- x: walk columns. A column shares the previous contact when
        # every row either continues (same net) or is empty in both.
        x0 = st.x0 if st.x0 is not None else (1.075 if st.taps else 0.43)
        gates, prev, gx_last, l_last = [], (None, None), None, None
        for k, (n, p) in enumerate(placed):
            l = max(f.l for f in (n, p) if f)
            if k == 0:
                left_c = x0
            else:
                ok = []
                for r, f in ((0, n), (1, p)):
                    pr = prev[r]
                    ok.append((pr is None and f is None) or
                              (pr is not None and f is not None and pr.right == f.left
                               and abs(pr.w - f.w) < 1e-6))
                if all(ok):
                    left_c = gup(gx_last + l_last / 2 + R.LICON_GATE_S + H_LICON)
                else:
                    left_c = gup(gx_last + l_last / 2 + R.LICON_GATE_S + R.LICON
                                 + 2 * R.DIFF_ENC_LICON + R.DIFF_S + H_LICON)
            gx = gup(left_c + H_LICON + R.LICON_GATE_S + l / 2)
            gates.append((gx, l, n, p, left_c))
            gx_last, l_last, prev = gx, l, (n, p)
        self.gates = gates
        self._draw_devices(gates)

    def _draw_devices(self, gates):
        st, y = self.st, self.y
        H = st.height
        # ---- contacts / diffusion islands per row
        for r, (yd0, net_rail) in enumerate(((y["n0"], st.gnd), (y["p0"], st.vdd))):
            isl = None
            for k, (gx, l, n, p, left_c) in enumerate(gates):
                f = (n, p)[r]
                if f is None:
                    if isl:
                        self._close_island(r, isl)
                    isl = None
                    continue
                last = isl["fins"][-1][2] if isl else None
                if last and last.right == f.left and abs(last.w - f.w) < 1e-6:
                    isl["fins"].append((gx, l, f))
                else:
                    if isl:
                        self._close_island(r, isl)
                    isl = dict(fins=[(gx, l, f)], left_c=left_c)
            if isl:
                self._close_island(r, isl)
        # ---- gate poly + contacts (staggered rows)
        for k, (gx, l, n, p, _) in enumerate(gates):
            net = (n or p).gate
            if st.mirror:      # mirrored stagger, so mirrored gates get mirrored contacts
                m = min(k, len(gates) - 1 - k)
                yg = y["g1"] if m % 2 == 0 else y["g2"]
                c = len(gates) // 2
                if len(gates) % 2 == 0 and k == c and gates[c][0] - gates[c - 1][0] < 0.86:
                    yg = y["g2"] if yg == y["g1"] else y["g1"]   # centre pair too close: one up, one down
            else:
                yg = y["g1"] if k % 2 == 0 else y["g2"]
            lo = (y["n0"] - R.POLY_ENDCAP) if n else yg - LI_PAD / 2
            hi = (y["n0"] + n.w + R.POLY_ENDCAP) if n else None
            if p:
                hi = y["p0"] + p.w + R.POLY_ENDCAP
            if hi is None or hi < yg + LI_PAD / 2:
                hi = max(hi or 0, yg + R.POLY_PAD_H / 2)
            if not p and n:
                hi = max(hi, yg + R.POLY_PAD_H / 2)
            if not n and p:
                lo = min(lo, yg - R.POLY_PAD_H / 2)
            self.rect("poly", gx - l / 2, lo, gx + l / 2, hi, net)
            self.rect("poly", gx - R.POLY_PAD_W / 2, yg - R.POLY_PAD_H / 2,
                      gx + R.POLY_PAD_W / 2, yg + R.POLY_PAD_H / 2, net)
            self.rect("licon1", gx - H_LICON, yg - H_LICON, gx + H_LICON, yg + H_LICON, net)
            self.rect("li1", gx - 0.085, yg - LI_PAD / 2, gx + 0.085, yg + LI_PAD / 2, net)
            self.pins.setdefault(net, set()).add(("li1", gx, yg))
        xg0 = min(g[0] for g in gates) - 0.3
        xg1 = max(g[0] for g in gates) + 0.3
        self.rect("npc", xg0, y["g1"] - H_LICON - R.NPC_ENC_PLICON,
                  xg1, y["g2"] + H_LICON + R.NPC_ENC_PLICON)
        # ---- extents, implants, well, rails, taps
        xmax = max(b[1][2] for b in self.shapes) if self.shapes else 1
        # widths on the 0.43 um rail-contact pitch so cells placed at
        # multiples of 0.43 share rail contacts with mirrored neighbours
        W = gup(max(xmax + 0.30, st.min_width), 0.43)
        if st.width is not None:
            if xmax + 0.135 > st.width:
                raise ValueError(f"{self.name}: devices need {xmax + 0.135:.3f} um > pitch {st.width}")
            W = st.width
        self.W = W
        xb = 0.71 if st.taps else 0.0
        self.rect("nsdm", xb, 0, W, y["n1"] + R.SDM_ENC_DIFF)
        self.rect("psdm", xb, y["p0"] - R.SDM_ENC_DIFF, W, H)
        if any(p for _, _, _, p, _ in gates) or st.taps:
            self.rect("nwell", 0, y["p0"] - R.NWELL_ENC_PDIFF, W, H)
        for net, yr in ((st.gnd, 0.0), (st.vdd, H)):
            if self.has_rail(net):
                rh = RAIL_H2 if st.rail_layer == "met2" else RAIL_H
                self.rect(st.rail_layer, 0, yr - rh / 2, W, yr + rh / 2, net)
                if st.rail_layer == "met1":
                    # li1 rail + mcons on a fixed 0.43 pitch (standard-cell style)
                    self.rect("li1", 0, yr - 0.085, W, yr + 0.085, net)
                    for k in range(1, int(round(W / 0.43))):
                        xm = snap(k * 0.43)
                        self.rect("mcon", xm - H_LICON, yr - H_LICON, xm + H_LICON, yr + H_LICON, net)
            self.pins.setdefault(net, set())
        if st.taps:
            xt = 0.43
            for net, (t0, t1), imp, yr in ((st.gnd, (y["n0"], y["n1"]), "psdm", 0.0),
                                           (st.vdd, (y["p0"], y["p1"]), "nsdm", H)):
                self.rect("tap", xt - 0.145, t0, xt + 0.145, t1, net)
                self.rect(imp, 0.16, 0 if imp == "psdm" else t0 - R.SDM_ENC_DIFF, xb,
                          t1 + R.SDM_ENC_DIFF if imp == "psdm" else H)
                yc = snap((t0 + t1) / 2)
                self.rect("licon1", xt - H_LICON, yc - H_LICON, xt + H_LICON, yc + H_LICON, net)
                self._rail_strap(xt, yc, net, yr)
        self.dw.cell.add(gdstk.rectangle((0, 0), (W, H), layer=235, datatype=4))

    def _close_island(self, r, isl):
        """Draw one diffusion island with its source/drain contacts."""
        st, y = self.st, self.y
        fins = isl["fins"]
        yd0 = y["n0"] if r == 0 else y["p0"]
        cols = []          # (x, net, height available)
        gx0, l0, f0 = fins[0]
        cols.append((isl["left_c"], f0.left, f0.w))
        for (ga, la, fa), (gb, lb, fb) in zip(fins, fins[1:]):
            cols.append((gup((ga + gb) / 2 - GX / 2), fa.right, min(fa.w, fb.w)))
        gxl, ll, fl = fins[-1]
        cols.append((gup(gxl + ll / 2 + R.LICON_GATE_S + H_LICON), fl.right, fl.w))
        e = H_LICON + R.DIFF_ENC_LICON
        e_poly = R.LICON_GATE_S + H_LICON - R.POLY_DIFF_S   # 0.065: keep poly.4
        for i, (gx, l, f) in enumerate(fins):
            lw = fins[i - 1][2].w if i > 0 else None
            rw = fins[i + 1][2].w if i + 1 < len(fins) else None
            x0, x1 = snap(cols[i][0] - e), snap(cols[i + 1][0] + e)
            lo = min(f.w, lw) if lw else f.w
            hi = min(f.w, rw) if rw else f.w
            base = min(lo, hi)
            self._diff(r, x0, x1, yd0, base)
            # a wider finger next to a narrower one: step its diffusion
            # back from the neighbour's poly end cap
            if f.w > base:
                xa = x0 if (lw is None or lw >= f.w) else snap(cols[i][0] - e_poly)
                xb = x1 if (rw is None or rw >= f.w) else snap(cols[i + 1][0] + e_poly)
                self._diff(r, xa, xb, yd0, f.w)
        rail = st.gnd if r == 0 else st.vdd
        yr = 0.0 if r == 0 else st.height
        for cx, net, w in cols:
            # contacts stacked inside the diffusion height
            # keep the li strip 0.03 inside the diffusion so it clears the
            # gate-contact pads in the channel (li.3, also diagonally)
            lo = yd0 + 0.11
            hi = yd0 + w - 0.11
            n = max(1, int((hi - lo + R.LICON_S) // (R.LICON + R.LICON_S)))
            used = n * R.LICON + (n - 1) * R.LICON_S
            start = snap(lo + (hi - lo - used) / 2)
            cys = []
            for k in range(n):
                cy0 = snap(start + k * (R.LICON + R.LICON_S))
                self.rect("licon1", cx - H_LICON, cy0, cx + H_LICON, cy0 + R.LICON, net)
                cys.append(cy0 + H_LICON)
            ylo = min(cys) - H_LICON - R.LI_ENC_LICON_1D
            yhi = max(cys) + H_LICON + R.LI_ENC_LICON_1D
            if net == rail:
                self._rail_strap(cx, snap((ylo + yhi) / 2), net, yr, li_lo=ylo, li_hi=yhi)
            else:
                # pin nodes: grid rows inside the strip; if none, stretch the
                # strip toward the channel to the next grid row
                j0 = math.ceil(round((ylo + 0.085) / GY, 6))
                j1 = math.floor(round((yhi - 0.085) / GY, 6))
                if j1 < j0:
                    if r == 0:
                        j0 = j1 = j0
                        yhi = snap(j0 * GY + 0.085)
                    else:
                        j0 = j1 = j1
                        ylo = snap(j1 * GY - 0.085)
                self.rect("li1", cx - 0.085, ylo, cx + 0.085, yhi, net)
                for j in range(j0, j1 + 1):
                    self.pins.setdefault(net, set()).add(("li1", cx, snap(j * GY)))

    def _diff(self, r, x0, x1, yd0, w):
        self.rect("diff", x0, yd0, x1, snap(yd0 + w))

    def _rail_strap(self, cx, cy, net, yr, li_lo=None, li_hi=None):
        """li1 from a contact to the rail, mcon on the rail."""
        lo = min(cy - 0.165, yr - 0.085)
        hi = max(cy + 0.165, yr + 0.085)
        if li_lo is not None:
            lo, hi = min(lo, li_lo), max(hi, li_hi)
        self.rect("li1", cx - 0.085, lo, cx + 0.085, hi, net)
        if self.st.rail_layer == "met1":
            return          # the li1 rail and its pitch mcons do the rest
        self.rect("mcon", cx - H_LICON, yr - H_LICON, cx + H_LICON, yr + H_LICON, net)
        if self.st.rail_layer == "met2":
            self.rect("met1", cx - 0.16, yr - 0.16, cx + 0.16, yr + 0.16, net)
            self.rect("via", cx - R.VIA / 2, yr - R.VIA / 2, cx + R.VIA / 2, yr + R.VIA / 2, net)

    # -------------------------------------------------- routing
    def _route(self):
        nets = {}
        for net, pts in self.pins.items():
            if net in (self.st.gnd, self.st.vdd):
                continue
            if len(pts) > 0:
                nets[net] = pts
        for net, rects in self.fixed.items():
            for (layer, x0, y0, x1, y1) in rects:
                self.rect(layer, x0, y0, x1, y1, net)
                pts = nets.setdefault(net, set())
                for i in range(math.ceil(round(x0 / GX, 6)), math.floor(round(x1 / GX, 6)) + 1):
                    for j in range(math.ceil(round(y0 / GY, 6)), math.floor(round(y1 / GY, 6)) + 1):
                        pts.add((layer, snap(i * GX), snap(j * GY)))
        # rail-tied gate pins need the rail as a target
        for net in (self.st.gnd, self.st.vdd):
            if self.pins.get(net):
                nets[net] = set(self.pins[net])
                yr = 0.0 if net == self.st.gnd else self.st.height
                for i in range(1, int(self.W / GX)):
                    nets[net].add((self.st.rail_layer, snap(i * GX), yr))
        if self.st.mirror:
            for net in (self.st.route_first or []):     # shared nets that cross the centre line
                if route_with_retries(self, {net: nets.pop(net)}):
                    raise RuntimeError(f"{self.name}: could not route {net}")
            self._mirror_route(nets)
        first = None
        if self.st.seed:
            import random
            first = sorted(nets, key=lambda n: spread(nets[n]))
            random.Random(self.st.seed).shuffle(first)
        failed = route_with_retries(self, nets, first=first)
        if failed:
            raise RuntimeError(f"{self.name}: could not route {failed}")
        fill_notches(self)
        fill_holes(self)

    def _mirror_route(self, nets):
        """Matched pairs (a, b) whose pins are mirror images about the centre of
        the symmetric core. The local wiring of a (its pins left of the centre
        line) is routed alone and copied as a mirror image onto b. Only the
        cross-over wires, which must pass each other, are routed normally."""
        axis = (self.gates[0][0] + self.gates[-1][0]) / 2
        self.mirror_axis = axis
        for a, b in self.st.mirror:
            pa = {(L, snap(2 * axis - x), y) for (L, x, y) in nets[a]}
            if pa != set(nets[b]):
                raise ValueError(f"{self.name}: pins of {a} and {b} are not mirror images")
            left = {p for p in nets[a] if p[1] < axis}
            right = set(nets[a]) - left
            if len(left) > 1:
                n0 = len(self.shapes)
                if route_with_retries(self, {a: set(left)}):
                    raise RuntimeError(f"{self.name}: could not route the left half of {a}")
                for (L, (x0, y0, x1, y1), n) in list(self.shapes[n0:]):
                    self.rect(L, snap(2 * axis - x1), y0, snap(2 * axis - x0), y1, b)
            anchor = min(left)
            nets[a] = {anchor} | right
            nets[b] = {(anchor[0], snap(2 * axis - anchor[1]), anchor[2])} | \
                      {(L, snap(2 * axis - x), y) for (L, x, y) in right}
            self.log.append(f"{b} local wiring = mirror image of {a} about x = {axis:.3f}")

    def _ports(self):
        lab = {}
        for net in self.ports:
            if net in (self.st.gnd, self.st.vdd):
                yr = 0.0 if net == self.st.gnd else self.st.height
                self.dw.label("met1", snap(self.W / 2), yr, net)
                continue
            if net in self.fixed:
                layer, x0, y0, x1, y1 = self.fixed[net][0]
                x, yy = snap((x0 + x1) / 2), snap((y0 + y1) / 2)
            else:
                cand = [s for s in self.shapes if s[2] == net and s[0] in ("met1", "met2")]
                if not cand:
                    cand = [s for s in self.shapes if s[2] == net and s[0] == "li1"]
                layer, b, _ = cand[0]
                x, yy = snap((b[0] + b[2]) / 2), snap((b[1] + b[3]) / 2)
            self.dw.label(layer, x, yy, net)
            lab[net] = (layer, x, yy)
        self.port_xy = lab


def spread(pts):
    """Half perimeter of a pin set (used to route short nets first)."""
    if not pts:
        return 0.0
    xs = [p[1] for p in pts]; ys = [p[2] for p in pts]
    return (max(xs) - min(xs)) + (max(ys) - min(ys))


class Router:
    """A* maze router on (li1, met1, met2) over the cell grid.

    li1 prefers vertical, met1 horizontal, met2 vertical. Every move is
    checked against the shapes of other nets with the layer spacing.
    """

    def __init__(self, cell, nets):
        self.cell = cell
        self.use_met3 = getattr(cell, "use_met3", False)
        self.nets = nets
        self.nx = int(round(cell.W / GX)) + 1
        self.ny = int(round(cell.st.height / GY)) + 1
        self.index = {}
        for s in cell.shapes:
            self._add_index(s)

    def spread(self, pts):
        return spread(pts)

    # ---- spatial index of shapes, bucket 0.5 um
    B = 2.0   # buckets per um

    def _add_index(self, s):
        layer, (x0, y0, x1, y1), net = s
        B = self.B
        for bx in range(int(math.floor(x0 * B)) - 1, int(math.floor(x1 * B)) + 2):
            for by in range(int(math.floor(y0 * B)) - 1, int(math.floor(y1 * B)) + 2):
                self.index.setdefault((layer, bx, by), []).append(s)

    def clear(self, layer, box, net):
        x0, y0, x1, y1 = box
        sp = SPACE[layer] - 1e-6
        seen = set()
        B = self.B
        for bx in range(int(math.floor(x0 * B)), int(math.floor(x1 * B)) + 1):
            for by in range(int(math.floor(y0 * B)), int(math.floor(y1 * B)) + 1):
                for s in self.index.get((layer, bx, by), ()):
                    if id(s) in seen:
                        continue
                    seen.add(id(s))
                    a0, b0, a1, b1 = s[1]
                    if net is not None and s[2] == net:
                        continue   # same net: thin gaps are closed by fill_notches()
                    if a0 - sp < x1 and x0 < a1 + sp and b0 - sp < y1 and y0 < b1 + sp:
                        return False
        return True

    def _wire_box(self, layer, x0, y0, x1, y1):
        w = WIRE[layer] / 2
        if layer == "li1" and x0 == x1:
            return (x0 - 0.085, min(y0, y1) - 0.085, x0 + 0.085, max(y0, y1) + 0.085)
        return (min(x0, x1) - w, min(y0, y1) - w, max(x0, x1) + w, max(y0, y1) + w)

    def _pad_box(self, layer, x, y, cut=None):
        if cut == "via2":
            hx, hy = PAD_VIA2[layer][0] / 2, PAD_VIA2[layer][1] / 2
            return (x - hx, y - hy, x + hx, y + hy)
        hx, hy = PAD[layer][0] / 2, PAD[layer][1] / 2
        return (x - hx, y - hy, x + hx, y + hy)

    def run(self, order):
        failed = []
        for net in order:
            if not self._route_net(net):
                failed.append(net)
        return failed

    def _route_net(self, net):
        # start from the most accessible pin: highest layer first
        pts = sorted(((L, snap(x), snap(y)) for L, x, y in self.nets[net]),
                     key=lambda p: (-LAYERS.index(p[0]), p[1], p[2]))
        if len(pts) < 2:
            return True
        tree = {pts[0]}
        # pins that are electrically the same shape count as connected
        todo = set(pts[1:])
        self._merge_touching(net, tree, todo)
        while todo:
            path = self._astar(net, tree, todo)
            if path is None:
                return False
            self._draw(net, path)
            tree |= set(path)
            hit = [p for p in todo if p in tree]
            for p in hit:
                todo.discard(p)
            self._merge_touching(net, tree, todo)
        return True

    def _components(self, net):
        """Connected groups of this net's existing shapes (same-layer
        overlap, or a cut joining two layers). Union-find over shapes."""
        sh = [(L, b) for L, b, n in self.cell.shapes if n == net]
        parent = list(range(len(sh)))
        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]; i = parent[i]
            return i
        def touch(a, b):
            return a[0] <= b[2] + 1e-6 and b[0] <= a[2] + 1e-6 and a[1] <= b[3] + 1e-6 and b[1] <= a[3] + 1e-6
        below = {"mcon": ("li1", "met1"), "via": ("met1", "met2")}
        by_layer = {}
        for i, (L, b) in enumerate(sh):
            by_layer.setdefault(L, []).append(i)
        for L, idx in by_layer.items():
            if L in below:
                continue
            idx = sorted(idx, key=lambda i: sh[i][1][0])
            for k, i in enumerate(idx):
                for j in idx[k + 1:]:
                    if sh[j][1][0] > sh[i][1][2] + 1e-6:
                        break
                    if touch(sh[i][1], sh[j][1]):
                        parent[find(i)] = find(j)
        for L, (lo, hi) in below.items():
            for c in by_layer.get(L, []):
                for M in (lo, hi):
                    for i in by_layer.get(M, []):
                        if touch(sh[c][1], sh[i][1]):
                            parent[find(i)] = find(c)
        return sh, find

    def _merge_touching(self, net, tree, todo):
        """Pins that the existing metal of this net already joins (inside a
        placed cell, along a rail or a line) count as connected."""
        sh, find = self._components(net)
        comp = {}
        for p in list(tree) + list(todo):
            L, x, y = p
            for i, (Ls, b) in enumerate(sh):
                if Ls == L and b[0] - 1e-6 <= x <= b[2] + 1e-6 and b[1] - 1e-6 <= y <= b[3] + 1e-6:
                    comp.setdefault(find(i), set()).add(p)
                    break
        changed = True
        while changed:
            changed = False
            for g in comp.values():
                if g & tree and not g <= tree:
                    tree |= g
                    todo -= g
                    changed = True

    def _astar(self, net, tree, targets):
        tx0 = min(p[1] for p in targets); tx1 = max(p[1] for p in targets)
        ty0 = min(p[2] for p in targets); ty1 = max(p[2] for p in targets)
        def h(L, x, y):   # weighted (x1.5): much faster, nearly as short
            return 1.5 * (max(tx0 - x, 0, x - tx1) + max(ty0 - y, 0, y - ty1)) / GX
        heap = []
        for p in sorted(tree):
            heapq.heappush(heap, (h(*p), 0.0, p, None))
        came, gbest = {}, {}
        while heap:
            f, g, node, parent = heapq.heappop(heap)
            if node in came:
                continue
            came[node] = parent
            if node in targets:
                path = [node]
                while came[path[-1]] is not None:
                    path.append(came[path[-1]])
                return path[::-1]
            for nb, cost in self._moves(net, node):
                if nb in came:
                    continue
                ng = g + cost
                if ng < gbest.get(nb, 1e18):
                    gbest[nb] = ng
                    heapq.heappush(heap, (ng + h(*nb), ng, nb, node))
            if len(came) > 40000 or len(heap) > 300000:
                return None
        return None

    def _moves(self, net, node):
        L, x, y = node
        li = LAYERS.index(L)
        pref_v = L in ("li1", "met2")
        if L == "met3" and not self.use_met3:
            return
        for dx, dy in ((GX, 0), (-GX, 0), (0, GY), (0, -GY)):
            nx_, ny_ = snap(x + dx), snap(y + dy)
            if not (0 <= nx_ <= self.cell.W + 1e-6 and 0 <= ny_ <= self.cell.st.height + 1e-6):
                continue
            vert = dx == 0
            if L == "li1" and not vert:
                cost = 6.0
            else:
                cost = 1.0 if vert == pref_v else 3.0
            box = self._wire_box(L, x, y, nx_, ny_)
            if self.clear(L, box, net):
                yield (L, nx_, ny_), cost
        for lj in (li - 1, li + 1):
            if 0 <= lj < len(LAYERS):
                L2 = LAYERS[lj]
                lo, hi = sorted((L, L2), key=LAYERS.index)
                cut, size = CUT[(lo, hi)]
                hc = size / 2
                if hi == "met3" and not self.use_met3:
                    continue
                if (self.clear(lo, self._pad_box(lo, x, y, cut), net)
                        and self.clear(hi, self._pad_box(hi, x, y, cut), net)
                        and self.clear(cut, (x - hc, y - hc, x + hc, y + hc), None)):
                    yield (L2, x, y), 4.0

    def _draw(self, net, path):
        c = self.cell
        for a, b in zip(path, path[1:]):
            La, xa, ya = a
            Lb, xb, yb = b
            if La == Lb:
                box = self._wire_box(La, xa, ya, xb, yb)
                s = (La, c.rect(La, *box, net), net)
                self._add_index(c.shapes[-1])
            else:
                lo, hi = sorted((La, Lb), key=LAYERS.index)
                cut, size = CUT[(lo, hi)]
                h = size / 2
                c.rect(cut, xa - h, ya - h, xa + h, ya + h, net)
                self._add_index(c.shapes[-1])
                for Lx in (lo, hi):
                    c.rect(Lx, *self._pad_box(Lx, xa, ya, cut), net)
                    self._add_index(c.shapes[-1])


def route_with_retries(block, nets, tries=12, first=None):
    """Route all nets; on failure rip everything up and retry with the
    failed nets moved to the front (a simple negotiated ordering)."""
    n_shapes = len(block.shapes)
    n_polys = len(block.dw.cell.polygons)
    order = first or sorted(nets, key=lambda n: spread(nets[n]))
    best = None
    for attempt in range(tries):
        block.router = Router(block, nets)
        failed = block.router.run(order)
        if not failed:
            block.log.append(f"routed {len(nets)} nets (attempt {attempt + 1})") \
                if hasattr(block, "log") else None
            return []
        if best is None or len(failed) < len(best[0]):
            best = (failed, list(order))
        # undo this attempt
        extra = block.dw.cell.polygons[n_polys:]
        block.dw.cell.remove(*extra)
        del block.shapes[n_shapes:]
        order = failed + [n for n in order if n not in failed]
        if attempt % 3 == 2:   # shake the rest of the order too
            import random
            rest = order[len(failed):]
            random.Random(attempt).shuffle(rest)
            order = failed + rest
    block.router = Router(block, nets)
    return block.router.run(best[1])


def fill_notches(cell, layers=("li1", "met1", "met2", "met3")):
    """Close thin gaps between shapes of the same net.

    Two pads of one net 0.11 um apart joined by a thin wire leave a slot
    narrower than the spacing rule; a human would just fill it. We do a
    morphological *closing* of each net's metal (grow by half the
    spacing, shrink back) and add whatever the closing filled in.
    """
    from shapely.geometry import box
    from shapely.ops import unary_union
    by = {}
    for L, b, net in cell.shapes:
        if L in layers and net:
            by.setdefault((L, net), []).append(box(*b))
    lay = {k: v for k, v in __import__("sramgen.layers", fromlist=["DRAWING"]).DRAWING.items()}
    for (L, net), boxes in by.items():
        sp = SPACE[L]
        u = unary_union(boxes)
        closed = u.buffer(sp / 2 - 1e-4, join_style=2, cap_style=3).buffer(
            -(sp / 2 - 1e-4), join_style=2, cap_style=3)
        extra = closed.difference(u)
        if extra.is_empty:
            continue
        for g in getattr(extra, "geoms", [extra]):
            if g.area < 1e-5 or g.geom_type != "Polygon":
                continue
            for b in _rects_of(g):
                cell.rect(L, *b, net)


MIN_W = {"li1": 0.17, "met1": 0.14, "met2": 0.14, "met3": 0.30}


def _min_width(L, b):
    """A filler thinner than the layer's minimum width is a neck in the merged
    metal; widen it symmetrically to the minimum (a few nm each side)."""
    x0, y0, x1, y1 = b
    w = MIN_W.get(L, 0)
    if 0 < y1 - y0 < w:
        c = (y0 + y1) / 2; y0, y1 = snap(c - w / 2), snap(c + w / 2)
    if 0 < x1 - x0 < w:
        c = (x0 + x1) / 2; x0, x1 = snap(c - w / 2), snap(c + w / 2)
    return x0, y0, x1, y1


def _rects_of(g):
    """Split a rectilinear polygon into exact rectangles (vertical strips
    between its vertex x coordinates)."""
    from shapely.geometry import box
    xs = sorted({round(x, 4) for x, _ in g.exterior.coords})
    out = []
    for a, b in zip(xs, xs[1:]):
        if b - a < 1e-4:
            continue
        piece = g.intersection(box(a, -1e6, b, 1e6))
        for q in getattr(piece, "geoms", [piece]):
            if q.geom_type == "Polygon" and q.area > 1e-6:
                x0, y0, x1, y1 = q.bounds
                out.append((snap(x0), snap(y0), snap(x1), snap(y1)))
    return out


def fill_min_area(cell, layer="met3", amin=R.M3_AREA):
    """Stretch tiny islands of routing metal to the minimum area rule."""
    from shapely.geometry import box
    from shapely.ops import unary_union
    by = {}
    for L, b, net in cell.shapes:
        if L == layer and net:
            by.setdefault(net, []).append(box(*b))
    for net, boxes in by.items():
        u = unary_union(boxes)
        for g in getattr(u, "geoms", [u]):
            if g.area >= amin:
                continue
            x0, y0, x1, y1 = g.bounds
            h = y1 - y0
            need = amin / h - (x1 - x0)
            cell.rect(layer, x0 - need / 2 - 0.005, y0, x1 + need / 2 + 0.005, y1, net)


def fill_holes(cell, layers=("li1", "met1", "met2"), max_area=0.2):
    """Fill small holes enclosed by one net's metal (met1.7 / met2.7:
    a hole must be at least 0.14 um^2). A loop of wires around a tiny
    island is pointless anyway, so we pave it over."""
    from shapely.geometry import box
    from shapely.ops import unary_union
    by = {}
    for L, b, net in cell.shapes:
        if L in layers and net:
            by.setdefault((L, net), []).append(box(*b))
    for (L, net), boxes in by.items():
        u = unary_union(boxes)
        geoms = getattr(u, "geoms", [u])
        for g in geoms:
            for ring in getattr(g, "interiors", []):
                x0, y0, x1, y1 = ring.bounds
                from shapely.geometry import Polygon
                if Polygon(ring).area < max_area:
                    cell.rect(L, x0, y0, x1, y1, net)


def generate(circuit, style=None, ports=None, fixed=None, name=None):
    """Netlist -> placed and routed cell. Returns the Cell (cell.dw = Drawing)."""
    return Cell(circuit, style, ports, fixed, name).build()
