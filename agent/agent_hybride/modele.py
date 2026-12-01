"""Modèle de prévision partagé par l'entraînement (hors ligne) et l'agent (en ligne).

Prévision directe multi-horizon de la charge λ_{t+k}, k = 1..H, à partir des L dernières mesures.
La série est normalisée par sa moyenne récente : le même modèle sert pour tous les services,
quelle que soit leur échelle de débit. Deux régressions quantiles (gradient boosting) donnent la
médiane et la borne haute q ; une correction conforme (CQR) ajuste la borne pour que sa couverture
empirique atteigne q sur un jeu de calibration séparé.
"""
import numpy as np

L = 12          # longueur de l'historique (12 × Δ = 2 min)
EPS = 1e-3


def caracteristiques(hist):
    """Vecteur de caractéristiques à partir des L dernières valeurs (de la plus ancienne à la plus récente)."""
    h = np.asarray(hist, float)[-L:]
    echelle = max(h.mean(), EPS)
    x = h / echelle
    pente = np.polyfit(np.arange(4), x[-4:], 1)[0]
    return np.concatenate([x, np.diff(x[-4:]), [pente, x[-1] - x.max(), x.std()]]), echelle


def jeu_supervise(serie, horizon):
    """Construit (X, y) : une ligne par (instant t, horizon k), cible λ_{t+k} normalisée."""
    X, y = [], []
    for t in range(L, len(serie) - horizon):
        f, ech = caracteristiques(serie[t - L:t])
        for k in range(1, horizon + 1):
            X.append(np.append(f, k))
            y.append(serie[t + k - 1] / ech)
    return np.array(X), np.array(y)


class Prevision:
    """Modèle entraîné : médiane, borne haute par quantile et correction conforme par horizon."""

    def __init__(self, horizon, quantiles, modeles, corrections, info):
        self.horizon = horizon
        self.quantiles = quantiles      # liste des q disponibles
        self.modeles = modeles          # {q: régression quantile} (q = 0.5 pour la médiane)
        self.corrections = corrections  # {q: tableau de H corrections conformes}
        self.info = info

    def prevoir(self, hist, q):
        """Renvoie (médiane, borne haute) sur k = 1..H, en requêtes/s."""
        if len(hist) < L:
            raise ValueError("historique trop court")
        f, ech = caracteristiques(hist)
        X = np.array([np.append(f, k) for k in range(1, self.horizon + 1)])
        mediane = np.maximum(self.modeles[0.5].predict(X), 0) * ech
        haute = (self.modeles[q].predict(X) + self.corrections[q]) * ech
        return mediane, np.maximum(haute, mediane)


class PrevisionNaive:
    """Référence classique : la charge future vaut la dernière mesure, majorée d'une marge fixe."""

    def __init__(self, horizon, marge=0.2):
        self.horizon, self.marge = horizon, marge

    def prevoir(self, hist, q):
        dernier = float(np.asarray(hist, float)[-1])
        m = np.full(self.horizon, dernier)
        return m, m * (1 + self.marge)
