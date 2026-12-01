#!/usr/bin/env bash
# Étape 4 : metrics-server (requis par le HPA natif) et Prometheus (ns monitoring).
set -euo pipefail
source "$(dirname "$0")/../env.sh"
cd "$RACINE"
kubectl apply -k k8s/metrics-server >/dev/null
kubectl apply -f k8s/monitoring/prometheus.yaml >/dev/null
[ -f k8s/monitoring/grafana.yaml ] && kubectl apply -f k8s/monitoring/grafana.yaml >/dev/null
kubectl -n kube-system rollout status deploy/metrics-server --timeout=300s
kubectl -n monitoring rollout status deploy/prometheus --timeout=300s
