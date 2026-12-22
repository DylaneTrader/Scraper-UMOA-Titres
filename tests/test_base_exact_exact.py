# -*- coding: utf-8 -*-
"""Base Exact/Exact des OAT (Convention n° 001 MTP/09/2021 du marché secondaire, § 10 et 2.6.2).

Le cas qui distingue Exact/Exact d'Exact/365 est une période de coupon qui contient un
29 février : elle compte 366 jours, et la fraction de période Jjc / Jpc se calcule sur 366.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))
sys.path.insert(0, str(RACINE / "scripts"))

import finance  # noqa: E402
from traitements import simulateur as sim  # noqa: E402

# Période de coupon 01/03/2027 -> 01/03/2028 : contient le 29/02/2028, soit 366 jours.
JOUISSANCE = pd.Timestamp("2027-03-01")
ECHEANCE = pd.Timestamp("2030-03-01")
REGLEMENT = pd.Timestamp("2027-09-01")  # 184 jours courus, 182 jours avant le coupon
COUPON = 0.065


def _oat(**options) -> sim.Titre:
    return sim.Titre(echeance=ECHEANCE, coupon=COUPON, date_jouissance=JOUISSANCE, **options)


def _prix_convention_in_fine(taux: float, reglement: pd.Timestamp) -> tuple[float, float]:
    """Formule 2.6.2 de la Convention, F = 1, recopiée terme à terme (en fraction du nominal).

    P = 1 / (1 + Tx)^(Jjc/Jpc) × [ 1 / (1 + Tx)^(NC−1) + CPN × Σ_{k=1..NC} 1 / (1 + Tx)^(k−1) ] − IC
    avec IC = CPN × Jdc / Jpc. Rend (prix pied de coupon, IC).
    """
    coupons = [ECHEANCE - pd.DateOffset(years=k) for k in range(0, 10)]
    coupons = sorted(d for d in coupons if d > reglement)
    prochain = coupons[0]
    precedent = prochain - pd.DateOffset(years=1)
    jpc = (prochain - precedent).days
    jjc = (prochain - reglement).days
    jdc = (reglement - precedent).days
    nc = len(coupons)
    somme = sum(1 / (1 + taux) ** (k - 1) for k in range(1, nc + 1))
    total = (1 / (1 + taux) ** (jjc / jpc)) * (1 / (1 + taux) ** (nc - 1) + COUPON * somme)
    ic = COUPON * jdc / jpc
    return total - ic, ic


def test_periode_bissextile_compte_366_jours():
    t = finance.annees_exact_exact(REGLEMENT, ECHEANCE)
    assert abs(t - (2 + 182 / 366)) < 1e-12
    # Exact/365 aurait donné 2,4986 (912 jours / 365) au lieu de 2,4973.
    assert abs(t - 912 / 365) > 1e-3


def test_hors_annee_bissextile_identique_a_exact_365():
    reglement = pd.Timestamp("2028-09-01")  # période 01/03/2028 -> 01/03/2029 : 365 jours
    t = finance.annees_exact_exact(reglement, ECHEANCE)
    assert abs(t - (1 + 181 / 365)) < 1e-12


def test_reglement_un_jour_de_coupon_donne_un_nombre_entier_de_periodes():
    assert finance.annees_exact_exact(pd.Timestamp("2028-03-01"), ECHEANCE) == 2.0


def test_simulateur_suit_la_formule_de_la_convention():
    for taux in (0.05, 0.065, 0.08):
        attendu, ic = _prix_convention_in_fine(taux, REGLEMENT)
        prix = sim.prix_depuis_taux(_oat(), taux, REGLEMENT)
        assert abs(prix["Prix pied de coupon"] - attendu) < 1e-12
        assert abs(prix["Coupon couru"] - ic) < 1e-12


def test_coupon_couru_sur_366_jours():
    couru = sim.coupon_couru(_oat(), REGLEMENT)
    assert abs(couru - COUPON * 184 / 366) < 1e-12


def test_pair_exact_a_une_date_de_coupon_meme_avec_un_29_fevrier():
    prix = sim.prix_depuis_taux(_oat(), COUPON, JOUISSANCE)
    assert abs(prix["Prix total"] - 1.0) < 1e-12


def test_aller_retour_prix_taux():
    prix = sim.prix_depuis_taux(_oat(), 0.071, REGLEMENT)["Prix pied de coupon"]
    assert abs(sim.taux_depuis_prix(_oat(), prix, REGLEMENT) - 0.071) < 1e-9


def test_finance_et_simulateur_concordent_sur_un_in_fine():
    taux = 0.07
    t = finance.annees_exact_exact(REGLEMENT, ECHEANCE)
    analytique = finance.metriques(t, COUPON, taux, "IF")
    simule = sim.metriques(_oat(), taux, REGLEMENT)
    assert abs(analytique["prix_theorique"] - simule["Prix total"]) < 1e-12
    assert abs(analytique["macaulay"] - simule["Duration Macaulay"]) < 1e-12


def test_bat_inchange_en_exact_365():
    bat = sim.Titre(echeance=pd.Timestamp("2028-03-15"), coupon=0.0,
                    date_jouissance=pd.Timestamp("2027-09-15"))
    jours = (pd.Timestamp("2028-03-15") - pd.Timestamp("2027-09-15")).days
    attendu = 1.06 ** (-jours / 365)
    prix = sim.prix_depuis_taux(bat, 0.06, pd.Timestamp("2027-09-15"))["Prix total"]
    assert abs(prix - attendu) < 1e-12


def test_horizon_traversant_un_29_fevrier_rend_le_taux_d_achat():
    resultat = sim.analyse_horizon(_oat(), REGLEMENT, 0.07, pd.Timestamp("2029-06-01"),
                                   0.07, 0.07, 10_000_000)
    assert abs(resultat["Rendement total"] - 0.07) < 1e-9
    duree = sim.duree_actuarielle(_oat(), REGLEMENT, pd.Timestamp("2029-06-01"))
    assert abs(resultat["Durée (années)"] - duree) < 1e-12
    assert np.isclose(duree, 182 / 366 + 1 + 92 / 365)
