"""Boucle fermée de l'agent hybride (période Δ) : mesurer → prévoir → décider → arbitrer → stabiliser → appliquer.

Stratégies (configuration `strategie`) :
  observateur  C1 : le HPA natif pilote ; l'agent ne fait que mesurer et tracer (aucune écriture)
  reactif      C1b : plancher réactif (M4) + stabilisation (M6) seuls, sur le même signal que l'agent
  regle        C2 : M1–M3, équation (2), sans plancher
  mpc          C3 : M1–M3, équation (3), sans plancher
  hybride      C4 : M1–M7, arbitrage de l'équation (4)
"""
import os
import pickle
import signal
import sys
import time

import yaml
from kubernetes import client, config

from . import decision as D
from .m1_perception import M1Perception
from .m7_application import M7Application
from .modele import PrevisionNaive


def charger_modele(cfg):
    chemin = cfg.get("modele", "/app/modele/prevision.pkl")
    if cfg.get("prevision") == "naive" or not os.path.exists(chemin):
        return PrevisionNaive(cfg["horizon"])
    with open(chemin, "rb") as f:
        return pickle.load(f)


def main():
    cfg = yaml.safe_load(open(os.environ.get("CONFIG", "/config/config.yaml")))
    strategie = cfg["strategie"]
    try:
        config.load_incluster_config()
    except config.ConfigException:
        config.load_kube_config()
    apps = client.AppsV1Api()

    m1 = M1Perception(cfg, apps)
    m2 = D.M2Prevision(cfg, charger_modele(cfg))
    m6 = D.M6Stabilisation(cfg)
    traces = os.path.join(cfg["traces"], cfg.get("execution", "manuel"), "agent.csv")
    m7 = M7Application(cfg, apps, traces, ecriture=(strategie != "observateur"))

    arret = {"demande": False}
    signal.signal(signal.SIGTERM, lambda *_: arret.update(demande=True))
    print(f"agent hybride : stratégie={strategie}, Δ={cfg['periode_s']} s, q={cfg['quantile']}, "
          f"services={cfg['services']}", flush=True)

    t0, cycle = time.time(), 0
    while not arret["demande"]:
        debut = time.time()
        p = m1.mesurer()
        t_m1 = time.time()
        for s in cfg["services"]:
            e = p.services[s]
            m2.observer(s, e.lam)
            r_courant = e.consigne
            lam_med = lam_q = None
            r_pred = r_react = r_arb = r_cible = None
            mode, prev_ok, duree_prev = "", False, 0.0

            if strategie == "reactif":
                # Référence classique sur le même signal : plancher réactif (M4) + stabilisation (M6) seuls
                r_react = D.plancher(e.lam, s, cfg) if e.valide else r_courant
                r_arb, mode = r_react, "reactif"
                r_cible = m6.stabiliser(s, r_arb, r_courant, r_react, time.time())
                if not e.valide:
                    r_cible = max(r_cible, r_courant)
                    mode += "+mesure_invalide"
            elif strategie != "observateur":
                # M2 : prévision avec budget de temps ; toute exception déclenche le repli
                t = time.time()
                try:
                    lam_med, lam_q = m2.prevoir(s)
                    prev_ok = (time.time() - t) <= cfg["budget_prevision_s"]
                except Exception:
                    prev_ok = False
                duree_prev = time.time() - t
                # M3 : décision prédictive
                if prev_ok:
                    r_pred = D.mpc(lam_q, s, r_courant, cfg) if strategie in ("mpc", "hybride") \
                        else D.regle(lam_q, s, cfg)
                if strategie == "hybride":
                    r_react = D.plancher(e.lam, s, cfg) if e.valide else r_courant   # M4
                    r_arb, mode = D.arbitrer(r_pred, r_react, prev_ok)                # M5
                    r_cible = m6.stabiliser(s, r_arb, r_courant, r_react, time.time())  # M6
                else:
                    # C2/C3 : la consigne prédictive est appliquée telle quelle ; sans prévision, on ne bouge pas
                    mode = "nominal" if prev_ok else "sans_prevision"
                    r_cible = r_pred if prev_ok else r_courant
                if not e.valide:  # mesure absente ou périmée : on ne descend jamais à l'aveugle
                    r_cible = max(r_cible, r_courant)
                    mode += "+mesure_invalide"

            applique = m7.appliquer(s, r_cible, r_courant)                            # M7
            fmt = lambda v: "" if v is None or v != v else round(float(v), 3)
            m7.tracer({
                "t": round(debut, 3), "t_rel": round(debut - t0, 1), "cycle": cycle, "strategie": strategie,
                "service": s, "lam": fmt(e.lam), "p95_ms": fmt(e.p95_ms), "cpu": fmt(e.cpu),
                "prets": e.prets, "consigne": r_courant, "saturation": fmt(e.saturation),
                "lam_med_ks": fmt(lam_med[D.k_start(cfg, s) - 1]) if lam_med is not None else "",
                "lam_q_ks": fmt(lam_q[D.k_start(cfg, s) - 1]) if lam_q is not None else "",
                "lam_q_max": fmt(max(lam_q)) if lam_q is not None else "",
                "r_pred": fmt(r_pred), "r_react": fmt(r_react), "r_arbitre": fmt(r_arb),
                "r_cible": fmt(r_cible), "mode": mode, "applique": int(applique),
                "slo_ok": int(p.slo_ok), "suspect": p.suspect,
                "duree_m1_ms": round(1000 * (t_m1 - debut), 2), "duree_m2_ms": round(1000 * duree_prev, 2),
                "erreurs": "|".join(p.erreurs)[:200],
            })
        cycle += 1
        open("/tmp/battement", "w").close()  # battement pour la sonde de vivacité
        duree = time.time() - debut
        if duree > cfg["periode_s"] / 3:
            print(f"cycle {cycle} : {duree:.2f} s (> Δ/3)", flush=True)
        time.sleep(max(0.0, cfg["periode_s"] - duree))
    m7.fermer()
    print("agent arrêté proprement", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
