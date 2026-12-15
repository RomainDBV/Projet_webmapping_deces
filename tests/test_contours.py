"""Contours et ancres des zones.

Tests synthétiques d'abord, puis tests sur les sources réelles (data/raw/contours/),
sautés si elles sont absentes : python scripts/telecharger_contours.py.
"""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path

import pytest
import shapely
from shapely.geometry import MultiPolygon, Point, Polygon, box, mapping, shape

from pipeline.contours import (
    ANCRE_CALCULEE,
    ANCRE_CAPITALE,
    ANCRE_MANUELLE,
    SOURCE_DEPARTEMENTS,
    SOURCE_PAYS,
    SOURCE_VILLES,
    AncreManuelle,
    Capitale,
    Entite,
    Secours,
    ancre,
    avec_ancre_manuelle,
    capitale_de,
    charger_entites,
    construire_entites,
    couper_au_sud,
    depuis_mercator,
    ecrire_zones,
    empreinte,
    lire_ancres_manuelles,
    lire_capitales,
    lire_secours,
    plus_grand_polygone,
    reduire,
    vers_geojson,
    vers_mercator,
)
from pipeline.lieux import lire_communes, zone_du_departement
from pipeline.pays import Pays, lire_pays

RACINE = Path(__file__).resolve().parent.parent
REF = RACINE / "data" / "ref"
SOURCES = RACINE / "data" / "raw" / "contours"


# --- Ancres ------------------------------------------------------------------------------

U = Polygon([(0, 0), (10, 0), (10, 10), (8, 10), (8, 2), (2, 2), (2, 10), (0, 10)])


def test_le_centroide_d_un_u_tombe_dehors_mais_pas_l_ancre() -> None:
    assert not U.contains(U.centroid)
    assert U.contains(Point(ancre(U)))


def test_aller_retour_web_mercator() -> None:
    for lon, lat in [(2.35, 48.85), (-64.62, 18.43), (179.9, -45.0), (0.0, 0.0)]:
        x, y = vers_mercator(Point(lon, lat)).coords[0]
        assert depuis_mercator(x, y) == pytest.approx((lon, lat), abs=1e-9)


def test_web_mercator_borne_les_latitudes() -> None:
    x, y = vers_mercator(Point(0, -90)).coords[0]
    assert math.isfinite(y)
    assert depuis_mercator(x, y)[1] == pytest.approx(-85.051129, abs=1e-6)


def test_ancre_d_une_zone_qui_touche_le_pole() -> None:
    lon, lat = ancre(box(-180, -90, 180, -60))
    assert -85.06 < lat < -60


def test_le_plus_grand_polygone_selon_la_surface_reelle() -> None:
    equateur = box(0, 0, 10, 10)  # 100 degrés carrés
    grand_nord = box(0, 75, 20, 85)  # 200 degrés carrés, mais bien plus petit en réalité
    assert plus_grand_polygone(MultiPolygon([grand_nord, equateur])).equals(equateur)
    assert plus_grand_polygone(equateur).equals(equateur)


def test_l_ancre_d_un_multipolygone_est_sur_sa_plus_grande_partie() -> None:
    continent, ile = box(0, 0, 10, 10), box(50, 50, 51, 51)
    assert continent.contains(Point(ancre(MultiPolygon([ile, continent]))))


def test_l_ancre_est_arrondie() -> None:
    lon, lat = ancre(box(2.2241, 48.8155, 2.4699, 48.9022))
    assert (round(lon, 4), round(lat, 4)) == (lon, lat)


def test_reduire_arrondit_les_coordonnees_au_millieme() -> None:
    reduite = reduire(box(2.35123456, 48.85678912, 2.4, 48.9))
    for x, y in reduite.exterior.coords:
        assert (round(x, 3), round(y, 3)) == (x, y)
    assert reduite.is_valid
    assert "2.351," in json.dumps(mapping(reduite))


# --- Tables de secours et d'ancres manuelles ------------------------------------------


def _csv(chemin: Path, lignes: list[str]) -> Path:
    chemin.write_text("\n".join(lignes) + "\n", encoding="utf-8", newline="\n")
    return chemin


ENTETE_SECOURS = "zone,adm0_a3,nom,motif,statut"
ENTETE_ANCRES = "zone,longitude,latitude,nom,motif,statut"


