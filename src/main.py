"""
main.py — CLI CinéSearch : point d'entrée et orchestration du menu.

Lance la connexion à Elasticsearch puis propose un menu interactif en boucle.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Callable, Optional

from colorama import Fore, Style, init
from tabulate import tabulate

# Ajouter src/ au path pour les imports relatifs
sys.path.insert(0, str(Path(__file__).parent))

import analytics as ana
import search as srch
from config import ES_INDEX, wait_for_elasticsearch
from indexer import DEFAULT_DATA_PATH, run_indexing, verify_indexing

# Initialisation colorama (nécessaire sur Windows)
init(autoreset=True)


# ── Bannière et menus ─────────────────────────────────────────────────────────

BANNER = (
    f"\n{Fore.CYAN}"
    "╔══════════════════════════════════════════════════╗\n"
    "║        🎬   C I N É S E A R C H   🎬            ║\n"
    "║    Moteur de recherche de films — ES 8.11        ║\n"
    "║              4 999 films indexés                 ║\n"
    f"╚══════════════════════════════════════════════════╝{Style.RESET_ALL}\n"
)

MENU = (
    f"\n{Fore.CYAN}"
    "╔══════════════════════════════════════════════════╗\n"
    "║               MENU PRINCIPAL                     ║\n"
    "╠══════════════════════════════════════════════════╣\n"
    f"║  {Fore.WHITE}[1]{Fore.CYAN}  Indexer / réindexer le dataset             ║\n"
    "╠══════════════════════════════════════════════════╣\n"
    f"║  {Fore.YELLOW}RECHERCHE{Fore.CYAN}                                      ║\n"
    f"║  {Fore.WHITE}[2]{Fore.CYAN}  Rechercher par titre                       ║\n"
    f"║  {Fore.WHITE}[3]{Fore.CYAN}  Recherche avancée (multi-critères)         ║\n"
    f"║  {Fore.WHITE}[4]{Fore.CYAN}  Recherche dans les synopsis                ║\n"
    f"║  {Fore.WHITE}[5]{Fore.CYAN}  Recherche floue (tolérance aux fautes)     ║\n"
    f"║  {Fore.WHITE}[6]{Fore.CYAN}  Auto-complétion de titre                   ║\n"
    "╠══════════════════════════════════════════════════╣\n"
    f"║  {Fore.YELLOW}STATISTIQUES{Fore.CYAN}                                   ║\n"
    f"║  {Fore.WHITE}[7]{Fore.CYAN}  Statistiques globales                      ║\n"
    f"║  {Fore.WHITE}[8]{Fore.CYAN}  Top genres (par fréquence)                 ║\n"
    f"║  {Fore.WHITE}[9]{Fore.CYAN}  Top réalisateurs (par nb de films)         ║\n"
    f"║  {Fore.WHITE}[10]{Fore.CYAN} Top acteurs (par nb de films)              ║\n"
    f"║  {Fore.WHITE}[11]{Fore.CYAN} Films par décennie                         ║\n"
    f"║  {Fore.WHITE}[12]{Fore.CYAN} Meilleurs réalisateurs (par note moy.)     ║\n"
    f"║  {Fore.WHITE}[13]{Fore.CYAN} Note moyenne par genre                     ║\n"
    "╠══════════════════════════════════════════════════╣\n"
    f"║  {Fore.WHITE}[0]{Fore.CYAN}  Quitter                                    ║\n"
    f"╚══════════════════════════════════════════════════╝{Style.RESET_ALL}"
)


# ── Helpers d'affichage ───────────────────────────────────────────────────────

def clear_screen() -> None:
    """Efface l'écran du terminal (Windows et Unix)."""
    os.system("cls" if os.name == "nt" else "clear")


def pause() -> None:
    """Attend que l'utilisateur appuie sur Entrée avant de revenir au menu."""
    input(f"\n{Fore.CYAN}  [ Appuyez sur Entrée pour continuer... ]{Style.RESET_ALL}")


