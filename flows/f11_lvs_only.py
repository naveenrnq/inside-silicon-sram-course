"""Resume the chip flow at extraction + hierarchical LVS (after an interrupted run).
usage: f11_lvs_only.py rows cols nbx nby"""
import json, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sramgen import verify as V
rows, cols, nbx, nby = [int(x) for x in sys.argv[1:5]]
out = f"out/f11_{nbx}x{nby}x{rows}x{cols}"; name = f"sram_{nbx}x{nby}x{rows}x{cols}"
R = json.load(open(os.path.join(out, "results.json")))
gds = os.path.join(out, name + ".gds"); refp = os.path.join(out, name + "_ref.spice")
t = time.time(); sp = V.magic_extract(gds, name, out); R["extract_s"] = round(time.time() - t, 1)
l = V.netgen_lvs(sp, name, refp, name, out); R.update(lvs=l["match"], lvs_s=l["seconds"])
json.dump(R, open(os.path.join(out, "results.json"), "w"), indent=1, default=str)
print("extract", R["extract_s"], "lvs", l["match"], l["seconds"], flush=True)
