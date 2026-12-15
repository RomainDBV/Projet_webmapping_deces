"""Contours et ancres des zones, pour le site : web/data/zones.geojson.

Sources, téléchargées par scripts/telecharger_contours.py dans data/raw/contours/ et
figées par leur empreinte SHA-256 :
- départements et collectivités : « Contours administratifs » d'Etalab (data.gouv.fr,
  ODbL), tirés d'IGN Admin Express COG et généralisés à 1 000 m ;
- pays : Natural Earth, admin 0 countries au 1:50m, version 5.1.2 (domaine public).

Avant tout, la table des transferts (data/ref/transferts_natural_earth.csv) fait passer
un polygone d'une entité Natural Earth à une autre : la Crimée, rangée sous la Russie,
rejoint l'Ukraine.

Contour d'une zone :
- département ou collectivité : son contour Etalab, coupé au sud de COUPURES_SUD s'il y
  figure (Terres australes sans la Terre Adélie) ;
- pays de la table de secours (data/ref/secours_natural_earth.csv) : l'entité Natural
  Earth désignée par ADM0_A3 ; si un pays l'a déjà pour contour, l'ancre seule ;
- autre pays : l'union des entités Natural Earth dont ISO_A3_EH vaut son ISO3. Si
  plusieurs codes INSEE ont le même ISO3, seul le code sans pays de rattachement prend
  le contour.
Les entités Natural Earth françaises (SOV_A3 = FR1) sont écartées : la France est faite
de ses départements et collectivités. Les voisins sont ajustés à ces contours, pour des
frontières communes : chacun perd ce qui recouvre un département et reprend, à moins de
TOLERANCE_FRONTIERE degré de lui, les trous que Natural Earth donnait à la France et que
les départements laissent vides, s'ils le touchent (la côte de Saint-Martin ne va pas à
Anguilla). Le reste de ces trous, sur les côtes, devient de la mer. Les autres entités qui
ne sont le contour d'aucune zone restent en fond de carte, sans zone ni ancre.

Ancre d'une zone, par ordre de priorité :
1. l'ancre manuelle (data/ref/ancres_manuelles.csv), qui doit tomber dans le contour de
   la zone s'il y en a un ;
2. sinon, pour un pays comme pour un département ou une collectivité : le centroïde du
   plus grand polygone, calculé en Web Mercator, la projection de la carte ; s'il tombe
   hors du polygone (Croatie, Chili…), son pôle d'inaccessibilité (polylabel de shapely).
Une zone sans contour ni ancre manuelle n'est pas dessinée. Les coordonnées des
contours sont arrondies au millième de degré.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import shapely
from shapely.geometry import Point, Polygon, box, mapping, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import polylabel

from pipeline.lieux import INCONNU, NON_RENSEIGNE, zone_du_departement, zone_valide
from pipeline.pays import PREFIXE_ZONE, Pays, lire_pays


@dataclass(frozen=True, slots=True)
class Source:
    url: str
    sha256: str

    @property
    def fichier(self) -> str:
        return self.url.rsplit("/", 1)[1]


SOURCE_DEPARTEMENTS = Source(
    "https://contours-administratifs.s3.rbx.io.cloud.ovh.net/2026/geojson/departements-1000m.geojson.gz",
    "10c9809f4a10f74394f6759c3d9c2292527889308942782afc5a18988c85e99a",
)
SOURCE_PAYS = Source(
    "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/v5.1.2/geojson/ne_50m_admin_0_countries.geojson",
    "3e458fc036ad0a66411f2c1e6cac49c5d7bfb81cb1123bc513b22511a2b7fdeb",
)
SOURCES = (SOURCE_DEPARTEMENTS, SOURCE_PAYS)

SOUVERAINETE_FRANCE = "FR1"
ANCRE_CALCULEE = "calculee"
ANCRE_MANUELLE = "manuelle"
PRECISION = 0.001  # degré, environ 100 m
DECIMALES_CONTOUR = 3
DECIMALES_ANCRE = 4
DECIMALES_ANCRE_FINES = 7  # pour une ancre qui sortirait d'un polygone très fin une fois arrondie
LATITUDE_MAX = 85.051129  # limite de Web Mercator
RAYON_TERRE = 6_378_137.0  # m, sphère de Web Mercator
FINESSE_POLYLABEL = 1_000  # tolérance = plus grande dimension / FINESSE_POLYLABEL
COUPURES_SUD: Mapping[str, float] = {"COM:984": -60.0}  # zone → latitude sous laquelle son contour est coupé
TOLERANCE_FRONTIERE = 0.1  # degré : largeur des trous de frontière qu'un voisin reprend à la France de Natural Earth

STATUTS = frozenset({"verifie", "a_decider"})
COLONNES_SECOURS = ("zone", "adm0_a3", "nom", "motif", "statut")
COLONNES_ANCRES = ("zone", "longitude", "latitude", "nom", "motif", "statut")
COLONNES_TRANSFERTS = ("de", "vers", "longitude", "latitude", "nom", "motif", "statut")
_ADM0_A3 = re.compile(r"[A-Z0-9]{3}")
_ZONES_NON_DESSINEES = frozenset({INCONNU, NON_RENSEIGNE, PREFIXE_ZONE + INCONNU})
_MONDE_MERCATOR = box(-180, -LATITUDE_MAX, 180, LATITUDE_MAX)

Ancre = tuple[float, float]  # (longitude, latitude)


@dataclass(frozen=True, slots=True)
class Secours:
    adm0_a3: str
    nom: str


@dataclass(frozen=True, slots=True)
class AncreManuelle:
    ancre: Ancre
    nom: str


@dataclass(frozen=True, slots=True)
class Transfert:
    """Le polygone de l'entité « de » qui contient le point passe à l'entité « vers » (ADM0_A3)."""

    de: str
    vers: str
    point: Ancre
    nom: str


@dataclass(frozen=True, slots=True)
class Entite:
    """Une entité du GeoJSON : une zone, ou un morceau de fond de carte (zone None)."""

    zone: str | None
    nom: str
    geometrie: BaseGeometry | None
    ancre: Ancre | None
    source_ancre: str = ANCRE_CALCULEE  # calculee ou manuelle ; pas exportée


# --- Sources -------------------------------------------------------------------------


def empreinte(chemin: Path | str) -> str:
    sha = hashlib.sha256()
    with open(chemin, "rb") as fichier:
        for bloc in iter(lambda: fichier.read(1 << 20), b""):
            sha.update(bloc)
    return sha.hexdigest()


def verifier_source(chemin: Path | str, source: Source) -> None:
    trouvee = empreinte(chemin)
    if trouvee != source.sha256:
        raise ValueError(f"{chemin} : empreinte {trouvee}, attendu {source.sha256} ({source.url})")


def lire_geojson(chemin: Path | str) -> list[dict[str, Any]]:
    """Les entités d'une FeatureCollection, compressée en gzip si le nom finit par .gz."""
    ouvrir = gzip.open if str(chemin).endswith(".gz") else open
    with ouvrir(chemin, "rt", encoding="utf-8") as fichier:
        collection = json.load(fichier)
    if collection.get("type") != "FeatureCollection":
        raise ValueError(f"{chemin} : pas une FeatureCollection")
    return collection["features"]