def ask(label: str, default: str = "") -> str:
    """
    Affiche un prompt stylisé et retourne la saisie (ou la valeur par défaut).

    Args:
        label:   Texte du prompt
        default: Valeur retournée si la saisie est vide

    Returns:
        str: Saisie de l'utilisateur ou valeur par défaut
    """
    hint = f" [{default}]" if default else ""
    value = input(
        f"  {Fore.YELLOW}▶ {label}{hint} : {Style.RESET_ALL}"
    ).strip()
    return value if value else default


def ask_int(label: str, default: Optional[int] = None) -> Optional[int]:
    """
    Prompt pour un entier. Retourne None si la saisie est vide et default=None.

    Args:
        label:   Texte du prompt
        default: Valeur par défaut (affichée entre crochets)

    Returns:
        int ou None
    """
    hint = f" [{default}]" if default is not None else " [laisser vide]"
    raw = input(f"  {Fore.YELLOW}▶ {label}{hint} : {Style.RESET_ALL}").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        print(f"  {Fore.RED}Entrée invalide — entier attendu.{Style.RESET_ALL}")
        return default


def ask_float(label: str, default: Optional[float] = None) -> Optional[float]:
    """
    Prompt pour un nombre décimal.

    Args:
        label:   Texte du prompt
        default: Valeur par défaut

    Returns:
        float ou None
    """
    hint = f" [{default}]" if default is not None else " [laisser vide]"
    raw = input(f"  {Fore.YELLOW}▶ {label}{hint} : {Style.RESET_ALL}").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        print(f"  {Fore.RED}Entrée invalide — nombre décimal attendu.{Style.RESET_ALL}")
        return default


def _field_to_str(value: object) -> str:
    """
    Convertit un champ qui peut être str ou list[str] en chaîne affichable.

    Args:
        value: Valeur du champ Elasticsearch

    Returns:
        str: Chaîne lisible
    """
    if value is None:
        return "N/A"
    if isinstance(value, list):
        return ", ".join(str(v) for v in value)
    return str(value)


def format_hits_table(hits: list[dict]) -> str:
    """
    Formate une liste de hits ES en tableau tabulate.

    Args:
        hits: Liste de hits retournés par Elasticsearch

    Returns:
        str: Tableau formaté (rounded_outline) ou message "aucun résultat"
    """
    if not hits:
        return f"{Fore.YELLOW}  Aucun résultat trouvé.{Style.RESET_ALL}"

    rows = []
    for hit in hits:
        src = hit.get("_source", {})
        score = hit.get("_score")
        rows.append([
            src.get("title", "N/A"),
            src.get("year", "N/A"),
            src.get("rating", "N/A"),
            _field_to_str(src.get("directors")),
            _field_to_str(src.get("genres")),
            round(score, 3) if score else "—",
        ])

    headers = ["Titre", "Année", "Note", "Réalisateur(s)", "Genres", "Score"]
    return tabulate(rows, headers=headers, tablefmt="rounded_outline")


# ── Handlers des options du menu ──────────────────────────────────────────────

def action_indexing(es) -> None:
    """Option 1 — Indexer le dataset."""
    print(f"\n{Fore.CYAN}{'─' * 50}{Style.RESET_ALL}")
    print(f"{Fore.CYAN}  INDEXATION DU DATASET{Style.RESET_ALL}")
    print(f"{Fore.CYAN}{'─' * 50}{Style.RESET_ALL}")

    path_str = ask("Chemin du fichier JSON", str(DEFAULT_DATA_PATH))
    filepath = Path(path_str)

    force_raw = ask(
        "Supprimer l'index existant et réindexer ? (oui/non)", "non"
    ).lower()
    force = force_raw in ("oui", "o", "yes", "y")

    try:
        run_indexing(es, filepath, force_recreate=force)
        verify_indexing(es)
    except FileNotFoundError as exc:
        print(f"\n{Fore.RED}  ✗ Fichier introuvable : {exc}{Style.RESET_ALL}")
    except Exception as exc:
        print(f"\n{Fore.RED}  ✗ Erreur d'indexation : {exc}{Style.RESET_ALL}")


