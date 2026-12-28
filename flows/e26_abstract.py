"""Episode 26: an abstract view of the SRAM macro for a digital flow.
LEF: size, pins (from the GDS pin labels), obstructions. Liberty: pins, input
capacitance (gate area from the schematic + wire capacitance from Magic PEX)
and the CLK to DOUT delay measured in the post-layout simulation.
Setup and hold are NOT characterised here: the file says so."""
import json, os, re, sys
from collections import defaultdict
import gdstk

COX = 8.32e-3        # F/m^2 for 4.15 nm gate oxide (SKY130 1.8 V devices), = 8.32 fF/um^2
PINL = {(68, 5): "met1", (69, 5): "met2", (70, 5): "met3", (71, 5): "met4"}
DRAW = {"met1": (68, 20), "met2": (69, 20), "met3": (70, 20), "met4": (71, 20)}

def subckts(text):
    S, cur = {}, None
    lines = []
    for l in text.splitlines():
        if l.startswith("+") and lines: lines[-1] += " " + l[1:]
        else: lines.append(l)
    for l in lines:
        t = l.split()
        if not t: continue
        if t[0].lower() == ".subckt": cur = t[1]; S[cur] = dict(pins=t[2:], items=[])
        elif t[0].lower() == ".ends": cur = None
        elif cur and t[0][0] in "Xx": S[cur]["items"].append(t)
    return S

def gate_area(S, top):
    """um^2 of gate area hanging on every net of `top`, flattened."""
    memo = {}
    def walk(name):
        if name in memo: return memo[name]
        acc = defaultdict(float)
        for t in S[name]["items"]:
            params = {k.lower(): v for k, v in (x.split("=", 1) for x in t if "=" in x)}
            pos = [x for x in t[1:] if "=" not in x]
            model = pos[-1]
            if model in S:
                sub = walk(model)
                m = dict(zip(S[model]["pins"], pos[:-1]))
                for n, a in sub.items():
                    if n in m: acc[m[n]] += a
            elif "fet" in model:
                w = float(params.get("w", 0)); l = float(params.get("l", 0))
                mult = float(params.get("m", params.get("mult", 1)))
                acc[pos[1]] += w * l * mult            # d g s b: gate is the 2nd node
        memo[name] = acc
        return acc
    return walk(top)

def wire_cap(pex, top, nets):
    c = defaultdict(float); inside = False
    for l in open(pex):
        t = l.split()
        if not t: continue
        if t[0].lower() == ".subckt": inside = t[1] == top
        elif t[0].lower() == ".ends": inside = False
        elif inside and t[0][0] in "Cc" and len(t) >= 4:
            v = t[3].rstrip("fF")
            try: f = float(v)
            except ValueError: continue
            for n in (t[1], t[2]):
                if n in nets: c[n] += f
    return c

