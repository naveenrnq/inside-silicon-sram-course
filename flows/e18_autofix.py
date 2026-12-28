"""Episode 18: switch off the generator's own clean-up (notch and hole
filling), see what Magic reports, then let the DRC-driven fixer repair it
using Magic's error boxes and the net of every shape."""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sramgen import cellgen as CG, periphery as P, autofix as AF, verify as V
OUT = "out/e18"; os.makedirs(OUT, exist_ok=True)
keep = (CG.fill_notches, CG.fill_holes)
CG.fill_notches = lambda *a, **k: None          # switch the clean-up off
CG.fill_holes = lambda *a, **k: None
P.CG.fill_notches, P.CG.fill_holes = CG.fill_notches, CG.fill_holes
grp, info = P.column_group(4, name="colgroup_raw")
gds = f"{OUT}/colgroup_raw.gds"
rep = AF.fix(grp, gds, grp.name, OUT)
sp = V.magic_extract(gds, grp.name, OUT)
ref = f"{OUT}/ref.spice"; open(ref, "w").write(P.column_group_spice(4, name=grp.name))
l = V.netgen_lvs(sp, grp.name, ref, grp.name, OUT)
res = dict(report=rep, lvs_after=l["match"])
json.dump(res, open(f"{OUT}/results.json", "w"), indent=1)
for r in rep:
    print(r)
print("LVS after fixing:", l["match"])