def test_lire_secours(tmp_path: Path) -> None:
    chemin = _csv(tmp_path / "s.csv", [ENTETE_SECOURS, "PAYS:99157,KOS,Kosovo,raison,verifie"])
    assert lire_secours(chemin) == {"PAYS:99157": Secours("KOS", "Kosovo")}


@pytest.mark.parametrize(
    "lignes",
    [
        ["zone,adm0,nom,motif,statut", "PAYS:99157,KOS,Kosovo,raison,verifie"],
        [ENTETE_SECOURS, "KOSOVO,KOS,Kosovo,raison,verifie"],
        [ENTETE_SECOURS, "INCONNU,KOS,Kosovo,raison,verifie"],
        [ENTETE_SECOURS, "PAYS:INCONNU,KOS,Kosovo,raison,verifie"],
        [ENTETE_SECOURS, "DEP:69,KOS,Kosovo,raison,verifie"],
        [ENTETE_SECOURS, "PAYS:99157,KO,Kosovo,raison,verifie"],
        [ENTETE_SECOURS, "PAYS:99157,KOS,Kosovo,raison,peut-etre"],
        [ENTETE_SECOURS, "PAYS:99157,KOS,Kosovo,raison,verifie", "PAYS:99157,SRB,Kosovo,raison,verifie"],
    ],
    ids=["entete", "zone", "inconnu", "pays_inconnu", "departement", "adm0", "statut", "double"],
)
def test_secours_mal_forme(tmp_path: Path, lignes: list[str]) -> None:
    with pytest.raises(ValueError):
        lire_secours(_csv(tmp_path / "s.csv", lignes))


def test_lire_ancres_manuelles(tmp_path: Path) -> None:
    chemin = _csv(tmp_path / "a.csv", [ENTETE_ANCRES, "PAYS:99425,-64.62,18.43,Antilles,raison,verifie"])
    assert lire_ancres_manuelles(chemin) == {"PAYS:99425": AncreManuelle((-64.62, 18.43), "Antilles")}


@pytest.mark.parametrize(
    "ligne",
    [
        "PAYS:99425,-200,18.43,Antilles,raison,verifie",
        "PAYS:99425,-64.62,91,Antilles,raison,verifie",
        "PAYS:99425,ouest,18.43,Antilles,raison,verifie",
        "PAYS:INCONNU,-64.62,18.43,Antilles,raison,verifie",
        "INCONNU,-64.62,18.43,Antilles,raison,verifie",
        "NON_RENSEIGNE,-64.62,18.43,Antilles,raison,verifie",
        "PAYS:99425,-64.62,18.43,Antilles,raison,",
    ],
    ids=["longitude", "latitude", "nombre", "pays_inconnu", "inconnu", "non_renseigne", "statut"],
)
def test_ancre_manuelle_mal_formee(tmp_path: Path, ligne: str) -> None:
    with pytest.raises(ValueError):
        lire_ancres_manuelles(_csv(tmp_path / "a.csv", [ENTETE_ANCRES, ligne]))


def test_ancre_manuelle_d_une_collectivite(tmp_path: Path) -> None:
    chemin = _csv(tmp_path / "a.csv", [ENTETE_ANCRES, "COM:984,69.13,-49.32,Kerguelen,raison,verifie"])
    assert lire_ancres_manuelles(chemin) == {"COM:984": AncreManuelle((69.13, -49.32), "Kerguelen")}


def test_couper_au_sud() -> None:
    coupee = couper_au_sud(MultiPolygon([box(68, -50, 70, -48), box(136, -85, 142, -66), box(40, -23, 41, -22)]), -60)
    assert coupee.equals(MultiPolygon([box(68, -50, 70, -48), box(40, -23, 41, -22)]))
    assert couper_au_sud(box(0, -70, 10, -50), -60).equals(box(0, -60, 10, -50))


# --- Construction des zones, sur des entités fabriquées --------------------------------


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
    _pays_ne("FRA", "FRA", "France", box(-5, 42, 8, 51), souverainete="FR1"),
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


def _ville(nom: str, adm0: str, classe: str, lon: float, lat: float, capalt: int = 0, adm0cap: int = 1, pop: int = 1000) -> dict:
    proprietes = {"NAME": nom, "ADM0_A3": adm0, "FEATURECLA": classe, "CAPALT": capalt, "ADM0CAP": adm0cap, "POP_MAX": pop}
    return {"type": "Feature", "properties": proprietes, "geometry": {"type": "Point", "coordinates": [lon, lat]}}


