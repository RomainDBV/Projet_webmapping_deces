"""Règles des contours et des ancres (pipeline.contours), sur des zones fabriquées.

Les vraies sources sont figées par leur empreinte (test_referentiels.py) ; leurs chiffres
(zones, ancres, Crimée…) sont vérifiés par la régression (test_regression.py).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from shapely.geometry import MultiPolygon, Point, Polygon, box, mapping, shape

from pipeline.contours import (
    ANCRE_CALCULEE,
    ANCRE_MANUELLE,
    COUPURES_SUD,
    AncreManuelle,
    Entite,
    Secours,
    Transfert,
    ancre,
    avec_ancre_manuelle,
    construire_entites,
    depuis_mercator,
    ecrire_zones,
    vers_geojson,
    TOLERANCE_FRONTIERE,
    vers_mercator,
)
from pipeline.pays import Pays

U = Polygon([(0, 0), (10, 0), (10, 10), (8, 10), (8, 2), (2, 2), (2, 10), (0, 10)])
BANDE = Polygon([(0, 0.00001), (1, 0.00001), (1, 0.00009), (0, 0.00009)])  # 0,00008° de large


def _centroide_mercator(forme: Polygon) -> tuple[float, float]:
    centre = vers_mercator(forme).centroid
    return tuple(round(c, 4) for c in depuis_mercator(centre.x, centre.y))


@pytest.mark.parametrize(
    "forme, verifier",
    [
        pytest.param(box(0, 40, 10, 60), lambda a, f: a == _centroide_mercator(f) and 50 < a[1] < 52,
                     id="rectangle : centroïde en Web Mercator (le nord étiré), arrondi à 4 décimales"),
        pytest.param(U, lambda a, f: not f.contains(f.centroid) and f.contains(Point(a)),
                     id="U : centroïde dehors, polylabel le remplace"),
        pytest.param(box(0, 0, 10, 10).difference(box(3, 3, 7, 7)), lambda a, f: f.contains(Point(a)),
                     id="trou : centroïde dans le trou, remplacé"),
        pytest.param(BANDE, lambda a, f: f.contains(Point(a)) and not f.contains(Point(round(f.centroid.x, 4), round(f.centroid.y, 4))),
                     id="bande très fine : le centroïde arrondi sort, 7 décimales"),
        pytest.param(MultiPolygon([box(0, 75, 20, 85), box(0, 0, 10, 10)]), lambda a, f: box(0, 0, 10, 10).contains(Point(a)),
                     id="multipolygone : le plus grand en surface réelle, pas en degrés carrés"),
        pytest.param(box(-180, -90, 180, -60), lambda a, f: -85.06 < a[1] < -60,
                     id="zone qui touche le pôle : latitudes bornées à ±85,05°"),
    ],
)
def test_ancre_calculee(forme: Polygon, verifier) -> None:
    assert verifier(ancre(forme), forme)


def _departement(code: str, nom: str, geometrie: Polygon) -> dict:
    return {"type": "Feature", "properties": {"code": code, "nom": nom}, "geometry": mapping(geometrie)}


def _pays_ne(adm0: str, iso3: str, nom: str, geometrie: Polygon, souverainete: str = "XX1") -> dict:
    proprietes = {"ADM0_A3": adm0, "ISO_A3_EH": iso3, "NAME_FR": nom, "SOV_A3": souverainete}
    return {"type": "Feature", "properties": proprietes, "geometry": mapping(geometrie)}


TAAF = MultiPolygon([box(68.7, -49.7, 70.6, -48.7), box(136, -85, 142, -66)])  # Kerguelen, Terre Adélie
DEPARTEMENTS = [
    _departement("69", "Rhône", box(4.2, 45.5, 5.2, 46.3)),
    _departement("975", "Saint-Pierre-et-Miquelon", box(-56.4, 46.7, -56.1, 47.1)),
    _departement("2A", "Corse-du-Sud", box(8.5, 41.4, 9.5, 42.4)),
    _departement("984", "Terres australes et antarctiques françaises", TAAF),
]
NATURAL_EARTH = [
    _pays_ne("AAA", "AAA", "Pays A", box(10, 10, 20, 20)),
    _pays_ne("BB1", "BBB", "Pays B", box(30, 0, 40, 10)),
    _pays_ne("BB2", "BBB", "Île de B", box(45, 0, 46, 1)),
    _pays_ne("ESP", "ESP", "Espagne", box(-9, 36, 3, 43)),
    _pays_ne("KOS", "-99", "Kosovo", box(20, 42, 21, 43)),
    _pays_ne("KOR", "KOR", "Corée du Sud", box(126, 34, 129, 38)),
    # loin de l'Espagne : sans départements à cet endroit, cette France ne serait qu'un trou à reprendre
    _pays_ne("FRA", "FRA", "France", box(-5, 44, 8, 51), souverainete="FR1"),
    _pays_ne("SPM", "SPM", "Saint-Pierre-et-Miquelon", box(-56.4, 46.7, -56.1, 47.1), souverainete="FR1"),
    _pays_ne("SOL", "-99", "Somaliland", box(43, 8, 48, 11)),
    _pays_ne("GRL", "GRL", "Groenland", box(-55, 60, -20, 80)),
    _pays_ne("SDS", "SSD", "Soudan du Sud", box(24, 4, 35, 12)),  # ADM0_A3 et ISO3 diffèrent
]
PAYS = {
    p.code: p
    for p in [
        Pays("99001", "Pays A", "AAA", None),
        Pays("99002", "Pays B", "BBB", None),
        Pays("99003", "Pays sans contour", "ZZZ", None),
        Pays("99100", "France", "FRA", None),
        Pays("99134", "Espagne", "ESP", None),
        Pays("99313", "Territoires espagnols en Afrique du Nord", "ESP", "99134"),
        Pays("99157", "Kosovo", None, None),
        Pays("99239", "Corée du Sud", "KOR", None),
        Pays("99425", "Territoires britanniques dans les Antilles et Bermudes", None, "99132"),
        Pays("99159", "Territoires norvégiens en Atlantique Nord", None, "99103"),
        Pays("99430", "Groenland", "GRL", "99101"),
        Pays("99349", "Soudan du Sud", "SSD", None),
    ]
}
SECOURS = {"PAYS:99157": Secours("KOS", "Kosovo"), "PAYS:99237": Secours("KOR", "Corée")}
MANUELLES = {
    "PAYS:99425": AncreManuelle((-64.62, 18.43), "Territoires britanniques dans les Antilles"),
    "COM:984": AncreManuelle((69.5, -49.2), "Kerguelen"),
}


PRESQU_ILE = box(33, 44.5, 36, 46)  # touche le continent de U sur son bord nord
CONTINENT_R = box(37, 45, 60, 60)
CONTINENT_U = box(22, 46, 37, 52)
RUSSIE_UKRAINE = [
    _pays_ne("RRR", "RRR", "Pays R", MultiPolygon([CONTINENT_R, PRESQU_ILE])),
    _pays_ne("UUU", "UUU", "Pays U", CONTINENT_U),
]
CRIMEE = Transfert("RRR", "UUU", (34.1, 44.95), "Presqu'île")



@pytest.fixture(scope="module")
def fabriquees() -> list[Entite]:
    return construire_entites(DEPARTEMENTS, NATURAL_EARTH, PAYS, SECOURS, MANUELLES)


def _par_zone(entites: list[Entite]) -> dict[str, Entite]:
    return {e.zone: e for e in entites if e.zone is not None}


def test_ancre_manuelle(fabriquees: list[Entite]) -> None:
    zones = _par_zone(fabriquees)
    # sans ancre manuelle : ancre calculée, pour un pays comme pour un département
    for zone in ("PAYS:99001", "DEP:69"):
        assert (zones[zone].ancre, zones[zone].source_ancre) == (ancre(zones[zone].geometrie), ANCRE_CALCULEE)
    # avec ancre manuelle : elle passe avant le centroïde, le contour et le nom de la source restent
    assert (zones["COM:984"].ancre, zones["COM:984"].source_ancre) == ((69.5, -49.2), ANCRE_MANUELLE)
    assert zones["COM:984"].nom == "Terres australes et antarctiques françaises"
    # zone sans contour : l'ancre manuelle la crée
    antilles = zones["PAYS:99425"]
    assert (antilles.geometrie, antilles.ancre) == (None, (-64.62, 18.43))
    # ancre hors du contour : refus
    rhone = Entite("DEP:69", "Rhône", box(4.2, 45.5, 5.2, 46.3), (4.7, 45.9))
    with pytest.raises(ValueError, match="DEP:69"):
        avec_ancre_manuelle(rhone, "DEP:69", AncreManuelle((2.35, 48.85), "Paris"))


def test_transfert() -> None:
    """Le polygone qui contient le point passe de RRR à UUU : la presqu'île change de zone."""
    pays = {"99123": Pays("99123", "Pays R", "RRR", None), "99155": Pays("99155", "Pays U", "UUU", None)}
    zones = _par_zone(construire_entites([], RUSSIE_UKRAINE, pays, {}, {}, [CRIMEE]))
    assert zones["PAYS:99155"].geometrie.equals(CONTINENT_U.union(PRESQU_ILE))
    assert zones["PAYS:99123"].geometrie.equals(CONTINENT_R)


