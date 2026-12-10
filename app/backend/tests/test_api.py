import numpy as np
import pytest
from coachbasket.synthetic import H, W, session_sequence
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    from api.main import app
    with TestClient(app) as c:
        yield c


def auth(tok):
    return {"Authorization": f"Bearer {tok}"}


def register(c, email, role, team_code=None):
    r = c.post("/api/auth/register", json={"email": email, "name": email.split("@")[0], "password": "motdepasse",
                                            "role": role, "team_code": team_code})
    assert r.status_code in (200, 201), r.text
    return r.json()["access_token"]


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["statut"] == "ok"
    assert client.get("/api/referentiel").json()["erreurs"]


def test_auth(client):
    assert client.get("/api/auth/me").status_code == 401
    tok = client.post("/api/auth/login-json", json={"email": "admin@wemby.fr", "password": "admin"}).json()["access_token"]
    assert client.get("/api/auth/me", headers=auth(tok)).json()["role"] == "admin"
    assert client.post("/api/auth/login-json", json={"email": "admin@wemby.fr", "password": "faux"}).status_code == 401


def test_parcours_complet(client):
    from api.worker import run_once

    coach = register(client, "coach@test.fr", "entraineur")
    code = client.post("/api/teams", headers=auth(coach), json={"name": "Équipe test"}).json()["code"]
    joueur = register(client, "joueur@test.fr", "joueur", code)
    autre = register(client, "autre@test.fr", "joueur")

    kp, truth = session_sequence(3, 0.5, rng=np.random.default_rng(0))
    r = client.post("/api/videos/simulated", headers=auth(joueur),
                    json={"title": "Séance test", "fps": 30.0, "width": W, "height": H, "kp": kp.round(1).tolist()})
    assert r.status_code == 201, r.text
    vid = r.json()["id"]
    while run_once():
        pass

    v = client.get(f"/api/videos/{vid}", headers=auth(joueur)).json()
    assert v["statut"] == "terminee"
    n = len(v["tirs"])
    assert len(truth) - 1 <= n <= len(truth)  # le simulateur injecte des erreurs fortes, un tir peut être manqué
    assert client.get(f"/api/videos/{vid}/overlay", headers=auth(joueur)).status_code == 200

    # cloisonnement : un joueur hors de l'équipe ne voit pas la séance, l'entraîneur oui
    assert client.get(f"/api/videos/{vid}", headers=auth(autre)).status_code == 403
    assert client.get(f"/api/videos/{vid}", headers=auth(coach)).status_code == 200

    # validation par l'entraîneur
    shot = v["tirs"][0]
    r = client.post(f"/api/shots/{shot['id']}/feedback", headers=auth(coach),
                    json={"geste": shot["geste"], "erreurs": [], "resultat": "Réussi", "commentaire": "ok"})
    assert r.status_code in (200, 201), r.text
    assert client.post(f"/api/shots/{shot['id']}/feedback", headers=auth(autre),
                       json={"geste": shot["geste"], "erreurs": []}).status_code == 403

    stats = client.get("/api/stats/player", headers=auth(joueur)).json()
    assert stats["nb_tirs"] == n
    team = client.get("/api/stats/team", headers=auth(coach)).json()
    assert team["joueurs"][0]["nb_tirs"] == n

    assert client.get(f"/api/videos/{vid}/report.csv", headers=auth(joueur)).status_code == 200
    r = client.get(f"/api/videos/{vid}/report.pdf", headers=auth(joueur))
    assert r.status_code == 200 and r.content[:4] == b"%PDF"

    assert client.get("/api/feedback/export", headers=auth(coach)).status_code == 200
    admin = client.post("/api/auth/login-json", json={"email": "admin@wemby.fr", "password": "admin"}).json()["access_token"]
    a = client.get("/api/stats/admin", headers=auth(admin)).json()
    assert a["accord_validations"]["nb_validations"] == 1
    assert client.get("/api/stats/admin", headers=auth(coach)).status_code == 403

    assert client.delete(f"/api/videos/{vid}", headers=auth(joueur)).status_code in (200, 204)
    assert client.get(f"/api/videos/{vid}", headers=auth(joueur)).status_code == 404


def test_metrics(client):
    r = client.get("/metrics")
    assert r.status_code == 200 and "wemby" in r.text
