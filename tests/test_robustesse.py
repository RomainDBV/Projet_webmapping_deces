"""Robustesse : diagnostic de la chaîne sur des fichiers bruts, sur le fichier d'essai et ses variantes.

Les variantes (CRLF, octets non ASCII, ligne trop courte, sexe inconnu, lieux inconnus ou vides)
sont fabriquées à partir du fichier d'essai dans un dossier temporaire. Sur un fichier que la
lecture accepte, le diagnostic doit retrouver exactement les comptes de la chaîne.
"""

from __future__ import annotations

import csv
from pathlib import Path

import pandas as pd
import pytest

from pipeline import robustesse as module_robustesse
from pipeline.lecture import lire_fichier
from pipeline.lieux import INCONNU, NON_RENSEIGNE, Referentiel, charger_referentiel
from pipeline.oppositions import lire_oppositions
from pipeline.principal import appliquer_oppositions, comptes, construire_table, main
from pipeline.robustesse import ENTETE, Contexte, Ligne, diagnostiquer, ecrire_rapport, robustesse

RACINE = Path(__file__).resolve().parent.parent
FIXTURES = RACINE / "tests" / "fixtures"
ESSAI = FIXTURES / "deces_synthetique.txt"
OPPOSITIONS = FIXTURES / "oppositions_synthetique.csv"
REF = RACINE / "data" / "ref"
SECTIONS_DE_LA_CHAINE = ("dates", "comptes", "regle_naissance", "regle_deces", "annee_deces")


@pytest.fixture(scope="module")
def referentiel() -> Referentiel:
    return charger_referentiel(REF / "communes.json", REF / "cas_speciaux.csv")


@pytest.fixture(scope="module")
def contexte(referentiel: Referentiel) -> Contexte:
    return Contexte(referentiel, zones_ancrees=None, oppositions=lire_oppositions(OPPOSITIONS))


@pytest.fixture(scope="module")
def table(referentiel: Referentiel) -> pd.DataFrame:
    return construire_table(lire_fichier(ESSAI), referentiel)


def _lignes_brutes() -> list[bytes]:
    return ESSAI.read_bytes().split(b"\n")[:-1]


def _ecrire(chemin: Path, lignes: list[bytes], fin: bytes = b"\n") -> Path:
    chemin.write_bytes(b"".join(ligne + fin for ligne in lignes))
    return chemin


def _section(lignes: list[Ligne], section: str) -> dict[str, object]:
    return {ligne.cle: ligne.valeur for ligne in lignes if ligne.section == section}


def _detail(lignes: list[Ligne], section: str, cle: str) -> str:
    return next(ligne.detail for ligne in lignes if (ligne.section, ligne.cle) == (section, cle))


def _comme_la_chaine(lignes: list[Ligne]) -> dict[str, dict[str, object]]:
    return {section: _section(lignes, section) for section in SECTIONS_DE_LA_CHAINE}


# --- Fichier accepté --------------------------------------------------------------------


def test_fichier_accepte(contexte: Contexte) -> None:
    lignes = diagnostiquer(ESSAI, contexte)
    assert _section(lignes, "lecture") == {"verdict": "acceptee"}
    assert _section(lignes, "format") == {
        "lignes": 29,
        "lignes_crlf": 0,
        "lignes_utf8": 0,
        "lignes_latin1": 0,
        "longueur_hors_norme": 0,
        "sexe_invalide": 0,
        "lignes_diagnostiquees": 29,
    }
    assert _section(lignes, "non_ascii") == {}
    assert _section(lignes, "fichier")["nom"] == ESSAI.name


