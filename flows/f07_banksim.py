"""Flow: write then read back words in a bank, transistor level, ngspice.
pre  = schematic (reference) netlist, post = netlist extracted from layout."""
import json, os, sys, time, random
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sramgen import simbank as S

def ports_of(path, top):
    """Port list of a .subckt, continuation lines included."""
    lines = open(path).read().split("\n")
    for i, line in enumerate(lines):
        if line.lower().startswith(".subckt") and line.split()[1] == top:
            ports = line.split()[2:]
            j = i + 1
            while j < len(lines) and lines[j].startswith("+"):
                ports += lines[j][1:].split(); j += 1
            return ports
    raise KeyError(top)

def run(rows=32, cols=32, which="pre", ops=None, period=10e-9, corner="tt", temp=27, t_in=0.0, tag=""):
    out = f"out/f06_{rows}x{cols}"
    top = f"bank_{rows}x{cols}"
    path = os.path.join(out, f"{top}_ref.spice" if which == "pre" else f"{top}_pex.spice")
    ports = ports_of(path, top)
    bits = cols // 4
    words = rows * 4
    if ops is None:
        rnd = random.Random(1)
        addrs = [rnd.randrange(words) for _ in range(3)]
        data = [rnd.randrange(2 ** bits) for _ in addrs]
        ops = [("W", a, d) for a, d in zip(addrs, data)] + [("R", a, d) for a, d in zip(addrs, data)]
    t = time.time()
    res, log = S.run(path, top, ports, rows, bits, ops, out, f"sim_{which}_{corner}{tag}",
                     period=period, corner=corner, temp=temp, t_in=t_in)
    r = dict(which=which, corner=corner, temp=temp, t_in_ns=t_in * 1e9, period_ns=period * 1e9, sim_s=round(time.time() - t),
             reads=res, all_ok=all(x["ok"] for x in res), energy=S.run.energy_pj)
    json.dump(r, open(os.path.join(out, f"sim_{which}_{corner}{tag}.json"), "w"), indent=1)
    return r

if __name__ == "__main__":
    rows, cols = int(sys.argv[1]), int(sys.argv[2])
    which = sys.argv[3] if len(sys.argv) > 3 else "pre"
    print(run(rows, cols, which))
