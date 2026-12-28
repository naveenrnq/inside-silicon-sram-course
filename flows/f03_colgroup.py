"""Flow: one column group (precharge, mux, sense amp, write driver), DRC + LVS."""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sramgen import periphery as P, verify as V

def run(M=4, out=None, pc_w=0.64):
    out = out or f"out/f03_m{M}_w{pc_w}"; os.makedirs(out, exist_ok=True)
    asm, info = P.column_group(M, pc_w=pc_w)
    gds = os.path.join(out, asm.name + ".gds"); asm.dw.write_gds(gds)
    d = V.magic_drc(gds, asm.name, out)
    sp = V.magic_extract(gds, asm.name, out)
    ref = os.path.join(out, asm.name + "_ref.spice"); open(ref, "w").write(P.column_group_spice(M, pc_w=pc_w))
    l = V.netgen_lvs(sp, asm.name, ref, asm.name, out)
    r = dict(cell=asm.name, W=info["W"], H=info["H"], failed=info["failed"], drc=d["count"],
             drc_errors=d["errors"][:8], lvs=l["match"])
    json.dump(r, open(os.path.join(out, "results.json"), "w"), indent=1)
    return r, l

if __name__ == "__main__":
    r, l = run(int(sys.argv[1]) if len(sys.argv) > 1 else 4, pc_w=float(sys.argv[2]) if len(sys.argv) > 2 else 0.64)
    print(r); print(l["summary"])
