"""Episode 20: area. Rebuild the 1 Kb bank with the predecoders folded into
rows of at most 40 um (instead of one long row), and compare."""
import json, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sramgen import bank as B, verify as V
OUT = "out/e20"; os.makedirs(OUT, exist_ok=True)
R = {}
for tag, mw in (("compact", 40.0),):
    t = time.time()
    lib, name, info, ref = B.build(32, 32, name=f"bank_32x32_{tag}", pg_max_w=mw)
    gds = f"{OUT}/{name}.gds"; lib.write_gds(gds)
    refp = f"{OUT}/{name}_ref.spice"; open(refp, "w").write(ref)
    d = V.magic_drc(gds, name, OUT)
    sp = V.magic_extract(gds, name, OUT)
    l = V.netgen_lvs(sp, name, refp, name, OUT)
    R[tag] = dict(W=info["W"], H=info["H"], area_um2=info["area_um2"], array_um2=round(info["array_W"] * info["array_H"], 1),
                  drc=d["count"], drc_errors=d["errors"][:5], lvs=l["match"], seconds=round(time.time() - t, 1))
    print(tag, R[tag], flush=True)
json.dump(R, open(f"{OUT}/results.json", "w"), indent=1)
