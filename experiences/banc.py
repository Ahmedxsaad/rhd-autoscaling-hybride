"""Outils communs pour piloter le banc d'essai (cluster kind) depuis l'hôte.

Utilisé par les scripts de calibration et de campagne ; l'agent, lui, tourne dans le cluster.
"""
import json
import pathlib
import time
import urllib.parse

import yaml
from kubernetes import client, config
from kubernetes.stream import stream

RACINE = pathlib.Path(__file__).resolve().parent.parent
NS_APP, NS_BANC, NS_AGENT, NS_MON = "boutique", "bench", "autoscaling", "monitoring"
IMAGE_LOCUST = "locustio/locust:2.47.0"

config.load_kube_config(str(RACINE / "outils" / "kubeconfig"))
apps = client.AppsV1Api()
core = client.CoreV1Api()
batch = client.BatchV1Api()
autoscaling = client.AutoscalingV2Api()


# ---------------------------------------------------------------- Prometheus
def promql(requete, t=None):
    """Exécute une requête PromQL instantanée depuis le pod Prometheus (pas de port-forward)."""
    params = {"query": requete}
    if t is not None:
        params["time"] = f"{t:.3f}"
    url = "http://localhost:9090/api/v1/query?" + urllib.parse.urlencode(params)
    pod = core.list_namespaced_pod(NS_MON, label_selector="app=prometheus").items[0].metadata.name
    sortie = stream(core.connect_get_namespaced_pod_exec, pod, NS_MON, container="prometheus",
                    command=["wget", "-qO-", url], stderr=True, stdin=False, stdout=True, tty=False)
    donnees = json.loads(sortie.replace("'", '"')) if sortie.startswith("{'") else json.loads(sortie)
    return {tuple(sorted(r["metric"].items())): float(r["value"][1]) for r in donnees["data"]["result"]}


def promql_plage(requete, debut, fin, pas=5):
    """Requête PromQL sur une plage : {étiquettes: [(t, valeur), ...]}."""
    params = {"query": requete, "start": f"{debut:.3f}", "end": f"{fin:.3f}", "step": str(pas)}
    url = "http://localhost:9090/api/v1/query_range?" + urllib.parse.urlencode(params)
    pod = core.list_namespaced_pod(NS_MON, label_selector="app=prometheus").items[0].metadata.name
    sortie = stream(core.connect_get_namespaced_pod_exec, pod, NS_MON, container="prometheus",
                    command=["wget", "-qO-", url], stderr=True, stdin=False, stdout=True, tty=False)
    donnees = json.loads(sortie.replace("'", '"')) if sortie.startswith("{'") else json.loads(sortie)
    return {tuple(sorted(r["metric"].items())): [(float(t), float(v)) for t, v in r["values"]]
            for r in donnees["data"]["result"]}


def par_deploiement(requete, t=None):
    return {dict(k).get("deployment", dict(k).get("container", "?")): v for k, v in promql(requete, t).items()}


# ---------------------------------------------------------------- Deployments
def mettre_replicas(nom, n, ns=NS_APP):
    apps.patch_namespaced_deployment_scale(nom, ns, {"spec": {"replicas": int(n)}})


def replicas(nom, ns=NS_APP):
    s = apps.read_namespaced_deployment(nom, ns).status
    return (s.replicas or 0), (s.ready_replicas or 0)


def attendre_prets(noms, ns=NS_APP, delai=300):
    fin = time.time() + delai
    while time.time() < fin:
        etats = {n: apps.read_namespaced_deployment(n, ns) for n in noms}
        if all((d.status.ready_replicas or 0) == d.spec.replicas and (d.status.replicas or 0) == d.spec.replicas
               for d in etats.values()):
            return True
        time.sleep(2)
    raise TimeoutError(f"déploiements non prêts : {noms}")


