#!/usr/bin/env bash
# Enregistre les scènes de la vidéo d'installation et de test : chaque scène est une vraie session de terminal
# (commande `script`), rejouée ensuite par video/rendu_terminal.py.
# Usage : video/enregistrer.sh [scène...]   (sans argument : toutes, dans l'ordre)
# Pendant la scène 05, un tableau de bord est tracé à partir des séries Prometheus de la même fenêtre.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p video/sessions
scenes=("$@")
[ ${#scenes[@]} -eq 0 ] && scenes=($(ls video/scenes | sed 's/\.sh$//'))
for s in "${scenes[@]}"; do
  echo "== scène $s"
  debut=$(date +%s)
  script -q -E never --log-out "video/sessions/$s.out" --log-timing "video/sessions/$s.tim" \
         -c "bash video/scenes/$s.sh" > /dev/null
  fin=$(date +%s)
  echo "$debut $fin" > "video/sessions/$s.fenetre"
  echo "   $(( fin - debut )) s"
done
