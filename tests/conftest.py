"""Ce que les tests partagent : chemins, attendus et enregistrements du fichier d'essai,
référentiel des lieux, personnes retenues, liste d'oppositions vide.

Les constantes s'importent (`from conftest import ESSAI`) ; les données qu'on fabrique
passent par des fixtures.
"""

from __future__ import annotations

import csv
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from pipeline.lecture import Enregistrement, lire_fichier
from pipeline.lieux import Referentiel, charger_referentiel
from pipeline.paquets import index_mois

RACINE = Path(__file__).resolve().parent.parent
FIXTURES = RACINE / "tests" / "fixtures"
REF = RACINE / "data" / "ref"
CONTOURS = RACINE / "data" / "raw" / "contours"
ESSAI = FIXTURES / "deces_synthetique.txt"
OPPOSITIONS = FIXTURES / "oppositions_synthetique.csv"


def _attendus() -> dict[int, dict[str, str]]:
    with open(FIXTURES / "attendus.csv", encoding="utf-8", newline="") as fichier:
        return {int(a["ligne"]): a for a in csv.DictReader(fichier)}


ATTENDUS: dict[int, dict[str, str]] = _attendus()  # numéro de ligne → valeurs attendues, dans l'ordre du fichier
ENREGISTREMENTS: dict[int, Enregistrement] = {e.ligne: e for e in lire_fichier(ESSAI)}


@pytest.fixture(scope="session")
def referentiel() -> Referentiel:
    """Le référentiel des lieux réel : communes.json (lourd, chargé une fois) et cas_speciaux.csv."""
    return charger_referentiel(REF / "communes.json", REF / "cas_speciaux.csv")


@pytest.fixture
def personnes_retenues() -> pd.DataFrame:
    """Les 31 personnes retenues d'attendus.csv (ni exclusion ni doublon), aux colonnes qu'attend
    paquets.regrouper : les tests des paquets et de l'export ne dépendent pas des autres briques."""
    retenues = [a for a in ATTENDUS.values() if a["exclusion"] == "" and a["doublon"] == "non"]
    return pd.DataFrame(
        {
            "zone_naissance": [a["zone_naissance"] for a in retenues],
            "zone_deces": [a["zone_deces"] for a in retenues],
            "mois_naissance": [index_mois(date.fromisoformat(a["date_naissance"])) for a in retenues],
            "mois_deces": [index_mois(date.fromisoformat(a["date_deces"])) for a in retenues],
            "sexe": [int(a["sexe"]) for a in retenues],
        }
    )


@pytest.fixture
def oppositions_vides(tmp_path: Path) -> Path:
    """Une liste d'oppositions au format interne, sans aucune ligne."""
    chemin = tmp_path / "oppositions_vides.csv"
    chemin.write_text("date_deces,code_lieu_deces,numero_acte\n", encoding="utf-8", newline="\n")
    return chemin
