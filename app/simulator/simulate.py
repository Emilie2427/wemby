#!/usr/bin/env python3
"""Simulateur de données.

Deux usages :

1. populate : crée un entraîneur, une équipe et des joueurs fictifs, puis leur envoie des séances
   simulées (squelettes générés, avec erreurs injectées) étalées sur plusieurs semaines. Les joueurs
   progressent : leur taux d'erreurs baisse au fil des séances. Sert à remplir les tableaux de bord
   et à tester l'application sous charge.

     python simulate.py populate --api http://localhost:8000 --players 6 --sessions 8

2. stream : envoie une nouvelle séance simulée toutes les N secondes (flux continu), pour la démo
   et pour observer le monitoring.

     python simulate.py stream --api http://localhost:8000 --interval 20

3. augment : génère un jeu de squelettes synthétiques étiquetés (npz + labels.json) pour compléter
   l'entraînement des modèles (voir ml/train_baseline.py --synthetic).

     python simulate.py augment --out ../ml/data/synthetic --n 1500
"""
import argparse
import json
import random
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from coachbasket.synthetic import ERROR_KEYS, H, W, session_sequence, shot_sequence  # noqa: E402

FIRST = ["Lucas", "Inès", "Hugo", "Léa", "Nathan", "Chloé", "Yanis", "Manon", "Adam", "Jade", "Rayan", "Sarah"]
LAST = ["Martin", "Bernard", "Diallo", "Petit", "Nguyen", "Moreau", "Traoré", "Lefèvre", "Garcia", "Roux"]


class Client:
    def __init__(self, base):
        import requests
        self.base = base.rstrip("/")
        self.s = requests.Session()

    def call(self, method, path, token=None, **kw):
        h = {"Authorization": f"Bearer {token}"} if token else {}
        r = self.s.request(method, self.base + path, headers=h, timeout=60, **kw)
        if r.status_code >= 400:
            raise RuntimeError(f"{method} {path} : {r.status_code} {r.text[:200]}")
        return r.json() if r.content else None

    def account(self, email, name, role, team_code=None, password="simulation"):
        try:
            return self.call("POST", "/api/auth/register", json={"email": email, "name": name, "password": password,
                                                                 "role": role, "team_code": team_code})["access_token"]
        except RuntimeError as e:
            if "409" not in str(e):
                raise
            return self.call("POST", "/api/auth/login-json", json={"email": email, "password": password})["access_token"]

    def send_session(self, token, title, error_rate, n_shots, when=None, rng=None):
        kp, truth = session_sequence(n_shots, error_rate, rng=rng)
        body = {"title": title, "fps": 30.0, "width": W, "height": H, "kp": np.round(kp, 1).tolist()}
        if when:
            body["created_at"] = when.isoformat()
        return self.call("POST", "/api/videos/simulated", token, json=body), truth


def populate(a):
    rng = np.random.default_rng(a.seed)
    random.seed(a.seed)
    c = Client(a.api)
    coach = c.account(a.coach_email, "Coach Simulé", "entraineur")
    me = c.call("GET", "/api/auth/me", coach)
    if me.get("equipe"):
        code = me["equipe"]["code"]
    else:
        code = c.call("POST", "/api/teams", coach, json={"name": a.team})["code"]
    print(f"Équipe « {a.team} », code {code}, entraîneur {a.coach_email} (mot de passe : simulation)")
    now = datetime.now(timezone.utc)
    for p in range(a.players):
        name = f"{FIRST[p % len(FIRST)]} {LAST[(p * 3) % len(LAST)]}"
        email = f"joueur{p + 1}@simulation.fr"
        tok = c.account(email, name, "joueur", code)
        start_rate = rng.uniform(0.35, 0.6)
        end_rate = start_rate * rng.uniform(0.2, 0.6)
        for s in range(a.sessions):
            rate = start_rate + (end_rate - start_rate) * s / max(1, a.sessions - 1)
            when = now - timedelta(days=(a.sessions - s) * 4 + int(rng.integers(0, 3)), hours=int(rng.integers(0, 10)))
            c.send_session(tok, f"Séance de tir {s + 1}", rate, int(rng.integers(4, 9)), when, rng)
        print(f"  {name} ({email}) : {a.sessions} séances envoyées")
    print("Terminé. Les séances sont analysées par le worker en quelques secondes.")


def stream(a):
    rng = np.random.default_rng(a.seed)
    c = Client(a.api)
    tok = c.account(a.email, "Joueur en direct", "joueur")
    i = 0
    while a.count == 0 or i < a.count:
        i += 1
        v, truth = c.send_session(tok, f"Flux simulé {i}", float(rng.uniform(0.1, 0.5)), int(rng.integers(3, 7)), rng=rng)
        print(f"Séance {v['id']} envoyée : {len(truth)} tirs, {sum(len(t['erreurs']) for t in truth)} erreurs injectées")
        time.sleep(a.interval)


def augment(a):
    rng = np.random.default_rng(a.seed)
    out = Path(a.out)
    (out / "poses").mkdir(parents=True, exist_ok=True)
    labels = []
    for i in range(a.n):
        geste = "Lancer franc" if rng.random() < 0.3 else "Tir en suspension"
        errs = [e for e in ERROR_KEYS if rng.random() < 0.3 and not (geste == "Lancer franc" and e == "Déséquilibre à la réception")]
        kp = shot_sequence(errs, geste, rng=rng, idle=float(rng.uniform(0.2, 0.6)))
        name = f"synth_{i:05d}"
        np.savez_compressed(out / "poses" / f"{name}.npz", kp=kp, t=(np.arange(len(kp)) / 30.0).astype(np.float32))
        labels.append({"clip": name, "geste": geste, "erreurs": errs})
    (out / "labels.json").write_text(json.dumps(labels, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{a.n} tirs synthétiques écrits dans {out}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("populate")
    p.add_argument("--api", default="http://localhost:8000")
    p.add_argument("--players", type=int, default=6)
    p.add_argument("--sessions", type=int, default=8)
    p.add_argument("--team", default="Équipe simulée")
    p.add_argument("--coach-email", default="coach@simulation.fr")
    p.add_argument("--seed", type=int, default=7)
    s = sub.add_parser("stream")
    s.add_argument("--api", default="http://localhost:8000")
    s.add_argument("--interval", type=float, default=20)
    s.add_argument("--count", type=int, default=0, help="0 = sans fin")
    s.add_argument("--email", default="flux@simulation.fr")
    s.add_argument("--seed", type=int, default=11)
    g = sub.add_parser("augment")
    g.add_argument("--out", default="../ml/data/synthetic")
    g.add_argument("--n", type=int, default=1500)
    g.add_argument("--seed", type=int, default=3)
    a = ap.parse_args()
    {"populate": populate, "stream": stream, "augment": augment}[a.cmd](a)


if __name__ == "__main__":
    main()
