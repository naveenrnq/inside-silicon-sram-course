"""Flow: bitcell + strap + small array, DRC and hierarchical LVS."""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sramgen.array import bitcell_array, array_spice
from sramgen.bitcell import bitcell_spice
from sramgen import verify as V

def run(rows=4, cols=4, strap_every=4, out=None):
    out = out or f"out/f01_{rows}x{cols}"
    os.makedirs(out, exist_ok=True)
    lib, top, info = bitcell_array(rows, cols, strap_every)
    gds = os.path.join(out, top + ".gds")
    lib.write_gds(gds)
    drc = V.magic_drc(gds, top, out)
    sp = V.magic_extract(gds, top, out)
    ref = os.path.join(out, top + "_ref.spice")
    open(ref, "w").write(bitcell_spice() + array_spice(rows, cols, top))
    lvs = V.netgen_lvs(sp, top, ref, top, out)
    res = dict(cell=top, bitcell_area=info["area"],
               array_W=info["W"], array_H=info["Htot"], drc=drc["count"],
               drc_s=drc["seconds"], lvs_match=lvs["match"], lvs_s=lvs["seconds"])
    json.dump(res, open(os.path.join(out, "results.json"), "w"), indent=1)
    return res, lvs

if __name__ == "__main__":
    r, lvs = run(*[int(a) for a in sys.argv[1:4]] if len(sys.argv) > 3 else [])
    print(r); print(lvs["summary"])