def test_memes_comptes_que_la_chaine(contexte: Contexte, table: pd.DataFrame) -> None:
    lignes = diagnostiquer(ESSAI, contexte)
    dates = _section(lignes, "dates")
    for qualite, n in table["qualite_naissance"].value_counts().items():
        assert dates[f"naissance_{qualite}"] == n
    for qualite, n in table["qualite_deces"].value_counts().items():
        assert dates[f"deces_{qualite}"] == n
    assert sum(v for k, v in dates.items() if k.startswith("naissance_")) == 29
    for colonne in ("regle_naissance", "regle_deces"):
        regles = _section(lignes, colonne)
        assert {k: v for k, v in regles.items() if v} == table[colonne].value_counts().to_dict()
    attendus = comptes(appliquer_oppositions(table, contexte.oppositions))
    obtenus = _section(lignes, "comptes")
    assert {k: v for k, v in obtenus.items() if k in attendus} == attendus
    assert {k: v for k, v in obtenus.items() if k not in attendus and not k.startswith("retenues") and v} == {}
    # CLAUDE.md : 25 personnes après doublon et exclusions, 24 avec les oppositions.
    assert (obtenus["retenues_avant_oppositions"], obtenus["retenues"]) == (25, 24)
    annees = _section(lignes, "annee_deces")
    assert annees == table["date_deces_brute"].str[:4].value_counts().to_dict()


def test_sans_oppositions(referentiel: Referentiel) -> None:
    lignes = diagnostiquer(ESSAI, Contexte(referentiel, zones_ancrees=None, oppositions=None))
    obtenus = _section(lignes, "comptes")
    assert obtenus["retenues"] == obtenus["retenues_avant_oppositions"] == 25
    assert "opposition" not in obtenus
    assert _section(lignes, "contexte")["oppositions"] == "absentes"


# --- Fins de ligne et encodages : acceptés et comptés ----------------------------------


def test_crlf(tmp_path: Path, contexte: Contexte) -> None:
    lignes = diagnostiquer(_ecrire(tmp_path / "crlf.txt", _lignes_brutes(), b"\r\n"), contexte)
    assert _section(lignes, "lecture") == {"verdict": "acceptee"}
    assert _section(lignes, "format")["lignes_crlf"] == 29
    assert _detail(lignes, "format", "lignes_crlf") == "première ligne 1"
    assert _section(lignes, "format")["lignes_diagnostiquees"] == 29
    assert _comme_la_chaine(lignes) == _comme_la_chaine(diagnostiquer(ESSAI, contexte))


@pytest.mark.parametrize("encodage, cle", [("utf-8", "lignes_utf8"), ("latin-1", "lignes_latin1")])
def test_octets_non_ascii(tmp_path: Path, contexte: Contexte, encodage: str, cle: str) -> None:
    brutes = _lignes_brutes()
    texte = brutes[0].decode("ascii")
    # « É » dans le libellé de la commune (ligne 1) et dans le numéro d'acte (ligne 3), comme dans les vrais fichiers
    brutes[0] = (texte[:94] + "VILLEURBANNÉ" + texte[106:]).encode(encodage)
    texte = brutes[2].decode("ascii")
    brutes[2] = (texte[:175] + "É" + texte[176:]).encode(encodage)
    lignes = diagnostiquer(_ecrire(tmp_path / "accents.txt", brutes, b"\r\n"), contexte)
    assert _section(lignes, "lecture") == {"verdict": "acceptee"}
    format_ = _section(lignes, "format")
    autre = "lignes_latin1" if cle == "lignes_utf8" else "lignes_utf8"
    assert (format_[cle], format_[autre], format_["lignes_crlf"]) == (2, 0, 29)
    assert _detail(lignes, "format", cle) == "première ligne 1"
    assert format_["lignes_diagnostiquees"] == 29  # 198 caractères une fois décodées
    assert _section(lignes, "non_ascii") == {"commune_naissance": 1, "numero_acte": 1}
    assert _comme_la_chaine(lignes) == _comme_la_chaine(diagnostiquer(ESSAI, contexte))


# --- Lignes invalides : la lecture s'arrête, le diagnostic les écarte -------------------


