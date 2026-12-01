source video/scenario.sh
note "Le projet : un dossier autonome, rien n'est installé sur le système"
tape "ls"
pause 2
note "Les paramètres de l'agent hybride"
tape "sed -n '4,10p;19,24p' agent/config.yaml"
pause 3
