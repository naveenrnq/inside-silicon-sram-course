"""Flow: a full SRAM bank, DRC (Magic) + hierarchical LVS (netgen)."""
import json, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sramgen import bank as B, verify as V

def run(rows=32, cols=32, out=None, drc=True):
    out = out or f"out/f06_{rows}x{cols}"; os.makedirs(out, exist_ok=True)
    t = time.time()
    lib, name, info, ref = B.build(rows, cols)
    gds = os.path.join(out, name + ".gds"); lib.write_gds(gds)
    refp = os.path.join(out, name + "_ref.spice"); open(refp, "w").write(ref)
    r = dict(info, gen_s=round(time.time() - t, 1))
    if drc:
        d = V.magic_drc(gds, name, out)
        r.update(drc=d["count"], drc_s=d["seconds"], drc_errors=d["errors"][:8])
    t = time.time()
    sp = V.magic_extract(gds, name, out)
    r["extract_s"] = round(time.time() - t, 1)
    l = V.netgen_lvs(sp, name, refp, name, out)
    r.update(lvs=l["match"], lvs_s=l["seconds"])
    json.dump(r, open(os.path.join(out, "results.json"), "w"), indent=1, default=str)
    return r, l

if __name__ == "__main__":
    a = [int(x) for x in sys.argv[1:3]] or [32, 32]
    r, l = run(*a)
    print(r); print(l["summary"][-600:])