CAPITALE, REGION, ALT = "Admin-0 capital", "Admin-0 region capital", "Admin-0 capital alt"
VILLES = [
    _ville("Ville A", "AAA", CAPITALE, 12.0, 12.0),
    _ville("Madrid", "ESP", CAPITALE, -3.7038, 40.4168),
    _ville("Pristina", "KOS", CAPITALE, 20.5, 42.6),
    _ville("Séoul", "KOR", CAPITALE, 127.0, 37.5),
    _ville("Paris", "FRA", CAPITALE, 2.3522, 48.8566),
    _ville("Nuuk", "GRL", REGION, -51.7216, 64.1836, adm0cap=0),
    _ville("Sisimiut", "GRL", "Populated place", -53.67, 66.94, adm0cap=0),
    _ville("Juba", "SSD", CAPITALE, 31.58, 4.83, adm0cap=0),
]


@pytest.fixture(scope="module")
def fabriquees() -> list[Entite]:
    return construire_entites(DEPARTEMENTS, NATURAL_EARTH, PAYS, SECOURS, MANUELLES, lire_capitales(VILLES))


def _par_zone(entites: list[Entite]) -> dict[str, Entite]:
    return {e.zone: e for e in entites if e.zone is not None}


def test_zones_construites(fabriquees: list[Entite]) -> None:
    assert list(_par_zone(fabriquees)) == [
        "COM:975",
        "COM:984",
        "DEP:2A",
        "DEP:69",
        "PAYS:99001",
        "PAYS:99002",
        "PAYS:99134",
        "PAYS:99157",
        "PAYS:99237",
        "PAYS:99239",
        "PAYS:99349",
        "PAYS:99425",
        "PAYS:99430",
    ]


# --- Capitales --------------------------------------------------------------------------


def test_capitale_d_etat_avant_capitale_de_territoire() -> None:
    villes = [_ville("Région", "XXX", REGION, 1, 1, pop=10**7), _ville("Capitale", "XXX", CAPITALE, 2, 2)]
    assert lire_capitales(villes)["XXX"] == Capitale("Capitale", (2, 2), CAPITALE)


@pytest.mark.parametrize(
    "villes, attendue",
    [
        ([_ville("Yamoussoukro", "CIV", CAPITALE, -5.27, 6.82, capalt=1), _ville("Abidjan", "CIV", CAPITALE, -4.02, 5.32)], "Abidjan"),
        ([_ville("Rangoun", "MMR", CAPITALE, 96.2, 16.8, adm0cap=0, pop=10**7), _ville("Naypyidaw", "MMR", CAPITALE, 96.1, 19.8)], "Naypyidaw"),
        ([_ville("Sucre", "BOL", CAPITALE, -65.26, -19.04, pop=224_838), _ville("La Paz", "BOL", CAPITALE, -68.15, -16.5, pop=1_590_000)], "La Paz"),
    ],
    ids=["capitale_principale", "adm0cap", "population"],
)
def test_choix_entre_plusieurs_capitales(villes: list[dict], attendue: str) -> None:
    assert next(iter(lire_capitales(villes).values())).nom == attendue
    assert lire_capitales(list(reversed(villes))) == lire_capitales(villes)


def test_les_autres_lieux_ne_sont_pas_des_capitales() -> None:
    villes = [_ville("Sisimiut", "GRL", "Populated place", 0, 0), _ville("Lyon", "FRA", "Admin-1 capital", 0, 0), _ville("Bir Lehlou", "SAH", ALT, 0, 0)]
    assert lire_capitales(villes) == {}


def test_capitale_arrondie_depuis_le_point() -> None:
    assert lire_capitales([_ville("Alger", "DZA", CAPITALE, 3.04860712, 36.76501129)])["DZA"].ancre == (3.0486, 36.765)


def test_capitale_de_preferer_la_classe_puis_l_ordre_des_codes() -> None:
    capitales = {"A": Capitale("a", (0, 0), REGION), "B": Capitale("b", (1, 1), CAPITALE), "C": Capitale("c", (2, 2), CAPITALE)}
    assert capitale_de(["A", "B", "C"], capitales).nom == "b"
    assert capitale_de(["C", "B"], capitales).nom == "c"
    assert capitale_de(["X", None], capitales) is None