# --- Tables de data/ref --------------------------------------------------------------


def _lignes(
    chemin: Path | str, colonnes: tuple[str, ...], pays_seulement: bool
) -> Iterator[tuple[int, dict[str, str]]]:
    with open(chemin, encoding="utf-8", newline="") as fichier:
        lecteur = csv.DictReader(fichier)
        if tuple(lecteur.fieldnames or ()) != colonnes:
            raise ValueError(f"{chemin} : colonnes {lecteur.fieldnames}, attendu {colonnes}")
        vues: set[str] = set()
        for numero, ligne in enumerate(lecteur, start=2):
            zone = ligne["zone"]
            if not zone_valide(zone) or zone in _ZONES_NON_DESSINEES:
                raise ValueError(f"{chemin}, ligne {numero} : zone {zone!r} invalide ou jamais dessinée")
            if pays_seulement and not zone.startswith(PREFIXE_ZONE):
                raise ValueError(f"{chemin}, ligne {numero} : zone {zone!r}, attendu PAYS:99XXX")
            if zone in vues:
                raise ValueError(f"{chemin}, ligne {numero} : zone {zone} en double")
            if ligne["statut"] not in STATUTS:
                raise ValueError(f"{chemin}, ligne {numero} : statut {ligne['statut']!r}, attendu {sorted(STATUTS)}")
            vues.add(zone)
            yield numero, ligne


