"""M1 Perception : requêtes PromQL et état du cluster → vecteur d'état x(t) par service.

Lecture seule : Prometheus (métriques Linkerd et cAdvisor) et l'API Kubernetes (réplicas prêts).
Signale les mesures absentes ou périmées (BF01) et produit le diagnostic SLO / service saturé (BF02).
"""
import time
from dataclasses import dataclass, field

import requests

NS = 'namespace="{ns}"'
POD_VERS_DEP = '"deployment", "$1", "pod", "(.*)-[a-z0-9]+-[a-z0-9]+$"'
REQUETES = {
    # débit servi (requêtes entrantes par seconde), mesuré par le proxy Linkerd de chaque pod
    "lam": 'sum by (deployment) (rate(request_total{%s,direction="inbound"}[20s]))',
    # latence p95 côté serveur (ms), par service
    "p95_ms": 'histogram_quantile(0.95, sum by (deployment, le) '
              '(rate(response_latency_ms_bucket{%s,direction="inbound"}[20s])))',
    # CPU consommé (cœurs) par le conteneur applicatif
    "cpu": 'sum by (deployment) (label_replace(rate(container_cpu_usage_seconds_total'
           '{%s,container!="",container!="linkerd-proxy",container!="POD"}[20s]), ' + POD_VERS_DEP + '))',
}


@dataclass
class EtatService:
    service: str
    lam: float = float("nan")        # requêtes/s
    p95_ms: float = float("nan")
    cpu: float = float("nan")         # cœurs
    prets: int = 0                    # réplicas prêts
    consigne: int = 0                 # réplicas demandés (spec)
    valide: bool = False              # mesure présente et fraîche
    saturation: float = float("nan")  # λ / (prêts · µ)


@dataclass
class Perception:
    t: float
    services: dict = field(default_factory=dict)
    slo_ok: bool = True
    suspect: str = ""                 # service le plus probablement saturé (BF02), vide si aucun
    erreurs: list = field(default_factory=list)


class M1Perception:
    def __init__(self, cfg, apps_api):
        self.cfg = cfg
        self.apps = apps_api
        self.url = cfg["prometheus"].rstrip("/") + "/api/v1/query"
        self.ns = cfg["namespace"]

    def _promql(self, modele):
        r = requests.get(self.url, params={"query": modele % NS.format(ns=self.ns)}, timeout=3)
        r.raise_for_status()
        res = {}
        for e in r.json()["data"]["result"]:
            t_mesure, v = float(e["value"][0]), float(e["value"][1])
            res[e["metric"].get("deployment", "?")] = (t_mesure, v)
        return res

    def mesurer(self):
        p = Perception(t=time.time())
        mesures = {}
        for nom, req in REQUETES.items():
            try:
                mesures[nom] = self._promql(req)
            except Exception as e:  # Prometheus indisponible : on le signale, la boucle continue
                mesures[nom] = {}
                p.erreurs.append(f"{nom}: {e}")
        for s in self.cfg["services"]:
            e = EtatService(service=s)
            try:
                d = self.apps.read_namespaced_deployment(s, self.ns)
                e.prets, e.consigne = d.status.ready_replicas or 0, d.spec.replicas or 0
            except Exception as ex:
                p.erreurs.append(f"k8s {s}: {ex}")
            age_ok = True
            for nom in REQUETES:
                if s in mesures[nom]:
                    t_mesure, v = mesures[nom][s]
                    setattr(e, nom, v)
                    age_ok &= (p.t - t_mesure) <= self.cfg["age_max_mesure_s"]
            e.valide = age_ok and e.lam == e.lam  # présent et frais (NaN ≠ NaN)
            if e.valide and e.prets > 0:
                e.saturation = e.lam / (e.prets * self.cfg["mu"][s])
            p.services[s] = e
        diagnostiquer(p, self.cfg)
        return p


def diagnostiquer(p, cfg):
    """BF02 : verdict SLO (p95 du frontend) et service le plus probablement saturé.

    La latence de bout en bout est un signal partagé ; on désigne donc le service saturé à partir
    d'indicateurs locaux (charge par réplica rapportée à sa capacité)."""
    front = p.services.get("frontend")
    seuil = cfg.get("slo_p95_ms", 500)
    p.slo_ok = not (front and front.p95_ms == front.p95_ms and front.p95_ms > seuil)
    candidats = [(e.saturation, s) for s, e in p.services.items() if e.saturation == e.saturation]
    if candidats:
        sat, s = max(candidats)
        p.suspect = s if sat > cfg.get("seuil_saturation", 0.9) else ""
