#!/usr/bin/env bash
# Vérifie, point par point, que la solution est correctement déployée et fonctionne.
# Chaque ligne affiche ✓ ou ✗ ; le code de sortie est le nombre d'échecs.
cd "$(dirname "$0")"
source env.sh
PY=.venv/bin/python
echecs=0
ok()   { printf '  \033[32m✓\033[0m %s\n' "$1"; }
ko()   { printf '  \033[31m✗\033[0m %s\n' "$1"; echecs=$((echecs+1)); }
test_() { local libelle=$1; shift; if "$@" >/dev/null 2>&1; then ok "$libelle"; else ko "$libelle"; fi; }
titre() { printf '\n\033[1m%s\033[0m\n' "$1"; }

SERVICES=$($PY -c "import yaml;print(' '.join(yaml.safe_load(open('agent/config.yaml'))['services']))" 2>/dev/null)

titre "Outils et environnement"
test_ "kind, kubectl et linkerd présents dans ./outils" test -x outils/kind -a -x outils/kubectl -a -x outils/linkerd
test_ "environnement Python local (.venv)" $PY -c "import sklearn, kubernetes, pandas"
test_ "kubeconfig local au projet (~/.kube non utilisé)" test -f "$KUBECONFIG"

titre "Plate-forme (cluster kind)"
test_ "2 nœuds Ready (control-plane + worker)" bash -c '[ "$(kubectl get nodes --no-headers | grep -c " Ready ")" = 2 ]'
test_ "Linkerd opérationnel (linkerd check)" linkerd check
test_ "11 Deployments Online Boutique disponibles" bash -c '[ "$(kubectl -n boutique get deploy -o jsonpath="{range .items[*]}{.status.availableReplicas}{\"\n\"}{end}" | grep -c "^[1-9]")" = 11 ]'
test_ "proxy Linkerd injecté dans le frontend" bash -c 'kubectl -n boutique get pod -l app=frontend -o jsonpath="{.items[0].spec.containers[*].name} {.items[0].spec.initContainers[*].name}" | grep -q linkerd-proxy'
test_ "Prometheus prêt" kubectl -n monitoring rollout status deploy/prometheus --timeout=5s
test_ "metrics-server prêt (requis par le HPA natif)" kubectl -n kube-system rollout status deploy/metrics-server --timeout=5s
test_ "la boutique répond (HTTP 200 sur /)" kubectl -n monitoring exec deploy/prometheus -- wget -qO- http://frontend.boutique.svc.cluster.local/_healthz

titre "Mesures (M1 Perception)"
$PY - <<'EOF' && ok "Prometheus voit les métriques Linkerd et cAdvisor des services pilotés" || ko "métriques Linkerd / cAdvisor manquantes"
import sys, yaml
sys.path.insert(0, "experiences")
import banc
svc = yaml.safe_load(open("agent/config.yaml"))["services"]
up = banc.par_deploiement('up{job="linkerd-proxy"}')
cpu = banc.promql('count by (pod) (container_cpu_usage_seconds_total{namespace="boutique"})')
assert all(s in up for s in svc) and len(cpu) > 0
EOF

titre "Agent hybride"
test_ "image agent-hybride:1.0 chargée dans le worker" bash -c 'docker exec autoscaling-worker crictl images | grep -q agent-hybride'
test_ "modèle de prévision entraîné (agent/modele/prevision.pkl)" test -s agent/modele/prevision.pkl
test_ "tests de contrat des modules M2–M6" env OMP_NUM_THREADS=1 $PY -m unittest discover -s agent/tests
SA=system:serviceaccount:autoscaling:agent-hybride
test_ "RBAC : l'agent peut modifier deployments/scale dans boutique" bash -c "[ \"\$(kubectl auth can-i patch deployments --subresource=scale -n boutique --as=$SA)\" = yes ]"
test_ "RBAC : l'agent ne peut pas supprimer un Deployment" bash -c "[ \"\$(kubectl auth can-i delete deployments -n boutique --as=$SA)\" = no ]"
test_ "RBAC : l'agent n'a aucun droit hors du namespace boutique" bash -c "[ \"\$(kubectl auth can-i patch deployments --subresource=scale -n kube-system --as=$SA)\" = no ]"
if [ "$(kubectl -n autoscaling get deploy agent-hybride -o jsonpath='{.spec.replicas}')" = 1 ]; then
  test_ "un seul écrivain : aucun HPA actif pendant que l'agent pilote (BF06)" bash -c '[ -z "$(kubectl -n boutique get hpa --no-headers 2>/dev/null)" ] || grep -q observateur <(kubectl -n autoscaling get cm agent-config -o yaml)'
fi

titre "Résultats"
if ls resultats/brut/principal/*/meta.json >/dev/null 2>&1; then
  test_ "campagne principale présente et analysable" $PY experiences/analyser.py
  test_ "figures générées" test -s resultats/figures/barres_principal_rafales.pdf
else
  ko "aucune campagne dans resultats/brut (lancer : .venv/bin/python experiences/campagne.py principal)"
fi

echo
if [ $echecs = 0 ]; then printf '\033[1;32mTout est OK.\033[0m\n'; else printf '\033[1;31m%d vérification(s) en échec.\033[0m\n' $echecs; fi
exit $echecs
