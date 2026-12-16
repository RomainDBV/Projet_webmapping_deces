"""Télécharge le fichier des oppositions de l'INSEE et le convertit au format interne.

Cherche dans le jeu data.gouv.fr « Fichier des personnes décédées » la version la
plus récente de fichier-opposition-deces-AAMMJJ.csv, la lit, puis écrit
data/interim/oppositions.csv (date_deces, code_lieu_deces, numero_acte ; numéro
d'acte sans espaces ni zéros de tête). Le fichier téléchargé n'est pas gardé.

    python scripts/telecharger_oppositions.py [--destination CHEMIN]
"""

from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path

from pipeline.oppositions import URL_JEU, ecrire_oppositions, lire_oppositions_insee, ressource_oppositions
from pipeline.telechargement import telecharger

RACINE = Path(__file__).resolve().parent.parent
DESTINATION = RACINE / "data" / "interim" / "oppositions.csv"
DELAI_SECONDES = 60


def main(arguments: list[str] | None = None) -> None:
    analyseur = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    analyseur.add_argument("--destination", type=Path, default=DESTINATION)
    destination: Path = analyseur.parse_args(arguments).destination

    with tempfile.TemporaryDirectory() as dossier:
        chemin_jeu = Path(dossier) / "jeu.json"
        telecharger(URL_JEU, chemin_jeu, DELAI_SECONDES)
        ressource = ressource_oppositions(json.loads(chemin_jeu.read_text(encoding="utf-8")))
        chemin_insee = Path(dossier) / "oppositions_insee.csv"
        telecharger(ressource["url"], chemin_insee, DELAI_SECONDES)
        cles = lire_oppositions_insee(chemin_insee)

    destination.parent.mkdir(parents=True, exist_ok=True)
    provisoire = destination.with_name(destination.name + ".tmp")
    ecrire_oppositions(cles, provisoire)
    provisoire.replace(destination)
    print(f"Source : {ressource.get('title', '')} ({ressource.get('last_modified', '')})")
    print(f"{len(cles)} décès en opposition écrits dans {destination}")


if __name__ == "__main__":
    main()
