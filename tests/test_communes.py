"""Tests du référentiel des communes, data/ref/communes.json.

Source : paquet npm @etalab/decoupage-administratif, version 6.1.0, fichier
package/data/communes.json de l'archive
https://registry.npmjs.org/@etalab/decoupage-administratif/-/decoupage-administratif-6.1.0.tgz
(archive vérifiée au téléchargement contre l'empreinte publiée par le registre :
sha512-GtHDV+XO7v0NUfc4p8jKu/w9BM1G3Xs6Z6GKE/axZryawwpS0hziHGbE505azLcqjYcSXsL+dRNuKmTnuICeCQ==).

Ces tests vérifient ce que les règles 3 et 4 de lieux.py supposent du fichier :
un champ departement partout, un seul département par code et par ancien code,
et des zones conformes à celles attendues sur le fichier d'essai.
"""

from __future__ import annotations

import csv
import hashlib
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

import pytest

RACINE = Path(__file__).resolve().parent.parent
CHEMIN_COMMUNES = RACINE / "data" / "ref" / "communes.json"
FIXTURES = Path(__file__).resolve().parent / "fixtures"

# Les chiffres de contrôle de CLAUDE.md ont été établis avec cette version.
SHA256_COMMUNES_6_1_0 = "6cafec09b4e127d08edc47f366b28261bee70cca323fbfcb957dd169fcad9284"

TYPES = {"commune-actuelle", "commune-deleguee", "commune-associee", "arrondissement-municipal"}
DEPARTEMENTS_METRO = {f"{n:02d}" for n in range(1, 96) if n != 20} | {"2A", "2B"}
DROM = {"971", "972", "973", "974", "976"}
COLLECTIVITES = {"975", "977", "978", "984", "986", "987", "988", "989"}

Commune = dict[str, Any]


def _departements_par_code(communes: list[Commune]) -> dict[str, set[str]]:
    resultat: dict[str, set[str]] = defaultdict(set)
    for commune in communes:
        resultat[commune["code"]].add(commune["departement"])
    return resultat


def _departements_par_ancien_code(communes: list[Commune]) -> dict[str, set[str]]:
    resultat: dict[str, set[str]] = defaultdict(set)
    for commune in communes:
        for ancien in commune.get("anciensCodes", []):
            resultat[ancien].add(commune["departement"])
    return resultat


def _prefixe(code: str) -> str:
    return code[:3] if code[:2] in ("97", "98") else code[:2]


def _suffixe_zone(zone: str) -> str:
    """'DEP:69' → '69', 'COM:978' → '978'."""
    return zone.split(":", 1)[1]


def _lignes_essai() -> list[dict[str, str]]:
    """Codes lus par tranche dans le fichier d'essai, joints aux attendus."""
    texte = (FIXTURES / "deces_synthetique.txt").read_text(encoding="ascii")
    with open(FIXTURES / "attendus.csv", encoding="utf-8", newline="") as f:
        attendus = list(csv.DictReader(f))
    lignes = texte.splitlines()
    assert len(lignes) == len(attendus)
    return [
        {**attendu, "code_naissance": brut[89:94], "code_deces": brut[162:167]}
        for brut, attendu in zip(lignes, attendus)
    ]


LIGNES_ESSAI = _lignes_essai()
REGLES_COMMUNES = ("code_actuel", "ancien_code", "prefixe")


@pytest.fixture(scope="module")
def communes() -> list[Commune]:
    with open(CHEMIN_COMMUNES, encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture(scope="module")
def actuels(communes: list[Commune]) -> dict[str, set[str]]:
    return _departements_par_code(communes)


@pytest.fixture(scope="module")
def anciens(communes: list[Commune]) -> dict[str, set[str]]:
    return _departements_par_ancien_code(communes)


def test_version_figee_6_1_0() -> None:
    empreinte = hashlib.sha256(CHEMIN_COMMUNES.read_bytes()).hexdigest()
    assert empreinte == SHA256_COMMUNES_6_1_0, (
        "communes.json n'est plus celui de la version 6.1.0 : "
        "les chiffres de contrôle de CLAUDE.md ne valent plus"
    )


def test_liste_de_communes(communes: list[Commune]) -> None:
    assert isinstance(communes, list)
    assert len(communes) > 30_000


def test_chaque_entree_a_code_type_et_departement(communes: list[Commune]) -> None:
    for commune in communes:
        assert isinstance(commune["code"], str) and len(commune["code"]) == 5, commune
        assert commune["type"] in TYPES, commune
        assert isinstance(commune["departement"], str), commune


def test_departements_sont_les_zones_connues(communes: list[Commune]) -> None:
    trouves = {commune["departement"] for commune in communes}
    assert trouves == DEPARTEMENTS_METRO | DROM | COLLECTIVITES


def test_un_code_ne_donne_qu_un_departement(actuels: dict[str, set[str]]) -> None:
    ambigus = {c: d for c, d in actuels.items() if len(d) > 1}
    assert ambigus == {}


def test_anciens_codes_bien_formes(communes: list[Commune]) -> None:
    for commune in communes:
        anciens = commune.get("anciensCodes", [])
        assert isinstance(anciens, list), commune
        for ancien in anciens:
            assert isinstance(ancien, str) and len(ancien) == 5, commune


def test_un_ancien_code_ne_donne_qu_un_departement(anciens: dict[str, set[str]]) -> None:
    ambigus = {c: d for c, d in anciens.items() if len(d) > 1}
    assert ambigus == {}


@pytest.mark.parametrize(
    "ligne",
    [l for l in LIGNES_ESSAI if l["regle_naissance"] in REGLES_COMMUNES],
    ids=lambda l: f"ligne{int(l['ligne']):02d}-{l['code_naissance']}-{l['regle_naissance']}",
)
def test_lieu_de_naissance_du_fichier_essai(
    actuels: dict[str, set[str]], anciens: dict[str, set[str]], ligne: dict[str, str]
) -> None:
    code = ligne["code_naissance"]
    attendu = _suffixe_zone(ligne["zone_naissance"])
    if ligne["regle_naissance"] == "code_actuel":
        assert actuels.get(code) == {attendu}
    elif ligne["regle_naissance"] == "ancien_code":
        assert code not in actuels
        assert anciens.get(code) == {attendu}
    else:  # prefixe
        assert code not in actuels and code not in anciens
        assert _prefixe(code) == attendu


@pytest.mark.parametrize(
    "ligne",
    [l for l in LIGNES_ESSAI if not l["code_deces"].startswith("99")],
    ids=lambda l: f"ligne{int(l['ligne']):02d}-{l['code_deces']}",
)
def test_lieu_de_deces_du_fichier_essai(actuels: dict[str, set[str]], ligne: dict[str, str]) -> None:
    attendu = _suffixe_zone(ligne["zone_deces"])
    assert actuels.get(ligne["code_deces"]) == {attendu}