def action_search_by_title(es) -> None:
    """Option 2 — Rechercher par titre."""
    print(f"\n{Fore.CYAN}  RECHERCHE PAR TITRE{Style.RESET_ALL}")

    query = ask("Titre à rechercher")
    if not query:
        print(f"  {Fore.RED}Veuillez saisir un titre.{Style.RESET_ALL}")
        return

    size = ask_int("Nb de résultats", default=10) or 10
    hits = srch.search_by_title(es, query, size=size)

    print(f"\n{Fore.GREEN}  {len(hits)} résultat(s) pour « {query} »{Style.RESET_ALL}\n")
    print(format_hits_table(hits))


def action_advanced_search(es) -> None:
    """Option 3 — Recherche avancée multi-critères."""
    print(f"\n{Fore.CYAN}  RECHERCHE AVANCÉE{Style.RESET_ALL}")
    print(f"  {Fore.WHITE}(Laissez vide pour ignorer un critère){Style.RESET_ALL}\n")

    title = ask("Titre")
    director = ask("Réalisateur")
    actor = ask("Acteur")
    genre = ask("Genre (ex: Drama, Comedy, Action...)")
    year_min = ask_int("Année min")
    year_max = ask_int("Année max")
    rating_min = ask_float("Note minimale (0.0 – 10.0)")
    size = ask_int("Nb de résultats", default=10) or 10

    hits = srch.search_advanced(
        es,
        title=title,
        director=director,
        actor=actor,
        genre=genre,
        year_min=year_min,
        year_max=year_max,
        rating_min=rating_min,
        size=size,
    )

    print(f"\n{Fore.GREEN}  {len(hits)} résultat(s){Style.RESET_ALL}\n")
    print(format_hits_table(hits))


def action_search_plot(es) -> None:
    """Option 4 — Recherche dans les synopsis avec mise en évidence."""
    print(f"\n{Fore.CYAN}  RECHERCHE DANS LES SYNOPSIS{Style.RESET_ALL}")

    keywords = ask("Mots-clés à rechercher dans les synopsis")
    if not keywords:
        print(f"  {Fore.RED}Veuillez saisir des mots-clés.{Style.RESET_ALL}")
        return

    size = ask_int("Nb de résultats", default=10) or 10
    hits = srch.search_plot(es, keywords, size=size)

    print(f"\n{Fore.GREEN}  {len(hits)} résultat(s) pour « {keywords} »{Style.RESET_ALL}\n")

    if not hits:
        return

    for hit in hits:
        src = hit["_source"]
        highlights = hit.get("highlight", {}).get("plot", [])
        title = src.get("title", "N/A")
        year = src.get("year", "N/A")
        rating = src.get("rating", "N/A")

        print(
            f"  {Fore.WHITE}● {title}{Style.RESET_ALL} "
            f"({year}) — {Fore.CYAN}{rating}/10{Style.RESET_ALL}"
        )
        if highlights:
            print(f"    ...{highlights[0]}...\n")
        else:
            print()


def action_fuzzy_search(es) -> None:
    """Option 5 — Recherche floue (tolérance aux fautes de frappe)."""
    print(f"\n{Fore.CYAN}  RECHERCHE FLOUE{Style.RESET_ALL}")
    print(f"  {Fore.WHITE}(Utile si vous ne connaissez pas l'orthographe exacte){Style.RESET_ALL}\n")

    query = ask("Titre (fautes tolérées)")
    if not query:
        print(f"  {Fore.RED}Veuillez saisir un titre.{Style.RESET_ALL}")
        return

    fuzziness = ask_int("Niveau de fuzziness 0-2", default=2)
    if fuzziness is None or fuzziness not in (0, 1, 2):
        fuzziness = 2
    size = ask_int("Nb de résultats", default=10) or 10

    hits = srch.search_fuzzy(es, query, fuzziness=fuzziness, size=size)

    print(
        f"\n{Fore.GREEN}  {len(hits)} résultat(s) pour « {query} » "
        f"(fuzziness={fuzziness}){Style.RESET_ALL}\n"
    )
    print(format_hits_table(hits))


