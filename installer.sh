#!/usr/bin/env bash
# Installation complète, étape par étape (idempotente : peut être relancée sans risque).
# Rien n'est installé sur le système : outils dans ./outils, kubeconfig dans ./outils/kubeconfig.
set -euo pipefail
cd "$(dirname "$0")"
etape() { printf '\n\033[1;34m==> %s\033[0m\n' "$1"; }
etape "1/7 Outils portables (kind, kubectl, linkerd)";      ./scripts/01-outils.sh
etape "2/7 Cluster kind à deux nœuds";                     ./scripts/02-cluster.sh
etape "3/7 Linkerd";                                       ./scripts/03-linkerd.sh
etape "4/7 metrics-server et Prometheus";                  ./scripts/04-observabilite.sh
etape "5/7 Online Boutique";                               ./scripts/05-boutique.sh
etape "6/7 Environnement Python local (.venv)"
[ -x .venv/bin/python ] || python3 -m venv .venv
.venv/bin/pip install -q -r requirements.txt
etape "7/7 Agent hybride (image + RBAC)";                  ./scripts/06-agent.sh
printf '\n\033[1;32mInstallation terminée.\033[0m  Vérification : ./verifier.sh   Démonstration : ./demo.sh\n'
