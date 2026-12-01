"""Modules M2 à M6 : prévision, décision prédictive, plancher réactif, arbitrage, stabilisation.

Fonctions pures (aucun accès réseau) : elles sont testées seules et réutilisées telles quelles
par le simulateur. Notations du livrable de conception (équations 1 à 4).
"""
import math
import time
from collections import deque

import numpy as np


def besoin(lam, mu, rho):
    """Équation (1) : n_s(λ) = ⌈λ / (ρ* µ_s)⌉."""
    if lam != lam or lam <= 0:  # NaN ou charge nulle
        return 0
    return math.ceil(lam / (rho * mu) - 1e-9)


def borner(r, cfg):
    return int(min(cfg["r_max"], max(cfg["r_min"], r)))


# ------------------------------------------------------------------ M2 Prévision
class M2Prevision:
    """Garde l'historique de λ par service et produit (λ̂, λ̂q) sur l'horizon."""

    def __init__(self, cfg, modele):
        self.cfg, self.modele = cfg, modele
        self.hist = {s: deque(maxlen=64) for s in cfg["services"]}
        self.t0 = time.time()

    def observer(self, service, lam):
        h = self.hist[service]
        if lam != lam:  # mesure absente : on prolonge la dernière valeur connue
            lam = h[-1] if h else 0.0
        h.append(max(lam, 0.0))

    def prevoir(self, service, maintenant=None):
        ecoule = (maintenant or time.time()) - self.t0
        for debut, fin in self.cfg.get("panne_prevision", []):
            if debut <= ecoule < fin:
                raise RuntimeError("panne de prévision injectée (test du repli)")
        return self.modele.prevoir(list(self.hist[service]), self.cfg["quantile"])


# ------------------------------------------------------------------ M3 Décision prédictive
def k_start(cfg, service):
    return max(1, math.ceil(cfg["t_start_s"][service] / cfg["periode_s"]))


def regle(lam_q, service, cfg):
    """Stratégie 1, équation (2) : r = max_{k_start ≤ k ≤ H} n_s(λ̂q_{t+k})."""
    ks = k_start(cfg, service)
    mu, rho = cfg["mu"][service], cfg["rho_cible"]
    return borner(max(besoin(l, mu, rho) for l in lam_q[ks - 1:]), cfg)


def mpc(lam_q, service, r_courant, cfg):
    """Stratégie 2, équation (3) : MPC simplifié à commande constante sur l'horizon glissant.

    J(r) = Σ_{k=k_start}^{H} [ c_r·r + c_v·max(0, n_s(λ̂q_{t+k}) − r) + c_Δ·|r − r(t)| ]
    minimisé par énumération des r_max − r_min + 1 valeurs entières admissibles."""
    ks = k_start(cfg, service)
    mu, rho = cfg["mu"][service], cfg["rho_cible"]
    c = cfg["mpc"]
    besoins = np.array([besoin(l, mu, rho) for l in lam_q[ks - 1:]])
    meilleur, j_min = r_courant, math.inf
    for r in range(cfg["r_min"], cfg["r_max"] + 1):
        j = np.sum(c["c_r"] * r + c["c_v"] * np.maximum(0, besoins - r) + c["c_delta"] * abs(r - r_courant))
        if j < j_min - 1e-9:
            meilleur, j_min = r, j
    return meilleur


# ------------------------------------------------------------------ M4 Plancher réactif
def plancher(lam, service, cfg):
    """r_react(t) = min(r_max, max(r_min, n_s(λ(t)))) : indépendant de toute prévision."""
    return borner(besoin(lam, cfg["mu"][service], cfg["rho_cible"]), cfg)


# ------------------------------------------------------------------ M5 Arbitrage
def arbitrer(r_pred, r_react, prevision_ok):
    """Plancher prioritaire ; si la prévision a échoué, r_pred := r_react (mode repli)."""
    if not prevision_ok or r_pred is None:
        return r_react, "repli"
    return max(r_pred, r_react), "nominal"


# ------------------------------------------------------------------ M6 Stabilisation
class M6Stabilisation:
    """S(·) : bande morte, temporisation et pas maximal, uniquement sur les descentes.

    Équation (4) : r_cible = max(r_react, S(max(r_pred, r_react))). Aucune montée n'est retardée."""

    def __init__(self, cfg):
        self.cfg = cfg["stabilisation"]
        self.derniere_montee = {}

    def stabiliser(self, service, r_arbitre, r_courant, r_react, t):
        s = self.cfg
        if r_arbitre > r_courant:                     # montée : appliquée immédiatement
            self.derniere_montee[service] = t
            r = r_arbitre
        elif r_courant - r_arbitre < s["bande_morte"]:  # écart dans la bande morte : on garde
            r = r_courant
        elif t - self.derniere_montee.get(service, -math.inf) < s["temporisation_s"]:
            r = r_courant                             # descente trop tôt après une montée
        else:
            r = max(r_arbitre, r_courant - s["pas_max_descente"])
        return max(r_react, r)
