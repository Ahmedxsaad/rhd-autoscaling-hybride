#!/usr/bin/env bash
# Supprime tout ce que le projet a créé hors de ce dossier : le cluster kind (conteneurs Docker),
# le réseau Docker « kind » s'il n'est plus utilisé, et l'image de l'agent.
# Les résultats (resultats/) et le code restent intacts.  Option --tout : supprime aussi l'image kindest/node.
set -euo pipefail
source "$(dirname "$0")/env.sh"
pkill -f "kubectl.*port-forward.*(prometheus|grafana)" 2>/dev/null || true
if kind get clusters 2>/dev/null | grep -qx autoscaling; then
  kind delete cluster --name autoscaling --kubeconfig "$KUBECONFIG"
fi
if docker network inspect kind >/dev/null 2>&1 && [ -z "$(docker network inspect kind -f '{{range .Containers}}x{{end}}')" ]; then
  docker network rm kind >/dev/null && echo "réseau Docker « kind » supprimé"
fi
docker image rm -f agent-hybride:1.0 >/dev/null 2>&1 && echo "image agent-hybride:1.0 supprimée" || true
if [ "${1:-}" = "--tout" ]; then
  docker image ls --format '{{.Repository}}:{{.Tag}}' | grep '^kindest/node' | xargs -r docker image rm >/dev/null && echo "image kindest/node supprimée"
fi
rm -rf outils/kube-cache outils/kubeconfig outils/kind-config.genere.yaml
echo "Nettoyage terminé."
