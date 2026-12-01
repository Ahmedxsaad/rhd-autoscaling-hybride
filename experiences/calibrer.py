"""Calibration du banc (semaine 3 du planning) :
  1. rampe de charge sur un réplica par service → coût CPU par requête et capacité µ_s d'un réplica ;
  2. mise à l'échelle 1 → 2 répétée → délai de démarrage T_start d'un réplica.
Résultats : resultats/calibration/{rampe.csv, demarrage.csv, calibration.json}
"""
import json
import sys
import threading
import time

import numpy as np
import pandas as pd

import banc

SORTIE = banc.RACINE / "resultats" / "calibration"
SORTIE.mkdir(parents=True, exist_ok=True)
CFG = banc.charger_config()
PILOTES = CFG["services"]
NS = 'namespace="boutique"'
POD_VERS_DEP = '"deployment", "$1", "pod", "(.*)-[a-z0-9]+-[a-z0-9]+$"'

REQ = {
    "rps": f'sum by (deployment) (rate(request_total{{{NS},direction="inbound"}}[20s]))',
    "p95_ms": f'histogram_quantile(0.95, sum by (deployment, le) '
              f'(rate(response_latency_ms_bucket{{{NS},direction="inbound"}}[20s])))',
    "cpu": f'sum by (deployment) (label_replace(rate(container_cpu_usage_seconds_total'
           f'{{{NS},container!="",container!="linkerd-proxy",container!="POD"}}[20s]), {POD_VERS_DEP}))',
    "bridage": f'sum by (deployment) (label_replace(rate(container_cpu_cfs_throttled_periods_total'
               f'{{{NS},container!="linkerd-proxy"}}[20s]), {POD_VERS_DEP})) / sum by (deployment) '
               f'(label_replace(rate(container_cpu_cfs_periods_total{{{NS},container!="linkerd-proxy"}}[20s]),'
               f' {POD_VERS_DEP}))',
}


def rampe(niveaux=(10, 25, 40, 55, 70, 85, 100, 115, 130, 150), palier=60):
    """Charge en paliers de `palier` secondes, un réplica par service piloté ; mesure en fin de palier."""
    for s in PILOTES:
        banc.mettre_replicas(s, 1)
    banc.attendre_prets(PILOTES)
    time.sleep(20)
    serie = np.repeat(niveaux, palier)
    banc.ecrire_profil("profils/calibration_paliers.csv", serie)
    debut = time.time()
    banc.lancer_locust("calibration", "profils/calibration_paliers.csv", "calibration/paliers_locust.csv", graine=7)
    banc.attendre_job("calibration", 1800)
    d0 = pd.read_csv(banc.RACINE / "resultats" / "calibration" / "paliers_locust.csv")
    t0 = d0.t.min() - 1  # premier envoi ≈ début du profil
    fen = {"rps": "40s", "p95_ms": "40s", "cpu": "50s", "bridage": "50s"}
    lignes = []
    for i, n in enumerate(niveaux):
        t_fin = t0 + (i + 1) * palier - 2
        for nom, req in REQ.items():
            for dep, v in banc.par_deploiement(req.replace("[20s]", f"[{fen[nom]}]"), t=t_fin).items():
                lignes.append({"utilisateurs": n, "service": dep, "mesure": nom, "valeur": v})
        e2e = d0[(d0.t > t_fin - 40) & (d0.t <= t_fin)]
        lignes.append({"utilisateurs": n, "service": "_client", "mesure": "p95_ms", "valeur": e2e.latence_ms.quantile(.95)})
        lignes.append({"utilisateurs": n, "service": "_client", "mesure": "rps", "valeur": len(e2e) / 40})
    df = pd.DataFrame(lignes).pivot_table(index=["utilisateurs", "service"], columns="mesure",
                                          values="valeur").reset_index()
    df.to_csv(SORTIE / "paliers.csv", index=False)
    return df


# Services dont la saturation ne se voit pas sur le CPU (limités par la concurrence) : µ = coude de latence.
LIMITES_PAR_CONCURRENCE = ["cartservice"]