def test_un_pays_prend_sa_capitale(fabriquees: list[Entite]) -> None:
    zones = _par_zone(fabriquees)
    assert (zones["PAYS:99001"].ancre, zones["PAYS:99001"].source_ancre) == ((12.0, 12.0), ANCRE_CAPITALE)
    assert zones["PAYS:99134"].ancre == (-3.7038, 40.4168)
    assert zones["PAYS:99430"].ancre == (-51.7216, 64.1836)  # capitale de territoire
    assert zones["PAYS:99349"].ancre == (31.58, 4.83)  # trouvée sous l'ISO3, pas sous l'ADM0_A3


def test_sans_capitale_l_ancre_est_calculee(fabriquees: list[Entite]) -> None:
    b = _par_zone(fabriquees)["PAYS:99002"]
    assert b.source_ancre == ANCRE_CALCULEE
    assert box(30, 0, 40, 10).contains(Point(b.ancre))


def test_les_zones_francaises_gardent_polylabel(fabriquees: list[Entite]) -> None:
    rhone = _par_zone(fabriquees)["DEP:69"]
    assert rhone.source_ancre == ANCRE_CALCULEE
    assert rhone.ancre == ancre(rhone.geometrie)


def test_secours_prend_la_capitale(fabriquees: list[Entite]) -> None:
    zones = _par_zone(fabriquees)
    assert zones["PAYS:99157"].ancre == (20.5, 42.6)
    assert zones["PAYS:99237"].ancre == zones["PAYS:99239"].ancre == (127.0, 37.5)


def test_l_ancre_manuelle_passe_avant_la_capitale() -> None:
    manuelles = {"PAYS:99134": AncreManuelle((-4.0, 41.0), "Espagne")}
    espagne = _par_zone(construire_entites([], NATURAL_EARTH, PAYS, {}, manuelles, lire_capitales(VILLES)))["PAYS:99134"]
    assert (espagne.ancre, espagne.source_ancre) == ((-4.0, 41.0), ANCRE_MANUELLE)


def test_le_fond_vient_apres_les_zones(fabriquees: list[Entite]) -> None:
    assert [e.zone for e in fabriquees][-1:] == [None]
    assert [e.nom for e in fabriquees if e.zone is None] == ["Somaliland"]


def test_departements_et_collectivites(fabriquees: list[Entite]) -> None:
    zones = _par_zone(fabriquees)
    assert zones["DEP:69"].nom == "Rhône"
    assert zones["COM:975"].geometrie.equals(box(-56.4, 46.7, -56.1, 47.1))


def test_jointure_sur_l_iso3_avec_union(fabriquees: list[Entite]) -> None:
    b = _par_zone(fabriquees)["PAYS:99002"]
    assert b.nom == "Pays B"
    assert b.geometrie.equals(MultiPolygon([box(30, 0, 40, 10), box(45, 0, 46, 1)]))
    assert box(30, 0, 40, 10).contains(Point(b.ancre))


def test_iso3_partage_le_contour_va_au_pays_sans_rattachement(fabriquees: list[Entite]) -> None:
    zones = _par_zone(fabriquees)
    assert zones["PAYS:99134"].geometrie.equals(box(-9, 36, 3, 43))
    assert "PAYS:99313" not in zones


def test_les_entites_francaises_de_natural_earth_sont_ecartees(fabriquees: list[Entite]) -> None:
    assert "PAYS:99100" not in _par_zone(fabriquees)
    assert {"France", "Saint-Pierre-et-Miquelon"}.isdisjoint(e.nom for e in fabriquees if e.zone is None)


def test_secours_sur_une_entite_libre_donne_le_contour(fabriquees: list[Entite]) -> None:
    kosovo = _par_zone(fabriquees)["PAYS:99157"]
    assert kosovo.nom == "Kosovo"
    assert kosovo.geometrie.equals(box(20, 42, 21, 43))
    assert kosovo.geometrie.contains(Point(kosovo.ancre))


def test_secours_sur_une_entite_prise_ne_donne_que_l_ancre(fabriquees: list[Entite]) -> None:
    zones = _par_zone(fabriquees)
    assert zones["PAYS:99237"].geometrie is None
    assert zones["PAYS:99237"].nom == "Corée"
    assert zones["PAYS:99237"].ancre == zones["PAYS:99239"].ancre


def test_ancre_manuelle_sans_contour(fabriquees: list[Entite]) -> None:
    antilles = _par_zone(fabriquees)["PAYS:99425"]
    assert antilles.geometrie is None
    assert antilles.ancre == (-64.62, 18.43)
    assert antilles.nom == "Territoires britanniques dans les Antilles"


