"""Robustesse : la chaîne sur chaque fichier brut d'un dossier, un rapport CSV par fichier.

    python -m pipeline.principal robustesse   # data/raw/*.txt → data/interim/robustesse/<fichier>.csv

Diagnostic seulement, rien d'autre n'est écrit. Le verdict de la lecture de la chaîne
(`lire_fichier`) est rapporté tel quel ; puis chaque ligne est relue avec le même décodage
(`lignes_decodees` : fins CRLF, ASCII, sinon UTF-8, sinon Latin-1), les lignes de longueur ou de
sexe invalides étant comptées et écartées au lieu d'arrêter la lecture, et passe par les mêmes
règles que `preparer` (`lignes_de_table`) : dates, lieux, doublons, puis oppositions et ancres de
la carte s'ils sont disponibles. Seuls les fichiers en largeur fixe (.txt) sont lus : la base
complète partira des fichiers bruts.

Les rapports ne contiennent ni nom, ni empreinte, ni contenu de ligne : des comptes, des numéros
de ligne, des codes de lieu et, pour les lieux de naissance inconnus, les libellés de commune et
de pays qui aideront à compléter cas_speciaux.csv.
"""

from __future__ import annotations

import csv
import hashlib
import itertools
import json
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple

from pipeline.dates import ANNEE_INCONNUE, COMPLETE, INVALIDE, JOUR_IMPUTE, MOIS_IMPUTE
from pipeline.dates import MOTIF_AGE_IMPROBABLE, MOTIF_ANNEE_INCONNUE, MOTIF_DATE_INVALIDE, MOTIF_NAISSANCE_APRES_DECES
from pipeline.lecture import LATIN1, LONGUEUR_MAX, LONGUEUR_MIN, SEXES, UTF8, Enregistrement, LigneInvalide
from pipeline.lecture import lignes_decodees, lire_fichier, lire_ligne
from pipeline.lieux import ANCIEN_CODE, CAS_SPECIAL, CODE_ACTUEL, INCONNU, PAYS, PREFIXE, REGLE_INCONNU
from pipeline.lieux import REGLE_NON_RENSEIGNE, Referentiel
from pipeline.oppositions import MOTIF as MOTIF_OPPOSITION
from pipeline.oppositions import Cle, cle_opposition
from pipeline.principal import COLONNES_TABLE, lignes_de_table

ENTETE = ("section", "cle", "valeur", "detail")
EXTENSION = ".txt"
QUALITES = (COMPLETE, JOUR_IMPUTE, MOIS_IMPUTE, ANNEE_INCONNUE, INVALIDE)
MOTIFS_DATES = (MOTIF_ANNEE_INCONNUE, MOTIF_DATE_INVALIDE, MOTIF_NAISSANCE_APRES_DECES, MOTIF_AGE_IMPROBABLE)
REGLES = (CAS_SPECIAL, PAYS, CODE_ACTUEL, ANCIEN_CODE, PREFIXE, REGLE_INCONNU, REGLE_NON_RENSEIGNE)
CHAMPS = (  # où tombent les caractères non ASCII d'une ligne
    ("nom", 0, 80),
    ("sexe", 80, 81),
    ("date_naissance", 81, 89),
    ("code_lieu_naissance", 89, 94),
    ("commune_naissance", 94, 124),
    ("pays_naissance", 124, 154),
    ("date_deces", 154, 162),
    ("code_lieu_deces", 162, 167),
    ("numero_acte", 167, 176),
    ("fin_de_ligne", 176, 10**6),
)
_I = {colonne: rang for rang, colonne in enumerate(COLONNES_TABLE)}


class Ligne(NamedTuple):
    """Une ligne du rapport."""

    section: str
    cle: str
    valeur: int | str
    detail: str = ""


@dataclass(frozen=True)
class Contexte:
    """Ce dont le diagnostic a besoin en plus du fichier ; zones et oppositions sont facultatives."""

    referentiel: Referentiel
    zones_ancrees: frozenset[str] | None
    oppositions: frozenset[Cle] | None


def lire_zones_ancrees(chemin: Path | str) -> frozenset[str]:
    """Les zones de zones.geojson qui ont une ancre, donc dessinables."""
    entites = json.loads(Path(chemin).read_text(encoding="utf-8"))["features"]
    return frozenset(e["properties"]["zone"] for e in entites if e["properties"]["zone"] and e["properties"]["ancre"])


# --- Format --------------------------------------------------------------------------


@dataclass
class Compteur:
    """Un compte et la première ligne concernée."""

    n: int = 0
    premiere: int | None = None

    def ajouter(self, numero: int) -> None:
        self.n += 1
        if self.premiere is None:
            self.premiere = numero

    def ligne(self, section: str, cle: str) -> Ligne:
        return Ligne(section, cle, self.n, f"première ligne {self.premiere}" if self.premiere else "")


