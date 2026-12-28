import sys, json; sys.path.insert(0,'flows'); sys.path.insert(0,'.')
import f07_banksim as F7
out = []
for c, t in (("ss", 125), ("ff", -40), ("sf", 27), ("fs", 27)):
    try:
        r = F7.run(32, 32, "pre", corner=c, temp=t)
        out.append(dict(corner=c, temp=t, all_ok=r["all_ok"], t_access_ps=max(x.get("t_access_ps") or 0 for x in r["reads"]),
                        e_read=round(sum(e["energy_pj"] for e in r["energy"][3:6]) / 3, 2)))
    except Exception as e:
        out.append(dict(corner=c, temp=t, error=repr(e)[:200]))
    print(out[-1], flush=True)
json.dump(out, open("out/e20/corners.json", "w"), indent=1)
