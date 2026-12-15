"""Lieux : code INSEE (et libellé de la commune) → zone, avec la règle appliquée.

Règles, dans l'ordre (voir docs/decisions.md) :
1. table des cas spéciaux : (code, libellé exact), puis (code, « * »), puis
   (motif, « * ») du plus précis au plus large ; un motif finit par des X
   (985XX : tout code qui commence par 985) ;
2. code 99XXX → pays ; un code qui commence par 99 sans faire 5 chiffres → PAYS:INCONNU ;
3. code actuel de communes.json → son département ou sa collectivité ;
4. ancien code de communes.json → zone de la commune qui le porte ;
5. préfixe qui est un département ou une collectivité existants ;
6. sinon INCONNU.
Le lieu de décès n'a pas de libellé : seules les lignes « * » de la table s'y appliquent.
Un lieu de décès vide donne NON_RENSEIGNE, avant toute autre règle.
"""

from __future__ import annotations

import csv
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

DROM = frozenset({"971", "972", "973", "974", "976"})
COLLECTIVITES = frozenset({"975", "977", "978", "984", "986", "987", "988", "989"})

TOUS_LIBELLES = "*"
JOKER = "X"
LONGUEUR_CODE = 5
INCONNU = "INCONNU"
NON_RENSEIGNE = "NON_RENSEIGNE"  # lieu de décès vide dans le fichier
PAYS_INCONNU = "PAYS:INCONNU"

CAS_SPECIAL = "cas_special"
PAYS = "pays"
CODE_ACTUEL = "code_actuel"
ANCIEN_CODE = "ancien_code"
PREFIXE = "prefixe"
REGLE_INCONNU = "inconnu"
REGLE_NON_RENSEIGNE = "non_renseigne"

_FORMAT_ZONE = re.compile(
    r"DEP:(\d{2}|2A|2B|97[1-46])|COM:(97[578]|98[46-9])|PAYS:(\d{5}|INCONNU)|INCONNU|NON_RENSEIGNE"
)
_CODE_PAYS = re.compile(r"99\d{3}")


@dataclass(frozen=True, slots=True)
class Lieu:
    zone: str
    regle: str


@dataclass(frozen=True)
class Referentiel:
    cas_speciaux: Mapping[tuple[str, str], str]  # (code, libellé ou « * ») → zone
    actuels: Mapping[str, str]  # code actuel → zone
    anciens: Mapping[str, str]  # ancien code → zone
    departements: frozenset[str]  # départements et collectivités existants : '01', '2A', '974', '987'…


def zone_valide(zone: str) -> bool:
    return _FORMAT_ZONE.fullmatch(zone) is not None


def zone_du_departement(departement: str) -> str:
    return f"COM:{departement}" if departement in COLLECTIVITES else f"DEP:{departement}"


def prefixe(code: str) -> str:
    return code[:3] if code[:2] in ("97", "98") else code[:2]


def _verifier_code_de_table(code: str, libelle: str) -> str | None:
    """Message d'erreur si le code de la table est mal formé, sinon None."""
    if len(code) != LONGUEUR_CODE:
        return f"code {code!r} : {len(code)} caractères, attendu {LONGUEUR_CODE}"
    if JOKER in code:
        debut = code.rstrip(JOKER)
        if not debut or JOKER in debut:
            return f"code {code!r} : un motif est un début de code suivi de {JOKER}"
        if libelle != TOUS_LIBELLES:
            return f"code {code!r} : un motif ne s'emploie qu'avec le libellé {TOUS_LIBELLES}"
    return None


def lire_cas_speciaux(chemin: Path | str) -> dict[tuple[str, str], str]:
    table: dict[tuple[str, str], str] = {}
    with open(chemin, encoding="utf-8", newline="") as fichier:
        for numero, ligne in enumerate(csv.DictReader(fichier), start=2):
            cle = (ligne["code"], ligne["libelle"])
            zone = ligne["zone"]
            erreur = _verifier_code_de_table(*cle)
            if erreur:
                raise ValueError(f"{chemin}, ligne {numero} : {erreur}")
            if cle in table:
                raise ValueError(f"{chemin}, ligne {numero} : clé {cle} en double")
            if not zone_valide(zone):
                raise ValueError(f"{chemin}, ligne {numero} : zone mal formée {zone!r}")
            table[cle] = zone
    return table


def _indexer(index: dict[str, str], code: str, zone: str) -> None:
    deja = index.setdefault(code, zone)
    if deja != zone:
        raise ValueError(f"code {code} rattaché à deux zones : {deja} et {zone}")


def lire_communes(chemin: Path | str) -> tuple[dict[str, str], dict[str, str], frozenset[str]]:
    """Index des codes actuels et des anciens codes, et ensemble des départements existants."""
    with open(chemin, encoding="utf-8") as fichier:
        communes = json.load(fichier)
    actuels: dict[str, str] = {}
    anciens: dict[str, str] = {}
    for commune in communes:
        zone = zone_du_departement(commune["departement"])
        _indexer(actuels, commune["code"], zone)
        for ancien in commune.get("anciensCodes", []):
            _indexer(anciens, ancien, zone)
    departements = frozenset(commune["departement"] for commune in communes)
    return actuels, anciens, departements


def charger_referentiel(chemin_communes: Path | str, chemin_cas_speciaux: Path | str) -> Referentiel:
    actuels, anciens, departements = lire_communes(chemin_communes)
    return Referentiel(lire_cas_speciaux(chemin_cas_speciaux), actuels, anciens, departements)


def _lieu(code: str, libelle: str | None, referentiel: Referentiel) -> Lieu:
    cas = referentiel.cas_speciaux
    if libelle is not None and (code, libelle) in cas:
        return Lieu(cas[(code, libelle)], CAS_SPECIAL)
    if (code, TOUS_LIBELLES) in cas:
        return Lieu(cas[(code, TOUS_LIBELLES)], CAS_SPECIAL)
    if len(code) == LONGUEUR_CODE:
        for longueur in range(LONGUEUR_CODE - 1, 0, -1):
            motif = code[:longueur] + JOKER * (LONGUEUR_CODE - longueur)
            if (motif, TOUS_LIBELLES) in cas:
                return Lieu(cas[(motif, TOUS_LIBELLES)], CAS_SPECIAL)
    if code.startswith("99"):
        return Lieu(f"PAYS:{code}" if _CODE_PAYS.fullmatch(code) else PAYS_INCONNU, PAYS)
    if code in referentiel.actuels:
        return Lieu(referentiel.actuels[code], CODE_ACTUEL)
    if code in referentiel.anciens:
        return Lieu(referentiel.anciens[code], ANCIEN_CODE)
    if prefixe(code) in referentiel.departements:
        return Lieu(zone_du_departement(prefixe(code)), PREFIXE)
    return Lieu(INCONNU, REGLE_INCONNU)


def lieu_de_naissance(code: str, libelle: str, referentiel: Referentiel) -> Lieu:
    return _lieu(code, libelle, referentiel)


def lieu_de_deces(code: str, referentiel: Referentiel) -> Lieu:
    if not code:
        return Lieu(NON_RENSEIGNE, REGLE_NON_RENSEIGNE)
    return _lieu(code, None, referentiel)
