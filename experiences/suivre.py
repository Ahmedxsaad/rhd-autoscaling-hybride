"""Tableau de bord en terminal : affiche chaque cycle de l'agent (lu dans sa trace CSV) au fil de l'eau.

Usage : python experiences/suivre.py resultats/brut/demo/<nom>/agent.csv
"""
import csv
import os
import sys
import time

COUL = {"nominal": "\033[32m", "repli": "\033[33m", "reactif": "\033[36m", "": "\033[0m"}
RAZ = "\033[0m"


def lignes(chemin):
    while not os.path.exists(chemin):
        time.sleep(1)
    with open(chemin) as f:
        en_tete = None
        while True:
            ligne = f.readline()
            if not ligne:
                time.sleep(0.5)
                continue
            if en_tete is None:
                en_tete = next(csv.reader([ligne]))
                continue
            yield dict(zip(en_tete, next(csv.reader([ligne]))))


def court(s):
    return s.replace("service", "")[:14]


def main():
    cycle, bloc = None, []
    for r in lignes(sys.argv[1]):
        if cycle is not None and r["cycle"] != cycle:
            afficher(bloc)
            bloc = []
        cycle = r["cycle"]
        bloc.append(r)


def afficher(bloc):
    r0 = bloc[0]
    slo = "\033[32mSLO respecté\033[0m" if r0["slo_ok"] == "1" else "\033[31mSLO violé\033[0m"
    suspect = f"  service saturé suspecté : \033[31m{r0['suspect']}\033[0m" if r0["suspect"] else ""
    print(f"\n\033[1mcycle {r0['cycle']}  t={r0['t_rel']} s  stratégie={r0['strategie']}\033[0m  {slo}{suspect}")
    print(f"  {'service':14} {'λ req/s':>8} {'p95 ms':>8} {'prêts':>5} {'λ̂q(k_s)':>9} {'r_pred':>6} "
          f"{'r_react':>7} {'r_cible':>7}  mode")
    for r in bloc:
        mode = r["mode"]
        c = COUL.get(mode.split("+")[0], "")
        fleche = "▲" if r["r_cible"] and r["r_cible"] != "" and float(r["r_cible"]) > float(r["consigne"]) else \
                 ("▼" if r["r_cible"] and float(r["r_cible"]) < float(r["consigne"]) else " ")
        print(f"  {court(r['service']):14} {r['lam'] or '-':>8} {r['p95_ms'] or '-':>8} {r['prets']:>5} "
              f"{r['lam_q_ks'] or '-':>9} {r['r_pred'] or '-':>6} {r['r_react'] or '-':>7} "
              f"{(r['r_cible'] or '-') + fleche:>7}  {c}{mode}{RAZ}")
    sys.stdout.flush()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
