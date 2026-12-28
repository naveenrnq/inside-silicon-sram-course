"""Pictures for the video episodes, all made from our own generated GDS (dark theme)."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import gdstk
from sramgen import render_dark as RD
from sramgen.bitcell import bitcell
from sramgen.array import bitcell_array

OUT = sys.argv[1] if len(sys.argv) > 1 else "/home/user/nv_course/episodes/assets"
os.makedirs(OUT, exist_ok=True)
tmp = os.path.join(OUT, "_gds"); os.makedirs(tmp, exist_ok=True)

def save_cell_lib(res, fn):
    lib = res[0] if isinstance(res, tuple) else res
    if isinstance(lib, gdstk.Cell):
        L = gdstk.Library(unit=1e-6, precision=1e-9); L.add(lib, *lib.dependencies(True)); lib = L
    lib.write_gds(fn); return fn

bc = bitcell()
g = save_cell_lib(bc, os.path.join(tmp, "sram6t.gds"))
RD.render(g, os.path.join(OUT, "bitcell.png"), size=(1600, 900), labels=True)
alib, aname, ainfo = bitcell_array(8, 8, strap_every=4)
alib.write_gds(os.path.join(tmp, "array_8x8.gds"))
RD.render(os.path.join(tmp, "array_8x8.gds"), os.path.join(OUT, "array_8x8.png"), cell=aname, size=(1600, 900))
for f, n in (("out/f06_32x32/bank_32x32.gds", "bank_1kb.png"), ("out/f06_64x64/bank_64x64.gds", "bank_4kb.png")):
    if os.path.exists(f):
        RD.render(f, os.path.join(OUT, n), size=(1600, 900))
print("ok", sorted(os.listdir(OUT)))
