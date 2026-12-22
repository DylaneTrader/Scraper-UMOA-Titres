# -*- coding: utf-8 -*-
"""
Calculs obligataires selon les conventions du marché UMOA / actuariel.

Conventions retenues (documentées et vérifiables) :
- Rendement = taux actuariel annuel (Rendement moyen des transactions), en base
  annuelle composée : prix = Σ flux / (1 + y)^t.
- Coupons ANNUELS (m = 1) pour les OAT — convention UMOA-Titres du taux de
  rendement actuariel.
- Base de calcul du temps : Exact/Exact pour les OAT (Convention du marché
  secondaire, § 10) : `annees_exact_exact` compte les périodes entières jusqu'à
  l'échéance et la fraction Jjc / Jpc de la période en cours (366 jours si elle
  contient un 29 février). Exact/365 pour les BAT (t = jours / 365).
- BAT (coupon = 0) : zéro-coupon (flux unique à l'échéance).
- Obligations « In Fine » (IF) : remboursement du principal in fine (bullet).
- Obligations amortissables (ACD, AnC, AC…) : approximation par amortissement
  constant du principal sur les échéances restantes (étiquetée « approximatif »),
  faute de connaître le calendrier exact d'amortissement / différé.

Références des formules (standard marché) :
  Duration de Macaulay   D  = (1/P) · Σ t·CFt·(1+y)^(-t)
  Duration modifiée      D* = D / (1 + y)
  Convexité              C  = (1/P) · Σ t·(t+1)·CFt·(1+y)^(-t-2)
  DV01 (PVBP)            = D* · P · 1e-4        (variation de prix pour -1 pb)
  Sensibilité +100 pb    ≈ -D* · 0,01          (variation relative de prix)

Textes de référence (docs/textes_et_code.md) :
  - Règlement n° 06/2013/CM/UEMOA, titre IV, article « Intérêts et paiement des
    coupons » : les obligations du Trésor produisent annuellement une rémunération
    à taux fixe (d'où m = 1).
  - Guide du journaliste économique sur le MTP (2020), glossaire p. 15 et 16 :
    amortissement in fine, amortissement constant, duration.
  - Convention n° 001 MTP/09/2021 du marché secondaire, § 9, § 10 et 2.6 : bases
    Exact/360 (bons) et Exact/Exact (OAT). Les OAT suivent Exact/Exact via
    `annees_exact_exact` ; écart restant : le BAT reste un zéro-coupon actuariel
    en Exact/365, et non l'intérêt simple Exact/360 de la Convention.
"""
import math

import pandas as pd


def annees_exact_exact(date_reglement, echeance, frequence: int = 1) -> float:
    """Maturité résiduelle d'une OAT en base Exact/Exact, en années.

    Convention n° 001 MTP/09/2021 du marché secondaire, § 10 et 2.6.2 : le
    prochain coupon tombe à Jjc / Jpc période (Jjc : jours du règlement au
    prochain coupon ; Jpc : jours de la période où il est payé, 365 ou 366),
    puis chaque coupon ajoute une période entière. Les dates de coupon sont les
    anniversaires de l'échéance. Le résultat sert de `T` à `flux` et `metriques`,
    dont la partie fractionnaire devient alors exactement Jjc / Jpc.
    """
    try:
        reglement = pd.Timestamp(date_reglement).normalize()
        echeance = pd.Timestamp(echeance).normalize()
    except (TypeError, ValueError):
        return math.nan
    if pd.isna(reglement) or pd.isna(echeance):
        return math.nan
    if echeance <= reglement:
        return (echeance - reglement).days / 365.0
    frequence = max(int(frequence or 1), 1)
    pas = pd.DateOffset(months=int(round(12 / frequence)))
    prochaine, periodes_entieres = echeance, 0
    while prochaine - pas > reglement:
        prochaine = prochaine - pas
        periodes_entieres += 1
        if periodes_entieres > 1200:  # garde-fou : échéance aberrante
            return math.nan
    precedente = prochaine - pas
    jpc = max((prochaine - precedente).days, 1)
    jjc = (prochaine - reglement).days
    return (periodes_entieres + jjc / jpc) / frequence


def _temps_flux(T: float):
    """Temps (en années) des coupons annuels jusqu'à l'échéance T (>0)."""
    if T <= 0:
        return []
    frac = T - math.floor(T)
    if frac < 1e-9:  # échéance sur un anniversaire entier : coupons à 1, 2, …, T
        return [float(k) for k in range(1, int(round(T)) + 1)]
    return [frac + k for k in range(0, int(math.floor(T)) + 1)]  # frac … T


def flux(T: float, coupon: float, mode: str):
    """Renvoie (temps, flux) pour un nominal de 1."""
    temps = _temps_flux(T)
    if not temps:
        return [], []
    if coupon == 0:  # BAT / zéro-coupon
        return [T], [1.0]
    n = len(temps)
    mode = ("" if mode is None else str(mode)).strip().upper()
    if mode in ("IF", "0", ""):  # in fine (bullet)
        cf = [coupon] * n
        cf[-1] += 1.0
        return temps, cf
    # amortissable : amortissement constant du principal, intérêt sur l'encours
    cf, encours, amort = [], 1.0, 1.0 / n
    for _ in range(n):
        cf.append(coupon * encours + amort)
        encours -= amort
    return temps, cf


def methode(coupon: float, mode: str) -> str:
    if coupon == 0:
        return "Zéro-coupon"
    mode = ("" if mode is None else str(mode)).strip().upper()
    return "Exacte (in fine)" if mode in ("IF", "0", "") else "Approx. (amortissable)"


def metriques(T: float, coupon: float, y: float, mode: str) -> dict:
    """Duration de Macaulay, duration modifiée, convexité, DV01 (nominal = 1)."""
    temps, cf = flux(T, coupon, mode)
    vide = {"macaulay": math.nan, "modifiee": math.nan,
            "convexite": math.nan, "dv01": math.nan, "prix_theorique": math.nan}
    if not temps or y is None or math.isnan(y) or y <= -0.999:
        return vide
    actualises = [c * (1 + y) ** (-t) for t, c in zip(temps, cf)]
    prix = sum(actualises)
    if prix <= 0:
        return vide
    macaulay = sum(t * a for t, a in zip(temps, actualises)) / prix
    modifiee = macaulay / (1 + y)
    convexite = sum(t * (t + 1) * c * (1 + y) ** (-t - 2)
                    for t, c in zip(temps, cf)) / prix
    return {"macaulay": macaulay, "modifiee": modifiee, "convexite": convexite,
            "dv01": modifiee * prix * 1e-4, "prix_theorique": prix}
