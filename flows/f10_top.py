"""Flow: several banks on one die (bus channel + bank select), DRC + LVS."""
import json, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sramgen import chip as CH, verify as V

def run(rows=32, cols=32, nbx=4, nby=1, out=None, lvs=True):
    out = out or f"out/f10_{nbx}x{nby}x{rows}x{cols}"; os.makedirs(out, exist_ok=True)
    t = time.time()
    lib, name, info, ref = CH.top_grid(rows, cols, nbx, nby)
    gds = os.path.join(out, name + ".gds"); lib.write_gds(gds)
    refp = os.path.join(out, name + "_ref.spice"); open(refp, "w").write(ref)
    r = dict(info, gen_s=round(time.time() - t, 1))
    d = V.magic_drc(gds, name, out)
    r.update(drc=d["count"], drc_s=d["seconds"], drc_errors=d["errors"][:8])
    json.dump(r, open(os.path.join(out, "results.json"), "w"), indent=1, default=str)
    if lvs:
        t = time.time()
        sp = V.magic_extract(gds, name, out)
        r["extract_s"] = round(time.time() - t, 1)
        l = V.netgen_lvs(sp, name, refp, name, out)
        r.update(lvs=l["match"], lvs_s=l["seconds"])
    json.dump(r, open(os.path.join(out, "results.json"), "w"), indent=1, default=str)
    return r

if __name__ == "__main__":
    a = [int(x) for x in sys.argv[1:5]] or [32, 32, 4, 1]
    print(run(*a))
