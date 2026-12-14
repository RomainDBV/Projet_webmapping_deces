"""Tests de pipeline.paquets sur les 25 personnes retenues du fichier d'essai.

Les personnes sont prises dans attendus.csv (dates imputées, zones), sans les
exclusions ni le doublon : ces tests ne dépendent pas des autres briques.
"""

from __future__ import annotations

import csv
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from pipeline.paquets import index_mois, milieu_de_periode, periode, regrouper, selectionner

FIXTURES = Path(__file__).resolve().parent / "fixtures"
MAILLES = [(1, 1), (12, 12), (60, 12), (60, 60), (1200, 1200)]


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


def test_25_personnes_retenues(personnes: pd.DataFrame) -> None:
    assert len(personnes) == 25


def test_index_mois() -> None:
    assert index_mois(date(1931, 3, 15)) == 1931 * 12 + 2
    assert index_mois(date(2026, 1, 1)) == 2026 * 12
    assert index_mois(date(2026, 12, 31)) == 2026 * 12 + 11


def test_periode() -> None:
    assert periode(23174, 1) == 23174
    assert periode(23174, 60) == 23160
    assert periode(24322, 12) == 24312


def test_milieu_de_periode() -> None:
    # 5 ans de naissance à partir de janvier 1930 : départ vers la mi-1932.
    assert milieu_de_periode(1930 * 12, 60) == 1932 * 12 + 6
    assert milieu_de_periode(23174, 1) == 23174.5


def test_maille_mois_mois(personnes: pd.DataFrame) -> None:
    paquets = regrouper(personnes, 1, 1)
    assert len(paquets) == 25
    assert set(paquets["poids"]) == {1}


def test_maille_5_ans_an(personnes: pd.DataFrame) -> None:
    paquets = regrouper(personnes, 60, 12)
    assert len(paquets) == 23
    gros = paquets[paquets["poids"] > 1]
    assert gros.to_dict("records") == [
        {
            "zone_naissance": "DEP:69",
            "zone_deces": "DEP:13",
            "periode_naissance": 1930 * 12,
            "periode_deces": 2026 * 12,
            "sexe": 2,
            "poids": 3,
        }
    ]


def test_colonnes_des_paquets(personnes: pd.DataFrame) -> None:
    assert list(regrouper(personnes, 1, 1).columns) == [
        "zone_naissance",
        "zone_deces",
        "periode_naissance",
        "periode_deces",
        "sexe",
        "poids",
    ]


@pytest.mark.parametrize("maille", MAILLES, ids=[f"{n}x{d}" for n, d in MAILLES])
def test_somme_des_poids_vue_d_ensemble(personnes: pd.DataFrame, maille: tuple[int, int]) -> None:
    paquets = regrouper(personnes, *maille)
    assert selectionner(paquets, "ensemble")["poids"].sum() == len(personnes)


@pytest.mark.parametrize("maille", MAILLES, ids=[f"{n}x{d}" for n, d in MAILLES])
@pytest.mark.parametrize("mode, colonne", [("nes_ici", "zone_naissance"), ("morts_ici", "zone_deces")])
def test_somme_des_poids_par_zone(personnes: pd.DataFrame, maille: tuple[int, int], mode: str, colonne: str) -> None:
    paquets = regrouper(personnes, *maille)
    for zone, effectif in personnes[colonne].value_counts().items():
        assert selectionner(paquets, mode, zone)["poids"].sum() == effectif


def test_selection_d_une_zone_absente(personnes: pd.DataFrame) -> None:
    assert selectionner(regrouper(personnes, 1, 1), "nes_ici", "DEP:48").empty


def test_paquets_tries_et_reproductibles(personnes: pd.DataFrame) -> None:
    melangees = personnes.sample(frac=1, random_state=7).reset_index(drop=True)
    pd.testing.assert_frame_equal(regrouper(melangees, 60, 12), regrouper(personnes, 60, 12))


def test_aucune_personne(personnes: pd.DataFrame) -> None:
    paquets = regrouper(personnes.iloc[0:0], 1, 1)
    assert paquets.empty
    assert "poids" in paquets.columns


@pytest.mark.parametrize("maille", [(0, 1), (1, 0), (-12, 12)])
def test_pas_invalide(personnes: pd.DataFrame, maille: tuple[int, int]) -> None:
    with pytest.raises(ValueError, match="pas"):
        regrouper(personnes, *maille)


def test_colonne_manquante(personnes: pd.DataFrame) -> None:
    with pytest.raises(ValueError, match="sexe"):
        regrouper(personnes.drop(columns="sexe"), 1, 1)


def test_mode_inconnu(personnes: pd.DataFrame) -> None:
    with pytest.raises(ValueError, match="mode"):
        selectionner(regrouper(personnes, 1, 1), "restes_sur_place", "DEP:69")


def test_zone_obligatoire_hors_vue_d_ensemble(personnes: pd.DataFrame) -> None:
    with pytest.raises(ValueError, match="zone"):
        selectionner(regrouper(personnes, 1, 1), "nes_ici")