# ---------------------------------------------------------------- HPA natif (configuration C1)
def creer_hpa(nom, rmin, rmax, cible_cpu, ns=NS_APP):
    corps = {
        "apiVersion": "autoscaling/v2", "kind": "HorizontalPodAutoscaler",
        "metadata": {"name": nom, "namespace": ns, "labels": {"banc": "c1"}},
        "spec": {"scaleTargetRef": {"apiVersion": "apps/v1", "kind": "Deployment", "name": nom},
                 "minReplicas": rmin, "maxReplicas": rmax,
                 # ContainerResource : seul le conteneur applicatif compte. Le proxy Linkerd n'a pas de requête
                 # CPU, ce qui rend incalculable la métrique « Resource » agrégée sur le pod.
                 "metrics": [{"type": "ContainerResource", "containerResource": {
                     "name": "cpu", "container": "server",
                     "target": {"type": "Utilization", "averageUtilization": int(cible_cpu)}}}]},
    }
    try:
        autoscaling.delete_namespaced_horizontal_pod_autoscaler(nom, ns)
    except client.ApiException:
        pass
    autoscaling.create_namespaced_horizontal_pod_autoscaler(ns, corps)


def supprimer_hpa(ns=NS_APP):
    for h in autoscaling.list_namespaced_horizontal_pod_autoscaler(ns).items:
        autoscaling.delete_namespaced_horizontal_pod_autoscaler(h.metadata.name, ns)


# ---------------------------------------------------------------- Locust (Job Kubernetes)
def _assurer_ns(ns):
    try:
        core.read_namespace(ns)
    except client.ApiException:
        core.create_namespace({"metadata": {"name": ns}})


def lancer_locust(nom, profil, sortie, graine=1, melange="defaut"):
    """Lance un Job Locust headless qui suit `profil` (chemin relatif à charge/) et journalise dans `sortie`
    (chemin relatif à resultats/). Le Job se termine tout seul à la fin du profil."""
    _assurer_ns(NS_BANC)
    try:
        batch.delete_namespaced_job(nom, NS_BANC, propagation_policy="Foreground")
        while True:
            batch.read_namespaced_job(nom, NS_BANC)
            time.sleep(1)
    except client.ApiException:
        pass
    job = {
        "apiVersion": "batch/v1", "kind": "Job",
        "metadata": {"name": nom, "namespace": NS_BANC, "labels": {"app": "locust"}},
        "spec": {"backoffLimit": 0, "ttlSecondsAfterFinished": 600, "template": {
            "metadata": {"labels": {"app": "locust", "job": nom}},
            "spec": {
                "restartPolicy": "Never",
                "securityContext": {"runAsUser": 1000, "runAsGroup": 1000},
                "containers": [{
                    "name": "locust", "image": IMAGE_LOCUST,
                    "args": ["-f", "/charge/locustfile.py", "--headless", "--only-summary",
                             "--host", "http://frontend.boutique.svc.cluster.local", "--loglevel", "WARNING",
                             "--exit-code-on-error", "0"],
                    "env": [{"name": "PROFIL", "value": f"/charge/{profil}"},
                            {"name": "SORTIE", "value": f"/traces/{sortie}"},
                            {"name": "GRAINE", "value": str(graine)},
                            {"name": "MELANGE", "value": melange}],
                    "resources": {"requests": {"cpu": "500m", "memory": "256Mi"},
                                  "limits": {"cpu": "2", "memory": "1Gi"}},
                    "volumeMounts": [{"name": "charge", "mountPath": "/charge", "readOnly": True},
                                     {"name": "traces", "mountPath": "/traces"}],
                }],
                "volumes": [{"name": "charge", "hostPath": {"path": "/charge"}},
                            {"name": "traces", "hostPath": {"path": "/traces"}}],
            }}},
    }
    batch.create_namespaced_job(NS_BANC, job)


def attendre_job(nom, delai=3600):
    fin = time.time() + delai
    while time.time() < fin:
        s = batch.read_namespaced_job_status(nom, NS_BANC).status
        if s.succeeded:
            return True
        if s.failed:
            raise RuntimeError(f"le job {nom} a échoué")
        time.sleep(3)
    raise TimeoutError(nom)


def ecrire_profil(chemin, serie):
    p = RACINE / "charge" / chemin
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("t_s,utilisateurs\n" + "".join(f"{i},{int(v)}\n" for i, v in enumerate(serie)))


def charger_config():
    return yaml.safe_load((RACINE / "agent" / "config.yaml").read_text())
