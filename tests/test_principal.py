"""Tests de pipeline.principal sur le fichier d'essai.

Table des personnes (avant oppositions), Parquet, oppositions appliquées à l'export,
et les deux commandes : preparer (brut → Parquet), exporter (Parquet + oppositions → JSON).
Enfin la commande contours, sur les sources réelles si elles sont là.
"""

from __future__ import annotations

import csv
import json
import shutil
from pathlib import Path

import pandas as pd
import pytest

from pipeline.contours import SOURCES
from pipeline.export import relire
from pipeline.lecture import lire_fichier
from pipeline.lieux import Referentiel, charger_referentiel
from pipeline.oppositions import cle_opposition, lire_oppositions
from pipeline.paquets import regrouper
from pipeline.principal import (
    COLONNES_TABLE,
    appliquer_oppositions,
    comptes,
    construire_table,
    contours,
    ecrire_personnes,
    exporter,
    lire_personnes,
    main,
    personnes_retenues,
    preparer,
)

RACINE = Path(__file__).resolve().parent.parent
FIXTURES = RACINE / "tests" / "fixtures"
REF = RACINE / "data" / "ref"
ESSAI = FIXTURES / "deces_synthetique.txt"
OPPOSITIONS = FIXTURES / "oppositions_synthetique.csv"
COMPTES_SANS_OPPOSITIONS = {"doublon": 1, "annee_inconnue": 1, "date_invalide": 1, "naissance_apres_deces": 1}


@pytest.fixture(scope="module")
def referentiel() -> Referentiel:
    return charger_referentiel(REF / "communes.json", REF / "cas_speciaux.csv")


