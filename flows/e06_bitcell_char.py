"""Episodes 6 and 7: size and characterise the 6T bitcell with ngspice.

  sizing   : read SNM and write margin while the pass gate length and the
             pull up width change (cell ratio and pull up ratio)
  butterfly: hold and read curves for the chosen size (plot)
  corners  : tt ss ff sf fs at -40, 27 and 125 C
  monte    : tt_mm (local mismatch), N runs, read SNM and write margin
Results: out/e06/results.json and plots.
"""
import json, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from sramgen import sim as S
from sramgen.bitcell import BitcellSize, bitcell_spice

OUT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "out", "e06")); os.makedirs(OUT, exist_ok=True)
what = sys.argv[1:] or ["sizing", "butterfly", "corners", "monte"]
R = json.load(open(f"{OUT}/results.json")) if os.path.exists(f"{OUT}/results.json") else {}
BG = "#08101e"

def dark():
    plt.style.use("dark_background")
    f, a = plt.subplots(figsize=(10, 5.6), dpi=160); f.patch.set_facecolor(BG); a.set_facecolor(BG); a.grid(alpha=0.15)
    return f, a

def char(sz, corner="tt", temp=27, tag=""):
    t = bitcell_spice(sz)
    h = S.butterfly(t, "sram6t", "hold", corner, temp, OUT, tag)
    r = S.butterfly(t, "sram6t", "read", corner, temp, OUT, tag)
    wm = S.write_margin(t, "sram6t", corner, temp, OUT, tag)
    ir = S.read_current(t, "sram6t", corner, temp, OUT, tag)
    return dict(hold_snm=round(h["snm"], 3), read_snm=round(r["snm"], 3), wm=round(wm, 3) if wm else None,
                iread_ua=round(ir * 1e6, 1) if ir else None), h, r

if "sizing" in what:
    rows = []
    for lpg in (0.15, 0.20, 0.25, 0.30, 0.35):
        sz = BitcellSize(l_pg=lpg)
        m, _, _ = char(sz, tag=f"_lpg{lpg}")
        rows.append(dict(l_pg=lpg, wp=sz.wp, **m)); print(rows[-1], flush=True)
    for wp in (0.42, 0.55, 0.70):
        sz = BitcellSize(wp=wp)
        m, _, _ = char(sz, tag=f"_wp{wp}")
        rows.append(dict(l_pg=sz.l_pg, wp=wp, **m)); print(rows[-1], flush=True)
    R["sizing"] = rows
    f, a = dark()
    L = [r for r in rows if r["wp"] == 0.42]
    x = [r["l_pg"] for r in L]
    a.plot(x, [r["read_snm"] for r in L], "o-", lw=2, label="read SNM")
    a.plot(x, [r["wm"] for r in L], "o-", lw=2, label="write margin")
    a.plot(x, [r["iread_ua"] / 1000 for r in L], "o--", lw=2, label="read current (mA)")
    a.axvline(0.25, ls=":", color="#ffb833"); a.text(0.252, 0.05, "our choice", color="#ffb833")
    a.set_xlabel("pass gate length (um), all NMOS 0.55 um wide"); a.set_ylabel("V  (and mA)")
    a.set_title("A weaker pass gate: safer reads, harder writes, less read current"); a.legend(frameon=False)
    f.tight_layout(); f.savefig(f"{OUT}/sizing.png")

if "butterfly" in what:
    sz = BitcellSize()
    m, h, r = char(sz, tag="_final")
    R["final"] = m; print("final", m, flush=True)
    for d, mode in ((h, "hold"), (r, "read")):
        f, a = dark()
        a.plot(d["v"], d["qa"], lw=2.2, color="#40d9ff", label="inverter A")
        a.plot(d["qb"], d["v"], lw=2.2, color="#ffb833", label="inverter B (mirrored)")
        a.set_xlim(0, 1.8); a.set_ylim(0, 1.8); a.set_aspect("equal")
        a.set_xlabel("Q (V)"); a.set_ylabel("QB (V)")
        a.set_title(f"{mode} butterfly, SNM = {d['snm'] * 1000:.0f} mV (tt, 27 C)")
        a.legend(frameon=False, loc="upper right"); f.tight_layout(); f.savefig(f"{OUT}/butterfly_{mode}.png")

if "corners" in what:
    rows = []
    for c in ("tt", "ss", "ff", "sf", "fs"):
        for T in (-40, 27, 125):
            m, _, _ = char(BitcellSize(), c, T, tag=f"_{c}{T}")
            rows.append(dict(corner=c, temp=T, **m)); print(rows[-1], flush=True)
    R["corners"] = rows

if "monte" in what:
    N = int(os.environ.get("MC_N", "200"))
    t = bitcell_spice(BitcellSize())
    snm, wms = [], []
    t0 = time.time()
    for k in range(N):
        # each run gets its own seed, so every transistor gets new random mismatch
        tk = t.replace(".subckt sram6t", f".option seed={k + 1}\n.subckt sram6t", 1)
        r = S.butterfly(tk, "sram6t", "read", "tt_mm", 27, OUT, f"_mc{k}")
        w = S.write_margin(tk, "sram6t", "tt_mm", 27, OUT, f"_mc{k}")
        snm.append(r["snm"]); wms.append(w)
        for fn in (f"bfly_read_tt_mm_27_mc{k}", f"wm_tt_mm_27_mc{k}"):
            for ext in (".spice", ".txt", "_out.txt", ".log"):
                p = os.path.join(OUT, fn + ext)
                if os.path.exists(p): os.remove(p)
    snm, wms = np.array(snm), np.array([w for w in wms if w is not None])
    R["monte"] = dict(n=N, read_snm_mean=round(float(snm.mean()), 4), read_snm_std=round(float(snm.std()), 4),
                      read_snm_min=round(float(snm.min()), 4), wm_mean=round(float(wms.mean()), 4),
                      wm_std=round(float(wms.std()), 4), wm_min=round(float(wms.min()), 4),
                      seconds=round(time.time() - t0, 1), unique_snm=int(len(set(np.round(snm, 5)))))
    print(R["monte"], flush=True)
    f, a = dark()
    a.hist(snm * 1000, bins=25, color="#40d9ff", alpha=0.85)
    mu, sd = snm.mean() * 1000, snm.std() * 1000
    a.axvline(mu, color="#ffb833"); a.axvline(mu - 6 * sd, color="#ff5c55", ls="--")
    a.text(mu - 6 * sd + 2, a.get_ylim()[1] * 0.85, "mean - 6 sigma", color="#ff5c55")
    a.set_xlabel("read SNM (mV)"); a.set_ylabel("runs")
    a.set_title(f"Monte Carlo, local mismatch (tt_mm), {N} runs: mean {mu:.0f} mV, sigma {sd:.1f} mV")
    f.tight_layout(); f.savefig(f"{OUT}/monte_snm.png")

json.dump(R, open(f"{OUT}/results.json", "w"), indent=1)
