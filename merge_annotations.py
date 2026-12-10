#!/usr/bin/env python3
"""Reprend des annotations Label Studio déjà faites (export JSON) dans un nouveau fichier de tâches.

Les clips ont été redécoupés plus larges : les phases annotées sont recalées sur le nouveau début.
Usage :
  python merge_annotations.py annotation/labelstudio_lot_v2_part1.json annotation/exports/eliott.json
  -> annotation/labelstudio_lot_v2_part1_avec_annotations.json, à importer à la place du lot v2
"""
import json
import sys
from pathlib import Path

from recut_clips import FPS, shift_result

lot_path, exports = Path(sys.argv[1]), sys.argv[2:]
tasks = json.loads(lot_path.read_text(encoding="utf-8"))
by_clip = {t["data"]["clip"]: t for t in tasks}
n = 0
for e in exports:
    for old in json.loads(Path(e).read_text(encoding="utf-8")):
        anns = [a for a in old.get("annotations", []) if not a.get("was_cancelled") and a.get("result")]
        t = by_clip.get(old["data"].get("clip"))
        if not anns or t is None:
            continue
        offset = int(round((old["data"]["debut_s"] - t["data"]["debut_s"]) * FPS))
        n_frames = int(round((t["data"]["fin_s"] - t["data"]["debut_s"]) * FPS))
        t["annotations"] = [{"result": shift_result(anns[-1]["result"], offset, n_frames)}]
        n += 1
out = lot_path.with_name(lot_path.stem + "_avec_annotations.json")
out.write_text(json.dumps(tasks, ensure_ascii=False, indent=1), encoding="utf-8")
print(f"{n} annotation(s) reprise(s) sur {len(tasks)} tâches -> {out}")
