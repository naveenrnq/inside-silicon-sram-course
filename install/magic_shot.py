"""Screenshot Magic's real window showing a GDS cell, using a virtual display (xvfb), no monitor needed.

    python install/magic_shot.py file.gds CELL out.png [--tcl "extra magic commands"] [--box x0 y0 x1 y1]
"""
import argparse, os, subprocess, tempfile

ap = argparse.ArgumentParser()
ap.add_argument("gds"); ap.add_argument("cell"); ap.add_argument("png")
ap.add_argument("--tcl", default="")
ap.add_argument("--box", nargs=4, type=float, help="zoom to this box, in microns")
a = ap.parse_args()
pdk = os.environ.get("PDK_ROOT", os.path.expanduser("~/pdk"))
rc = f"{pdk}/sky130A/libs.tech/magic/sky130A.magicrc"
d = tempfile.mkdtemp()
raw = os.path.join(d, "shot.png")
zoom = f"box {a.box[0]}um {a.box[1]}um {a.box[2]}um {a.box[3]}um\nfindbox zoom\nbox 0 0 0 0\n" if a.box else "view\n"
tcl = f"""gds read {os.path.abspath(a.gds)}
load {a.cell}
select top cell
expand
select clear
{zoom}{a.tcl}
update idletasks
after 2500
exec import -window root {raw}
quit -noprompt
"""
open(os.path.join(d, "s.tcl"), "w").write(tcl)
env = dict(os.environ, PDK_ROOT=pdk)
subprocess.run(["xvfb-run", "-a", "-s", "-screen 0 1600x1000x24", "magic", "-d", "XR", "-rcfile", rc, os.path.join(d, "s.tcl")],
               env=env, cwd=d, capture_output=True, timeout=300)
from PIL import Image
Image.open(raw).crop((100, 100, 1300, 990)).save(a.png)
print("saved", a.png)
