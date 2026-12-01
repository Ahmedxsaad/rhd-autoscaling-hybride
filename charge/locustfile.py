"""Générateur de charge Locust pour Online Boutique.

Chaque utilisateur virtuel exécute environ une tâche par seconde (constant_throughput(1)) :
le nombre d'utilisateurs fixé par le profil vaut donc, à peu près, le débit offert en tâches/s.

Variables d'environnement :
  PROFIL   chemin du profil CSV (colonnes t_s,utilisateurs), une ligne par seconde
  MELANGE  « defaut » (mélange du loadgenerator officiel) ou « panier » (rafale ciblée sur cartservice)
  GRAINE   graine aléatoire (choix des tâches et des produits)
  SORTIE   fichier CSV où chaque requête est journalisée (horodatage, nom, latence, succès)
"""
import csv
import os
import random
import time

from locust import FastHttpUser, LoadTestShape, events, task, constant_throughput

PROFIL = os.environ.get("PROFIL", "/charge/profils/rafales.csv")
MELANGE = os.environ.get("MELANGE", "defaut")
GRAINE = int(os.environ.get("GRAINE", "42"))
SORTIE = os.environ.get("SORTIE", "")

random.seed(GRAINE)

PRODUITS = ["0PUK6V6EV0", "1YMWWN1N4O", "2ZYFJ3GM2N", "66VCHSJNUP", "6E92ZMYYFZ",
            "9SIQT8TOJO", "L9ECAV7KIM", "LS4PSXUNUM", "OLJCESPC7Z"]
DEVISES = ["EUR", "USD", "JPY", "CAD", "GBP", "TRY"]

# Poids des tâches : mélange du générateur officiel d'Online Boutique, ou mélange centré sur le panier.
POIDS = {
    "defaut": {"accueil": 1, "devise": 2, "produit": 10, "ajout_panier": 2, "voir_panier": 3, "commande": 1},
    "panier": {"accueil": 0, "devise": 0, "produit": 1, "ajout_panier": 6, "voir_panier": 6, "commande": 1},
}[MELANGE]


# ---------- journal de chaque requête (latence mesurée côté client) ----------
_tampon, _fichier, _ecrivain = [], None, None


@events.test_start.add_listener
def _ouvrir(environment, **_):
    global _fichier, _ecrivain
    if SORTIE:
        os.makedirs(os.path.dirname(SORTIE), exist_ok=True)
        _fichier = open(SORTIE, "w", newline="")
        _ecrivain = csv.writer(_fichier)
        _ecrivain.writerow(["t", "nom", "latence_ms", "ok"])


@events.request.add_listener
def _journaliser(request_type, name, response_time, exception, **_):
    if _ecrivain is not None:
        _tampon.append((f"{time.time():.3f}", name, f"{response_time:.1f}", 0 if exception else 1))
        if len(_tampon) >= 200:
            _ecrivain.writerows(_tampon)
            _tampon.clear()


@events.test_stop.add_listener
def _fermer(environment, **_):
    if _ecrivain is not None:
        _ecrivain.writerows(_tampon)
        _tampon.clear()
        _fichier.close()


# ---------- comportement d'un client de la boutique ----------
class Client(FastHttpUser):
    wait_time = constant_throughput(1.0)

    def on_start(self):
        self.client.get("/", name="/")

    @task(POIDS["accueil"])
    def accueil(self):
        self.client.get("/", name="/")

    @task(POIDS["devise"])
    def devise(self):
        self.client.post("/setCurrency", data={"currency_code": random.choice(DEVISES)}, name="/setCurrency")

    @task(POIDS["produit"])
    def produit(self):
        self.client.get("/product/" + random.choice(PRODUITS), name="/product")

    @task(POIDS["ajout_panier"])
    def ajout_panier(self):
        p = random.choice(PRODUITS)
        self.client.post("/cart", data={"product_id": p, "quantity": random.randint(1, 5)}, name="/cart [ajout]")

    @task(POIDS["voir_panier"])
    def voir_panier(self):
        self.client.get("/cart", name="/cart")

    @task(POIDS["commande"])
    def commande(self):
        self.ajout_panier()
        self.client.post("/cart/checkout", name="/cart/checkout", data={
            "email": "client@example.com", "street_address": "1 Rue de la Paix", "zip_code": "1080",
            "city": "Tunis", "state": "TN", "country": "Tunisie", "credit_card_number": "4432801561520454",
            "credit_card_expiration_month": "1", "credit_card_expiration_year": "2039",
            "credit_card_cvv": "672"})


# ---------- profil de charge : nombre d'utilisateurs seconde par seconde ----------
class Profil(LoadTestShape):
    def __init__(self):
        super().__init__()
        with open(PROFIL) as f:
            self.cibles = [int(float(r["utilisateurs"])) for r in csv.DictReader(f)]

    def tick(self):
        t = int(self.get_run_time())
        if t >= len(self.cibles):
            return None  # fin du profil : Locust s'arrête
        return max(self.cibles[t], 0), 100
