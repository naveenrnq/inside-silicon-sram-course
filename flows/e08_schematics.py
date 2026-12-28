"""Episode 8: Python draws Xschem schematics like a designer, then Xschem and Netgen prove them.
Also draws the 'bad' style (devices on a grid, a label on every pin) for comparison."""
import json, os, subprocess, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sramgen import schem as S, cells as C, bitcell as B, netlist as N

OUT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "out", "e08")); os.makedirs(OUT, exist_ok=True)
res = []
for t in (C.inv(), C.nand(2), C.nor(2), C.nand(3), B.bitcell_spice()):
    r = S.check(t, OUT); res.append({k: v for k, v in r.items() if k != "sch"}); print(res[-1], flush=True)

# the style we do NOT want: a grid of devices with a name tag on every pin
c = list(N.parse(B.bitcell_spice()).values())[0]
s = S.Sch("sram6t_grid", c)
for i, d in enumerate(c.devices):
    x, y = 150 + (i % 3) * 200, 150 + (i // 3) * 200
    s.place[d.name] = (x, y, 0, 0)
    for t in "dgsb":
        px, py = s.pin_xy(d.name, t)
        s.labels.append((px, py, getattr(d, t), 0 if t != "g" else 0))
txt = s.text().replace(".subckt", "")
open(os.path.join(OUT, "sram6t_grid.sch"), "w").write(txt)
pdk = os.environ.get("PDK_ROOT", "/home/user/pdk")
subprocess.run(["xvfb-run", "-a", "xschem", "--rcfile", f"{pdk}/sky130A/libs.tech/xschem/xschemrc", "--png",
                "--plotfile", os.path.join(OUT, "sram6t_grid_sch.png"), "-q", os.path.join(OUT, "sram6t_grid.sch")],
               capture_output=True, env=dict(os.environ, PDK_ROOT=pdk, PDK="sky130A"), timeout=120)
json.dump(res, open(os.path.join(OUT, "results.json"), "w"), indent=1)
