"""Flow: the bank I/O slice (tristate bus driver per data bit) and a strip of them, DRC + LVS."""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import gdstk
from sramgen import chip as CH, periphery as P, verify as V
from sramgen.bank import _group_pin

OUT = "out/f08"; os.makedirs(OUT, exist_ok=True)
grp, gi = P.column_group(4)
x_din, x_dout = _group_pin(grp, "DIN")[1], _group_pin(grp, "DOUT")[1]
asm, info = CH.io_slice(gi["W"], x_din, x_dout)
print("slice", {k: v for k, v in info.items()})
lib = gdstk.Library(unit=1e-6, precision=1e-9); lib.add(asm.dw.cell)
g = os.path.join(OUT, "io_slice.gds"); lib.write_gds(g)
ref = os.path.join(OUT, "io_slice_ref.spice"); open(ref, "w").write(CH.io_slice_spice())
d = V.magic_drc(g, "io_slice", OUT); sp = V.magic_extract(g, "io_slice", OUT); l = V.netgen_lvs(sp, "io_slice", ref, "io_slice", OUT)
r = dict(slice=dict(W=info["W"], H=info["H"], failed=info["failed"], drc=d["count"], errors=d["errors"][:4], lvs=l["match"]))
# a strip of 3 abutted slices, hierarchical
top = gdstk.Cell("io_strip3")
for k in range(3):
    top.add(gdstk.Reference(asm.dw.cell, (k * info["W"], 0)))
lib2 = gdstk.Library(unit=1e-6, precision=1e-9); lib2.add(asm.dw.cell, top)
g2 = os.path.join(OUT, "io_strip3.gds"); lib2.write_gds(g2)
ref2 = os.path.join(OUT, "io_strip3_ref.spice")
open(ref2, "w").write(CH.io_slice_spice() + ".subckt io_strip3 " + " ".join(f"DIN{k} DOUT{k} BUS{k}" for k in range(3)) +
                     " EN ENB VDD GND\n" + "".join(f"X{k} DIN{k} DOUT{k} BUS{k} EN ENB VDD GND io_slice\n" for k in range(3)) + ".ends io_strip3\n")
d2 = V.magic_drc(g2, "io_strip3", OUT)
r["strip3"] = dict(drc=d2["count"], errors=d2["errors"][:4])
print(r)
json.dump(r, open(os.path.join(OUT, "results.json"), "w"), indent=1, default=str)
