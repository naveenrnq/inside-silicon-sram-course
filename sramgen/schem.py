"""Draw Xschem schematics from a netlist, the way a designer would.

A designer never drops transistors on a grid with a name tag on every
pin. They put the supply at the top and ground at the bottom, PMOS above
NMOS, series stacks in a column, parallel devices side by side, inputs on
the left, outputs on the right, and draw real wires. This module does the
same:

  1. the recogniser names the cell (inverter, nand, nor, bitcell, ...)
  2. a template for that kind places every device (position, mirror, rotation)
  3. a small maze router on the schematic grid draws each net as wires,
     joining each new pin to the nearest point of the net already drawn
  4. pins become ipin / opin / iopin symbols; only the bodies of stacked
     devices get a short rail label (as designers do)

check() writes the netlist with Xschem itself and compares it with the
source netlist in Netgen, so every drawing is verified, not trusted.
"""
import heapq
import os
import re
import subprocess

from . import netlist as N
from . import recognize as RC

G = 10                      # schematic grid (xschem units)
PIN = {                     # pin offsets of the SKY130 symbols, rotation 0, no flip
    "nfet": {"d": (20, -30), "g": (-20, 0), "s": (20, 30), "b": (20, 0)},
    "pfet": {"s": (20, -30), "g": (-20, 0), "d": (20, 30), "b": (20, 0)},
}
BOX = (-25, -35, 25, 35)    # symbol body used as a routing obstacle
RAIL_P, RAIL_N = "VDD", "GND"


def xform(x, y, rot, flip):
    """Xschem's transform of a symbol point: flip first, then rotate by rot x 90 degrees."""
    if flip:
        x = -x
    return {0: (x, y), 1: (-y, x), 2: (-x, -y), 3: (y, -x)}[rot]