def test_ligne_courte_et_sexe_inconnu(tmp_path: Path, contexte: Contexte) -> None:
    brutes = _lignes_brutes()
    brutes[4] = brutes[4][:100]
    brutes[6] = brutes[6][:80] + b"3" + brutes[6][81:]
    lignes = diagnostiquer(_ecrire(tmp_path / "abime.txt", brutes), contexte)
    assert _section(lignes, "lecture")["verdict"] == "refusee"
    assert _detail(lignes, "lecture", "verdict") == "ligne 5 : 100 caractères, attendu 176 à 198"
    format_ = _section(lignes, "format")
    assert (format_["longueur_hors_norme"], format_["sexe_invalide"], format_["lignes_diagnostiquees"]) == (1, 1, 27)
    assert _detail(lignes, "format", "longueur_hors_norme") == "première ligne 5"
    assert _detail(lignes, "format", "sexe_invalide") == "première ligne 7"
    assert sum(v for k, v in _section(lignes, "regle_naissance").items()) == 27


# --- Lieux inconnus, non renseignés, zones sans ancre ---------------------------------


def test_lieux_inconnus(tmp_path: Path, contexte: Contexte) -> None:
    brutes = _lignes_brutes()
    texte = brutes[15].decode("ascii")  # ligne 16 : Bordeaux → Bordeaux
    brutes[15] = (texte[:89] + "00000" + texte[94:162] + "00000" + texte[167:]).encode("ascii")
    lignes = diagnostiquer(_ecrire(tmp_path / "inconnus.txt", brutes), contexte)
    assert _section(lignes, "lieu_naissance_inconnu") == {"00000": 1}
    assert _detail(lignes, "lieu_naissance_inconnu", "00000") == "BORDEAUX | "
    assert _section(lignes, "lieu_deces_inconnu") == {"00000": 1}
    assert _section(lignes, "regle_naissance")["inconnu"] == 1
    assert _section(lignes, "regle_deces")["inconnu"] == 1


def test_lieu_de_deces_non_renseigne(tmp_path: Path, contexte: Contexte, table: pd.DataFrame) -> None:
    brutes = _lignes_brutes()
    texte = brutes[15].decode("ascii")  # ligne 16 : décès à Bordeaux
    brutes[15] = (texte[:162] + "     " + texte[167:]).encode("ascii")
    presentes = set(table["zone_naissance"]) | set(table["zone_deces"])
    ancrees = frozenset(presentes - {INCONNU, "PAYS:INCONNU"})
    lignes = diagnostiquer(_ecrire(tmp_path / "vide.txt", brutes), Contexte(contexte.referentiel, ancrees, None))
    assert _section(lignes, "regle_deces")["non_renseigne"] == 1
    assert _section(lignes, "regle_deces")["inconnu"] == 0
    assert _section(lignes, "lieu_deces_inconnu") == {}  # distinct d'INCONNU
    assert _section(lignes, "zone_deces_sans_ancre") == {NON_RENSEIGNE: 1}
    assert _section(lignes, "comptes")["retenues"] == 25  # compté parmi les personnes, jamais dessiné


def test_zones_sans_ancre(contexte: Contexte, table: pd.DataFrame) -> None:
    presentes = set(table["zone_naissance"]) | set(table["zone_deces"])
    ancrees = frozenset(presentes - {"PAYS:99139", "PAYS:99134", INCONNU, "PAYS:INCONNU"})
    lignes = diagnostiquer(ESSAI, Contexte(contexte.referentiel, zones_ancrees=ancrees, oppositions=None))
    assert _section(lignes, "zone_naissance_sans_ancre") == {"PAYS:99139": 1, "PAYS:INCONNU": 1}
    assert _section(lignes, "zone_deces_sans_ancre") == {"PAYS:99134": 1}


def test_sans_zones(contexte: Contexte) -> None:
    lignes = diagnostiquer(ESSAI, contexte)
    assert _section(lignes, "contexte")["zones"] == "absentes"
    assert _section(lignes, "zone_naissance_sans_ancre") == {}