def capacites(df):
    """µ_s, débit soutenable par un réplica.

    Services limités par le CPU : µ_s = limite CPU / coût CPU par requête, mesuré en régime établi (60 utilisateurs,
    assez de réplicas pour éviter le bridage) ; à défaut, sur les paliers où le CPU reste < 80 % de la limite.
    Services limités par la concurrence : µ_s = débit du dernier palier avant le coude de latence
    (p95 > 5 × p95 du premier palier et > 50 ms sur au moins 2 des 3 paliers suivants)."""
    res = {}
    for s in PILOTES:
        d = df[(df.service == s) & (df.rps > 0.5)].sort_values("utilisateurs")
        limite = CFG["limite_cpu"][s]
        sain = d[d.cpu < 0.8 * limite]
        cout = float(np.median(sain.cpu / sain.rps)) if len(sain) else float("nan")
        if (SORTIE / "regime.csv").exists():  # préférer le coût mesuré en régime établi, sans bridage
            r = pd.read_csv(SORTIE / "regime.csv").set_index("service")
            if s in r.index and r.loc[s, "rps"] > 1:
                cout = float(r.loc[s, "cpu"] / r.loc[s, "rps"])
        mu_cpu = limite / cout
        seuil = max(5 * d.p95_ms.iloc[0], 50.0)
        depasse = (d.p95_ms > seuil).values
        # coude : premier palier à partir duquel au moins 2 des 3 paliers dépassent (pics isolés ignorés)
        i_coude = next((i for i in range(len(d)) if depasse[i] and depasse[i:i + 3].sum() >= 2), None)
        mu_lat = float(d.rps.iloc[i_coude - 1]) if i_coude else float(d.rps.max())
        mu = mu_lat if s in LIMITES_PAR_CONCURRENCE else mu_cpu
        res[s] = {"cout_cpu_par_requete_ms": round(1000 * cout, 3), "limite_cpu": limite,
                  "mu_cpu": round(mu_cpu, 1), "mu_coude_latence": round(mu_lat, 1), "mu": round(mu, 1),
                  "critere": "coude de latence" if s in LIMITES_PAR_CONCURRENCE else "CPU",
                  "rps_max_observe": round(float(d.rps.max()), 1)}
    return res


def regime(replicas, utilisateurs=60, duree=110):
    """Régime établi à forte charge avec assez de réplicas : coût CPU par requête hors bridage."""
    for s, n in replicas.items():
        banc.mettre_replicas(s, n)
    banc.attendre_prets(list(replicas))
    time.sleep(15)
    banc.ecrire_profil("profils/calibration_regime.csv", [utilisateurs] * duree)
    banc.lancer_locust("calibration", "profils/calibration_regime.csv", "calibration/regime_locust.csv", graine=8)
    time.sleep(duree - 10)
    mes = {k: banc.par_deploiement(r.replace("[20s]", "[60s]")) for k, r in REQ.items()}
    banc.attendre_job("calibration", 600)
    d = pd.read_csv(SORTIE / "regime_locust.csv")
    d = d[d.t > d.t.min() + 40]
    lignes = [{"service": s, "replicas": replicas.get(s, 1), **{k: mes[k].get(s, float("nan")) for k in mes}}
              for s in sorted(mes["rps"])]
    lignes.append({"service": "_client", "rps": len(d) / (d.t.max() - d.t.min()), "p95_ms": d.latence_ms.quantile(.95)})
    df = pd.DataFrame(lignes)
    df["cout_cpu_ms"] = 1000 * df.cpu / df.rps
    df.to_csv(SORTIE / "regime.csv", index=False)
    for s in replicas:
        banc.mettre_replicas(s, 1)
    return df


def demarrage(repetitions=3):
    """T_start : de l'ordre de mise à l'échelle jusqu'au réplica prêt (Linkerd compris)."""
    lignes = []
    for s in PILOTES:
        for i in range(repetitions):
            banc.mettre_replicas(s, 1)
            banc.attendre_prets([s])
            time.sleep(3)
            t0 = time.time()
            banc.mettre_replicas(s, 2)
            while banc.replicas(s)[1] < 2:
                time.sleep(0.25)
            lignes.append({"service": s, "essai": i, "t_start_s": time.time() - t0})
            print(f"  {s} essai {i}: {lignes[-1]['t_start_s']:.1f} s", flush=True)
        banc.mettre_replicas(s, 1)
    df = pd.DataFrame(lignes)
    df.to_csv(SORTIE / "demarrage.csv", index=False)
    return df


if __name__ == "__main__":
    etapes = sys.argv[1:] or ["rampe", "demarrage"]
    resume = json.loads((SORTIE / "calibration.json").read_text()) if (SORTIE / "calibration.json").exists() else {}
    if "rampe" in etapes:
        print("Charge en paliers (≈11 min)...", flush=True)
        resume["capacites"] = capacites(rampe())
    if "regime" in etapes:
        print("Régime établi (≈3 min)...", flush=True)
        r = regime({"frontend": 4, "productcatalogservice": 1, "cartservice": 2, "recommendationservice": 2,
                    "paymentservice": 1})
        print(r.round(3).to_string(index=False), flush=True)
    if "capacites" in etapes:  # recalcul seul, à partir de paliers.csv
        resume["capacites"] = capacites(pd.read_csv(SORTIE / "paliers.csv"))
    if "demarrage" in etapes:
        print("Mesure du délai de démarrage...", flush=True)
        d = demarrage()
        resume["t_start_s"] = d.groupby("service").t_start_s.median().to_dict()
    (SORTIE / "calibration.json").write_text(json.dumps(resume, indent=2, ensure_ascii=False))
    print(json.dumps(resume, indent=2, ensure_ascii=False))
