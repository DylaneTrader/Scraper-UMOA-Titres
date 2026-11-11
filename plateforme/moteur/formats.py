# -*- coding: utf-8 -*-
"""Écriture française des nombres, des taux et des dates.

Une seule convention pour l'écran, les rapports et les commentaires : virgule décimale, espace
fine insécable entre les milliers, espace insécable avant « % » et les unités, signe moins
typographique. Une valeur manquante s'écrit « n.d. » et jamais « nan ».
"""
from __future__ import annotations

import math

import pandas as pd

FINE = " "       # espace fine insécable (milliers)
INSECABLE = " "  # espace insécable (avant une unité)
MOINS = "−"
ABSENT = "n.d."

JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre",
        "octobre", "novembre", "décembre"]
MOIS_COURTS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.",
               "nov.", "déc."]


def manquant(x) -> bool:
    if x is None:
        return True
    try:
        return bool(pd.isna(x))
    except (TypeError, ValueError):
        return False


def nombre(x, decimales: int = 2, signe: bool = False) -> str:
    """1234567.891 -> « 1 234 567,89 ». `signe` affiche « + » devant un nombre positif."""
    if manquant(x) or (isinstance(x, float) and math.isinf(x)):
        return ABSENT
    valeur = float(x)
    arrondi = round(valeur, decimales)
    if arrondi == 0:
        arrondi = 0.0  # évite « −0,0 »
    texte = f"{abs(arrondi):,.{decimales}f}".replace(",", FINE).replace(".", ",")
    if arrondi < 0:
        return MOINS + texte
    return ("+" + texte) if signe and arrondi > 0 else texte


def pourcent(x, decimales: int = 2, signe: bool = False) -> str:
    """Taux en décimal -> « 6,25 % »."""
    if manquant(x):
        return ABSENT
    return f"{nombre(float(x) * 100, decimales, signe)}{INSECABLE}%"


def points_base(x, decimales: int = 0, signe: bool = True) -> str:
    """Écart en points de base -> « +12 pb »."""
    if manquant(x):
        return ABSENT
    return f"{nombre(x, decimales, signe)}{INSECABLE}pb"


def fois(x, decimales: int = 2) -> str:
    """Ratio de couverture -> « 1,62 fois »."""
    if manquant(x):
        return ABSENT
    return f"{nombre(x, decimales)}{INSECABLE}fois"


def milliards(x, decimales: int = 1, unite: bool = True, signe: bool = False) -> str:
    """Montant déjà exprimé en milliards de FCFA."""
    if manquant(x):
        return ABSENT
    suffixe = f"{INSECABLE}Mds{INSECABLE}FCFA" if unite else ""
    return f"{nombre(x, decimales, signe)}{suffixe}"


def montant(x, signe: bool = False) -> str:
    """Montant en FCFA, à l'échelle qui se lit : Mds, M ou unités."""
    if manquant(x):
        return ABSENT
    valeur = float(x)
    absolu = abs(valeur)
    if absolu >= 1e9:
        return f"{nombre(valeur / 1e9, 2 if absolu < 1e10 else 1, signe)}{INSECABLE}Mds{INSECABLE}FCFA"
    if absolu >= 1e6:
        return f"{nombre(valeur / 1e6, 1, signe)}{INSECABLE}M{INSECABLE}FCFA"
    return f"{nombre(valeur, 0, signe)}{INSECABLE}FCFA"


def entier(x) -> str:
    return nombre(x, 0)


def date_courte(d) -> str:
    """« 06/11/2026 »."""
    if manquant(d):
        return ABSENT
    return f"{pd.Timestamp(d):%d/%m/%Y}"


def date_moyenne(d) -> str:
    """« 6 nov. 2026 »."""
    if manquant(d):
        return ABSENT
    d = pd.Timestamp(d)
    return f"{d.day}{INSECABLE}{MOIS_COURTS[d.month - 1]}{INSECABLE}{d.year}"


def date_longue(d, annee: bool = True) -> str:
    """« vendredi 6 novembre 2026 » ; le 1 s'écrit « 1er »."""
    if manquant(d):
        return ABSENT
    d = pd.Timestamp(d)
    jour = "1er" if d.day == 1 else str(d.day)
    texte = f"{JOURS[d.dayofweek]} {jour} {MOIS[d.month - 1]}"
    return f"{texte} {d.year}" if annee else texte


def jour_mois(d) -> str:
    """« 6 novembre »."""
    if manquant(d):
        return ABSENT
    d = pd.Timestamp(d)
    return f"{'1er' if d.day == 1 else d.day} {MOIS[d.month - 1]}"


def mois_annee(d) -> str:
    """« novembre 2026 »."""
    if manquant(d):
        return ABSENT
    d = pd.Timestamp(d)
    return f"{MOIS[d.month - 1]} {d.year}"


def duree(annees) -> str:
    """Maturité lisible : « 3 mois », « 1 an », « 2,5 ans »."""
    if manquant(annees):
        return ABSENT
    a = float(annees)
    if a < 1 - 1e-9:
        mois = round(a * 12)
        if mois < 1:
            return f"{max(round(a * 365), 0)}{INSECABLE}jours"
        return f"{mois}{INSECABLE}mois"
    if abs(a - round(a)) < 0.02:
        n = int(round(a))
        return f"{n}{INSECABLE}an" + ("s" if n > 1 else "")
    return f"{nombre(a, 1)}{INSECABLE}ans"


def tenor(annees) -> str:
    """Libellé court d'une maturité de courbe : « 3M », « 1A », « 10A »."""
    if manquant(annees):
        return ABSENT
    a = float(annees)
    if a < 1 - 1e-9:
        return f"{round(a * 12)}M"
    return f"{nombre(a, 0 if abs(a - round(a)) < 1e-9 else 1)}A"


_EN_LETTRES = ["zéro", "un", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf",
               "dix", "onze", "douze", "treize", "quatorze", "quinze", "seize", "dix-sept",
               "dix-huit", "dix-neuf", "vingt"]


def en_lettres(n, feminin: bool = False) -> str:
    """Nombre écrit en toutes lettres jusqu'à vingt, en chiffres au-delà."""
    n_entier = 0 if manquant(n) else int(round(float(n)))
    if n_entier == 1 and feminin:
        return "une"
    return _EN_LETTRES[n_entier] if 0 <= n_entier <= 20 else entier(n_entier)


def pluriel(n, singulier: str, pluriel_: str | None = None, lettres: bool = False,
            feminin: bool = False) -> str:
    """« 1 adjudication », « 5 adjudications » : le nombre et son nom accordé.

    `lettres` écrit le nombre en toutes lettres, pour ouvrir une phrase.
    """
    n_entier = 0 if manquant(n) else int(round(float(n)))
    mot = singulier if abs(n_entier) < 2 else (pluriel_ or singulier + "s")
    quantite = en_lettres(n_entier, feminin) if lettres else entier(n_entier)
    return f"{quantite}{INSECABLE}{mot}"


def liste(elements: list[str]) -> str:
    """« a, b et c »."""
    elements = [e for e in elements if e]
    if len(elements) <= 1:
        return "".join(elements)
    return ", ".join(elements[:-1]) + " et " + elements[-1]


def pour_pdf(texte: str) -> str:
    """Remplace les caractères absents des polices PDF standard (WinAnsi) par leur équivalent."""
    return (str(texte).replace(FINE, INSECABLE).replace(MOINS, "-")
            .replace("≤", "<=").replace("≥", ">=").replace("→", "->"))
