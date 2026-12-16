"""Règle des doublons : la clé (empreinte calculée à la lecture) et le retrait de la deuxième occurrence."""

from __future__ import annotations

import pytest

from conftest import ATTENDUS, ENREGISTREMENTS, ESSAI
from pipeline.doublons import Doublons
from pipeline.lecture import lire_ligne

LIGNE_1 = ESSAI.read_text(encoding="ascii").splitlines()[0]


def test_lignes_19_et_36_doublons() -> None:
    """La ligne 19 copie la ligne 1, la ligne 36 copie la ligne 22 (exclue) : seule la deuxième occurrence est un doublon."""
    enregistrements = list(ENREGISTREMENTS.values())
    vues = Doublons()
    doublons = [vues.deja_vue(e.empreinte) for e in enregistrements]
    assert doublons == [a["doublon"] == "oui" for a in ATTENDUS.values()]
    assert [e.ligne for e, d in zip(enregistrements, doublons) if d] == [19, 36]


def _remplacer(debut: int, fin: int, texte: str) -> str:
    return LIGNE_1[:debut] + texte.ljust(fin - debut) + LIGNE_1[fin:]


@pytest.mark.parametrize(
    "variante, meme_empreinte",
    [
        pytest.param(_remplacer(0, 80, "AUTRE*NOM/"), False, id="nom : dans la clé, puis jeté"),
        pytest.param(_remplacer(81, 89, "19400128"), False, id="date de naissance brute : dans la clé"),
        pytest.param(_remplacer(89, 94, "69267"), False, id="code de naissance : dans la clé"),
        pytest.param(_remplacer(154, 162, "20261029"), False, id="date de décès brute : dans la clé"),
        pytest.param(_remplacer(162, 167, "01002"), False, id="code de décès : dans la clé"),
        pytest.param(
            _remplacer(80, 81, "2")[:94] + "AUTRE".ljust(60) + LIGNE_1[154:167] + "000000099",
            True,
            id="sexe, libellés, numéro d'acte, bourrage : hors de la clé",
        ),
    ],
)
def test_cle_de_doublon(variante: str, meme_empreinte: bool) -> None:
    assert (lire_ligne(variante, 1).empreinte == lire_ligne(LIGNE_1, 1).empreinte) is meme_empreinte
