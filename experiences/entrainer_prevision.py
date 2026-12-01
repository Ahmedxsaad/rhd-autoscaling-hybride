"""Entraînement hors ligne du prévisionniste (module M2), sans fuite d'information.

Séries d'entraînement : profils synthétiques (graines 1000+) et semaines 0 à 3 de la trace Wikimedia.
Calibration conforme : graines 2000+ ; test : graines 3000+ et semaines 4 à 5 de Wikimedia (jamais vues).
Les graines des campagnes sur le cluster (1 à 99) ne servent jamais ici.

Les séries imitent la mesure de l'agent : moyenne glissante de 20 s (rate[20s]) échantillonnée toutes les Δ.
Sorties : agent/modele/prevision.pkl et resultats/prevision/evaluation.json (couverture, pinball, RMSE).
"""
import json
import pathlib
import pickle
import sys
import time

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import QuantileRegressor

RACINE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "agent"))
sys.path.insert(0, str(RACINE / "charge"))
from agent_hybride.modele import L, Prevision, PrevisionNaive, caracteristiques, jeu_supervise  # noqa: E402
import profils  # noqa: E402

DELTA, H = 10, 6
QUANTILES = [0.5, 0.7, 0.8, 0.9, 0.95, 0.99]


def mesure_agent(serie_par_seconde, rng):
    """Ce que voit l'agent : débit moyen sur 20 s, échantillonné toutes les Δ, avec un léger bruit de mesure."""
    s = np.asarray(serie_par_seconde, float)
    glissant = np.convolve(s, np.ones(20) / 20, mode="full")[:len(s)]
    ech = glissant[19::DELTA]
    return ech * (1 + rng.normal(0, 0.03, len(ech)))


def series(graine0, n_par_famille, semaines):
    rng = np.random.default_rng(graine0)
    sortie = []
    for i in range(n_par_famille):
        for j, nom in enumerate(("normale", "paliers", "rafales")):
            base = rng.uniform(5, 40)
            pic = base * rng.uniform(2, 5)
            g = graine0 + 10 * i + j
            serie = profils.construire(nom, g, base=base, pic=pic).astype(float)
            sortie.append(mesure_agent(serie, rng))
    for semaine in semaines:
        for j in range(n_par_famille):
            r = np.random.default_rng(graine0 + 500 + 10 * semaine + j)
            base = r.uniform(5, 40)
            serie = profils.wikimedia(r, base=base, pic=base * r.uniform(2, 4), semaine=semaine)
            sortie.append(mesure_agent(serie, r))
    return sortie


def empiler(liste):
    X, y = zip(*(jeu_supervise(s, H) for s in liste))
    return np.vstack(X), np.concatenate(y)


def pinball(y, q_pred, q):
    d = y - q_pred
    return float(np.mean(np.maximum(q * d, (q - 1) * d)))


def evaluer(modele, liste, q):
    """Couverture empirique de la borne haute, perte pinball et RMSE de la médiane (unités normalisées).

    Les prévisions sont calculées en lot (une seule prédiction par modèle) pour aller vite."""
    fen, vrais, echelles = [], [], []
    for s in liste:
        for t in range(L, len(s) - H):
            fen.append(s[t - L:t])
            vrais.append(s[t:t + H])
            echelles.append(caracteristiques(s[t - L:t])[1])
    vrais, echelles = np.array(vrais), np.array(echelles)[:, None]
    if isinstance(modele, PrevisionNaive):
        der = np.array([f[-1] for f in fen])[:, None] * np.ones(H)
        med, haute = der, der * (1 + modele.marge)
    else:
        X = np.array([np.append(caracteristiques(f)[0], k) for f in fen for k in range(1, H + 1)])
        med = np.maximum(modele.modeles[0.5].predict(X).reshape(-1, H), 0) * echelles
        haute = (modele.modeles[q].predict(X).reshape(-1, H) + modele.corrections[q]) * echelles
        haute = np.maximum(haute, med)
    return {"couverture": float(np.mean(vrais <= haute)),
            "pinball": pinball(vrais / echelles, haute / echelles, q),
            "rmse_mediane": float(np.sqrt(np.mean(((vrais - med) / echelles) ** 2))), "n": len(fen),
            "largeur_relative": float(np.mean((haute - med) / echelles))}


