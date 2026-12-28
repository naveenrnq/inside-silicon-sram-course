"""Episode 15: Yosys maps Verilog onto OUR cells (Liberty written from the
real layouts), then our own placer and router build the block, and
Magic + Netgen check it."""
import json, os, subprocess, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sramgen import logic as LG, verify as V
OUT = "out/e15"; os.makedirs(OUT, exist_ok=True)
lib = os.path.abspath(f"{OUT}/nv_cells.lib"); open(lib, "w").write(LG.liberty())
top = sys.argv[1] if len(sys.argv) > 1 else "bank_select"
src = os.path.abspath(f"{OUT}/{top}.v")
js = os.path.abspath(f"{OUT}/{top}_mapped.json")
abcs = os.path.abspath(f"{OUT}/map.abc")
open(abcs, "w").write("strash\nmap\ntopo\n")      # area mapping: no timing tables in our Liberty
script = (f"read_verilog {src}; synth -top {top} -flatten; abc -liberty {lib} -script {abcs}; "
          f"opt_clean; stat -liberty {lib}; write_json {js}")
t = time.time()
r = subprocess.run(["yosys", "-q", "-p", script], capture_output=True, text=True)
open(f"{OUT}/{top}_yosys.log", "w").write(r.stdout + r.stderr)
gates, ins, outs = LG.from_yosys_json(js, top)
kinds = {}
for g in gates:
    kinds[g.kind] = kinds.get(g.kind, 0) + 1
asm, info = LG.place_and_route(f"{top}_blk", gates, ins, outs, max_w=40.0, gap=0.43)
gds = f"{OUT}/{top}_blk.gds"; asm.dw.write_gds(gds)
d = V.magic_drc(gds, asm.name, OUT)
sp = V.magic_extract(gds, asm.name, OUT)
ref = f"{OUT}/{top}_ref.spice"; open(ref, "w").write(LG.block_spice(asm.name, gates, ins + outs))
l = V.netgen_lvs(sp, asm.name, ref, asm.name, OUT)
res = dict(top=top, gates=len(gates), kinds=kinds, W=info["W"], H=info["H"], failed=info["failed"],
           drc=d["count"], lvs=l["match"], seconds=round(time.time() - t, 1))
json.dump(res, open(f"{OUT}/{top}_results.json", "w"), indent=1)
print(res)
