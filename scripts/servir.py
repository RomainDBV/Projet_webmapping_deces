"""Sert le site (dossier web/ seulement) en local, pour l'essayer avant de déployer.

Les modules JavaScript et les fichiers de données ne se chargent pas depuis file:// :
il faut un serveur. Les types MIME sont fixés ici, car Windows peut annoncer les .js en
text/plain, ce que les navigateurs refusent pour un module.

    python scripts/servir.py [--port 8000]      # puis http://localhost:8000/
"""

from __future__ import annotations

import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent / "web"
TYPES = {
    ".html": "text/html",
    ".js": "text/javascript",
    ".css": "text/css",
    ".json": "application/json",
    ".geojson": "application/geo+json",
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".woff2": "font/woff2",
}


class Gestionnaire(SimpleHTTPRequestHandler):
    extensions_map = TYPES


def main(arguments: list[str] | None = None) -> None:
    analyseur = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    analyseur.add_argument("--port", type=int, default=8000)
    port = analyseur.parse_args(arguments).port
    serveur = ThreadingHTTPServer(("127.0.0.1", port), partial(Gestionnaire, directory=str(WEB)))
    print(f"Site servi sur http://localhost:{port}/ (Ctrl+C pour arrêter)")
    try:
        serveur.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        serveur.server_close()


if __name__ == "__main__":
    main()
