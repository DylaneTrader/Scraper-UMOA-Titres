# -*- coding: utf-8 -*-
"""Bulletin mensuel des statistiques de la BCEAO : lecture des tableaux, sans réseau.

Les pages d'essai reprennent le texte extrait des bulletins réels (septembre 2026, mai
2020, avril 2018), avec leurs variantes de présentation.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

from traitements import bulletin_bceao as bb, politique_monetaire as pm  # noqa: E402

PAGE_2026 = """2.2 – Secteur financier
2.2.1 – Taux directeurs de la banque centrale, taux et montants de refinancement sur le marché monétaire
2.2.1.1. - Taux directeurs de la banque centrale
Date de Taux de prêt marginal Taux minimum de soumission aux injections de liquidité
modification Niveau (%) Variation (en point de %) Niveau (%) Variation (en point de %)
2016 16-dec 4,50 1,00 2,50 0,00
2020 24-juin 4,00 -0,50 2,00 -0,50
2022 16-juin 4,25 0,25 2,25 0,25
2025 16-juin 5,25 -0,25 3,25 -0,25
2026 16-mars 5,00 -0,25 3,00 -0,25
Source : BCEAO.
2.2.1.2. - Taux et montants de refinancement sur le marché monétaire
Taux moyen pondéré Montant de refinancement accordé (*)
Date adjudicatio (e n n h % eb ) domadaire adjudicat ( i e o n n % m ) ensuelle
avril-2026 3,3821 6 794,86 6 840,26
7 avril 2026 3,4157 6 863,05 6 908,17
14 avril 2026 3,3869 6 781,25 6 826,37
Source : BCEAO. (*) : La situation mensuelle correspond à l'encours de la dernière semaine du mois."""

PAGE_2020 = """2.2 – Secteur financier
2.2.1.1. - TAUX DIRECTEURS DE LA BANQUE CENTRALE
Date de Taux minimum de soumission aux injections de
Taux de prêt marginal
liquidité
modification
Niveau variation Niveau Variation
2013 19-juin 4,00 -0,25 3,00 -0,25
2013 19-mar 3,75 -0,25 2,75 -0,25
17-sept 3,50 -0,25 2,50 -0,25
2016 16-dec 4,50 1,00 2,50 0,00
2.2.1.1. - TAUX DU MARCHE MONETAIRE
Taux moyen pondéré
Adjudication hebdomadaire Adjudication mensuelle
Date
Janvier 2020 3,2587
7 janvier 2020 3,6589
14 janvier 2020 3,3318 3,9200
Source : BCEAO."""

PAGE_RESERVES = """2.2.6 – Réserves obligatoires
2.2.6.1 – Coefficients de réserves obligatoires applicables aux banques (en %)
Bénin Burkina Côte d'Ivoire Guinée-Bissau Mali Niger Sénégal Togo
Du 16 octobre 1993 au 15 août 1998 1,5 1,5 1,5 - 1,5 1,5 1,5 1,5
Du 16 août au 15 novembre 1998 9,0 9,0 9,0 5,0 9,0 5,0 5,0 9,0
Du 16 décembre 2010 au 15 mars 2012 7,0 7,0 7,0 7,0 7,0 7,0 7,0 7,0
Du 16 mars 2012 au 15 mars 2017 5,0 5,0 5,0 5,0 5,0 5,0 5,0 5,0
Depuis le 16 mars 2017 3,0 3,0 3,0 3,0 3,0 3,0 3,0 3,0
Source : BCEAO.
2.2.6.2 - Coefficients de réserves obligatoires applicables aux établissements financiers (en %)"""

