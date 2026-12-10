#!/usr/bin/env python3
"""Redécoupe les clips des lots d'annotation avec des marges avant et après le tir.

Les clips d'origine s'arrêtent juste après le lâcher : on ne voit ni la préparation complète ni
l'arrivée du ballon. Ce script élargit chaque clip (sans dépasser les changements de plan) et
produit de nouveaux fichiers de tâches. Les noms des clips ne changent pas, donc les annotations
déjà faites restent valables ; si un export Label Studio est fourni, elles sont reprises dans les
nouvelles tâches (phases recalées sur le nouveau début de clip).

Usage :
  python recut_clips.py                                   # les deux lots réduits
  python recut_clips.py --exports annotation/exports/eliott.json
"""
import argparse
import json
import re
import subprocess
from pathlib import Path

import numpy as np

PRE_MIN, PRE_RATIO, PRE_MAX = 1.0, 0.4, 3.0     # avant le tir : 1 s minimum, 40 % du geste, 3 s maximum
POST_MIN, POST_RATIO, POST_MAX = 2.5, 1.0, 6.0  # après le tir : 2,5 s minimum, 100 % du geste (ralentis), 6 s maximum
MAX_LEN = 25.0
FPS = 30


def video_index(videos_dir):
    idx = {}
    for p in Path(videos_dir).rglob("*.mp4"):
        m = re.search(r"\[([A-Za-z0-9_-]{11})\]", p.name)
        if m:
            idx[m.group(1)] = p
    return idx


def duration(p):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                         capture_output=True, text=True).stdout.strip()
    return float(out) if out else None


def frame_rate(p):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=avg_frame_rate",
                          "-of", "csv=p=0", str(p)], capture_output=True, text=True).stdout.strip()
    try:
        a, b = out.split("/")
        return float(a) / float(b)
    except Exception:
        return 30.0


def detect_cuts(src, a, b, fps):
    """Changements de plan entre a et b (s). Décodage par ffmpeg (gère l'AV1).

    Un plan change quand l'histogramme de couleur chute brutalement sur une seule image, que les
    images voisines sont stables (ce n'est pas un panoramique) et que le changement persiste
    (ce n'est pas un flash).
    """
    import cv2
    a = max(0.0, a)
    w, h = 96, 54
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", f"{a:.3f}", "-i", str(src), "-t", f"{b - a:.3f}",
                          "-vf", f"scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                         capture_output=True).stdout
    frames = np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3) if raw else np.zeros((0, h, w, 3), np.uint8)
    hs = []
    for f in frames:
        hsv = cv2.cvtColor(f, cv2.COLOR_BGR2HSV)
        hist = cv2.calcHist([hsv], [0, 1], None, [32, 32], [0, 180, 0, 256])
        cv2.normalize(hist, hist)
        hs.append(hist)
    n = len(hs)
    corr = lambda i, j: cv2.compareHist(hs[i], hs[j], cv2.HISTCMP_CORREL)
    c = [1.0] + [corr(i - 1, i) for i in range(1, n)]
    cuts = []
    for i in range(1, n):
        if c[i] >= 0.5:
            continue
        if (i < 2 or c[i - 1] > 0.8) and (i + 1 >= n or c[i + 1] > 0.8) and (i + 1 >= n or corr(i - 1, i + 1) < 0.6):
            cuts.append(a + i / fps)
    return np.array(cuts)


def window(core0, core1, src, fps, vdur):
    d = core1 - core0
    t0 = core0 - min(PRE_MAX, max(PRE_MIN, PRE_RATIO * d))
    t1 = core1 + min(POST_MAX, max(POST_MIN, POST_RATIO * d))
    limits = []
    if src is not None:
        cuts = detect_cuts(src, t0, t1, fps)
        before = cuts[cuts <= core0 + 0.05]
        after = cuts[cuts > core1]
        if len(before) and before[-1] > t0:
            t0 = float(before[-1])
            limits.append("début")
        if len(after) and after[0] < t1:
            t1 = float(after[0]) - 1 / 30
            limits.append("fin")
    t0 = max(0.0, t0)
    if vdur:
        t1 = min(vdur, t1)
    if t1 - t0 > MAX_LEN:
        t0 = t1 - MAX_LEN
    return t0, t1, limits


