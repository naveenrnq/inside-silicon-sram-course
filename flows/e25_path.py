"""Episode 25: the 64 Kb critical path, post layout. A real bank layout with the full
512-row height (bit lines, decoder, control, x2 word line drivers) but one column group,
built by the same generator: DRC, LVS, then Magic parasitic extraction. The width of the
real 128-column bank is added as load in the testbench (see e25_pathsim.py)."""
import json, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sramgen import verify as V
d = "out/e25_path"; name = os.environ.get("NV_PATH", "path_512x4"); gds = f"{d}/{name}.gds"; r = {}
t = time.time(); x = V.magic_drc(gds, name, d); r.update(drc=x["count"], drc_s=x["seconds"], drc_errors=x["errors"][:5]); print(r, flush=True)
sp = V.magic_extract(gds, name, d); l = V.netgen_lvs(sp, name, f"{d}/{name}_ref.spice", name, d)
r.update(lvs=l["match"], lvs_s=round(time.time() - t)); print(r, flush=True)
t = time.time(); pex = V.magic_extract(gds, name, d, pex=True); r["pex_s"] = round(time.time() - t)
r["pex_caps"] = sum(1 for line in open(pex) if line[:1] in "Cc"); print(r, flush=True)
json.dump(r, open(f"{d}/results_{name}.json", "w"), indent=1)
