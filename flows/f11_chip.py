"""Flow: the big memories. 256 Kb = 2 x 2 banks of 64 Kb, 1 Mb = 4 x 4.
Full-chip DRC with KLayout (deep, hierarchical), Magic DRC on the unique
wrapper cell, hierarchical extraction and Netgen LVS of the whole chip."""
import json, os, subprocess, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sramgen import chip as CH, verify as V

def run(rows, cols, nbx, nby, out=None, magic_cell_drc=True, lvs=True):
    out = out or f"out/f11_{nbx}x{nby}x{rows}x{cols}"; os.makedirs(out, exist_ok=True)
    R = {}
    t = time.time()
    lib, name, info, ref = CH.top_grid(rows, cols, nbx, nby)
    gds = os.path.join(out, name + ".gds"); lib.write_gds(gds)
    refp = os.path.join(out, name + "_ref.spice"); open(refp, "w").write(ref)
    R.update(info); R["gen_s"] = round(time.time() - t, 1)
    R["gds_mb"] = round(os.path.getsize(gds) / 1e6, 1)
    json.dump(R, open(os.path.join(out, "results.json"), "w"), indent=1, default=str)
    print("generated", R, flush=True)
    # KLayout full-chip DRC
    t = time.time()
    rep = os.path.join(out, name + "_klayout.lyrdb")
    subprocess.run(["bash", "flows/kdrc.sh", gds, name, rep, "4"], capture_output=True, text=True)
    c = subprocess.run([sys.executable, "flows/kdrc_count.py", rep], capture_output=True, text=True).stdout.strip()
    R["klayout_drc"] = c; R["klayout_s"] = round(time.time() - t, 1)
    json.dump(R, open(os.path.join(out, "results.json"), "w"), indent=1, default=str)
    print("klayout", c, R["klayout_s"], flush=True)
    # Magic DRC on the unique wrapper (bank + I/O strip + bank control)
    if magic_cell_drc:
        wname = f"bankw_{rows}x{cols}"
        d = V.magic_drc(gds, wname, out)
        R["magic_drc_wrapper"] = d["count"]; R["magic_drc_wrapper_s"] = d["seconds"]
        R["magic_drc_wrapper_errors"] = d["errors"][:5]
        json.dump(R, open(os.path.join(out, "results.json"), "w"), indent=1, default=str)
        print("magic wrapper", d["count"], d["seconds"], flush=True)
    if lvs:
        t = time.time()
        sp = V.magic_extract(gds, name, out)
        R["extract_s"] = round(time.time() - t, 1)
        l = V.netgen_lvs(sp, name, refp, name, out)
        R.update(lvs=l["match"], lvs_s=l["seconds"])
        json.dump(R, open(os.path.join(out, "results.json"), "w"), indent=1, default=str)
        print("lvs", l["match"], flush=True)
    return R

if __name__ == "__main__":
    a = [int(x) for x in sys.argv[1:5]]
    print(run(*a))
