"""Tests de pipeline.lieux : fichier d'essai, collectivités, préfixes, table des cas spéciaux."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from pipeline.lecture import Enregistrement, lire_fichier
from pipeline.lieux import (
    COLLECTIVITES,
    DROM,
    Lieu,
    Referentiel,
    charger_referentiel,
    lieu_de_deces,
    lieu_de_naissance,
    lire_cas_speciaux,
    zone_du_departement,
)

RACINE = Path(__file__).resolve().parent.parent
FIXTURES = RACINE / "tests" / "fixtures"
REF = RACINE / "data" / "ref"

with open(FIXTURES / "attendus.csv", encoding="utf-8", newline="") as _f:
    ATTENDUS = list(csv.DictReader(_f))
CAS_ESSAI = list(zip(lire_fichier(FIXTURES / "deces_synthetique.txt"), ATTENDUS))
IDS_ESSAI = [f"ligne{a['ligne']:0>2}" for a in ATTENDUS]


@pytest.fixture(scope="module")
def referentiel() -> Referentiel:
    return charger_referentiel(REF / "communes.json", REF / "cas_speciaux.csv")


# --- Fichier d'essai -------------------------------------------------------


@pytest.mark.parametrize("enregistrement, attendu", CAS_ESSAI, ids=IDS_ESSAI)
def test_lieu_de_naissance_du_fichier_essai(
    referentiel: Referentiel, enregistrement: Enregistrement, attendu: dict[str, str]
) -> None:
    lieu = lieu_de_naissance(enregistrement.code_lieu_naissance, enregistrement.commune_naissance, referentiel)
    assert lieu == Lieu(attendu["zone_naissance"], attendu["regle_naissance"])


@pytest.mark.parametrize("enregistrement, attendu", CAS_ESSAI, ids=IDS_ESSAI)
def test_lieu_de_deces_du_fichier_essai(
    referentiel: Referentiel, enregistrement: Enregistrement, attendu: dict[str, str]
) -> None:
    assert lieu_de_deces(enregistrement.code_lieu_deces, referentiel).zone == attendu["zone_deces"]


# --- Règle 3 : DEP: pour les départements et DROM, COM: pour les collectivités ---


def test_listes_drom_et_collectivites() -> None:
    assert DROM == {"971", "972", "973", "974", "976"}
    assert COLLECTIVITES == {"975", "977", "978", "984", "986", "987", "988", "989"}


@pytest.mark.parametrize(
    "departement, zone",
    [
        ("01", "DEP:01"),
        ("2A", "DEP:2A"),
        ("2B", "DEP:2B"),
        ("95", "DEP:95"),
        ("971", "DEP:971"),
        ("972", "DEP:972"),
        ("973", "DEP:973"),
        ("974", "DEP:974"),
        ("976", "DEP:976"),
        ("975", "COM:975"),
        ("977", "COM:977"),
        ("978", "COM:978"),
        ("984", "COM:984"),
        ("986", "COM:986"),
        ("987", "COM:987"),
        ("988", "COM:988"),
        ("989", "COM:989"),
    ],
)
def test_zone_du_departement(departement: str, zone: str) -> None:
    assert zone_du_departement(departement) == zone


@pytest.mark.parametrize(
    "code, zone",
    [
        ("97502", "COM:975"),  # Saint-Pierre
        ("97701", "COM:977"),  # Saint-Barthélemy
        ("97801", "COM:978"),  # Saint-Martin
        ("98412", "COM:984"),  # Archipel des Kerguelen
        ("98611", "COM:986"),  # Alo
        ("98735", "COM:987"),  # Papeete
        ("98818", "COM:988"),  # Nouméa
        ("98901", "COM:989"),  # Île de Clipperton
        ("97101", "DEP:971"),  # Les Abymes
        ("97209", "DEP:972"),  # Fort-de-France
        ("97302", "DEP:973"),  # Cayenne
        ("97411", "DEP:974"),  # Saint-Denis
        ("97611", "DEP:976"),  # Mamoudzou
    ],
)
def test_regle_3_outre_mer(referentiel: Referentiel, code: str, zone: str) -> None:
    assert lieu_de_naissance(code, "", referentiel) == Lieu(zone, "code_actuel")
    assert lieu_de_deces(code, referentiel) == Lieu(zone, "code_actuel")


# --- Règle 5 : préfixe d'un département ou d'une collectivité existants ---------


@pytest.mark.parametrize(
    "code, lieu",
    [
        ("06990", Lieu("DEP:06", "prefixe")),
        ("2A999", Lieu("DEP:2A", "prefixe")),
        ("97199", Lieu("DEP:971", "prefixe")),
        ("97599", Lieu("COM:975", "prefixe")),
        ("98799", Lieu("COM:987", "prefixe")),
        ("98299", Lieu("INCONNU", "inconnu")),  # 982 n'est ni un département ni une collectivité
        ("97999", Lieu("INCONNU", "inconnu")),
        ("20999", Lieu("INCONNU", "inconnu")),  # Corse d'avant 1976, code absent des anciens codes
        ("", Lieu("INCONNU", "inconnu")),
    ],
)
def test_regle_5_prefixe(referentiel: Referentiel, code: str, lieu: Lieu) -> None:
    assert lieu_de_naissance(code, "", referentiel) == lieu


# --- Table des cas spéciaux ----------------------------------------------------


@pytest.mark.parametrize(
    "code, libelle, lieu",
    [
        ("98506", "EX-TONKIN", Lieu("PAYS:99243", "cas_special")),
        ("98506", "CHIRONGUI", Lieu("DEP:976", "cas_special")),
        ("98501", "PONDICHERY", Lieu("PAYS:99223", "cas_special")),
        ("97123", "SAINT-BARTHELEMY", Lieu("COM:977", "cas_special")),
        ("92352", "ORAN", Lieu("PAYS:99352", "cas_special")),
        ("99115", "PRAGUE", Lieu("PAYS:99116", "cas_special")),  # statut a_decider : appliqué par défaut
        ("99143", "CHYPRE EUROPE", Lieu("PAYS:99254", "cas_special")),  # ancien code de Chypre
        ("99352", "ALGER", Lieu("PAYS:99352", "pays")),
        ("99999", "", Lieu("PAYS:99999", "pays")),
    ],
)
def test_naissance_cas_speciaux(referentiel: Referentiel, code: str, libelle: str, lieu: Lieu) -> None:
    assert lieu_de_naissance(code, libelle, referentiel) == lieu


@pytest.mark.parametrize(
    "code, lieu",
    [
        ("99245", Lieu("PAYS:99243", "cas_special")),  # ligne « * » : s'applique au décès
        ("97127", Lieu("COM:978", "cas_special")),
        ("98506", Lieu("DEP:976", "cas_special")),  # lignes à libellé ignorées, motif 985XX appliqué
        ("98201", Lieu("INCONNU", "inconnu")),  # seules des lignes à libellé : ignorées au décès
        ("99134", Lieu("PAYS:99134", "pays")),
    ],
)
def test_deces_seules_les_lignes_etoile(referentiel: Referentiel, code: str, lieu: Lieu) -> None:
    assert lieu_de_deces(code, referentiel) == lieu


# --- Motif 985XX : anciens codes de Mayotte -------------------------------------


@pytest.mark.parametrize(
    "code, libelle",
    [
        ("98501", ""),
        ("98506", "AUTRE"),
        ("98506", "ex-tonkin"),  # libellé exact, casse comprise : la ligne EX-TONKIN ne s'applique pas
        ("98511", "MAMOUDZOU"),
        ("98517", "TSINGONI"),
        ("98518", ""),
        ("98599", "N'IMPORTE QUOI"),
        ("98500", ""),
    ],
)
def test_motif_985XX_donne_mayotte(referentiel: Referentiel, code: str, libelle: str) -> None:
    assert lieu_de_naissance(code, libelle, referentiel) == Lieu("DEP:976", "cas_special")
    assert lieu_de_deces(code, referentiel) == Lieu("DEP:976", "cas_special")


def test_motif_985XX_dans_la_table(referentiel: Referentiel) -> None:
    assert referentiel.cas_speciaux[("985XX", "*")] == "DEP:976"


def test_le_motif_passe_apres_les_codes_exacts(tmp_path: Path) -> None:
    chemin = tmp_path / "cas.csv"
    chemin.write_text(
        "code,libelle,zone,motif,statut\n"
        "985XX,*,DEP:976,m,verifie\n"
        "98506,*,PAYS:99243,m,verifie\n"
        "98XXX,*,PAYS:INCONNU,m,verifie\n",
        encoding="utf-8",
    )
    referentiel = Referentiel(lire_cas_speciaux(chemin), {}, {}, frozenset())
    assert lieu_de_naissance("98506", "", referentiel).zone == "PAYS:99243"
    assert lieu_de_naissance("98507", "", referentiel).zone == "DEP:976"
    assert lieu_de_naissance("98207", "", referentiel).zone == "PAYS:INCONNU"


@pytest.mark.parametrize(
    "code, libelle",
    [("985XX", "ACOUA"), ("98X5X", "*"), ("9850", "*"), ("985XXX", "*"), ("XXXXX", "*")],
)
def test_cas_speciaux_code_mal_forme(tmp_path: Path, code: str, libelle: str) -> None:
    chemin = tmp_path / "cas.csv"
    chemin.write_text(f"code,libelle,zone,motif,statut\n{code},{libelle},DEP:976,m,verifie\n", encoding="utf-8")
    with pytest.raises(ValueError, match="code"):
        lire_cas_speciaux(chemin)


def test_cas_speciaux_cle_en_double(tmp_path: Path) -> None:
    chemin = tmp_path / "cas.csv"
    chemin.write_text(
        "code,libelle,zone,motif,statut\n"
        "98501,ACOUA,DEP:976,m,verifie\n"
        "98501,ACOUA,PAYS:99223,m,verifie\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="en double"):
        lire_cas_speciaux(chemin)


@pytest.mark.parametrize(
    "zone", ["DEP976", "PAYS:9935", "COM:", "COM:985", "DEP:975", "dep:69", "REGION:84"]
)
def test_cas_speciaux_zone_mal_formee(tmp_path: Path, zone: str) -> None:
    chemin = tmp_path / "cas.csv"
    chemin.write_text(f"code,libelle,zone,motif,statut\n98501,ACOUA,{zone},m,verifie\n", encoding="utf-8")
    with pytest.raises(ValueError, match="zone"):
        lire_cas_speciaux(chemin)


def test_table_reelle_chargee(referentiel: Referentiel) -> None:
    with open(REF / "cas_speciaux.csv", encoding="utf-8", newline="") as f:
        assert len(referentiel.cas_speciaux) == sum(1 for _ in csv.DictReader(f))
