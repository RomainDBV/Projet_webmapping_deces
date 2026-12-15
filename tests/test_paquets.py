"""Règles des paquets (pipeline.paquets) sur les 31 personnes retenues du fichier d'essai.

Les personnes sont prises dans attendus.csv, sans les exclusions ni le doublon :
ces tests ne dépendent pas des autres briques.
"""

from __future__ import annotations

import csv
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from pipeline.paquets import index_mois, milieu_de_periode, periode, regrouper, selectionner

FIXTURES = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture(scope="module")
def personnes() -> pd.DataFrame:
    with open(FIXTURES / "attendus.csv", encoding="utf-8", newline="") as f:
        retenues = [a for a in csv.DictReader(f) if a["exclusion"] == "" and a["doublon"] == "non"]
    return pd.DataFrame(
        {
            "zone_naissance": [a["zone_naissance"] for a in retenues],
            "zone_deces": [a["zone_deces"] for a in retenues],
            "mois_naissance": [index_mois(date.fromisoformat(a["date_naissance"])) for a in retenues],
            "mois_deces": [index_mois(date.fromisoformat(a["date_deces"])) for a in retenues],
            "sexe": [int(a["sexe"]) for a in retenues],
        }
    )


@pytest.mark.parametrize(
    "maille, nombre, gros",
    [
        pytest.param((1, 1), 31, [], id="(1, 1) : une personne par paquet"),
        pytest.param(
            (60, 12),
            29,
            [{"zone_naissance": "DEP:69", "zone_deces": "DEP:13", "periode_naissance": 1930 * 12,
              "periode_deces": 2026 * 12, "sexe": 2, "poids": 3}],
            id="(60, 12) : l27 à l29, Lyon → Marseille nées en 1931, 1932 et 1934, font un paquet de poids 3",
        ),
    ],
)
def test_paquets_du_fichier_essai(personnes: pd.DataFrame, maille: tuple[int, int], nombre: int, gros: list) -> None:
    assert len(personnes) == 31
    paquets = regrouper(personnes, *maille)
    assert len(paquets) == nombre
    assert paquets[paquets["poids"] > 1].to_dict("records") == gros
    # triés et reproductibles : l'ordre des personnes ne change rien
    pd.testing.assert_frame_equal(regrouper(personnes.sample(frac=1, random_state=7).reset_index(drop=True), *maille), paquets)


@pytest.mark.parametrize("maille", [(1, 1), (60, 12)], ids=["1x1", "60x12"])
def test_somme_des_poids(personnes: pd.DataFrame, maille: tuple[int, int]) -> None:
    """Invariant : vue d'ensemble et chaque zone, dans les deux modes, somme des poids = personnes."""
    paquets = regrouper(personnes, *maille)
    assert selectionner(paquets, "ensemble")["poids"].sum() == len(personnes)
    for mode, colonne in [("nes_ici", "zone_naissance"), ("morts_ici", "zone_deces")]:
        for zone, effectif in personnes[colonne].value_counts().items():
            assert selectionner(paquets, mode, zone)["poids"].sum() == effectif


def test_periode_et_milieu() -> None:
    assert index_mois(date(1931, 3, 15)) == 1931 * 12 + 2  # année × 12 + mois − 1
    assert periode(23174, 60) == 23160  # index // pas × pas
    assert milieu_de_periode(1930 * 12, 60) == 1932 * 12 + 6  # 5 ans à partir de janvier 1930 : mi-1932
    assert milieu_de_periode(23174, 1) == 23174.5
