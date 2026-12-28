"""Flow: generate every logic / periphery cell from its netlist, then
DRC (Magic) and LVS (netgen) each one."""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sramgen import cells as C, netlist as N, recognize as RC, cellgen as CG, verify as V

def check(text, style=None, fixed=None, out_root="out/f02", ports=None):
    c = list(N.parse(text).values())[0]
    kind, _ = RC.classify(c)
    cell = CG.generate(c, style=style, fixed=fixed, ports=ports)
    out = os.path.join(out_root, c.name); os.makedirs(out, exist_ok=True)
    gds = os.path.join(out, c.name + ".gds"); cell.dw.write_gds(gds)
    ref = os.path.join(out, c.name + "_ref.spice"); open(ref, "w").write(text)
    d = V.magic_drc(gds, c.name, out)
    sp = V.magic_extract(gds, c.name, out)
    l = V.netgen_lvs(sp, c.name, ref, c.name, out)
    r = dict(cell=c.name, kind=kind, devices=len(c.devices), breaks=cell.breaks,
             W=cell.W, H=cell.st.height, drc=d["count"], lvs=l["match"],
             drc_errors=d["errors"][:5])
    return r, cell

if __name__ == "__main__":
    gs = CG.Style(height=3.44, wn_max=0.64, wp_max=0.84)
    todo = [(C.inv(), None), (C.nand(2), None), (C.nand(3), None), (C.nor(2), None),
            (C.decoder_row(2), None), (C.decoder_row(3), None),
            (C.sense_amp(), gs), (C.write_driver(), gs)]
    res = []
    for t, st in todo:
        try:
            r, _ = check(t, style=st)
        except Exception as e:
            r = dict(cell=t.split()[1], error=str(e)[:300])
        print(r); res.append(r)
    json.dump(res, open("out/f02/results.json", "w"), indent=1)
