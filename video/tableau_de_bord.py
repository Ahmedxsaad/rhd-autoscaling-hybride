"""Tableau de bord (style Grafana) tracé à partir des séries Prometheus réelles d'une fenêtre de temps.

Mêmes requêtes que le tableau de bord Grafana provisionné (k8s/monitoring/grafana.yaml). Produit une image
fixe, ou une vidéo qui révèle les courbes au fil du temps (--anime).

Usage : python video/tableau_de_bord.py <debut_epoch> <fin_epoch> sortie.png|mp4 [--anime] [--titre "..."]
"""
import argparse
import pathlib
import subprocess
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "experiences"))
import banc  # noqa: E402

SV = "frontend|productcatalogservice|cartservice|recommendationservice|paymentservice"
POD = '"deployment", "$1", "pod", "(.*)-[a-z0-9]+-[a-z0-9]+$"'
PANNEAUX = [
    ("Charge entrante du frontend (req/s)",
     'sum(rate(request_total{namespace="boutique",direction="inbound",deployment="frontend"}[20s]))', None),
    ("Latence p95 du frontend (ms) — seuil SLO 500 ms",
     'histogram_quantile(0.95, sum by (le) (rate(response_latency_ms_bucket{namespace="boutique",'
     'direction="inbound",deployment="frontend"}[30s])))', 500),
    ("Réplicas en service par service piloté",
     f'count by (deployment) (up{{job="linkerd-proxy",deployment=~"{SV}"}} == 1)', None),
    ("Débit par service (req/s)",
     f'sum by (deployment) (rate(request_total{{namespace="boutique",direction="inbound",deployment=~"{SV}"}}[20s]))',
     None),
]
COUL = ["#73bf69", "#f2cc0c", "#8ab8ff", "#ff780a", "#f2495c", "#5794f2", "#b877d9"]
FOND, PANNEAU, TEXTE, GRILLE = "#111217", "#181b1f", "#ccccdc", "#2c3235"


def donnees(debut, fin):
    res = []
    for titre, req, seuil in PANNEAUX:
        series = banc.promql_plage(req, debut, fin, pas=5)
        res.append((titre, {dict(k).get("deployment", "frontend"): v for k, v in series.items()}, seuil))
    return res


def figure(panneaux, debut, fin, jusqua, titre):
    fig, axes = plt.subplots(2, 2, figsize=(19.2, 10.8), dpi=100, facecolor=FOND)
    fig.subplots_adjust(left=0.05, right=0.98, top=0.9, bottom=0.07, wspace=0.12, hspace=0.3)
    fig.text(0.05, 0.95, titre, color=TEXTE, fontsize=20, weight="bold")
    for ax, (t_pan, series, seuil) in zip(axes.flat, panneaux):
        ax.set_facecolor(PANNEAU)
        for i, (nom, pts) in enumerate(sorted(series.items())):
            xs = [t - debut for t, v in pts if t <= jusqua]
            ys = [v for t, v in pts if t <= jusqua]
            ax.plot(xs, ys, color=COUL[i % len(COUL)], lw=2.2, label=nom.replace("service", ""))
        if seuil:
            ax.axhline(seuil, color="#f2495c", ls="--", lw=1.5)
        ax.set_xlim(0, fin - debut)
        ax.set_title(t_pan, color=TEXTE, fontsize=15, loc="left")
        ax.tick_params(colors=TEXTE, labelsize=11)
        ax.grid(color=GRILLE)
        for s in ax.spines.values():
            s.set_color(GRILLE)
        ax.set_xlabel("temps (s)", color=TEXTE, fontsize=11)
        if len(series) > 1:
            ax.legend(fontsize=11, facecolor=PANNEAU, labelcolor=TEXTE, edgecolor=GRILLE, loc="upper left")
    return fig


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("debut", type=float)
    ap.add_argument("fin", type=float)
    ap.add_argument("sortie")
    ap.add_argument("--anime", action="store_true")
    ap.add_argument("--titre", default="Tableau de bord — agent hybride d'autoscaling (données Prometheus)")
    a = ap.parse_args()
    p = donnees(a.debut, a.fin)
    if not a.anime:
        figure(p, a.debut, a.fin, a.fin, a.titre).savefig(a.sortie, facecolor=FOND)
        return
    # vidéo : une image toutes les 5 s de données, 10 images/s (accéléré ×50)
    ff = subprocess.Popen(["nice", "-n", "19", "ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-r", "10",
                           "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-vf", "fps=15", a.sortie],
                          stdin=subprocess.PIPE)
    t = a.debut
    while t <= a.fin + 5:
        fig = figure(p, a.debut, a.fin, t, a.titre + "   (accéléré ×50)")
        fig.savefig(ff.stdin, format="png", facecolor=FOND)
        plt.close(fig)
        t += 5
    ff.stdin.close()
    ff.wait()


if __name__ == "__main__":
    main()