def lire_secours(chemin: Path | str) -> dict[str, Secours]:
    """Zone → entité Natural Earth (ADM0_A3) qui lui sert de contour ou d'ancre."""
    secours = {}
    for numero, ligne in _lignes(chemin, COLONNES_SECOURS, pays_seulement=True):
        if not _ADM0_A3.fullmatch(ligne["adm0_a3"]):
            raise ValueError(f"{chemin}, ligne {numero} : ADM0_A3 {ligne['adm0_a3']!r} mal formé")
        secours[ligne["zone"]] = Secours(ligne["adm0_a3"], ligne["nom"])
    return secours


def _coordonnees(chemin: Path | str, numero: int, ligne: dict[str, str]) -> Ancre:
    try:
        lon, lat = float(ligne["longitude"]), float(ligne["latitude"])
    except ValueError:
        raise ValueError(f"{chemin}, ligne {numero} : coordonnées non numériques") from None
    if not (-180 <= lon <= 180 and -90 <= lat <= 90):
        raise ValueError(f"{chemin}, ligne {numero} : coordonnées ({lon}, {lat}) hors du globe")
    return lon, lat


def lire_ancres_manuelles(chemin: Path | str) -> dict[str, AncreManuelle]:
    ancres = {}
    for numero, ligne in _lignes(chemin, COLONNES_ANCRES, pays_seulement=False):
        ancres[ligne["zone"]] = AncreManuelle(_coordonnees(chemin, numero, ligne), ligne["nom"])
    return ancres


def lire_transferts(chemin: Path | str) -> list[Transfert]:
    """Polygones à faire passer d'une entité Natural Earth à une autre, dans l'ordre du fichier."""
    transferts = []
    with open(chemin, encoding="utf-8", newline="") as fichier:
        lecteur = csv.DictReader(fichier)
        if tuple(lecteur.fieldnames or ()) != COLONNES_TRANSFERTS:
            raise ValueError(f"{chemin} : colonnes {lecteur.fieldnames}, attendu {COLONNES_TRANSFERTS}")
        for numero, ligne in enumerate(lecteur, start=2):
            de, vers = ligne["de"], ligne["vers"]
            if not (_ADM0_A3.fullmatch(de) and _ADM0_A3.fullmatch(vers)) or de == vers:
                raise ValueError(f"{chemin}, ligne {numero} : ADM0_A3 {de!r} → {vers!r} mal formés")
            if ligne["statut"] not in STATUTS:
                raise ValueError(f"{chemin}, ligne {numero} : statut {ligne['statut']!r}, attendu {sorted(STATUTS)}")
            transferts.append(Transfert(de, vers, _coordonnees(chemin, numero, ligne), ligne["nom"]))
    return transferts


def transferer(natural_earth: list[dict[str, Any]], transferts: list[Transfert]) -> list[dict[str, Any]]:
    """Les entités Natural Earth après les transferts ; celles données ne sont pas modifiées.

    Chaque transfert prend, dans l'entité « de », le polygone qui contient son point et le
    réunit au contour de l'entité « vers ». Il faut qu'un polygone, et un seul, contienne
    le point, et que l'entité « de » garde au moins un polygone.
    """
    entites = list(natural_earth)
    rang = {e["properties"]["ADM0_A3"]: i for i, e in enumerate(entites)}
    for t in transferts:
        for code in (t.de, t.vers):
            if code not in rang:
                raise ValueError(f"transfert {t.nom} : entité Natural Earth {code} absente")
        i, j = rang[t.de], rang[t.vers]
        point = Point(t.point)
        parties = list(shapely.get_parts(shape(entites[i]["geometry"])))
        pris = [p for p in parties if p.contains(point)]
        restes = [p for p in parties if not p.contains(point)]
        if len(pris) != 1:
            raise ValueError(f"transfert {t.nom} : {len(pris)} polygones de {t.de} contiennent {t.point}")
        if not restes:
            raise ValueError(f"transfert {t.nom} : {t.de} n'aurait plus de contour")
        entites[i] = {**entites[i], "geometry": mapping(shapely.multipolygons(restes))}
        reunie = shapely.union_all([shape(entites[j]["geometry"]), pris[0]])
        entites[j] = {**entites[j], "geometry": mapping(reunie)}
    return entites


