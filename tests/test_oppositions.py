"""Tests de pipeline.oppositions : format interne, fichier INSEE, jointure."""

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
LIGNE_1 = (FIXTURES / "deces_synthetique.txt").read_text(encoding="ascii").splitlines()[0]

# Format réel du fichier publié sur data.gouv.fr (version du 9 décembre 2026) :
# UTF-8 avec BOM, séparateur « ; », numéros d'acte sans zéros de tête.
ENTETE_INSEE = "Date de décès;Code du lieu de décès;Numéro d'acte de décès"


def _ecrire_insee(chemin: Path, lignes: list[str], entete: str = ENTETE_INSEE) -> None:
    chemin.write_text("﻿" + entete + "\n" + "".join(l + "\n" for l in lignes), encoding="utf-8", newline="\n")


def test_lire_format_interne() -> None:
    assert lire_oppositions(FIXTURES / "oppositions_synthetique.csv") == {("20261103", "75115", "2")}


def test_fichier_essai_la_ligne_2_est_exclue() -> None:
    oppositions = lire_oppositions(FIXTURES / "oppositions_synthetique.csv")
    motifs = {e.ligne: motif_opposition(e, oppositions) for e in lire_fichier(FIXTURES / "deces_synthetique.txt")}
    assert motifs[2] == "opposition"
    assert [ligne for ligne, motif in motifs.items() if motif] == [2]


def test_cle_sans_espaces_autour() -> None:
    assert cle_opposition(" 20261103", "75115 ", " 1220 ") == ("20261103", "75115", "1220")


@pytest.mark.parametrize("numero", ["1220", "0001220", " 0001220 ", "000001220", "1220     "])
def test_numero_d_acte_sans_espaces_ni_zeros_de_tete(numero: str) -> None:
    assert cle_opposition("20261103", "75115", numero)[2] == "1220"


def test_zeros_internes_et_de_fin_gardes() -> None:
    assert cle_opposition("20261103", "75115", "0102030")[2] == "102030"


def test_numero_d_acte_aligne_a_gauche_comme_dans_le_fichier_insee() -> None:
    enregistrement = lire_ligne(LIGNE_1[:167] + "7".ljust(9) + LIGNE_1[176:], 1)
    assert enregistrement.numero_acte == "7"
    assert motif_opposition(enregistrement, frozenset({("20261028", "01001", "7")})) == "opposition"


def test_zeros_de_tete_ignores_cote_deces() -> None:
    enregistrement = lire_ligne(LIGNE_1, 1)  # numéro d'acte 000000001
    assert motif_opposition(enregistrement, frozenset({cle_opposition("20261028", "01001", "1")})) == "opposition"


def test_zeros_de_tete_ignores_cote_oppositions(tmp_path: Path) -> None:
    chemin = tmp_path / "insee.csv"
    _ecrire_insee(chemin, ["20261028;01001;0001"])
    enregistrement = lire_ligne(LIGNE_1[:167] + "1".ljust(9) + LIGNE_1[176:], 1)
    assert motif_opposition(enregistrement, lire_oppositions_insee(chemin)) == "opposition"


def test_lire_fichier_insee(tmp_path: Path) -> None:
    chemin = tmp_path / "fichier-opposition-deces.csv"
    _ecrire_insee(chemin, ["20160121;30189;170", "19940608;75113; 1220", "20160121;30189;170", "20100716;     ;01355"])
    assert lire_oppositions_insee(chemin) == {
        ("20160121", "30189", "170"),
        ("19940608", "75113", "1220"),
        ("20100716", "", "1355"),
    }


def test_fichier_insee_colonnes_inattendues(tmp_path: Path) -> None:
    chemin = tmp_path / "fichier-opposition-deces.csv"
    _ecrire_insee(chemin, ["20160121;30189;170"], entete="date;lieu;acte")
    with pytest.raises(ValueError, match="colonnes"):
        lire_oppositions_insee(chemin)


def test_ligne_incomplete(tmp_path: Path) -> None:
    chemin = tmp_path / "fichier-opposition-deces.csv"
    _ecrire_insee(chemin, ["20160121;30189;170", "20160121;30189"])
    with pytest.raises(ValueError, match="ligne 3"):
        lire_oppositions_insee(chemin)


def test_conversion_vers_le_format_interne(tmp_path: Path) -> None:
    source = tmp_path / "insee.csv"
    _ecrire_insee(source, ["20160121;30189;170", "19940608;75113; 01220"])
    destination = tmp_path / "oppositions.csv"
    ecrire_oppositions(lire_oppositions_insee(source), destination)
    assert destination.read_bytes() == (
        b"date_deces,code_lieu_deces,numero_acte\n19940608,75113,1220\n20160121,30189,170\n"
    )
    assert lire_oppositions(destination) == lire_oppositions_insee(source)


# --- Choix du fichier dans le jeu data.gouv.fr ------------------------------------

BASE = "https://static.data.gouv.fr/resources/fichier-des-personnes-decedees"


def test_ressource_oppositions_la_plus_recente() -> None:
    jeu = {
        "resources": [
            {"title": "deces-2026-m11.txt", "url": f"{BASE}/deces-2026-m11.txt", "last_modified": "2026-12-10T00:00:00"},
            {
                "title": "Fichier des oppositions - Version du 20261101",
                "url": f"{BASE}/a/fichier-opposition-deces-261101.csv",
                "last_modified": "2026-11-01T08:00:00",
            },
            {
                "title": "Fichier des oppositions - Version du 20261209",
                "url": f"{BASE}/b/fichier-opposition-deces-261209.csv",
                "last_modified": "2026-12-09T08:27:41",
            },
        ]
    }
    assert ressource_oppositions(jeu)["url"].endswith("fichier-opposition-deces-261209.csv")


def test_ressource_oppositions_absente() -> None:
    jeu = {"resources": [{"title": "deces-2026-m11.txt", "url": f"{BASE}/deces-2026-m11.txt"}]}
    with pytest.raises(ValueError, match="oppositions"):
        ressource_oppositions(jeu)