def run(rows, cols, post_json=None):
    d = f"out/f06_{rows}x{cols}"; name = f"bank_{rows}x{cols}"
    lib = gdstk.read_gds(f"{d}/{name}.gds"); top = [c for c in lib.top_level() if c.name == name][0]
    (x0, y0), (x1, y1) = top.bounding_box()
    flat = top.copy(name + "_flat").flatten()
    polys = defaultdict(list)
    for p in flat.polygons:
        for k, v in DRAW.items():
            if (p.layer, p.datatype) == v: polys[k].append(p)
    pins = {}
    for lb in top.labels:
        if (lb.layer, lb.texttype) not in PINL or lb.text in pins: continue
        lay = PINL[(lb.layer, lb.texttype)]; x, y = lb.origin
        best = None
        for p in polys[lay]:
            if p.contain(lb.origin):
                (a, b), (c, e) = p.bounding_box()
                h = 0.5 if lay != "met4" else 2.0
                best = (max(a, x - h), max(b, y - h), min(c, x + h), min(e, y + h)); break
        if best: pins[lb.text] = (lay, best)
    ref = open(f"{d}/{name}_ref.spice").read(); S = subckts(ref)
    ga = gate_area(S, name)
    wc = wire_cap(f"{d}/{name}_pex.spice", name, set(pins))
    def sh(v): return round(v - x0, 3)
    def sv(v): return round(v - y0, 3)
    W, H = round(x1 - x0, 3), round(y1 - y0, 3)
    L = [f"VERSION 5.7 ;", "BUSBITCHARS \"[]\" ;", "DIVIDERCHAR \"/\" ;", "", f"MACRO {name}",
         "  CLASS BLOCK ;", "  ORIGIN 0 0 ;", f"  SIZE {W} BY {H} ;", "  SYMMETRY X Y ;"]
    for n, (lay, (a, b, c, e)) in sorted(pins.items()):
        use = "POWER" if n == "VDD" else "GROUND" if n == "GND" else "SIGNAL"
        dirn = "OUTPUT" if n.startswith("DOUT") else "INOUT" if use != "SIGNAL" else "INPUT"
        L += [f"  PIN {n}", f"    DIRECTION {dirn} ;", f"    USE {use} ;", "    PORT",
              f"      LAYER {lay} ;", f"        RECT {sh(a)} {sv(b)} {sh(c)} {sv(e)} ;", "    END", f"  END {n}"]
    L += ["  OBS", "    LAYER li1 ;", f"      RECT 0 0 {W} {H} ;", "    LAYER met1 ;", f"      RECT 0 0 {W} {H} ;",
          "    LAYER met2 ;", f"      RECT 0 0 {W} {H} ;", "    LAYER met3 ;", f"      RECT 0 0 {W} {H} ;",
          "    LAYER met4 ;"]
    for p in polys["met4"]:
        (a, b), (c, e) = p.bounding_box(); L.append(f"      RECT {sh(a)} {sv(b)} {sh(c)} {sv(e)} ;")
    L += ["  END", f"END {name}", "", "END LIBRARY", ""]
    open(f"{d}/{name}.lef", "w").write("\n".join(L))
    caps = {n: round(ga.get(n, 0) * COX * 1e3 + wc.get(n, 0), 2) for n in pins if n not in ("VDD", "GND")}  # fF
    post = json.load(open(post_json)) if post_json and os.path.exists(post_json) else None
    tacc = None
    if post:
        ts = [r.get("t_access_ps") for r in post["reads"] if r.get("t_access_ps")]
        tacc = max(ts) / 1000 if ts else None
    Lb = [f"/* {name}: generated by sramgen (Inside Silicon SRAM course). Typical corner, 1.8 V, 27 C.",
          "   Pin capacitance: gate area x Cox from the schematic + wire C from Magic PEX.",
          f"   CLK to DOUT: worst read in the post-layout simulation ({post_json}).",
          "   Hold: inputs must stay stable 0.5 ns after CLK falls (0.25 ns measured at the",
          "   sf corner, doubled). Setup is NOT characterised: inputs must be stable before",
          "   CLK rises and while CLK is high. Not for signoff. */",
          f"library ({name}_lib) {{", "  delay_model : table_lookup ;", "  time_unit : \"1ns\" ;",
          "  capacitive_load_unit (1, pf) ;", "  voltage_unit : \"1V\" ;", "  current_unit : \"1mA\" ;",
          "  nom_process : 1 ; nom_voltage : 1.8 ; nom_temperature : 27 ;",
          f"  cell ({name}) {{", f"    area : {round(W * H, 1)} ;", "    dont_touch : true ;", "    dont_use : true ;",
          "    is_macro_cell : true ;"]
    for n in sorted(caps):
        if n.startswith("DOUT"):
            Lb += [f"    pin ({n}) {{", "      direction : output ;", "      timing () {", "        related_pin : \"CLK\" ;",
                   "        timing_type : rising_edge ;", f"        cell_rise (scalar) {{ values (\"{tacc}\") ; }}",
                   f"        cell_fall (scalar) {{ values (\"{tacc}\") ; }}",
                   "        rise_transition (scalar) { values (\"0.2\") ; }", "        fall_transition (scalar) { values (\"0.2\") ; }",
                   "      }", "    }"]
        else:
            Lb += [f"    pin ({n}) {{", "      direction : input ;", f"      capacitance : {round(caps[n] / 1000, 5)} ;"]
            if n == "CLK": Lb.append("      clock : true ;")
            Lb.append("    }")
    Lb += ["  }", "}", ""]
    open(f"{d}/{name}.lib", "w").write("\n".join(Lb))
    r = dict(W=W, H=H, pins=len(pins), m4_obs=len(polys["met4"]), caps_fF=caps, t_clk_dout_ns=tacc)
    json.dump(r, open(f"{d}/abstract.json", "w"), indent=1)
    return r

if __name__ == "__main__":
    rows, cols = int(sys.argv[1]), int(sys.argv[2])
    print(json.dumps(run(rows, cols, f"out/f06_{rows}x{cols}/sim_post_tt.json"), indent=1))
