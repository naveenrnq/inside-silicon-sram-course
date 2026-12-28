"""Episode 3: size an inverter in SKY130 with ngspice.

1. Switching threshold VM against the PMOS width (NMOS fixed at 0.42 um).
2. Rise and fall delay driving four copies of itself (fan-out of 4).
Writes results.json and two plots in out/e03.
"""
import json, os, re, subprocess, sys
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

PDK = os.environ.get("PDK_ROOT", "/home/user/pdk")
LIB = f"{PDK}/sky130A/libs.tech/ngspice/sky130.lib.spice"
OUT = os.path.join(os.path.dirname(__file__), "..", "out", "e03"); os.makedirs(OUT, exist_ok=True)
WN = 0.42
WPS = [0.42, 0.63, 0.84, 1.05, 1.26, 1.68]

def inv(name, a, y, wp, wn=WN):
    return (f"X{name}p {y} {a} vdd vdd sky130_fd_pr__pfet_01v8 w={wp} l=0.15\n"
            f"X{name}n {y} {a} 0 0 sky130_fd_pr__nfet_01v8 w={wn} l=0.15\n")

def ngspice(deck, tag):
    p = os.path.join(OUT, tag + ".spice"); open(p, "w").write(deck)
    return subprocess.run(["ngspice", "-b", p], capture_output=True, text=True, cwd=OUT, timeout=600).stdout

def vtc(wp):
    deck = f"* VTC wp={wp}\n.lib {LIB} tt\nVDD vdd 0 1.8\nVIN a 0 0\n{inv('1', 'a', 'y', wp)}.control\ndc VIN 0 1.8 0.005\nwrdata {OUT}/vtc_{wp}.dat v(y)\nmeas dc vm when v(y)=v(a)\necho NV $&vm\n.endc\n.end\n"
    out = ngspice(deck, f"vtc_{wp}")
    vm = float(re.search(r"NV (\S+)", out).group(1))
    d = np.loadtxt(f"{OUT}/vtc_{wp}.dat")
    return vm, d[:, 0], d[:, 1]

def delay(wp):
    loads = "".join(inv(f"L{k}", "y", f"z{k}", wp) for k in range(4))
    deck = (f"* FO4 delay wp={wp}\n.lib {LIB} tt\nVDD vdd 0 1.8\n"
            f"VIN in 0 PULSE(0 1.8 0.2n 30p 30p 1n 2n)\n"
            + inv("D", "in", "a", wp) + inv("1", "a", "y", wp) + loads +
            ".control\ntran 1p 4n\n"
            "meas tran tf trig v(a) val=0.9 rise=1 targ v(y) val=0.9 fall=1\n"
            "meas tran tr trig v(a) val=0.9 fall=1 targ v(y) val=0.9 rise=1\n"
            "echo NV $&tf $&tr\n.endc\n.end\n")
    out = ngspice(deck, f"fo4_{wp}")
    tf, tr = (float(v) for v in re.search(r"NV (\S+) (\S+)", out).groups())
    return tf, tr

res = []
plt.style.use("dark_background")
fig, ax = plt.subplots(figsize=(10, 5.6), dpi=160)
fig.patch.set_facecolor("#08101e"); ax.set_facecolor("#08101e")
for wp in WPS:
    vm, x, y = vtc(wp)
    tf, tr = delay(wp)
    res.append(dict(wp=wp, ratio=round(wp / WN, 2), vm=round(vm, 3), tf_ps=round(tf * 1e12, 1), tr_ps=round(tr * 1e12, 1)))
    ax.plot(x, y, lw=2, label=f"Wp = {wp} um (VM {vm:.2f} V)")
ax.plot([0, 1.8], [0, 1.8], ls="--", color="#8899aa", lw=1)
ax.set_xlabel("input A (V)"); ax.set_ylabel("output Y (V)"); ax.set_title("SKY130 inverter, Wn = 0.42 um, L = 0.15 um, tt 27 C")
ax.legend(fontsize=9, frameon=False); ax.grid(alpha=0.15)
fig.tight_layout(); fig.savefig(os.path.join(OUT, "vtc.png"))

fig, ax = plt.subplots(figsize=(10, 5.6), dpi=160)
fig.patch.set_facecolor("#08101e"); ax.set_facecolor("#08101e")
r = [d["ratio"] for d in res]
ax.plot(r, [d["tf_ps"] for d in res], "o-", lw=2, label="fall delay")
ax.plot(r, [d["tr_ps"] for d in res], "o-", lw=2, label="rise delay")
ax.plot(r, [(d["tf_ps"] + d["tr_ps"]) / 2 for d in res], "o--", lw=2, label="average")
ax.set_xlabel("Wp / Wn"); ax.set_ylabel("delay (ps), fan-out of 4"); ax.set_title("Delay against the PMOS to NMOS width ratio")
ax.legend(frameon=False); ax.grid(alpha=0.15)
fig.tight_layout(); fig.savefig(os.path.join(OUT, "delay.png"))
json.dump(res, open(os.path.join(OUT, "results.json"), "w"), indent=1)
for d in res:
    print(d)
