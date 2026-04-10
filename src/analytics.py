"""
analytics.py — Agrégations et statistiques pour CinéSearch.

Toutes les fonctions retournent des données structurées (list/dict)
prêtes à être affichées par main.py via tabulate.
"""

from __future__ import annotations

from colorama import Fore, Style
from elasticsearch import Elasticsearch
from elasticsearch.exceptions import ApiError, TransportError

from config import ES_INDEX


def global_stats(es: Elasticsearch) -> dict:
    """
    Calcule les statistiques globales de la collection.

    Retourne le total de films, les notes min/moy/max ainsi que
    les meilleur et pire films.

    Args:
        es: Client Elasticsearch

    Returns:
        dict avec clés : total, avg_rating, min_rating, max_rating,
                         best_film, worst_film
    """
    body = {
        "size": 0,
        "aggs": {
            "rating_stats": {
                "stats": {"field": "rating"}
            },
            # Top 1 par note décroissante
            "best_film": {
                "top_hits": {
                    "size": 1,
                    "_source": ["title", "year", "rating"],
                    "sort": [{"rating": {"order": "desc"}}],
                }
            },
            # Top 1 par note croissante
            "worst_film": {
                "top_hits": {
                    "size": 1,
                    "_source": ["title", "year", "rating"],
                    "sort": [{"rating": {"order": "asc"}}],
                }
            },
        },
    }

    try:
        resp = es.search(index=ES_INDEX, body=body)
        aggs = resp["aggregations"]
        stats = aggs["rating_stats"]

        best_hits = aggs["best_film"]["hits"]["hits"]
        worst_hits = aggs["worst_film"]["hits"]["hits"]

        return {
            "total": int(stats["count"]),
            "avg_rating": round(stats["avg"], 2) if stats["avg"] else None,
            "min_rating": stats["min"],
            "max_rating": stats["max"],
            "best_film": best_hits[0]["_source"] if best_hits else None,
            "worst_film": worst_hits[0]["_source"] if worst_hits else None,
        }

    except (ApiError, TransportError) as exc:
        print(f"{Fore.RED}Erreur stats globales : {exc}{Style.RESET_ALL}")
        return {}


def top_genres(es: Elasticsearch, size: int = 10) -> list[dict]:
    """
    Retourne les genres les plus fréquents (terms aggregation).

    Args:
        es:   Client Elasticsearch
        size: Nombre de genres à retourner

    Returns:
        list[dict] avec clés : genre, count
    """
    body = {
        "size": 0,
        "aggs": {
            "genres": {
                "terms": {"field": "genres", "size": size}
            }
        },
    }

    try:
        resp = es.search(index=ES_INDEX, body=body)
        return [
            {"genre": b["key"], "count": b["doc_count"]}
            for b in resp["aggregations"]["genres"]["buckets"]
        ]
    except (ApiError, TransportError) as exc:
        print(f"{Fore.RED}Erreur top genres : {exc}{Style.RESET_ALL}")
        return []


def top_directors(es: Elasticsearch, size: int = 10) -> list[dict]:
    """
    Retourne les réalisateurs les plus prolifiques (par nombre de films).

    Args:
        es:   Client Elasticsearch
        size: Nombre de réalisateurs à retourner

    Returns:
        list[dict] avec clés : director, count
    """
    body = {
        "size": 0,
        "aggs": {
            "directors": {
                # .keyword pour éviter l'analyse des tokens
                "terms": {"field": "directors.keyword", "size": size}
            }
        },
    }

    try:
        resp = es.search(index=ES_INDEX, body=body)
        return [
            {"director": b["key"], "count": b["doc_count"]}
            for b in resp["aggregations"]["directors"]["buckets"]
        ]
    except (ApiError, TransportError) as exc:
        print(f"{Fore.RED}Erreur top réalisateurs : {exc}{Style.RESET_ALL}")
        return []


def top_actors(es: Elasticsearch, size: int = 10) -> list[dict]:
    """
    Retourne les acteurs les plus prolifiques (par nombre de films).

    Args:
        es:   Client Elasticsearch
        size: Nombre d'acteurs à retourner

    Returns:
        list[dict] avec clés : actor, count
    """
    body = {
        "size": 0,
        "aggs": {
            "actors": {
                "terms": {"field": "actors.keyword", "size": size}
            }
        },
    }

    try:
        resp = es.search(index=ES_INDEX, body=body)
        return [
            {"actor": b["key"], "count": b["doc_count"]}
            for b in resp["aggregations"]["actors"]["buckets"]
        ]
    except (ApiError, TransportError) as exc:
        print(f"{Fore.RED}Erreur top acteurs : {exc}{Style.RESET_ALL}")
        return []


