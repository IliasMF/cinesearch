"""
indexer.py — Parsing du dataset et indexation bulk pour CinéSearch.

Format attendu du fichier JSON (bulk Elasticsearch) :
  Ligne impaire : {"index": {"_index": "movies", "_id": 1}}
  Ligne paire   : {"fields": {<champs du film>}, "id": "tt...", "type": "add"}
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Generator

from colorama import Fore, Style
from elasticsearch import Elasticsearch, helpers
from elasticsearch.exceptions import ApiError, TransportError
from tqdm import tqdm

from config import ES_INDEX, INDEX_MAPPING

# ── Constantes ────────────────────────────────────────────────────────────────

# Chemin par défaut du dataset (relatif à la racine du projet)
DEFAULT_DATA_PATH = Path(__file__).parent.parent / "data" / "movies_cleaned_v2.json"

# Nombre de documents par appel bulk
BULK_CHUNK_SIZE = 500


# ── Parsers ───────────────────────────────────────────────────────────────────

def _parse_bulk_json(filepath: Path) -> Generator[dict, None, None]:
    """
    Parse un fichier au format bulk Elasticsearch.

    Chaque document est décrit par deux lignes consécutives :
      - Ligne de métadonnée : {"index": {"_id": <n>}}
      - Ligne de document   : {"fields": {...}, "id": "tt...", "type": "add"}

    Args:
        filepath: Chemin vers le fichier bulk JSON

    Yields:
        dict: Document prêt à l'indexation (clés issues de "fields" +
              "imdb_id" extrait du champ "id")
    """
    with open(filepath, "r", encoding="latin-1") as fh:
        lines = fh.readlines()

    i = 0
    while i < len(lines):
        line = lines[i].strip()

        # Ignorer les lignes vides
        if not line:
            i += 1
            continue

        # Tentative de parsing JSON
        try:
            parsed = json.loads(line)
        except json.JSONDecodeError:
            i += 1
            continue

        if not isinstance(parsed, dict):
            i += 1
            continue

        # Ligne de métadonnée
        if "index" in parsed:
            doc_id = parsed["index"].get("_id")
            i += 1

            # Sauter les lignes vides éventuelles avant le document
            while i < len(lines) and not lines[i].strip():
                i += 1

            if i >= len(lines):
                break

            try:
                raw_doc = json.loads(lines[i].strip())
            except json.JSONDecodeError:
                i += 1
                continue

            # Extraire les champs depuis la clé "fields"
            fields: dict = raw_doc.get("fields", raw_doc)

            # Construire le document en copiant les champs
            doc: dict = dict(fields)

            # Conserver l'identifiant IMDb (ex: "tt2229499") comme champ séparé
            imdb_id = raw_doc.get("id")
            if imdb_id:
                doc["imdb_id"] = imdb_id

            # Ajouter le _id numérique pour ES
            if doc_id is not None:
                doc["_id"] = doc_id

            yield doc

        else:
            # Document sans enveloppe de métadonnée — on le yield directement
            yield parsed

        i += 1


def _parse_simple_json(filepath: Path) -> Generator[dict, None, None]:
    """
    Parser de secours pour un fichier JSON contenant un tableau simple de films.

    Args:
        filepath: Chemin vers le fichier JSON

    Yields:
        dict: Un document film
    """
    with open(filepath, "r", encoding="latin-1") as fh:
        data = json.load(fh)

    if isinstance(data, list):
        yield from data
    elif isinstance(data, dict):
        # Format export brut Elasticsearch : {"hits": {"hits": [...]}}
        for hit in data.get("hits", {}).get("hits", []):
            doc = hit.get("_source", hit)
            if "_id" in hit:
                doc = dict(doc)
                doc["_id"] = hit["_id"]
            yield doc


def detect_and_parse(filepath: Path) -> tuple[Generator, int]:
    """
    Détecte le format du fichier et retourne le générateur approprié + compte estimé.

    Args:
        filepath: Chemin vers le fichier dataset

    Returns:
        tuple: (générateur de documents, nombre total estimé de documents)
    """
    # Lire les premiers caractères pour détecter le format
    with open(filepath, "r", encoding="latin-1") as fh:
        start = fh.read(20).lstrip()

    if start.startswith("["):
        # Format tableau JSON simple
        with open(filepath, "r", encoding="latin-1") as fh:
            data = json.load(fh)
        total = len(data) if isinstance(data, list) else 0
        return _parse_simple_json(filepath), total
    else:
        # Format bulk ES : compter les lignes de métadonnées
        with open(filepath, "r", encoding="latin-1") as fh:
            total = sum(1 for ln in fh if '"index"' in ln)
        return _parse_bulk_json(filepath), total


# ── Gestion de l'index ────────────────────────────────────────────────────────

def create_index(es: Elasticsearch, force_recreate: bool = False) -> bool:
    """
    Crée l'index Elasticsearch avec le mapping défini dans config.py.

    Args:
        es:             Client Elasticsearch
        force_recreate: Si True, supprime l'index existant avant recréation

    Returns:
        bool: True si l'index a été créé, False s'il existait déjà
    """
    try:
        exists = es.indices.exists(index=ES_INDEX)

        if exists and force_recreate:
            es.indices.delete(index=ES_INDEX)
            print(f"{Fore.YELLOW}  Index '{ES_INDEX}' supprimé.{Style.RESET_ALL}")
            exists = False

        if not exists:
            es.indices.create(index=ES_INDEX, body=INDEX_MAPPING)
            print(
                f"{Fore.GREEN}  ✓ Index '{ES_INDEX}' créé avec mapping."
                f"{Style.RESET_ALL}"
            )
            return True

        print(
            f"{Fore.CYAN}  Index '{ES_INDEX}' déjà existant "
            f"(utilisez force_recreate=True pour réinitialiser)."
            f"{Style.RESET_ALL}"
        )
        return False

    except (ApiError, TransportError) as exc:
        print(f"{Fore.RED}  ✗ Échec création index : {exc}{Style.RESET_ALL}")
        raise


# ── Générateur d'actions bulk ─────────────────────────────────────────────────

def _generate_bulk_actions(
    docs: Generator[dict, None, None],
    index: str,
) -> Generator[dict, None, None]:
    """
    Convertit les documents en actions compatibles avec helpers.bulk().

    Args:
        docs:  Générateur de documents
        index: Nom de l'index cible

    Yields:
        dict: Action bulk au format attendu par l'API
    """
    for doc in docs:
        action: dict = {
            "_index": index,
            "_source": {k: v for k, v in doc.items() if k != "_id"},
        }
        if "_id" in doc:
            action["_id"] = str(doc["_id"])
        yield action


# ── Pipeline principal ────────────────────────────────────────────────────────

def run_indexing(
    es: Elasticsearch,
    filepath: Path = DEFAULT_DATA_PATH,
    force_recreate: bool = False,
) -> dict:
    """
    Pipeline d'indexation complet : parsing → création index → bulk indexing.

    Args:
        es:             Client Elasticsearch
        filepath:       Chemin vers le fichier dataset
        force_recreate: Supprimer et recréer l'index si True

    Returns:
        dict: Résumé avec clés 'indexed', 'errors', 'duration_secs'

    Raises:
        FileNotFoundError: Si le fichier dataset est introuvable
    """
    # Validation du fichier
    if not filepath.exists():
        raise FileNotFoundError(
            f"Dataset introuvable : {filepath}\n"
            "Placez movies_cleaned_v2.json dans le dossier data/"
        )

    print(f"\n{Fore.CYAN}{'─' * 52}{Style.RESET_ALL}")
    print(f"{Fore.CYAN}  Indexation : {filepath.name}{Style.RESET_ALL}")
    print(f"{Fore.CYAN}{'─' * 52}{Style.RESET_ALL}")

    # Création de l'index
    create_index(es, force_recreate=force_recreate)

    # Parsing du fichier
    print(f"\n{Fore.WHITE}Parsing du dataset...{Style.RESET_ALL}")
    docs, estimated_total = detect_and_parse(filepath)

    # Indexation bulk avec barre de progression
    print(
        f"{Fore.WHITE}Indexation par chunks de {BULK_CHUNK_SIZE} docs...{Style.RESET_ALL}\n"
    )

    start_time = time.time()
    indexed = 0
    errors = 0

    actions = _generate_bulk_actions(docs, ES_INDEX)

    with tqdm(
        total=estimated_total if estimated_total > 0 else None,
        unit=" docs",
        colour="green",
        bar_format="{l_bar}{bar:35}{r_bar}",
    ) as progress:
        try:
            for ok, info in helpers.streaming_bulk(
                es,
                actions,
                chunk_size=BULK_CHUNK_SIZE,
                raise_on_error=False,
            ):
                if ok:
                    indexed += 1
                else:
                    errors += 1
                    err = info.get("index", {}).get("error", {})
                    # Afficher l'erreur sans casser la barre de progression
                    tqdm.write(
                        f"{Fore.RED}  Erreur indexation : {err}{Style.RESET_ALL}"
                    )
                progress.update(1)

        except Exception as exc:
            print(f"\n{Fore.RED}  Erreur fatale : {exc}{Style.RESET_ALL}")
            raise

    duration = round(time.time() - start_time, 2)

    # Forcer le rafraîchissement pour rendre les docs immédiatement cherchables
    es.indices.refresh(index=ES_INDEX)

    # Résumé
    print(f"\n{Fore.GREEN}{'─' * 52}{Style.RESET_ALL}")
    print(f"{Fore.GREEN}  ✓ Indexation terminée !{Style.RESET_ALL}")
    print(f"  Indexés  : {Fore.GREEN}{indexed}{Style.RESET_ALL} documents")
    print(f"  Erreurs  : {Fore.RED if errors else Fore.GREEN}{errors}{Style.RESET_ALL}")
    print(f"  Durée    : {duration}s")
    print(f"{Fore.GREEN}{'─' * 52}{Style.RESET_ALL}")

    return {"indexed": indexed, "errors": errors, "duration_secs": duration}


def verify_indexing(es: Elasticsearch) -> None:
    """
    Vérification post-indexation : count total + échantillon de 3 films.

    Args:
        es: Client Elasticsearch
    """
    try:
        count_resp = es.count(index=ES_INDEX)
        total = count_resp["count"]

        print(f"\n{Fore.CYAN}Vérification post-indexation :{Style.RESET_ALL}")
        print(f"  Documents dans l'index : {Fore.GREEN}{total}{Style.RESET_ALL}")

        sample_resp = es.search(
            index=ES_INDEX,
            body={
                "size": 3,
                "query": {"match_all": {}},
                "_source": ["title", "year", "rating"],
            },
        )

        hits = sample_resp["hits"]["hits"]
        if hits:
            print(f"\n  Échantillon ({len(hits)} films) :")
            for hit in hits:
                src = hit["_source"]
                title = src.get("title", "N/A")
                year = src.get("year", "N/A")
                rating = src.get("rating", "N/A")
                print(f"    • {title} ({year}) — note : {rating}/10")

    except (ApiError, TransportError) as exc:
        print(f"{Fore.RED}  Vérification échouée : {exc}{Style.RESET_ALL}")
