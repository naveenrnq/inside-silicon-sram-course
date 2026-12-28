"""Episode 20/25: hold time. At the sf corner a write failed when the inputs changed
exactly at the clock's falling edge: the old word line and write enable were still on,
and the next cycle's data was written into the old cell. Sweep how long after the
falling edge the inputs must stay put (1 Kb schematic, every corner)."""
import json, sys
sys.path.insert(0, "flows"); sys.path.insert(0, ".")
import f07_banksim as F7
out = []
for c, t in (("sf", 27), ("sf", -40), ("sf", 125), ("tt", 27), ("ss", 125), ("ff", -40), ("fs", 27)):
    for h in (0.0, 0.25, 0.5, 1.0):
        r = F7.run(32, 32, "pre", corner=c, temp=t, t_in=h * 1e-9, tag=f"_{t}_h{int(h*100)}")
        out.append(dict(corner=c, temp=t, hold_ns=h, all_ok=r["all_ok"],
                        bad=[(x["addr"], x["expect"], x["got"]) for x in r["reads"] if not x["ok"]]))
        print(out[-1], flush=True)
        if r["all_ok"] and h > 0:
            break
json.dump(out, open("out/e20/hold.json", "w"), indent=1)
