"""Enchaîne les briques, en deux temps, plus les contours :

    python -m pipeline.principal preparer   # brut → data/interim/personnes-2026-m11.parquet
    python -m pipeline.principal exporter   # Parquet + oppositions → web/data/paquets-2026-m11.json
    python -m pipeline.principal contours   # data/raw/contours/ + data/ref → web/data/zones.geojson

La table des personnes garde toutes les lignes lues, sans nom ni empreinte, avec
dates, qualités, zones, règles, doublon et motif d'exclusion lié aux dates. Elle
garde aussi la clé d'opposition (date de décès brute, lieu, numéro d'acte) : les
oppositions s'appliquent à l'export, si bien qu'une nouvelle liste ne demande pas
de relire le brut. Une personne a au plus un motif ; l'opposition passe en premier.
"""

from __future__ import annotations

import argparse
from collections.abc import Iterable
from pathlib import Path

import pandas as pd

from pipeline.contours import SOURCES, Entite, charger_entites, ecrire_zones, verifier_source
from pipeline.dates import lire_date, motif_exclusion_dates
from pipeline.doublons import marquer_doublons
from pipeline.export import Export, ecrire
from pipeline.lecture import Enregistrement, lire_fichier
from pipeline.lieux import Lieu, Referentiel, charger_referentiel, lieu_de_deces, lieu_de_naissance
from pipeline.oppositions import MOTIF as MOTIF_OPPOSITION
from pipeline.oppositions import Cle, cle_opposition, lire_oppositions
from pipeline.paquets import index_mois, regrouper

RACINE = Path(__file__).resolve().parent.parent
COMMUNES = RACINE / "data" / "ref" / "communes.json"
CAS_SPECIAUX = RACINE / "data" / "ref" / "cas_speciaux.csv"
BRUT = RACINE / "data" / "raw" / "deces-2026-m11.txt"
PERSONNES = RACINE / "data" / "interim" / "personnes-2026-m11.parquet"
OPPOSITIONS = RACINE / "data" / "interim" / "oppositions.csv"
SORTIE = RACINE / "web" / "data" / "paquets-2026-m11.json"
MAILLE = (1, 1)
TABLE_PAYS = RACINE / "data" / "ref" / "v_pays_territoire_2026.csv"
SECOURS = RACINE / "data" / "ref" / "secours_natural_earth.csv"
ANCRES = RACINE / "data" / "ref" / "ancres_manuelles.csv"
CONTOURS = RACINE / "data" / "raw" / "contours"
ZONES = RACINE / "web" / "data" / "zones.geojson"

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


# --- Table des personnes ------------------------------------------------------------


def construire_table(enregistrements: Iterable[Enregistrement], referentiel: Referentiel) -> pd.DataFrame:
    """Une ligne par enregistrement, avant oppositions."""
    enregistrements = list(enregistrements)
    doublons = marquer_doublons(e.empreinte for e in enregistrements)
    naissances: dict[tuple[str, str], Lieu] = {}
    deces: dict[str, Lieu] = {}
    lignes = []
    for e, doublon in zip(enregistrements, doublons):
        naissance = lire_date(e.date_naissance)
        mort = lire_date(e.date_deces)
        cle_naissance = (e.code_lieu_naissance, e.commune_naissance)
        if cle_naissance not in naissances:
            naissances[cle_naissance] = lieu_de_naissance(*cle_naissance, referentiel)
        if e.code_lieu_deces not in deces:
            deces[e.code_lieu_deces] = lieu_de_deces(e.code_lieu_deces, referentiel)
        lieu_n, lieu_d = naissances[cle_naissance], deces[e.code_lieu_deces]
        lignes.append(
            (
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
                doublon,
                motif_exclusion_dates(naissance, mort),
                e.date_deces,
                e.numero_acte,
            )
        )
    table = pd.DataFrame.from_records(lignes, columns=COLONNES_TABLE)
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


# --- Commandes -----------------------------------------------------------------------


def preparer(
    chemin_brut: Path | str,
    chemin_personnes: Path | str,
    chemin_communes: Path | str = COMMUNES,
    chemin_cas_speciaux: Path | str = CAS_SPECIAUX,
) -> pd.DataFrame:
    """Lit le brut et écrit la table des personnes, avant oppositions."""
    referentiel = charger_referentiel(chemin_communes, chemin_cas_speciaux)
    table = construire_table(lire_fichier(chemin_brut), referentiel)
    ecrire_personnes(table, chemin_personnes)
    return table


