"""Episode 26: a Python sweep of the generator. Same 1 Kb, three shapes:
16 x 64 (16 bit words), 32 x 32 (8 bit), 64 x 16 (4 bit). Each one is built,
DRC and LVS checked, and simulated (schematic, tt, 27 C). One table at the end."""
import json, os, sys
sys.path.insert(0, os.path.dirname(__file__)); sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import f06_bank as F6, f07_banksim as F7
shapes = [tuple(int(v) for v in a.split("x")) for a in sys.argv[1:]] or [(16, 64), (32, 32), (64, 16)]
rows_out = []
for r, c in shapes:
    row = dict(rows=r, cols=c, bits=c // 4, words=r * 4)
    try:
        rj = f"out/f06_{r}x{c}/results.json"
        if os.path.exists(rj) and json.load(open(rj)).get("lvs"):
            res = json.load(open(rj))
        else:
            res, _ = F6.run(r, c)
        row.update(W=res["W"], H=res["H"], area_um2=res["area_um2"], drc=res.get("drc"), lvs=res["lvs"],
                   array_um2=round(res["array_W"] * res["array_H"], 1))
        sj = f"out/f06_{r}x{c}/sim_pre_tt.json"
        s = json.load(open(sj)) if os.path.exists(sj) else F7.run(r, c, "pre")
        row.update(all_ok=s["all_ok"], t_access_ps=max(x.get("t_access_ps", 0) or 0 for x in s["reads"]),
                   e_write_pj=round(sum(e["energy_pj"] for e in s["energy"][1:3]) / 2, 2),   # cycle 0 also charges the chip
                   e_read_pj=round(sum(e["energy_pj"] for e in s["energy"][3:6]) / 3, 2))
    except Exception as e:
        row["error"] = repr(e)[:300]
    rows_out.append(row); print(row, flush=True)
os.makedirs("out/e26", exist_ok=True)
json.dump(rows_out, open("out/e26/sweep.json", "w"), indent=1)