def cut(src, t0, t1, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.stem + ".tmp.mp4")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-ss", f"{t0:.3f}", "-i", str(src), "-t", f"{t1 - t0:.3f}",
                    "-r", str(FPS), "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
                    "-pix_fmt", "yuv420p", str(tmp)], check=True)
    tmp.replace(dst)  # écriture atomique : pas de clip tronqué si le script est interrompu


def is_complete(p, expected):
    d = duration(p) if p.exists() else None
    return d is not None and abs(d - expected) < 0.25


def shift_result(results, offset_frames, n_frames):
    out = []
    for r in results:
        r = json.loads(json.dumps(r))
        if r.get("type") == "timelinelabels":
            for rg in r["value"]["ranges"]:
                rg["start"] = max(1, min(n_frames, rg["start"] + offset_frames))
                rg["end"] = max(1, min(n_frames, rg["end"] + offset_frames))
        out.append(r)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ann", default="annotation")
    ap.add_argument("--videos", default="../videos")
    ap.add_argument("--lots", nargs="+", default=["labelstudio_lot_reduit_part1.json", "labelstudio_lot_reduit_part2.json"])
    ap.add_argument("--exports", nargs="*", default=[], help="exports JSON Label Studio dont on reprend les annotations")
    ap.add_argument("--only-cut", action="store_true", help="découpe seulement (pas de fichiers de tâches)")
    a = ap.parse_args()
    ann = Path(a.ann)
    vids = video_index(a.videos)
    done = {}
    for e in a.exports:
        for t in json.loads(Path(e).read_text(encoding="utf-8")):
            anns = [x for x in t.get("annotations", []) if not x.get("was_cancelled")]
            if anns:
                done[t["data"]["clip"]] = anns[-1]["result"]
    caches, durs = {}, {}
    wfile = ann / "clips_v2" / "fenetres.json"
    windows = json.loads(wfile.read_text()) if wfile.exists() else {}
    stats = {"clips": 0, "limite_debut": 0, "limite_fin": 0, "reprises": 0}
    for lot in a.lots:
        tasks = json.loads((ann / lot).read_text(encoding="utf-8"))
        out_tasks = []
        for task in tasks:
            d = task["data"]
            name, vid = d["clip"], d["clip"].rsplit("_", 1)[0]
            src = vids.get(vid)
            if src is None:
                print(f"Vidéo source introuvable pour {name}")
                continue
            if vid not in caches:
                caches[vid] = frame_rate(src)
                durs[vid] = duration(src)
            core0, core1 = d.get("debut_coeur_s", d["debut_s"]), d.get("fin_coeur_s", d["fin_s"])
            if name in windows:
                t0, t1, limits = windows[name]
            else:
                t0, t1, limits = window(core0, core1, src, caches[vid], durs[vid])
            dst = ann / "clips_v2" / f"{name}.mp4"
            if name not in windows or not dst.exists():
                cut(src, t0, t1, dst)
                windows[name] = [t0, t1, limits]
                wfile.write_text(json.dumps(windows))
            stats["clips"] += 1
            stats["limite_debut"] += "début" in limits
            stats["limite_fin"] += "fin" in limits
            if a.only_cut:
                continue
            offset = int(round((core0 - t0) * FPS))
            n_frames = int(round((t1 - t0) * FPS))
            alert = d["alertes"] if d["alertes"] != "aucune" else ""
            if limits:
                alert = ", ".join(x for x in [alert, "coupé par un changement de plan (" + " et ".join(limits) + ")"] if x)
            nt = {"data": {**d, "video": d["video"].replace("/clips/", "/clips_v2/"), "debut_s": round(t0, 2),
                           "fin_s": round(t1, 2), "debut_coeur_s": core0, "fin_coeur_s": core1, "alertes": alert or "aucune"},
                  "predictions": [{**p, "result": shift_result(p["result"], offset, n_frames)} for p in task["predictions"]]}
            if name in done:
                nt["annotations"] = [{"result": shift_result(done[name], offset, n_frames)}]
                stats["reprises"] += 1
            out_tasks.append(nt)
        if not a.only_cut:
            fn = ann / lot.replace("lot_reduit", "lot_v2")
            fn.write_text(json.dumps(out_tasks, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"{fn.name} : {len(out_tasks)} tâches")
    print(stats)


if __name__ == "__main__":
    main()
