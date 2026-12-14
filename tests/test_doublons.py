"""Tests de pipeline.doublons."""

from __future__ import annotations

import csv
from pathlib import Path

from pipeline.doublons import marquer_doublons
from pipeline.lecture import lire_fichier

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def test_fichier_essai_seule_la_ligne_19_est_un_doublon() -> None:
    enregistrements = list(lire_fichier(FIXTURES / "deces_synthetique.txt"))
    with open(FIXTURES / "attendus.csv", encoding="utf-8", newline="") as f:
        attendus = [a["doublon"] == "oui" for a in csv.DictReader(f)]
    assert marquer_doublons(e.empreinte for e in enregistrements) == attendus


def test_la_premiere_occurrence_est_gardee() -> None:
    assert marquer_doublons([b"a", b"b", b"a", b"a", b"c", b"b"]) == [False, False, True, True, False, True]


def test_sans_doublon() -> None:
    assert marquer_doublons([b"a", b"b"]) == [False, False]


def test_vide() -> None:
    assert marquer_doublons([]) == []
