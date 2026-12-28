"""Episode 12: the sense amplifier, placed symmetric and common centroid, then DRC + LVS."""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sramgen import cells as C, netlist as N, cellgen as CG, verify as V

from sramgen.periphery import SA_PLAN, SA_STYLE, SA_FIXED

def build(plan=SA_PLAN, out="out/e12", name="sense_amp", mirror=(("sl", "sr"),)):
    os.makedirs(out, exist_ok=True)
    text = C.sense_amp()
    c = list(N.parse(text).values())[0]
    if plan is SA_PLAN and mirror:
        st, fixed = SA_STYLE, SA_FIXED              # exactly the cell used in the column group
    else:
        st, fixed = CG.Style(height=3.87, wn_max=0.64, wp_max=0.84, plan=plan,
                             mirror=list(mirror) if mirror else None), None
    cell = CG.generate(c, style=st, name=name, fixed=fixed)
    gds = os.path.join(out, name + ".gds"); cell.dw.write_gds(gds)
    ref = os.path.join(out, name + "_ref.spice"); open(ref, "w").write(text.replace("sense_amp", name))
    d = V.magic_drc(gds, name, out); sp = V.magic_extract(gds, name, out); l = V.netgen_lvs(sp, name, ref, name, out)
    order = [(f[0].dev if f[0] else None, f[1].dev if f[1] else None) for f in cell.placed]
    return dict(cell=name, W=cell.W, H=cell.st.height, breaks=cell.breaks, drc=d["count"], lvs=l["match"],
                order=order, drc_errors=d["errors"][:4]), cell

if __name__ == "__main__":
    r, _ = build(); print(r)
    r2, _ = build(plan=None, name="sense_amp_auto") if False else (None, None)
    json.dump(r, open("out/e12/results.json", "w"), indent=1)
