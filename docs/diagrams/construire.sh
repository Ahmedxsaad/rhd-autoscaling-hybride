#!/usr/bin/env bash
# Régénère les schémas Excalidraw (spec JSON -> .excalidraw -> PNG) avec l'outil Excalidraw local
# (~/.claude/skills/architecture-diagrams, conteneurs ; le canevas doit tourner : excalidraw.sh setup).
#   architecture          : style « croquis » (diapositives, vidéo, README)
#   architecture-rapport  : même schéma, style « clean », sans icônes ni pastilles (rapport imprimé : à la
#                           largeur d'une page, le texte doit rester lisible)
#   pitch-solution        : diapositive 3 du pitch
set -euo pipefail
cd "$(dirname "$0")/../.."
S=~/.claude/skills/architecture-diagrams/scripts
D=docs/diagrams
rendre() {  # $1 = nom
  python3 -I "$S/lint_excalidraw.py" "$D/$1.excalidraw" | tail -1
  "$S/excalidraw-cli" render "$D/$1.excalidraw" --scale 3 --padding 30 --embed-scene --out "$D/$1.png" > /dev/null
  # image opaque (RGB) : sans couche alpha, pdflatex n'ajoute pas de masque et le fond reste blanc pur ;
  # la scène intégrée (chunk tEXt) est conservée, le PNG se rouvre toujours dans Excalidraw
  python3 - "$D/$1.png" <<'PY'
import sys
from PIL import Image, PngImagePlugin
im = Image.open(sys.argv[1]); im.load()
info = PngImagePlugin.PngInfo()
for k, v in im.text.items():
    info.add_text(k, v)
fond = Image.new("RGB", im.size, "white"); fond.paste(im, mask=im.getchannel("A"))
fond.save(sys.argv[1], pnginfo=info, optimize=True)
PY
}
"$S/excalidraw-cli" build "$D/architecture.spec.json" -o "$D/_brut.excalidraw" | tail -1
python3 "$D/disposer.py" "$D/_brut.excalidraw" "$D/architecture.excalidraw"
rendre architecture
python3 - "$D/architecture.spec.json" "$D/_rapport.spec.json" <<'PY'
import json, sys
s = json.load(open(sys.argv[1]))
s["theme"] = "clean"
for n in s["nodes"]:
    n.pop("icon", None)
for e in s["edges"]:
    if e.pop("step", None) is not None:
        e.pop("label", None)
json.dump(s, open(sys.argv[2], "w"), ensure_ascii=False)
PY
"$S/excalidraw-cli" build "$D/_rapport.spec.json" -o "$D/_brut.excalidraw" | tail -1
python3 "$D/disposer.py" "$D/_brut.excalidraw" "$D/architecture-rapport.excalidraw" 50
rendre architecture-rapport
"$S/excalidraw-cli" build "$D/pitch-solution.spec.json" -o "$D/pitch-solution.excalidraw" | tail -1
rendre pitch-solution
rm -f "$D/_brut.excalidraw" "$D/_rapport.spec.json"