def test_frontieres_avec_la_france() -> None:
    """Les voisins s'arrêtent aux départements : ce qui les recouvre est retiré, les trous de frontière
    (moins de TOLERANCE_FRONTIERE) sont repris par le voisin qui les touche, ceux de la côte deviennent mer."""
    assert TOLERANCE_FRONTIERE == 0.1
    departement = box(0, 0, 10, 10)
    natural_earth = [
        _pays_ne("FRA", "FRA", "France", MultiPolygon([box(0, 0, 10.05, 10), box(2, 10, 4, 10.5)]), souverainete="FR1"),
        _pays_ne("EST", "EST", "Voisin à l'est", box(10.05, 0, 20, 10)),  # trou de 0,05° : repris
        _pays_ne("OUE", "OUE", "Voisin à l'ouest", box(-5, 0, 0.5, 10)),  # déborde de 0,5° : retiré
        _pays_ne("ILE", "ILE", "Île au nord", box(2.5, 10.55, 3.5, 11)),  # proche du trou côtier sans le toucher
    ]
    entites = construire_entites([_departement("01", "Ain", departement)], natural_earth, {}, {}, {})
    fond = {e.nom: e.geometrie for e in entites if e.zone is None}
    assert fond["Voisin à l'est"].equals(box(10, 0, 20, 10))
    assert fond["Voisin à l'ouest"].equals(box(-5, 0, 0, 10))
    assert fond["Île au nord"].equals(box(2.5, 10.55, 3.5, 11))
    assert _par_zone(entites)["DEP:01"].geometrie.equals(departement)
    assert all(g.intersection(departement).area == 0 for g in fond.values())