@dataclass
class FormatTexte:
    lignes: int = 0
    crlf: Compteur = field(default_factory=Compteur)
    utf8: Compteur = field(default_factory=Compteur)
    latin1: Compteur = field(default_factory=Compteur)
    longueur: Compteur = field(default_factory=Compteur)
    sexe: Compteur = field(default_factory=Compteur)
    diagnostiquees: int = 0
    champs: Counter = field(default_factory=Counter)

    def lignes_du_rapport(self) -> list[Ligne]:
        lignes = [
            Ligne("format", "lignes", self.lignes),
            self.crlf.ligne("format", "lignes_crlf"),
            self.utf8.ligne("format", "lignes_utf8"),
            self.latin1.ligne("format", "lignes_latin1"),
            self.longueur.ligne("format", "longueur_hors_norme"),
            self.sexe.ligne("format", "sexe_invalide"),
            Ligne("format", "lignes_diagnostiquees", self.diagnostiquees),
        ]
        return lignes + [Ligne("non_ascii", nom, self.champs[nom]) for nom, _, _ in CHAMPS if self.champs[nom]]


def enregistrements_tolerants(chemin: Path | str, format_: FormatTexte) -> Iterator[Enregistrement]:
    """Les lignes décodées comme dans la chaîne ; celles de longueur ou de sexe invalides sont comptées et écartées."""
    for lue in lignes_decodees(chemin):
        numero, texte = lue.numero, lue.texte
        format_.lignes += 1
        if lue.crlf:
            format_.crlf.ajouter(numero)
        if lue.encodage in (UTF8, LATIN1):
            (format_.utf8 if lue.encodage == UTF8 else format_.latin1).ajouter(numero)
            for nom, debut, fin in CHAMPS:
                if not texte[debut:fin].isascii():
                    format_.champs[nom] += 1
        if not LONGUEUR_MIN <= len(texte) <= LONGUEUR_MAX:
            format_.longueur.ajouter(numero)
            continue
        if texte[80:81] not in SEXES:
            format_.sexe.ajouter(numero)
            continue
        format_.diagnostiquees += 1
        yield lire_ligne(texte, numero)


def verdict(chemin: Path | str) -> Ligne:
    """Ce que fait la lecture de la chaîne sur ce fichier : elle l'accepte, ou s'arrête à une ligne."""
    try:
        for _ in lire_fichier(chemin):
            pass
    except LigneInvalide as erreur:
        return Ligne("lecture", "verdict", "refusee", str(erreur))
    return Ligne("lecture", "verdict", "acceptee")


# --- Règles ---------------------------------------------------------------------------


@dataclass
class Bilan:
    """Ce que les règles de la chaîne font des enregistrements, compté au fil de la lecture.

    Dates, règles, lieux inconnus, zones sans ancre et années de décès portent sur toutes les
    lignes diagnostiquées ; les motifs d'exclusion et les personnes retenues, comme dans la chaîne,
    sur les lignes qui ne sont pas des doublons.
    """

    contexte: Contexte
    dates: Counter = field(default_factory=Counter)
    regles_naissance: Counter = field(default_factory=Counter)
    regles_deces: Counter = field(default_factory=Counter)
    inconnus_naissance: Counter = field(default_factory=Counter)
    inconnus_deces: Counter = field(default_factory=Counter)
    sans_ancre_naissance: Counter = field(default_factory=Counter)
    sans_ancre_deces: Counter = field(default_factory=Counter)
    annees_deces: Counter = field(default_factory=Counter)
    motifs: Counter = field(default_factory=Counter)
    doublons: int = 0
    retenues_avant_oppositions: int = 0
    retenues: int = 0

    def ajouter(self, e: Enregistrement, ligne: tuple) -> None:
        self.dates["naissance_" + ligne[_I["qualite_naissance"]]] += 1
        self.dates["deces_" + ligne[_I["qualite_deces"]]] += 1
        self.regles_naissance[ligne[_I["regle_naissance"]]] += 1
        self.regles_deces[ligne[_I["regle_deces"]]] += 1
        self.annees_deces[e.date_deces[:4]] += 1
        zone_naissance, zone_deces = ligne[_I["zone_naissance"]], ligne[_I["zone_deces"]]
        if zone_naissance == INCONNU:
            self.inconnus_naissance[(e.code_lieu_naissance, e.commune_naissance, e.pays_naissance)] += 1
        if zone_deces == INCONNU:
            self.inconnus_deces[e.code_lieu_deces] += 1
        ancrees = self.contexte.zones_ancrees
        if ancrees is not None:
            if zone_naissance not in ancrees:
                self.sans_ancre_naissance[zone_naissance] += 1
            if zone_deces not in ancrees:
                self.sans_ancre_deces[zone_deces] += 1
        if ligne[_I["doublon"]]:
            self.doublons += 1
            return
        motif = ligne[_I["exclusion"]]
        if motif is None:
            self.retenues_avant_oppositions += 1
        oppositions = self.contexte.oppositions
        if oppositions is not None and cle_opposition(e.date_deces, e.code_lieu_deces, e.numero_acte) in oppositions:
            motif = MOTIF_OPPOSITION
        if motif is None:
            self.retenues += 1
        else:
            self.motifs[motif] += 1

    def lignes_du_rapport(self) -> list[Ligne]:
        lignes = [Ligne("dates", f"{bout}_{q}", self.dates[f"{bout}_{q}"]) for bout in ("naissance", "deces") for q in QUALITES]
        lignes.append(Ligne("comptes", "doublon", self.doublons))
        if self.contexte.oppositions is not None:
            lignes.append(Ligne("comptes", MOTIF_OPPOSITION, self.motifs[MOTIF_OPPOSITION]))
        lignes += [Ligne("comptes", motif, self.motifs[motif]) for motif in MOTIFS_DATES]
        lignes.append(Ligne("comptes", "retenues_avant_oppositions", self.retenues_avant_oppositions))
        lignes.append(Ligne("comptes", "retenues", self.retenues))
        lignes += [Ligne("regle_naissance", r, self.regles_naissance[r]) for r in REGLES]
        lignes += [Ligne("regle_deces", r, self.regles_deces[r]) for r in REGLES]
        lignes += [
            Ligne("lieu_naissance_inconnu", code, n, f"{commune} | {pays}")
            for (code, commune, pays), n in sorted(self.inconnus_naissance.items(), key=lambda kv: (-kv[1], kv[0]))
        ]
        lignes += [Ligne("lieu_deces_inconnu", code, n) for code, n in sorted(self.inconnus_deces.items(), key=lambda kv: (-kv[1], kv[0]))]
        for section, compte in (("zone_naissance_sans_ancre", self.sans_ancre_naissance), ("zone_deces_sans_ancre", self.sans_ancre_deces)):
            lignes += [Ligne(section, zone, n) for zone, n in sorted(compte.items(), key=lambda kv: (-kv[1], kv[0]))]
        lignes += [Ligne("annee_deces", annee, n) for annee, n in sorted(self.annees_deces.items())]
        return lignes


