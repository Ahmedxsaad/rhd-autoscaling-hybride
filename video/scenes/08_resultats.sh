source video/scenario.sh
note "Analyse des 57 exécutions : métriques moyennes par campagne et par configuration"
tape ".venv/bin/python experiences/analyser.py"
pause 4
note "Comparaisons appariées (même charge, même graine) et chiffres du rapport"
tape ".venv/bin/python experiences/chiffres_rapport.py"
pause 4
