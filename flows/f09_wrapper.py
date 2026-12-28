"""Flow: a bank wrapper (bank + I/O strip + bank control), DRC + LVS."""
import json, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sramgen import chip as CH, verify as V

def run(rows=32, cols=32, out=None):
    out = out or f"out/f09_{rows}x{cols}"; os.makedirs(out, exist_ok=True)
    t = time.time()
    lib, name, info, ref = CH.wrapper(rows, cols)
    gds = os.path.join(out, name + ".gds"); lib.write_gds(gds)
    refp = os.path.join(out, name + "_ref.spice"); open(refp, "w").write(ref)
    r = {k: v for k, v in info.items() if k != "bank"}
    r["gen_s"] = round(time.time() - t, 1)
    d = V.magic_drc(gds, name, out)
    r.update(drc=d["count"], drc_s=d["seconds"], drc_errors=d["errors"][:8])
    sp = V.magic_extract(gds, name, out)
    l = V.netgen_lvs(sp, name, refp, name, out)
    r.update(lvs=l["match"], lvs_s=l["seconds"])
    json.dump(r, open(os.path.join(out, "results.json"), "w"), indent=1, default=str)
    return r, l

if __name__ == "__main__":
    a = [int(x) for x in sys.argv[1:3]] or [32, 32]
    r, l = run(*a)
    print({k: v for k, v in r.items() if k not in ("bottom_pins", "din", "bus", "ports")}); print(l["summary"][-800:])