def test_ancre_manuelle_d_une_zone_avec_contour(fabriquees: list[Entite]) -> None:
    taaf = _par_zone(fabriquees)["COM:984"]
    assert taaf.ancre == (69.5, -49.2)
    assert taaf.nom == "Terres australes et antarctiques françaises"  # le nom de la source reste
    assert taaf.geometrie is not None


def test_coupure_des_terres_australes(fabriquees: list[Entite]) -> None:
    taaf = _par_zone(fabriquees)["COM:984"]
    assert taaf.geometrie.equals(box(68.7, -49.7, 70.6, -48.7))
    assert taaf.geometrie.bounds[1] >= -60


def test_ancre_manuelle_hors_du_contour() -> None:
    entite = Entite("DEP:69", "Rhône", box(4.2, 45.5, 5.2, 46.3), (4.7, 45.9))
    with pytest.raises(ValueError, match="DEP:69"):
        avec_ancre_manuelle(entite, "DEP:69", AncreManuelle((2.35, 48.85), "Paris"))


def test_ancre_manuelle_d_une_zone_absente() -> None:
    assert avec_ancre_manuelle(None, "PAYS:99425", AncreManuelle((-64.62, 18.43), "Antilles")) == Entite(
        "PAYS:99425", "Antilles", None, (-64.62, 18.43), ANCRE_MANUELLE
    )


def test_sans_contour_ni_secours_pas_de_zone(fabriquees: list[Entite]) -> None:
    zones = _par_zone(fabriquees)
    assert "PAYS:99003" not in zones  # ISO3 absent de Natural Earth
    assert "PAYS:99159" not in zones  # sans ISO3


def test_secours_vers_une_entite_absente() -> None:
    with pytest.raises(ValueError, match="XYZ"):
        construire_entites([], NATURAL_EARTH, PAYS, {"PAYS:99157": Secours("XYZ", "Kosovo")}, {})


def test_secours_vers_une_entite_francaise() -> None:
    with pytest.raises(ValueError, match="FRA"):
        construire_entites([], NATURAL_EARTH, PAYS, {"PAYS:99157": Secours("FRA", "Kosovo")}, {})


def test_secours_et_ancre_manuelle_pour_la_meme_zone() -> None:
    manuelles = {"PAYS:99157": AncreManuelle((20.5, 42.5), "Kosovo")}
    kosovo = _par_zone(construire_entites([], NATURAL_EARTH, PAYS, SECOURS, manuelles))["PAYS:99157"]
    assert kosovo.geometrie.equals(box(20, 42, 21, 43))
    assert kosovo.ancre == (20.5, 42.5)


def test_departement_mal_forme() -> None:
    with pytest.raises(ValueError, match="985"):  # 985 n'est ni un département ni une collectivité
        construire_entites([_departement("985", "Ailleurs", box(0, 0, 1, 1))], [], {}, {}, {})


def test_zone_en_double() -> None:
    with pytest.raises(ValueError, match="DEP:69"):
        construire_entites(DEPARTEMENTS + DEPARTEMENTS[:1], [], {}, {}, {})


# --- GeoJSON ---------------------------------------------------------------------------


def test_vers_geojson(fabriquees: list[Entite]) -> None:
    collection = vers_geojson(fabriquees)
    assert collection["type"] == "FeatureCollection"
    assert len(collection["features"]) == len(fabriquees)
    for entite in collection["features"]:
        assert set(entite["properties"]) == {"zone", "nom", "ancre"}
    par_zone = {e["properties"]["zone"]: e for e in collection["features"]}
    assert par_zone["PAYS:99425"]["geometry"] is None
    assert par_zone["PAYS:99425"]["properties"]["ancre"] == [-64.62, 18.43]
    assert par_zone[None]["properties"]["ancre"] is None
    assert shape(par_zone["DEP:69"]["geometry"]).equals(box(4.2, 45.5, 5.2, 46.3))


def test_ecrire_zones(fabriquees: list[Entite], tmp_path: Path) -> None:
    chemin = tmp_path / "web" / "zones.geojson"
    ecrire_zones(fabriquees, chemin)
    octets = chemin.read_bytes()
    assert b"\r" not in octets and octets.endswith(b"\n")
    assert json.loads(octets.decode("utf-8")) == json.loads(json.dumps(vers_geojson(fabriquees)))


# --- Tables réelles de data/ref ------------------------------------------------------


