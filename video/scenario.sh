# Fonctions communes aux scénarios filmés (à sourcer). L'invite est générique : aucun nom d'utilisateur réel.
cd "$(dirname "${BASH_SOURCE[0]}")/.."
stty cols 118 rows 33 2>/dev/null
export TERM=xterm-256color COLUMNS=118 LINES=33
invite() { printf '\033[1;32metudiant@insat\033[0m:\033[1;34m~/rhd-autoscaling-hybride\033[0m$ '; }
# tape "commande" : affiche l'invite, « tape » la commande puis l'exécute réellement
tape() {
  invite
  local c=$1 i
  for ((i = 0; i < ${#c}; i++)); do printf '%s' "${c:i:1}"; sleep 0.03; done
  sleep 0.5; echo
  eval "$c"
}
# note "texte" : commentaire de narration à l'écran
note() { printf '\n\033[1;33m# %s\033[0m\n' "$1"; sleep 1.5; }
pause() { sleep "${1:-2}"; }
