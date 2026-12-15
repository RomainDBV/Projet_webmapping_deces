"""La chaîne (pipeline.principal) sur le fichier d'essai : assemblage des briques, oppositions
appliquées à l'export, refus qui protègent les décisions, et aucun nom dans les sorties.
"""

from __future__ import annotations

import csv
import shutil
from pathlib import Path

import pandas as pd
import pytest

from pipeline.contours import SOURCES
from pipeline.export import relire
from pipeline.lecture import lire_fichier
from pipeline.lieux import charger_referentiel
from pipeline.principal import COLONNES_TABLE, construire_table, contours, exporter, lire_personnes, main, preparer

RACINE = Path(__file__).resolve().parent.parent
FIXTURES = RACINE / "tests" / "fixtures"
REF = RACINE / "data" / "ref"
ESSAI = FIXTURES / "deces_synthetique.txt"
OPPOSITIONS = FIXTURES / "oppositions_synthetique.csv"
COMPTES = {"doublon": 2, "annee_inconnue": 1, "date_invalide": 1, "naissance_apres_deces": 1, "age_improbable": 1}


def _vide(dossier: Path) -> Path:
    chemin = dossier / "oppositions_vides.csv"
    chemin.write_text("date_deces,code_lieu_deces,numero_acte\n", encoding="utf-8", newline="\n")
    return chemin


def test_table_conforme_aux_attendus() -> None:
    """Les briques assemblées : chaque colonne d'attendus.csv, ligne par ligne."""
    table = construire_table(lire_fichier(ESSAI), charger_referentiel(REF / "communes.json", REF / "cas_speciaux.csv"))
    with open(FIXTURES / "attendus.csv", encoding="utf-8", newline="") as f:
        attendus = [{k: v for k, v in a.items() if k != "cas"} for a in csv.DictReader(f)]
    obtenus = [
        {
            "ligne": str(r.ligne),
            "sexe": str(r.sexe),
            "date_naissance": r.date_naissance.isoformat() if r.date_naissance else "",
            "qualite_naissance": r.qualite_naissance,
            "date_deces": r.date_deces.isoformat() if r.date_deces else "",
            "qualite_deces": r.qualite_deces,
            "zone_naissance": r.zone_naissance,
            "regle_naissance": r.regle_naissance,
            "zone_deces": r.zone_deces,
            "exclusion": r.exclusion if isinstance(r.exclusion, str) else "",
            "doublon": "oui" if r.doublon else "non",
        }
        for r in table.itertuples()
    ]
    assert obtenus == attendus


def test_oppositions_a_l_export(tmp_path: Path) -> None:
    """Le Parquet est écrit avant les oppositions : une nouvelle liste ne demande pas de relire le brut."""
    brut = tmp_path / "deces.txt"
    shutil.copy(ESSAI, brut)
    personnes = tmp_path / "personnes.parquet"
    main(["preparer", "--brut", str(brut), "--personnes", str(personnes)])
    brut.unlink()
    ligne_2 = lire_personnes(personnes).set_index("ligne").loc[2]
    assert (ligne_2.date_deces_brute, ligne_2.code_lieu_deces, ligne_2.numero_acte) == ("20261103", "75115", "000000002")

    sans = exporter(personnes, _vide(tmp_path), tmp_path / "a.json", 1, 1)
    assert (sans.paquets["poids"].sum(), sans.comptes) == (31, COMPTES)
    sortie = tmp_path / "b.json"
    main(["exporter", "--personnes", str(personnes), "--oppositions", str(OPPOSITIONS),
          "--sortie", str(sortie), "--maille", "60", "12"])
    avec = relire(sortie)
    assert (avec.paquets["poids"].sum(), avec.comptes) == (30, {**COMPTES, "opposition": 1})
    # l'opposition passe avant les motifs de dates : la ligne 22 (née après sa mort) en opposition
    liste = tmp_path / "ligne_22.csv"
    liste.write_text("date_deces,code_lieu_deces,numero_acte\n20261110,69266,22\n", encoding="utf-8", newline="\n")
    comptes_22 = exporter(personnes, liste, tmp_path / "c.json", 1, 1).comptes
    assert comptes_22 == {"doublon": 2, "opposition": 1, "annee_inconnue": 1, "date_invalide": 1, "age_improbable": 1}