# --- Géométrie -----------------------------------------------------------------------


def vers_mercator(geometrie: BaseGeometry) -> BaseGeometry:
    """Degrés → mètres en Web Mercator (EPSG:3857), latitudes bornées à ±LATITUDE_MAX."""

    def projeter(coordonnees: np.ndarray) -> np.ndarray:
        lon = np.radians(coordonnees[:, 0])
        lat = np.radians(np.clip(coordonnees[:, 1], -LATITUDE_MAX, LATITUDE_MAX))
        return np.column_stack((RAYON_TERRE * lon, RAYON_TERRE * np.log(np.tan(np.pi / 4 + lat / 2))))

    return shapely.transform(geometrie, projeter)


def depuis_mercator(x: float, y: float) -> Ancre:
    return math.degrees(x / RAYON_TERRE), math.degrees(2 * math.atan(math.exp(y / RAYON_TERRE)) - math.pi / 2)


def _surface_reelle(polygone: Polygon) -> float:
    """Approchée : surface en degrés carrés × cosinus de la latitude."""
    return polygone.area * math.cos(math.radians(polygone.centroid.y))


def plus_grand_polygone(geometrie: BaseGeometry) -> Polygon:
    """Le polygone de plus grande surface réelle : le continent plutôt que le Svalbard."""
    polygones = [p for p in shapely.get_parts(geometrie) if isinstance(p, Polygon) and not p.is_empty]
    if not polygones:
        raise ValueError("géométrie sans polygone")
    return max(polygones, key=_surface_reelle)


def ancre(geometrie: BaseGeometry) -> Ancre:
    """Centroïde du plus grand polygone, en Web Mercator, arrondi.

    L'ancre tombe toujours dans le polygone : si le centroïde, une fois arrondi, tombe
    dehors (forme en croissant ou en U) ou sur le bord, le pôle d'inaccessibilité le
    remplace, le point du polygone le plus éloigné de ses bords ; si même celui-ci sort
    du polygone une fois arrondi (bande très fine), il garde plus de décimales.
    """
    polygone = plus_grand_polygone(geometrie)
    if not _MONDE_MERCATOR.contains(polygone):
        polygone = plus_grand_polygone(polygone.intersection(_MONDE_MERCATOR))
    projete = vers_mercator(polygone)
    centre = _arrondie(projete.centroid, DECIMALES_ANCRE)
    if polygone.contains(Point(centre)):
        return centre
    xmin, ymin, xmax, ymax = projete.bounds
    pole = polylabel(projete, tolerance=max(xmax - xmin, ymax - ymin) / FINESSE_POLYLABEL)
    for decimales in (DECIMALES_ANCRE, DECIMALES_ANCRE_FINES):
        candidat = _arrondie(pole, decimales)
        if polygone.contains(Point(candidat)):
            return candidat
    raise ValueError(f"aucune ancre dans le polygone de bornes {polygone.bounds}")


def _arrondie(point_mercator: Point, decimales: int) -> Ancre:
    lon, lat = depuis_mercator(point_mercator.x, point_mercator.y)
    return round(lon, decimales), round(lat, decimales)


def reduire(geometrie: BaseGeometry) -> BaseGeometry:
    """Coordonnées calées au millième de degré, géométrie gardée valide."""
    calee = shapely.set_precision(geometrie, PRECISION)
    return shapely.transform(calee, lambda c: np.round(c, DECIMALES_CONTOUR))