def films_by_decade(es: Elasticsearch) -> list[dict]:
    """
    Distribution des films par décennie (histogram aggregation, interval=10).

    Args:
        es: Client Elasticsearch

    Returns:
        list[dict] avec clés : decade (ex: "2010s"), count
    """
    body = {
        "size": 0,
        "aggs": {
            "by_decade": {
                "histogram": {
                    "field": "year",
                    "interval": 10,
                    "min_doc_count": 1,  # ignorer les décennies vides
                }
            }
        },
    }

    try:
        resp = es.search(index=ES_INDEX, body=body)
        return [
            {"decade": f"{int(b['key'])}s", "count": b["doc_count"]}
            for b in resp["aggregations"]["by_decade"]["buckets"]
        ]
    except (ApiError, TransportError) as exc:
        print(f"{Fore.RED}Erreur films par décennie : {exc}{Style.RESET_ALL}")
        return []


def best_rated_directors(
    es: Elasticsearch,
    min_films: int = 3,
    size: int = 10,
) -> list[dict]:
    """
    Meilleurs réalisateurs par note moyenne (filtrés par nombre minimum de films).

    Utilise terms + avg sub-aggregation + bucket_selector pour éliminer
    les réalisateurs sous le seuil min_films.

    Args:
        es:        Client Elasticsearch
        min_films: Nombre minimum de films pour être inclus
        size:      Nombre de réalisateurs à retourner

    Returns:
        list[dict] avec clés : director, avg_rating, film_count
    """
    body = {
        "size": 0,
        "aggs": {
            "directors": {
                # On récupère plus de buckets pour que le filtre ait assez de candidats
                "terms": {"field": "directors.keyword", "size": 200},
                "aggs": {
                    "avg_rating": {
                        "avg": {"field": "rating"}
                    },
                    # Filtre les buckets avec moins de min_films films
                    "min_films_filter": {
                        "bucket_selector": {
                            "buckets_path": {"count": "_count"},
                            "script": f"params.count >= {min_films}",
                        }
                    },
                },
            }
        },
    }

    try:
        resp = es.search(index=ES_INDEX, body=body)
        buckets = resp["aggregations"]["directors"]["buckets"]

        # Tri par note moyenne décroissante côté Python
        buckets.sort(
            key=lambda b: b["avg_rating"]["value"] or 0,
            reverse=True,
        )

        return [
            {
                "director": b["key"],
                "avg_rating": round(b["avg_rating"]["value"], 2)
                if b["avg_rating"]["value"] else 0.0,
                "film_count": b["doc_count"],
            }
            for b in buckets[:size]
        ]

    except (ApiError, TransportError) as exc:
        print(f"{Fore.RED}Erreur meilleurs réalisateurs : {exc}{Style.RESET_ALL}")
        return []


def rating_by_genre(es: Elasticsearch, size: int = 20) -> list[dict]:
    """
    Note moyenne par genre, triée par note décroissante.

    Args:
        es:   Client Elasticsearch
        size: Nombre de genres à retourner

    Returns:
        list[dict] avec clés : genre, avg_rating, count
    """
    body = {
        "size": 0,
        "aggs": {
            "genres": {
                "terms": {
                    "field": "genres",
                    "size": size,
                    # Tri ES par note moyenne décroissante
                    "order": {"avg_rating": "desc"},
                },
                "aggs": {
                    "avg_rating": {
                        "avg": {"field": "rating"}
                    }
                },
            }
        },
    }

    try:
        resp = es.search(index=ES_INDEX, body=body)
        return [
            {
                "genre": b["key"],
                "avg_rating": round(b["avg_rating"]["value"], 2)
                if b["avg_rating"]["value"] else 0.0,
                "count": b["doc_count"],
            }
            for b in resp["aggregations"]["genres"]["buckets"]
        ]
    except (ApiError, TransportError) as exc:
        print(f"{Fore.RED}Erreur notes par genre : {exc}{Style.RESET_ALL}")
        return []
