"""Tests de pipeline.dates : sur le fichier d'essai, puis cas limites."""

from __future__ import annotations

import csv
from datetime import date
from pathlib import Path

import pytest

from pipeline.dates import DateLue, lire_date, motif_exclusion_dates
from pipeline.lecture import Enregistrement, lire_fichier

FIXTURES = Path(__file__).resolve().parent / "fixtures"

with open(FIXTURES / "attendus.csv", encoding="utf-8", newline="") as _f:
    ATTENDUS = list(csv.DictReader(_f))
CAS_ESSAI = list(zip(lire_fichier(FIXTURES / "deces_synthetique.txt"), ATTENDUS))


def _iso(lue: DateLue) -> str:
    return lue.valeur.isoformat() if lue.valeur else ""


@pytest.mark.parametrize(
    "enregistrement, attendu", CAS_ESSAI, ids=[f"ligne{a['ligne']:0>2}" for a in ATTENDUS]
)
def test_dates_du_fichier_essai(enregistrement: Enregistrement, attendu: dict[str, str]) -> None:
    naissance = lire_date(enregistrement.date_naissance)
    deces = lire_date(enregistrement.date_deces)
    assert (_iso(naissance), naissance.qualite) == (attendu["date_naissance"], attendu["qualite_naissance"])
    assert (_iso(deces), deces.qualite) == (attendu["date_deces"], attendu["qualite_deces"])
    assert (motif_exclusion_dates(naissance, deces) or "") == attendu["exclusion"]


@pytest.mark.parametrize(
    "brute, attendue",
    [
        ("19400127", DateLue(date(1940, 1, 27), "complete")),
        ("20240229", DateLue(date(2024, 2, 29), "complete")),
        ("19420300", DateLue(date(1942, 3, 1), "jour_impute")),
        ("19350000", DateLue(date(1935, 1, 1), "mois_impute")),
        ("19350015", DateLue(date(1935, 1, 1), "mois_impute")),
        ("00000000", DateLue(None, "annee_inconnue")),
        ("00001231", DateLue(None, "annee_inconnue")),
        ("19400231", DateLue(None, "invalide")),
        ("20230229", DateLue(None, "invalide")),
        ("19401300", DateLue(None, "invalide")),
        ("19401232", DateLue(None, "invalide")),
        ("1940AB01", DateLue(None, "invalide")),
        ("        ", DateLue(None, "invalide")),
        ("1940012", DateLue(None, "invalide")),
        ("١٩٤٠٠١٢٧", DateLue(None, "invalide")),
    ],
)
def test_lire_date(brute: str, attendue: DateLue) -> None:
    assert lire_date(brute) == attendue


def test_naissance_le_jour_du_deces_gardee() -> None:
    jour = lire_date("20261110")
    assert motif_exclusion_dates(jour, jour) is None


def test_naissance_le_lendemain_du_deces_exclue() -> None:
    assert motif_exclusion_dates(lire_date("20261111"), lire_date("20261110")) == "naissance_apres_deces"


def test_comparaison_sur_les_dates_imputees() -> None:
    assert motif_exclusion_dates(lire_date("20261100"), lire_date("20261105")) is None


def test_annee_inconnue_au_deces() -> None:
    assert motif_exclusion_dates(lire_date("19400127"), lire_date("00000000")) == "annee_inconnue"


def test_date_de_deces_invalide() -> None:
    assert motif_exclusion_dates(lire_date("19400127"), lire_date("20260231")) == "date_invalide"


def test_annee_inconnue_passe_avant_date_invalide() -> None:
    assert motif_exclusion_dates(lire_date("19400231"), lire_date("00000000")) == "annee_inconnue"
