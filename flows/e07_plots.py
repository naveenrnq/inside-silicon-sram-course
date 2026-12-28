"""Episode 7 plots: read SNM and write margin across process corners and
temperature (from out/e06/results.json), plus a corner drive check."""
import json, os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
BG = "#08101e"
r = json.load(open("out/e06/results.json"))
OUT = "/home/user/nv_course/episodes/assets"
plt.style.use("dark_background")
plt.rcParams.update({"font.size": 15})
names = {"tt": "tt", "ss": "ss", "ff": "ff", "sf": "sf\n(fast N, slow P)", "fs": "fs\n(slow N, fast P)"}
order = ["tt", "ss", "ff", "sf", "fs"]
temps = [-40, 27, 125]
cols = {-40: "#7dd3fc", 27: "#38bdf8", 125: "#f59e0b"}
for key, lab, fn, lim in (("read_snm", "read SNM (mV)", "e07_corners_read.png", None),
                          ("wm", "write margin (mV)", "e07_corners_write.png", None)):
    f, a = plt.subplots(figsize=(12, 6), dpi=160); f.patch.set_facecolor(BG); a.set_facecolor(BG)
    a.grid(alpha=0.15, axis="y")
    w = 0.26
    for j, t in enumerate(temps):
        xs, ys = [], []
        for i, c in enumerate(order):
            v = next(x for x in r["corners"] if x["corner"] == c and x["temp"] == t)[key] * 1000
            xs.append(i + (j - 1) * w); ys.append(v)
        b = a.bar(xs, ys, w * 0.95, color=cols[t], label=f"{t} C")
        for x, y in zip(xs, ys):
            a.text(x, y + 6, f"{y:.0f}", ha="center", fontsize=11, color="#e2e8f0")
    a.set_xticks(range(len(order))); a.set_xticklabels([names[c] for c in order])
    a.set_ylabel(lab); a.legend(frameon=False, ncol=3, loc="upper left")
    worst = min((x for x in r["corners"]), key=lambda x: x[key])
    a.set_title(f"{lab.split(' (')[0]} across corners: worst {worst[key]*1000:.0f} mV at {worst['corner']} {worst['temp']} C")
    a.set_ylim(0, max(x[key] for x in r["corners"]) * 1000 * 1.18)
    f.tight_layout(); f.savefig(os.path.join(OUT, fn), facecolor=BG); plt.close(f)
print("ok")