def main():
    t0 = time.time()
    apprentissage = series(1000, 40, semaines=[0, 1, 2, 3])
    calibration = series(2000, 15, semaines=[0, 1, 2, 3])
    test = series(3000, 15, semaines=[4, 5])
    X, y = empiler(apprentissage)
    Xc, yc = empiler(calibration)
    print(f"apprentissage : {len(X)} lignes, calibration : {len(Xc)}", flush=True)

    modeles, corrections = {}, {}
    for q in QUANTILES:
        m = HistGradientBoostingRegressor(loss="quantile", quantile=q, max_iter=300, learning_rate=0.05,
                                          max_leaf_nodes=31, min_samples_leaf=40, random_state=0)
        m.fit(X, y)
        modeles[q] = m
        # CQR unilatérale : correction par horizon pour atteindre la couverture q sur la calibration
        corr = np.zeros(H)
        if q > 0.5:
            residus = yc - m.predict(Xc)
            k = Xc[:, -1].astype(int)
            for h in range(1, H + 1):
                r = residus[k == h]
                niveau = min(1.0, np.ceil((len(r) + 1) * q) / len(r))
                corr[h - 1] = np.quantile(r, niveau)
        corrections[q] = corr
        print(f"  q={q}: entraîné, corrections={np.round(corr, 3)}", flush=True)

    prev = Prevision(H, QUANTILES, modeles, corrections,
                     {"L": L, "delta_s": DELTA, "quantiles": QUANTILES, "entraine_le": time.strftime("%Y-%m-%d")})
    sortie = RACINE / "agent" / "modele" / "prevision.pkl"
    sortie.parent.mkdir(parents=True, exist_ok=True)
    with open(sortie, "wb") as f:
        pickle.dump(prev, f)

    # Références pour l'ablation du modèle de prévision : naïve (dernière valeur + marge) et quantile linéaire
    lin = {}
    for q in (0.5, 0.9):
        idx = np.random.default_rng(0).choice(len(X), size=min(20000, len(X)), replace=False)
        lin[q] = QuantileRegressor(quantile=q, alpha=0.0, solver="highs").fit(X[idx], y[idx])
    res_lin = yc - lin[0.9].predict(Xc)
    k = Xc[:, -1].astype(int)
    corr_lin = np.array([np.quantile(res_lin[k == h], min(1, np.ceil((np.sum(k == h) + 1) * .9) / np.sum(k == h)))
                         for h in range(1, H + 1)])
    lineaire = Prevision(H, [0.9], {0.5: lin[0.5], 0.9: lin[0.9]}, {0.9: corr_lin}, {"type": "lineaire"})
    with open(RACINE / "agent" / "modele" / "prevision_lineaire.pkl", "wb") as f:
        pickle.dump(lineaire, f)

    evaluation = {}
    for nom, m in [("gbr_cqr", prev), ("lineaire_cqr", lineaire), ("naive_marge20", PrevisionNaive(H, 0.2))]:
        evaluation[nom] = evaluer(m, test, 0.9)
        print(f"  test {nom}: {evaluation[nom]}", flush=True)
    evaluation["gbr_cqr_par_q"] = {str(q): evaluer(prev, test, q)["couverture"] for q in QUANTILES if q > 0.5}
    # Ablation : sans la correction conforme
    brut = Prevision(H, QUANTILES, modeles, {q: np.zeros(H) for q in QUANTILES}, {})
    evaluation["gbr_sans_cqr"] = evaluer(brut, test, 0.9)
    print(f"  test gbr_sans_cqr: {evaluation['gbr_sans_cqr']}", flush=True)
    dossier = RACINE / "resultats" / "prevision"
    dossier.mkdir(parents=True, exist_ok=True)
    (dossier / "evaluation.json").write_text(json.dumps(evaluation, indent=2))
    print(f"terminé en {time.time() - t0:.0f} s → {sortie}")


if __name__ == "__main__":
    main()
