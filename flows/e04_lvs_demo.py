"""Episode 4: cut the output wire of the inverter and watch LVS fail, while DRC still passes."""
import os, sys, shutil
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import gdstk
from sramgen import verify as V, layers as L

OUT = os.path.join(os.path.dirname(__file__), "..", "out", "e04"); os.makedirs(OUT, exist_ok=True)
base = os.path.join(os.path.dirname(__file__), "..", "out", "f02", "inv")
lib = gdstk.read_gds(os.path.join(base, "inv.gds"))
c = lib["inv"]
li = [p for p in c.polygons if (p.layer, p.datatype) == L.DRAWING["li1"]]
tall = max(li, key=lambda p: p.bounding_box()[1][1] - p.bounding_box()[0][1])   # the drain strap, output Y
(x0, y0), (x1, y1) = tall.bounding_box()
c.remove(tall)
mid = (y0 + y1) / 2
c.add(gdstk.rectangle((x0, y0), (x1, mid - 0.2), *L.DRAWING["li1"]))   # leave a 0.4 um gap in the middle
c.add(gdstk.rectangle((x0, mid + 0.2), (x1, y1), *L.DRAWING["li1"]))
fn = os.path.join(OUT, "inv_open.gds"); lib.write_gds(fn)
d = V.magic_drc(fn, "inv", OUT)
sp = V.magic_extract(fn, "inv", OUT)
shutil.copy(os.path.join(base, "inv_ref.spice"), os.path.join(OUT, "inv_ref.spice"))
l = V.netgen_lvs(sp, "inv", os.path.join(OUT, "inv_ref.spice"), "inv", OUT)
print("DRC", d["count"], "LVS match", l["match"])
print(l["summary"])
print(open(sp).read())
