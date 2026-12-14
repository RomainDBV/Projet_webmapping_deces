"""Export des paquets en JSON pour le site (prototype : un fichier pour le mois).

Version 1, compacte :
  version   1 (à augmenter si la structure change)
  maille    {"naissance": pas en mois, "deces": pas en mois}
  comptes   personnes comptées à part : doublons, exclusions par motif…
  zones     identifiants de zones, triés ; les paquets y renvoient par leur rang
  colonnes  zone_naissance, zone_deces, periode_naissance, periode_deces, sexe, poids
  paquets   une liste de 6 entiers par paquet, dans l'ordre des colonnes

Les périodes sont des index de mois (année × 12 + mois − 1) : début de période,
le site en déduit le milieu avec la maille. Seules ces colonnes sortent : jamais
de nom ni d'empreinte.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd

VERSION = 1
COLONNES = ("zone_naissance", "zone_deces", "periode_naissance", "periode_deces", "sexe", "poids")
_ENTIERS = COLONNES[2:]


@dataclass(frozen=True)
class Export:
    paquets: pd.DataFrame
    pas_naissance: int
    pas_deces: int
    comptes: Mapping[str, int] = field(default_factory=dict)


def _verifier_colonnes(paquets: pd.DataFrame) -> None:
    en_trop = [c for c in paquets.columns if c not in COLONNES]
    manquantes = [c for c in COLONNES if c not in paquets.columns]
    if en_trop or manquantes:
        raise ValueError(f"colonnes non exportables : en trop {en_trop}, manquantes {manquantes}")


def vers_dict(export: Export) -> dict[str, Any]:
    paquets = export.paquets
    _verifier_colonnes(paquets)
    zones = sorted(set(paquets["zone_naissance"]) | set(paquets["zone_deces"]))
    rang = {zone: i for i, zone in enumerate(zones)}
    lignes = [
        [rang[zn], rang[zd], int(pn), int(pd_), int(sexe), int(poids)]
        for zn, zd, pn, pd_, sexe, poids in paquets[list(COLONNES)].itertuples(index=False, name=None)
    ]
    return {
        "version": VERSION,
        "maille": {"naissance": export.pas_naissance, "deces": export.pas_deces},
        "comptes": {motif: int(n) for motif, n in sorted(export.comptes.items())},
        "zones": zones,
        "colonnes": list(COLONNES),
        "paquets": lignes,
    }


def depuis_dict(donnees: Mapping[str, Any]) -> Export:
    if donnees.get("version") != VERSION:
        raise ValueError(f"version {donnees.get('version')!r} inconnue, attendu {VERSION}")
    if tuple(donnees["colonnes"]) != COLONNES:
        raise ValueError(f"colonnes inattendues : {donnees['colonnes']}")
    zones = donnees["zones"]
    lignes = donnees["paquets"]
    paquets = pd.DataFrame(
        {
            "zone_naissance": [zones[ligne[0]] for ligne in lignes],
            "zone_deces": [zones[ligne[1]] for ligne in lignes],
            **{colonne: [ligne[i] for ligne in lignes] for i, colonne in enumerate(_ENTIERS, start=2)},
        }
    ).astype({colonne: "int64" for colonne in _ENTIERS})
    maille = donnees["maille"]
    return Export(paquets, maille["naissance"], maille["deces"], dict(donnees["comptes"]))


def ecrire(export: Export, chemin: Path | str) -> None:
    chemin = Path(chemin)
    texte = json.dumps(vers_dict(export), ensure_ascii=False, separators=(",", ":"))
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(texte + "\n", encoding="utf-8", newline="\n")


def relire(chemin: Path | str) -> Export:
    with open(chemin, encoding="utf-8") as fichier:
        return depuis_dict(json.load(fichier))
