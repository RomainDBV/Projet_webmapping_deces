"""Contrôles de structure de communes.json, à lancer à la main avant de changer de version.

    python scripts/verifier_communes.py [chemin]      (défaut : data/ref/communes.json)

Les règles 3 et 4 des lieux (pipeline/lieux.py) supposent du fichier :
- une liste de plus de 30 000 entrées, chacune avec un code de 5 caractères, un type connu
  et un département ;
- des départements qui sont exactement les zones connues (métropole, DROM, collectivités) ;
- un seul département par code, et par ancien code ;
- des anciens codes de 5 caractères.
La version figée (6.1.0) les satisfait. Une nouvelle version doit les satisfaire avant que
son empreinte remplace l'ancienne dans tests/test_referentiels.py ; il faut ensuite relancer
la régression (docs/regression.md), dont les chiffres de contrôle peuvent changer.
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
TYPES = {"commune-actuelle", "commune-deleguee", "commune-associee", "arrondissement-municipal"}
DEPARTEMENTS = (
    {f"{n:02d}" for n in range(1, 96) if n != 20}
    | {"2A", "2B"}
    | {"971", "972", "973", "974", "976"}
    | {"975", "977", "978", "984", "986", "987", "988", "989"}
)


def ecarts(communes: object) -> list[str]:
    """Les écarts aux hypothèses des règles 3 et 4 ; liste vide si le fichier convient."""
    if not isinstance(communes, list) or len(communes) <= 30_000:
        return ["pas une liste de plus de 30 000 communes"]
    problemes: list[str] = []
    par_code: dict[str, set[str]] = defaultdict(set)
    par_ancien: dict[str, set[str]] = defaultdict(set)
    for commune in communes:
        code, departement = commune.get("code"), commune.get("departement")
        if not (isinstance(code, str) and len(code) == 5 and commune.get("type") in TYPES and isinstance(departement, str)):
            problemes.append(f"entrée mal formée : code {code!r}")
            continue
        par_code[code].add(departement)
        anciens = commune.get("anciensCodes", [])
        if not isinstance(anciens, list) or not all(isinstance(a, str) and len(a) == 5 for a in anciens):
            problemes.append(f"anciens codes mal formés : {code}")
            continue
        for ancien in anciens:
            par_ancien[ancien].add(departement)
    trouves = {d for departements in par_code.values() for d in departements}
    if trouves != DEPARTEMENTS:
        problemes.append(f"départements inattendus : {sorted(trouves ^ DEPARTEMENTS)}")
    problemes += [f"code {c} dans plusieurs départements : {sorted(d)}" for c, d in par_code.items() if len(d) > 1]
    problemes += [f"ancien code {c} dans plusieurs départements : {sorted(d)}" for c, d in par_ancien.items() if len(d) > 1]
    return problemes


def main(arguments: list[str]) -> int:
    chemin = Path(arguments[0]) if arguments else RACINE / "data" / "ref" / "communes.json"
    with open(chemin, encoding="utf-8") as fichier:
        problemes = ecarts(json.load(fichier))
    for probleme in problemes:
        print(probleme)
    print(f"{chemin.name} : {'ÉCHEC, ' + str(len(problemes)) + ' écarts' if problemes else 'OK'}")
    return 1 if problemes else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
