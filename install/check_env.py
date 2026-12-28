"""Checks every tool the course uses with a tiny real job, and prints OK or FAIL.

    python install/check_env.py
"""
import os, re, shutil, subprocess, sys, tempfile

PDK_ROOT = os.environ.get("PDK_ROOT", os.path.expanduser("~/pdk"))
TECH = os.path.join(PDK_ROOT, "sky130A")
ok_all = True

def report(name, ok, detail=""):
    global ok_all
    ok_all &= ok
    print(f"{name:<22}{'OK' if ok else 'FAIL'}  {detail}")

def run(cmd, inp=None, cwd=None, t=120):
    r = subprocess.run(cmd, input=inp, capture_output=True, text=True, cwd=cwd, timeout=t)
    return r.stdout + r.stderr

# 1. the PDK
need = ["libs.tech/magic/sky130A.tech", "libs.tech/netgen/sky130A_setup.tcl",
        "libs.tech/ngspice/sky130.lib.spice", "libs.ref/sky130_fd_sc_hd/gds/sky130_fd_sc_hd.gds"]
miss = [n for n in need if not os.path.exists(os.path.join(TECH, n))]
report("SKY130 PDK", not miss, TECH if not miss else "missing " + ", ".join(miss))

# 2. Magic: load the tech file and report its version
with tempfile.TemporaryDirectory() as d:
    out = run(["magic", "-dnull", "-noconsole", "-rcfile", os.path.join(TECH, "libs.tech/magic/sky130A.magicrc")],
              "puts \"VER [version]\"\nputs \"TECH [tech name]\"\nquit -noprompt\n", cwd=d)
    v = re.search(r"Magic (\d+\.\d+ revision \d+)", out) or re.search(r"VER (\S+)", out); t = re.search(r"TECH (\S+)", out)
    report("Magic", bool(v and t and t.group(1) == "sky130A"), f"{v.group(1) if v else '?'} tech {t.group(1) if t else '?'}")

# 3. Netgen
out = run(["netgen", "-batch", "quit"]) if shutil.which("netgen") else ""
v = re.search(r"Netgen (\S+)", out)
report("Netgen", bool(v), v.group(1) if v else "not found")

# 4. ngspice: simulate one SKY130 inverter and check that it inverts
deck = f""".lib {TECH}/libs.tech/ngspice/sky130.lib.spice tt
XP1 o1 0 vdd vdd sky130_fd_pr__pfet_01v8 w=0.84 l=0.15
XN1 o1 0 0 0 sky130_fd_pr__nfet_01v8 w=0.42 l=0.15
XP2 o2 vdd vdd vdd sky130_fd_pr__pfet_01v8 w=0.84 l=0.15
XN2 o2 vdd 0 0 sky130_fd_pr__nfet_01v8 w=0.42 l=0.15
VDD vdd 0 1.8
.control
op
echo NV $&v(o1) $&v(o2)
.endc
.end
"""
with tempfile.TemporaryDirectory() as d:
    p = os.path.join(d, "inv.spice"); open(p, "w").write(deck)
    out = run(["ngspice", "-b", p], cwd=d)
    m = re.search(r"NV (\S+) (\S+)", out); ver = re.search(r"ngspice-(\d+)", out + run(["ngspice", "-v"]))
    good = bool(m) and float(m.group(1)) > 1.7 and float(m.group(2)) < 0.1
    report("ngspice + models", good, (f"ngspice {ver.group(1) if ver else '?'}, inverter out {float(m.group(1)):.2f} V / {float(m.group(2)):.3f} V" if m else "no result"))

# 5. Xschem and Yosys
out = run(["xschem", "-v"]) if shutil.which("xschem") else ""
v = re.search(r"XSCHEM V(\S+)", out, re.I)
report("Xschem", bool(v), v.group(1) if v else "not found")
out = run(["yosys", "-V"]) if shutil.which("yosys") else ""
v = re.search(r"Yosys (\S+)", out)
report("Yosys", bool(v), v.group(1) if v else "not found")

# 6. Python packages
for mod in ("gdstk", "klayout.db", "numpy", "shapely", "networkx"):
    try:
        m = __import__(mod, fromlist=["x"])
        report("python " + mod, True, getattr(m, "__version__", ""))
    except Exception as e:
        report("python " + mod, False, str(e))

print("ALL OK" if ok_all else "SOMETHING FAILED, see above")
sys.exit(0 if ok_all else 1)
