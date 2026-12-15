"""Le site : pied de page des sources, calculs de web/js/flux.js, page de la carte.

Les tests JavaScript tournent dans Edge ou Chrome sans fenêtre (--dump-dom), servis par
un petit serveur local qui ne sert que web/ et tests/web/ ; ils sont sautés si aucun
navigateur n'est trouvé (variable NAVIGATEUR pour en désigner un). La page de la carte
lit les fichiers générés de web/data/ : son test est sauté s'ils sont absents.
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
         ".geojson": "application/geo+json", ".png": "image/png", ".svg": "image/svg+xml"}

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


# --- Pied de page --------------------------------------------------------------------


def test_pied_de_page_des_sources() -> None:
    page = (WEB / "index.html").read_text(encoding="utf-8")
    pied = re.search(r"<footer.*?</footer>", page, re.S)
    assert pied, "pas de pied de page"
    texte = pied.group(0)
    for attendu in (
        "Insee",
        "Fichier des personnes décédées",
        "Licence Ouverte 2.0",
        "opposition",
        "Etalab",
        "IGN",
        "Admin Express",
        "ODbL",
        "Natural Earth",
        "domaine public",
        "Leaflet",
    ):
        assert attendu in texte, attendu


def test_leaflet_embarque() -> None:
    for fichier in ("leaflet.js", "leaflet.css", "LICENSE"):
        assert (WEB / "lib" / "leaflet" / fichier).exists(), fichier
    assert "Leaflet 1.9.4" in (WEB / "lib" / "leaflet" / "leaflet.js").read_text(encoding="utf-8")[:200]
    page = (WEB / "index.html").read_text(encoding="utf-8")
    assert "lib/leaflet/leaflet.js" in page and "unpkg" not in page and "cdn" not in page.lower()


# --- JavaScript ----------------------------------------------------------------------


@avec_navigateur
def test_calculs_de_flux_js(serveur: str, tmp_path: Path) -> None:
    resultat = _texte(_dom(f"{serveur}/tests/web/test_flux.html", tmp_path), "resultat")
    echecs = [ligne for ligne in resultat.splitlines() if ligne.startswith("ECHEC")]
    assert echecs == []
    assert re.search(r"BILAN \d+ réussis, 0 échecs", resultat), resultat


MOIS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
        "novembre", "décembre")
avec_donnees = pytest.mark.skipif(not (PAQUETS.exists() and ZONES.exists()), reason="web/data/ non généré")


def _export() -> dict:
    return json.loads(PAQUETS.read_text(encoding="utf-8"))


def _mois(index: int) -> str:
    return f"{MOIS[index % 12]} {index // 12}"


def _simple(texte: str) -> str:
    """Espaces (insécables compris) ramenés à une espace simple."""
    return re.sub(r"\s+", " ", texte).strip()


def _nombre(n: int) -> str:
    return f"{n:,}".replace(",", " ")


@avec_navigateur
@avec_donnees
def test_page_de_la_carte(serveur: str, tmp_path: Path) -> None:
    export = _export()
    paris = export["zones"].index("DEP:75")
    nes_a_paris = sum(p[5] for p in export["paquets"] if p[0] == paris)
    dernier_deces = max(p[3] for p in export["paquets"] if p[0] == paris)
    dom = _dom(f"{serveur}/web/index.html#mode=nes_ici&zone=DEP:75", tmp_path)
    assert _texte(dom, "erreur").strip() == ""
    resume = _texte(dom, "resume")
    assert "Paris" in resume
    assert f"{nes_a_paris:,}".replace(",", "\u00a0") in resume
    corps = re.search(r'id="tableau".*?<tbody>(.*?)</tbody>', dom, re.S)
    assert corps and corps.group(1).count("<tr") > 10  # Paris : des dizaines de zones de décès
    # « Nées ici » se lit en avançant : la frise s'ouvre au bout, quand toutes sont mortes.
    assert _simple(_texte(dom, "date")) == _mois(dernier_deces)
    compteurs = _simple(_texte(dom, "compteurs"))
    assert f"0 en vie, {_nombre(nes_a_paris)} mortes, 0 pas encore nées" in compteurs
    assert re.search(r'id="bloc-seuil"[^>]*\bhidden\b', dom)  # le seuil ne sert qu'en vue d'ensemble


@avec_navigateur
@avec_donnees
def test_lecture_en_remontant(serveur: str, tmp_path: Path) -> None:
    export = _export()
    bouches_du_rhone = export["zones"].index("DEP:13")
    morts = [p for p in export["paquets"] if p[1] == bouches_du_rhone]
    dom = _dom(f"{serveur}/web/index.html#mode=morts_ici&zone=DEP:13", tmp_path)
    assert _texte(dom, "erreur").strip() == ""
    # « Mortes ici » se lit en remontant : la frise s'ouvre au début, quand aucune n'est née.
    assert _simple(_texte(dom, "date")) == _mois(min(p[2] for p in morts))
    total = sum(p[5] for p in morts)
    assert f"0 en vie, 0 mortes, {_nombre(total)} pas encore nées" in _simple(_texte(dom, "compteurs"))
    assert "pas encore nées, à leur lieu de naissance" in _simple(_texte(dom, "legende"))


@avec_navigateur
@avec_donnees
def test_seuil_de_la_vue_d_ensemble(serveur: str, tmp_path: Path) -> None:
    export = _export()
    ancrees = {
        e["properties"]["zone"]
        for e in json.loads(ZONES.read_text(encoding="utf-8"))["features"]
        if e["properties"]["zone"] and e["properties"]["ancre"]
    }
    flux: dict[tuple[str, str], int] = {}
    for n, d, *_, poids in export["paquets"]:
        naissance, deces = export["zones"][n], export["zones"][d]
        if naissance != deces and naissance in ancrees and deces in ancrees:
            flux[naissance, deces] = flux.get((naissance, deces), 0) + poids
    au_dessus = sum(1 for poids in flux.values() if poids >= 50)
    dom = _dom(f"{serveur}/web/index.html#mode=ensemble&seuil=50", tmp_path)
    assert _texte(dom, "erreur").strip() == ""
    assert not re.search(r'id="bloc-seuil"[^>]*\bhidden\b', dom)
    assert _simple(_texte(dom, "valeur-seuil")) == "50"
    nombre = _simple(_texte(dom, "nombre-arcs"))
    assert nombre == f"{_nombre(au_dessus)} arcs tracés sur {_nombre(len(flux))} flux entre zones différentes."
    # Encart : le nombre de personnes en grand, puis les repères
    personnes = sum(p[5] for p in export["paquets"])
    resume = _simple(_texte(dom, "resume"))
    assert resume.startswith(f"Vue d'ensemble {_nombre(personnes)} personnes")
    nees_hors_de_france = sum(p[5] for p in export["paquets"] if export["zones"][p[0]].startswith("PAYS:"))
    assert f"{_nombre(nees_hors_de_france)} nées hors de France" in resume
    # Étiquettes des plus gros cercles : quelques-unes, jamais plus de 12
    assert 1 <= len(re.findall(r'class="etiquette"', dom)) <= 12


@avec_navigateur
@avec_donnees
def test_tableau_triable(serveur: str, tmp_path: Path) -> None:
    dom = _dom(f"{serveur}/web/index.html#mode=nes_ici&zone=DEP:75", tmp_path)
    entete = re.search(r'id="tableau".*?<thead>(.*?)</thead>', dom, re.S).group(1)
    assert len(re.findall(r'data-tri="(naissance|deces|poids)"', entete)) == 3
    assert re.search(r'aria-sort="descending"[^>]*>\s*<button[^>]*data-tri="poids"', entete)
    corps = re.search(r'id="tableau".*?<tbody>(.*?)</tbody>', dom, re.S).group(1)
    nombres = [int(re.sub(r"\D", "", n)) for n in re.findall(r'<td class="nombre">([^<]*)</td>', corps)]
    assert nombres == sorted(nombres, reverse=True) and len(nombres) > 10
