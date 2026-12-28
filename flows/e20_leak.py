"""Episode 20: standby leakage of the 1 Kb bank (schematic), CLK low
(precharge on, word lines off), at 27 C and 125 C."""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
from sramgen import fastlib, verify as V
import f07_banksim as F
OUT = "out/e20"; os.makedirs(OUT, exist_ok=True)
p = os.path.abspath("out/f06_32x32/bank_32x32_ref.spice")
ports = F.ports_of(p, "bank_32x32")
R = {}
for temp in (27, 125):
    L = ["* leak", f".include {fastlib.build('tt')}", f".include {p}", f".temp {temp}", "VDD VDD 0 1.8"]
    for q in ports:
        if q in ("VDD", "GND") or q.startswith("DOUT"):
            continue
        L.append(f"V{q} {q} 0 0")
    L.append("XBANK " + " ".join(ports) + " bank_32x32")
    # every cell starts in a defined state (an .op would find metastable cells
    # with both inverters half on, which draws milliamps that never exist)
    ics = [f"v(xbank.xarr.x{r}_{c}.q)={1.8 * ((r + c) % 2)} v(xbank.xarr.x{r}_{c}.qb)={1.8 * (1 - (r + c) % 2)}"
           for r in range(32) for c in range(32)]
    L += [".ic " + " ".join(ics[i:i+8]) for i in range(0, len(ics), 8)]
    L += [".control", "tran 50p 30n", "meas tran il avg i(VDD) from=25n to=30n",
          "let ileak = -il", "echo NV ileak $&ileak", ".endc", ".end"]
    v = V.parse_nv(V.ngspice("\n".join(L) + "\n", OUT, f"leak_{temp}"))
    R[temp] = dict(i_ua=round(v["ileak"] * 1e6, 2), p_uw=round(v["ileak"] * 1.8 * 1e6, 2))
    print(temp, R[temp], flush=True)
json.dump(R, open(f"{OUT}/leak.json", "w"), indent=1)
