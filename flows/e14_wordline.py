"""Episode 14: word line driver sizing. Row NAND + sized inverter driving a
word line of N cells (two pass gates each, plus 1.015 fF of extracted wire per
cell). Delay from the last decoder input rising to WL at 50 %, and the WL
10-90 % rise time at the far end, for driver sizes and row lengths."""
import json, os, re, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sramgen import cells as C, fastlib, verify as V
OUT = "out/e14"; os.makedirs(OUT, exist_ok=True)
CWL = 1.015e-15          # extracted WL wire cap per cell (32.47 fF / 32)
RWL = 2.0                # WL poly/li1+met1 resistance per cell, ohm (rough, met1 strapped)

def deck(cols, scale):
    bc = re.search(r"\.subckt sram6t .*?\.ends sram6t", open("out/f06_32x32/bank_32x32_ref.spice").read(), re.S).group(0)
    row = C.decoder_row(2, name="drow", wn_drv=round(1.04 * scale, 3), wp_drv=round(2.52 * scale, 3))
    L = ["* wl", f".include {fastlib.build('tt')}", bc, row, "VDD VDD 0 1.8",
         "VA A 0 1.8", "VB B 0 PWL(0 0 1n 0 1.05n 1.8)", "Xd A B wl0 VDD GND drow"]
    # distributed word line: one RC section per cell
    for c in range(cols):
        L.append(f"R{c} wl{c} wl{c+1} {RWL}")
        L.append(f"C{c} wl{c+1} 0 {CWL:.4e}")
        L.append(f"Xc{c} bl{c} blb{c} wl{c+1} VDD GND VDD GND sram6t")
        L.append(f"Vb{c} bl{c} 0 1.8"); L.append(f"Vbb{c} blb{c} 0 1.8")
    far = f"wl{cols}"
    L += [".control", "tran 2p 4n",
          f"meas tran td trig v(B) val=0.9 rise=1 targ v({far}) val=0.9 rise=1",
          f"meas tran t10 when v({far})=0.18 rise=1", f"meas tran t90 when v({far})=1.62 rise=1",
          "echo NV td $&td", "echo NV t10 $&t10", "echo NV t90 $&t90", ".endc", ".end"]
    return "\n".join(L) + "\n"

R = []
for cols in (32, 64, 128):
    for scale in (0.5, 1.0, 2.0, 4.0):
        v = V.parse_nv(V.ngspice(deck(cols, scale), OUT, f"wl_{cols}_{scale}"))
        r = dict(cols=cols, scale=scale, wn=round(1.04 * scale, 2), wp=round(2.52 * scale, 2),
                 delay_ps=round(v["td"] * 1e12, 1), rise_ps=round((v["t90"] - v["t10"]) * 1e12, 1))
        R.append(r); print(r, flush=True)
json.dump(R, open(f"{OUT}/results.json", "w"), indent=1)
