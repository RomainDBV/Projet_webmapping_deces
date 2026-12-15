"""Règles des oppositions (pipeline.oppositions) : clé de jointure, format INSEE, choix du fichier."""

from __future__ import annotations

from pathlib import Path

import pytest

from pipeline.lecture import lire_fichier, lire_ligne
from pipeline.oppositions import (
    cle_opposition,
    ecrire_oppositions,
    lire_oppositions,
    lire_oppositions_insee,
    motif_opposition,
    ressource_oppositions,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures"
LIGNE_1 = (FIXTURES / "deces_synthetique.txt").read_text(encoding="ascii").splitlines()[0]  # 20261028, 01001, 000000001

# Format réel du fichier publié sur data.gouv.fr : UTF-8 avec BOM, séparateur « ; ».
ENTETE_INSEE = "Date de décès;Code du lieu de décès;Numéro d'acte de décès"


def _ecrire_insee(chemin: Path, lignes: list[str], entete: str = ENTETE_INSEE) -> Path:
    chemin.write_text("﻿" + entete + "\n" + "".join(l + "\n" for l in lignes), encoding="utf-8", newline="\n")
    return chemin


def test_ligne_2_exclue() -> None:
    """oppositions_synthetique.csv donne le numéro 000000002 ; seule la ligne 2 est exclue."""
    oppositions = lire_oppositions(FIXTURES / "oppositions_synthetique.csv")
    motifs = {e.ligne: motif_opposition(e, oppositions) for e in lire_fichier(FIXTURES / "deces_synthetique.txt")}
    assert [ligne for ligne, motif in motifs.items() if motif] == [2]
    assert motifs[2] == "opposition"


def _acte(numero: str) -> str:
    return LIGNE_1[:167] + numero.ljust(9) + LIGNE_1[176:]


@pytest.mark.parametrize(
    "ligne_deces, opposition, exclue",
    [
        pytest.param(_acte("1"), (" 20261028", "01001 ", " 1 "), True, id="espaces autour, numéro aligné à gauche"),
        pytest.param(LIGNE_1, ("20261028", "01001", "1"), True, id="zéros de tête côté décès"),
        pytest.param(_acte("1"), ("20261028", "01001", "0001"), True, id="zéros de tête côté oppositions"),
        pytest.param(_acte("10"), ("20261028", "01001", "1"), False, id="zéros internes et de fin gardés : 10 n'est pas 1"),
    ],
)
def test_cle_normalisee(ligne_deces: str, opposition: tuple[str, str, str], exclue: bool) -> None:
    motif = motif_opposition(lire_ligne(ligne_deces, 1), frozenset({cle_opposition(*opposition)}))
    assert (motif == "opposition") is exclue


@pytest.mark.parametrize(
    "lignes, entete, erreur",
    [
        pytest.param(["20160121;30189;170", "19940608;75113; 01220"], ENTETE_INSEE, None, id="fichier INSEE converti"),
        pytest.param(["20160121;30189;170"], "date;lieu;acte", "colonnes", id="colonnes renommées : refus, la liste ne se vide pas en silence"),
        pytest.param(["20160121;30189;170", "20160121;30189"], ENTETE_INSEE, "ligne 3", id="ligne incomplète : refus"),
    ],
)
def test_format_insee(tmp_path: Path, lignes: list[str], entete: str, erreur: str | None) -> None:
    source = _ecrire_insee(tmp_path / "insee.csv", lignes, entete)
    if erreur:
        with pytest.raises(ValueError, match=erreur):
            lire_oppositions_insee(source)
        return
    destination = tmp_path / "oppositions.csv"
    ecrire_oppositions(lire_oppositions_insee(source), destination)
    assert destination.read_bytes() == b"date_deces,code_lieu_deces,numero_acte\n19940608,75113,1220\n20160121,30189,170\n"


def test_ressource_la_plus_recente() -> None:
    base = "https://static.data.gouv.fr/resources/fichier-des-personnes-decedees"
    jeu = {
        "resources": [
            {"title": "deces-2026-m11.txt", "url": f"{base}/deces-2026-m11.txt", "last_modified": "2026-12-10T00:00:00"},
            {
                "title": "Fichier des oppositions - Version du 20261209",
                "url": f"{base}/b/fichier-opposition-deces-261209.csv",
                "last_modified": "2026-12-09T08:27:41",
            },
            {
                "title": "Fichier des oppositions - Version du 20261101",
                "url": f"{base}/a/fichier-opposition-deces-261101.csv",
                "last_modified": "2026-11-01T08:00:00",
            },
        ]
    }
    assert ressource_oppositions(jeu)["url"].endswith("fichier-opposition-deces-261209.csv")
