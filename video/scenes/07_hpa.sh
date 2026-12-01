source video/scenario.sh
note "Référence C1 : le HPA natif de Kubernetes (CPU du conteneur, cible 50 %)"
tape "./demo.sh hpa"
pause 3
tape "./demo.sh arreter"
pause 2