INFLATION_2026 = """2.3.2 Inflation dans l'UEMOA
Tableau 2.3.2.1 : Evolution de l'inflation dans les pays membres de l'UEMOA (%)
2023 2024 2025 sept.-25 juin-26 juil.-26 août-26 sept.-26
Bénin 2,7 1,2 1,1 2,3 -0,4 0,0 0,1 1,9
Côte d'Ivoire 4,4 3,5 0,1 -0,2 1,8 1,9 1,2 1,6
Guinée-Bissau 7,2 3,7 0,9 -1,8 -1,0 -0,3 -0,5 -0,7
UEMOA 3,7 3,5 0,0 -1,4 0,8 1,2 1,3 1,9
Sources : Instituts Nationaux de la Statistique, BCEAO.
Tableau 2.3.2.2 : Contributions à l'inflation en glissement annuel dans l'UEMOA (en point de %)"""

INFLATION_2018 = """Tableau 2.3.2.1 : Evolution de l'inflation dans les pays membres de l'UEMOA
Moyenne annuelle (%) Glissement annuel (%)
2016 2017 Avr 17 Fevr 18 Mar 18 Avr 18
Burkina -0,2 0,4 -0,2 2,1 1,4 1,2
UEMOA 0,3 0,8 0,3 0,8 1,1 1,3
Sources : Instituts Nationaux de la Statistique, BCEAO."""


def test_nombres_et_mois():
    # Une année (quatre chiffres collés) n'est pas un montant : seuls les milliers séparés
    # par une espace en sont.
    assert bb.nombres("7 avril 2026 3,4157 6 863,05 -0,25") == [7, 3.4157, 6863.05, -0.25]
    for texte, numero in (("sept.", 9), ("Fevr", 2), ("juil", 7), ("Avril", 4), ("déc", 12),
                          ("mar", 3)):
        assert bb.mois(texte) == numero
    assert bb.mois_du_bulletin("Bulletin mensuel des statistiques - Septembre 2026") == \
        pd.Timestamp("2026-09-01")
    assert bb.mois_du_bulletin("Bulletin Mensuel des Statistiques Bulletin mensuel des "
                               "statistiques - Avril 2018 31 mai 2018") == \
        pd.Timestamp("2018-04-01")


def test_taux_directeurs():
    recent = bb.taux_directeurs([PAGE_2026])
    assert len(recent) == 5
    assert recent.iloc[-1][["Jour", "Mois"]].tolist() == [16, 3]
    assert recent.iloc[-1]["Taux directeur"] == pytest.approx(0.03)
    assert recent.iloc[0]["Variation du guichet"] == pytest.approx(0.01)
    ancien = bb.taux_directeurs([PAGE_2020])
    # L'année manque sur une ligne : elle est rattachée plus tard, pas devinée ici.
    assert len(ancien) == 4 and np.isnan(ancien.iloc[2]["Année imprimée"])


def test_refinancement():
    recent = bb.refinancement([PAGE_2026])
    assert list(recent["Date"]) == [pd.Timestamp("2026-04-07"), pd.Timestamp("2026-04-14")]
    assert recent.iloc[0]["Adjudication hebdomadaire"] == pytest.approx(0.034157)
    assert recent.iloc[0]["Refinancement aux banques (Mds FCFA)"] == pytest.approx(6863.05)
    ancien = bb.refinancement([PAGE_2020])
    assert ancien.iloc[1]["Adjudication mensuelle"] == pytest.approx(0.0392)
    assert np.isnan(ancien.iloc[0]["Adjudication mensuelle"])


def test_reserves_obligatoires():
    reserves = bb.reserves_obligatoires([PAGE_RESERVES])
    assert list(reserves["Début"]) == [pd.Timestamp(d) for d in (
        "1993-10-16", "1998-08-16", "2010-12-16", "2012-03-16", "2017-03-16")]
    assert np.isnan(reserves.iloc[0]["Guinée-Bissau"])
    assert reserves.iloc[-1]["Togo"] == pytest.approx(0.03)


