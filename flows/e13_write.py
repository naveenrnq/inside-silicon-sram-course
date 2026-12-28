"""Episode 13: the write path. Write driver -> data lines -> column mux ->
bit lines -> cell. Time from WEN rising until the cell flips, for column
heights 32 / 128 / 512 and write driver widths. Schematic plus extracted
bit line wire cap (0.34 fF per cell)."""
import json, os, re, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sramgen import cells as C, fastlib, verify as V
OUT = "out/e13"; os.makedirs(OUT, exist_ok=True)
CW = 0.34e-15

def wd(w):
    return C._sub(f"wd{str(w).replace('.', 'p')}", ["DIN", "WEN", "DL", "DR", "VDD", "GND"], [
        C._n("NI", "dinb", "DIN", "GND", 0.52), C._p("PI", "dinb", "DIN", "VDD", 0.84),
        C._n("WL1", "DL", "WEN", "a", w), C._n("WL2", "a", "dinb", "GND", w),
        C._n("WR1", "DR", "WEN", "b", w), C._n("WR2", "b", "DIN", "GND", w)])

def deck(rows, w):
    bc = re.search(r"\.subckt sram6t .*?\.ends sram6t", open("out/f06_32x32/bank_32x32_ref.spice").read(), re.S).group(0)
    L = ["* write", f".include {fastlib.build('tt')}", bc, C.colmux(), wd(w), "VDD VDD 0 1.8"]
    for r in range(rows):
        L.append(f"Xc{r} BL BLB {'WL' if r == 0 else '0'} VDD GND VDD GND sram6t")
    L += [f"CBL BL 0 {rows * CW:.4e}", f"CBLB BLB 0 {rows * CW:.4e}",
          "Xmx BL BLB SEL DL DR GND colmux", "VSEL SEL 0 1.8",
          f"Xwd DIN WEN DL DR VDD GND wd{str(w).replace('.', 'p')}",
          "VDIN DIN 0 1.8",                       # write a 1: Q to 1.8, QB to 0
          "VWL WL 0 PWL(0 0 1n 0 1.05n 1.8)", "VWEN WEN 0 PWL(0 0 1n 0 1.05n 1.8)",
          ".ic v(BL)=1.8 v(BLB)=1.8 v(DL)=1.8 v(DR)=1.8 v(xc0.q)=0 v(xc0.qb)=1.8",
          ".control", "tran 2p 8n uic",
          "meas tran tw when v(xc0.q)=0.9 rise=1", "meas tran tb when v(BLB)=0.9 fall=1",
          "echo NV tw $&tw", "echo NV tb $&tb", ".endc", ".end"]
    return "\n".join(L) + "\n"

R = []
for rows in (32, 128, 512):
    for w in (0.42, 0.64, 1.0):
        v = V.parse_nv(V.ngspice(deck(rows, w), OUT, f"w_{rows}_{w}"))
        r = dict(rows=rows, w=w, t_flip_ps=round((v["tw"] - 1.025e-9) * 1e12, 1) if isinstance(v.get("tw"), float) else None,
                 t_blb_half_ps=round((v["tb"] - 1.025e-9) * 1e12, 1) if isinstance(v.get("tb"), float) else None)
        R.append(r); print(r, flush=True)
json.dump(R, open(f"{OUT}/results.json", "w"), indent=1)
