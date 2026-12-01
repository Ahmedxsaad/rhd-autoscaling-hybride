#!/usr/bin/env bash
# Étape 1 : télécharge kind, kubectl et linkerd dans ./outils (copies portables, rien n'est installé sur le système).
set -euo pipefail
cd "$(dirname "$0")/.."
KIND_V=v0.33.0
KUBECTL_V=v1.37.0
LINKERD_V=edge-26.10.2
mkdir -p outils
dl() { # url fichier url_somme|sha256
  [ -x "outils/$2" ] && { echo "déjà présent : outils/$2"; return; }
  echo "téléchargement de $2..."
  curl -fsSL -o "outils/$2.tmp" "$1"
  case "$3" in http*) sum=$(curl -fsSL "$3" | awk '{print $1}');; *) sum="$3";; esac
  echo "$sum  outils/$2.tmp" | sha256sum -c --quiet
  mv "outils/$2.tmp" "outils/$2" && chmod +x "outils/$2"
}
dl "https://kind.sigs.k8s.io/dl/$KIND_V/kind-linux-amd64" kind "https://kind.sigs.k8s.io/dl/$KIND_V/kind-linux-amd64.sha256sum"
dl "https://dl.k8s.io/release/$KUBECTL_V/bin/linux/amd64/kubectl" kubectl "https://dl.k8s.io/release/$KUBECTL_V/bin/linux/amd64/kubectl.sha256"
dl "https://github.com/linkerd/linkerd2/releases/download/$LINKERD_V/linkerd2-cli-$LINKERD_V-linux-amd64" linkerd f85a0289b91c1031fd47fbfd5a04e1d54d83b5ac782ad3c623f9a60e3f7e170f
./outils/kind version; ./outils/kubectl version --client | head -1; ./outils/linkerd version --client --short