def test_inflation():
    recent = bb.inflation([INFLATION_2026])
    union = recent[recent["Pays"] == "UEMOA"].set_index("Date")
    assert union.loc[pd.Timestamp("2026-09-01"), "Inflation"] == pytest.approx(0.019)
    assert union.loc[pd.Timestamp("2025-12-31"), "Période"] == "Année"
    assert set(recent["Pays"]) == {"Bénin", "Côte d'Ivoire", "Guinée-Bissau", "UEMOA"}
    ancien = bb.inflation([INFLATION_2018])
    burkina = ancien[ancien["Pays"] == "Burkina Faso"].set_index("Date")["Inflation"]
    assert burkina[pd.Timestamp("2018-02-01")] == pytest.approx(0.021)
    assert burkina[pd.Timestamp("2017-04-01")] == pytest.approx(-0.002)


def test_cumul_le_plus_recent_l_emporte():
    ancien = pd.DataFrame({"Pays": ["UEMOA"], "Période": ["Mois"],
                           "Date": [pd.Timestamp("2026-08-01")], "Inflation": [0.012],
                           "Bulletin": [pd.Timestamp("2026-08-01")]})
    revise = ancien.assign(Inflation=0.013, Bulletin=pd.Timestamp("2026-09-01"))
    cumul = bb.cumuler(ancien, revise, ["Pays", "Période", "Date"])
    assert len(cumul) == 1 and cumul.iloc[0]["Inflation"] == pytest.approx(0.013)


def test_dates_d_effet_du_bulletin():
    """Le bulletin donne les dates d'effet officielles ; l'année imprimée, parfois décalée,
    n'est pas utilisée : chaque ligne est rattachée à la réunion qui a fixé ces taux."""
    decisions = pd.DataFrame({
        "Date de réunion": pd.to_datetime(["2012-03-07", "2012-06-11", "2013-03-06",
                                           "2016-12-06"]),
        "Taux directeur": [0.0325, 0.03, 0.0275, 0.025],
        "Guichet de prêt marginal": [0.0425, 0.04, 0.0375, 0.045],
        "Variation (pb)": [0.0, -25.0, -25.0, 0.0],
        "Variation du guichet (pb)": [0.0, -25.0, -25.0, 100.0]})
    effets = bb.rapprocher_modifications(bb.taux_directeurs([PAGE_2020]), decisions)
    effets = effets.set_index("Date de réunion")["Date d'effet (bulletin)"]
    assert effets[pd.Timestamp("2012-06-11")] == pd.Timestamp("2012-06-19")
    assert effets[pd.Timestamp("2013-03-06")] == pd.Timestamp("2013-03-19")
    assert effets[pd.Timestamp("2016-12-06")] == pd.Timestamp("2016-12-16")


def test_decisions_completees_par_le_bulletin():
    texte = ("Le Comité de Politique Monétaire a décidé, à l'issue de sa réunion tenue le "
             "6 décembre 2016, de maintenir le taux minimum de soumission aux opérations "
             "d'appels d'offres d'injection de liquidité et le taux d'intérêt du guichet de "
             "prêt marginal, respectivement à 2,50% et à 4,50%.")
    precedent = ("Le Comité a décidé de maintenir inchangés le taux minimum de soumission aux "
                 "opérations d'appels d'offres d'injection de liquidité et le taux d'intérêt "
                 "du guichet de prêt marginal, respectivement à 2,50% et à 3,50%.")
    communiques = pd.DataFrame({
        "Date de réunion": [pd.NaT, pd.NaT], "Date de publication": [pd.NaT, pd.NaT],
        "Titre": ["Réunion du Comité de Politique Monétaire du 1er septembre 2016",
                  "Réunion du Comité de Politique Monétaire du 6 décembre 2016"],
        "Lien": ["a", "b"], "Texte": [precedent, texte]})
    reserves = bb.reserves_obligatoires([PAGE_RESERVES])
    decisions = pm.construire_decisions(communiques, bb.taux_directeurs([PAGE_2026]), reserves)
    decembre = decisions.iloc[-1]
    assert decembre["Date d'effet"] == pd.Timestamp("2016-12-16")
    assert decembre["Source de la date d'effet"] == pm.SOURCE_BULLETIN
    assert decembre["Écart de date d'effet (jours)"] == 9  # convention : lendemain, le 7
    assert decembre["Réserves obligatoires"] == pytest.approx(0.05)
