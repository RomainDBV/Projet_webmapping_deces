"""Enchaîne les briques, en deux temps, plus les contours :

    python -m pipeline.principal preparer   # brut → data/interim/personnes-2026-m11.parquet
    python -m pipeline.principal exporter   # Parquet + oppositions → web/data/paquets-2026-m11.json
    python -m pipeline.principal contours   # data/raw/contours/ + data/ref → web/data/zones.geojson
    python -m pipeline.principal robustesse # data/raw/ → data/interim/robustesse/, un rapport CSV par fichier

La table des personnes et son Parquet sont décrits dans pipeline/table.py.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from pipeline import robustesse as diagnostic
from pipeline.contours import SOURCES, Entite, charger_entites, ecrire_zones, verifier_source
from pipeline.export import Export, ecrire
from pipeline.lecture import Format, lire_fichier
from pipeline.lieux import charger_referentiel
from pipeline.oppositions import lire_oppositions
from pipeline.paquets import regrouper
from pipeline.table import appliquer_oppositions, comptes, construire_table, ecrire_personnes, lire_personnes
from pipeline.table import personnes_retenues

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
TRANSFERTS = RACINE / "data" / "ref" / "transferts_natural_earth.csv"
CONTOURS = RACINE / "data" / "raw" / "contours"
ZONES = RACINE / "web" / "data" / "zones.geojson"
BRUTS = RACINE / "data" / "raw"
RAPPORTS = RACINE / "data" / "interim" / "robustesse"


# --- Commandes -----------------------------------------------------------------------


def preparer(
    chemin_brut: Path | str,
    chemin_personnes: Path | str,
    chemin_communes: Path | str = COMMUNES,
    chemin_cas_speciaux: Path | str = CAS_SPECIAUX,
    format_: Format | None = None,
) -> pd.DataFrame:
    """Lit le brut et écrit la table des personnes, avant oppositions ; fins CRLF et encodages comptés dans format_."""
    referentiel = charger_referentiel(chemin_communes, chemin_cas_speciaux)
    table = construire_table(lire_fichier(chemin_brut, format_), referentiel)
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
    chemin_transferts: Path | str = TRANSFERTS,
) -> list[Entite]:
    """Vérifie l'empreinte des sources, construit les zones et écrit le GeoJSON du site."""
    chemins = [Path(dossier_sources) / source.fichier for source in SOURCES]
    for chemin, source in zip(chemins, SOURCES):
        if not chemin.exists():
            raise FileNotFoundError(f"{chemin} absent : lancer d'abord python scripts/telecharger_contours.py")
        verifier_source(chemin, source)
    entites = charger_entites(*chemins, chemin_pays, chemin_secours, chemin_ancres, chemin_transferts)
    ecrire_zones(entites, chemin_sortie)
    return entites


def robustesse(dossier: Path, dossier_rapports: Path, chemin_zones: Path, chemin_oppositions: Path) -> None:
    """Diagnostic de chaque fichier brut ; zones et oppositions servent si elles sont là."""
    contexte = diagnostic.Contexte(
        referentiel=charger_referentiel(COMMUNES, CAS_SPECIAUX),
        zones_ancrees=diagnostic.lire_zones_ancrees(chemin_zones) if chemin_zones.exists() else None,
        oppositions=lire_oppositions(chemin_oppositions) if chemin_oppositions.exists() else None,
    )
    for nom, lignes in diagnostic.robustesse(dossier, dossier_rapports, contexte).items():
        valeurs = {(ligne.section, ligne.cle): ligne.valeur for ligne in lignes}
        if ("fichier", "erreur") in valeurs:
            print(f"{nom} : erreur {valeurs[('fichier', 'erreur')]}")
            continue
        sans_ancre = sum(ligne.valeur for ligne in lignes if ligne.section.endswith("_sans_ancre"))
        print(
            f"{nom} : lecture {valeurs[('lecture', 'verdict')]}, "
            f"{valeurs[('format', 'lignes')]} lignes (CRLF {valeurs[('format', 'lignes_crlf')]}, "
            f"UTF-8 {valeurs[('format', 'lignes_utf8')]}, Latin-1 {valeurs[('format', 'lignes_latin1')]}), "
            f"{valeurs[('format', 'lignes_diagnostiquees')]} diagnostiquées, {valeurs[('comptes', 'retenues')]} retenues, "
            f"{valeurs[('regle_naissance', 'inconnu')]} naissances et {valeurs[('regle_deces', 'inconnu')]} décès en lieu inconnu, "
            f"{valeurs[('regle_deces', 'non_renseigne')]} décès en lieu non renseigné, {sans_ancre} bouts sans ancre"
        )
    print(f"Rapports : {dossier_rapports}")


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

    commande_robustesse = commandes.add_parser("robustesse", help="chaîne sur chaque fichier brut → un rapport CSV par fichier")
    commande_robustesse.add_argument("--dossier", type=Path, default=BRUTS)
    commande_robustesse.add_argument("--rapports", type=Path, default=RAPPORTS)
    commande_robustesse.add_argument("--zones", type=Path, default=ZONES)
    commande_robustesse.add_argument("--oppositions", type=Path, default=OPPOSITIONS)

    args = analyseur.parse_args(arguments)
    if args.commande == "robustesse":
        robustesse(args.dossier, args.rapports, args.zones, args.oppositions)
    elif args.commande == "preparer":
        format_ = Format()
        table = preparer(args.brut, args.personnes, format_=format_)
        print(
            f"{len(table)} lignes lues (CRLF {format_.crlf}, UTF-8 {format_.utf8}, Latin-1 {format_.latin1}), "
            f"comptes avant oppositions {comptes(table)}"
        )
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
