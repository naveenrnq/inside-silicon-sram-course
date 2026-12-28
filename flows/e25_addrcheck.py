"""Episode 25: every address of the memory, checked through its own netlist.
1. Bank: for every row and column address (CLK high), switch-level logic on the
   bank's schematic netlist must raise exactly one word line and one column select,
   the expected ones, and no two addresses may pick the same word.
2. Chip: for every bank address, exactly one bank clock is enabled, and every bank
   gets the same address wires (checked on the top level netlist).
3. A march test (March C-) on a model that stores each word where the netlist logic
   says it goes: any decoding fault would show up as a read mismatch.
LVS showed that the layout has exactly these netlists."""
import itertools, json, os, re, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sramgen import logicsim as L

def bank_check(rows, cols, ref):
    S = L.parse(open(ref).read()); top = f"bank_{rows}x{cols}"
    sim = L.Sim(S, skip=[m for m in S if m.startswith(("array", "colgroup"))])
    nr = (rows - 1).bit_length()
    sel_of, bad = {}, []
    for c in range(4):
        for r in range(rows):
            ins = {"CLK": 1, "WE": 0, "C0": c & 1, "C1": c >> 1 & 1}
            for b in range(nr):
                ins[f"A{b}"] = r >> b & 1
            v, _ = sim.cell(top, ins)
            wl = [i for i in range(rows) if v.get(f"WL{i}") == 1]
            unk = [i for i in range(rows) if v.get(f"WL{i}") is None]
            sel = [i for i in range(4) if v.get(f"SEL{i}") == 1]
            sel_of[(r, c)] = (tuple(wl), tuple(sel))
            if wl != [r] or sel != [c] or unk:
                bad.append(dict(row=r, col=c, wl=wl, sel=sel, unknown=len(unk)))
    # CLK low: no word line may be high
    ins = {"CLK": 0, "WE": 0, "C0": 0, "C1": 0, **{f"A{b}": 0 for b in range(nr)}}
    v, _ = sim.cell(top, ins)
    idle = [i for i in range(rows) if v.get(f"WL{i}") == 1]
    words = set(sel_of.values())
    return dict(addresses=len(sel_of), unique_words=len(words), bad=bad[:5], n_bad=len(bad),
                wl_high_with_clk_low=idle, memo=len(sim.memo)), sel_of

def chip_check(ref, nbx, nby, rows, cols):
    S = L.parse(open(ref).read())
    top = f"sram_{nbx}x{nby}x{rows}x{cols}" if nby > 1 else f"sram_{nbx}x{rows}x{cols}"
    sim = L.Sim(S, skip=[f"bank_{rows}x{cols}"])
    nb = nbx * nby; k = (nb - 1).bit_length()
    inst = [(n, nets, m) for n, nets, m in S[top]["items"] if m.startswith("bankw_")]
    pins = S[inst[0][2]]["pins"]
    # every bank wrapper gets the same address, clock and write enable wires
    same = all(dict(zip(pins, nets))[p] == dict(zip(pins, inst[0][1]))[p]
               for _, nets, _ in inst for p in pins if re.fullmatch(r"A\d+|C\d|WE|CLK", p))
    bad, sel_map = [], {}
    for ba in range(nb):
        ins = {"CLK": 1, "WE": 0, **{f"BA{b}": ba >> b & 1 for b in range(k)}}
        v, kids = sim.cell(top, ins)
        on, drv = [], []
        for name, nets, m in inst:
            sub = kids[name][1]
            bclk = [sv[0].get("BCLK") for kn, sv in sub.items() if "BCLK" in sv[0]]
            if any(b == 1 for b in bclk):
                on.append(name)
            if any(sv[0].get("EN") == 1 for sv in sub.values() if "BCLK" in sv[0]):
                drv.append(name)
        sel_map[ba] = on
        if len(on) != 1 or drv != on:
            bad.append(dict(ba=ba, on=on, drives_bus=drv))
    # with CLK low no bank clock may run
    v, kids = sim.cell(top, {"CLK": 0, "WE": 0, **{f"BA{b}": 0 for b in range(k)}})
    idle = [name for name, *_ in inst if any(sv[0].get("BCLK") == 1 for sv in kids[name][1].values())]
    return dict(banks=nb, same_address_wires=same, unique=len({tuple(x) for x in sel_map.values()}),
                n_bad=len(bad), bad=bad[:4], bclk_with_clk_low=idle), sel_map

def march(n_words, where):
    """March C- on a model of the physical array: a write goes to every row that the
    netlist's decoder raises, a read is only defined when exactly one row and one
    column are selected (none: precharged lines read as garbage, two: a fight)."""
    mem, reads, fails = {}, 0, 0
    def W(a, d):
        bank, (wls, sel) = where(a)
        for w in wls:
            for s in sel:
                mem[(bank, w, s)] = d
    def R(a, d):
        nonlocal reads, fails
        reads += 1
        bank, (wls, sel) = where(a)
        got = mem.get((bank, wls[0], sel[0])) if len(wls) == 1 and len(sel) == 1 and len(bank) == 1 else None
        if got != d: fails += 1
    up, dn = range(n_words), range(n_words - 1, -1, -1)
    for a in up: W(a, 0)
    for a in up: R(a, 0); W(a, 1)
    for a in up: R(a, 1); W(a, 0)
    for a in dn: R(a, 0); W(a, 1)
    for a in dn: R(a, 1); W(a, 0)
    for a in up: R(a, 0)
    return dict(words=n_words, reads=reads, fails=fails, ops=reads + 5 * n_words)

if __name__ == "__main__":
    rows, cols = int(sys.argv[1]), int(sys.argv[2])
    nbx, nby = (int(sys.argv[3]), int(sys.argv[4])) if len(sys.argv) > 4 else (1, 1)
    t = time.time(); out = {}
    b, sel_of = bank_check(rows, cols, f"out/f06_{rows}x{cols}/bank_{rows}x{cols}_ref.spice")
    out["bank"] = b; out["bank_s"] = round(time.time() - t, 1)
    words_per_bank = rows * 4
    nb = nbx * nby
    bank_of = {0: ["single"]}
    if nb > 1:
        d = f"out/f11_{nbx}x{nby}x{rows}x{cols}"
        c, bank_of = chip_check(f"{d}/sram_{nbx}x{nby}x{rows}x{cols}_ref.spice", nbx, nby, rows, cols)
        out["chip"] = c
    nr = (rows - 1).bit_length()
    def where(a):
        w, ba = a % words_per_bank, a // words_per_bank
        r, c = w >> 2, w & 3            # same order as the testbench: C1 C0 are the low bits
        return (tuple(bank_of[ba]), sel_of[(r, c)])
    out["march"] = march(words_per_bank * nb, where)
    out["seconds"] = round(time.time() - t, 1)
    print(json.dumps(out, indent=1))
    d = f"out/f11_{nbx}x{nby}x{rows}x{cols}" if nb > 1 else f"out/f06_{rows}x{cols}"
    json.dump(out, open(f"{d}/addrcheck.json", "w"), indent=1)
