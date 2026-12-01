"""Campagnes comparatives C1 à C4 sur le cluster (protocole du chapitre 5 de la conception).

Usage :  python experiences/campagne.py <plan> [--essai]
  plans : voir PLANS ci-dessous ; --essai fait une seule exécution courte pour vérifier la chaîne.

Équité : mêmes bornes, même période, mêmes profils et graines, même préchauffage, mêmes limites de
ressources ; l'ordre des configurations est mélangé à chaque répétition (bruit de la machine réparti).
Reprise : une exécution déjà terminée (meta.json « termine ») n'est pas relancée.
"""
import argparse
import copy
import json
import random
import threading
import sys
import time

import numpy as np
import yaml

import banc

sys.path.insert(0, str(banc.RACINE / "charge"))
import profils  # noqa: E402

CONFIGS = {  # nom → (stratégie de l'agent, HPA natif actif ?)
    "C1_hpa": ("observateur", True),
    "C1b_reactif": ("reactif", False),
    "C2_regle": ("regle", False),
    "C3_mpc": ("mpc", False),
    "C4_hybride": ("hybride", False),
}

PLANS = {
    # campagne principale : rafales, toutes les configurations
    # (graine 11 : rodage, exécutée pendant que l'hôte servait aussi à d'autres calculs ; exclue des statistiques)
    "principal": {"profils": ["rafales"], "configs": list(CONFIGS), "graines": [11, 12, 13, 14, 15]},
    # rampes et plateaux, puis trace publique non vue à l'entraînement (généralisation)
    "paliers": {"profils": ["paliers"], "configs": ["C1_hpa", "C3_mpc", "C4_hybride"], "graines": [21, 22, 23]},
    "wikimedia": {"profils": ["wikimedia"], "configs": ["C1_hpa", "C3_mpc", "C4_hybride"], "graines": [31, 32, 33]},
    # rafales ciblées sur le panier : propagation d'un goulot vers l'amont
    "panier": {"profils": ["normale"], "configs": ["C1_hpa", "C4_hybride"], "graines": [41, 42],
               "cible": "rafale_panier"},
    # test du repli : la prévision tombe en panne pendant une rafale
    "repli": {"profils": ["rafales"], "configs": ["C4_hybride", "C3_mpc"], "graines": [51],
              "surcharge": {"panne_prevision": [[150, 330]]}},
    # balayage du quantile q (frontière coût / SLO)
    "quantile": {"profils": ["rafales"], "configs": ["C4_hybride"], "graines": [61, 62],
                 "balayage_q": [0.5, 0.8, 0.95, 0.99]},
}

AVANCE_AGENT_S = 30   # l'agent démarre avant la charge pour accumuler un historique
PSI_CALME = 25.0      # % : pression CPU de l'hôte (PSI « some », moyenne 10 s) sous laquelle une exécution démarre


def pression_cpu():
    """Pression CPU de l'hôte (Linux PSI) : % du temps où au moins une tâche attendait le processeur."""
    try:
        ligne = open("/proc/pressure/cpu").readline()
        return float(ligne.split("avg10=")[1].split()[0])
    except (OSError, IndexError, ValueError):
        return float("nan")


def attendre_calme(delai_max=300):
    """Le poste reste utilisé normalement : on attend simplement un moment calme avant de démarrer."""
    fin = time.time() + delai_max
    while pression_cpu() > PSI_CALME and time.time() < fin:
        time.sleep(5)
    return pression_cpu()


class SondePression(threading.Thread):
    """Échantillonne la pression CPU de l'hôte toutes les 5 s pendant une exécution (variable de contrôle)."""

    def __init__(self):
        super().__init__(daemon=True)
        self.valeurs, self.arret = [], threading.Event()

    def run(self):
        while not self.arret.wait(5):
            self.valeurs.append(pression_cpu())


def reinitialiser(cfg):
    """Remet le banc dans un état identique avant chaque exécution."""
    banc.apps.patch_namespaced_deployment_scale("agent-hybride", banc.NS_AGENT, {"spec": {"replicas": 0}})
    banc.supprimer_hpa()
    for s in cfg["services"]:
        banc.mettre_replicas(s, cfg["r_min"])
    banc.attendre_prets(cfg["services"])
    while banc.core.list_namespaced_pod(banc.NS_AGENT, label_selector="app=agent-hybride").items:
        time.sleep(2)
    time.sleep(20)


def ecrire_config_agent(cfg):
    corps = {"apiVersion": "v1", "kind": "ConfigMap",
             "metadata": {"name": "agent-config", "namespace": banc.NS_AGENT},
             "data": {"config.yaml": yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False)}}
    try:
        banc.core.replace_namespaced_config_map("agent-config", banc.NS_AGENT, corps)
    except banc.client.ApiException:
        banc.core.create_namespaced_config_map(banc.NS_AGENT, corps)


