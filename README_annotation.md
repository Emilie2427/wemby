# Annotation des tirs (pré-annotation + Label Studio)

Tous les outils sont gratuits et open source : MediaPipe (Apache 2.0), OpenCV, FFmpeg, Label Studio Community (Apache 2.0).
Fonctionne sous macOS et Ubuntu. Les fichiers sont à placer dans le dossier PFE, à côté de `videos/`.

## 1. Installation (une seule fois)

```
chmod +x *.sh
./setup_annotation.sh
```

## 2. Pré-annotation automatique

Test rapide sur 3 vidéos :

```
./preannotate.sh --limit 3
```

Puis toutes les vidéos, avec répartition des clips en 2 lots (un par personne) :

```
./preannotate.sh --parts 2
```

Le traitement est long (plusieurs heures pour 10 h de vidéo). Il peut être interrompu et relancé : les squelettes déjà extraits sont gardés en cache.

Résultats dans `annotation/` :

| Fichier | Contenu |
| --- | --- |
| `clips/` | Un clip mp4 par tir détecté, à 30 images/s |
| `labelstudio_tasks_part1.json`, `_part2.json` | Tâches à importer dans Label Studio, pré-remplies |
| `features.csv` | Angles et mesures par clip, avec le geste et les erreurs proposés |
| `poses/` | Squelette de chaque clip (réutilisable pour l'entraînement) |
| `rejets.csv` | Éléments écartés et raison |
| `cache/`, `models/` | Squelettes des vidéos complètes, modèle MediaPipe |

## 3. Annotation dans Label Studio

1. Lancer `./start_labelstudio.sh`, puis ouvrir http://localhost:8080 et créer un compte local.
2. Créer un projet. Dans **Labeling Setup**, choisir **Custom template** et coller le contenu de `labelstudio_config.xml`.
3. Dans **Settings > Cloud Storage > Add Source Storage**, choisir **Local files** et indiquer le chemin absolu du dossier `annotation/clips`. Enregistrer **sans** synchroniser.
4. Dans **Import**, importer son fichier `labelstudio_tasks_partX.json`.
5. Pour chaque clip : vérifier le geste, ajuster les phases sur la ligne de temps, cocher ou décocher les erreurs, indiquer le résultat du tir, puis **Submit**.
6. En fin de séance : **Export** au format JSON, à conserver dans `annotation/exports/`.

Si les deux annotateurs travaillent sur des machines différentes, un seul lance la pré-annotation et partage le dossier `annotation/` : chacun a ainsi exactement les mêmes clips.

## 4. Règles d'annotation

- **Inexploitable** : joueur coupé, plusieurs joueurs mêlés, geste qui n'est pas un tir.
- **Phases** :
  - Préparation : jusqu'au point le plus bas du ballon.
  - Montée : du point bas jusqu'au lâcher.
  - Lâcher : les quelques images où le ballon quitte la main.
  - Accompagnement : la suite.
- **Erreurs** : ne cocher que ce qui est clairement visible. En cas de doute, ne pas cocher.
- Sur un échantillon commun d'une vingtaine de clips, annoter chacun de son côté puis comparer, pour aligner les critères.

## 5. Réglages

Les seuils de détection et d'erreurs sont dans `CONFIG`, en haut de `preannotate.py`. Ils sont provisoires et seront ajustés après comparaison entre les pré-labels et vos corrections.
