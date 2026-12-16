"""Contrôles de web/ avant de l'envoyer sur alwaysdata (docs/deploiement.md).

    python scripts/verifier_web.py      # code de sortie 1 si un contrôle échoue

- Rien de data/ : seulement des types de fichiers attendus, aucun fichier identique à un
  fichier de data/.
- Aucune donnée personnelle : le JSON des paquets et le GeoJSON des zones n'ont que les
  champs prévus (ni nom de personne, ni numéro d'acte, ni empreinte).
- Chemins relatifs, pour que le site marche depuis n'importe quel dossier.
Affiche ensuite le poids de web/, tel quel et compressé (gzip, comme le serveur).
"""

from __future__ import annotations

import gzip
import hashlib
import json
import re
import sys
from pathlib import Path

from pipeline.export import COLONNES, VERSION

RACINE = Path(__file__).resolve().parent.parent
WEB = RACINE / "web"
DATA = RACINE / "data"
PAQUETS = WEB / "data" / "paquets-2026-m11.json"
ZONES = WEB / "data" / "zones.geojson"

EXTENSIONS = {".html", ".css", ".js", ".json", ".geojson", ".png", ".woff2"}
NOMS = {"LICENSE", ".htaccess", ".gitkeep"}
COMPRESSES = {".html", ".css", ".js", ".json", ".geojson"}  # le .htaccess compresse ces types
CLES_EXPORT = {"version", "maille", "comptes", "zones", "colonnes", "paquets"}
PROPRIETES_ZONES = {"zone", "nom", "ancre"}  # nom : celui de la zone (département, pays)
ZONE = re.compile(r"(COM|DEP|PAYS):[0-9A-Z]+")
ESPACE_SVG = "http://www.w3.org/2000/svg"


def fichiers(dossier: Path) -> list[Path]:
    return sorted(f for f in dossier.rglob("*") if f.is_file())


def _nom(f: Path) -> str:
    return f.relative_to(WEB).as_posix()


def types_inattendus(liste: list[Path]) -> list[str]:
    return [f"type inattendu : {_nom(f)}" for f in liste if f.suffix not in EXTENSIONS and f.name not in NOMS]


def _empreinte(chemin: Path) -> str:
    return hashlib.sha256(chemin.read_bytes()).hexdigest()


def copies_de_data(liste: list[Path], data: Path) -> list[str]:
    """Fichiers de web/ identiques à un fichier de data/ ; seules les tailles égales sont lues."""
    par_taille: dict[int, list[Path]] = {}
    for f in liste:
        if f.stat().st_size:
            par_taille.setdefault(f.stat().st_size, []).append(f)
    problemes = []
    for source in fichiers(data):
        for f in par_taille.get(source.stat().st_size, []):
            if _empreinte(f) == _empreinte(source):
                problemes.append(f"copie de data/ : {_nom(f)} = {source.relative_to(data.parent).as_posix()}")
    return problemes


def ecarts_export(export: dict) -> list[str]:
    """Le JSON des paquets n'a que les champs prévus : identifiants de zones et entiers."""
    if set(export) != CLES_EXPORT:
        return [f"paquets : clés {sorted(export)}, attendu {sorted(CLES_EXPORT)}"]
    problemes = []
    if export["version"] != VERSION or export["colonnes"] != list(COLONNES):
        problemes.append(f"paquets : version {export['version']} ou colonnes {export['colonnes']} inattendues")
    if not all(isinstance(z, str) and ZONE.fullmatch(z) for z in export["zones"]):
        problemes.append("paquets : identifiant de zone inattendu")
    if not all(isinstance(n, int) for n in [*export["maille"].values(), *export["comptes"].values()]):
        problemes.append("paquets : maille ou comptes non entiers")
    entiers = all(len(p) == len(COLONNES) and all(type(c) is int for c in p) for p in export["paquets"])
    if not entiers:
        problemes.append(f"paquets : chaque paquet doit être {len(COLONNES)} entiers")
    return problemes


def ecarts_zones(geojson: dict) -> list[str]:
    en_trop = {cle for entite in geojson["features"] for cle in entite["properties"]} - PROPRIETES_ZONES
    return [f"zones : propriétés inattendues {sorted(en_trop)}"] if en_trop else []


def chemins_absolus(liste: list[Path]) -> list[str]:
    """Liens de la page, url() des feuilles de style, chaînes des scripts : rien d'absolu, sauf
    les liens <a> vers les sites des sources. Leaflet (lib/) n'est pas lu."""
    problemes = []
    for f in liste:
        if "lib" in f.relative_to(WEB).parts or f.suffix not in {".html", ".css", ".js"}:
            continue
        texte = f.read_text(encoding="utf-8")
        if f.suffix == ".html":
            for balise, cible in re.findall(r'<(\w+)\b[^>]*?\b(?:src|href)="([^"]*)"', texte):
                if cible.startswith("/") or ("://" in cible and balise != "a"):
                    problemes.append(f"chemin absolu : {_nom(f)} : {cible}")
        else:
            motif = r'url\(\s*["\']?([^"\')]+)' if f.suffix == ".css" else r'["\'`]((?:/|https?:)[^"\'`]*)'
            for cible in re.findall(motif, texte):
                if cible != ESPACE_SVG and (cible.startswith("/") or "://" in cible):
                    problemes.append(f"chemin absolu : {_nom(f)} : {cible}")
    return problemes


def poids(liste: list[Path]) -> tuple[int, int]:
    """Octets de web/, tels quels et une fois compressés les types texte."""
    brut = sum(f.stat().st_size for f in liste)
    compresse = sum(len(gzip.compress(f.read_bytes())) if f.suffix in COMPRESSES else f.stat().st_size for f in liste)
    return brut, compresse


def main() -> int:
    if not (PAQUETS.exists() and ZONES.exists()):
        print("web/data/ non généré : lancer exporter et contours (CLAUDE.md)")
        return 1
    liste = fichiers(WEB)
    problemes = [
        *types_inattendus(liste),
        *copies_de_data(liste, DATA),
        *ecarts_export(json.loads(PAQUETS.read_text(encoding="utf-8"))),
        *ecarts_zones(json.loads(ZONES.read_text(encoding="utf-8"))),
        *chemins_absolus(liste),
    ]
    for probleme in problemes:
        print(probleme)
    brut, compresse = poids(liste)
    donnees, _ = poids(fichiers(WEB / "data"))
    print(f"{len(liste)} fichiers, {brut / 1e6:.1f} Mo (dont data/ {donnees / 1e6:.1f} Mo), "
          f"{compresse / 1e6:.1f} Mo compressés")
    print("ÉCHEC" if problemes else "OK : web/ peut être envoyé")
    return 1 if problemes else 0


if __name__ == "__main__":
    sys.exit(main())
