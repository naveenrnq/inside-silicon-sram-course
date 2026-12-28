"""Episode 10: generate the bitcell in Python, then DRC, LVS, PEX and post-layout stability."""
import json, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sramgen import verify as V, sim as S
from sramgen.bitcell import bitcell, bitcell_spice, strap
from sramgen.array import bitcell_array, array_spice

OUT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "out", "e10")); os.makedirs(OUT, exist_ok=True)
R = {}
dw, info = bitcell()
gds = os.path.join(OUT, "sram6t.gds"); dw.write_gds(gds)
ref = os.path.join(OUT, "sram6t_ref.spice"); open(ref, "w").write(bitcell_spice())
R["cell"] = dict(W=info["W"], H=info["H"], area_um2=round(info["W"] * info["H"], 4))
d = V.magic_drc(gds, "sram6t", OUT); R["cell"]["drc"] = d["count"]; R["cell"]["drc_errors"] = d["errors"]
sp = V.magic_extract(gds, "sram6t", OUT); l = V.netgen_lvs(sp, "sram6t", ref, "sram6t", OUT)
R["cell"]["lvs"] = l["match"]
pex = V.magic_extract(gds, "sram6t", OUT, pex=True)
txt = open(pex).read()
pre = bitcell_spice()
for tag, t in (("pre", pre), ("post", txt)):
    h = S.butterfly(t, "sram6t", "hold", workdir=OUT, tag="_" + tag)
    r = S.butterfly(t, "sram6t", "read", workdir=OUT, tag="_" + tag)
    wm = S.write_margin(t, "sram6t", workdir=OUT, tag="_" + tag)
    ir = S.read_current(t, "sram6t", workdir=OUT, tag="_" + tag)
    R[tag] = dict(hold_snm=round(h["snm"], 3), read_snm=round(r["snm"], 3), wm=round(wm, 3), iread_ua=round(ir * 1e6, 1))
    print(tag, R[tag], flush=True)
caps = [l for l in txt.splitlines() if l.startswith("C")]
R["pex_caps"] = len(caps)
for rows, cols in ((2, 2), (8, 8)):
    lib, name, ainfo = bitcell_array(rows, cols, strap_every=4)
    g = os.path.join(OUT, name + ".gds"); lib.write_gds(g)
    rf = os.path.join(OUT, name + "_ref.spice"); open(rf, "w").write(bitcell_spice() + array_spice(rows, cols, name))
    d = V.magic_drc(g, name, OUT); s2 = V.magic_extract(g, name, OUT); l2 = V.netgen_lvs(s2, name, rf, name, OUT)
    R[name] = dict(drc=d["count"], lvs=l2["match"], W=ainfo["W"], H=round(rows * info["H"], 3))
    print(name, R[name], flush=True)
print(R["cell"])
json.dump(R, open(os.path.join(OUT, "results.json"), "w"), indent=1, default=str)
