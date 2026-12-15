"""Chiffres de contrôle de CLAUDE.md sur le vrai fichier de novembre 2026, avant oppositions.

Seul test qui lit le vrai fichier ; sauté s'il est absent de data/raw/.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import pandas as pd
import pytest

from pipeline.contours import SOURCES, charger_entites
from pipeline.export import relire
from pipeline.lecture import lire_fichier
from pipeline.lieux import charger_referentiel
from pipeline.paquets import regrouper, selectionner
from pipeline.pays import iso3_de_zone, lire_pays
from pipeline.principal import comptes, construire_table, ecrire_personnes, exporter, personnes_retenues
from pipeline.robustesse import Contexte, diagnostiquer, lire_zones_ancrees

RACINE = Path(__file__).resolve().parent.parent
FICHIER = RACINE / "data" / "raw" / "deces-2026-m11.txt"
REF = RACINE / "data" / "ref"
CONTOURS = RACINE / "data" / "raw" / "contours"

pytestmark = pytest.mark.skipif(not FICHIER.exists(), reason=f"{FICHIER.name} absent de data/raw/")


@pytest.fixture(scope="module")
def table() -> pd.DataFrame:
    referentiel = charger_referentiel(REF / "communes.json", REF / "cas_speciaux.csv")
    return construire_table(lire_fichier(FICHIER), referentiel)


@pytest.fixture(scope="module")
def personnes(table: pd.DataFrame) -> pd.DataFrame:
    return personnes_retenues(table)


def _effectifs(serie: pd.Series) -> dict[str, int]:
    return {str(k): int(v) for k, v in serie.value_counts().items()}


def _plus_frequentes(serie: pd.Series, nombre: int) -> list[tuple[str, int]]:
    return [(str(k), int(v)) for k, v in serie.value_counts().head(nombre).items()]


def test_55249_lignes_de_198_caracteres() -> None:
    with open(FICHIER, "rb") as f:
        longueurs = Counter(len(ligne.removesuffix(b"\n")) for ligne in f)
    assert longueurs == {198: 55_249}


def test_toutes_les_lignes_lues(table: pd.DataFrame) -> None:
    assert len(table) == 55_249


def test_qualite_des_dates_de_naissance(table: pd.DataFrame) -> None:
    assert _effectifs(table["qualite_naissance"]) == {"complete": 54_967, "mois_impute": 265, "jour_impute": 17}


def test_qualite_des_dates_de_deces(table: pd.DataFrame) -> None:
    assert _effectifs(table["qualite_deces"]) == {"complete": 55_248, "jour_impute": 1}


def test_aucune_exclusion(table: pd.DataFrame) -> None:
    assert table["exclusion"].isna().all()


def test_deux_doublons(table: pd.DataFrame, personnes: pd.DataFrame) -> None:
    assert comptes(table) == {"doublon": 2}
    assert len(personnes) == 55_247


def test_regle_du_lieu_de_naissance(table: pd.DataFrame) -> None:
    assert _effectifs(table["regle_naissance"]) == {
        "code_actuel": 44_043,
        "pays": 6_951,  # 6 952 avant la ligne 99143 → Chypre de cas_speciaux.csv
        "ancien_code": 3_260,
        "cas_special": 983,  # 982 avant la même ligne
        "prefixe": 12,
    }


def test_zones_de_naissance_les_plus_frequentes(table: pd.DataFrame) -> None:
    assert _plus_frequentes(table["zone_naissance"], 4) == [
        ("DEP:75", 2_989),
        ("DEP:59", 2_367),
        ("PAYS:99352", 1_959),
        ("DEP:62", 1_573),
    ]


def test_zones_de_deces_les_plus_frequentes(table: pd.DataFrame) -> None:
    assert _plus_frequentes(table["zone_deces"], 4) == [
        ("DEP:59", 2_002),
        ("DEP:13", 1_687),
        ("DEP:75", 1_459),
        ("DEP:33", 1_291),
    ]


def test_aucune_zone_inconnue(table: pd.DataFrame) -> None:
    assert not (table["zone_naissance"] == "INCONNU").any()
    assert not (table["zone_deces"] == "INCONNU").any()


@pytest.mark.parametrize("maille, attendu", [((1, 1), 51_714), ((60, 12), 24_827)], ids=["1x1", "60x12"])
def test_nombre_de_paquets(personnes: pd.DataFrame, maille: tuple[int, int], attendu: int) -> None:
    paquets = regrouper(personnes, *maille)
    assert len(paquets) == attendu
    assert paquets["poids"].sum() == 55_247


def test_zones_pays_sans_iso3(table: pd.DataFrame) -> None:
    pays = lire_pays(REF / "v_pays_territoire_2026.csv")
    zones = set(table["zone_naissance"]) | set(table["zone_deces"])
    sans_iso3 = sorted(z for z in zones if z.startswith("PAYS:") and iso3_de_zone(z, pays) is None)
    # Kosovo et Corée d'avant 1945 : table de secours ; territoires britanniques des Antilles : ancre manuelle
    assert sans_iso3 == ["PAYS:99157", "PAYS:99237", "PAYS:99425", "PAYS:INCONNU"]


def test_export_du_mois_par_le_parquet_sans_oppositions(table: pd.DataFrame, tmp_path: Path) -> None:
    personnes = tmp_path / "personnes.parquet"
    ecrire_personnes(table, personnes)
    sans_oppositions = tmp_path / "oppositions.csv"
    sans_oppositions.write_text("date_deces,code_lieu_deces,numero_acte\n", encoding="utf-8", newline="\n")
    sortie = tmp_path / "paquets.json"
    export = exporter(personnes, sans_oppositions, sortie, 1, 1)
    assert len(export.paquets) == 51_714
    assert export.paquets["poids"].sum() == 55_247
    assert export.comptes == {"doublon": 2}
    pd.testing.assert_frame_equal(relire(sortie).paquets, export.paquets)


@pytest.mark.parametrize("mode, colonne", [("nes_ici", "zone_naissance"), ("morts_ici", "zone_deces")])
def test_somme_des_poids_par_zone(personnes: pd.DataFrame, mode: str, colonne: str) -> None:
    paquets = regrouper(personnes, 1, 1)
    sommes = paquets.groupby(colonne)["poids"].sum()
    assert sommes.to_dict() == personnes[colonne].value_counts().to_dict()
    for zone in ("DEP:75", "PAYS:99352"):
        assert selectionner(paquets, mode, zone)["poids"].sum() == sommes.get(zone, 0)


def test_robustesse_du_mois(table: pd.DataFrame) -> None:
    """Le diagnostic de robustesse retrouve les chiffres de contrôle sur le fichier du mois."""
    referentiel = charger_referentiel(REF / "communes.json", REF / "cas_speciaux.csv")
    zones = RACINE / "web" / "data" / "zones.geojson"
    ancrees = lire_zones_ancrees(zones) if zones.exists() else None
    lignes = diagnostiquer(FICHIER, Contexte(referentiel, zones_ancrees=ancrees, oppositions=None))
    valeurs = {(ligne.section, ligne.cle): ligne.valeur for ligne in lignes}
    assert valeurs[("lecture", "verdict")] == "acceptee"
    assert (valeurs[("format", "lignes")], valeurs[("format", "lignes_diagnostiquees")]) == (55_249, 55_249)
    anomalies = ("lignes_crlf", "lignes_utf8", "lignes_latin1", "longueur_hors_norme", "sexe_invalide")
    assert sum(valeurs[("format", cle)] for cle in anomalies) == 0  # ASCII, LF, 198 caractères
    regles = {cle: n for (section, cle), n in valeurs.items() if section == "regle_naissance" and n}
    assert regles == _effectifs(table["regle_naissance"])
    assert (valeurs[("comptes", "doublon")], valeurs[("comptes", "retenues")]) == (2, 55_247)
    if ancrees is not None:
        sans_ancre = {cle for (section, cle) in valeurs if section.endswith("_sans_ancre")}
        assert sans_ancre <= {"INCONNU", "NON_RENSEIGNE", "PAYS:INCONNU"}


def test_toutes_les_zones_du_mois_ont_une_ancre(table: pd.DataFrame) -> None:
    sources = [CONTOURS / source.fichier for source in SOURCES]
    if not all(chemin.exists() for chemin in sources):
        pytest.skip("contours absents de data/raw/contours/")
    entites = charger_entites(
        *sources,
        REF / "v_pays_territoire_2026.csv",
        REF / "secours_natural_earth.csv",
        REF / "ancres_manuelles.csv",
        REF / "transferts_natural_earth.csv",
    )
    zones = (set(table["zone_naissance"]) | set(table["zone_deces"])) - {"INCONNU", "PAYS:INCONNU"}
    ancrees = {e.zone for e in entites if e.zone is not None and e.ancre is not None}
    sans_contour = {e.zone for e in entites if e.zone is not None and e.geometrie is None}
    assert sorted(zones - ancrees) == []
    # Gibraltar et territoires britanniques des Antilles : ancre manuelle ; Corée : ancre de la Corée du Sud
    assert sorted(zones & sans_contour) == ["PAYS:99133", "PAYS:99237", "PAYS:99425"]
