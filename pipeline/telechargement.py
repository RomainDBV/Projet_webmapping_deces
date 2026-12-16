"""Téléchargement d'un fichier par HTTP, pour les scripts de scripts/ (oppositions, contours)."""

from __future__ import annotations

import shutil
import urllib.request
from pathlib import Path

ENTETES = {"User-Agent": "webmapping-deces/0.1 (script local)"}


def telecharger(url: str, chemin: Path, delai: int) -> None:
    """Écrit le contenu de l'URL dans `chemin` ; `delai` en secondes avant d'abandonner."""
    requete = urllib.request.Request(url, headers=ENTETES)
    with urllib.request.urlopen(requete, timeout=delai) as reponse, open(chemin, "wb") as fichier:
        shutil.copyfileobj(reponse, fichier)
