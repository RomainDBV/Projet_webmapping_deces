"""Lecture et écriture de fichiers, communes à tout le projet.

- `empreinte` : SHA-256 d'un fichier, pour figer les sources et les référentiels ;
- `lire_table` : un CSV dont l'en-tête doit être exactement celui attendu (tables de
  data/ref, table des pays, oppositions) ;
- `ecrire_json` : un JSON compact, en UTF-8 et fins de ligne LF (fichiers du site).
"""

from __future__ import annotations

import csv
import hashlib
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any


def empreinte(chemin: Path | str) -> str:
    """SHA-256 du fichier, en hexadécimal, lu par blocs d'un Mo."""
    sha = hashlib.sha256()
    with open(chemin, "rb") as fichier:
        for bloc in iter(lambda: fichier.read(1 << 20), b""):
            sha.update(bloc)
    return sha.hexdigest()


def lire_table(
    chemin: Path | str, colonnes: tuple[str, ...], separateur: str = ","
) -> Iterator[tuple[int, dict[str, str]]]:
    """Les lignes d'un CSV en UTF-8 (BOM accepté), avec leur numéro dans le fichier (l'en-tête est la ligne 1).

    Refuse un en-tête différent de `colonnes`, et une ligne qui n'a pas autant de champs.
    """
    with open(chemin, encoding="utf-8-sig", newline="") as fichier:
        lecteur = csv.DictReader(fichier, delimiter=separateur)
        if tuple(lecteur.fieldnames or ()) != colonnes:
            raise ValueError(f"{chemin} : colonnes {lecteur.fieldnames}, attendu {colonnes}")
        for numero, ligne in enumerate(lecteur, start=2):
            if None in ligne or None in ligne.values():  # champ en trop, ou champ manquant
                champs = sum(v is not None for k, v in ligne.items() if k is not None) + len(ligne.get(None, []))
                raise ValueError(f"{chemin}, ligne {numero} : {champs} champs, attendu {len(colonnes)}")
            yield numero, ligne


def ecrire_json(donnees: Any, chemin: Path | str) -> None:
    """JSON compact (sans espaces), caractères non ASCII gardés, fin de ligne LF ; crée le dossier."""
    chemin = Path(chemin)
    texte = json.dumps(donnees, ensure_ascii=False, separators=(",", ":"))
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(texte + "\n", encoding="utf-8", newline="\n")
