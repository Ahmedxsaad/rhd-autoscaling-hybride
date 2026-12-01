# À sourcer : `source env.sh`. Tout reste dans ce dossier (le ~/.kube de l'utilisateur n'est pas touché).
RACINE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PATH="$RACINE/outils:$PATH"
export KUBECONFIG="$RACINE/outils/kubeconfig"
export KIND_CLUSTER_NAME=autoscaling
export KUBECACHEDIR="$RACINE/outils/kube-cache"
