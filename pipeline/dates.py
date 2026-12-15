"""Dates AAAAMMJJ du fichier INSEE : imputation des parties inconnues et qualité.

Jour 00 → 1er du mois ; mois 00 → 1er janvier (le jour est alors ignoré).
Année 0000 → année inconnue ; date impossible ou non numérique → invalide.
Une personne morte à plus de AGE_MAX ans révolus est exclue : âge improbable.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

COMPLETE = "complete"
JOUR_IMPUTE = "jour_impute"
MOIS_IMPUTE = "mois_impute"
ANNEE_INCONNUE = "annee_inconnue"
INVALIDE = "invalide"

MOTIF_ANNEE_INCONNUE = "annee_inconnue"
MOTIF_DATE_INVALIDE = "date_invalide"
MOTIF_NAISSANCE_APRES_DECES = "naissance_apres_deces"
MOTIF_AGE_IMPROBABLE = "age_improbable"
AGE_MAX = 120  # ans révolus au décès ; au-delà, âge improbable


@dataclass(frozen=True, slots=True)
class DateLue:
    """Date après imputation (None si inutilisable) et sa qualité."""

    valeur: date | None
    qualite: str


def lire_date(brute: str) -> DateLue:
    if len(brute) != 8 or not (brute.isascii() and brute.isdigit()):
        return DateLue(None, INVALIDE)
    annee, mois, jour = int(brute[0:4]), int(brute[4:6]), int(brute[6:8])
    if annee == 0:
        return DateLue(None, ANNEE_INCONNUE)
    if mois == 0:
        return DateLue(date(annee, 1, 1), MOIS_IMPUTE)
    qualite = COMPLETE
    if jour == 0:
        jour, qualite = 1, JOUR_IMPUTE
    try:
        return DateLue(date(annee, mois, jour), qualite)
    except ValueError:
        return DateLue(None, INVALIDE)


def age_revolu(naissance: date, deces: date) -> int:
    """Âge en années révolues au décès."""
    return deces.year - naissance.year - ((deces.month, deces.day) < (naissance.month, naissance.day))


def motif_exclusion_dates(naissance: DateLue, deces: DateLue) -> str | None:
    """Premier motif qui s'applique : année inconnue, date invalide, naissance après le décès, âge improbable."""
    qualites = (naissance.qualite, deces.qualite)
    if ANNEE_INCONNUE in qualites:
        return MOTIF_ANNEE_INCONNUE
    if INVALIDE in qualites:
        return MOTIF_DATE_INVALIDE
    assert naissance.valeur is not None and deces.valeur is not None
    if naissance.valeur > deces.valeur:
        return MOTIF_NAISSANCE_APRES_DECES
    if age_revolu(naissance.valeur, deces.valeur) > AGE_MAX:
        return MOTIF_AGE_IMPROBABLE
    return None
