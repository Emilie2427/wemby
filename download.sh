#!/bin/bash
# Crée le venv, installe yt-dlp et télécharge toutes les vidéos dans ./videos
set -e
cd "$(dirname "$0")"
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip yt-dlp
mkdir -p videos
yt-dlp -a videos_basket.txt \
  -f "bv*[height<=1080]+ba/b" \
  --merge-output-format mp4 \
  --ignore-errors --no-overwrites \
  --download-archive videos/.archive.txt \
  -o "videos/%(channel)s/%(title)s [%(id)s].%(ext)s"
