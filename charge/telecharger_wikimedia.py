"""Télécharge une fois la trace publique (pages vues horaires de Wikipédia en anglais, 6 semaines).

Source : API REST Wikimedia (licence CC0). Le résultat est versionné dans charge/donnees/
pour que les expériences restent rejouables sans réseau.
"""
import json
import pathlib
import urllib.request

URL = ("https://wikimedia.org/api/rest_v1/metrics/pageviews/aggregate/"
       "en.wikipedia/all-access/user/hourly/2025010600/2025021623")
SORTIE = pathlib.Path(__file__).resolve().parent / "donnees" / "wikimedia_horaire.json"

req = urllib.request.Request(URL, headers={"User-Agent": "rhd-autoscaling-tp/1.0 (projet etudiant)"})
items = json.load(urllib.request.urlopen(req, timeout=30))["items"]
SORTIE.write_text(json.dumps({"source": URL, "debut": items[0]["timestamp"], "fin": items[-1]["timestamp"],
                              "vues": [it["views"] for it in items]}))
print(f"{len(items)} heures enregistrées dans {SORTIE}")
