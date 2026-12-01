"""Profils de charge (nombre d'utilisateurs Locust, une valeur par seconde).

Un utilisateur exécute environ une tâche par seconde : la courbe est donc le débit offert (tâches/s).
Chaque profil commence par 90 s de préchauffage au niveau de base, identiques pour toutes les configurations.
Les mêmes fonctions servent à générer les séries d'entraînement du prévisionniste, avec d'autres graines.
"""
import json
import pathlib

import numpy as np

ICI = pathlib.Path(__file__).resolve().parent
PRECHAUFFAGE = 90   # s
DUREE = 390         # s de profil après le préchauffage
BASE = 8            # utilisateurs au repos
PIC = 60            # utilisateurs au plus fort (≈ 2 cœurs pour le cluster : limite du poste)


def _bruit(n, rng, rel=0.05, lissage=5):
    """Bruit gaussien relatif, légèrement lissé (une charge réelle ne saute pas d'une seconde à l'autre)."""
    b = rng.normal(0, rel, n + lissage)
    return np.convolve(b, np.ones(lissage) / lissage, mode="valid")[:n]


def normale(rng, base=BASE, pic=PIC, duree=DUREE):
    """Charge normale bruitée : oscillation lente d'amplitude modérée autour de la base."""
    t = np.arange(duree)
    periode = rng.uniform(150, 210)
    phase = rng.uniform(0, 2 * np.pi)
    niveau = base + 0.35 * (pic - base) * (0.5 + 0.5 * np.sin(2 * np.pi * t / periode + phase))
    return niveau * (1 + _bruit(duree, rng))


def paliers(rng, base=BASE, pic=PIC, duree=DUREE):
    """Rampes et plateaux : base → mi-hauteur → pic → base."""
    mi = (base + pic) / 2
    points = [(0, base), (30, base), (70, mi), (150, mi), (190, pic), (280, pic), (340, base), (duree, base)]
    decal = rng.uniform(-10, 10)
    x = [p[0] + (decal if 0 < i < len(points) - 1 else 0) for i, p in enumerate(points)]
    niveau = np.interp(np.arange(duree), x, [p[1] for p in points])
    return niveau * (1 + _bruit(duree, rng))


def rafales(rng, base=BASE, pic=PIC, duree=DUREE, n=3):
    """Rafales fortes d'amplitudes différentes, à des instants aléatoires, sur une base bruitée.

    Montée en 15 à 30 s (foule soudaine), plateau de 30 à 50 s, descente en 10 à 20 s ;
    l'écart entre deux rafales est tiré au hasard : le prévisionniste ne peut pas apprendre un calendrier."""
    t = np.arange(duree)
    niveau = np.full(duree, float(base))
    amplitudes = rng.permutation(np.linspace(0.5, 1.0, n))
    d = rng.uniform(20, 50)
    for a in amplitudes:
        montee, plateau, descente = rng.uniform(15, 30), rng.uniform(30, 50), rng.uniform(10, 20)
        forme = np.interp(t, [d, d + montee, d + montee + plateau, d + montee + plateau + descente], [0, 1, 1, 0],
                          left=0, right=0)
        niveau += a * (pic - base) * forme
        d += montee + plateau + descente + rng.uniform(25, 60)
    return niveau * (1 + _bruit(duree, rng))


def wikimedia(rng, base=BASE, pic=PIC, duree=DUREE, semaine=5, sec_par_heure=4):
    """Trace publique rejouée : pages vues horaires de Wikipédia (anglais), compressées dans le temps.

    Une heure réelle dure `sec_par_heure` secondes ; la trace est remise à l'échelle entre base et pic.
    Par défaut, semaine 5 : jamais utilisée pour entraîner ni calibrer le prévisionniste (semaines 0 à 3),
    ce qui en fait un test de généralisation."""
    serie = np.array(json.loads((ICI / "donnees" / "wikimedia_horaire.json").read_text())["vues"], float)
    heures = duree // sec_par_heure + 1
    debut = int((semaine * 7 * 24 + rng.integers(0, 24)) % (len(serie) - heures))
    extrait = serie[debut:debut + heures]
    extrait = (extrait - extrait.min()) / (extrait.max() - extrait.min())
    niveau = np.interp(np.arange(duree) / sec_par_heure, np.arange(heures), extrait)
    return (base + (pic - base) * niveau) * (1 + _bruit(duree, rng, rel=0.03))


def rafale_panier(rng, base=BASE, pic=PIC, duree=DUREE):
    """Charge additionnelle, centrée sur le panier : deux rafales ciblées sur cartservice."""
    t = np.arange(duree)
    niveau = np.zeros(duree)
    for d in (100 + rng.uniform(-10, 10), 300 + rng.uniform(-10, 10)):
        forme = np.clip((t - d) / 8, 0, 1) * np.clip((d + 70 - t) / 8, 0, 1)
        niveau += 0.5 * (pic - base) * forme
    return niveau


PROFILS = {"normale": normale, "paliers": paliers, "rafales": rafales, "wikimedia": wikimedia,
           "rafale_panier": rafale_panier}


def construire(nom, graine, base=BASE, pic=PIC):
    """Profil complet (préchauffage + profil), arrondi à l'utilisateur près."""
    rng = np.random.default_rng(graine)
    corps = PROFILS[nom](rng, base=base, pic=pic)
    niveau_prechauffage = {"rafale_panier": 0.0, "wikimedia": corps[0]}.get(nom, base)
    serie = np.concatenate([np.full(PRECHAUFFAGE, float(niveau_prechauffage)), corps])
    return np.maximum(np.round(serie), 0).astype(int)
