"""Episode 25: post-layout simulation of the 64 Kb bank's critical path.
Netlist: Magic PEX of path_512x4 (a real 512-row bank layout with one column group,
x2 word line drivers, the 64 Kb control and decoders). The other 124 columns of a
512 x 128 bank are added as load:
  - on every word line we access: 124 more bitcells (schematic) and 124 x 1.015 fF of
    extracted word line wire per cell (episode 14);
  - on PCHGB, SAE, WEN and SEL0-3: 31 more extracted column groups, each with its
    bit lines loaded by 174 fF (the extracted 512-row bit line, episode 11).
Our extraction is capacitance only (no wire resistance), like every post-layout run here.
Inputs change 1 ns after the clock's falling edge (the hold time, episode 20)."""
import json, os, re, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
from sramgen import simbank as S
import f07_banksim as F7
D = "out/e25_path"; top = os.environ.get("NV_PATH", "path_512x4")
rows = int(os.environ.get("NV_ROWS", "512")); cols = int(os.environ.get("NV_COLS", "128"))
xcols = cols - 4; xgroups = cols // 4 - 1
corner = sys.argv[1] if len(sys.argv) > 1 else "tt"; temp = int(sys.argv[2]) if len(sys.argv) > 2 else 27
pex = open(f"{D}/{top}_pex.spice").read()
ref = open(f"{D}/{top}_ref.spice").read()
cell = re.search(r"\.subckt sram6t .*?\.ends sram6t", ref, re.S).group(0).replace("sram6t", "cellx")
# accesses: far rows from the column group (row 511 is at the top) and row 0, column 3 and 0
R1 = rows - 1
ops = [("W", R1 * 4 + 3, 0), ("W", (R1 - 1) * 4 + 3, 1), ("W", 0 * 4 + 0, 1), ("W", R1 * 4 + 0, 1),
       ("R", R1 * 4 + 3, 0), ("R", (R1 - 1) * 4 + 3, 1), ("R", 0 * 4 + 0, 1), ("R", R1 * 4 + 0, 1)]
acc_rows = sorted({a >> 2 for _, a, _ in ops})
ext = [f"* ---- load of the other 124 columns (see the header of flows/e25_pathsim.py)"]
for r in acc_rows:
    wl = f"array_{rows}x4_0/WL{r}"
    for k in range(xcols):
        ext.append(f"Xld{r}_{k} VDD VDD {wl} VDD GND VDD GND cellx")
    ext.append(f"Cwl{r} {wl} GND {xcols * 1.015:.2f}f")
# the extracted column group: its name and port order come from the PEX netlist
m = re.search(r"^\.subckt (colgroup\S*) (.*?)\n(?!\+)", pex, re.M | re.S)
gname, gports = m.group(1), m.group(2).replace("\n+", " ").split()
def gnet(p, g):
    if p.startswith("BL") or p.startswith("BR"):
        return f"x{p[:2].lower()}{g}_{p[2:]}"
    if p.startswith("SEL"):
        return f"coldec_0/{p}"
    return {"PCHGB": "control_0/PCHGB", "SAE": "control_0/SAE", "WEN": "control_0/WEN", "DIN": "GND",
            "DOUT": f"xdo{g}", "VDD": "VDD", "GND": "GND"}.get(p, f"xg{g}_{p.replace('#', '').replace('/', '_')}")
for g in range(xgroups):
    ext.append(f"Xg{g} " + " ".join(gnet(p, g) for p in gports) + f" {gname}")
    for i in range(4):
        cbl = 174.0 * rows / 512          # extracted bit line, scaled by height (episode 11)
        ext += [f"Cbl{g}_{i} xbl{g}_{i} GND {cbl:.1f}f", f"Cbr{g}_{i} xbr{g}_{i} GND {cbl:.1f}f"]
    ext.append(f"Cdo{g} xdo{g} GND 10f")
i = pex.rindex(".ends")              # the top cell is the last subcircuit
net = pex[:i] + "\n".join(ext) + "\n" + pex[i:] + "\n" + cell + "\n"
path = f"{D}/{top}_crit.spice"; open(path, "w").write(net)
ports = F7.ports_of(path, top)
t = time.time()
NODES = ["xbank.control_0/pchgb", "xbank.control_0/sae", "xbank.control_0/wen", "xbank.pg3g_0_0/en",
         f"xbank.array_{rows}x4_0/wl{rows - 1}", f"xbank.array_{rows}x4_0/wl{rows - 2}", f"xbank.array_{rows}x4_0/bl3", f"xbank.array_{rows}x4_0/blb3",
         "xbank.coldec_0/sel3", "DOUT0", "DIN0", "WE"]
PER = float(os.environ.get("NV_PERIOD", "10e-9")); tag = "" if PER == 10e-9 else f"_p{int(round(PER * 1e9))}"
res, log = S.run(path, top, ports, rows, 1, ops, D, f"crit_{top}_{corner}_{temp}{tag}", period=PER, corner=corner, temp=temp,
                 t_in=1e-9, extra=[f"v({n})" for n in NODES], wrfile=f"wave_{top}_{corner}_{temp}{tag}.txt")
open(f"{D}/wave_{top}_{corner}_{temp}{tag}_nodes.txt", "w").write("\n".join(["CLK"] + NODES) + "\n")
r = dict(corner=corner, temp=temp, sim_s=round(time.time() - t), reads=res, all_ok=all(x["ok"] for x in res),
         energy=S.run.energy_pj, extra_cells=xcols * len(acc_rows), extra_groups=xgroups)
print(json.dumps(r, indent=1))
json.dump(r, open(f"{D}/crit_{top}_{corner}_{temp}{tag}.json", "w"), indent=1)
