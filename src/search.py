"""
search.py — Fonctions de recherche pour CinéSearch.

Expose cinq modes de recherche distincts sur l'index Elasticsearch.
"""

from __future__ import annotations

from typing import Optional

from colorama import Fore, Style
from elasticsearch import Elasticsearch
from elasticsearch.exceptions import ApiError, TransportError

from config import ES_INDEX


def search_by_title(
    es: Elasticsearch,
    query: str,
    size: int = 10,
) -> list[dict]:
    """
    Recherche de films par titre (match query, opérateur AND).

    Args:
        es:    Client Elasticsearch
        query: Titre ou fragment de titre à rechercher
        size:  Nombre maximum de résultats

    Returns:
        list[dict]: Liste de hits Elasticsearch
    """
    body = {
        "size": size,
        "query": {
            "match": {
                "title": {
                    "query": query,
                    "operator": "and",
                }
            }
        },
        "sort": ["_score", {"rating": {"order": "desc"}}],
    }

    try:
        resp = es.search(index=ES_INDEX, body=body)
        return resp["hits"]["hits"]
    except (ApiError, TransportError) as exc:
        print(f"{Fore.RED}Erreur de recherche : {exc}{Style.RESET_ALL}")
        return []


def search_advanced(
    es: Elasticsearch,
    title: str = "",
    director: str = "",
    actor: str = "",
    genre: str = "",
    year_min: Optional[int] = None,
    year_max: Optional[int] = None,
    rating_min: Optional[float] = None,
    size: int = 10,
) -> list[dict]:
    """
    Recherche avancée multi-critères (bool query).

    Tous les paramètres sont optionnels. Les critères vides sont ignorés.

    Args:
        es:         Client Elasticsearch
        title:      Filtre sur le titre
        director:   Filtre sur le réalisateur
        actor:      Filtre sur un acteur
        genre:      Filtre exact sur un genre
        year_min:   Année de sortie minimale
        year_max:   Année de sortie maximale
        rating_min: Note IMDb minimale
        size:       Nombre maximum de résultats

    Returns:
        list[dict]: Liste de hits Elasticsearch, triés par note décroissante
    """
    must_clauses = []
    filter_clauses = []

    if title:
        must_clauses.append(
            {"match": {"title": {"query": title, "operator": "and"}}}
        )
    if director:
        must_clauses.append({"match": {"directors": director}})
    if actor:
        must_clauses.append({"match": {"actors": actor}})
    if genre:
        filter_clauses.append({"term": {"genres": genre}})

    # Plage d'années
    year_range: dict = {}
    if year_min is not None:
        year_range["gte"] = year_min
    if year_max is not None:
        year_range["lte"] = year_max
    if year_range:
        filter_clauses.append({"range": {"year": year_range}})

    # Note minimale
    if rating_min is not None:
        filter_clauses.append({"range": {"rating": {"gte": rating_min}}})

    # Construction du bool query
    bool_query: dict = {
        "must": must_clauses if must_clauses else [{"match_all": {}}],
    }
    if filter_clauses:
        bool_query["filter"] = filter_clauses

    body = {
        "size": size,
        "query": {"bool": bool_query},
        "sort": [{"rating": {"order": "desc"}}, "_score"],
    }

    try:
        resp = es.search(index=ES_INDEX, body=body)
        return resp["hits"]["hits"]
    except (ApiError, TransportError) as exc:
        print(f"{Fore.RED}Erreur de recherche avancée : {exc}{Style.RESET_ALL}")
        return []


def search_plot(
    es: Elasticsearch,
    keywords: str,
    size: int = 10,
) -> list[dict]:
    """
    Recherche full-text dans les synopsis avec mise en évidence des termes.

    Utilise l'analyseur 'english' (stemming) défini dans le mapping.

    Args:
        es:       Client Elasticsearch
        keywords: Mots-clés à rechercher dans les synopsis
        size:     Nombre maximum de résultats

    Returns:
        list[dict]: Hits avec clé 'highlight' contenant les fragments colorés
    """
    body = {
        "size": size,
        "query": {
            "match": {
                "plot": {
                    "query": keywords,
                    "operator": "or",
                }
            }
        },
        "highlight": {
            "fields": {
                "plot": {
                    "fragment_size": 160,
                    "number_of_fragments": 1,
                    # Balises ANSI pour colorer les termes trouvés en jaune
                    "pre_tags": ["\033[1;33m"],
                    "post_tags": ["\033[0m"],
                }
            }
        },
    }

    try:
        resp = es.search(index=ES_INDEX, body=body)
        return resp["hits"]["hits"]
    except (ApiError, TransportError) as exc:
        print(f"{Fore.RED}Erreur recherche synopsis : {exc}{Style.RESET_ALL}")
        return []


def search_fuzzy(
    es: Elasticsearch,
    query: str,
    fuzziness: int = 2,
    size: int = 10,
) -> list[dict]:
    """
    Recherche floue sur le titre — tolère les fautes de frappe.

    Args:
        es:         Client Elasticsearch
        query:      Titre (peut contenir des fautes)
        fuzziness:  Distance d'édition tolérée (0, 1 ou 2)
        size:       Nombre maximum de résultats

    Returns:
        list[dict]: Liste de hits Elasticsearch
    """
    body = {
        "size": size,
        "query": {
            "fuzzy": {
                "title": {
                    "value": query,
                    "fuzziness": fuzziness,
                    "prefix_length": 1,    # premier caractère doit être exact
                    "max_expansions": 50,
                }
            }
        },
    }

    try:
        resp = es.search(index=ES_INDEX, body=body)
        return resp["hits"]["hits"]
    except (ApiError, TransportError) as exc:
        print(f"{Fore.RED}Erreur recherche floue : {exc}{Style.RESET_ALL}")
        return []


def suggest_titles(
    es: Elasticsearch,
    prefix: str,
    size: int = 8,
) -> list[str]:
    """
    Auto-complétion : retourne les titres commençant par le préfixe donné.

    Utilise match_phrase_prefix pour une correspondance de type "starts-with".

    Args:
        es:     Client Elasticsearch
        prefix: Début du titre à compléter
        size:   Nombre maximum de suggestions

    Returns:
        list[str]: Titres correspondant au préfixe
    """
    body = {
        "size": size,
        "_source": ["title"],
        "query": {
            "match_phrase_prefix": {
                "title": {
                    "query": prefix,
                    "max_expansions": 20,
                }
            }
        },
    }

    try:
        resp = es.search(index=ES_INDEX, body=body)
        return [hit["_source"]["title"] for hit in resp["hits"]["hits"]]
    except (ApiError, TransportError) as exc:
        print(f"{Fore.RED}Erreur auto-complétion : {exc}{Style.RESET_ALL}")
        return []
