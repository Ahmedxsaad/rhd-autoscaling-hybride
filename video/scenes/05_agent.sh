source video/scenario.sh
note "Démarrage de l'agent hybride (C4) : un seul écrivain, aucun HPA actif"
tape "./demo.sh agent"
pause 2
note "Envoi d'une charge réelle avec trois rafales (Locust)"
tape "./demo.sh rafale-fond"
pause 2
note "Décisions de l'agent, cycle par cycle (Δ = 10 s)"
tape "./demo.sh suivre 500"
pause 2
