#!/usr/bin/env bash
# Étape 2 : crée le cluster kind « autoscaling » (2 nœuds) avec un kubeconfig local au dossier.
set -euo pipefail
source "$(dirname "$0")/../env.sh"
cd "$RACINE"
mkdir -p resultats/brut
if kind get clusters 2>/dev/null | grep -qx autoscaling; then
  echo "Le cluster « autoscaling » existe déjà."
else
  sed -e "s#RESULTATS_HOTE#$RACINE/resultats#" -e "s#CHARGE_HOTE#$RACINE/charge#" cluster/kind-config.yaml > outils/kind-config.genere.yaml
  # le message final de kind affiche le chemin absolu du kubeconfig : on le remplace par un chemin relatif
  kind create cluster --config outils/kind-config.genere.yaml --kubeconfig "$KUBECONFIG" --wait 120s 2>&1 \
    | sed "s|$RACINE|.|g"
fi
kubectl get nodes -o wide