# --- Rapport et commande ---------------------------------------------------------------


def test_aucun_nom_dans_les_rapports(tmp_path: Path, contexte: Contexte) -> None:
    brutes = _lignes_brutes()
    brutes[0] = brutes[0][:80] + b"3" + brutes[0][81:]  # ligne écartée : son contenu ne doit pas sortir
    for source in (ESSAI, _ecrire(tmp_path / "crlf.txt", brutes, b"\r\n")):
        rapport = tmp_path / f"{source.name}.csv"
        ecrire_rapport(diagnostiquer(source, contexte), rapport)
        texte = rapport.read_text(encoding="utf-8")
        assert "ESSAI" not in texte and "CAS " not in texte


def test_rapport_csv(tmp_path: Path, contexte: Contexte) -> None:
    rapport = tmp_path / "essai.csv"
    lignes = diagnostiquer(ESSAI, contexte)
    ecrire_rapport(lignes, rapport)
    assert b"\r" not in rapport.read_bytes()
    with open(rapport, encoding="utf-8", newline="") as fichier:
        relues = list(csv.reader(fichier))
    assert tuple(relues[0]) == ENTETE
    assert [tuple(r) for r in relues[1:]] == [tuple(str(v) for v in ligne) for ligne in lignes]


def test_robustesse_un_rapport_par_fichier_txt(tmp_path: Path, contexte: Contexte, monkeypatch: pytest.MonkeyPatch) -> None:
    bruts = tmp_path / "raw"
    bruts.mkdir()
    (bruts / "contours").mkdir()  # un dossier : ignoré
    (bruts / "notes.md").write_text("pas un fichier de décès", encoding="utf-8")
    (bruts / "deces.parquet").write_bytes(b"PAR1")  # la base complete part des fichiers bruts : ignoré
    (bruts / "deces-essai.txt").write_bytes(ESSAI.read_bytes())
    _ecrire(bruts / "deces-crlf.txt", _lignes_brutes(), b"\r\n")
    (bruts / "deces-illisible.txt").write_bytes(ESSAI.read_bytes())
    diagnostic = module_robustesse.diagnostiquer

    def diagnostiquer_ou_echouer(chemin: Path, contexte: Contexte) -> list[Ligne]:
        if chemin.name == "deces-illisible.txt":
            raise OSError("lecture impossible")
        return diagnostic(chemin, contexte)

    monkeypatch.setattr(module_robustesse, "diagnostiquer", diagnostiquer_ou_echouer)
    rapports = tmp_path / "rapports"
    resultats = robustesse(bruts, rapports, contexte)
    assert sorted(resultats) == ["deces-crlf.txt", "deces-essai.txt", "deces-illisible.txt"]
    assert sorted(p.name for p in rapports.iterdir()) == [f"{nom}.csv" for nom in sorted(resultats)]
    # un fichier illisible a son rapport, avec l'erreur, sans arrêter les autres
    assert _section(resultats["deces-illisible.txt"], "fichier")["erreur"] == "OSError"
    assert _section(resultats["deces-crlf.txt"], "lecture") == {"verdict": "acceptee"}


def test_commande_robustesse(tmp_path: Path) -> None:
    bruts = tmp_path / "raw"
    bruts.mkdir()
    (bruts / "deces-essai.txt").write_bytes(ESSAI.read_bytes())
    rapports = tmp_path / "rapports"
    main(["robustesse", "--dossier", str(bruts), "--rapports", str(rapports),
          "--zones", str(tmp_path / "absent.geojson"), "--oppositions", str(OPPOSITIONS)])
    with open(rapports / "deces-essai.txt.csv", encoding="utf-8", newline="") as fichier:
        lignes = {(r["section"], r["cle"]): r["valeur"] for r in csv.DictReader(fichier)}
    assert lignes[("lecture", "verdict")] == "acceptee"
    assert lignes[("comptes", "retenues")] == "24"
    assert lignes[("contexte", "zones")] == "absentes"
