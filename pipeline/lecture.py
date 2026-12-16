"""Lecture du fichier INSEE des personnes décédées, en largeur fixe.

Chaque ligne devient un Enregistrement sans nom : le nom ne sert qu'à calculer
l'empreinte de doublon, puis il est jeté.

Fins de ligne LF ou CRLF (fichiers annuels 2015 à 2020). Chaque ligne est décodée
en ASCII, sinon en UTF-8, sinon en Latin-1 (quelques libellés et numéros d'acte
accentués) ; sa longueur se compte en caractères une fois décodée. Les fins CRLF
et les lignes non ASCII sont comptées dans un Format.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from dataclasses import dataclass, field
from operator import itemgetter
from pathlib import Path
from typing import NamedTuple

LONGUEUR_MIN = 176
LONGUEUR_MAX = 198
_SEPARATEUR = "\x1f"  # absent du fichier : sépare les champs de la clé de doublon

ASCII = "ascii"
UTF8 = "utf-8"
LATIN1 = "latin-1"

SEXES = {"1": 1, "2": 2}  # 1 homme, 2 femme

CHAMPS = {  # positions des champs d'une ligne décodée, en caractères ; seul endroit où elles sont écrites
    "nom": slice(0, 80),
    "sexe": slice(80, 81),
    "date_naissance": slice(81, 89),
    "code_lieu_naissance": slice(89, 94),
    "commune_naissance": slice(94, 124),
    "pays_naissance": slice(124, 154),
    "date_deces": slice(154, 162),
    "code_lieu_deces": slice(162, 167),
    "numero_acte": slice(167, 176),
}
_DECOUPER = itemgetter(*CHAMPS.values())  # une ligne → ses champs dans l'ordre de CHAMPS, en un appel


class LigneInvalide(ValueError):
    """Ligne de longueur hors de [176, 198] ou de sexe inconnu. Le message ne cite jamais son contenu."""


class LigneLue(NamedTuple):
    """Une ligne décodée, sans sa fin de ligne."""

    numero: int
    texte: str
    encodage: str  # ASCII, UTF8 ou LATIN1
    crlf: bool


@dataclass
class Format:
    """Ce que la lecture a rencontré : lignes, fins CRLF, lignes en UTF-8 et en Latin-1."""

    lignes: int = 0
    crlf: int = 0
    utf8: int = 0
    latin1: int = 0

    def ajouter(self, ligne: LigneLue) -> None:
        self.lignes += 1
        self.crlf += ligne.crlf
        self.utf8 += ligne.encodage == UTF8
        self.latin1 += ligne.encodage == LATIN1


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


def decoder(octets: bytes) -> tuple[str, str]:
    """Le texte d'une ligne et son encodage : ASCII, sinon UTF-8, sinon Latin-1 (qui décode tout)."""
    if octets.isascii():
        return octets.decode(ASCII), ASCII
    try:
        return octets.decode(UTF8), UTF8
    except UnicodeDecodeError:
        return octets.decode(LATIN1), LATIN1


def lignes_decodees(chemin: Path | str) -> Iterator[LigneLue]:
    """Les lignes du fichier, décodées une à une, sans fin de ligne LF ou CRLF."""
    with open(chemin, "rb") as fichier:
        for numero, octets in enumerate(fichier, start=1):
            octets = octets.removesuffix(b"\n")
            crlf = octets.endswith(b"\r")
            texte, encodage = decoder(octets[:-1] if crlf else octets)
            yield LigneLue(numero, texte, encodage, crlf)


def lire_ligne(brute: str, numero: int) -> Enregistrement:
    """Découpe une ligne décodée, sans sa fin de ligne."""
    if not LONGUEUR_MIN <= len(brute) <= LONGUEUR_MAX:
        raise LigneInvalide(f"ligne {numero} : {len(brute)} caractères, attendu {LONGUEUR_MIN} à {LONGUEUR_MAX}")
    nom, sexe, date_naissance, code_naissance, commune, pays, date_deces, code_deces, acte = _DECOUPER(brute)
    if sexe not in SEXES:
        raise LigneInvalide(f"ligne {numero} : sexe inconnu, attendu 1 ou 2")
    return Enregistrement(
        ligne=numero,
        sexe=SEXES[sexe],
        date_naissance=date_naissance,
        code_lieu_naissance=code_naissance.strip(),
        commune_naissance=commune.rstrip(),
        pays_naissance=pays.rstrip(),
        date_deces=date_deces,
        code_lieu_deces=code_deces.strip(),
        numero_acte=acte.rstrip(),
        empreinte=empreinte_doublon(nom, date_naissance, code_naissance, date_deces, code_deces),
    )


def lire_fichier(chemin: Path | str, format_: Format | None = None) -> Iterator[Enregistrement]:
    """Lit le fichier une ligne à la fois ; s'arrête à la première ligne invalide.

    Fins CRLF et lignes non ASCII sont comptées dans format_, s'il est donné.
    """
    for ligne in lignes_decodees(chemin):
        if format_ is not None:
            format_.ajouter(ligne)
        yield lire_ligne(ligne.texte, ligne.numero)