def _bilan(enregistrements: Iterator[Enregistrement], contexte: Contexte) -> Bilan:
    bilan = Bilan(contexte)
    pour_le_bilan, pour_la_table = itertools.tee(enregistrements)
    # lignes_de_table consomme un enregistrement par ligne rendue : les deux flux avancent ensemble.
    for e, ligne in zip(pour_le_bilan, lignes_de_table(pour_la_table, contexte.referentiel)):
        bilan.ajouter(e, ligne)
    return bilan


# --- Rapport --------------------------------------------------------------------------


def _empreinte_fichier(chemin: Path) -> str:
    calcul = hashlib.sha256()
    with open(chemin, "rb") as fichier:
        for bloc in iter(lambda: fichier.read(1 << 20), b""):
            calcul.update(bloc)
    return calcul.hexdigest()


def _lignes_du_fichier(chemin: Path, contexte: Contexte) -> list[Ligne]:
    zones = contexte.zones_ancrees
    oppositions = contexte.oppositions
    return [
        Ligne("fichier", "nom", chemin.name),
        Ligne("fichier", "octets", chemin.stat().st_size),
        Ligne("fichier", "sha256", _empreinte_fichier(chemin)),
        Ligne("contexte", "zones", "absentes" if zones is None else len(zones), "" if zones is None else "zones ancrées"),
        Ligne("contexte", "oppositions", "absentes" if oppositions is None else len(oppositions), "" if oppositions is None else "clés"),
    ]


def diagnostiquer(chemin: Path | str, contexte: Contexte) -> list[Ligne]:
    """Le rapport d'un fichier brut en largeur fixe."""
    chemin = Path(chemin)
    format_ = FormatTexte()
    bilan = _bilan(enregistrements_tolerants(chemin, format_), contexte)
    return _lignes_du_fichier(chemin, contexte) + [verdict(chemin)] + format_.lignes_du_rapport() + bilan.lignes_du_rapport()


def ecrire_rapport(lignes: list[Ligne], chemin: Path | str) -> None:
    Path(chemin).parent.mkdir(parents=True, exist_ok=True)
    with open(chemin, "w", encoding="utf-8", newline="") as fichier:
        ecrivain = csv.writer(fichier, lineterminator="\n")
        ecrivain.writerow(ENTETE)
        ecrivain.writerows(lignes)


def fichiers_bruts(dossier: Path | str) -> list[Path]:
    """Les fichiers .txt du dossier, sans descendre dans les sous-dossiers."""
    return sorted(p for p in Path(dossier).iterdir() if p.is_file() and p.suffix == EXTENSION)


def robustesse(dossier: Path | str, dossier_rapports: Path | str, contexte: Contexte) -> dict[str, list[Ligne]]:
    """Un rapport par fichier brut ; un fichier illisible a un rapport avec son erreur, sans arrêter les autres."""
    resultats: dict[str, list[Ligne]] = {}
    for chemin in fichiers_bruts(dossier):
        try:
            lignes = diagnostiquer(chemin, contexte)
        except Exception as erreur:  # noqa: BLE001 : le diagnostic des autres fichiers continue
            lignes = _lignes_du_fichier(chemin, contexte) + [Ligne("fichier", "erreur", type(erreur).__name__, str(erreur))]
        ecrire_rapport(lignes, Path(dossier_rapports) / f"{chemin.name}.csv")
        resultats[chemin.name] = lignes
    return resultats
