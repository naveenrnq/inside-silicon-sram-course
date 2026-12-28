"""Episode 11: the bit line. Precharge time versus precharge width and column
height, and how fast a read splits the bit lines. Schematic cells plus the
wire capacitance Magic extracted from our array (0.34 fF per cell per bit line)."""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sramgen import cells as C, fastlib, verify as V
OUT = "out/e11"; os.makedirs(OUT, exist_ok=True)
CW = 0.34e-15                     # extracted bit line wire cap per cell

def bitcell_sub():
    t = open("out/f06_32x32/bank_32x32_ref.spice").read()
    import re
    return re.search(r"\.subckt sram6t .*?\.ends sram6t", t, re.S).group(0) + "\n"

def column(rows, wpc, mode):
    lib = fastlib.build("tt")
    L = ["* column", f".include {lib}", bitcell_sub(), C.precharge(w=wpc), "VDD VDD 0 1.8"]
    # row 0 is the accessed cell, holding Q = 0 (pulls BL down on a read)
    for r in range(rows):
        wl = "WL" if r == 0 else "0"
        L.append(f"Xc{r} BL BLB {wl} VDD GND VDD GND sram6t")
    L.append(f"CBL BL 0 {rows * CW:.4e}"); L.append(f"CBLB BLB 0 {rows * CW:.4e}")
    L.append("Xpc BL BLB PCHGB VDD precharge")
    if mode == "pre":     # bit lines start after a write: BL at 0, BLB at 1.8
        L += ["VP PCHGB 0 PWL(0 1.8 1n 1.8 1.05n 0)", "VW WL 0 0",
              ".ic v(BL)=0 v(BLB)=1.8", ".control", "tran 5p 20n uic", "let dif = v(BLB) - v(BL)",
              "meas tran t17 when v(BL)=1.7 rise=1", "meas tran teq when dif=0.01 fall=1",
              "echo NV t17 $&t17", "echo NV teq $&teq", ".endc", ".end"]
    else:                 # read: precharged, then the word line rises at 1 ns
        L += ["VP PCHGB 0 1.8", "VW WL 0 PWL(0 0 1n 0 1.05n 1.8)",
              ".ic v(BL)=1.8 v(BLB)=1.8 v(xc0.q)=0 v(xc0.qb)=1.8", ".control", "tran 2p 4n uic", "let dif = v(BLB) - v(BL)",
              "meas tran t100 when dif=0.1 rise=1", "meas tran t200 when dif=0.2 rise=1",
              "echo NV t100 $&t100", "echo NV t200 $&t200", ".endc", ".end"]
    return "\n".join(L) + "\n"

R = {"precharge": [], "split": []}
for rows in (32, 128, 512):
    for w in (0.42, 0.64, 1.0):
        out = V.ngspice(column(rows, w, "pre"), OUT, f"pre_{rows}_{w}")
        v = V.parse_nv(out)
        R["precharge"].append(dict(rows=rows, w=w, t17_ps=round((v["t17"] - 1.025e-9) * 1e12, 1),
                                   teq_ps=round((v["teq"] - 1.025e-9) * 1e12, 1)))
        print(R["precharge"][-1], flush=True)
    out = V.ngspice(column(rows, 0.64, "read"), OUT, f"read_{rows}")
    v = V.parse_nv(out)
    R["split"].append(dict(rows=rows, cbl_ff=round(rows * CW * 1e15, 1),
                           t100_ps=round((v["t100"] - 1.025e-9) * 1e12, 1), t200_ps=round((v["t200"] - 1.025e-9) * 1e12, 1)))
    print(R["split"][-1], flush=True)
json.dump(R, open(f"{OUT}/results.json", "w"), indent=1)
