"""Empreintes des référentiels : chaque fichier tiers est figé octet pour octet.

Les chiffres de contrôle et les règles ont été établis avec ces versions-là.
Avant de changer l'empreinte de communes.json, lancer python scripts/verifier_communes.py
(voir docs/regression.md) : les règles 3 et 4 des lieux supposent sa structure.
Les sources des contours ont leur empreinte dans pipeline/contours.py ; leurs cas sont
sautés si elles ne sont pas téléchargées (python scripts/telecharger_contours.py).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from pipeline.contours import SOURCES, empreinte

RACINE = Path(__file__).resolve().parent.parent
CONTOURS = RACINE / "data" / "raw" / "contours"

FIGES = [
    # @etalab/decoupage-administratif 6.1.0, package/data/communes.json
    ("data/ref/communes.json", "6cafec09b4e127d08edc47f366b28261bee70cca323fbfcb957dd169fcad9284"),
    # COG 2026 de l'Insee, pays et territoires étrangers, CRLF compris
    ("data/ref/v_pays_territoire_2026.csv", "0dd9d1e83cfba3229b77444747fab0bba7d0ac1acec0442e8e5123c72fa1502d"),
    # Leaflet 1.9.4, tel que publié sur npm
    ("web/lib/leaflet/leaflet.js", "db49d009c841f5ca34a888c96511ae936fd9f5533e90d8b2c4d57596f4e5641a"),
    ("web/lib/leaflet/leaflet.css", "a7837102824184820dfa198d1ebcd109ff6d0ff9a2672a074b9a1b4d147d04c6"),
] + [(f"data/raw/contours/{source.fichier}", source.sha256) for source in SOURCES]


@pytest.mark.parametrize("chemin, sha256", FIGES, ids=[Path(c).name for c, _ in FIGES])
def test_empreinte(chemin: str, sha256: str) -> None:
    fichier = RACINE / chemin
    if chemin.startswith("data/raw/contours/") and not fichier.exists():
        pytest.skip("contours absents de data/raw/contours/ : python scripts/telecharger_contours.py")
    assert empreinte(fichier) == sha256, f"{chemin} a changé : les chiffres de contrôle ne valent plus"
