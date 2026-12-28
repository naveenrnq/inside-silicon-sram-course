"""Episode 25: plot one read on the post-layout critical path (usage: e25_plot.py top out.png)."""
import sys, numpy as np, matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
D = "out/e25_path"; top = sys.argv[1]; out = sys.argv[2]
names = [l.strip().split('.')[-1].split('/')[-1] for l in open(f"{D}/wave_{top}_tt_27_nodes.txt") if l.strip()]
A = np.loadtxt(f"{D}/wave_{top}_tt_27.txt"); t = A[:, 0] * 1e9; V = {n: A[:, 2 * i + 1] for i, n in enumerate(names)}
t0 = 55.0; m = (t > t0 - 0.5) & (t < t0 + 5.0)
plt.style.use("dark_background")
fig, ax = plt.subplots(2, 1, figsize=(12.8, 7.2), sharex=True, facecolor="#0b1730")
for a in ax: a.set_facecolor("#0b1730"); a.grid(alpha=0.2)
for n, c, lab in (("CLK", "#9aa7bd", "CLK"), ("pchgb", "#f2b84b", "PCHGB"), ("wl510", "#4bc0f2", "word line 510"),
                  ("sae", "#e0607e", "sense enable"), ("DOUT0", "#7ee081", "DOUT")):
    ax[0].plot(t[m] - t0, V[n][m], color=c, lw=2, label=lab)
ax[0].set_ylabel("V"); ax[0].legend(loc="center right", fontsize=11); ax[0].set_title("Reading a 1 from row 510, column 3", fontsize=15)
ax[1].plot(t[m] - t0, V["bl3"][m], color="#4bc0f2", lw=2, label="BL3")
ax[1].plot(t[m] - t0, V["blb3"][m], color="#f2b84b", lw=2, label="BLB3")
ax[1].set_ylabel("V"); ax[1].set_xlabel("ns after the clock rises"); ax[1].legend(loc="lower left", fontsize=11)
fig.tight_layout(); fig.savefig(out, dpi=150, facecolor=fig.get_facecolor()); print(out)