def test_exporter_exige_les_oppositions(tmp_path: Path) -> None:
    """Sans liste d'oppositions, des décès en opposition seraient publiés : refus."""
    personnes = tmp_path / "personnes.parquet"
    preparer(ESSAI, personnes)
    sortie = tmp_path / "paquets.json"
    with pytest.raises(FileNotFoundError, match="telecharger_oppositions"):
        exporter(personnes, tmp_path / "absent.csv", sortie, 1, 1)
    assert not sortie.exists()


def test_une_table_mal_formee_arrete_la_chaine(tmp_path: Path) -> None:
    """Une faute de frappe dans cas_speciaux.csv arrête preparer, avant toute écriture."""
    cas = tmp_path / "cas_speciaux.csv"
    texte = (REF / "cas_speciaux.csv").read_text(encoding="utf-8")
    cas.write_text(texte.replace("PAYS:99109", "PAYS:9910", 1), encoding="utf-8", newline="\n")
    personnes = tmp_path / "personnes.parquet"
    with pytest.raises(ValueError, match="PAYS:9910"):
        preparer(ESSAI, personnes, chemin_cas_speciaux=cas)
    assert not personnes.exists()


@pytest.mark.parametrize(
    "contenu, erreur, motif",
    [
        pytest.param(None, FileNotFoundError, "telecharger_contours", id="source absente"),
        pytest.param(b"{}", ValueError, "empreinte", id="source modifiée : l'empreinte a changé"),
    ],
)
def test_contours_refuse_une_source(tmp_path: Path, contenu: bytes | None, erreur: type, motif: str) -> None:
    if contenu is not None:
        for source in SOURCES:
            (tmp_path / source.fichier).write_bytes(contenu)
    sortie = tmp_path / "zones.geojson"
    with pytest.raises(erreur, match=motif):
        contours(tmp_path, sortie)
    assert not sortie.exists()


def test_aucun_nom_ni_empreinte(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Ni nom ni empreinte dans le Parquet, le JSON, les rapports et les messages des commandes."""
    personnes, sortie, rapports = tmp_path / "personnes.parquet", tmp_path / "paquets.json", tmp_path / "rapports"
    bruts = tmp_path / "raw"
    bruts.mkdir()
    shutil.copy(ESSAI, bruts / "deces-essai.txt")
    main(["preparer", "--brut", str(ESSAI), "--personnes", str(personnes)])
    main(["exporter", "--personnes", str(personnes), "--oppositions", str(OPPOSITIONS), "--sortie", str(sortie)])
    main(["robustesse", "--dossier", str(bruts), "--rapports", str(rapports),
          "--zones", str(tmp_path / "absent.geojson"), "--oppositions", str(OPPOSITIONS)])
    messages = capsys.readouterr()

    table = pd.read_parquet(personnes)
    assert tuple(table.columns) == COLONNES_TABLE and not {"nom", "empreinte"} & set(table.columns)
    assert not any(table[c].astype(str).str.contains("ESSAI").any() for c in table.columns)
    empreintes = [e.empreinte for e in lire_fichier(ESSAI)]
    sorties = [personnes.read_bytes(), sortie.read_bytes(), *(p.read_bytes() for p in rapports.iterdir()),
               (messages.out + messages.err).encode("utf-8")]
    for octets in sorties:
        assert b"ESSAI" not in octets and b"CAS 0" not in octets
        assert not any(e in octets or e.hex().encode() in octets for e in empreintes)
    # le numéro d'acte reste dans le Parquet local, jamais dans le JSON
    assert "000000002" in set(table["numero_acte"]) and b"numero_acte" not in sortie.read_bytes()
