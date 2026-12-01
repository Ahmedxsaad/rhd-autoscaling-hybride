"""Figure du pitch : HPA natif contre agent hybride sur une même exécution (trace Wikipédia jamais vue).

Usage : python video/figure_pitch.py [campagne] [graine]     (défaut : wikimedia 33)
Sortie : video/clips/pitch_comparaison.png
"""
import pathlib
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "experiences"))
import analyser  # noqa: E402

campagne = sys.argv[1] if len(sys.argv) > 1 else "wikimedia"
graine = int(sys.argv[2]) if len(sys.argv) > 2 else 33
L = analyser.seuil_slo()
runs = {}
for d in (RACINE / "resultats" / "brut" / campagne).glob(f"*_g{graine}"):
    r = analyser.charger_execution(d)
    if r and r[0]["config"] in ("C1_hpa", "C4_hybride"):
        runs[r[0]["config"]] = r

plt.rcParams.update({"font.size": 15, "axes.spines.top": False, "axes.spines.right": False})
fig, axes = plt.subplots(3, 1, figsize=(13, 7.2), sharex=True, gridspec_kw={"height_ratios": [1, 1, 1.4]})
m0 = runs["C1_hpa"][0]
prof = pd.read_csv(RACINE / "charge" / "profils" / campagne / f"{m0['profil']}_g{graine}.csv")
axes[0].fill_between(prof.t_s - m0["prechauffage_s"], prof.utilisateurs, color="#bbbbbb")
axes[0].set_ylabel("utilisateurs")
styles = {"C1_hpa": ("#7f7f7f", "HPA natif de Kubernetes"), "C4_hybride": ("#2ca02c", "Notre agent hybride")}
for c, (m, loc, ag) in runs.items():
    couleur, nom = styles[c]
    t0 = m["debut_charge"] + m["prechauffage_s"]
    g = ag[(ag.service == "frontend") & (ag.t <= m["fin_charge"])]
    axes[1].step(g.t - t0, g.prets, where="post", color=couleur, lw=2.5, label=nom)
    pts, p95 = analyser.p95_glissante(loc, t0, m["fin_charge"])
    axes[2].plot(pts - t0, p95, color=couleur, lw=2.5, label=nom)
    if c == "C1_hpa":
        axes[2].fill_between(pts - t0, L, p95, where=p95 > L, color="#d62728", alpha=0.35, interpolate=True,
                             label="SLO violé")
axes[1].set_ylabel("réplicas\nfrontend")
axes[2].axhline(L, color="#d62728", ls="--", lw=1.5)
axes[2].text(5, L * 1.04, "objectif : p95 < 500 ms", color="#d62728", fontsize=13, va="bottom")
axes[2].set_ylabel("latence p95 (ms)")
axes[2].set_xlabel("temps (s)")
axes[2].set_xlim(0, m0["fin_charge"] - m0["debut_charge"] - m0["prechauffage_s"])
axes[2].legend(loc="upper right", ncol=3, frameon=False, fontsize=13)
for ax in axes:
    ax.grid(alpha=0.25)
fig.tight_layout()
sortie = RACINE / "video" / "clips" / "pitch_comparaison.png"
sortie.parent.mkdir(exist_ok=True)
fig.savefig(sortie, dpi=150)
print(sortie.relative_to(RACINE))
