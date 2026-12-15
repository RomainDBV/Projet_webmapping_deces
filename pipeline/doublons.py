"""Doublons : une même personne vue plusieurs fois. La première occurrence est gardée."""

from __future__ import annotations

from collections.abc import Iterable


class Doublons:
    """Au fil de la lecture : `deja_vue(empreinte)` dit si l'empreinte a déjà été vue, puis la retient."""

    def __init__(self) -> None:
        self._vues: set[bytes] = set()

    def deja_vue(self, empreinte: bytes) -> bool:
        if empreinte in self._vues:
            return True
        self._vues.add(empreinte)
        return False


def marquer_doublons(empreintes: Iterable[bytes]) -> list[bool]:
    """True pour chaque occurrence d'une empreinte déjà vue plus haut."""
    doublons = Doublons()
    return [doublons.deja_vue(empreinte) for empreinte in empreintes]
