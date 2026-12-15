"""Règles de lecture (pipeline.lecture), sur des variantes du fichier d'essai.

Le CRLF, les encodages et les lignes abîmées changeraient tout le fichier ou arrêteraient
sa lecture : ce sont des variantes fabriquées ici, pas des lignes du fichier d'essai.
Les valeurs lues sont comparées à attendus.csv par test_principal.py.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from pipeline.lecture import Format, LigneInvalide, lire_fichier

ESSAI = Path(__file__).resolve().parent / "fixtures" / "deces_synthetique.txt"
LIGNES = ESSAI.read_text(encoding="ascii").splitlines()
N = len(LIGNES)


def _rosendael(encodage: str) -> bytes:
    """Ligne 14 avec « ROSENDAËL » : 198 caractères, 199 octets en UTF-8."""
    lignes = list(LIGNES)
    lignes[13] = lignes[13][:94] + "ROSENDAËL".ljust(30) + lignes[13][124:]
    return b"".join(ligne.encode("ascii" if i != 13 else encodage) + b"\n" for i, ligne in enumerate(lignes))


@pytest.mark.parametrize(
    "contenu, format_attendu, commune_14",
    [
        pytest.param(lambda: ESSAI.read_bytes(), Format(N), "ROSENDAEL", id="tel quel : ligne 20 de 176 caractères, les autres de 198"),
        pytest.param(
            lambda: b"".join(l.encode("ascii") + b"\r\n" for l in LIGNES),
            Format(N, crlf=N),
            "ROSENDAEL",
            id="CRLF, comme les fichiers annuels 2015 à 2020 : CR retiré et compté",
        ),
        pytest.param(lambda: _rosendael("utf-8"), Format(N, utf8=1), "ROSENDAËL", id="UTF-8 : longueur comptée en caractères"),
        pytest.param(lambda: _rosendael("latin-1"), Format(N, latin1=1), "ROSENDAËL", id="Latin-1 : l'UTF-8 échoue, le Latin-1 prend le relais"),
    ],
)
def test_variantes_acceptees(
    tmp_path: Path, contenu: Callable[[], bytes], format_attendu: Format, commune_14: str
) -> None:
    chemin = tmp_path / "deces.txt"
    chemin.write_bytes(contenu())
    format_ = Format()
    lus = list(lire_fichier(chemin, format_))
    reference = list(lire_fichier(ESSAI))
    assert format_ == format_attendu
    assert [e.ligne for e in lus] == list(range(1, N + 1))
    assert lus[13].commune_naissance.replace("Ë", "E") == "ROSENDAEL" and lus[13].commune_naissance == commune_14
    assert [e for i, e in enumerate(lus) if i != 13] == [e for i, e in enumerate(reference) if i != 13]


@pytest.mark.parametrize(
    "numero, abimer, motif",
    [
        pytest.param(3, lambda l: l[:175], "175 caractères", id="ligne 3 coupée à 175 caractères"),
        pytest.param(3, lambda l: l + " ", "199 caractères", id="ligne 3 allongée à 199 caractères"),
        pytest.param(4, lambda l: l[:80] + "0" + l[81:], "sexe", id="ligne 4 de sexe 0"),
    ],
)
def test_lignes_refusees(tmp_path: Path, numero: int, abimer: Callable[[str], str], motif: str) -> None:
    lignes = list(LIGNES)
    lignes[numero - 1] = abimer(lignes[numero - 1])
    chemin = tmp_path / "deces.txt"
    chemin.write_text("\n".join(lignes) + "\n", encoding="ascii", newline="\n")
    with pytest.raises(LigneInvalide) as erreur:
        list(lire_fichier(chemin))
    message = str(erreur.value)
    assert f"ligne {numero}" in message and motif in message
    assert "ESSAI" not in message and LIGNES[numero - 1][81:176] not in message  # rien de la ligne n'est cité
