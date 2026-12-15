"""Règles de dates (pipeline.dates) : les lignes piégeuses du fichier d'essai, puis quatre cas hors du fichier."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from pipeline.dates import DateLue, lire_date, motif_exclusion_dates
from pipeline.lecture import lire_fichier

FIXTURES = Path(__file__).resolve().parent / "fixtures"
with open(FIXTURES / "attendus.csv", encoding="utf-8", newline="") as _f:
    ATTENDUS = {int(a["ligne"]): a for a in csv.DictReader(_f)}
ENREGISTREMENTS = {e.ligne: e for e in lire_fichier(FIXTURES / "deces_synthetique.txt")}


def _iso(lue: DateLue) -> str:
    return lue.valeur.isoformat() if lue.valeur else ""


@pytest.mark.parametrize(
    "ligne",
    [
        pytest.param(15, id="l15 19350000 : mois inconnu, 1er janvier"),
        pytest.param(16, id="l16 19420300 : jour inconnu, 1er du mois"),
        pytest.param(21, id="l21 décès 20261100 : même règle côté décès"),
        pytest.param(22, id="l22 née après sa mort : exclue"),
        pytest.param(23, id="l23 00000000 : année inconnue, exclue"),
        pytest.param(24, id="l24 31 février : date impossible, exclue"),
        pytest.param(37, id="l37 136 ans au décès : âge improbable, exclue"),
    ],
)
def test_dates_du_fichier_essai(ligne: int) -> None:
    e, attendu = ENREGISTREMENTS[ligne], ATTENDUS[ligne]
    naissance, deces = lire_date(e.date_naissance), lire_date(e.date_deces)
    assert (_iso(naissance), naissance.qualite) == (attendu["date_naissance"], attendu["qualite_naissance"])
    assert (_iso(deces), deces.qualite) == (attendu["date_deces"], attendu["qualite_deces"])
    assert (motif_exclusion_dates(naissance, deces) or "") == attendu["exclusion"]


@pytest.mark.parametrize(
    "naissance, deces, date_naissance, motif",
    [
        pytest.param("19350015", "20261101", "1935-01-01", None, id="mois 00 : le jour est ignoré"),
        pytest.param("20261105", "20261105", "2026-11-05", None, id="naissance le jour du décès : gardée"),
        pytest.param("20261100", "20261105", "2026-11-01", None, id="on compare les dates imputées, pas les brutes"),
        pytest.param("19400231", "00000000", "", "annee_inconnue", id="un seul motif, le premier : année inconnue avant date invalide"),
        pytest.param("19051126", "20261125", "1905-11-26", None, id="120 ans révolus, la veille des 121 : gardée"),
        pytest.param("19051125", "20261125", "1905-11-25", "age_improbable", id="121 ans le jour du décès : âge improbable"),
    ],
)
def test_regles_de_dates_hors_fichier(naissance: str, deces: str, date_naissance: str, motif: str | None) -> None:
    lue = lire_date(naissance)
    assert _iso(lue) == date_naissance
    assert motif_exclusion_dates(lue, lire_date(deces)) == motif
