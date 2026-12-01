"""Figures du rapport qui ne dépendent pas des campagnes : profils de charge et calibration.

Usage : python experiences/figures_rapport.py  → resultats/figures/{profils,calibration}.{pdf,png}
"""
import pathlib
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "charge"))
import profils  # noqa: E402

FIG = RACINE / "resultats" / "figures"
FIG.mkdir(parents=True, exist_ok=True)


def sauver(fig, nom):
    fig.savefig(FIG / f"{nom}.pdf", bbox_inches="tight")
    fig.savefig(FIG / f"{nom}.png", bbox_inches="tight", dpi=160)
    plt.close(fig)


def fig_profils():
    fig, axes = plt.subplots(2, 2, figsize=(7.2, 3.6), sharex=True, sharey=True)
    for ax, (nom, titre, g) in zip(axes.flat, [("rafales", "rafales (campagne principale)", 11),
                                               ("paliers", "rampes et plateaux", 21),
                                               ("wikimedia", "trace Wikipédia rejouée (jamais vue)", 31),
                                               ("normale", "normale + rafales ciblées panier", 41)]):
        s = profils.construire(nom, g)
        t = range(-profils.PRECHAUFFAGE, len(s) - profils.PRECHAUFFAGE)
        ax.plot(t, s, color="black", lw=1)
        if nom == "normale":
            c = profils.construire("rafale_panier", g)
            ax.plot(t, c, color="#d62728", lw=1, label="charge ciblée panier")
            ax.legend(fontsize=7, loc="upper right")
        ax.axvspan(-profils.PRECHAUFFAGE, 0, color="grey", alpha=0.15)
        ax.set_title(titre, fontsize=8)
        ax.grid(alpha=0.3)
    for ax in axes[:, 0]:
        ax.set_ylabel("utilisateurs")
    for ax in axes[1]:
        ax.set_xlabel("temps (s) ; zone grise : préchauffage")
    sauver(fig, "profils")


def fig_calibration():
    d = pd.read_csv(RACINE / "resultats" / "calibration" / "paliers.csv")
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(7.2, 2.7))
    styles = {"frontend": ("#1f77b4", "frontend"), "cartservice": ("#d62728", "cartservice"),
              "recommendationservice": ("#2ca02c", "recommendation")}
    for s, (c, lab) in styles.items():
        x = d[d.service == s].sort_values("rps")
        a1.plot(x.rps, x.p95_ms, marker="o", ms=3, color=c, label=lab)
        lim = {"frontend": 0.15, "cartservice": 0.3, "recommendationservice": 0.3}[s]
        a2.plot(x.rps, 100 * x.cpu / lim, marker="o", ms=3, color=c, label=lab)
    a1.set_yscale("log")
    a1.set_xlabel("débit du service, 1 réplica (req/s)")
    a1.set_ylabel("latence p95 du service (ms)")
    a2.axhline(50, color="grey", ls="--", lw=1)
    a2.text(2, 53, "cible du HPA (50 %)", fontsize=7, color="grey")
    a2.set_xlabel("débit du service, 1 réplica (req/s)")
    a2.set_ylabel("CPU (% de la limite)")
    for a in (a1, a2):
        a.grid(alpha=0.3)
        a.legend(fontsize=7)
    fig.tight_layout()
    sauver(fig, "calibration")


if __name__ == "__main__":
    fig_profils()
    fig_calibration()
    print(f"figures dans {FIG}")