def exporter(
    chemin_personnes: Path | str,
    chemin_oppositions: Path | str,
    chemin_sortie: Path | str,
    pas_naissance: int,
    pas_deces: int,
) -> Export:
    """Lit la table, applique les oppositions, regroupe en paquets et écrit le JSON du site."""
    if not Path(chemin_oppositions).exists():
        raise FileNotFoundError(
            f"{chemin_oppositions} absent : lancer d'abord python scripts/telecharger_oppositions.py"
        )
    table = appliquer_oppositions(lire_personnes(chemin_personnes), lire_oppositions(chemin_oppositions))
    paquets = regrouper(personnes_retenues(table), pas_naissance, pas_deces)
    export = Export(paquets, pas_naissance, pas_deces, comptes(table))
    ecrire(export, chemin_sortie)
    return export


def contours(
    dossier_sources: Path | str,
    chemin_sortie: Path | str,
    chemin_pays: Path | str = TABLE_PAYS,
    chemin_secours: Path | str = SECOURS,
    chemin_ancres: Path | str = ANCRES,
) -> list[Entite]:
    """Vérifie l'empreinte des sources, construit les zones et écrit le GeoJSON du site."""
    chemins = [Path(dossier_sources) / source.fichier for source in SOURCES]
    for chemin, source in zip(chemins, SOURCES):
        if not chemin.exists():
            raise FileNotFoundError(f"{chemin} absent : lancer d'abord python scripts/telecharger_contours.py")
        verifier_source(chemin, source)
    entites = charger_entites(*chemins, chemin_pays, chemin_secours, chemin_ancres)
    ecrire_zones(entites, chemin_sortie)
    return entites


def main(arguments: list[str] | None = None) -> None:
    analyseur = argparse.ArgumentParser(prog="python -m pipeline.principal", description=__doc__.splitlines()[0])
    commandes = analyseur.add_subparsers(dest="commande", required=True)

    commande_preparer = commandes.add_parser("preparer", help="brut → table des personnes (Parquet)")
    commande_preparer.add_argument("--brut", type=Path, default=BRUT)
    commande_preparer.add_argument("--personnes", type=Path, default=PERSONNES)

    commande_exporter = commandes.add_parser("exporter", help="table + oppositions → JSON du site")
    commande_exporter.add_argument("--personnes", type=Path, default=PERSONNES)
    commande_exporter.add_argument("--oppositions", type=Path, default=OPPOSITIONS)
    commande_exporter.add_argument("--sortie", type=Path, default=SORTIE)
    commande_exporter.add_argument("--maille", type=int, nargs=2, default=MAILLE, metavar=("NAISSANCE", "DECES"))

    commande_contours = commandes.add_parser("contours", help="contours et ancres des zones → GeoJSON du site")
    commande_contours.add_argument("--sources", type=Path, default=CONTOURS)
    commande_contours.add_argument("--sortie", type=Path, default=ZONES)

    args = analyseur.parse_args(arguments)
    if args.commande == "preparer":
        table = preparer(args.brut, args.personnes)
        print(f"{len(table)} lignes lues, comptes avant oppositions {comptes(table)}")
        print(f"Table des personnes : {args.personnes}")
    elif args.commande == "contours":
        entites = contours(args.sources, args.sortie)
        zones = [e for e in entites if e.zone is not None]
        print(f"{len(zones)} zones, dont {sum(e.geometrie is None for e in zones)} sans contour (ancre seule)")
        print(f"{len(entites) - len(zones)} entités de fond de carte")
        print(f"GeoJSON du site : {args.sortie} ({args.sortie.stat().st_size // 1024} Ko)")
    else:
        export = exporter(args.personnes, args.oppositions, args.sortie, *args.maille)
        print(f"{int(export.paquets['poids'].sum())} personnes retenues, {len(export.paquets)} paquets")
        print(f"Comptes : {dict(export.comptes)}")
        print(f"JSON du site : {args.sortie}")


if __name__ == "__main__":
    main()