def couper_au_sud(geometrie: BaseGeometry, latitude: float) -> BaseGeometry:
    """La partie de la géométrie au nord de la latitude donnée."""
    return geometrie.intersection(box(-180, latitude, 180, 90))


def _zone_dessinee(zone: str, nom: str, geometrie: BaseGeometry) -> Entite:
    if zone in COUPURES_SUD:
        geometrie = couper_au_sud(geometrie, COUPURES_SUD[zone])
    reduite = reduire(geometrie)
    if reduite.is_empty:
        raise ValueError(f"{zone} ({nom}) : contour vide une fois arrondi")
    return Entite(zone, nom, reduite, ancre(reduite), ANCRE_CALCULEE)


def ajuster_a_la_france(natural_earth: list[dict[str, Any]], france: BaseGeometry) -> list[dict[str, Any]]:
    """Les entités étrangères ajustées aux départements et collectivités (`france`), sur la grille
    du millième de degré ; les entités françaises et les entités lointaines ne changent pas.

    Les voisins sont pris dans l'ordre de leur ADM0_A3 : un trou repris par l'un ne l'est plus
    par un autre.
    """
    if france.is_empty:
        return list(natural_earth)
    francaises = [shape(e["geometry"]) for e in natural_earth if e["properties"]["SOV_A3"] == SOUVERAINETE_FRANCE]
    trous = shapely.difference(shapely.union_all(francaises), france, grid_size=PRECISION)
    reste = [p for p in shapely.get_parts(trous) if not p.is_empty]
    proche = shapely.STRtree([*shapely.get_parts(france), *reste])
    ajustees = list(natural_earth)
    ordre = sorted(range(len(ajustees)), key=lambda i: ajustees[i]["properties"]["ADM0_A3"])
    for i in ordre:
        e = ajustees[i]
        if e["properties"]["SOV_A3"] == SOUVERAINETE_FRANCE:
            continue
        geometrie = shape(e["geometry"])
        if not len(proche.query(geometrie, predicate="dwithin", distance=TOLERANCE_FRONTIERE)):
            continue
        repris, gardes = [], []
        for trou in reste:
            if trou.distance(geometrie) > 0:
                gardes.append(trou)
                continue
            proche_du_voisin = geometrie.intersection(trou.envelope.buffer(TOLERANCE_FRONTIERE)).buffer(TOLERANCE_FRONTIERE)
            pris = trou.intersection(proche_du_voisin)
            repris.append(pris)
            gardes.append(trou.difference(pris))
        reste = [p for t in gardes for p in shapely.get_parts(t) if not p.is_empty]
        nouvelle = shapely.difference(shapely.union_all([geometrie, *repris]), france, grid_size=PRECISION)
        ajustees[i] = {**e, "geometry": mapping(nouvelle)}
    return ajustees


# --- Construction des zones ----------------------------------------------------------


def zones_francaises(departements: list[dict[str, Any]]) -> list[Entite]:
    """Départements et collectivités du fichier Etalab (propriétés code et nom)."""
    entites = []
    for entite in departements:
        code, nom = entite["properties"]["code"], entite["properties"]["nom"]
        zone = zone_du_departement(code)
        if not zone_valide(zone):
            raise ValueError(f"contour de département au code inattendu : {code!r}")
        entites.append(_zone_dessinee(zone, nom, shape(entite["geometry"])))
    return entites


