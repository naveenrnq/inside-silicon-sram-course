"""Episode 4: break the generated inverter on purpose and watch Magic DRC catch it, then fix it."""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import gdstk
from sramgen import verify as V, layers as L

OUT = os.path.join(os.path.dirname(__file__), "..", "out", "e04"); os.makedirs(OUT, exist_ok=True)
src = os.path.join(os.path.dirname(__file__), "..", "out", "f02", "inv", "inv.gds")
res = {}
for tag, dx in (("bad", 0.0), ("good", 0.30)):
    lib = gdstk.read_gds(src)
    c = lib["inv"]
    (x0, y0), (x1, y1) = c.bounding_box()
    # a second poly line next to the gate: 0.15 wide, 0.06 um away (rule poly.2 needs 0.21)
    gates = [p for p in c.polygons if (p.layer, p.datatype) == L.DRAWING["poly"]]
    g = max(gates, key=lambda p: p.bounding_box()[1][1] - p.bounding_box()[0][1])
    (gx0, gy0), (gx1, gy1) = g.bounding_box()
    nx = gx0 - 0.06 - 0.15 - dx
    c.add(gdstk.rectangle((nx, 1.25), (nx + 0.15, 1.75), *L.DRAWING["poly"]))
    fn = os.path.join(OUT, f"inv_{tag}.gds"); lib.write_gds(fn)
    r = V.magic_drc(fn, "inv", OUT)
    res[tag] = r
    print(tag, r if not isinstance(r, dict) else {k: r[k] for k in r if k != "log"})
json.dump({k: (v if isinstance(v, (int, float)) else str(v)[:2000]) for k, v in res.items()}, open(os.path.join(OUT, "results.json"), "w"), indent=1)
