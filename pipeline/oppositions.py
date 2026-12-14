"""Oppositions à la rediffusion : décès à exclure.

Un décès est identifié par (date de décès, code du lieu de décès, numéro d'acte),
espaces autour retirés ; le numéro d'acte perd aussi ses zéros de tête. La même
normalisation s'applique des deux côtés de la jointure.

Deux formats :
- interne (comme tests/fixtures/oppositions_synthetique.csv) : UTF-8, virgules,
  colonnes date_deces, code_lieu_deces, numero_acte ;
- INSEE (fichier-opposition-deces-AAMMJJ.csv sur data.gouv.fr) : UTF-8 avec BOM,
  points-virgules, colonnes en clair.
"""

from __future__ import annotations

import csv
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from pipeline.lecture import Enregistrement

MOTIF = "opposition"
COLONNES = ("date_deces", "code_lieu_deces", "numero_acte")
COLONNES_INSEE = ("Date de décès", "Code du lieu de décès", "Numéro d'acte de décès")

URL_JEU = "https://www.data.gouv.fr/api/1/datasets/fichier-des-personnes-decedees/"
NOM_FICHIER_INSEE = "fichier-opposition-deces"

Cle = tuple[str, str, str]


def cle_opposition(date_deces: str, code_lieu_deces: str, numero_acte: str) -> Cle:
    return (date_deces.strip(), code_lieu_deces.strip(), numero_acte.strip().lstrip("0"))


def ressource_oppositions(jeu: Mapping[str, Any]) -> Mapping[str, Any]:
    """Dans la description du jeu data.gouv.fr, la version la plus récente du fichier des oppositions."""
    candidates = [r for r in jeu.get("resources", []) if NOM_FICHIER_INSEE in r.get("url", "")]
    if not candidates:
        raise ValueError(f"aucun fichier des oppositions ({NOM_FICHIER_INSEE}) dans le jeu data.gouv.fr")
    return max(candidates, key=lambda r: r.get("last_modified", ""))


def _lire_csv(chemin: Path | str, separateur: str, colonnes: tuple[str, ...]) -> frozenset[Cle]:
    cles: set[Cle] = set()
    with open(chemin, encoding="utf-8-sig", newline="") as fichier:
        lecteur = csv.reader(fichier, delimiter=separateur)
        entete = tuple(next(lecteur, ()))
        if entete != colonnes:
            raise ValueError(f"{chemin} : colonnes {entete}, attendu {colonnes}")
        for numero, ligne in enumerate(lecteur, start=2):
            if len(ligne) != len(colonnes):
                raise ValueError(f"{chemin}, ligne {numero} : {len(ligne)} champs, attendu {len(colonnes)}")
            cles.add(cle_opposition(*ligne))
    return frozenset(cles)


def lire_oppositions(chemin: Path | str) -> frozenset[Cle]:
    """Lit le format interne."""
    return _lire_csv(chemin, ",", COLONNES)


def lire_oppositions_insee(chemin: Path | str) -> frozenset[Cle]:
    """Lit le fichier publié par l'INSEE sur data.gouv.fr."""
    return _lire_csv(chemin, ";", COLONNES_INSEE)


def ecrire_oppositions(cles: Iterable[Cle], chemin: Path | str) -> None:
    """Écrit au format interne, trié, fins de ligne LF."""
    with open(chemin, "w", encoding="utf-8", newline="") as fichier:
        ecrivain = csv.writer(fichier, lineterminator="\n")
        ecrivain.writerow(COLONNES)
        ecrivain.writerows(sorted(cles))


def motif_opposition(enregistrement: Enregistrement, oppositions: frozenset[Cle]) -> str | None:
    cle = cle_opposition(enregistrement.date_deces, enregistrement.code_lieu_deces, enregistrement.numero_acte)
    return MOTIF if cle in oppositions else None
