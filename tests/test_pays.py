"""Tests de pipeline.pays et du référentiel data/ref/v_pays_territoire_2026.csv.

Source : COG de l'INSEE, millésime 2026, « Pays et territoires étrangers au 01/01/2026 »,
https://www.insee.fr/fr/statistiques/fichier/8740222/v_pays_territoire_2026.csv
Le fichier est gardé octet pour octet, fins de ligne CRLF comprises (voir .gitattributes).
"""

from __future__ import annotations

import csv
import hashlib
import re
from pathlib import Path

import pytest

from pipeline.pays import Pays, iso3_de_zone, lire_pays

RACINE = Path(__file__).resolve().parent.parent
REF = RACINE / "data" / "ref"
CHEMIN_PAYS = REF / "v_pays_territoire_2026.csv"
FIXTURES = RACINE / "tests" / "fixtures"

SHA256_PAYS_2026 = "0dd9d1e83cfba3229b77444747fab0bba7d0ac1acec0442e8e5123c72fa1502d"
ENTETE = '"COG","ACTUAL","CRPAY","ANI","LIBCOG","LIBENR","CODEISO2","CODEISO3","CODENUM3"'


@pytest.fixture(scope="module")
def pays() -> dict[str, Pays]:
    return lire_pays(CHEMIN_PAYS)


def _ecrire(chemin: Path, lignes: list[str], entete: str = ENTETE) -> Path:
    chemin.write_text("\r\n".join([entete, *lignes]) + "\r\n", encoding="utf-8", newline="")
    return chemin


# --- Référentiel ----------------------------------------------------------------------


def test_version_figee_2026() -> None:
    assert hashlib.sha256(CHEMIN_PAYS.read_bytes()).hexdigest() == SHA256_PAYS_2026


def test_229_pays_et_territoires(pays: dict[str, Pays]) -> None:
    assert len(pays) == 229
    assert all(re.fullmatch(r"99\d{3}", code) for code in pays)


@pytest.mark.parametrize(
    "code, iso3",
    [
        ("99100", "FRA"),
        ("99103", "NOR"),  # France et Norvège : ISO_A3 vaut -99 dans Natural Earth, d'où ISO_A3_EH
        ("99134", "ESP"),
        ("99139", "PRT"),
        ("99352", "DZA"),
        ("99350", "MAR"),
        ("99223", "IND"),
        ("99116", "CZE"),
        ("99208", "TUR"),
        ("99243", "VNM"),
        ("99397", "COM"),  # Comores, Maurice, Monaco et Cap-Vert : absents du 1:110m
        ("99390", "MUS"),
        ("99138", "MCO"),
        ("99396", "CPV"),
    ],
)
def test_iso3(pays: dict[str, Pays], code: str, iso3: str) -> None:
    assert pays[code].iso3 == iso3


def test_territoire_avec_iso3(pays: dict[str, Pays]) -> None:
    groenland = pays["99430"]
    assert (groenland.iso3, groenland.rattachement) == ("GRL", "99101")


def test_kosovo_sans_iso3(pays: dict[str, Pays]) -> None:
    assert pays["99157"].iso3 is None
    assert pays["99157"].rattachement is None


def test_territoires_regroupes_sans_iso3(pays: dict[str, Pays]) -> None:
    antilles = pays["99425"]
    assert (antilles.iso3, antilles.rattachement) == (None, "99132")


# --- Zones → ISO3 ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "zone, iso3",
    [
        ("PAYS:99352", "DZA"),
        ("PAYS:99430", "GRL"),
        ("PAYS:99157", None),  # Kosovo : pas de CODEISO3
        ("PAYS:99237", None),  # Corée d'avant 1945 : absente du fichier 2026
        ("PAYS:INCONNU", None),
        ("DEP:75", None),
        ("COM:987", None),
        ("INCONNU", None),
    ],
)
def test_iso3_de_zone(pays: dict[str, Pays], zone: str, iso3: str | None) -> None:
    assert iso3_de_zone(zone, pays) == iso3


def test_zones_pays_des_cas_speciaux(pays: dict[str, Pays]) -> None:
    with open(REF / "cas_speciaux.csv", encoding="utf-8", newline="") as f:
        zones = {r["zone"] for r in csv.DictReader(f) if r["zone"].startswith("PAYS:")} - {"PAYS:INCONNU"}
    assert zones
    # sans ISO3, une zone n'a ni contour ni capitale : il lui faut une ancre manuelle
    with open(REF / "ancres_manuelles.csv", encoding="utf-8", newline="") as f:
        ancrees = {r["zone"] for r in csv.DictReader(f)}
    assert {z for z in zones if iso3_de_zone(z, pays) is None} - ancrees == set()
    assert {z for z in zones if iso3_de_zone(z, pays) is None} == {"PAYS:99505"}  # Hawaï, ancré à Honolulu


def test_zones_pays_du_fichier_essai(pays: dict[str, Pays]) -> None:
    with open(FIXTURES / "attendus.csv", encoding="utf-8", newline="") as f:
        lignes = list(csv.DictReader(f))
    zones = {a[c] for a in lignes for c in ("zone_naissance", "zone_deces") if a[c].startswith("PAYS:")}
    assert {iso3_de_zone(z, pays) for z in zones - {"PAYS:INCONNU"}} == {"DZA", "VNM", "PRT", "ESP"}


# --- Lecture stricte --------------------------------------------------------------------


def test_entete_inattendue(tmp_path: Path) -> None:
    chemin = _ecrire(tmp_path / "pays.csv", ['"99100","France","FRA"'], entete='"COG","LIBCOG","CODEISO3"')
    with pytest.raises(ValueError, match="colonnes"):
        lire_pays(chemin)


def test_code_en_double(tmp_path: Path) -> None:
    ligne = '"99100","1","","","France","République française","FR","FRA","250"'
    with pytest.raises(ValueError, match="99100"):
        lire_pays(_ecrire(tmp_path / "pays.csv", [ligne, ligne]))


@pytest.mark.parametrize("code, iso3", [("99100", "FR"), ("99100", "fra"), ("9910", "FRA"), ("ABCDE", "FRA")])
def test_valeurs_mal_formees(tmp_path: Path, code: str, iso3: str) -> None:
    ligne = f'"{code}","1","","","France","République française","FR","{iso3}","250"'
    with pytest.raises(ValueError, match="ligne 2"):
        lire_pays(_ecrire(tmp_path / "pays.csv", [ligne]))
