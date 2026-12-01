#!/usr/bin/env bash
# Étape 3 : Linkerd (service mesh léger) — fournit débit et latence par service sans toucher au code.
set -euo pipefail
source "$(dirname "$0")/../env.sh"
cd "$RACINE"
kubectl apply --server-side -f k8s/linkerd/gateway-api-v1.5.1-standard.yaml >/dev/null
kubectl apply -f k8s/linkerd/linkerd-crds.yaml >/dev/null
if ! kubectl -n linkerd get deploy linkerd-destination >/dev/null 2>&1; then
  # Les certificats d'identité sont générés à l'installation (rien de secret n'est versionné).
  linkerd install | kubectl apply -f - >/dev/null
fi
linkerd check --wait 5m | tail -2
