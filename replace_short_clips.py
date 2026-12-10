#!/usr/bin/env python3
"""Remplace, dans les lots v2, les clips où l'on ne voit pas la fin du tir (moins de MIN_POST s après le
geste à cause d'un changement de plan) par d'autres tirs exploitables du corpus. Relançable : les
fenêtres déjà calculées sont gardées dans annotation/clips_v2/fenetres.json.
"""
import collections
import json
import sys
from pathlib import Path

import recut_clips as R

MIN_POST, MIN_PRE = 1.0, 0.5
ann = Path("annotation")
vids = R.video_index("../videos")
wfile = ann / "clips_v2" / "fenetres.json"
windows = json.loads(wfile.read_text())
rejected_file = ann / "clips_v2" / "fenetres_rejetees.json"
rejected = json.loads(rejected_file.read_text()) if rejected_file.exists() else {}

lots = {f: json.loads((ann / f).read_text(encoding="utf-8")) for f in ("labelstudio_lot_v2_part1.json", "labelstudio_lot_v2_part2.json")}
common = set(json.loads((ann / "clips_communs.json").read_text()))


def ok(d, w):
    return w[1] - d["fin_coeur_s"] >= MIN_POST and d["debut_coeur_s"] - w[0] >= MIN_PRE


# vivier : tous les tirs exploitables du corpus, hors lots actuels
pool = []
used = {t["data"]["clip"] for l in lots.values() for t in l}
for f in ("labelstudio_tasks_part1.json", "labelstudio_tasks_part2.json"):
    for t in json.loads((ann / f).read_text(encoding="utf-8")):
        d = t["data"]
        g = t["predictions"][0]["result"][0]["value"]["choices"][0]
        if g in ("Tir en suspension", "Lancer franc") and d["alertes"] == "aucune" and d["fin_s"] - d["debut_s"] >= 1.5 \
                and d["clip"] not in used and d["clip"] not in rejected:
            pool.append(t)
per_video = collections.Counter(t["data"]["clip"].rsplit("_", 1)[0] for l in lots.values() for t in l)


def candidate():
    pool.sort(key=lambda t: per_video[t["data"]["clip"].rsplit("_", 1)[0]])
    while pool:
        t = pool.pop(0)
        d = dict(t["data"], debut_coeur_s=t["data"]["debut_s"], fin_coeur_s=t["data"]["fin_s"])
        name, vid = d["clip"], d["clip"].rsplit("_", 1)[0]
        src = vids.get(vid)
        if src is None:
            continue
        w = R.window(d["debut_coeur_s"], d["fin_coeur_s"], src, R.frame_rate(src), R.duration(src))
        if not ok(d, w):
            rejected[name] = w
            rejected_file.write_text(json.dumps(rejected))
            continue
        R.cut(src, w[0], w[1], ann / "clips_v2" / f"{name}.mp4")
        windows[name] = list(w)
        wfile.write_text(json.dumps(windows))
        per_video[vid] += 1
        off = int(round((d["debut_coeur_s"] - w[0]) * R.FPS))
        n = int(round((w[1] - w[0]) * R.FPS))
        alert = "coupé par un changement de plan (" + " et ".join(w[2]) + ")" if w[2] else "aucune"
        nd = {**d, "video": d["video"].replace("/clips/", "/clips_v2/"), "debut_s": round(w[0], 2), "fin_s": round(w[1], 2), "alertes": alert}
        return {"data": nd, "predictions": [{**p, "result": R.shift_result(p["result"], off, n)} for p in t["predictions"]]}
    sys.exit("Vivier épuisé")


repl_file = ann / "clips_v2" / "remplacements.json"
replacements = json.loads(repl_file.read_text(encoding="utf-8")) if repl_file.exists() else {}
changed = 0
for f, tasks in lots.items():
    for i, t in enumerate(tasks):
        d = t["data"]
        if ok(d, windows[d["clip"]]) or t.get("annotations"):
            continue
        old = d["clip"]
        if old in common and old in replacements:
            tasks[i] = json.loads(json.dumps(replacements[old]))
        else:
            tasks[i] = candidate()
            if old in common:
                replacements[old] = tasks[i]
                repl_file.write_text(json.dumps(replacements, ensure_ascii=False), encoding="utf-8")
        changed += 1
        (ann / f).write_text(json.dumps(tasks, ensure_ascii=False, indent=1), encoding="utf-8")
if replacements:
    c = [replacements.get(x, {"data": {"clip": x}})["data"]["clip"] for x in common]
    (ann / "clips_communs.json").write_text(json.dumps(c, indent=1))
print(f"{changed} clips remplacés")
