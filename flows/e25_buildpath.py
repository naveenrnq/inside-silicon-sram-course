"""Build a critical-path test layout: a full-height bank with one column group,
with the settings the full bank of that size uses.
usage: e25_buildpath.py name [rows] [cols_of_full_bank]"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sramgen import bank as B
name = sys.argv[1] if len(sys.argv) > 1 else "path_512x4"
rows = int(sys.argv[2]) if len(sys.argv) > 2 else 512
cols = int(sys.argv[3]) if len(sys.argv) > 3 else 128
lib, top, info, ref = B.build(rows, 4, name=name, wl_scale=2.0 if cols >= 128 else 1.0, strong_ctl=cols >= 128)
os.makedirs("out/e25_path", exist_ok=True)
lib.write_gds(f"out/e25_path/{top}.gds"); open(f"out/e25_path/{top}_ref.spice", "w").write(ref)
print(top, info["W"], info["H"], "tg", info["tg"])