def test_table_de_secours_reelle() -> None:
    assert lire_secours(REF / "secours_natural_earth.csv") == {
        "PAYS:99157": Secours("KOS", "Kosovo"),
        "PAYS:99237": Secours("KOR", "Corée"),
    }


def test_ancres_manuelles_reelles() -> None:
    ancres = lire_ancres_manuelles(REF / "ancres_manuelles.csv")
    assert set(ancres) == {"COM:984", "PAYS:99133", "PAYS:99261", "PAYS:99425", "PAYS:99432"}
    assert ancres["COM:984"].ancre == (69.13, -49.32)  # Kerguelen
    lon, lat = ancres["PAYS:99425"].ancre
    assert -90 < lon < -59 and 10 < lat < 33  # Caraïbes et Bermudes
    assert ancres["PAYS:99133"].ancre == (-5.35, 36.14)  # Gibraltar
    assert ancres["PAYS:99261"].ancre == (35.2062, 31.9029)  # Ramallah
    assert ancres["PAYS:99432"].ancre == (-66.13, 18.44)  # San Juan (Porto Rico)


def test_statuts_des_tables_reelles() -> None:
    statuts = {}
    for nom in ("secours_natural_earth.csv", "ancres_manuelles.csv"):
        with open(REF / nom, encoding="utf-8", newline="") as fichier:
            statuts.update({ligne["zone"]: ligne["statut"] for ligne in csv.DictReader(fichier)})
    # tous décidés par Romain
    assert statuts == {
        "PAYS:99157": "verifie",
        "PAYS:99237": "verifie",
        "PAYS:99425": "verifie",
        "PAYS:99133": "verifie",
        "PAYS:99261": "verifie",
        "PAYS:99432": "verifie",
        "COM:984": "verifie",
    }


def test_pourquoi_ces_zones_sont_en_secours_ou_en_ancre_manuelle() -> None:
    pays = lire_pays(REF / "v_pays_territoire_2026.csv")
    assert pays["99157"].iso3 is None  # Kosovo
    assert "99237" not in pays  # Corée d'avant la partition
    assert pays["99239"].iso3 == "KOR"
    assert pays["99425"].iso3 is None
    assert pays["99432"].iso3 is None  # territoires des États-Unis en Amérique
    assert pays["99133"].iso3 == "GIB"
    assert pays["99261"].iso3 == "PSE"  # Palestine : Ramallah plutôt que Gaza, que donne la règle des capitales


# --- Sources réelles ------------------------------------------------------------------

DEPARTEMENTS_REELS = SOURCES / SOURCE_DEPARTEMENTS.fichier
PAYS_REELS = SOURCES / SOURCE_PAYS.fichier
VILLES_REELLES = SOURCES / SOURCE_VILLES.fichier
sources_reelles = pytest.mark.skipif(
    not (DEPARTEMENTS_REELS.exists() and PAYS_REELS.exists() and VILLES_REELLES.exists()),
    reason="contours absents de data/raw/contours/ : python scripts/telecharger_contours.py",
)


@pytest.fixture(scope="module")
def reelles() -> list[Entite]:
    return charger_entites(
        DEPARTEMENTS_REELS,
        PAYS_REELS,
        VILLES_REELLES,
        REF / "v_pays_territoire_2026.csv",
        REF / "secours_natural_earth.csv",
        REF / "ancres_manuelles.csv",
    )


@pytest.fixture(scope="module")
def capitales_reelles() -> dict:
    return lire_capitales(json.loads(VILLES_REELLES.read_text(encoding="utf-8"))["features"])


@sources_reelles
def test_sources_figees() -> None:
    assert empreinte(DEPARTEMENTS_REELS) == SOURCE_DEPARTEMENTS.sha256
    assert empreinte(PAYS_REELS) == SOURCE_PAYS.sha256
    assert empreinte(VILLES_REELLES) == SOURCE_VILLES.sha256


@sources_reelles
def test_zones_francaises_reelles(reelles: list[Entite]) -> None:
    francaises = {e.zone for e in reelles if e.zone and not e.zone.startswith("PAYS:")}
    _, _, departements = lire_communes(REF / "communes.json")
    assert francaises == {zone_du_departement(d) for d in departements}
    assert len(francaises) == 109
    assert sum(z.startswith("COM:") for z in francaises) == 8


