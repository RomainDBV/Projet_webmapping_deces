"""Paquets : personnes regroupées par trajet et par période, à une maille donnée.

Clé : zone de naissance, zone de décès, période de naissance, période de décès, sexe.
Les dates sont des index de mois (année × 12 + mois − 1) ; période = index // pas × pas.
Un paquet part au milieu de sa période de naissance et arrive au milieu de sa période de décès.
"""

from __future__ import annotations

from datetime import date

import pandas as pd

COLONNES_PERSONNES = ("zone_naissance", "zone_deces", "mois_naissance", "mois_deces", "sexe")
CLE = ("zone_naissance", "zone_deces", "periode_naissance", "periode_deces", "sexe")
COLONNES_PAQUETS = (*CLE, "poids")

MODES = {"nes_ici": "zone_naissance", "morts_ici": "zone_deces", "ensemble": None}


def index_mois(jour: date) -> int:
    return jour.year * 12 + jour.month - 1


def periode(index: int, pas: int) -> int:
    return index // pas * pas


def milieu_de_periode(debut: int, pas: int) -> float:
    """En index de mois : pas = 60 à partir de janvier 1930 donne juillet 1932."""
    return debut + pas / 2


def _verifier_pas(pas: int) -> None:
    if not isinstance(pas, int) or pas < 1:
        raise ValueError(f"pas invalide : {pas!r}, attendu un entier de mois ≥ 1")


def regrouper(personnes: pd.DataFrame, pas_naissance: int, pas_deces: int) -> pd.DataFrame:
    """Une ligne par paquet, triée par clé, avec son poids (nombre de personnes)."""
    _verifier_pas(pas_naissance)
    _verifier_pas(pas_deces)
    manquantes = [c for c in COLONNES_PERSONNES if c not in personnes.columns]
    if manquantes:
        raise ValueError(f"colonnes manquantes : {', '.join(manquantes)}")
    cles = pd.DataFrame(
        {
            "zone_naissance": personnes["zone_naissance"],
            "zone_deces": personnes["zone_deces"],
            "periode_naissance": personnes["mois_naissance"] // pas_naissance * pas_naissance,
            "periode_deces": personnes["mois_deces"] // pas_deces * pas_deces,
            "sexe": personnes["sexe"],
        }
    )
    paquets = cles.groupby(list(CLE), sort=True, dropna=False).size().rename("poids").reset_index()
    return paquets.astype({"poids": "int64"})


def selectionner(paquets: pd.DataFrame, mode: str, zone: str | None = None) -> pd.DataFrame:
    """« nes_ici » : zone de naissance = zone ; « morts_ici » : zone de décès = zone ; « ensemble » : tout."""
    if mode not in MODES:
        raise ValueError(f"mode inconnu : {mode!r}, attendu {', '.join(MODES)}")
    colonne = MODES[mode]
    if colonne is None:
        return paquets
    if zone is None:
        raise ValueError(f"le mode {mode} demande une zone")
    return paquets[paquets[colonne] == zone]
