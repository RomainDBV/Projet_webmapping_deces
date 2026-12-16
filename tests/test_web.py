"""Le site : page statique (sources, Leaflet et polices locales), règles de web/js/flux.js,
page de la carte et ses interactions.

Les tests JavaScript tournent dans Edge ou Chrome sans fenêtre (--dump-dom), servis par
un petit serveur local qui ne sert que web/ et tests/web/ ; ils sont sautés si aucun
navigateur n'est trouvé (variable NAVIGATEUR pour en désigner un). La page de la carte
lit les fichiers générés de web/data/ : ses tests sont sautés s'ils sont absents.
"""

from __future__ import annotations

import html
import json
import os
import re
import shutil
import subprocess
import threading
import urllib.parse
from collections.abc import Iterator
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parent.parent
WEB = RACINE / "web"
PAQUETS = WEB / "data" / "paquets-2026-m11.json"
ZONES = WEB / "data" / "zones.geojson"
SERVIS = {"/web/": WEB, "/tests/web/": RACINE / "tests" / "web"}
TYPES = {".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json",
         ".geojson": "application/geo+json", ".png": "image/png", ".svg": "image/svg+xml", ".woff2": "font/woff2"}

CANDIDATS = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
)


def _navigateur() -> str | None:
    noms = [os.environ.get("NAVIGATEUR"), *(shutil.which(n) for n in ("msedge", "chrome", "chromium", "google-chrome"))]
    return next((c for c in [*noms, *CANDIDATS] if c and Path(c).exists()), None)


NAVIGATEUR = _navigateur()
avec_navigateur = pytest.mark.skipif(NAVIGATEUR is None, reason="ni Edge ni Chrome trouvé (variable NAVIGATEUR)")


class _Gestionnaire(SimpleHTTPRequestHandler):
    """Ne sert que les dossiers de SERVIS, avec des types MIME fixes (le registre de Windows peut mentir)."""

    extensions_map = TYPES

    def translate_path(self, path: str) -> str:
        chemin = urllib.parse.unquote(urllib.parse.urlsplit(path).path)
        for prefixe, dossier in SERVIS.items():
            if chemin.startswith(prefixe):
                cible = (dossier / chemin.removeprefix(prefixe)).resolve()
                if cible.is_relative_to(dossier.resolve()):
                    return str(cible)
        return str(RACINE / "introuvable")

    def log_message(self, *args: object) -> None:
        pass


@pytest.fixture(scope="module")
def serveur() -> Iterator[str]:
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), partial(_Gestionnaire))
    fil = threading.Thread(target=httpd.serve_forever, daemon=True)
    fil.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def _dom(url: str, profil: Path) -> str:
    """Le DOM de la page une fois ses scripts exécutés."""
    commande = [
        NAVIGATEUR,
        "--headless=new",
        "--disable-gpu",
        "--no-first-run",
        "--no-default-browser-check",
        f"--user-data-dir={profil}",
        "--virtual-time-budget=30000",
        "--dump-dom",
        url,
    ]
    sortie = subprocess.run(commande, capture_output=True, timeout=180, check=False)
    return sortie.stdout.decode("utf-8", errors="replace")


def _texte(dom: str, identifiant: str) -> str:
    trouve = re.search(rf'<(\w+)[^>]*\bid="{identifiant}"[^>]*>(.*?)</\1>', dom, re.S)
    assert trouve, f"élément #{identifiant} absent du DOM"
    return html.unescape(re.sub(r"<[^>]+>", " ", trouve.group(2)))


def _valeur(dom: str, identifiant: str) -> str:
    """La valeur d'un champ, écrite par la page comme valeur d'origine (attribut value)."""
    champ = re.search(rf'<input[^>]*\bid="{identifiant}"[^>]*>', dom)
    assert champ, f"champ #{identifiant} absent du DOM"
    valeur = re.search(r'\bvalue="([^"]*)"', champ.group(0))
    assert valeur, f"champ #{identifiant} sans valeur"
    return html.unescape(valeur.group(1))


# --- Page statique --------------------------------------------------------------------