def construire_entites(
    departements: list[dict[str, Any]],
    natural_earth: list[dict[str, Any]],
    pays: Mapping[str, Pays],
    secours: Mapping[str, Secours],
    manuelles: Mapping[str, AncreManuelle],
    transferts: list[Transfert] | None = None,
) -> list[Entite]:
    """Les zones triées par identifiant, puis le fond de carte trié par nom."""
    natural_earth = transferer(natural_earth, transferts or [])
    zones = zones_francaises(departements)
    france = shapely.union_all([z.geometrie for z in zones], grid_size=PRECISION)
    natural_earth = ajuster_a_la_france(natural_earth, france)
    etrangeres = [e for e in natural_earth if e["properties"]["SOV_A3"] != SOUVERAINETE_FRANCE]
    par_adm0 = {e["properties"]["ADM0_A3"]: e for e in etrangeres}
    par_iso3: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for e in etrangeres:
        par_iso3[e["properties"]["ISO_A3_EH"]].append(e)
    prises: set[str] = set()  # ADM0_A3 des entités devenues le contour d'une zone

    # Pays sans rattachement d'abord : ils prennent le contour d'un ISO3 partagé.
    for p in sorted(pays.values(), key=lambda p: (p.rattachement is not None, p.code)):
        zone = PREFIXE_ZONE + p.code
        entites = par_iso3.get(p.iso3, []) if p.iso3 else []
        adm0 = {e["properties"]["ADM0_A3"] for e in entites}
        if zone in secours or not entites or adm0 & prises:
            continue
        prises |= adm0
        geometrie = shapely.union_all([shape(e["geometry"]) for e in entites])
        zones.append(_zone_dessinee(zone, p.libelle, geometrie))

    for zone, s in secours.items():
        if s.adm0_a3 not in par_adm0:
            raise ValueError(f"{zone} : entité Natural Earth {s.adm0_a3} absente ou française")
        dessinee = _zone_dessinee(zone, s.nom, shape(par_adm0[s.adm0_a3]["geometry"]))
        if s.adm0_a3 in prises:
            dessinee = Entite(zone, s.nom, None, dessinee.ancre, dessinee.source_ancre)
        prises.add(s.adm0_a3)
        zones.append(dessinee)

    doubles = sorted(z for z, n in Counter(z.zone for z in zones).items() if n > 1)
    if doubles:
        raise ValueError(f"zones en double : {doubles}")
    par_zone = {z.zone: z for z in zones}
    for zone, manuelle in manuelles.items():
        par_zone[zone] = avec_ancre_manuelle(par_zone.get(zone), zone, manuelle)

    fond = []
    for adm0, e in par_adm0.items():
        if adm0 not in prises:
            geometrie = reduire(shape(e["geometry"]))
            if not geometrie.is_empty:
                fond.append(Entite(None, e["properties"]["NAME_FR"], geometrie, None))
    return sorted(par_zone.values(), key=lambda z: z.zone) + sorted(fond, key=lambda f: f.nom)


def avec_ancre_manuelle(entite: Entite | None, zone: str, manuelle: AncreManuelle) -> Entite:
    """La zone avec l'ancre manuelle à la place de la sienne ; la zone seule si elle n'existait pas."""
    if entite is None:
        return Entite(zone, manuelle.nom, None, manuelle.ancre, ANCRE_MANUELLE)
    if entite.geometrie is not None and not entite.geometrie.contains(Point(manuelle.ancre)):
        raise ValueError(f"{zone} : ancre manuelle {manuelle.ancre} hors de son contour")
    return Entite(zone, entite.nom, entite.geometrie, manuelle.ancre, ANCRE_MANUELLE)


def charger_entites(
    chemin_departements: Path | str,
    chemin_natural_earth: Path | str,
    chemin_pays: Path | str,
    chemin_secours: Path | str,
    chemin_ancres: Path | str,
    chemin_transferts: Path | str,
) -> list[Entite]:
    return construire_entites(
        lire_geojson(chemin_departements),
        lire_geojson(chemin_natural_earth),
        lire_pays(chemin_pays),
        lire_secours(chemin_secours),
        lire_ancres_manuelles(chemin_ancres),
        lire_transferts(chemin_transferts),
    )


# --- GeoJSON pour le site ------------------------------------------------------------


def vers_geojson(entites: list[Entite]) -> dict[str, Any]:
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"zone": e.zone, "nom": e.nom, "ancre": list(e.ancre) if e.ancre else None},
                "geometry": mapping(e.geometrie) if e.geometrie is not None else None,
            }
            for e in entites
        ],
    }


def ecrire_zones(entites: list[Entite], chemin: Path | str) -> None:
    chemin = Path(chemin)
    texte = json.dumps(vers_geojson(entites), ensure_ascii=False, separators=(",", ":"))
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(texte + "\n", encoding="utf-8", newline="\n")
