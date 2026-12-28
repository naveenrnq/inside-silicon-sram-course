"""Episode 26: bar charts of the shape sweep (out/e26/sweep.json)."""
import json, sys, matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
rows = json.load(open("out/e26/sweep.json")); out = sys.argv[1]
lab = [f"{r['rows']} \u00d7 {r['cols']}\n{r['bits']} bit" for r in rows]
data = [("area (1000 um\u00b2)", [r["area_um2"] / 1000 for r in rows], "#38bdf8", "{:.0f}"),
        ("access time (ps)", [r["t_access_ps"] for r in rows], "#f59e0b", "{:.0f}"),
        ("read energy per bit (pJ)", [r["e_read_pj"] / r["bits"] for r in rows], "#4ade80", "{:.3g}")]
plt.style.use("dark_background")
fig, ax = plt.subplots(1, 3, figsize=(14, 5.2), facecolor="#0b1120")
for a, (t, v, c, f) in zip(ax, data):
    a.set_facecolor("#0b1120"); b = a.bar(lab, v, color=c, width=0.6); a.set_title(t, fontsize=16)
    for bb, x in zip(b, v): a.text(bb.get_x() + bb.get_width() / 2, x, f.format(x), ha="center", va="bottom", fontsize=12)
    a.grid(axis="y", alpha=0.2); a.spines[["top", "right"]].set_visible(False); a.tick_params(labelsize=13)
fig.suptitle("The same 1 Kb, three shapes (schematic, tt, 27 C; each DRC 0, LVS match)", fontsize=14)
fig.tight_layout(); fig.savefig(out, dpi=150, facecolor=fig.get_facecolor()); print(out)
