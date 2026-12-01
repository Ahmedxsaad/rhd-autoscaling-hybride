"""Tests de contrat des modules de décision (M2–M6) : chaque module est validé seul, sans cluster.

Lancement : .venv/bin/python -m unittest discover -s agent/tests -v
"""
import pathlib
import pickle
import sys
import unittest

import numpy as np

RACINE = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RACINE / "agent"))
from agent_hybride import decision as D  # noqa: E402
from agent_hybride.modele import L, PrevisionNaive  # noqa: E402

CFG = {"services": ["svc"], "r_min": 1, "r_max": 8, "rho_cible": 0.5, "periode_s": 10, "horizon": 6,
       "quantile": 0.9, "mu": {"svc": 10.0}, "t_start_s": {"svc": 25},
       "mpc": {"c_r": 1.0, "c_v": 8.0, "c_delta": 0.5},
       "stabilisation": {"bande_morte": 1, "temporisation_s": 60, "pas_max_descente": 1}}


class Equation1(unittest.TestCase):
    def test_besoin(self):
        self.assertEqual(D.besoin(0, 10, 0.5), 0)
        self.assertEqual(D.besoin(5, 10, 0.5), 1)
        self.assertEqual(D.besoin(5.01, 10, 0.5), 2)
        self.assertEqual(D.besoin(float("nan"), 10, 0.5), 0)

    def test_plancher_borne(self):
        self.assertEqual(D.plancher(0, "svc", CFG), 1)       # jamais sous r_min
        self.assertEqual(D.plancher(1000, "svc", CFG), 8)    # jamais au-dessus de r_max
        self.assertEqual(D.plancher(12, "svc", CFG), 3)


class DecisionPredictive(unittest.TestCase):
    def test_k_start(self):
        self.assertEqual(D.k_start(CFG, "svc"), 3)  # ceil(25 / 10)

    def test_regle_ignore_avant_k_start(self):
        lam_q = [100, 100, 10, 10, 10, 10]           # pic avant k_start : un réplica n'y arriverait pas à temps
        self.assertEqual(D.regle(lam_q, "svc", CFG), 2)
        lam_q = [10, 10, 10, 10, 10, 30]             # pic dans l'horizon utile
        self.assertEqual(D.regle(lam_q, "svc", CFG), 6)

    def test_mpc_couvre_le_besoin_si_deficit_cher(self):
        lam_q = [20] * 6                              # besoin 4 sur tout l'horizon
        self.assertEqual(D.mpc(lam_q, "svc", 1, CFG), 4)

    def test_mpc_ignore_un_pic_isole_si_deficit_bon_marche(self):
        cfg = dict(CFG, mpc={"c_r": 1.0, "c_v": 0.5, "c_delta": 0.0})
        lam_q = [5, 5, 5, 5, 5, 40]                   # un seul pas à 8 réplicas
        self.assertLess(D.mpc(lam_q, "svc", 1, cfg), 8)

    def test_mpc_reste_dans_les_bornes(self):
        self.assertEqual(D.mpc([1e6] * 6, "svc", 1, CFG), 8)
        self.assertEqual(D.mpc([0] * 6, "svc", 5, CFG), 1)


class ArbitrageEtStabilisation(unittest.TestCase):
    def test_plancher_prioritaire(self):
        self.assertEqual(D.arbitrer(2, 5, True), (5, "nominal"))
        self.assertEqual(D.arbitrer(6, 5, True), (6, "nominal"))

    def test_repli_si_prevision_en_echec(self):
        self.assertEqual(D.arbitrer(None, 3, False), (3, "repli"))
        self.assertEqual(D.arbitrer(7, 3, False), (3, "repli"))

    def test_montee_jamais_retardee(self):
        m6 = D.M6Stabilisation(CFG)
        self.assertEqual(m6.stabiliser("svc", 6, 2, 1, t=0), 6)

    def test_descente_temporisee_puis_progressive(self):
        m6 = D.M6Stabilisation(CFG)
        m6.stabiliser("svc", 6, 2, 1, t=0)                  # montée à t = 0
        self.assertEqual(m6.stabiliser("svc", 2, 6, 1, t=30), 6)   # trop tôt : on garde
        self.assertEqual(m6.stabiliser("svc", 2, 6, 1, t=70), 5)   # puis un réplica à la fois
        self.assertEqual(m6.stabiliser("svc", 2, 5, 1, t=80), 4)

    def test_jamais_sous_le_plancher(self):
        m6 = D.M6Stabilisation(dict(CFG, stabilisation={"bande_morte": 0, "temporisation_s": 0,
                                                        "pas_max_descente": 10}))
        self.assertEqual(m6.stabiliser("svc", 1, 6, 4, t=1000), 4)


class Prevision(unittest.TestCase):
    def test_panne_injectee_leve_une_exception(self):
        cfg = dict(CFG, panne_prevision=[[0, 1e9]])
        m2 = D.M2Prevision(cfg, PrevisionNaive(6))
        for _ in range(L):
            m2.observer("svc", 10.0)
        with self.assertRaises(RuntimeError):
            m2.prevoir("svc")

    def test_mesure_absente_prolongee(self):
        m2 = D.M2Prevision(CFG, PrevisionNaive(6))
        m2.observer("svc", 7.0)
        m2.observer("svc", float("nan"))
        self.assertEqual(list(m2.hist["svc"]), [7.0, 7.0])

    def test_modele_entraine(self):
        chemin = RACINE / "agent" / "modele" / "prevision.pkl"
        if not chemin.exists():
            self.skipTest("modèle non entraîné")
        with open(chemin, "rb") as f:
            m = pickle.load(f)
        hist = list(np.linspace(10, 30, L))                # charge croissante
        med, haute = m.prevoir(hist, 0.9)
        self.assertEqual(len(med), 6)
        self.assertTrue(np.all(haute >= med))
        self.assertGreater(haute[-1], 25)                  # la tendance est prolongée
        with self.assertRaises(ValueError):
            m.prevoir(hist[:3], 0.9)                       # historique trop court → repli


if __name__ == "__main__":
    unittest.main()
