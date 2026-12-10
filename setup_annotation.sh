#!/bin/bash
# Installe les deux environnements (macOS ou Ubuntu) :
#   .venv-annot : pré-annotation (MediaPipe, OpenCV)
#   .venv-ls    : Label Studio
set -e
cd "$(dirname "$0")"
if [[ "$(uname)" == "Linux" ]]; then
  sudo apt update && sudo apt install -y python3-venv ffmpeg
else
  command -v ffmpeg >/dev/null || brew install ffmpeg
fi
python3 -m venv .venv-annot
.venv-annot/bin/pip install --upgrade pip
.venv-annot/bin/pip install mediapipe opencv-python numpy
python3 -m venv .venv-ls
.venv-ls/bin/pip install --upgrade pip
.venv-ls/bin/pip install label-studio
echo "Installation terminée."
