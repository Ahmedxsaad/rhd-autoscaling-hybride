#!/usr/bin/env bash
# Démonstration pas à pas de l'agent hybride d'autoscaling.  Usage : ./demo.sh <commande>
#
#   etat                 état du cluster : nœuds, Linkerd, Online Boutique, Prometheus, agent
#   boutique             ouvre la boutique dans le navigateur (http://localhost:8080)
#   grafana              ouvre le tableau de bord Grafana (http://localhost:3000)
#   agent [stratégie]    démarre l'agent (hybride par défaut ; regle, mpc, reactif, observateur)
#   suivre [durée_s]     affiche les décisions de l'agent cycle par cycle
#   rafale               envoie une charge avec trois rafales (≈8 min) — à lancer pendant que l'agent tourne
#   rafale-fond          idem, sans afficher les réplicas (le terminal reste libre)
#   repli                démarre l'agent avec une panne de prévision injectée (t = 60 à 180 s)
#   hpa                  active le HPA natif (configuration C1) à la place de l'agent
#   resultats            régénère les tableaux et figures, ouvre le dossier des figures
#   arreter              arrête la charge et l'agent, supprime les HPA, remet 1 réplica par service
set -euo pipefail
cd "$(dirname "$0")"
source env.sh
PY=.venv/bin/python
SERVICES=$($PY -c "import yaml;print(' '.join(yaml.safe_load(open('agent/config.yaml'))['services']))")
DEMO_ID_F=outils/.demo_execution

titre() { printf '\n\033[1;34m%s\033[0m\n' "$*"; }

demarrer_agent() {  # stratégie [surcharge yaml]
  local strat=$1 extra=${2:-} id="demo/$(date +%H%M%S)_$1"
  echo "$id" > "$DEMO_ID_F"
  $PY - "$strat" "$id" "$extra" <<'EOF'
import sys, yaml
sys.path.insert(0, "experiences")
import banc, campagne
cfg = banc.charger_config()
cfg.update({"strategie": sys.argv[1], "execution": sys.argv[2]})
if sys.argv[3]:
    cfg.update(yaml.safe_load(sys.argv[3]))
campagne.ecrire_config_agent(cfg)
EOF
  kubectl -n autoscaling scale deploy/agent-hybride --replicas=0 >/dev/null
  kubectl -n autoscaling wait --for=delete pod -l app=agent-hybride --timeout=60s >/dev/null 2>&1 || true
  kubectl -n autoscaling scale deploy/agent-hybride --replicas=1 >/dev/null
  kubectl -n autoscaling rollout status deploy/agent-hybride --timeout=120s >/dev/null
  echo "Agent démarré (stratégie $strat). Traces : resultats/brut/$id/agent.csv"
  echo "Suivre les décisions : ./demo.sh suivre"
}

case "${1:-aide}" in
  etat)
    titre "Nœuds du cluster kind";            kubectl get nodes
    titre "Plan de contrôle Linkerd";          linkerd check --proxy -n boutique 2>/dev/null | tail -3 || true
    titre "Online Boutique (ns boutique)";     kubectl -n boutique get deploy
    titre "Observabilité (ns monitoring)";     kubectl -n monitoring get pods
    titre "Agent (ns autoscaling)";            kubectl -n autoscaling get deploy,pods
    titre "HPA actifs";                        kubectl -n boutique get hpa 2>/dev/null || true
    ;;
  boutique)
    pkill -f "port-forward svc/frontend 8080" 2>/dev/null || true
    (kubectl -n boutique port-forward svc/frontend 8080:80 >/dev/null 2>&1 &)
    sleep 2; xdg-open http://localhost:8080 >/dev/null 2>&1 || echo "Ouvrir http://localhost:8080"
    ;;
  grafana)
    pkill -f "port-forward svc/grafana 3000" 2>/dev/null || true
    (kubectl -n monitoring port-forward svc/grafana 3000:3000 >/dev/null 2>&1 &)
    sleep 2; xdg-open "http://localhost:3000/d/autoscaling" >/dev/null 2>&1 || echo "Ouvrir http://localhost:3000"
    ;;
  agent)
    kubectl -n boutique delete hpa --all >/dev/null 2>&1 || true   # un seul écrivain (BF06)
    demarrer_agent "${2:-hybride}"
    ;;
  repli)
    kubectl -n boutique delete hpa --all >/dev/null 2>&1 || true
    demarrer_agent hybride "panne_prevision: [[60, 180]]"
    echo "La prévision sera volontairement en panne entre t=60 s et t=180 s : l'agent doit passer en mode « repli »."
    ;;
  suivre)
    if [ -n "${2:-}" ]; then  # durée maximale en secondes (utile pour les enregistrements)
      timeout "$2" $PY experiences/suivre.py "resultats/brut/$(cat "$DEMO_ID_F")/agent.csv" || true
    else
      $PY experiences/suivre.py "resultats/brut/$(cat "$DEMO_ID_F")/agent.csv"
    fi
    ;;
  rafale|rafale-fond)
    $PY - <<'EOF'
import sys
sys.path.insert(0, "experiences"); sys.path.insert(0, "charge")
import banc, profils
banc.ecrire_profil("profils/demo/rafales.csv", profils.construire("rafales", 99))
banc.lancer_locust("demo", "profils/demo/rafales.csv", "brut/demo/locust_rafales.csv", graine=99)
print("Charge lancée : 90 s de préchauffage puis trois rafales (≈8 min au total).")
EOF
    if [ "$1" = rafale ]; then
      titre "Réplicas prêts (rafraîchi toutes les 5 s, Ctrl+C pour quitter)"
      watch -n 5 "kubectl -n boutique get deploy $SERVICES"
    fi
    ;;
  hpa)
    kubectl -n autoscaling scale deploy/agent-hybride --replicas=0 >/dev/null
    # même HPA que la configuration C1 : CPU du conteneur applicatif, cible ρ* = 50 %, bornes [1, 8]
    $PY -c 'import sys; sys.path.insert(0, "experiences"); import banc; c = banc.charger_config(); [banc.creer_hpa(s, c["r_min"], c["r_max"], 100 * c["rho_cible"]) for s in c["services"]]'
    sleep 20; kubectl -n boutique get hpa
    ;;
  resultats)
    $PY experiences/analyser.py
    xdg-open resultats/figures >/dev/null 2>&1 || echo "Figures dans resultats/figures"
    ;;
  arreter)
    kubectl -n bench delete job --all >/dev/null 2>&1 || true
    kubectl -n autoscaling scale deploy/agent-hybride --replicas=0 >/dev/null
    kubectl -n boutique delete hpa --all >/dev/null 2>&1 || true
    for s in $SERVICES; do kubectl -n boutique scale deploy "$s" --replicas=1 >/dev/null; done
    pkill -f "kubectl.*port-forward" 2>/dev/null || true
    echo "Charge et agent arrêtés, 1 réplica par service piloté."
    ;;
  *)
    sed -n '2,14p' "$0" | sed 's/^# \{0,1\}//'
    ;;
esac
