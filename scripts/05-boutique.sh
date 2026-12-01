#!/usr/bin/env bash
# Étape 5 : Online Boutique v0.10.7 (ns boutique, proxys Linkerd injectés) avec nos ajustements.
set -euo pipefail
source "$(dirname "$0")/../env.sh"
cd "$RACINE"
kubectl apply -k k8s/boutique >/dev/null
kubectl -n boutique wait --for=condition=available deploy --all --timeout=600s
kubectl -n boutique get deploy
