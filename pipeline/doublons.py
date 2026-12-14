"""Doublons : une même personne vue plusieurs fois. La première occurrence est gardée."""

from __future__ import annotations

from collections.abc import Iterable


def marquer_doublons(empreintes: Iterable[bytes]) -> list[bool]:
    """True pour chaque occurrence d'une empreinte déjà vue plus haut."""
    vues: set[bytes] = set()
    marques: list[bool] = []
    for empreinte in empreintes:
        marques.append(empreinte in vues)
        vues.add(empreinte)
    return marques