def test_secours(fabriquees: list[Entite]) -> None:
    zones = _par_zone(fabriquees)
    # entité libre : la zone prend son contour (Kosovo)
    assert zones["PAYS:99157"].geometrie.equals(box(20, 42, 21, 43))
    assert zones["PAYS:99157"].ancre == ancre(box(20, 42, 21, 43))
    # entité déjà prise par la Corée du Sud : la Corée d'avant la partition n'en prend que l'ancre
    assert zones["PAYS:99237"].geometrie is None
    assert zones["PAYS:99237"].ancre == zones["PAYS:99239"].ancre


def test_jointure_iso3(fabriquees: list[Entite]) -> None:
    zones = _par_zone(fabriquees)
    # deux entités de même ISO3 : union
    assert zones["PAYS:99002"].geometrie.equals(MultiPolygon([box(30, 0, 40, 10), box(45, 0, 46, 1)]))
    # ISO3 partagé : le contour va au code sans pays de rattachement
    assert zones["PAYS:99134"].geometrie.equals(box(-9, 36, 3, 43)) and "PAYS:99313" not in zones
    # ISO3 absent de Natural Earth, ou pas d'ISO3 : pas de zone
    assert "PAYS:99003" not in zones and "PAYS:99159" not in zones


def test_france_par_ses_departements(fabriquees: list[Entite]) -> None:
    zones = _par_zone(fabriquees)
    assert "PAYS:99100" not in zones
    assert zones["COM:975"].geometrie.equals(box(-56.4, 46.7, -56.1, 47.1))  # Etalab, pas Natural Earth
    assert [e.nom for e in fabriquees if e.zone is None] == ["Somaliland"]  # le reste part en fond


def test_coupure_terres_australes(fabriquees: list[Entite]) -> None:
    assert COUPURES_SUD == {"COM:984": -60}
    taaf = _par_zone(fabriquees)["COM:984"]
    assert taaf.geometrie.equals(box(68.7, -49.7, 70.6, -48.7))  # Kerguelen, sans la Terre Adélie
    assert taaf.geometrie.contains(Point(taaf.ancre))


def test_geojson(fabriquees: list[Entite], tmp_path: Path) -> None:
    chemin = tmp_path / "web" / "zones.geojson"
    ecrire_zones(fabriquees, chemin)
    octets = chemin.read_bytes()
    assert b"\r" not in octets and octets.endswith(b"\n")
    collection = json.loads(octets.decode("utf-8"))
    assert collection == json.loads(json.dumps(vers_geojson(fabriquees)))
    entites = collection["features"]
    assert [e["properties"]["zone"] for e in entites][-1] is None  # les zones, puis le fond
    assert all(set(e["properties"]) == {"zone", "nom", "ancre"} for e in entites)
    par_zone = {e["properties"]["zone"]: e for e in entites}
    assert par_zone["PAYS:99425"]["geometry"] is None and par_zone["PAYS:99425"]["properties"]["ancre"] == [-64.62, 18.43]
    for entite in entites:  # coordonnées calées au millième
        if entite["geometry"] is not None:
            for x, y in shape(entite["geometry"]).envelope.exterior.coords:
                assert (round(x, 3), round(y, 3)) == (x, y)
