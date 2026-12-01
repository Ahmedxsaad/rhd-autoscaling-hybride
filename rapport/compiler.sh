#!/usr/bin/env bash
# Compile le rapport (pdflatex + bibtex) et nettoie les fichiers intermédiaires.
set -e
cd "$(dirname "$0")"
pdflatex -interaction=nonstopmode rapport.tex >/dev/null || true
bibtex rapport >/dev/null || true
pdflatex -interaction=nonstopmode rapport.tex >/dev/null || true
pdflatex -interaction=nonstopmode rapport.tex | grep -E '^!|undefined|Output written' || true
rm -f rapport.aux rapport.log rapport.out rapport.bbl rapport.blg rapport.toc
