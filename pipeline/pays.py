"""Pays : code INSEE 99XXX → code ISO 3166-1 alpha-3.

Source : v_pays_territoire_2026.csv du COG de l'INSEE (pays et territoires
étrangers au 1er janvier 2026), colonne CODEISO3. Un territoire (ACTUAL = 4) a
son propre code et, quand il existe, son propre ISO3 ; CRPAY donne son pays de
rattachement. Un code absent du fichier (pays disparu) ou sans CODEISO3
(Kosovo, territoires regroupés) n'a pas d'ISO3.
"""

from __future__ import annotations

import csv
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

COLONNES = ("COG", "ACTUAL", "CRPAY", "ANI", "LIBCOG", "LIBENR", "CODEISO2", "CODEISO3", "CODENUM3")
PREFIXE_ZONE = "PAYS:"
_CODE = re.compile(r"99\d{3}")
_ISO3 = re.compile(r"[A-Z]{3}")


@dataclass(frozen=True, slots=True)
class Pays:
    code: str
    libelle: str
    iso3: str | None
    rattachement: str | None  # pays de rattachement d'un territoire


def lire_pays(chemin: Path | str) -> dict[str, Pays]:
    pays: dict[str, Pays] = {}
    with open(chemin, encoding="utf-8", newline="") as fichier:
        lecteur = csv.DictReader(fichier)
        if tuple(lecteur.fieldnames or ()) != COLONNES:
            raise ValueError(f"{chemin} : colonnes {lecteur.fieldnames}, attendu {COLONNES}")
        for numero, ligne in enumerate(lecteur, start=2):
            code, iso3, rattachement = ligne["COG"], ligne["CODEISO3"] or None, ligne["CRPAY"] or None
            if not _CODE.fullmatch(code):
                raise ValueError(f"{chemin}, ligne {numero} : code {code!r} mal formé")
            if iso3 is not None and not _ISO3.fullmatch(iso3):
                raise ValueError(f"{chemin}, ligne {numero} : ISO3 {iso3!r} mal formé")
            if code in pays:
                raise ValueError(f"{chemin}, ligne {numero} : code {code} en double")
            pays[code] = Pays(code, ligne["LIBCOG"], iso3, rattachement)
    return pays


def iso3_de_zone(zone: str, pays: Mapping[str, Pays]) -> str | None:
    """'PAYS:99352' → 'DZA' ; None pour une zone qui n'est pas un pays ou un pays sans ISO3."""
    if not zone.startswith(PREFIXE_ZONE):
        return None
    trouve = pays.get(zone.removeprefix(PREFIXE_ZONE))
    return trouve.iso3 if trouve else None
