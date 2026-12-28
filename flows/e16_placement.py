"""Episode 16: what the placer does, in numbers. For several cells: fingers
after folding, diffusion breaks with the netlist's own order versus the
optimised order, and the resulting cell width (each break costs a gap)."""
import json, os, sys, math, itertools
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sramgen import cellgen as CG, cells as C, netlist as N
OUT = "out/e16"; os.makedirs(OUT, exist_ok=True)
cells = [("inv", C.inv()), ("nand2", C.nand(2)), ("nand3", C.nand(3)), ("nor2", C.nor(2)),
         ("dec_row3", C.decoder_row(3)), ("write_driver", C.write_driver()), ("tbuf", C.tbuf()),
         ("sense_amp", C.sense_amp())]
R = []
for name, txt in cells:
    c = list(N.parse(txt).values())[0]
    st = CG.Style()
    ns = [d for d in c.devices if d.kind == "nfet"]; ps = [d for d in c.devices if d.kind == "pfet"]
    nf, pf = CG.fold(ns, st.wn_max), CG.fold(ps, st.wp_max)
    cols = CG.pair_columns(nf, pf)
    naive_n = CG._breaks([col[0] for col in cols]); naive_p = CG._breaks([col[1] for col in cols])
    best, placed = CG.order_columns(cols)
    n_orders = math.factorial(len(cols))
    cell = CG.generate(c, style=st)
    r = dict(cell=name, devices=len(c.devices), fingers=len(nf) + len(pf), columns=len(cols),
             orders=n_orders, breaks_naive=naive_n + naive_p, breaks_best=best, width_um=cell.W)
    R.append(r); print(r, flush=True)
json.dump(R, open(f"{OUT}/results.json", "w"), indent=1)
