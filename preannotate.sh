#!/bin/bash
# Lance la pré-annotation. Arguments transmis au script Python
# (ex. : ./preannotate.sh --limit 3   ou   ./preannotate.sh --parts 2)
# Cherche videos/ et .venv-annot dans ce dossier, sinon dans le dossier parent.
cd "$(dirname "$0")"
pick() { [ -e "$1" ] && echo "$1" || echo "../$1"; }
VENV=$(pick .venv-annot)
VIDEOS=$(pick videos)
ROOT=$( [ "$VIDEOS" = "videos" ] && echo . || echo .. )
"$VENV/bin/python" preannotate.py --videos "$VIDEOS" --out annotation --root "$ROOT" "$@"
