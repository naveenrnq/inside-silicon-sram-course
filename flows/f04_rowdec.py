"""Flow: row decoder column (predecoded bus + NAND/driver slices), DRC + LVS."""
import json, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import gdstk
from sramgen import decoder as D, verify as V

def run(rows=32, out=None, scale=1.0):
    out = out or f"out/f04_{rows}_x{scale:g}"; os.makedirs(out, exist_ok=True)
    t = time.time()
    top, info = D.row_decoder(rows, scale=scale)
    lib = gdstk.Library(unit=1e-6, precision=1e-9); lib.add(top)
    gds = os.path.join(out, top.name + ".gds"); lib.write_gds(gds)
    t_gen = time.time() - t
    d = V.magic_drc(gds, top.name, out)
    sp = V.magic_extract(gds, top.name, out)
    ref = os.path.join(out, top.name + "_ref.spice"); open(ref, "w").write(D.row_decoder_spice(rows, scale=scale))
    l = V.netgen_lvs(sp, top.name, ref, top.name, out)
    r = dict(cell=top.name, W=info["W"], H=info["H"], groups=info["groups"], gen_s=round(t_gen, 1),
             drc=d["count"], drc_errors=d["errors"][:6], lvs=l["match"])
    json.dump(r, open(os.path.join(out, "results.json"), "w"), indent=1)
    return r, l

if __name__ == "__main__":
    r, l = run(int(sys.argv[1]) if len(sys.argv) > 1 else 32, scale=float(sys.argv[2]) if len(sys.argv) > 2 else 1.0)
    print(r); print(l["summary"][-300:])
