"""Règles des paquets (pipeline.paquets) sur les 31 personnes retenues du fichier d'essai.

Les personnes sont prises dans attendus.csv, sans les exclusions ni le doublon (fixture
personnes_retenues de conftest.py) : ces tests ne dépendent pas des autres briques.
"""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from pipeline.paquets import index_mois, periode, regrouper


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
def test_paquets_du_fichier_essai(
    personnes_retenues: pd.DataFrame, maille: tuple[int, int], nombre: int, gros: list
) -> None:
    personnes = personnes_retenues
    assert len(personnes) == 31
    paquets = regrouper(personnes, *maille)
    assert len(paquets) == nombre
    assert paquets[paquets["poids"] > 1].to_dict("records") == gros
    # triés et reproductibles : l'ordre des personnes ne change rien
    pd.testing.assert_frame_equal(regrouper(personnes.sample(frac=1, random_state=7).reset_index(drop=True), *maille), paquets)


@pytest.mark.parametrize("maille", [(1, 1), (60, 12)], ids=["1x1", "60x12"])
def test_somme_des_poids(personnes_retenues: pd.DataFrame, maille: tuple[int, int]) -> None:
    """Invariant : au total, et par zone de naissance comme par zone de décès, somme des poids = personnes."""
    paquets = regrouper(personnes_retenues, *maille)
    assert paquets["poids"].sum() == len(personnes_retenues)
    for colonne in ("zone_naissance", "zone_deces"):
        for zone, effectif in personnes_retenues[colonne].value_counts().items():
            assert paquets.loc[paquets[colonne] == zone, "poids"].sum() == effectif


def test_index_et_periode() -> None:
    assert index_mois(date(1931, 3, 15)) == 1931 * 12 + 2  # année × 12 + mois − 1
    assert periode(23174, 60) == 23160  # index // pas × pas
