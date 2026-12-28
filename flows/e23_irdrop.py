"""Episode 23: static IR drop of the power grid, from the chip's own geometry
(results.json written by flows/f11_chip.py). A resistor network is built from
the met3 trunks, the met4 rails of every bank row and the met5 straps; the
supply enters at the bottom end of every met5 strap and of the trunk (the pad
ring along the bottom edge, an assumption); the active bank draws its average
current spread over its met3 strap positions on its rails. Solved with numpy.

Sheet resistances (SKY130 typical): met3 0.047, met4 0.047, met5 0.0285 ohm/sq.
Via4 0.38 ohm per cut, two cuts per crossing."""
import json, os, sys
import numpy as np
R3, R4, R5, RV4 = 0.047, 0.047, 0.0285, 0.38 / 2

def solve(pg, i_bank, active, use_m5=True, net="VDD"):
    nodes = {}
    def nid(key):
        if key not in nodes:
            nodes[key] = len(nodes)
        return nodes[key]
    edges = []          # (a, b, R)
    rails = [r for r in pg["rails"] if r["net"] == net]
    xs_tr = pg["trunk_x"][net]
    straps = [x for n, x in pg["straps5"] if n == net] if use_m5 else []
    banks = pg["banks"]
    # points along every rail: trunk, straps, bank strap taps
    for rl in rails:
        y = (rl["y0"] + rl["y1"]) / 2; w = rl["y1"] - rl["y0"]
        pts = {xs_tr}
        pts |= set(x for x in straps)
        for b in banks:
            if b["row"] == rl["row"]:
                pts |= set(b["straps"])
        pts = sorted(pts)
        for a, b2 in zip(pts, pts[1:]):
            edges.append((nid(("r", rl["row"], rl["which"], a)), nid(("r", rl["row"], rl["which"], b2)), R4 * (b2 - a) / w))
        rl["pts"] = pts; rl["y"] = y
    # trunk: vertical met3, joined to each rail's trunk point
    ys = sorted(set([pg["y_lo"]] + [rl["y"] for rl in rails]))
    for a, b2 in zip(ys, ys[1:]):
        edges.append((nid(("t", a)), nid(("t", b2)), R3 * (b2 - a) / pg["trunk_w"]))
    for rl in rails:
        edges.append((nid(("t", rl["y"])), nid(("r", rl["row"], rl["which"], xs_tr)), 0.05))
    # met5 straps
    for x in straps:
        yy = sorted(set([pg["y_lo"]] + [rl["y"] for rl in rails]))
        for a, b2 in zip(yy, yy[1:]):
            edges.append((nid(("s", x, a)), nid(("s", x, b2)), R5 * (b2 - a) / pg["m5_w"]))
        for rl in rails:
            edges.append((nid(("s", x, rl["y"])), nid(("r", rl["row"], rl["which"], x)), RV4))
    # supply nodes (ideal) at the bottom: trunk and every strap
    sup = [nid(("t", pg["y_lo"]))] + [nid(("s", x, pg["y_lo"])) for x in straps]
    # loads: the active bank's taps on its rails, current split evenly
    b = active
    taps = [(rl, x) for rl in rails if rl["row"] == b["row"] for x in b["straps"]]
    n = len(nodes)
    G = np.zeros((n, n)); I = np.zeros(n)
    for a, b2, r in edges:
        g = 1.0 / max(r, 1e-6)
        G[a, a] += g; G[b2, b2] += g; G[a, b2] -= g; G[b2, a] -= g
    for rl, x in taps:
        I[nodes[("r", rl["row"], rl["which"], x)]] -= i_bank / len(taps)
    # fix supply nodes at 0 V drop: drop V = solve on the free nodes
    free = [k for k in range(n) if k not in set(sup)]
    V = np.zeros(n)
    V[free] = np.linalg.solve(G[np.ix_(free, free)], I[free])
    drops = [-V[nodes[("r", rl["row"], rl["which"], x)]] for rl, x in taps]
    solve.last = [(x, rl["y"], -V[nodes[("r", rl["row"], rl["which"], x)]]) for rl in rails for x in rl["pts"]]
    return max(drops), float(np.mean(drops))

if __name__ == "__main__":
    path = sys.argv[1]; i_bank = float(sys.argv[2]) if len(sys.argv) > 2 else 15e-3
    R = json.load(open(path)); pg = R["pg"]
    # worst bank: the one farthest from the supply (top row, rightmost column)
    far = max(pg["banks"], key=lambda b: (b["row"], b["col"]))
    near = min(pg["banks"], key=lambda b: (b["row"], b["col"]))
    out = {}
    for tag, m5 in (("trunk_only", False), ("with_met5", True)):
        for bname, b in (("far_bank", far), ("near_bank", near)):
            mx, mean = solve(pg, i_bank, b, m5)
            out[f"{tag}_{bname}"] = dict(max_drop_mv=round(mx * 1000, 1), mean_drop_mv=round(mean * 1000, 1))
    out["i_bank_ma"] = i_bank * 1000
    print(json.dumps(out, indent=1))
    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle
    plt.style.use("dark_background"); BG = "#08101e"
    f, ax = plt.subplots(1, 2, figsize=(14, 7), dpi=150); f.patch.set_facecolor(BG)
    rows_y = {}
    for rl in pg["rails"]:
        rows_y.setdefault(rl["row"], []).append((rl["y0"] + rl["y1"]) / 2)
    for a, (tag, m5) in zip(ax, (("met3 trunk only", False), ("with met5 straps", True))):
        solve(pg, i_bank, far, m5); pts = solve.last
        for b in pg["banks"]:
            ys = rows_y[b["row"]]
            a.add_patch(Rectangle((b["x0"], min(ys)), b["x1"] - b["x0"], max(ys) - min(ys), fill=False,
                                  ec="#94a3b8", lw=1.2, alpha=0.6))
        sc = a.scatter([p[0] for p in pts], [p[1] for p in pts], c=[p[2] * 1000 for p in pts], s=22, cmap="viridis", vmin=0)
        f.colorbar(sc, ax=a, label="VDD drop (mV)", shrink=0.8)
        a.set_facecolor(BG); a.set_title(f"{tag}: worst {max(p[2] for p in pts)*1000:.1f} mV"); a.set_xlabel("x (um)"); a.set_ylabel("y (um)")
        a.set_aspect("equal", adjustable="datalim")
    f.suptitle(f"Static VDD drop on the bank rails, {i_bank*1000:g} mA into the farthest bank (outlined: banks)", fontsize=15)
    f.tight_layout()
    f.savefig(os.path.join(os.path.dirname(path), "irdrop.png"), facecolor=BG)
    json.dump(out, open(os.path.join(os.path.dirname(path), "irdrop.json"), "w"), indent=1)
