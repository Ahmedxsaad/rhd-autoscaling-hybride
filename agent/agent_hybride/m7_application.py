"""M7 Application et traces : seul module qui écrit dans le cluster (sous-ressource scale).

Chaque cycle est journalisé, qu'une écriture ait lieu ou non (BF07) : la stabilité devient mesurable.
"""
import csv
import os


class M7Application:
    def __init__(self, cfg, apps_api, chemin_traces, ecriture=True):
        self.cfg, self.apps, self.ecriture = cfg, apps_api, ecriture
        os.makedirs(os.path.dirname(chemin_traces), exist_ok=True)
        self.f = open(chemin_traces, "w", newline="")
        self.w = None

    def appliquer(self, service, r_cible, r_courant):
        """Écrit la consigne si elle diffère de l'état courant. Renvoie True si une écriture a eu lieu."""
        if not self.ecriture or r_cible is None or r_cible == r_courant:
            return False
        self.apps.patch_namespaced_deployment_scale(service, self.cfg["namespace"],
                                                    {"spec": {"replicas": int(r_cible)}})
        return True

    def tracer(self, ligne):
        if self.w is None:
            self.w = csv.DictWriter(self.f, fieldnames=list(ligne))
            self.w.writeheader()
        self.w.writerow(ligne)
        self.f.flush()

    def fermer(self):
        self.f.close()
