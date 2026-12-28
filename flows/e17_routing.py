"""Episode 17: router statistics on real blocks: nets, attempts (rip-up and
retry rounds), wire length per layer, vias and run time."""
import json, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sramgen import periphery as P, logic as LG, chip as CH, cellgen as CG, cells as C, netlist as N
OUT = "out/e17"; os.makedirs(OUT, exist_ok=True)

def stats(name, asm, t):
    L = {}
    vias = 0
    for layer, (x0, y0, x1, y1), net in asm.shapes:
        if layer in ("li1", "met1", "met2", "met3"):
            L[layer] = L.get(layer, 0) + max(x1 - x0, y1 - y0)
        if layer in ("mcon", "via", "via2"):
            vias += 1
    log = [l for l in getattr(asm, "log", []) if "routed" in l]
    return dict(block=name, W=asm.W, H=getattr(asm, "H", None) or asm.st.height, seconds=round(t, 1),
                route_log=log[-1] if log else None, metal_um={k: round(v, 1) for k, v in L.items()}, cuts=vias)

R = []
t = time.time(); grp, gi = P.column_group(4); R.append(stats("column group", grp, time.time() - t))
g, i, o = LG.control(5); t = time.time(); a, ai = LG.place_and_route("control", g, i, o); R.append(stats("control block", a, time.time() - t))
t = time.time(); c = CG.generate(list(N.parse(C.sense_amp()).values())[0]); R.append(stats("sense amp cell (auto)", c, time.time() - t))
for r in R:
    print(r, flush=True)
json.dump(R, open(f"{OUT}/results.json", "w"), indent=1)
