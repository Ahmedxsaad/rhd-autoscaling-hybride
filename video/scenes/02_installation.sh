source video/scenario.sh
note "On repart de zéro : suppression du cluster existant"
tape "./nettoyer.sh"
pause 1
note "Installation complète en une commande (idempotente)"
tape "./installer.sh"
pause 3
