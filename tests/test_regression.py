"""Régression : la chaîne entière sur le vrai fichier de novembre 2026, comparée aux chiffres de contrôle.

Seul test qui lit le vrai fichier INSEE. Il lance preparer, exporter (liste d'oppositions vide :
les chiffres de contrôle sont pris avant oppositions) et contours dans un dossier temporaire,
range tous les chiffres dans un dictionnaire et le compare d'un bloc à ATTENDU : en cas d'écart,
pytest montre toutes les clés fausses à la fois. Sauté si le fichier brut ou les sources des
contours manquent.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import pytest
from shapely.geometry import Point, shape

from pipeline.contours import SOURCES
from pipeline.export import relire
from pipeline.lecture import Format
from pipeline.pays import iso3_de_zone, lire_pays
from pipeline.principal import comptes, contours, exporter, lire_personnes, personnes_retenues, preparer

RACINE = Path(__file__).resolve().parent.parent
FICHIER = RACINE / "data" / "raw" / "deces-2026-m11.txt"
REF = RACINE / "data" / "ref"
CONTOURS = RACINE / "data" / "raw" / "contours"

ATTENDU = {
    "longueurs des lignes": {198: 55_249},
    "format": Format(lignes=55_249, crlf=0, utf8=0, latin1=0),
    "dates de naissance": {"complete": 54_967, "mois_impute": 265, "jour_impute": 17},
    "dates de décès": {"complete": 55_248, "jour_impute": 1},
    "comptes à part": {"doublon": 2},  # aucune exclusion
    "personnes retenues": 55_247,
    # 6 952 en pays et 982 en cas spéciaux avant la ligne 99143 → Chypre de cas_speciaux.csv
    "règle du lieu de naissance": {"code_actuel": 44_043, "pays": 6_951, "ancien_code": 3_260, "cas_special": 983, "prefixe": 12},
    "zones de naissance, 4 premières": [("DEP:75", 2_989), ("DEP:59", 2_367), ("PAYS:99352", 1_959), ("DEP:62", 1_573)],
    "zones de décès, 4 premières": [("DEP:59", 2_002), ("DEP:13", 1_687), ("DEP:75", 1_459), ("DEP:33", 1_291)],
    "paquets (1, 1) et (60, 12)": (51_714, 24_827),
    "somme des poids (1, 1) et (60, 12)": (55_247, 55_247),
    # Kosovo et Corée d'avant la partition : table de secours ; Antilles britanniques : ancre manuelle
    "zones pays du mois sans ISO3": ["PAYS:99157", "PAYS:99237", "PAYS:99425", "PAYS:INCONNU"],
    "zones du mois sans ancre": ["PAYS:INCONNU"],
    # Gibraltar et Antilles britanniques : ancre manuelle ; Corée : ancre de la Corée du Sud
    "zones du mois sans contour": ["PAYS:99133", "PAYS:99237", "PAYS:99425"],
    "zones.geojson : françaises, collectivités, pays, fond": (110, 8, 216, 21),
    "zones sans contour": ["DEP:20", "PAYS:99133", "PAYS:99237", "PAYS:99425", "PAYS:99432", "PAYS:99505"],
    # France ; territoires sans ISO3 ni ancre ; ISO3 partagés (ESP, PRT…) ; Bonaire et voisines, absentes du 1:50m.
    # Les Comores, Maurice, Monaco, le Cap-Vert (1:50m) et la Norvège (ISO_A3_EH) n'y sont pas.
    "pays du COG sans zone": ["99100", "99159", "99161", "99162", "99265", "99313", "99319", "99363", "99427",
                              "99443", "99446", "99447", "99519", "99522"],
    "ancres hors de leur contour": [],
    "géométries invalides": [],
    "Simferopol, Sébastopol, Kertch": ["PAYS:99155"] * 3,  # la Crimée en Ukraine
}


@pytest.mark.skipif(not FICHIER.exists(), reason=f"{FICHIER.name} absent de data/raw/")
@pytest.mark.skipif(
    not all((CONTOURS / s.fichier).exists() for s in SOURCES),
    reason="contours absents de data/raw/contours/ : python scripts/telecharger_contours.py",
)
def test_chiffres_de_controle_novembre(tmp_path: Path) -> None:
    personnes_parquet, zones_geojson = tmp_path / "personnes.parquet", tmp_path / "zones.geojson"
    sans_oppositions = tmp_path / "oppositions.csv"
    sans_oppositions.write_text("date_deces,code_lieu_deces,numero_acte\n", encoding="utf-8", newline="\n")
    format_ = Format()
    preparer(FICHIER, personnes_parquet, format_=format_)
    exports = [exporter(personnes_parquet, sans_oppositions, tmp_path / f"{n}x{d}.json", n, d) for n, d in [(1, 1), (60, 12)]]
    contours(CONTOURS, zones_geojson)

    table = lire_personnes(personnes_parquet)
    export = relire(tmp_path / "1x1.json")
    entites = json.loads(zones_geojson.read_text(encoding="utf-8"))["features"]
    zones = {e["properties"]["zone"]: e for e in entites if e["properties"]["zone"]}
    formes = {z: shape(e["geometry"]) for z, e in zones.items() if e["geometry"]}
    du_mois = set(export.paquets["zone_naissance"]) | set(export.paquets["zone_deces"])
    pays = lire_pays(REF / "v_pays_territoire_2026.csv")
    with open(FICHIER, "rb") as f:
        longueurs = Counter(len(ligne.removesuffix(b"\n")) for ligne in f)

    def effectifs(colonne: str) -> dict[str, int]:
        return {str(k): int(v) for k, v in table[colonne].value_counts().items()}

    def premieres(colonne: str) -> list[tuple[str, int]]:
        return [(str(k), int(v)) for k, v in table[colonne].value_counts().head(4).items()]

    def zone_de(lon: float, lat: float) -> list[str]:
        return [z for z, forme in formes.items() if forme.contains(Point(lon, lat))]

    obtenu = {
        "longueurs des lignes": dict(longueurs),
        "format": format_,
        "dates de naissance": effectifs("qualite_naissance"),
        "dates de décès": effectifs("qualite_deces"),
        "comptes à part": comptes(table),
        "personnes retenues": len(personnes_retenues(table)),
        "règle du lieu de naissance": effectifs("regle_naissance"),
        "zones de naissance, 4 premières": premieres("zone_naissance"),
        "zones de décès, 4 premières": premieres("zone_deces"),
        "paquets (1, 1) et (60, 12)": tuple(len(e.paquets) for e in exports),
        "somme des poids (1, 1) et (60, 12)": tuple(int(e.paquets["poids"].sum()) for e in exports),
        "zones pays du mois sans ISO3": sorted(z for z in du_mois if z.startswith("PAYS:") and iso3_de_zone(z, pays) is None),
        "zones du mois sans ancre": sorted(z for z in du_mois if z not in zones or zones[z]["properties"]["ancre"] is None),
        "zones du mois sans contour": sorted(z for z in du_mois & set(zones) if z not in formes),
        "zones.geojson : françaises, collectivités, pays, fond": (
            sum(not z.startswith("PAYS:") for z in zones),
            sum(z.startswith("COM:") for z in zones),
            sum(z.startswith("PAYS:") for z in zones),
            sum(e["properties"]["zone"] is None for e in entites),
        ),
        "zones sans contour": sorted(set(zones) - set(formes)),
        "pays du COG sans zone": sorted(code for code in pays if f"PAYS:{code}" not in zones),
        "ancres hors de leur contour": sorted(z for z, f in formes.items() if not f.contains(Point(zones[z]["properties"]["ancre"]))),
        "géométries invalides": sorted(str(e["properties"]["nom"]) for e in entites if e["geometry"] and not shape(e["geometry"]).is_valid),
        "Simferopol, Sébastopol, Kertch": [z for ville in [(34.10, 44.95), (33.52, 44.60), (36.47, 45.35)] for z in zone_de(*ville)],
    }
    assert obtenu == ATTENDU
