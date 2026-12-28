"""Episode 12: sense amplifier input offset.

For one netlist and one random seed, sweep the input difference dV = DR - DL
from -60 mV to +60 mV, fire SAE, and record which way the latch falls.
The offset is the dV where the decision flips.

  random offset    : schematic netlist, tt_mm (local mismatch), N seeds
  systematic offset: extracted layouts (with parasitic C), tt, no mismatch,
                     symmetric common centroid plan against the automatic plan
"""
import json, os, re, subprocess, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import numpy as np
from sramgen import cells as C, verify as V

OUT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "out", "e12")); os.makedirs(OUT, exist_ok=True)
DVS = np.round(np.arange(-60, 60.1, 2.5), 2)

def offset(sub_text, cell, corner="tt", seed=None, tag="x", vcm=1.7):
    dv_list = " ".join(f"{v / 1000:.5f}" for v in DVS)
    seed_line = f".option seed={seed}\n" if seed else ""
    deck = f"""* SA offset
{seed_line}.lib {{LIB}} {corner}
{sub_text}
VDD vdd 0 1.8
VDL dl 0 {vcm}
VDR dr 0 {vcm}
VSAE sae 0 PULSE(0 1.8 1n 50p 50p 3n 10n)
XSA dl dr sae dout vdd 0 {cell}
CL dout 0 5f
.control
set noaskquit
foreach dv {dv_list}
  alter VDR dc = {vcm} + $dv
  tran 10p 2.5n
  meas tran vo find v(dout) at=2.4n
  echo NV $dv $&vo
end
.endc
.end
"""
    out = V.ngspice(deck, OUT, f"off_{tag}")
    pts = [(float(a), float(b)) for a, b in re.findall(r"NV (\S+) (\S+)", out)]
    # DR > DL makes sr high and DOUT low; find the first dV where DOUT is low
    flip = [dv for dv, vo in pts if vo < 0.9]
    hi = [dv for dv, vo in pts if vo >= 0.9]
    if not flip or not hi:
        return None, pts
    return (max(hi) + min(flip)) / 2 * 1000, pts

if __name__ == "__main__":
    what = sys.argv[1:] or ["systematic", "random"]
    R = json.load(open(f"{OUT}/offset.json")) if os.path.exists(f"{OUT}/offset.json") else {}
    if "systematic" in what:
        import flows.e12_sense_amp as E
        from sramgen.periphery import SA_PLAN, SA_PLAN_CC
        res = {}
        for name, plan, mir in (("sa_mirror", SA_PLAN, [("sl", "sr"), ("doutb", "DOUT")]), ("sa_cc", SA_PLAN_CC, None), ("sa_auto", None, None)):
            r, cell = E.build(plan=plan, name=name, mirror=mir)
            gds = os.path.join(OUT, name + ".gds")
            pex = V.magic_extract(gds, name, OUT, pex=True)
            txt = open(pex).read()
            off, pts = offset(txt, name, tag=name)
            res[name] = dict(W=r["W"], drc=r["drc"], lvs=r["lvs"], order=r["order"], offset_mv=off)
            print(name, res[name], flush=True)
        R["systematic"] = res
    if "random" in what:
        N = int(os.environ.get("MC_N", "100"))
        txt = C.sense_amp()
        offs = []
        t0 = time.time()
        for k in range(N):
            o, _ = offset(txt, "sense_amp", "tt_mm", seed=k + 1, tag=f"mc{k}")
            offs.append(o)
            for ext in (".spice", "_out.txt", ".log"):
                p = os.path.join(OUT, f"off_mc{k}{ext}")
                if os.path.exists(p): os.remove(p)
        o = np.array([x for x in offs if x is not None])
        R["random"] = dict(n=N, valid=int(len(o)), mean_mv=round(float(o.mean()), 2), sigma_mv=round(float(o.std()), 2),
                           min_mv=round(float(o.min()), 2), max_mv=round(float(o.max()), 2), seconds=round(time.time() - t0, 1),
                           values=[round(float(x), 2) for x in o])
        print({k: v for k, v in R["random"].items() if k != "values"}, flush=True)
        import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
        plt.style.use("dark_background")
        f, a = plt.subplots(figsize=(10, 5.6), dpi=160); f.patch.set_facecolor("#08101e"); a.set_facecolor("#08101e"); a.grid(alpha=0.15)
        a.hist(o, bins=np.arange(-40, 41, 2.5), color="#40d9ff", alpha=0.85)
        a.set_xlabel("input offset (mV)"); a.set_ylabel("runs")
        a.set_title(f"Sense amp offset, local mismatch, {len(o)} runs: sigma {o.std():.1f} mV")
        f.tight_layout(); f.savefig(f"{OUT}/offset_hist.png")
    json.dump(R, open(f"{OUT}/offset.json", "w"), indent=1)
