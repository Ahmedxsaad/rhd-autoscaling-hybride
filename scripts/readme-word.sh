#!/usr/bin/env bash
# Produit README.docx (version Word du README, livrable) avec LibreOffice en mode sans interface.
# Un profil LibreOffice temporaire est utilisé : la configuration de l'utilisateur n'est jamais touchée.
set -euo pipefail
cd "$(dirname "$0")/.."
profil=$(mktemp -d)
trap 'rm -rf -- "${profil:?}"' EXIT
travail=$(mktemp -d)
trap 'rm -rf -- "${profil:?}" "${travail:?}"' EXIT
# Markdown -> HTML (tableaux et blocs de code), puis HTML -> DOCX par LibreOffice
.venv/bin/python - "$travail/README.html" <<'PY'
import pathlib, sys, markdown
corps = markdown.markdown(pathlib.Path("README.md").read_text(), extensions=["tables", "fenced_code", "sane_lists"])
# Le schéma ASCII du README ne s'affiche pas correctement dans Word (polices de dessin de boîtes) :
# on le remplace par la diapositive d'architecture, intégrée dans le document.
import base64, re
image = base64.b64encode(pathlib.Path("video/diapos/png/diapo-2.png").read_bytes()).decode()
corps = re.sub(r"<pre><code>.*?</code></pre>", f'<p><img src="data:image/png;base64,{image}" width="620"></p>',
               corps, count=1, flags=re.S)
style = """<style>
body { font-family: 'Liberation Sans', Arial, sans-serif; font-size: 10.5pt; }
h1 { color: #004884; font-size: 20pt; } h2 { color: #004884; font-size: 14pt; } h3 { font-size: 12pt; }
code { font-family: 'Liberation Mono', monospace; font-size: 9pt; }
pre, pre code { font-family: 'Liberation Mono', monospace; font-size: 7pt; white-space: pre; }
pre { background: #f2f2f2; padding: 4pt; }
table { border-collapse: collapse; } th, td { border: 1px solid #999; padding: 2pt 4pt; font-size: 9pt; }
th { background: #e6eef6; }
</style>"""
pathlib.Path(sys.argv[1]).write_text(f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>README</title>{style}</head><body>{corps}</body></html>")
PY
soffice -env:UserInstallation="file://$profil" --headless --infilter="HTML (StarWriter)" --convert-to "docx:MS Word 2007 XML" \
        --outdir "$travail" "$travail/README.html" > /dev/null
cp "$travail/README.docx" README.docx
echo "README.docx"