def action_suggest_titles(es) -> None:
    """Option 6 — Auto-complétion de titre."""
    print(f"\n{Fore.CYAN}  AUTO-COMPLÉTION{Style.RESET_ALL}")

    prefix = ask("Début du titre")
    if not prefix:
        print(f"  {Fore.RED}Veuillez saisir un préfixe.{Style.RESET_ALL}")
        return

    suggestions = srch.suggest_titles(es, prefix)

    if suggestions:
        print(f"\n{Fore.GREEN}  Suggestions pour « {prefix}... » :{Style.RESET_ALL}")
        for i, title in enumerate(suggestions, 1):
            print(f"  {Fore.WHITE}{i:2}. {title}{Style.RESET_ALL}")
    else:
        print(f"  {Fore.YELLOW}  Aucune suggestion trouvée.{Style.RESET_ALL}")


def action_global_stats(es) -> None:
    """Option 7 — Statistiques globales de la collection."""
    print(f"\n{Fore.CYAN}  STATISTIQUES GLOBALES{Style.RESET_ALL}\n")

    stats = ana.global_stats(es)
    if not stats:
        print(f"  {Fore.RED}Impossible de calculer les statistiques.{Style.RESET_ALL}")
        return

    rows = [
        ["Total de films",  stats.get("total", "N/A")],
        ["Note moyenne",    stats.get("avg_rating", "N/A")],
        ["Note minimale",   stats.get("min_rating", "N/A")],
        ["Note maximale",   stats.get("max_rating", "N/A")],
    ]
    print(tabulate(rows, headers=["Indicateur", "Valeur"], tablefmt="rounded_outline"))

    best = stats.get("best_film")
    worst = stats.get("worst_film")

    if best:
        print(
            f"\n  {Fore.GREEN}★ Meilleur film : "
            f"{best.get('title')} ({best.get('year')}) — "
            f"{best.get('rating')}/10{Style.RESET_ALL}"
        )
    if worst:
        print(
            f"  {Fore.RED}▼ Pire film     : "
            f"{worst.get('title')} ({worst.get('year')}) — "
            f"{worst.get('rating')}/10{Style.RESET_ALL}"
        )


def action_top_genres(es) -> None:
    """Option 8 — Top genres par nombre de films."""
    print(f"\n{Fore.CYAN}  TOP GENRES{Style.RESET_ALL}\n")

    size = ask_int("Nb de genres à afficher", default=10) or 10
    data = ana.top_genres(es, size=size)

    if not data:
        print(f"  {Fore.YELLOW}Aucune donnée.{Style.RESET_ALL}")
        return

    rows = [[i + 1, d["genre"], d["count"]] for i, d in enumerate(data)]
    print(tabulate(rows, headers=["#", "Genre", "Nb films"], tablefmt="rounded_outline"))


def action_top_directors(es) -> None:
    """Option 9 — Top réalisateurs par nombre de films."""
    print(f"\n{Fore.CYAN}  TOP RÉALISATEURS (nb de films){Style.RESET_ALL}\n")

    size = ask_int("Nb de réalisateurs à afficher", default=10) or 10
    data = ana.top_directors(es, size=size)

    if not data:
        print(f"  {Fore.YELLOW}Aucune donnée.{Style.RESET_ALL}")
        return

    rows = [[i + 1, d["director"], d["count"]] for i, d in enumerate(data)]
    print(tabulate(rows, headers=["#", "Réalisateur", "Nb films"], tablefmt="rounded_outline"))


def action_top_actors(es) -> None:
    """Option 10 — Top acteurs par nombre de films."""
    print(f"\n{Fore.CYAN}  TOP ACTEURS (nb de films){Style.RESET_ALL}\n")

    size = ask_int("Nb d'acteurs à afficher", default=10) or 10
    data = ana.top_actors(es, size=size)

    if not data:
        print(f"  {Fore.YELLOW}Aucune donnée.{Style.RESET_ALL}")
        return

    rows = [[i + 1, d["actor"], d["count"]] for i, d in enumerate(data)]
    print(tabulate(rows, headers=["#", "Acteur", "Nb films"], tablefmt="rounded_outline"))