def test_page_statique() -> None:
    """Pied de page : les sources et leurs licences (obligation de l'ODbL) ; Leaflet et les polices
    servis en local, avec leur licence ; aucune adresse extérieure dans la feuille de style."""
    page = (WEB / "index.html").read_text(encoding="utf-8")
    style = (WEB / "css" / "carte.css").read_text(encoding="utf-8")
    pied = re.search(r"<footer.*?</footer>", page, re.S)
    assert pied, "pas de pied de page"
    for attendu in ("Insee", "Fichier des personnes décédées", "Licence Ouverte 2.0", "opposition", "Etalab", "IGN",
                    "Admin Express", "ODbL", "Natural Earth", "domaine public", "Leaflet", "Roboto", "Merriweather",
                    "Open Font License"):
        assert attendu in pied.group(0), attendu
    for bibliotheque in ("leaflet", "roboto", "merriweather"):
        assert (WEB / "lib" / bibliotheque / "LICENSE").exists(), bibliotheque
    polices = re.findall(r'url\("\.\./(lib/[^"]+\.woff2)"\)', style)
    assert polices and all((WEB / police).exists() for police in polices)
    assert "lib/leaflet/leaflet.js" in page and "unpkg" not in page and "cdn" not in page.lower()
    assert "googleapis" not in page + style and "http" not in style


# --- JavaScript ----------------------------------------------------------------------


@avec_navigateur
def test_calculs_de_flux_js(serveur: str, tmp_path: Path) -> None:
    """Les règles de web/js/flux.js : tests/web/test_flux.html, sur un export fabriqué."""
    resultat = _texte(_dom(f"{serveur}/tests/web/test_flux.html", tmp_path), "resultat")
    echecs = [ligne for ligne in resultat.splitlines() if ligne.startswith("ECHEC")]
    assert echecs == []
    assert re.search(r"BILAN \d+ réussis, 0 échecs", resultat), resultat


MOIS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
        "novembre", "décembre")
avec_donnees = pytest.mark.skipif(not (PAQUETS.exists() and ZONES.exists()), reason="web/data/ non généré")


def _simple(texte: str) -> str:
    """Espaces (insécables compris) ramenés à une espace simple."""
    return re.sub(r"\s+", " ", texte).strip()


def _nombre(n: int) -> str:
    return f"{n:,}".replace(",", " ")


def _affichage(mode: str, zone: str | None, seuil: int) -> tuple[list[list[int]], int]:
    """Les paquets que la page doit afficher avec les réglages par défaut, sauf le seuil,
    recalculés ici sans le JavaScript, et le nombre de flux candidats (avant le seuil) : gouttes
    masquées, deux bouts ancrés, en vue d'ensemble les flux de la zone s'il y en a une, flux d'au
    moins `seuil` personnes, 1 000 flux au plus."""
    export = json.loads(PAQUETS.read_text(encoding="utf-8"))
    entites = json.loads(ZONES.read_text(encoding="utf-8"))["features"]
    ancrees = {e["properties"]["zone"] for e in entites if e["properties"]["zone"] and e["properties"]["ancre"]}
    rangs = {z for z, nom in enumerate(export["zones"]) if nom in ancrees}
    rang = export["zones"].index(zone) if zone else None
    paquets = [
        p for p in export["paquets"]
        if p[0] != p[1] and p[0] in rangs and p[1] in rangs
        and (mode != "nes_ici" or p[0] == rang) and (mode != "morts_ici" or p[1] == rang)
        and (mode != "ensemble" or rang is None or rang in (p[0], p[1]))
    ]
    poids: dict[tuple[int, int], int] = {}
    for p in paquets:
        poids[(p[0], p[1])] = poids.get((p[0], p[1]), 0) + p[5]
    gardes = {couple for couple, n in poids.items() if n >= seuil}
    assert len(gardes) <= 1000, "le maximum par défaut couperait : refaire ce calcul"
    return [p for p in paquets if (p[0], p[1]) in gardes], len(poids)


