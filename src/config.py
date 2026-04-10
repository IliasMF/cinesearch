"""
config.py — Configuration globale et connexion Elasticsearch pour CinéSearch.

Contient uniquement les constantes et la logique de connexion.
"""

from __future__ import annotations

import sys
import time

from colorama import Fore, Style, init
from elasticsearch import Elasticsearch

# Initialisation colorama (couleurs Windows)
init(autoreset=True)

# ── Paramètres Elasticsearch ──────────────────────────────────────────────────

ES_HOST = "http://localhost:9200"
ES_INDEX = "movies"
ES_TIMEOUT = 30       # secondes par requête
ES_MAX_RETRIES = 30   # tentatives de connexion au démarrage
ES_RETRY_DELAY = 2    # secondes entre chaque tentative

# ── Mapping de l'index ────────────────────────────────────────────────────────

INDEX_MAPPING = {
    "settings": {
        "number_of_shards": 1,
        "number_of_replicas": 0,
    },
    "mappings": {
        "properties": {
            # Titre : recherche full-text + filtrage exact
            "title": {
                "type": "text",
                "fields": {"keyword": {"type": "keyword"}}
            },
            # Réalisateurs : full-text + agrégations
            "directors": {
                "type": "text",
                "fields": {"keyword": {"type": "keyword"}}
            },
            # Acteurs : full-text + agrégations
            "actors": {
                "type": "text",
                "fields": {"keyword": {"type": "keyword"}}
            },
            # Genres : filtrage exact + agrégations terms
            "genres": {"type": "keyword"},
            # Année de sortie
            "year": {"type": "integer"},
            # Note IMDb (0.0 – 10.0)
            "rating": {"type": "float"},
            # Classement IMDb
            "rank": {"type": "integer"},
            # Date de sortie — format ISO 8601 avec heure optionnelle
            "release_date": {
                "type": "date",
                "format": "strict_date_optional_time||epoch_millis"
            },
            # Synopsis — analyseur anglais pour stemming
            "plot": {
                "type": "text",
                "analyzer": "english"
            },
            # Durée en secondes
            "running_time_secs": {"type": "integer"},
            # URL de l'affiche
            "image_url": {"type": "keyword"},
            # Identifiant IMDb (ex: tt1234567)
            "imdb_id": {"type": "keyword"},
        }
    },
}


def get_es_client() -> Elasticsearch:
    """
    Crée et retourne un client Elasticsearch configuré.

    Returns:
        Elasticsearch: instance du client
    """
    return Elasticsearch(
        ES_HOST,
        request_timeout=ES_TIMEOUT,
        max_retries=3,
        retry_on_timeout=True,
    )


def wait_for_elasticsearch(
    max_retries: int = ES_MAX_RETRIES,
    delay: int = ES_RETRY_DELAY,
) -> Elasticsearch:
    """
    Attend qu'Elasticsearch soit disponible en réessayant à intervalles réguliers.

    Args:
        max_retries: Nombre maximum de tentatives
        delay:       Secondes entre chaque tentative

    Returns:
        Elasticsearch: client connecté

    Raises:
        SystemExit: si ES reste inaccessible après toutes les tentatives
    """
    es = get_es_client()

    print(f"{Fore.YELLOW}Connexion à Elasticsearch ({ES_HOST})...{Style.RESET_ALL}")

    for attempt in range(1, max_retries + 1):
        try:
            if es.ping():
                info = es.info()
                version = info["version"]["number"]
                print(
                    f"{Fore.GREEN}✓ Connecté à Elasticsearch {version}"
                    f"{Style.RESET_ALL}"
                )
                return es
        except Exception:
            pass  # ES pas encore prêt — on réessaie

        print(
            f"  Tentative {attempt}/{max_retries} — attente {delay}s...     ",
            end="\r",
            flush=True,
        )
        time.sleep(delay)

    # Toutes les tentatives épuisées
    print(f"\n{Fore.RED}✗ Impossible de joindre Elasticsearch après "
          f"{max_retries} tentatives.{Style.RESET_ALL}")
    print(f"{Fore.RED}  Vérifiez que Docker tourne : docker compose up -d{Style.RESET_ALL}")
    sys.exit(1)
