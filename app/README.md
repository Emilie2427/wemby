# Wemby : coach de basket (application web)

Analyse du geste de tir à partir d'une vidéo : squelette (MediaPipe), découpage en phases, détection de 5 erreurs, note sur 100, corrections, comparaison à des tirs NBA de référence, suivi de la progression, validation par l'entraîneur.

```
app/
├── backend/        API FastAPI + worker d'analyse
│   ├── coachbasket/   cœur métier : squelette, tirs, phases, mesures, diagnostic, courbes, simulateur de squelettes
│   ├── api/           routes, base de données, stockage, authentification, métriques
│   └── tests/         pytest
├── frontend/       React (Vite) : séances, analyse image par image, progression, équipe, administration
├── ml/             construction du jeu de données et entraînement des modèles (MLflow)
├── simulator/      faux joueurs et séances simulées (démo, charge, augmentation de données)
├── deploy/         Prometheus, Grafana, MLflow
└── docker-compose.yml
```

## Rôles

| Rôle | Ce qu'il fait |
|---|---|
| Joueur | importe ses vidéos, voit ses tirs analysés et sa progression, peut corriger ses propres tirs |
| Entraîneur | crée une équipe (code d'invitation), suit ses joueurs, valide ou corrige les diagnostics |
| Administrateur | usage, temps de traitement, accord du modèle avec les validations, dérive des données, rechargement du modèle |

Compte administrateur créé au premier démarrage : `admin@wemby.fr` / `admin` (à changer dans `.env`).

## 1. Lancer sans Docker (développement)

Prérequis : Python 3.12, Node.js 22.

```bash
cd app/backend
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
uvicorn api.main:app --reload --port 8000
```

Dans un deuxième terminal :

```bash
cd app/frontend
npm install
npm run dev
```

L'application est sur http://localhost:5173 et la documentation de l'API sur http://localhost:8000/docs.
Les données (base SQLite, vidéos, modèles) sont dans `app/data/`. Le modèle de squelette MediaPipe est téléchargé automatiquement à la première analyse.

### Remplir l'application avec des données simulées

L'API doit tourner. Dans un troisième terminal (même venv) :

```bash
cd app/simulator
pip install requests
python simulate.py populate --players 6 --sessions 8
```

Connexion entraîneur : `coach@simulation.fr` / `simulation`. Joueurs : `joueur1@simulation.fr` … / `simulation`.
Les séances simulées n'ont pas de vidéo : seul le squelette est affiché.

Flux continu (démo du monitoring) : `python simulate.py stream --interval 20`.

## 2. Lancer avec Docker (pile complète)

```bash
cd app
cp .env.example .env      # puis changer JWT_SECRET et les mots de passe
docker compose up -d --build
```

| Service | Adresse |
|---|---|
| Application | http://localhost:8080 |
| API (documentation) | http://localhost:8000/docs |
| MLflow | http://localhost:5001 |
| Grafana (tableau « Wemby : production ») | http://localhost:3000 (admin / admin) |
| Prometheus | http://localhost:9090 |

Services : PostgreSQL, API, worker d'analyse (séparé de l'API), frontend nginx, MLflow, Prometheus, Grafana.
Les vidéos sont dans un volume Docker. Le code sait aussi écrire dans un stockage compatible S3 (`STORAGE_BACKEND=s3` et les variables `S3_*` dans `.env`).
Les modèles entraînés sont lus dans `app/data/models`, monté dans les conteneurs : le worker recharge le modèle automatiquement quand le fichier change.

Image plus légère sans PyTorch : `docker compose build --build-arg WITH_TORCH=false`.

## 3. Entraîner les modèles

```bash
cd app/ml
source ../backend/.venv/bin/activate
pip install -r requirements.txt
export MLFLOW_TRACKING_URI=http://localhost:5001   # facultatif : sans ça, MLflow écrit dans ml/mlflow.db
```

### 3.1 Jeu de données

À partir des exports Label Studio (JSON) de chaque annotateur :

```bash
python build_dataset.py --annotation ../../annotation \
  --exports ../../annotation/exports/eliott.json ../../annotation/exports/emilie.json \
  --synthetic data/synthetic
```

| Option | Source |
|---|---|
| `--exports` | annotations humaines (Label Studio, export JSON) |
| `--app` | validations des entraîneurs exportées depuis l'application (`GET /api/feedback/export`) |
| `--synthetic` | tirs synthétiques : `python ../simulator/simulate.py augment --out data/synthetic --n 1500` |
| `--prelabels` | pré-labels automatiques, uniquement pour tester la chaîne avant la fin de l'annotation |

Sorties : `data/dataset.csv`, `data/sequences.npz`, `data/accord_annotateurs.json` (kappa de Cohen sur les clips annotés par les deux).

### 3.2 Modèle classique (forêt aléatoire ou XGBoost)

```bash
python train_baseline.py --data data/dataset.csv            # forêt aléatoire
python train_baseline.py --data data/dataset.csv --xgboost  # XGBoost
```

Découpage entraînement / test par vidéo source. Le script compare chaque erreur aux règles de la pré-annotation sur le même jeu de test et écrit `app/data/models/diagnostic.joblib`, `reference_stats.json` (référence pour la dérive) et `metrics_baseline.json`. Le modèle est enregistré dans MLflow sous le nom `wemby-diagnostic`.

### 3.3 Modèle séquentiel (GRU bidirectionnel, PyTorch)

```bash
python train_sequence.py --data data/sequences.npz --epochs 60
```

Il prend la séquence de squelettes du tir et prédit le geste. Il n'est installé (`sequence.pt`) que s'il fait mieux que le modèle classique sur le geste, sinon il est écrit sous `sequence_candidat.pt` (`--force` pour l'installer quand même).

### 3.4 Mise en production

Le worker recharge le modèle dès que `diagnostic.joblib` ou `sequence.pt` change. Le bouton « Recharger le modèle » de la page Administration force le rechargement côté API. La version du modèle est affichée sur chaque tir.

## 4. Tests et qualité

```bash
cd app/backend
pytest -q
ruff check ../backend ../ml ../simulator
```

La CI GitHub Actions (`.github/workflows/ci.yml` à la racine du dépôt) lance le lint, les tests, la construction du frontend et des images Docker.

## 5. Résultats

| Élément | Valeur |
|---|---|
| Clips annotés (Eliott / Emilie / communs) | [à compléter] |
| Accord entre annotateurs (kappa geste) | [à compléter] |
| F1 macro geste, modèle classique | [à compléter] |
| F1 par erreur, modèle classique vs règles | [à compléter] |
| F1 macro geste, GRU | [à compléter] |
| Temps d'analyse moyen d'une vidéo | [à compléter] |