@pytest.fixture(scope="module")
def attendus() -> list[dict[str, str]]:
    with open(FIXTURES / "attendus.csv", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


@pytest.fixture(scope="module")
def table(referentiel: Referentiel) -> pd.DataFrame:
    return construire_table(lire_fichier(ESSAI), referentiel)


@pytest.fixture(scope="module")
def table_avec_oppositions(table: pd.DataFrame) -> pd.DataFrame:
    return appliquer_oppositions(table, lire_oppositions(OPPOSITIONS))


def _exclusion(valeur: object) -> str:
    return valeur if isinstance(valeur, str) else ""


def _comme_attendus(table: pd.DataFrame) -> list[dict[str, str]]:
    """La table, aux colonnes et au format d'attendus.csv."""
    return [
        {
            "ligne": str(r.ligne),
            "sexe": str(r.sexe),
            "date_naissance": r.date_naissance.isoformat() if r.date_naissance else "",
            "qualite_naissance": r.qualite_naissance,
            "date_deces": r.date_deces.isoformat() if r.date_deces else "",
            "qualite_deces": r.qualite_deces,
            "zone_naissance": r.zone_naissance,
            "regle_naissance": r.regle_naissance,
            "zone_deces": r.zone_deces,
            "exclusion": _exclusion(r.exclusion),
            "doublon": "oui" if r.doublon else "non",
        }
        for r in table.itertuples()
    ]


# --- Table des personnes, avant oppositions ------------------------------------


def test_table_conforme_aux_attendus(table: pd.DataFrame, attendus: list[dict[str, str]]) -> None:
    for obtenue, attendue in zip(_comme_attendus(table), attendus, strict=True):
        assert obtenue == {k: v for k, v in attendue.items() if k != "cas"}


def test_la_table_garde_la_cle_d_opposition(table: pd.DataFrame) -> None:
    ligne_2 = table[table["ligne"] == 2].iloc[0]
    assert (ligne_2.date_deces_brute, ligne_2.code_lieu_deces, ligne_2.numero_acte) == (
        "20261103",
        "75115",
        "000000002",
    )
    assert table.loc[table["ligne"] == 21, "date_deces_brute"].item() == "20261100"


def test_regle_du_lieu_de_deces(table: pd.DataFrame) -> None:
    regles = dict(zip(table["ligne"], table["regle_deces"]))
    assert regles.pop(17) == "pays"
    assert set(regles.values()) == {"code_actuel"}


def test_ni_nom_ni_empreinte(table: pd.DataFrame) -> None:
    assert tuple(table.columns) == COLONNES_TABLE
    assert not {"nom", "empreinte"} & set(table.columns)
    for colonne in table.columns:
        assert not table[colonne].astype(str).str.contains("ESSAI").any()


# --- Oppositions appliquées après coup -----------------------------------------


def test_avec_oppositions_la_ligne_2_est_exclue(
    table_avec_oppositions: pd.DataFrame, attendus: list[dict[str, str]]
) -> None:
    exclusions = dict(zip(table_avec_oppositions["ligne"], table_avec_oppositions["exclusion"]))
    assert exclusions[2] == "opposition"
    for a in attendus:
        if a["ligne"] != "2":
            assert _exclusion(exclusions[int(a["ligne"])]) == a["exclusion"]


def test_appliquer_ne_modifie_pas_la_table(table: pd.DataFrame, table_avec_oppositions: pd.DataFrame) -> None:
    assert table_avec_oppositions is not table
    assert pd.isna(table.loc[table["ligne"] == 2, "exclusion"].item())


def test_sans_oppositions_rien_ne_change(table: pd.DataFrame) -> None:
    pd.testing.assert_frame_equal(appliquer_oppositions(table, frozenset()), table)


def test_l_opposition_passe_avant_les_dates(table: pd.DataFrame) -> None:
    oppositions = frozenset({cle_opposition("20261110", "69266", "000000022")})
    exclusions = dict(zip(table["ligne"], appliquer_oppositions(table, oppositions)["exclusion"]))
    assert exclusions[22] == "opposition"


def test_personnes_retenues(table: pd.DataFrame, table_avec_oppositions: pd.DataFrame) -> None:
    personnes = personnes_retenues(table)
    assert len(personnes) == 25
    assert list(personnes.columns) == ["zone_naissance", "zone_deces", "mois_naissance", "mois_deces", "sexe"]
    assert len(personnes_retenues(table_avec_oppositions)) == 24


def test_comptes(table: pd.DataFrame, table_avec_oppositions: pd.DataFrame) -> None:
    assert comptes(table) == COMPTES_SANS_OPPOSITIONS
    assert comptes(table_avec_oppositions) == {**COMPTES_SANS_OPPOSITIONS, "opposition": 1}


def test_paquets_de_la_chaine(table: pd.DataFrame) -> None:
    personnes = personnes_retenues(table)
    assert len(regrouper(personnes, 1, 1)) == 25
    assert len(regrouper(personnes, 60, 12)) == 23


# --- Parquet ----------------------------------------------------------------------


def test_parquet_relu_identique(table: pd.DataFrame, tmp_path: Path) -> None:
    chemin = tmp_path / "interim" / "personnes.parquet"
    ecrire_personnes(table, chemin)
    pd.testing.assert_frame_equal(lire_personnes(chemin), table)


def test_parquet_colonne_en_trop_refusee(table: pd.DataFrame, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="empreinte"):
        ecrire_personnes(table.assign(empreinte="x"), tmp_path / "personnes.parquet")


# --- Commandes : preparer puis exporter --------------------------------------------


def test_preparer_puis_exporter(tmp_path: Path) -> None:
    personnes = tmp_path / "personnes.parquet"
    sortie = tmp_path / "web" / "paquets.json"
    main(["preparer", "--brut", str(ESSAI), "--personnes", str(personnes)])
    main(
        [
            "exporter",
            "--personnes", str(personnes),
            "--oppositions", str(OPPOSITIONS),
            "--sortie", str(sortie),
            "--maille", "60", "12",
        ]
    )
    export = relire(sortie)
    assert (export.pas_naissance, export.pas_deces) == (60, 12)
    assert len(export.paquets) == 22
    assert export.paquets["poids"].sum() == 24
    assert export.comptes == {**COMPTES_SANS_OPPOSITIONS, "opposition": 1}


def test_nouvelle_liste_d_oppositions_sans_relire_le_brut(tmp_path: Path) -> None:
    brut = tmp_path / "deces.txt"
    shutil.copy(ESSAI, brut)
    personnes = tmp_path / "personnes.parquet"
    preparer(brut, personnes)
    brut.unlink()
    vide = tmp_path / "oppositions_vides.csv"
    vide.write_text("date_deces,code_lieu_deces,numero_acte\n", encoding="utf-8", newline="\n")
    assert exporter(personnes, vide, tmp_path / "a.json", 1, 1).paquets["poids"].sum() == 25
    assert exporter(personnes, OPPOSITIONS, tmp_path / "b.json", 1, 1).paquets["poids"].sum() == 24


def test_exporter_exige_le_fichier_d_oppositions(tmp_path: Path) -> None:
    personnes = tmp_path / "personnes.parquet"
    preparer(ESSAI, personnes)
    sortie = tmp_path / "paquets.json"
    with pytest.raises(FileNotFoundError, match="telecharger_oppositions"):
        exporter(personnes, tmp_path / "absent.csv", sortie, 1, 1)
    assert not sortie.exists()


# --- Contours -----------------------------------------------------------------------

CONTOURS = RACINE / "data" / "raw" / "contours"
SOURCES_CONTOURS = SOURCES


def test_contours_exige_les_sources(tmp_path: Path) -> None:
    sortie = tmp_path / "zones.geojson"
    with pytest.raises(FileNotFoundError, match="telecharger_contours"):
        contours(tmp_path, sortie)
    assert not sortie.exists()


def test_contours_refuse_une_source_modifiee(tmp_path: Path) -> None:
    for source in SOURCES_CONTOURS:
        (tmp_path / source.fichier).write_bytes(b"{}")
    sortie = tmp_path / "zones.geojson"
    with pytest.raises(ValueError, match="empreinte"):
        contours(tmp_path, sortie)
    assert not sortie.exists()


@pytest.mark.skipif(
    not all((CONTOURS / source.fichier).exists() for source in SOURCES_CONTOURS),
    reason="contours absents de data/raw/contours/",
)
def test_commande_contours(tmp_path: Path) -> None:
    sortie = tmp_path / "web" / "zones.geojson"
    main(["contours", "--sources", str(CONTOURS), "--sortie", str(sortie)])
    entites = json.loads(sortie.read_text(encoding="utf-8"))["features"]
    zones = {e["properties"]["zone"] for e in entites} - {None}
    assert {"DEP:75", "DEP:976", "COM:987", "PAYS:99352", "PAYS:99157"} <= zones