def executer(campagne, profil, config, graine, cible=None, surcharge=None, q=None, essai=False):
    base = banc.charger_config()
    nom = f"{profil}_{config}_g{graine}" + (f"_q{q}" if q is not None else "")
    run_id = f"{campagne}/{nom}"
    dossier = banc.RACINE / "resultats" / "brut" / campagne / nom
    meta_f = dossier / "meta.json"
    if meta_f.exists() and json.loads(meta_f.read_text()).get("termine"):
        print(f"  déjà fait : {run_id}", flush=True)
        return
    dossier.mkdir(parents=True, exist_ok=True)
    strategie, hpa = CONFIGS[config]

    # profil(s) de charge, identiques pour toutes les configurations d'une même graine
    serie = profils.construire(profil, graine)
    if essai:
        serie = serie[:240]
    banc.ecrire_profil(f"profils/{campagne}/{profil}_g{graine}.csv", serie)
    if cible:
        serie_c = profils.construire(cible, graine)[:len(serie)]
        banc.ecrire_profil(f"profils/{campagne}/{cible}_g{graine}.csv", serie_c)

    cfg = copy.deepcopy(base)
    cfg.update({"strategie": strategie, "execution": run_id, "graine": graine})
    cfg.update(surcharge or {})
    if q is not None:
        cfg["quantile"] = q

    print(f"▶ {run_id}  ({time.strftime('%H:%M:%S')})", flush=True)
    reinitialiser(base)
    psi_depart = attendre_calme()
    meta = {"campagne": campagne, "profil": profil, "config": config, "strategie": strategie, "graine": graine,
            "cible": cible, "q": cfg["quantile"], "hpa": hpa, "prechauffage_s": profils.PRECHAUFFAGE,
            "config_agent": cfg, "debut": time.time(), "termine": False, "psi_depart": psi_depart}
    meta_f.write_text(json.dumps(meta, indent=2, ensure_ascii=False))

    if hpa:  # C1 : HPA natif, même cible (ρ* en % des requests = limits) et mêmes bornes
        for s in base["services"]:
            banc.creer_hpa(s, base["r_min"], base["r_max"], 100 * base["rho_cible"])
    ecrire_config_agent(cfg)
    banc.apps.patch_namespaced_deployment_scale("agent-hybride", banc.NS_AGENT, {"spec": {"replicas": 1}})
    banc.attendre_prets(["agent-hybride"], ns=banc.NS_AGENT)
    time.sleep(AVANCE_AGENT_S)

    meta["debut_charge"] = time.time()
    meta_f.write_text(json.dumps(meta, indent=2, ensure_ascii=False))
    sonde = SondePression()
    sonde.start()
    banc.lancer_locust("charge", f"profils/{campagne}/{profil}_g{graine}.csv", f"brut/{run_id}/locust.csv",
                       graine=graine)
    if cible:
        banc.lancer_locust("charge-cible", f"profils/{campagne}/{cible}_g{graine}.csv",
                           f"brut/{run_id}/locust_cible.csv", graine=graine + 1000, melange="panier")
    banc.attendre_job("charge", 3600)
    if cible:
        banc.attendre_job("charge-cible", 600)
    meta["fin_charge"] = time.time()
    sonde.arret.set()
    meta["psi_moyenne"] = float(np.nanmean(sonde.valeurs)) if sonde.valeurs else float("nan")
    meta["psi_max"] = float(np.nanmax(sonde.valeurs)) if sonde.valeurs else float("nan")
    time.sleep(10)
    banc.apps.patch_namespaced_deployment_scale("agent-hybride", banc.NS_AGENT, {"spec": {"replicas": 0}})
    banc.supprimer_hpa()
    meta.update({"fin": time.time(), "termine": True})
    meta_f.write_text(json.dumps(meta, indent=2, ensure_ascii=False))
    print(f"  ✓ {run_id} en {meta['fin'] - meta['debut']:.0f} s", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("plans", nargs="+", choices=list(PLANS))
    ap.add_argument("--essai", action="store_true")
    ap.add_argument("--seulement", nargs="*", help="limiter à ces configurations (ex. C4_hybride)")
    a = ap.parse_args()
    for nom_plan in a.plans:
        plan = PLANS[nom_plan]
        campagne = "essai" if a.essai else nom_plan
        for graine in plan["graines"]:
            ordre = list(plan["configs"])
            random.Random(graine).shuffle(ordre)
            if a.seulement:
                ordre = [c for c in ordre if c in a.seulement]
            for profil in plan["profils"]:
                for config in ordre:
                    for q in plan.get("balayage_q", [None]):
                        executer(campagne, profil, config, graine, cible=plan.get("cible"),
                                 surcharge=plan.get("surcharge"), q=q, essai=a.essai)
                        if a.essai:
                            return


if __name__ == "__main__":
    np.seterr(all="ignore")
    main()