@sources_reelles
def test_chaque_ancre_est_dans_son_contour(reelles: list[Entite]) -> None:
    """Ancres calculées et manuelles dedans ; une capitale côtière peut tomber juste hors du trait 1:50m."""
    avec_contour = [e for e in reelles if e.zone and e.geometrie is not None]
    dehors = [e.zone for e in avec_contour if e.source_ancre != ANCRE_CAPITALE and not e.geometrie.contains(Point(e.ancre))]
    loin = [e.zone for e in avec_contour if e.source_ancre == ANCRE_CAPITALE and e.geometrie.distance(Point(e.ancre)) > 0.1]
    assert dehors == [] and loin == []


@sources_reelles
def test_contours_valides(reelles: list[Entite]) -> None:
    assert all(e.geometrie is None or (e.geometrie.is_valid and not e.geometrie.is_empty) for e in reelles)


@sources_reelles
@pytest.mark.parametrize("iso3", ["COM", "MUS", "MCO", "CPV"])
def test_les_petits_pays_absents_du_110m_ont_un_contour(reelles: list[Entite], iso3: str) -> None:
    code = next(p.code for p in lire_pays(REF / "v_pays_territoire_2026.csv").values() if p.iso3 == iso3)
    assert _par_zone(reelles)[f"PAYS:{code}"].geometrie is not None


@sources_reelles
def test_norvege_jointe_sur_iso_a3_eh(reelles: list[Entite]) -> None:
    norvege = _par_zone(reelles)["PAYS:99103"]
    lon, lat = norvege.ancre
    assert norvege.geometrie is not None
    assert 4 < lon < 32 and 57 < lat < 72  # sur le continent, pas au Svalbard


@sources_reelles
def test_australie_reunit_ses_trois_entites(reelles: list[Entite]) -> None:
    australie = _par_zone(reelles)["PAYS:99501"]
    lon, lat = australie.ancre
    assert australie.geometrie.contains(Point(105.65, -10.48))  # île Christmas
    assert 113 < lon < 154 and -39 < lat < -11


@sources_reelles
def test_kosovo_coree_antilles_gibraltar(reelles: list[Entite]) -> None:
    zones = _par_zone(reelles)
    kosovo = zones["PAYS:99157"]
    assert kosovo.geometrie is not None
    assert 20 < kosovo.ancre[0] < 21.8 and 41.8 < kosovo.ancre[1] < 43.3
    assert zones["PAYS:99237"].geometrie is None
    assert zones["PAYS:99237"].ancre == zones["PAYS:99239"].ancre
    assert zones["PAYS:99425"].geometrie is None and zones["PAYS:99425"].ancre == (-64.62, 18.43)
    assert zones["PAYS:99432"].geometrie is None and zones["PAYS:99432"].ancre == (-66.13, 18.44)
    assert zones["PAYS:99133"].geometrie is None and zones["PAYS:99133"].ancre == (-5.35, 36.14)


def _code(iso3: str) -> str:
    """Le code INSEE d'un ISO3, celui du pays sans rattachement s'il y en a plusieurs."""
    candidats = [p for p in lire_pays(REF / "v_pays_territoire_2026.csv").values() if p.iso3 == iso3]
    return min(candidats, key=lambda p: (p.rattachement is not None, p.code)).code


@sources_reelles
@pytest.mark.parametrize(
    "iso3, ancre_attendue",
    [
        ("DZA", (3.0486, 36.765)),  # Alger
        ("BOL", (-68.1519, -16.496)),  # La Paz plutôt que Sucre
        ("ZAF", (28.2275, -25.705)),  # Pretoria
        ("CIV", (-4.0202, 5.3231)),  # Abidjan plutôt que Yamoussoukro
        ("SSD", (31.58, 4.83)),  # Juba, sous l'ISO3 SSD (ADM0_A3 SDS)
        ("ABW", (-70.0255, 12.5215)),  # Oranjestad, capitale de territoire
    ],
)
def test_capitales_reelles(reelles: list[Entite], iso3: str, ancre_attendue: tuple[float, float]) -> None:
    zone = _par_zone(reelles)[f"PAYS:{_code(iso3)}"]
    assert zone.source_ancre == ANCRE_CAPITALE
    assert zone.ancre == pytest.approx(ancre_attendue, abs=1e-3)


