"""Règles de l'export (pipeline.export) : le JSON publié pour le site."""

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


def test_json_du_fichier_essai(tmp_path: Path) -> None:
    chemin = tmp_path / "sous_dossier" / "paquets.json"
    ecrire(Export(_paquets(60, 12), 60, 12, COMPTES), chemin)
    donnees = json.loads(chemin.read_text(encoding="utf-8"))
    assert set(donnees) == {"version", "maille", "comptes", "zones", "colonnes", "paquets"}
    assert (donnees["version"], donnees["maille"], donnees["comptes"]) == (1, {"naissance": 60, "deces": 12}, COMPTES)
    assert donnees["colonnes"] == ["zone_naissance", "zone_deces", "periode_naissance", "periode_deces", "sexe", "poids"]
    assert donnees["zones"] == sorted(set(donnees["zones"]))
    assert all(len(p) == 6 and all(isinstance(v, int) for v in p) for p in donnees["paquets"])
    assert (len(donnees["paquets"]), sum(p[5] for p in donnees["paquets"])) == (29, 31)
    # exportées, jamais dessinées : les zones sans ancre sortent aussi
    assert {"INCONNU", "NON_RENSEIGNE", "PAYS:INCONNU"} <= set(donnees["zones"])
    # seules ces colonnes sortent : c'est ce qui garde le numéro d'acte et l'empreinte hors du JSON
    with pytest.raises(ValueError, match="numero_acte"):
        ecrire(Export(_paquets(1, 1).assign(numero_acte="1"), 1, 1, {}), tmp_path / "refuse.json")


def test_aller_retour_reproductible(tmp_path: Path) -> None:
    export = Export(_paquets(1, 1), 1, 1, COMPTES)
    ecrire(export, tmp_path / "a.json")
    relu = relire(tmp_path / "a.json")
    pd.testing.assert_frame_equal(relu.paquets, export.paquets)
    assert (relu.pas_naissance, relu.pas_deces, relu.comptes) == (1, 1, COMPTES)
    ecrire(relu, tmp_path / "b.json")
    assert (tmp_path / "a.json").read_bytes() == (tmp_path / "b.json").read_bytes()
