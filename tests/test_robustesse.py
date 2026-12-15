"""Diagnostic de robustesse (pipeline.robustesse), sur le fichier d'essai et une variante abîmée.

Sur un fichier que la lecture accepte, le diagnostic doit retrouver les comptes de la chaîne.
Sur un fichier abîmé, il compte tout au lieu de s'arrêter.
"""

from __future__ import annotations

import csv
from pathlib import Path

import pandas as pd

from pipeline.lecture import lire_fichier
from pipeline.lieux import INCONNU, NON_RENSEIGNE, charger_referentiel
from pipeline.oppositions import lire_oppositions
from pipeline.principal import appliquer_oppositions, comptes, construire_table, main
from pipeline.robustesse import ENTETE, Contexte, Ligne, diagnostiquer, ecrire_rapport

RACINE = Path(__file__).resolve().parent.parent
FIXTURES = RACINE / "tests" / "fixtures"
ESSAI = FIXTURES / "deces_synthetique.txt"
OPPOSITIONS = FIXTURES / "oppositions_synthetique.csv"
REF = RACINE / "data" / "ref"


def _section(lignes: list[Ligne], section: str) -> dict[str, object]:
    return {ligne.cle: ligne.valeur for ligne in lignes if ligne.section == section}


def test_memes_comptes_que_la_chaine(tmp_path: Path) -> None:
    referentiel = charger_referentiel(REF / "communes.json", REF / "cas_speciaux.csv")
    table = construire_table(lire_fichier(ESSAI), referentiel)
    presentes = set(table["zone_naissance"]) | set(table["zone_deces"])
    ancrees = frozenset(presentes - {INCONNU, NON_RENSEIGNE, "PAYS:INCONNU", "PAYS:99134"})
    oppositions = lire_oppositions(OPPOSITIONS)
    lignes = diagnostiquer(ESSAI, Contexte(referentiel, zones_ancrees=ancrees, oppositions=oppositions))

    assert _section(lignes, "lecture") == {"verdict": "acceptee"}
    assert _section(lignes, "format")["lignes_diagnostiquees"] == 37
    dates = _section(lignes, "dates")
    for qualite, n in table["qualite_naissance"].value_counts().items():
        assert dates[f"naissance_{qualite}"] == n
    for colonne in ("regle_naissance", "regle_deces"):
        regles = _section(lignes, colonne)
        assert {k: v for k, v in regles.items() if v} == table[colonne].value_counts().to_dict()
    obtenus = _section(lignes, "comptes")
    attendus = comptes(appliquer_oppositions(table, oppositions))
    assert {k: v for k, v in obtenus.items() if v and not k.startswith("retenues")} == attendus
    assert (obtenus["retenues_avant_oppositions"], obtenus["retenues"]) == (31, 30)
    assert obtenus["age_improbable"] == 1  # l37, 136 ans au décès
    assert _section(lignes, "annee_deces") == table["date_deces_brute"].str[:4].value_counts().to_dict()
    # l31 : lieux inconnus, avec le libellé de naissance (vide ici) ; l30 : NON_RENSEIGNE, distinct d'INCONNU
    assert _section(lignes, "lieu_naissance_inconnu") == {"": 1}
    assert _section(lignes, "lieu_deces_inconnu") == {"-   -": 1}
    assert _section(lignes, "zone_deces_sans_ancre") == {INCONNU: 1, NON_RENSEIGNE: 1, "PAYS:99134": 1}

    rapport = tmp_path / "essai.csv"
    ecrire_rapport(lignes, rapport)
    assert b"\r" not in rapport.read_bytes() and not rapport.read_bytes().startswith(b"\xef\xbb\xbf")
    with open(rapport, encoding="utf-8", newline="") as fichier:
        relues = list(csv.reader(fichier))
    assert tuple(relues[0]) == ENTETE
    assert [tuple(r) for r in relues[1:]] == [tuple(str(v) for v in ligne) for ligne in lignes]


def _abimer() -> bytes:
    """CRLF partout, l14 en UTF-8, l5 en Latin-1, l3 coupée à 100 caractères, l7 de sexe 3."""
    lignes = ESSAI.read_text(encoding="ascii").splitlines()
    brutes = [ligne.encode("ascii") for ligne in lignes]
    brutes[13] = (lignes[13][:94] + "ROSENDAËL".ljust(30) + lignes[13][124:]).encode("utf-8")
    brutes[4] = (lignes[4][:94] + "AJACCIÖ".ljust(30) + lignes[4][124:]).encode("latin-1")
    brutes[2] = brutes[2][:100]
    brutes[6] = brutes[6][:80] + b"3" + brutes[6][81:]
    return b"".join(b + b"\r\n" for b in brutes)


def test_fichier_abime(tmp_path: Path) -> None:
    bruts = tmp_path / "raw"
    bruts.mkdir()
    (bruts / "deces-essai.txt").write_bytes(ESSAI.read_bytes())
    (bruts / "deces-abime.txt").write_bytes(_abimer())
    (bruts / "deces.parquet").write_bytes(b"PAR1")  # la base complète part des fichiers bruts : ignoré
    rapports = tmp_path / "rapports"
    main(["robustesse", "--dossier", str(bruts), "--rapports", str(rapports),
          "--zones", str(tmp_path / "absent.geojson"), "--oppositions", str(OPPOSITIONS)])
    assert sorted(p.name for p in rapports.iterdir()) == ["deces-abime.txt.csv", "deces-essai.txt.csv"]

    def lire(nom: str) -> dict[tuple[str, str], tuple[str, str]]:
        with open(rapports / f"{nom}.csv", encoding="utf-8", newline="") as fichier:
            return {(r["section"], r["cle"]): (r["valeur"], r["detail"]) for r in csv.DictReader(fichier)}

    sain = lire("deces-essai.txt")
    assert sain[("lecture", "verdict")][0] == "acceptee" and sain[("comptes", "retenues")][0] == "30"
    abime = lire("deces-abime.txt")
    assert abime[("lecture", "verdict")] == ("refusee", "ligne 3 : 100 caractères, attendu 176 à 198")
    format_ = {cle: valeur for (section, cle), (valeur, _) in abime.items() if section == "format"}
    assert format_ == {"lignes": "37", "lignes_crlf": "37", "lignes_utf8": "1", "lignes_latin1": "1",
                       "longueur_hors_norme": "1", "sexe_invalide": "1", "lignes_diagnostiquees": "35"}
    assert abime[("format", "sexe_invalide")][1] == "première ligne 7"
    assert {cle for (section, cle) in abime if section == "non_ascii"} == {"commune_naissance"}