class Sch:
    def __init__(self, name, circuit):
        self.name, self.c = name, circuit
        self.place = {}          # device -> (x, y, rot, flip)
        self.wires = []          # (x0, y0, x1, y1, net)
        self.pins = {}           # port -> (x, y, kind, rot)
        self.labels = []         # (x, y, net, rot)
        self.dev = {d.name: d for d in circuit.devices}

    # ---- geometry -------------------------------------------------
    def pin_xy(self, dname, term):
        x, y, rot, flip = self.place[dname]
        dx, dy = xform(*PIN[self.dev[dname].kind][term], rot, flip)
        return (x + dx, y + dy)

    def net_points(self, net):
        pts = []
        for dn, d in self.dev.items():
            for t in "dgsb":
                if getattr(d, t) == net and not (t == "b" and self._body_done(dn)):
                    pts.append(self.pin_xy(dn, t))
        if net in self.pins:
            pts.append(self.pins[net][:2])
        return pts

    def _body_done(self, dn):
        return dn in self._bodies

    # ---- routing --------------------------------------------------
    def _obstacles(self):
        occ = set()
        for dn, (x, y, rot, flip) in self.place.items():
            xs = [xform(px, py, rot, flip) for px, py in ((BOX[0], BOX[1]), (BOX[2], BOX[3]))]
            x0, x1 = sorted([x + xs[0][0], x + xs[1][0]]); y0, y1 = sorted([y + xs[0][1], y + xs[1][1]])
            for gx in range(int(x0 // G) + 1, int(x1 // G)):
                for gy in range(int(y0 // G) + 1, int(y1 // G)):
                    occ.add((gx, gy))
        return occ

    def route(self, nets):
        occ = self._obstacles()
        used = {}                                   # grid point -> (net, set of 'h'/'v')
        for x0, y0, x1, y1, n in self.wires:         # body loops drawn already
            self._mark(used, (x0 // G, y0 // G), (x1 // G, y1 // G), n)
        pinpts = {}
        for dn, d in self.dev.items():               # every device pin, bodies too
            for t in "dgsb":
                x, y = self.pin_xy(dn, t)
                pinpts[(x // G, y // G)] = getattr(d, t)
        for n, (x, y, _, _) in self.pins.items():
            pinpts[(x // G, y // G)] = n
        for x, y, n, _ in self.labels:
            pinpts[(x // G, y // G)] = n
        for n in nets:
            pts = [(int(x // G), int(y // G)) for x, y in self.net_points(n)]
            pts = list(dict.fromkeys(pts))
            if len(pts) < 2:
                continue
            tree = {pts[0]}
            for p in pts[1:]:
                if p in tree:
                    continue
                path = self._astar(p, tree, occ, used, pinpts, n)
                if path is None:
                    raise RuntimeError(f"{self.name}: no wire for net {n}")
                for i in range(len(path) - 1):
                    self._mark(used, path[i], path[i + 1], n)
                tree |= set(path)
                self._add_path(path, n)

    @staticmethod
    def _mark(used, a, b, n):
        o = "h" if a[1] == b[1] else "v"
        (x0, y0), (x1, y1) = sorted([a, b])
        for x in range(int(x0), int(x1) + 1):
            for y in range(int(y0), int(y1) + 1):
                e = used.setdefault((x, y), [n, set()])
                if e[0] == n:
                    e[1].add(o)
                else:
                    e[1].add(o); e[0] = e[0]   # a crossing cell keeps its first net

    def _astar(self, start, tree, occ, used, pinpts, net):
        tl = list(tree)
        def h(p):
            return min(abs(p[0] - t[0]) + abs(p[1] - t[1]) for t in tl)
        openq = [(h(start), 0, start, None)]
        came, best = {(start, None): None}, {(start, None): 0}
        done = set()
        while openq:
            f, g, p, d = heapq.heappop(openq)
            if (p, d) in done:
                continue
            done.add((p, d))
            if p != start and p in tree:
                path, k = [], (p, d)
                while k:
                    path.append(k[0]); k = came[k]
                return path[::-1]
            e = used.get(p)
            crossing = e is not None and e[0] != net
            for dd in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                if crossing and dd != d:
                    continue                          # no turns on top of another net
                q = (p[0] + dd[0], p[1] + dd[1])
                if abs(q[0]) > 150 or abs(q[1]) > 150:
                    continue
                if q in occ and q not in tree:
                    continue
                if pinpts.get(q, net) != net:
                    continue
                eq = used.get(q)
                cross_cost = 0
                if eq is not None and eq[0] != net:
                    o = "h" if dd[1] == 0 else "v"
                    if o in eq[1] or len(eq[1]) > 1:
                        continue                      # would run along it, or hit a corner
                    cross_cost = 6
                cost = g + 1 + (4 if d is not None and d != dd else 0) + cross_cost
                if cost < best.get((q, dd), 1e9):
                    best[(q, dd)] = cost; came[(q, dd)] = (p, d)
                    heapq.heappush(openq, (cost + h(q), cost, q, dd))
        return None

    def _add_path(self, path, net):
        """Merge the grid path into straight segments."""
        a = path[0]
        for i in range(1, len(path)):
            b = path[i]
            nxt = path[i + 1] if i + 1 < len(path) else None
            if nxt is not None and (nxt[0] - b[0], nxt[1] - b[1]) == (b[0] - path[i - 1][0], b[1] - path[i - 1][1]):
                continue
            self.wires.append((a[0] * G, a[1] * G, b[0] * G, b[1] * G, net))
            a = b

    # ---- bodies ---------------------------------------------------
    _bodies = set()

    def bodies(self):
        """Body to source with a small loop when the source is the rail, else a rail label."""
        self._bodies = set()
        for dn, d in self.dev.items():
            rail = RAIL_N if d.kind == "nfet" else RAIL_P
            bx, by = self.pin_xy(dn, "b")
            x, y, rot, flip = self.place[dn]
            sgn = -1 if flip else 1
            if rot == 0 and d.s == d.b:
                sx, sy = self.pin_xy(dn, "s")
                ex = bx + sgn * 20
                self.wires += [(bx, by, ex, by, d.b), (ex, by, ex, sy, d.b), (ex, sy, sx, sy, d.b)]
            else:
                self.labels.append((bx, by, d.b, 0 if not flip else 2))
            self._bodies.add(dn)

    # ---- output ---------------------------------------------------
    def text(self):
        out = ["v {xschem version=3.4.4 file_version=1.2}", "G {}", "K {}", "V {}", "S {}", "E {}"]
        for x0, y0, x1, y1, n in self.wires:
            out.append(f"N {x0} {y0} {x1} {y1} {{lab={n}}}")
        k = 1
        for n, (x, y, kind, rot) in self.pins.items():
            out.append(f"C {{devices/{kind}.sym}} {x} {y} {rot} 0 {{name=p{k} lab={n}}}"); k += 1
        for x, y, n, rot in self.labels:
            out.append(f"C {{devices/lab_pin.sym}} {x} {y} {rot} 0 {{name=l{k} lab={n}}}"); k += 1
        for dn, (x, y, rot, flip) in self.place.items():
            d = self.dev[dn]
            m = "nfet_01v8" if d.kind == "nfet" else "pfet_01v8"
            out.append(f"C {{sky130_fd_pr/{m}.sym}} {x} {y} {rot} {flip} {{name={dn[1:] if dn.startswith('X') else dn}\n"
                       f"L={d.l}\nW={d.w}\nnf=1 mult=1\nmodel={m}\nspiceprefix=X\n}}")
        return "\n".join(out) + "\n"


# ---- templates: where a designer would put each device ------------------
def _port_kind(c, n):
    if n in (RAIL_P, RAIL_N):
        return "iopin"
    drives = any(getattr(d, t) == n for d in c.devices for t in "ds")
    gates = any(d.g == n for d in c.devices)
    return "opin" if drives and not gates else ("ipin" if gates and not drives else "iopin")


def _ports(s, c, x_in, x_out, y_top, y_bot, ins=None, outs=None):
    ins = ins or [p for p in c.pins if _port_kind(c, p) == "ipin"]
    outs = outs or [p for p in c.pins if p not in ins and p not in (RAIL_P, RAIL_N)]
    s.pins[RAIL_P] = (x_out - 60, y_top, "iopin", 3)
    s.pins[RAIL_N] = (x_out - 60, y_bot, "iopin", 1)
    return ins, outs


def place_gate(c, kind):
    """inverter, nandK, norK, decoder_rowK: PMOS network on top, NMOS below."""
    s = Sch(c.name, c)
    ns = [d for d in c.devices if d.kind == "nfet"]
    ps = [d for d in c.devices if d.kind == "pfet"]
    nst = RC.series_stacks(c, "nfet"); pst = RC.series_stacks(c, "pfet")

    def order_stack(st, kind_, rail):
        names = list(st)
        # start from the device touching the rail, walk the chain
        cur = next(n for n in names if rail in (s.dev[n].s, s.dev[n].d))
        chain, seen = [cur], {cur}
        while len(chain) < len(names):
            d = s.dev[chain[-1]]
            nxt = [n for n in names if n not in seen and ({s.dev[n].s, s.dev[n].d} & {d.s, d.d} - {rail})]
            chain.append(nxt[0]); seen.add(nxt[0])
        return chain

    x0, pitch, step = 200, 140, 90
    if nst and not pst:                        # NAND: PMOS parallel row, NMOS stack column
        chain = order_stack(nst[0], "nfet", RAIL_N)[::-1]          # top (output) to bottom (ground)
        for i, dn in enumerate(chain):
            s.place[dn] = (x0 + (len(ps) - 1) * pitch // 2, 300 + i * step, 0, 0)
        for i, d in enumerate(p for p in ps if p.name not in sum(nst, [])):
            s.place[d.name] = (x0 + i * pitch, 150, 0, 0)
        y_top, y_bot = 70, 300 + len(chain) * step + 10
    elif pst and not nst:                      # NOR: PMOS stack column, NMOS parallel row
        chain = order_stack(pst[0], "pfet", RAIL_P)                  # top (supply) to bottom (output)
        for i, dn in enumerate(chain):
            s.place[dn] = (x0 + (len(ns) - 1) * pitch // 2, 150 + i * step, 0, 0)
        for i, d in enumerate(ns):
            s.place[d.name] = (x0 + i * pitch, 150 + len(chain) * step + 60, 0, 0)
        y_top, y_bot = 70, 150 + len(chain) * step + 160
    else:                                      # inverter (and inverters inside other gates)
        for i, (n, p) in enumerate(zip(ns, ps)):
            s.place[p.name] = (x0 + i * pitch, 150, 0, 0)
            s.place[n.name] = (x0 + i * pitch, 290, 0, 0)
        y_top, y_bot = 70, 380
    ins, outs = _ports(s, c, 0, x0 + max(len(ns), len(ps)) * pitch, y_top, y_bot)
    ys = sorted({y for (_, y, _, _) in s.place.values()})
    for i, n in enumerate(ins):
        s.pins[n] = (x0 - 120, int(round(((ys[0] + ys[-1]) / 2 + (i - (len(ins) - 1) / 2) * 60) / G)) * G, "ipin", 0)
    for i, n in enumerate(outs):
        s.pins[n] = (x0 + max(len(ns), len(ps)) * pitch + 40, int(round(((ys[0] + ys[-1]) / 2 + i * 60) / G)) * G, "opin", 0)
    return s


def place_bitcell(c, info):
    """6T cell drawn the classic way: two inverters facing each other with their
    gates towards the middle (the cross coupling makes the familiar X), pass gates
    lying flat at the storage node height with their gates down on the word line,
    bit lines coming in from the top left and top right."""
    s = Sch(c.name, c)
    a, b = info["latch"]
    pg = {p["node"]: p for p in info["pass_gates"]}
    s.place[a["p"]] = (340, 140, 0, 1); s.place[a["n"]] = (340, 300, 0, 1)
    s.place[b["p"]] = (500, 140, 0, 0); s.place[b["n"]] = (500, 300, 0, 0)
    pl, pr = pg[a["out"]], pg[b["out"]]
    s.place[pl["dev"]] = (250, 240, 3, 0)        # lying flat, gate down
    s.place[pr["dev"]] = (590, 240, 1, 1)
    s.pins[pl["line"]] = (120, 60, "iopin", 3)
    s.pins[pr["line"]] = (720, 60, "iopin", 3)
    s.pins[info["wordline"]] = (120, 380, "ipin", 0)
    s.pins[RAIL_P] = (420, 40, "iopin", 3)
    s.pins[RAIL_N] = (420, 430, "iopin", 1)
    extra = [p for p in c.pins if p not in s.pins]
    for i, p in enumerate(extra):
        s.pins[p] = (820, 60 + i * 370, "iopin", 0)
    return s


def place_precharge(c, info):
    """Precharge: two pull-ups side by side under VDD, the equaliser lying flat
    between the bit lines, all three gates on PCHGB along the bottom."""
    s = Sch(c.name, c)
    lines = info["lines"]
    devs = {d.name: d for d in c.devices}
    pe = info["equalizer"]
    ups = [n for n in devs if n != pe]
    left = next(n for n in ups if lines[0] in (devs[n].d, devs[n].s))
    right = next(n for n in ups if n != left)
    s.place[left] = (220, 160, 0, 1)
    s.place[right] = (520, 160, 0, 0)
    s.place[pe] = (370, 300, 1, 0)
    s.pins[lines[0]] = (120, 60, "iopin", 3)
    s.pins[lines[1]] = (620, 60, "iopin", 3)
    s.pins[info["enable"]] = (120, 400, "ipin", 0)
    s.pins[RAIL_P] = (370, 40, "iopin", 3)
    extra = [p for p in c.pins if p not in s.pins]
    for i, p in enumerate(extra):
        s.pins[p] = (720, 60 + i * 300, "iopin", 0)
    return s


def place_sense_amp(c, info):
    """Latch sense amp, drawn the textbook way: the cross-coupled pair in the
    middle, the tail switch under it, the input switches above it on DL / DR,
    and an inverter on each side (output on sr, matching dummy on sl)."""
    s = Sch(c.name, c)
    a, b = info["latch"]                       # a drives sl, b drives sr
    s.place[a["p"]] = (360, 200, 0, 1); s.place[a["n"]] = (360, 340, 0, 1)
    s.place[b["p"]] = (540, 200, 0, 0); s.place[b["n"]] = (540, 340, 0, 0)
    others = info["others"]
    devs = {d.name: d for d in c.devices}
    tail = next(n for n in others if devs[n].kind == "nfet" and devs[n].g == info["enable"])
    ins = [n for n in others if devs[n].kind == "pfet" and devs[n].g == info["enable"]]
    il = next(n for n in ins if "sl" in (devs[n].d, devs[n].s))
    ir = next(n for n in ins if n != il)
    s.place[tail] = (450, 460, 0, 0)
    s.place[il] = (260, 100, 3, 0)
    s.place[ir] = (640, 100, 1, 1)
    rest = [n for n in others if n not in (tail, il, ir)]
    outp = [n for n in rest if devs[n].g == "sr"]
    dum = [n for n in rest if devs[n].g == "sl"]
    for n in outp:
        s.place[n] = (760, 200 if devs[n].kind == "pfet" else 340, 0, 0)
    for n in dum:
        s.place[n] = (140, 200 if devs[n].kind == "pfet" else 340, 0, 1)
    dl = next(t for t in (devs[il].d, devs[il].s) if t != "sl")
    dr = next(t for t in (devs[ir].d, devs[ir].s) if t != "sr")
    s.pins[dl] = (100, 40, "iopin", 3)
    s.pins[dr] = (840, 40, "iopin", 3)
    s.pins[info["enable"]] = (100, 540, "ipin", 0)
    out = next(devs[n].d for n in outp if devs[n].kind == "nfet")
    s.pins[out] = (900, 270, "opin", 0)
    s.pins[RAIL_P] = (450, 20, "iopin", 3)
    s.pins[RAIL_N] = (450, 600, "iopin", 1)
    extra = [p for p in c.pins if p not in s.pins]
    for i, p in enumerate(extra):
        s.pins[p] = (980, 60 + i * 400, "iopin", 0)
    return s


def draw(text_or_circuit):
    """Return (Sch, kind) for a netlist string or a parsed Circuit."""
    c = text_or_circuit if isinstance(text_or_circuit, N.Circuit) else list(N.parse(text_or_circuit).values())[0]
    kind, info = RC.classify(c)
    if kind == "bitcell":
        s = place_bitcell(c, info)
    elif kind == "inverter" or kind.startswith(("nand", "nor", "decoder_row")):
        s = place_gate(c, kind)
    elif kind == "precharge":
        s = place_precharge(c, info)
    elif kind == "sense_amp":
        s = place_sense_amp(c, info)
    else:
        raise ValueError(f"no schematic template for {kind}")
    s.bodies()
    nets = sorted({getattr(d, t) for d in c.devices for t in "dgs"} | set(s.pins),
                  key=lambda n: (n not in (RAIL_P, RAIL_N), n))
    s.route(nets)
    return s, kind


# ---- checking: Xschem writes the netlist, Netgen compares ----------------
def check(text, workdir, png=True):
    from . import verify as V
    os.makedirs(workdir, exist_ok=True)
    s, kind = draw(text)
    sch = os.path.join(workdir, s.name + ".sch")
    open(sch, "w").write(s.text())
    pdk = os.environ.get("PDK_ROOT", "/home/user/pdk")
    rc = f"{pdk}/sky130A/libs.tech/xschem/xschemrc"
    env = dict(os.environ, PDK_ROOT=pdk, PDK="sky130A")
    r = subprocess.run(["xschem", "--rcfile", rc, "-n", "-s", "-q", "-o", workdir, sch],
                       capture_output=True, text=True, env=env, timeout=120)
    warn = [l for l in (r.stdout + r.stderr).splitlines() if "open net" in l.lower() or "missing" in l.lower()]
    sp = os.path.join(workdir, s.name + ".spice")
    body = open(sp).read()
    body = body.replace("**.subckt", ".subckt").replace("**.ends", ".ends")
    body = re.sub(r"^\.end\s*$", "", body, flags=re.M)
    open(sp, "w").write(body)
    ref = os.path.join(workdir, s.name + "_src.spice"); open(ref, "w").write(text)
    l = V.netgen_lvs(sp, s.name, ref, s.name, workdir)
    if png:
        subprocess.run(["xvfb-run", "-a", "xschem", "--rcfile", rc, "--png", "--plotfile",
                        os.path.join(workdir, s.name + "_sch.png"), "-q", sch],
                       capture_output=True, env=env, timeout=120)
    return dict(cell=s.name, kind=kind, devices=len(s.place), wires=len(s.wires),
                labels=len(s.labels), warnings=warn, lvs=l["match"], sch=sch)
