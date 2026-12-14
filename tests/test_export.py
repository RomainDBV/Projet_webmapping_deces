"""Tests de pipeline.export : écriture puis relecture identiques, contenu du JSON."""

from __future__ import annotations

import csv
import json
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from pipeline.export import Export, ecrire, relire
from pipeline.paquets import index_mois, regrouper

FIXTURES = Path(__file__).resolve().parent / "fixtures"
COMPTES = {"doublon": 1, "annee_inconnue": 1, "date_invalide": 1, "naissance_apres_deces": 1}


def _paquets(pas_naissance: int, pas_deces: int) -> pd.DataFrame:
    with open(FIXTURES / "attendus.csv", encoding="utf-8", newline="") as f:
        retenues = [a for a in csv.DictReader(f) if a["exclusion"] == "" and a["doublon"] == "non"]
    personnes = pd.DataFrame(
        {
            "zone_naissance": [a["zone_naissance"] for a in retenues],
            "zone_deces": [a["zone_deces"] for a in retenues],
            "mois_naissance": [index_mois(date.fromisoformat(a["date_naissance"])) for a in retenues],
            "mois_deces": [index_mois(date.fromisoformat(a["date_deces"])) for a in retenues],
            "sexe": [int(a["sexe"]) for a in retenues],
        }
    )
    return regrouper(personnes, pas_naissance, pas_deces)


@pytest.mark.parametrize("maille", [(1, 1), (60, 12)])
def test_ecriture_puis_relecture_identiques(tmp_path: Path, maille: tuple[int, int]) -> None:
    export = Export(_paquets(*maille), *maille, COMPTES)
    chemin = tmp_path / "paquets.json"
    ecrire(export, chemin)
    relu = relire(chemin)
    pd.testing.assert_frame_equal(relu.paquets, export.paquets)
    assert (relu.pas_naissance, relu.pas_deces) == maille
    assert relu.comptes == COMPTES


def test_ecriture_reproductible(tmp_path: Path) -> None:
    export = Export(_paquets(1, 1), 1, 1, COMPTES)
    ecrire(export, tmp_path / "a.json")
    ecrire(export, tmp_path / "b.json")
    assert (tmp_path / "a.json").read_bytes() == (tmp_path / "b.json").read_bytes()


def test_contenu_du_json(tmp_path: Path) -> None:
    chemin = tmp_path / "sous_dossier" / "paquets.json"
    ecrire(Export(_paquets(60, 12), 60, 12, COMPTES), chemin)
    donnees = json.loads(chemin.read_text(encoding="utf-8"))
    assert set(donnees) == {"version", "maille", "comptes", "zones", "colonnes", "paquets"}
    assert donnees["version"] == 1
    assert donnees["maille"] == {"naissance": 60, "deces": 12}
    assert donnees["colonnes"] == [
        "zone_naissance",
        "zone_deces",
        "periode_naissance",
        "periode_deces",
        "sexe",
        "poids",
    ]
    assert donnees["zones"] == sorted(set(donnees["zones"]))
    assert len(donnees["paquets"]) == 23
    assert all(len(p) == 6 and all(isinstance(v, int) for v in p) for p in donnees["paquets"])
    assert sum(p[5] for p in donnees["paquets"]) == 25
    lyon_marseille = [p for p in donnees["paquets"] if p[5] == 3]
    assert [donnees["zones"][lyon_marseille[0][0]], donnees["zones"][lyon_marseille[0][1]]] == ["DEP:69", "DEP:13"]


def test_colonne_en_trop_refusee(tmp_path: Path) -> None:
    paquets = _paquets(1, 1).assign(empreinte="x")
    with pytest.raises(ValueError, match="empreinte"):
        ecrire(Export(paquets, 1, 1, {}), tmp_path / "paquets.json")


def test_colonne_manquante_refusee(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="poids"):
        ecrire(Export(_paquets(1, 1).drop(columns="poids"), 1, 1, {}), tmp_path / "paquets.json")


@pytest.mark.parametrize("version", [99, None])
def test_version_inconnue_refusee(tmp_path: Path, version: int | None) -> None:
    chemin = tmp_path / "paquets.json"
    ecrire(Export(_paquets(1, 1), 1, 1, {}), chemin)
    donnees = json.loads(chemin.read_text(encoding="utf-8"))
    if version is None:
        del donnees["version"]
    else:
        donnees["version"] = version
    chemin.write_text(json.dumps(donnees), encoding="utf-8")
    with pytest.raises(ValueError, match="version"):
        relire(chemin)
