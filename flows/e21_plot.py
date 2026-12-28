"""Episode 21: the 4 Kb post-layout read that fails with an NMOS-only column mux
(waveforms from a probe run on the extracted bank)."""
import sys, numpy as np, matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
src, out = sys.argv[1], sys.argv[2]
names = [l.strip().split('/')[-1] for l in open(src.replace(".txt", "_nodes.txt")) if l.strip()]
A = np.loadtxt(src); t = A[:, 0] * 1e9; V = {n: A[:, 2 * i + 1] for i, n in enumerate(names)}
t0 = 15.0; m = (t > t0 - 0.3) & (t < t0 + 5.0)
plt.style.use("dark_background")
fig, ax = plt.subplots(2, 1, figsize=(12.8, 7.2), sharex=True, facecolor="#0b1730")
for a in ax: a.set_facecolor("#0b1730"); a.grid(alpha=0.2)
for n, c, lab in (("CLK", "#9aa7bd", "CLK"), ("wl17", "#4bc0f2", "word line 17"), ("sae", "#e0607e", "sense enable"), ("DOUT0", "#7ee081", "DOUT0 (should be 1)")):
    ax[0].plot(t[m] - t0, V[n][m], color=c, lw=2, label=lab)
ax[0].set_ylabel("V"); ax[0].legend(loc="center right", fontsize=11); ax[0].set_title("4 Kb bank after layout, reading a 1: NMOS-only column mux", fontsize=15)
ax[1].plot(t[m] - t0, V["br0"][m], color="#f2b84b", lw=2, label="bit line bar BR0")
ax[1].plot(t[m] - t0, V["a_402_1956#"][m], color="#e0607e", lw=2, ls="--", label="data line DR (into the sense amp)")
ax[1].plot(t[m] - t0, V["a_233_1956#"][m], color="#4bc0f2", lw=2, ls="--", label="data line DL")
ks = np.where(m & (V["sae"] > 0.9))[0][0]
ax[1].axvline(t[ks] - t0, color="#e0607e", alpha=0.6); ax[1].text(t[ks] - t0 + 0.05, 0.4, "sense amp fires", color="#e0607e", fontsize=12)
ax[1].set_ylabel("V"); ax[1].set_xlabel("ns after the clock rises"); ax[1].legend(loc="lower left", fontsize=11)
fig.tight_layout(); fig.savefig(out, dpi=150, facecolor=fig.get_facecolor()); print(out, round(t[ks] - t0, 2), round(float(V["br0"][ks]), 3))
