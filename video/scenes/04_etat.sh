source video/scenario.sh
note "État du cluster : nœuds, Linkerd, boutique, observabilité, agent"
tape "./demo.sh etat"
pause 2
note "La boutique répond à travers le service mesh"
tape "kubectl -n monitoring exec deploy/prometheus -- wget -qO- http://frontend.boutique.svc.cluster.local/ | grep -o '<title>[^<]*' | head -1"
pause 2
