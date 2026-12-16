"""Table des personnes : une ligne par enregistrement lu, et son Parquet.

La table garde toutes les lignes lues, sans nom ni empreinte, avec dates, qualités,
zones, règles, doublon et motif d'exclusion lié aux dates. Elle garde aussi la clé
d'opposition (date de décès brute, lieu, numéro d'acte) : les oppositions s'appliquent
à l'export, si bien qu'une nouvelle liste ne demande pas de relire le brut. Une personne
a au plus un motif ; l'opposition passe en premier.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from pathlib import Path

import pandas as pd

from pipeline.dates import lire_date, motif_exclusion_dates
from pipeline.doublons import Doublons
from pipeline.lecture import Enregistrement
from pipeline.lieux import Lieu, Referentiel, lieu_de_deces, lieu_de_naissance
from pipeline.oppositions import MOTIF as MOTIF_OPPOSITION
from pipeline.oppositions import Cle, cle_opposition
from pipeline.paquets import index_mois

COLONNES_TABLE = (
    "ligne",
    "sexe",
    "date_naissance",
    "qualite_naissance",
    "date_deces",
    "qualite_deces",
    "code_lieu_naissance",
    "zone_naissance",
    "regle_naissance",
    "code_lieu_deces",
    "zone_deces",
    "regle_deces",
    "doublon",
    "exclusion",
    "date_deces_brute",  # avec code_lieu_deces et numero_acte : clé d'opposition
    "numero_acte",
)
DOUBLON = "doublon"


# --- Construction ----------------------------------------------------------------------


def lignes_de_table(enregistrements: Iterable[Enregistrement], referentiel: Referentiel) -> Iterator[tuple]:
    """Au fil de la lecture, une ligne de la table (dans l'ordre de COLONNES_TABLE) par enregistrement."""
    doublons = Doublons()
    naissances: dict[tuple[str, str], Lieu] = {}
    deces: dict[str, Lieu] = {}
    for e in enregistrements:
        naissance = lire_date(e.date_naissance)
        mort = lire_date(e.date_deces)
        cle_naissance = (e.code_lieu_naissance, e.commune_naissance)
        if cle_naissance not in naissances:
            naissances[cle_naissance] = lieu_de_naissance(*cle_naissance, referentiel)
        if e.code_lieu_deces not in deces:
            deces[e.code_lieu_deces] = lieu_de_deces(e.code_lieu_deces, referentiel)
        lieu_n, lieu_d = naissances[cle_naissance], deces[e.code_lieu_deces]
        yield (
            e.ligne,
            e.sexe,
            naissance.valeur,
            naissance.qualite,
            mort.valeur,
            mort.qualite,
            e.code_lieu_naissance,
            lieu_n.zone,
            lieu_n.regle,
            e.code_lieu_deces,
            lieu_d.zone,
            lieu_d.regle,
            doublons.deja_vue(e.empreinte),
            motif_exclusion_dates(naissance, mort),
            e.date_deces,
            e.numero_acte,
        )


def construire_table(enregistrements: Iterable[Enregistrement], referentiel: Referentiel) -> pd.DataFrame:
    """Une ligne par enregistrement, avant oppositions."""
    table = pd.DataFrame.from_records(list(lignes_de_table(enregistrements, referentiel)), columns=COLONNES_TABLE)
    return table.astype({"ligne": "int64", "sexe": "int64", "doublon": "bool", "exclusion": "str"})


def appliquer_oppositions(table: pd.DataFrame, oppositions: frozenset[Cle]) -> pd.DataFrame:
    """Copie de la table où les décès en opposition ont le motif « opposition », prioritaire."""
    resultat = table.copy()
    opposees = [
        cle_opposition(date, lieu, numero) in oppositions
        for date, lieu, numero in zip(table["date_deces_brute"], table["code_lieu_deces"], table["numero_acte"])
    ]
    resultat.loc[opposees, "exclusion"] = MOTIF_OPPOSITION
    return resultat


def _retenues(table: pd.DataFrame) -> pd.Series:
    return ~table["doublon"] & table["exclusion"].isna()


def personnes_retenues(table: pd.DataFrame) -> pd.DataFrame:
    """Les colonnes qu'attend paquets.regrouper, pour les seules personnes retenues."""
    gardees = table[_retenues(table)]
    return pd.DataFrame(
        {
            "zone_naissance": gardees["zone_naissance"],
            "zone_deces": gardees["zone_deces"],
            "mois_naissance": gardees["date_naissance"].map(index_mois).astype("int64"),
            "mois_deces": gardees["date_deces"].map(index_mois).astype("int64"),
            "sexe": gardees["sexe"].astype("int64"),
        }
    ).reset_index(drop=True)


def comptes(table: pd.DataFrame) -> dict[str, int]:
    """Personnes comptées à part : doublons, puis exclusions par motif hors doublons."""
    resultat = {DOUBLON: int(table["doublon"].sum())}
    motifs = table.loc[~table["doublon"], "exclusion"].dropna().value_counts()
    resultat.update({str(motif): int(n) for motif, n in motifs.items()})
    return resultat


# --- Parquet ---------------------------------------------------------------------------


def _verifier_colonnes(table: pd.DataFrame, chemin: Path | str) -> None:
    if tuple(table.columns) != COLONNES_TABLE:
        en_trop = [c for c in table.columns if c not in COLONNES_TABLE]
        manquantes = [c for c in COLONNES_TABLE if c not in table.columns]
        raise ValueError(f"{chemin} : colonnes en trop {en_trop}, manquantes {manquantes}")


def ecrire_personnes(table: pd.DataFrame, chemin: Path | str) -> None:
    _verifier_colonnes(table, chemin)
    Path(chemin).parent.mkdir(parents=True, exist_ok=True)
    table.to_parquet(chemin, index=False)


def lire_personnes(chemin: Path | str) -> pd.DataFrame:
    table = pd.read_parquet(chemin)
    _verifier_colonnes(table, chemin)
    return table
