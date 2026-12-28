"""Flow: gate-level blocks (predecoder, column decoder, control) placed
and routed with our own cells, then DRC + LVS."""
import json, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sramgen import logic as LG, verify as V

def run(name, gates, ins, outs, out_root="out/f05", max_w=40.0, gap=0.0):
    out = os.path.join(out_root, name); os.makedirs(out, exist_ok=True)
    t = time.time()
    asm, info = LG.place_and_route(name, gates, ins, outs, max_w=max_w, gap=gap)
    gds = os.path.join(out, name + ".gds"); asm.dw.write_gds(gds)
    tg = time.time() - t
    d = V.magic_drc(gds, name, out)
    sp = V.magic_extract(gds, name, out)
    ref = os.path.join(out, name + "_ref.spice")
    open(ref, "w").write(LG.block_spice(name, gates, ins + outs))
    l = V.netgen_lvs(sp, name, ref, name, out)
    r = dict(cell=name, gates=len(gates), W=info["W"], H=info["H"], rows=info["rows"],
             failed=info["failed"], gen_s=round(tg, 1), drc=d["count"], drc_errors=d["errors"][:5],
             lvs=l["match"])
    json.dump(r, open(os.path.join(out, "results.json"), "w"), indent=1)
    return r, l

if __name__ == "__main__":
    which = sys.argv[1:] or ["control", "coldec", "predec5"]
    for w in which:
        if w == "control":
            g, i, o = LG.control()
        elif w == "coldec":
            g, i, o = LG.column_decoder(2)
        elif w.startswith("pg"):          # pg<bits><g|u>: one predecode group
            g, i, o = LG.predecode_group(0, int(w[2]), 0, w[3] == "g")
        elif w.startswith("predec"):
            from sramgen.decoder import groups_for
            g, i, o = LG.predecoder(groups_for(int(w[6:])))
        pre = w.startswith("predec") or w.startswith("pg")
        gp = 1.29
        r, l = run(w, g, i, o, max_w=1000.0 if pre else 40.0, gap=gp if pre else 0.0)
        print(r)
