# CinéSearch — Moteur de recherche de films

Un moteur de recherche complet basé sur **Elasticsearch 8.11**, **Python 3.10+** et **Docker**.  
4 999 films indexés avec recherche full-text, recherche floue, agrégations et statistiques.

---

## Prérequis

| Outil | Version minimale |
|-------|-----------------|
| Python | 3.10+ |
| Docker Desktop | dernière version |
| Git | optionnel |

---

## Installation pas à pas

### 1. Se placer dans le dossier du projet

```bash
cd cinesearch
```

### 2. Créer l'environnement virtuel

**Windows — PowerShell :**
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

**Windows — CMD :**
```cmd
python -m venv .venv
.venv\Scripts\activate.bat
```

**Mac / Linux :**
```bash
python -m venv .venv
source .venv/bin/activate
```

> Le prompt de votre terminal doit afficher `(.venv)` pour confirmer l'activation.

### 3. Installer les dépendances

```bash
pip install -r requirements.txt
```

### 4. Placer le dataset

Copiez `movies_cleaned_v2.json` dans le dossier `data/` :
```
cinesearch/data/movies_cleaned_v2.json
```

### 5. Lancer Docker (Elasticsearch + Kibana)

```bash
docker compose up -d
```

Attendez ~30 secondes que les containers soient `healthy` :
```bash
docker compose ps
```

Vérifiez qu'Elasticsearch répond :
```bash
curl http://localhost:9200
```

### 6. Lancer l'application

```bash
python src/main.py
```

L'application se connecte automatiquement à ES (retry jusqu'à 30x) puis affiche le menu.

**Première utilisation → choisir `[1]` pour indexer le dataset.**

---

## Structure du projet

```
cinesearch/
├── docker-compose.yml     # Elasticsearch 8.11 + Kibana
├── requirements.txt       # Dépendances Python
├── README.md
├── .gitignore
├── data/                  # Placer movies_cleaned_v2.json ici
├── screenshots/           # Captures Kibana (optionnel)
└── src/
    ├── config.py          # Constantes + connexion ES + mapping
    ├── indexer.py         # Parsing bulk JSON + indexation
    ├── search.py          # 5 fonctions de recherche
    ├── analytics.py       # 7 fonctions d'agrégation
    └── main.py            # CLI interactive (menu)
```

---

## Fonctionnalités

### Recherche (options 2 à 6)

| Option | Fonction | Description |
|--------|----------|-------------|
| 2 | `search_by_title` | Match query sur le titre |
| 3 | `search_advanced` | Bool query multi-critères (titre, réalisateur, acteur, genre, année, note) |
| 4 | `search_plot` | Full-text sur synopsis + mise en évidence des termes |
| 5 | `search_fuzzy` | Tolérance aux fautes (distance d'édition 0-2) |
| 6 | `suggest_titles` | Auto-complétion par préfixe |

### Statistiques & Agrégations (options 7 à 13)

| Option | Fonction | Description |
|--------|----------|-------------|
| 7 | `global_stats` | Total, note moy/min/max, meilleur et pire film |
| 8 | `top_genres` | Genres les plus fréquents |
| 9 | `top_directors` | Réalisateurs les plus prolifiques |
| 10 | `top_actors` | Acteurs les plus présents |
| 11 | `films_by_decade` | Histogramme par décennie |
| 12 | `best_rated_directors` | Meilleurs réalisateurs par note moyenne (filtre min films) |
| 13 | `rating_by_genre` | Note moyenne par genre |

---

## URLs utiles

- **Elasticsearch** : http://localhost:9200
- **Kibana** : http://localhost:5601

---

## Arrêter les containers

```bash
docker compose down
```

Pour supprimer également les données indexées :
```bash
docker compose down -v
```
