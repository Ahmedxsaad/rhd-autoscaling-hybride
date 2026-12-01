#!/usr/bin/env bash
# Étape 6 : construit l'image de l'agent, la charge dans kind et applique RBAC + Deployment (0 réplica).
set -euo pipefail
source "$(dirname "$0")/../env.sh"
cd "$RACINE"
if [ ! -s agent/modele/prevision.pkl ]; then
  echo "Entraînement du modèle de prévision (≈2 min)..."
  OMP_NUM_THREADS=4 .venv/bin/python experiences/entrainer_prevision.py | tail -3
fi
docker build -q -t agent-hybride:1.0 agent/
kind load docker-image agent-hybride:1.0 --name autoscaling
kubectl apply -f k8s/agent/agent.yaml >/dev/null
echo "Agent prêt (démarré à la demande par demo.sh ou par la campagne)."
