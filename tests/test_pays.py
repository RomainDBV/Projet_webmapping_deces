"""Règle des pays (pipeline.pays) : code pays INSEE → ISO3, d'après le COG 2026.

Le fichier v_pays_territoire_2026.csv est figé par son empreinte (test_referentiels.py).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from pipeline.pays import Pays, iso3_de_zone, lire_pays

REF = Path(__file__).resolve().parent.parent / "data" / "ref"


@pytest.fixture(scope="module")
def pays() -> dict[str, Pays]:
    return lire_pays(REF / "v_pays_territoire_2026.csv")


@pytest.mark.parametrize(
    "zone, iso3",
    [
        pytest.param("PAYS:99352", "DZA", id="l8 Algérie : cas simple"),
        pytest.param("PAYS:99139", "PRT", id="l18 Portugal : libellé du pays vide"),
        pytest.param("PAYS:99243", "VNM", id="l9 et l25 Viet Nam : zone d'arrivée des cas spéciaux"),
        pytest.param("PAYS:99430", "GRL", id="Groenland : un territoire a son propre ISO3"),
        pytest.param("PAYS:99157", None, id="Kosovo : pas d'ISO3 dans le COG, d'où la table de secours"),
        pytest.param("PAYS:INCONNU", None, id="l26 pays inconnu : aucun ISO3"),
    ],
)
def test_iso3(pays: dict[str, Pays], zone: str, iso3: str | None) -> None:
    assert iso3_de_zone(zone, pays) == iso3
    if zone == "PAYS:99430":
        assert pays["99430"].rattachement == "99101"  # rattaché au Danemark