@sources_reelles
def test_palestine_a_ramallah(reelles: list[Entite], capitales_reelles: dict) -> None:
    # La règle des capitales donnerait Gaza (la plus peuplée des deux capitales de territoire) ;
    # Romain a choisi Ramallah, par une ancre manuelle, qui tombe dans le contour de la Cisjordanie.
    assert capitale_de(["PSE", "PSX"], capitales_reelles).nom == "Gaza City"
    palestine = _par_zone(reelles)["PAYS:99261"]
    assert (palestine.ancre, palestine.source_ancre) == ((35.2062, 31.9029), ANCRE_MANUELLE)
    assert palestine.geometrie.contains(Point(palestine.ancre))


@sources_reelles
def test_pays_sans_capitale(reelles: list[Entite]) -> None:
    calculees = sorted(e.zone for e in reelles if e.zone and e.zone.startswith("PAYS:") and e.source_ancre == ANCRE_CALCULEE)
    assert calculees == [
        "PAYS:99158",  # Féroé
        "PAYS:99306",  # Sainte-Hélène et dépendances
        "PAYS:99308",  # Territoire britannique de l'océan Indien
        "PAYS:99389",  # Sahara occidental : sa capitale n'est qu'une « capital alt »
        "PAYS:99445",  # Saint-Martin, partie néerlandaise
        "PAYS:99503",  # Pitcairn
        "PAYS:99507",  # Nauru
        "PAYS:99520",  # Cook
        "PAYS:99521",  # Niue
        "PAYS:99699",  # Antarctique
    ]


@sources_reelles
def test_zones_francaises_reelles_gardent_polylabel(reelles: list[Entite]) -> None:
    francaises = [e for e in reelles if e.zone and not e.zone.startswith("PAYS:")]
    assert {e.zone for e in francaises if e.source_ancre == ANCRE_MANUELLE} == {"COM:984"}
    for e in francaises:
        if e.source_ancre != ANCRE_MANUELLE:
            assert (e.zone, e.source_ancre, e.ancre) == (e.zone, ANCRE_CALCULEE, ancre(e.geometrie))


@sources_reelles
def test_ancres_manuelles_prioritaires(reelles: list[Entite]) -> None:
    zones = _par_zone(reelles)
    manuelles = lire_ancres_manuelles(REF / "ancres_manuelles.csv")
    for zone, manuelle in manuelles.items():
        assert (zones[zone].ancre, zones[zone].source_ancre) == (manuelle.ancre, ANCRE_MANUELLE)


@sources_reelles
def test_terres_australes_sans_terre_adelie(reelles: list[Entite]) -> None:
    taaf = _par_zone(reelles)["COM:984"]
    assert taaf.ancre == (69.13, -49.32)
    assert taaf.geometrie.contains(Point(taaf.ancre))
    assert taaf.geometrie.bounds[1] >= -60  # Kerguelen, Crozet, Amsterdam, îles Éparses
    assert taaf.geometrie.bounds[3] > -23  # les îles Éparses restent


@sources_reelles
def test_pays_sans_zone(reelles: list[Entite]) -> None:
    pays = lire_pays(REF / "v_pays_territoire_2026.csv")
    zones = _par_zone(reelles)
    sans_zone = sorted(code for code in pays if f"PAYS:{code}" not in zones)
    assert sans_zone == [
        "99100",  # France : ses zones sont les départements et collectivités
        "99159",  # territoires sans ISO3 ni ancre manuelle…
        "99161",
        "99162",
        "99265",
        "99313",  # …territoires qui partagent l'ISO3 de leur pays (ESP, PRT)…
        "99319",
        "99363",
        "99427",
        "99443",  # …Bonaire, Saint-Eustache et Saba, absents du 1:50m
        "99446",
        "99447",
        "99505",
        "99519",
        "99522",
    ]


@sources_reelles
def test_fond_de_carte(reelles: list[Entite]) -> None:
    fond = [e for e in reelles if e.zone is None]
    noms = {e.nom for e in fond}
    assert {"Somaliland", "Chypre du Nord", "Porto Rico", "Bermudes"} <= noms
    assert "France" not in noms and "Kosovo" not in noms
    assert all(e.ancre is None and e.geometrie is not None for e in fond)


@sources_reelles
def test_geojson_reel(reelles: list[Entite], tmp_path: Path) -> None:
    chemin = tmp_path / "zones.geojson"
    ecrire_zones(reelles, chemin)
    assert chemin.stat().st_size < 3_000_000
    collection = json.loads(chemin.read_text(encoding="utf-8"))
    assert len(collection["features"]) == len(reelles)
    for entite in collection["features"]:
        if entite["geometry"] is not None:
            assert shapely.is_valid(shape(entite["geometry"]))
