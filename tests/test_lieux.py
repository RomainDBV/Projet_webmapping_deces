"""Règles des lieux (pipeline.lieux) : une ligne du fichier d'essai par piège.

L'attendu vient d'attendus.csv ; l'identifiant de chaque cas dit pourquoi la ligne est piégeuse.
"""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from pipeline.lecture import lire_fichier
from pipeline.lieux import Lieu, Referentiel, charger_referentiel, lieu_de_deces, lieu_de_naissance, zone_du_departement
from pipeline.pays import lire_pays

RACINE = Path(__file__).resolve().parent.parent
FIXTURES = RACINE / "tests" / "fixtures"
REF = RACINE / "data" / "ref"

with open(FIXTURES / "attendus.csv", encoding="utf-8", newline="") as _f:
    ATTENDUS = {int(a["ligne"]): a for a in csv.DictReader(_f)}
ENREGISTREMENTS = {e.ligne: e for e in lire_fichier(FIXTURES / "deces_synthetique.txt")}


@pytest.fixture(scope="module")
def referentiel() -> Referentiel:
    return charger_referentiel(REF / "communes.json", REF / "cas_speciaux.csv")


@pytest.mark.parametrize(
    "ligne",
    [
        pytest.param(1, id="l1 69266 : témoin, code actuel"),
        pytest.param(2, id="l2 75112 : code d'arrondissement, pas de commune"),
        pytest.param(3, id="l3 75012 : le préfixe donnerait Paris, c'est Boulogne-Billancourt (ancienne Seine)"),
        pytest.param(4, id="l4 78018 : le préfixe donnerait les Yvelines, c'est Argenteuil (ancienne Seine-et-Oise)"),
        pytest.param(5, id="l5 20004 : 20 n'est plus un département, Ajaccio est en 2A"),
        pytest.param(6, id="l6 2B033 : code qui n'est pas un nombre"),
        pytest.param(7, id="l7 91352 : le préfixe donnerait l'Essonne, c'est l'Algérie française"),
        pytest.param(8, id="l8 99352 : même pays que l7, par la règle des pays"),
        pytest.param(9, id="l9 98506 EX-TONKIN : la ligne exacte passe avant le motif 985XX"),
        pytest.param(10, id="l10 98506 CHIRONGUI : même code que l9, seul le libellé tranche"),
        pytest.param(11, id="l11 97127 : Saint-Martin, collectivité (COM:, règle 3)"),
        pytest.param(12, id="l12 06990 : commune fictive, département connu"),
        pytest.param(13, id="l13 97411 : outre-mer, préfixe de 3 caractères"),
        pytest.param(14, id="l14 59510 : commune fusionnée, ancien code"),
        pytest.param(18, id="l18 99139 : libellé du pays vide, le code suffit"),
        pytest.param(25, id="l25 99245 : pays disparu, ligne (code, *)"),
        pytest.param(26, id="l26 99990 : code de pays qui ne désigne aucun pays"),
        pytest.param(31, id="l31 vide : INCONNU, pas NON_RENSEIGNE"),
        pytest.param(32, id="l32 20990 : Corse d'avant 1976 sans commune, ni 2A ni 2B"),
        pytest.param(33, id="l33 98405 : le préfixe 984 donnerait les Terres australes, c'est La Réunion"),
        pytest.param(34, id="l34 99141 : RDA, ancien code absent du COG 2026"),
        pytest.param(35, id="l35 999 : code 99 mal formé"),
    ],
)
def test_lieu_de_naissance(referentiel: Referentiel, ligne: int) -> None:
    e, attendu = ENREGISTREMENTS[ligne], ATTENDUS[ligne]
    lieu = lieu_de_naissance(e.code_lieu_naissance, e.commune_naissance, referentiel)
    assert lieu == Lieu(attendu["zone_naissance"], attendu["regle_naissance"])


@pytest.mark.parametrize(
    "ligne, regle",
    [
        pytest.param(7, "code_actuel", id="l7 13201 : arrondissement de Marseille"),
        pytest.param(11, "code_actuel", id="l11 97101 : outre-mer"),
        pytest.param(17, "pays", id="l17 99134 : décès à l'étranger"),
        pytest.param(30, "non_renseigne", id="l30 vide : NON_RENSEIGNE, distinct d'INCONNU"),
        pytest.param(31, "inconnu", id="l31 « -   - » : code présent mais illisible"),
        pytest.param(32, "cas_special", id="l32 98506 : pas de libellé au décès, seul le motif 985XX s'applique"),
    ],
)
def test_lieu_de_deces(referentiel: Referentiel, ligne: int, regle: str) -> None:
    assert lieu_de_deces(ENREGISTREMENTS[ligne].code_lieu_deces, referentiel) == Lieu(ATTENDUS[ligne]["zone_deces"], regle)


def test_table_reelle_chargee(referentiel: Referentiel) -> None:
    """cas_speciaux.csv se charge en entier, et chaque zone qu'il vise existe."""
    with open(REF / "cas_speciaux.csv", encoding="utf-8", newline="") as f:
        lignes = list(csv.DictReader(f))
    assert len(referentiel.cas_speciaux) == len(lignes)
    with open(REF / "ancres_manuelles.csv", encoding="utf-8", newline="") as f:
        ancrees = {r["zone"] for r in csv.DictReader(f)}
    connues = (
        {zone_du_departement(d) for d in referentiel.departements}
        | {f"PAYS:{code}" for code in lire_pays(REF / "v_pays_territoire_2026.csv")}
        | {"PAYS:INCONNU", "INCONNU"}
        | ancrees
    )
    assert sorted({r["zone"] for r in lignes} - connues) == []
