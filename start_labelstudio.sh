#!/bin/bash
# Lance Label Studio en local (http://localhost:8080) en lui donnant accès aux clips
cd "$(dirname "$0")"
pick() { [ -e "$1" ] && echo "$1" || echo "../$1"; }
VENV=$(pick .venv-ls)
export LABEL_STUDIO_LOCAL_FILES_SERVING_ENABLED=true
if [ -e videos ]; then export LABEL_STUDIO_LOCAL_FILES_DOCUMENT_ROOT="$(pwd)"; else export LABEL_STUDIO_LOCAL_FILES_DOCUMENT_ROOT="$(cd .. && pwd)"; fi
"$VENV/bin/label-studio" start