def action_films_by_decade(es) -> None:
    """Option 11 — Distribution des films par décennie (histogramme ASCII)."""
    print(f"\n{Fore.CYAN}  FILMS PAR DÉCENNIE{Style.RESET_ALL}\n")

    data = ana.films_by_decade(es)
    if not data:
        print(f"  {Fore.YELLOW}Aucune donnée.{Style.RESET_ALL}")
        return

    max_count = max(d["count"] for d in data) if data else 1
    rows = []
    for d in data:
        bar_len = int((d["count"] / max_count) * 28)
        bar = f"{Fore.CYAN}{'█' * bar_len}{Style.RESET_ALL}"
        rows.append([d["decade"], d["count"], bar])

    print(tabulate(rows, headers=["Décennie", "Nb films", "Distribution"], tablefmt="rounded_outline"))


def action_best_rated_directors(es) -> None:
    """Option 12 — Meilleurs réalisateurs par note moyenne."""
    print(f"\n{Fore.CYAN}  MEILLEURS RÉALISATEURS (note moyenne){Style.RESET_ALL}\n")

    min_films = ask_int("Nb minimum de films pour figurer", default=3) or 3
    size = ask_int("Nb de réalisateurs à afficher", default=10) or 10

    data = ana.best_rated_directors(es, min_films=min_films, size=size)

    if not data:
        print(f"  {Fore.YELLOW}Aucun réalisateur avec au moins {min_films} films.{Style.RESET_ALL}")
        return

    rows = [
        [i + 1, d["director"], d["avg_rating"], d["film_count"]]
        for i, d in enumerate(data)
    ]
    print(
        tabulate(
            rows,
            headers=["#", "Réalisateur", "Note moy.", "Nb films"],
            tablefmt="rounded_outline",
        )
    )


def action_rating_by_genre(es) -> None:
    """Option 13 — Note moyenne par genre."""
    print(f"\n{Fore.CYAN}  NOTE MOYENNE PAR GENRE{Style.RESET_ALL}\n")

    data = ana.rating_by_genre(es)
    if not data:
        print(f"  {Fore.YELLOW}Aucune donnée.{Style.RESET_ALL}")
        return

    rows = [
        [i + 1, d["genre"], d["avg_rating"], d["count"]]
        for i, d in enumerate(data)
    ]
    print(
        tabulate(
            rows,
            headers=["#", "Genre", "Note moy.", "Nb films"],
            tablefmt="rounded_outline",
        )
    )


# ── Boucle principale ─────────────────────────────────────────────────────────

def main() -> None:
    """Point d'entrée de l'application : connexion ES puis boucle du menu."""
    clear_screen()
    print(BANNER)

    # Connexion à Elasticsearch avec retry automatique
    es = wait_for_elasticsearch()

    # Table de dispatch : numéro → handler
    actions: dict[str, Callable] = {
        "1":  action_indexing,
        "2":  action_search_by_title,
        "3":  action_advanced_search,
        "4":  action_search_plot,
        "5":  action_fuzzy_search,
        "6":  action_suggest_titles,
        "7":  action_global_stats,
        "8":  action_top_genres,
        "9":  action_top_directors,
        "10": action_top_actors,
        "11": action_films_by_decade,
        "12": action_best_rated_directors,
        "13": action_rating_by_genre,
    }

    while True:
        print(MENU)
        choice = input(
            f"\n  {Fore.WHITE}Votre choix (0-13) : {Style.RESET_ALL}"
        ).strip()

        if choice == "0":
            print(f"\n{Fore.CYAN}  À bientôt !{Style.RESET_ALL}\n")
            sys.exit(0)

        handler = actions.get(choice)
        if handler is None:
            print(
                f"  {Fore.RED}Option invalide. "
                f"Choisissez un nombre entre 0 et 13.{Style.RESET_ALL}"
            )
            pause()
            continue

        try:
            handler(es)
        except KeyboardInterrupt:
            print(f"\n  {Fore.YELLOW}Opération annulée (Ctrl+C).{Style.RESET_ALL}")
        except Exception as exc:
            print(f"\n  {Fore.RED}Erreur inattendue : {exc}{Style.RESET_ALL}")

        pause()


if __name__ == "__main__":
    main()
