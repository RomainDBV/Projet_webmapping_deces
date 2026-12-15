"""Tests de pipeline.lecture sur le fichier d'essai."""

from __future__ import annotations

import csv
from dataclasses import fields
from pathlib import Path

import pytest

from pipeline.lecture import ASCII, LATIN1, UTF8, Enregistrement, Format, LigneInvalide, decoder, lignes_decodees
from pipeline.lecture import lire_fichier, lire_ligne

FIXTURES = Path(__file__).resolve().parent / "fixtures"
ESSAI = FIXTURES / "deces_synthetique.txt"
LIGNES_BRUTES = ESSAI.read_text(encoding="ascii").splitlines()


@pytest.fixture(scope="module")
def enregistrements() -> list[Enregistrement]:
    return list(lire_fichier(ESSAI))


@pytest.fixture(scope="module")
def attendus() -> list[dict[str, str]]:
    with open(FIXTURES / "attendus.csv", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _remplacer(brute: str, debut: int, fin: int, caractere: str) -> str:
    return brute[:debut] + caractere * (fin - debut) + brute[fin:]


def test_toutes_les_lignes_sont_lues(enregistrements: list[Enregistrement]) -> None:
    assert [e.ligne for e in enregistrements] == list(range(1, 30))


def test_positions_des_neuf_champs(enregistrements: list[Enregistrement]) -> None:
    e = enregistrements[7]
    assert e.ligne == 8
    assert e.sexe == 2
    assert e.date_naissance == "19480702"
    assert e.code_lieu_naissance == "99352"
    assert e.commune_naissance == "ORAN"
    assert e.pays_naissance == "ALGERIE"
    assert e.date_deces == "20261109"
    assert e.code_lieu_deces == "34172"
    assert e.numero_acte == "000000008"


def test_ligne_de_176_caracteres(enregistrements: list[Enregistrement]) -> None:
    assert len(LIGNES_BRUTES[19]) == 176
    e = enregistrements[19]
    assert (e.sexe, e.date_naissance, e.code_lieu_naissance, e.commune_naissance) == (
        1,
        "19601120",
        "44109",
        "NANTES",
    )
    assert (e.date_deces, e.code_lieu_deces, e.numero_acte) == ("20261120", "44109", "000000020")


def test_dates_gardees_brutes(enregistrements: list[Enregistrement]) -> None:
    assert enregistrements[14].date_naissance == "19350000"
    assert enregistrements[22].date_naissance == "00000000"
    assert enregistrements[20].date_deces == "20261100"


def test_libelles_sans_espaces_de_fin(enregistrements: list[Enregistrement]) -> None:
    e = enregistrements[25]
    assert e.commune_naissance == ""
    assert e.pays_naissance == "PAYS INCONNU"


def test_sexe_entier_conforme_aux_attendus(
    enregistrements: list[Enregistrement], attendus: list[dict[str, str]]
) -> None:
    assert [e.sexe for e in enregistrements] == [int(a["sexe"]) for a in attendus]
    assert all(type(e.sexe) is int for e in enregistrements)


@pytest.mark.parametrize("sexe", ["0", "3", " ", "X"])
def test_sexe_invalide_refuse_sans_citer_la_ligne(sexe: str) -> None:
    with pytest.raises(LigneInvalide) as erreur:
        lire_ligne(_remplacer(LIGNES_BRUTES[0], 80, 81, sexe), 12)
    message = str(erreur.value)
    assert "ligne 12" in message and "sexe" in message
    assert "ESSAI" not in message


@pytest.mark.parametrize("longueur", [176, 177, 197, 198])
def test_longueurs_acceptees(longueur: int) -> None:
    brute = LIGNES_BRUTES[0][:176].ljust(longueur)
    assert lire_ligne(brute, 1).code_lieu_deces == "01001"


@pytest.mark.parametrize("longueur", [0, 175, 199])
def test_longueurs_refusees_sans_citer_la_ligne(longueur: int) -> None:
    brute = LIGNES_BRUTES[0].ljust(longueur)[:longueur]
    with pytest.raises(LigneInvalide) as erreur:
        lire_ligne(brute, 7)
    message = str(erreur.value)
    assert "ligne 7" in message
    assert "ESSAI" not in message


def test_fichier_avec_une_ligne_trop_courte(tmp_path: Path) -> None:
    chemin = tmp_path / "deces.txt"
    chemin.write_text(
        LIGNES_BRUTES[0] + "\n" + LIGNES_BRUTES[1][:100] + "\n", encoding="ascii", newline="\n"
    )
    with pytest.raises(LigneInvalide, match="ligne 2"):
        list(lire_fichier(chemin))


def test_fichier_en_crlf_lu_et_compte(tmp_path: Path, enregistrements: list[Enregistrement]) -> None:
    chemin = tmp_path / "deces.txt"
    chemin.write_bytes(b"".join(ligne.encode("ascii") + b"\r\n" for ligne in LIGNES_BRUTES))
    format_ = Format()
    assert list(lire_fichier(chemin, format_)) == enregistrements
    assert format_ == Format(lignes=29, crlf=29, utf8=0, latin1=0)


def test_fichier_mi_lf_mi_crlf(tmp_path: Path) -> None:
    chemin = tmp_path / "deces.txt"
    chemin.write_bytes(LIGNES_BRUTES[0].encode("ascii") + b"\r\n" + LIGNES_BRUTES[1].encode("ascii") + b"\n")
    format_ = Format()
    assert [e.code_lieu_deces for e in lire_fichier(chemin, format_)] == ["01001", "75115"]
    assert (format_.lignes, format_.crlf) == (2, 1)


def _accentuer(brute: str) -> str:
    """« É » dans le libellé de la commune et dans le numéro d'acte, comme dans les fichiers annuels."""
    return brute[:94] + "VILLEURBANNÉ" + brute[106:175] + "É" + brute[176:]


@pytest.mark.parametrize("encodage, attendu", [("utf-8", UTF8), ("latin-1", LATIN1)])
def test_ligne_accentuee(tmp_path: Path, encodage: str, attendu: str) -> None:
    accentuee = _accentuer(LIGNES_BRUTES[0])
    assert len(accentuee) == 198
    chemin = tmp_path / "deces.txt"
    chemin.write_bytes(accentuee.encode(encodage) + b"\r\n" + LIGNES_BRUTES[1].encode("ascii") + b"\n")
    lues = list(lignes_decodees(chemin))
    assert [(l.numero, l.texte, l.encodage, l.crlf) for l in lues] == [
        (1, accentuee, attendu, True),
        (2, LIGNES_BRUTES[1], ASCII, False),
    ]
    format_ = Format()
    e = next(lire_fichier(chemin, format_))
    assert (e.commune_naissance, e.numero_acte) == ("VILLEURBANNÉ", "00000000É")
    assert e.empreinte == lire_ligne(LIGNES_BRUTES[0], 1).empreinte  # accents hors de la clé
    format_attendu = {UTF8: Format(1, 1, 1, 0), LATIN1: Format(1, 1, 0, 1)}[attendu]
    assert format_ == format_attendu


def test_decoder() -> None:
    assert decoder(b"ABC") == ("ABC", ASCII)
    assert decoder("É".encode("utf-8")) == ("É", UTF8)
    assert decoder("É".encode("latin-1")) == ("É", LATIN1)


def test_longueur_comptee_en_caracteres(tmp_path: Path) -> None:
    # 198 caractères, mais 200 octets en UTF-8 et 199 avec le CR : acceptée
    accentuee = _accentuer(LIGNES_BRUTES[0])
    chemin = tmp_path / "deces.txt"
    chemin.write_bytes(accentuee.encode("utf-8") + b"\r\n")
    assert len(list(lire_fichier(chemin))) == 1
    # 199 caractères : refusée, même en CRLF
    chemin.write_bytes((LIGNES_BRUTES[0] + " ").encode("ascii") + b"\r\n")
    with pytest.raises(LigneInvalide, match="ligne 1 : 199 caractères"):
        list(lire_fichier(chemin))


def test_format_sans_compte_par_defaut(enregistrements: list[Enregistrement]) -> None:
    format_ = Format()
    assert list(lire_fichier(ESSAI, format_)) == enregistrements
    assert format_ == Format(lignes=29)


def test_le_nom_n_est_jamais_conserve(enregistrements: list[Enregistrement]) -> None:
    assert "nom" not in {f.name for f in fields(Enregistrement)}
    for e in enregistrements:
        assert "ESSAI" not in repr(e)
        for f in fields(e):
            valeur = getattr(e, f.name)
            if isinstance(valeur, str):
                assert "ESSAI" not in valeur


def test_empreinte_sha256(enregistrements: list[Enregistrement]) -> None:
    assert all(isinstance(e.empreinte, bytes) and len(e.empreinte) == 32 for e in enregistrements)


def test_empreinte_identique_pour_le_doublon(enregistrements: list[Enregistrement]) -> None:
    assert enregistrements[0].empreinte == enregistrements[18].empreinte


def test_empreintes_distinctes_hors_doublon(enregistrements: list[Enregistrement]) -> None:
    autres = [e.empreinte for e in enregistrements if e.ligne != 19]
    assert len(set(autres)) == 28


def test_empreinte_depend_du_nom() -> None:
    brute = LIGNES_BRUTES[0]
    autre_nom = "ESSAI*AUTRE/".ljust(80) + brute[80:]
    assert lire_ligne(autre_nom, 1).empreinte != lire_ligne(brute, 1).empreinte


@pytest.mark.parametrize(
    "debut, fin", [(81, 89), (89, 94), (154, 162), (162, 167)], ids=["date_naissance", "code_naissance", "date_deces", "code_deces"]
)
def test_empreinte_depend_de_chaque_champ_de_la_cle(debut: int, fin: int) -> None:
    brute = LIGNES_BRUTES[0]
    assert lire_ligne(_remplacer(brute, debut, fin, "8"), 1).empreinte != lire_ligne(brute, 1).empreinte


@pytest.mark.parametrize(
    "debut, fin, caractere",
    [(80, 81, "2"), (94, 124, "X"), (124, 154, "X"), (167, 176, "X")],
    ids=["sexe", "commune", "pays", "numero_acte"],
)
def test_empreinte_ignore_les_champs_hors_cle(debut: int, fin: int, caractere: str) -> None:
    brute = LIGNES_BRUTES[0]
    assert lire_ligne(_remplacer(brute, debut, fin, caractere), 1).empreinte == lire_ligne(brute, 1).empreinte


def test_empreinte_ignore_le_bourrage_de_fin() -> None:
    brute = LIGNES_BRUTES[0]
    assert lire_ligne(brute[:176], 1).empreinte == lire_ligne(brute, 1).empreinte
