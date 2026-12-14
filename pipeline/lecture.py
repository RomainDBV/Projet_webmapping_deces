"""Lecture du fichier INSEE des personnes décédées, en largeur fixe.

Chaque ligne devient un Enregistrement sans nom : le nom ne sert qu'à calculer
l'empreinte de doublon, puis il est jeté.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

LONGUEUR_MIN = 176
LONGUEUR_MAX = 198
_SEPARATEUR = "\x1f"  # absent du fichier : sépare les champs de la clé de doublon


SEXES = {"1": 1, "2": 2}  # 1 homme, 2 femme


class LigneInvalide(ValueError):
    """Ligne de longueur hors de [176, 198] ou de sexe inconnu. Le message ne cite jamais son contenu."""


@dataclass(frozen=True, slots=True)
class Enregistrement:
    """Une ligne du fichier, sans nom. Sexe 1 ou 2, dates brutes AAAAMMJJ, textes sans espaces de fin."""

    ligne: int
    sexe: int
    date_naissance: str
    code_lieu_naissance: str
    commune_naissance: str
    pays_naissance: str
    date_deces: str
    code_lieu_deces: str
    numero_acte: str
    empreinte: bytes = field(repr=False)


def empreinte_doublon(
    nom: str, date_naissance: str, code_naissance: str, date_deces: str, code_deces: str
) -> bytes:
    """SHA-256 de la clé de doublon, sur les champs bruts."""
    cle = _SEPARATEUR.join((nom, date_naissance, code_naissance, date_deces, code_deces))
    return hashlib.sha256(cle.encode("utf-8")).digest()


def lire_ligne(brute: str, numero: int) -> Enregistrement:
    """Découpe une ligne sans son caractère de fin de ligne."""
    if not LONGUEUR_MIN <= len(brute) <= LONGUEUR_MAX:
        cause = " (fin de ligne CRLF ?)" if brute.endswith("\r") else ""
        raise LigneInvalide(
            f"ligne {numero} : {len(brute)} caractères, attendu {LONGUEUR_MIN} à {LONGUEUR_MAX}{cause}"
        )
    sexe = SEXES.get(brute[80:81])
    if sexe is None:
        raise LigneInvalide(f"ligne {numero} : sexe inconnu, attendu 1 ou 2")
    date_naissance = brute[81:89]
    date_deces = brute[154:162]
    return Enregistrement(
        ligne=numero,
        sexe=sexe,
        date_naissance=date_naissance,
        code_lieu_naissance=brute[89:94].strip(),
        commune_naissance=brute[94:124].rstrip(),
        pays_naissance=brute[124:154].rstrip(),
        date_deces=date_deces,
        code_lieu_deces=brute[162:167].strip(),
        numero_acte=brute[167:176].rstrip(),
        empreinte=empreinte_doublon(
            brute[0:80], date_naissance, brute[89:94], date_deces, brute[162:167]
        ),
    )


def lire_fichier(chemin: Path | str) -> Iterator[Enregistrement]:
    """Lit un fichier ASCII à fins de ligne LF, une ligne à la fois."""
    with open(chemin, encoding="ascii", newline="\n") as fichier:
        for numero, brute in enumerate(fichier, start=1):
            yield lire_ligne(brute.removesuffix("\n"), numero)