@avec_navigateur
@avec_donnees
@pytest.mark.parametrize(
    "adresse, mode, zone, seuil",
    [
        pytest.param("", "ensemble", None, 50, id="vue d'ensemble par défaut : seuil 50, gouttes masquées"),
        pytest.param("#seuil=15", "ensemble", None, 15, id="seuil tapé entre deux crans : 15 personnes par flux"),
        pytest.param("#zone=DEP:13", "ensemble", "DEP:13", 50, id="vue d'ensemble des Bouches-du-Rhône : leurs seuls flux"),
        pytest.param("#mode=nes_ici&zone=DEP:75", "nes_ici", "DEP:75", 1, id="Paris, nées ici"),
        pytest.param("#mode=morts_ici&zone=DEP:13", "morts_ici", "DEP:13", 1, id="Bouches-du-Rhône, mortes ici : en remontant, le cercle de départ est plein"),
    ],
)
def test_page_de_la_carte(serveur: str, tmp_path: Path, adresse: str, mode: str, zone: str | None, seuil: int) -> None:
    """Un seul filtre : résumé, tableau, nombre de flux et compteurs donnent les mêmes personnes.
    La frise s'ouvre au dernier mois, toutes mortes : en remontant, c'est le début de la lecture.
    Les champs des réglages montrent le seuil (par défaut, ou exact s'il est dans l'adresse)."""
    paquets, candidats = _affichage(mode, zone, seuil)
    total = sum(p[5] for p in paquets)
    couples = {(p[0], p[1]) for p in paquets}
    dom = _dom(f"{serveur}/web/index.html{adresse}", tmp_path)
    assert _texte(dom, "erreur").strip() == ""
    assert _nombre(total).replace(" ", "\u00a0") in _texte(dom, "resume")
    corps = re.search(r'id="tableau".*?<tbody>(.*?)</tbody>', dom, re.S)
    assert corps and corps.group(1).count("<tr") == len(couples)  # exactement les flux affichés
    dernier = max(p[3] for p in paquets)
    assert _simple(_texte(dom, "date")) == f"{MOIS[dernier % 12]} {dernier // 12}"
    assert f"0 en vie, {_nombre(total)} mortes, 0 pas encore nées" in _simple(_texte(dom, "compteurs"))
    assert "Déjà mortes à cette date" in _simple(_texte(dom, "legende"))
    assert _simple(_texte(dom, "nombre-flux")) == f"{_nombre(len(couples))} flux affichés sur {_nombre(candidats)}"
    assert _simple(_valeur(dom, "saisie-seuil")) == str(seuil)
    assert _simple(_valeur(dom, "saisie-max")) == "1 000"  # le maximum par défaut, qui ne coupe rien ici
    assert _valeur(dom, "saisie-personnes") == "2,5"  # apparence : virgule décimale
    visibles = re.sub(r"<script.*?</script>|<[^>]+>", " ", dom, flags=re.S)
    visibles += " ".join(re.findall(r'(?:data-aide|aria-label|title)="([^"]*)"', dom))  # infobulles et libellés
    for mot in ("arc", "arcs", "paquet", "paquets", "point", "points"):  # vocabulaire : flux, personnes, zone
        assert not re.search(rf"\b{mot}\b", visibles, re.I), mot


@avec_navigateur
@avec_donnees
def test_interactions_de_la_carte(serveur: str, tmp_path: Path) -> None:
    """Clics de souris dans un cadre : clic dans la mer (désélectionne), sur une zone (la choisit),
    repli et réouverture du panneau des flux (la carte et l'animation prennent la place) ;
    réglages au curseur et au clavier (valeur exacte, bornes, saisie invalide) ; infobulle « ? » ;
    polices servies avec le site. Voir tests/web/test_carte.html."""
    resultat = _texte(_dom(f"{serveur}/tests/web/test_carte.html", tmp_path), "resultat")
    echecs = [ligne for ligne in resultat.splitlines() if ligne.startswith("ECHEC")]
    assert echecs == []
    assert re.search(r"BILAN \d+ réussis, 0 échecs", resultat), resultat
