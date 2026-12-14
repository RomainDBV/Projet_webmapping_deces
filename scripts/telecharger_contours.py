"""Télécharge les sources des contours dans data/raw/contours/ et vérifie leur empreinte.

- départements et collectivités : Contours administratifs d'Etalab, 1 000 m (ODbL) ;
- pays : Natural Earth, admin 0 countries au 1:50m, version 5.1.2 (domaine public) ;
- capitales : Natural Earth, populated places au 1:50m, version 5.1.2 (domaine public).

Un fichier déjà présent et conforme n'est pas retéléchargé. Une empreinte inattendue
arrête le script sans rien écrire : la source a changé, il faut la vérifier puis mettre
à jour l'empreinte dans pipeline/contours.py.

    python scripts/telecharger_contours.py [--destination DOSSIER]
"""

from __future__ import annotations

import argparse
import shutil
import urllib.request
from pathlib import Path

from pipeline.contours import SOURCES, Source, empreinte, verifier_source

RACINE = Path(__file__).resolve().parent.parent
DESTINATION = RACINE / "data" / "raw" / "contours"
DELAI_SECONDES = 120
ENTETES = {"User-Agent": "webmapping-deces/0.1 (script local)"}


def telecharger(url: str, chemin: Path) -> None:
    requete = urllib.request.Request(url, headers=ENTETES)
    with urllib.request.urlopen(requete, timeout=DELAI_SECONDES) as reponse, open(chemin, "wb") as fichier:
        shutil.copyfileobj(reponse, fichier)


def recuperer(source: Source, dossier: Path) -> Path:
    chemin = dossier / source.fichier
    if chemin.exists() and empreinte(chemin) == source.sha256:
        print(f"Déjà présent et conforme : {chemin}")
        return chemin
    provisoire = chemin.with_name(chemin.name + ".tmp")
    try:
        telecharger(source.url, provisoire)
        verifier_source(provisoire, source)
    except BaseException:
        provisoire.unlink(missing_ok=True)
        raise
    provisoire.replace(chemin)
    print(f"Téléchargé et vérifié : {chemin}")
    return chemin


def main(arguments: list[str] | None = None) -> None:
    analyseur = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    analyseur.add_argument("--destination", type=Path, default=DESTINATION)
    destination: Path = analyseur.parse_args(arguments).destination
    destination.mkdir(parents=True, exist_ok=True)
    for source in SOURCES:
        recuperer(source, destination)


if __name__ == "__main__":
    main()
