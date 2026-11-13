# -*- coding: utf-8 -*-
"""Analyse d'horizon : ce que rapporte un titre selon la durée de détention et les taux.

Interface du moteur obligataire de ``traitements/simulateur.py`` (analyse d'horizon, grille
horizon × choc, point d'indifférence, convexité, arbitrage conserver ou vendre), qui calculait
déjà tout cela sans écran pour le montrer.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from traitements import simulateur as sim

from plateforme.moteur import formats as fmt
from plateforme.ui import composants as ui, etat, graphiques as gr, theme

ctx = etat.contexte()
univers = etat.univers()
date = etat.date_reference()

ui.entete("Outils", "Analyse d'horizon",
          "Pour un titre : ce que rapporte sa détention jusqu'à une date choisie, d'où vient ce "
          "rendement, à partir de quelle hausse des taux il disparaît, et s'il vaut mieux "
          "conserver ou vendre une position.",
          ui.pastilles_fraicheur(ctx["fraicheur"], ["Courbes de taux", "Marché secondaire"]))

positions = etat.positions()
detenus = set(positions["ISIN"])
catalogue = univers[univers["Maturité (années)"] > 0.3].sort_values(
    ["Séances", "Encours (Mds FCFA)"], ascending=False)
libelles = {
    l.ISIN: ("● " if l.ISIN in detenus else "") + f"{l.ISIN} · {l.Pays} · {l.Instrument}"
            + (f" {fmt.nombre(l.Coupon * 100, 2)} %" if pd.notna(l.Coupon) and l.Coupon else "")
            + f" · {fmt.date_courte(l.Échéance)}"
    for l in catalogue[["ISIN", "Pays", "Instrument", "Coupon", "Échéance"]].itertuples()}

with ui.carte("hypotheses", "Titre et hypothèses",
              "Les titres détenus dans le portefeuille sont marqués d'un point. Les taux "
              "proposés par défaut sont ceux du modèle au "
              f"{fmt.date_courte(date)}."):
    c1, c2 = st.columns([2.4, 1])
    isin = c1.selectbox("Titre", list(libelles), format_func=libelles.get, key="horizon_isin")
    titre = univers[univers["ISIN"] == isin].iloc[0]
    nominal = c2.number_input("Nominal (M FCFA)", 10.0, 500_000.0, 1_000.0, 50.0,
                              key="horizon_nominal") * 1e6
    maturite_mois = int(titre["Maturité (années)"] * 12)
    c1, c2, c3, c4 = st.columns(4)
    taux_achat = c1.number_input("Rendement d'achat (%)", 0.5, 30.0,
                                 round(float(titre["Rendement"]) * 100, 2), 0.05, format="%.2f",
                                 key=f"horizon_achat_{isin}") / 100
    horizon_mois = c2.slider("Horizon de détention (mois)", 1, max(maturite_mois, 2),
                             min(12, max(maturite_mois, 2)), key=f"horizon_mois_{isin}")
    reinvestissement = c3.number_input("Taux de replacement des coupons (%)", 0.0, 30.0,
                                       round(float(titre["Rendement"]) * 100, 2), 0.05,
                                       format="%.2f", key=f"horizon_reinv_{isin}") / 100
    choc = c4.slider("Variation du rendement d'ici l'horizon (pb)", -300, 300, 0, 25,
                     key=f"horizon_choc_{isin}")

obligation = sim.Titre(echeance=titre["Échéance"],
                       coupon=0.0 if pd.isna(titre["Coupon"]) else float(titre["Coupon"]),
                       date_jouissance=None if pd.isna(titre["Jouissance"]) else titre["Jouissance"],
                       amortissement=titre["Mode"], differe_annees=int(titre["Différé"] or 0),
                       pays=titre["Pays"], isin=isin)
horizon = pd.Timestamp(date) + pd.DateOffset(months=int(horizon_mois))
resultat = sim.analyse_horizon(obligation, date, taux_achat, horizon, taux_achat + choc / 10_000,
                               reinvestissement, nominal)
coussin = sim.choc_indifference(obligation, date, taux_achat, horizon, reinvestissement, nominal)
couleur = theme.couleur_pays(titre["Pays"])

if pd.isna(resultat.get("Gain")):
    st.info("Analyse impossible pour ce titre à cet horizon.")
    st.stop()

onglet_scenario, onglet_grille, onglet_convexite, onglet_arbitrage = ui.onglets(
    ["Scénario", "Grille horizon et taux", "Convexité", "Conserver ou vendre"], "horizon")

# ------------------------------------------------------------------- scénario
with onglet_scenario:
    ui.kpis([
        ui.indicateur("Investissement", fmt.montant(resultat["Investissement"]),
                      note=f"Prix {fmt.nombre(resultat['Prix payé'] * 100, 2)} % coupon couru "
                           "compris"),
        ui.indicateur("Valeur à l'horizon", fmt.montant(resultat["Valeur finale"]),
                      note=f"Au {fmt.date_courte(horizon)}"),
        ui.indicateur("Gain", fmt.montant(resultat["Gain"], signe=True),
                      sens="bon" if resultat["Gain"] >= 0 else "mauvais",
                      note=f"{fmt.pourcent(resultat['Rendement cumulé'], 2, signe=True)} cumulés"),
        ui.indicateur("Rendement annualisé", fmt.pourcent(resultat["Rendement total"]),
                      note=f"Rendement d'achat : {fmt.pourcent(taux_achat)}"),
        ui.indicateur("Coussin", fmt.points_base(coussin, signe=False) if pd.notna(coussin)
                      else fmt.ABSENT,
                      note="Hausse du rendement qui annulerait le gain"),
    ])
    gauche, droite = st.columns([1.2, 1], gap="medium")
    with gauche, ui.carte("cascade", "D'où vient le gain",
                          "En millions de FCFA. Les quatre effets s'additionnent exactement."):
        effets = {"Coupons perçus": resultat["Coupons perçus"],
                  "Réinvestissement": resultat["Effet de réinvestissement"],
                  "Portage du prix": resultat["Effet de portage"],
                  "Effet des taux": resultat["Effet taux"]}
        gr.afficher(gr.cascade(list(effets), [v / 1e6 for v in effets.values()], total="Gain",
                               unite="M FCFA", decimales=1, hauteur=340), "horizon_cascade")
    with droite, ui.carte("lecture", "Lecture du scénario"):
        sens_choc = ("sans variation du rendement" if choc == 0 else
                     f"avec un rendement {'en hausse' if choc > 0 else 'en baisse'} de "
                     f"{abs(choc)} pb à l'horizon")
        phrases = [
            f"Acheté à {fmt.pourcent(taux_achat)} et conservé {fmt.pluriel(horizon_mois, 'mois', 'mois')}"
            f" {sens_choc}, le titre rapporterait {fmt.montant(resultat['Gain'], signe=True)}, "
            f"soit {fmt.pourcent(resultat['Rendement total'])} par an.",
            f"Les coupons encaissés en apportent {fmt.montant(resultat['Coupons perçus'])} et "
            f"leur replacement à {fmt.pourcent(reinvestissement)} "
            f"{fmt.montant(resultat['Effet de réinvestissement'])}.",
            f"Le prix du titre, s'il revient vers le pair en vieillissant, apporte "
            f"{fmt.montant(resultat['Effet de portage'], signe=True)} ; la variation de rendement "
            f"choisie y ajoute {fmt.montant(resultat['Effet taux'], signe=True)}.",
        ]
        if pd.notna(coussin):
            phrases.append(f"Il faudrait que le rendement du titre monte de "
                           f"{fmt.nombre(coussin, 0)} pb d'ici l'horizon pour effacer tout le "
                           "gain : c'est la marge d'erreur de la position.")
        if resultat["Nominal résiduel à l'horizon"] <= 0:
            phrases.append("L'horizon dépasse l'échéance : le titre est remboursé avant, le "
                           "capital est replacé au taux de replacement.")
        ui.faits(phrases)

# ------------------------------------------------------------ grille horizon et taux
with onglet_grille:
    horizons = [m for m in (3, 6, 12, 18, 24, 36, 48, 60) if m <= maturite_mois] or [1]
    chocs = [-200, -100, -50, 0, 50, 100, 200]
    grille = sim.matrice_horizon(obligation, date, taux_achat, horizons, chocs, reinvestissement,
                                 nominal)
    tableau = grille.pivot(index="Horizon (mois)", columns="Choc (pb)", values="Rendement total")
    tableau.index = [f"{h} mois" for h in tableau.index]
    with ui.carte("grille", "Rendement annualisé selon l'horizon et la variation des taux",
                  "En lignes, la durée de détention ; en colonnes, la variation du rendement du "
                  "titre d'ici là. Plus la case est foncée, plus le rendement est élevé."):
        st.markdown(ui.grille_thermique(
            tableau, lambda v: fmt.nombre(v * 100, 2), polarite=False,
            entetes=[fmt.points_base(c) for c in tableau.columns],
            premiere_colonne="Rendement annualisé en %"), unsafe_allow_html=True)
        negatifs = (tableau < 0).sum().sum()
        ui.lecture(f"Plus l'horizon est long, moins une variation de taux pèse : le portage a le "
                   f"temps de compenser l'effet prix. Sur cette grille, "
                   f"{fmt.pluriel(negatifs, 'case')} sur {tableau.size} "
                   f"{'donnent' if negatifs > 1 else 'donne'} un rendement négatif.")
        ui.donnees(grille.drop(columns="Horizon"), f"grille_horizon_{isin}",
                   {"Rendement total": fmt.pourcent, "Gain": fmt.entier})

# --------------------------------------------------------------------- convexité
with onglet_convexite:
    courbe = sim.courbe_prix_taux(obligation, date, taux_achat, 300, 25)
    with ui.carte("convexite", "Variation du prix pour une variation du rendement",
                  "Prix réel recalculé, comparé à l'approximation par la duration. L'écart entre "
                  "les deux est la convexité : elle joue en faveur du porteur dans les deux sens."):
        j = theme.jetons()
        figure = go.Figure()
        figure.add_trace(go.Scatter(x=courbe["Choc (pb)"], y=courbe["Variation (duration)"] * 100,
                                    name="Approximation par la duration", mode="lines",
                                    line=dict(color=j["attenue"], width=2, dash="dash"),
                                    hovertemplate="%{y:.2f} %<extra>Duration</extra>"))
        figure.add_trace(go.Scatter(x=courbe["Choc (pb)"], y=courbe["Variation"] * 100,
                                    name="Prix recalculé", mode="lines", line=dict(color=couleur,
                                                                                   width=2.4),
                                    hovertemplate="%{y:.2f} %<extra>Prix</extra>"))
        figure.update_layout(**gr.disposition(360), hovermode="x unified")
        figure.update_xaxes(title_text="Variation du rendement (pb)", zeroline=True,
                            showgrid=True, gridcolor=j["trait"])
        figure.update_yaxes(title_text="Variation du prix", ticksuffix=" %", zeroline=True)
        gr.afficher(figure, "horizon_convexite")
        metriques = sim.metriques(obligation, taux_achat, date)
        # Le choc lu est celui de l'onglet Scénario s'il est réglé, sinon une hausse de 200 pb.
        choc_lu = int(round(choc / 25) * 25) if choc else 200
        haut = courbe[courbe["Choc (pb)"] == choc_lu]
        if len(haut):
            variation_prix = haut["Variation"].iloc[0]
            ecart = (abs(variation_prix) - abs(haut["Variation (duration)"].iloc[0])) * 100
            ui.lecture(f"Duration modifiée {fmt.nombre(metriques['Duration modifiée'])}, "
                       f"convexité {fmt.nombre(metriques['Convexité'], 1)}. Pour une "
                       f"{'hausse' if choc_lu > 0 else 'baisse'} de {abs(choc_lu)} pb du "
                       f"rendement, le prix {'baisserait' if variation_prix < 0 else 'monterait'}"
                       f" de {fmt.pourcent(abs(variation_prix), 2)}, soit "
                       f"{fmt.nombre(abs(ecart), 2)} point de "
                       f"{'plus' if ecart > 0 else 'moins'} que ne l'indique la duration "
                       "seule.")

# ------------------------------------------------------------ conserver ou vendre
with onglet_arbitrage:
    position = positions[positions["ISIN"] == isin]
    with ui.carte("position", "La position",
                  "Pour un titre détenu : prix et date d'achat, puis les conditions d'un "
                  "arbitrage entre conserver et vendre pour replacer."):
        c1, c2, c3, c4 = st.columns(4)
        prix_defaut = (float(position["Prix de revient (%)"].iloc[0])
                       if len(position) and pd.notna(position["Prix de revient (%)"].iloc[0])
                       else round(float(titre["Prix pied de coupon"]) * 100, 2))
        date_defaut = (position["Date d'achat"].iloc[0]
                       if len(position) and pd.notna(position["Date d'achat"].iloc[0])
                       else pd.Timestamp(date) - pd.DateOffset(months=6))
        date_achat = c1.date_input("Date d'achat", value=pd.Timestamp(date_defaut).date(),
                                   max_value=pd.Timestamp(date).date(), format="DD/MM/YYYY",
                                   key=f"arb_date_{isin}")
        prix_achat = c2.number_input("Prix d'achat pied de coupon (%)", 50.0, 150.0, prix_defaut,
                                     0.05, format="%.2f", key=f"arb_prix_{isin}") / 100
        replacement = c3.number_input("Taux de replacement si vente (%)", 0.0, 30.0,
                                      round(reinvestissement * 100, 2), 0.05, format="%.2f",
                                      key=f"arb_replacement_{isin}") / 100
        frais = c4.number_input("Frais de vente (pb)", 0.0, 200.0, 10.0, 5.0,
                                key=f"arb_frais_{isin}") / 10_000
    taux_marche = float(titre["Rendement"])
    situation = sim.position(obligation, pd.Timestamp(date_achat), prix_achat, date, taux_marche,
                             nominal, frais_vente=frais)
    arbitrage = sim.conserver_ou_vendre(obligation, date, taux_marche, replacement, nominal,
                                        frais, horizon)
    if not situation or not arbitrage:
        st.info("Arbitrage non calculable pour ce titre à ces dates.")
    else:
        ui.kpis([
            ui.indicateur("Résultat depuis l'achat", fmt.montant(situation["Résultat total"],
                                                                 signe=True),
                          sens="bon" if situation["Résultat total"] >= 0 else "mauvais",
                          note=f"Coupons {fmt.montant(situation['Coupons perçus'])} compris"),
            ui.indicateur("Rendement réalisé", fmt.pourcent(situation["TRI réalisé"]),
                          note="Taux de rendement interne depuis l'achat"),
            ui.indicateur("Rendement si conservé", fmt.pourcent(
                arbitrage["Rendement de la conservation"]),
                note=f"Jusqu'au {fmt.date_courte(arbitrage['Horizon'])}"),
            ui.indicateur("Taux de replacement d'indifférence",
                          fmt.pourcent(arbitrage["Taux de replacement d'indifférence"]),
                          note="Au-dessus, vendre et replacer l'emporte"),
        ])
        conserver = arbitrage["Écart (conserver − vendre)"] >= 0
        taux_achat_realise = situation["Taux d'achat"]
        ui.lecture(
            f"À l'horizon du {fmt.date_courte(arbitrage['Horizon'])}, conserver le titre "
            f"donnerait {fmt.montant(arbitrage['Valeur en conservant'])}, le vendre aujourd'hui "
            f"et replacer à {fmt.pourcent(replacement)} "
            f"{fmt.montant(arbitrage['Valeur en vendant et replaçant'])} : "
            + (f"conserver l'emporte de {fmt.montant(abs(arbitrage['Écart (conserver − vendre)']))}."
               if conserver else
               f"vendre l'emporte de {fmt.montant(abs(arbitrage['Écart (conserver − vendre)']))}.")
            + " Le prix d'achat n'entre pas dans ce choix : seul compte ce que chaque branche "
            "rapporte à partir d'aujourd'hui.")
        st.markdown(ui.liste_html(["", ""], [
            ["Prix d'achat (rendement)", f"{fmt.nombre(prix_achat * 100, 2)} % "
                                         f"({fmt.pourcent(taux_achat_realise)})"],
            ["Prix de marché aujourd'hui", f"{fmt.nombre(situation['Prix de marché pied de coupon'] * 100, 2)} % "
                                           f"({fmt.pourcent(taux_marche)})"],
            ["Variation du rendement depuis l'achat",
             fmt.points_base(situation["Variation de taux depuis l'achat (pb)"])],
            ["Produit de cession net de frais", fmt.montant(situation["Produit de cession net"])],
            ["Plus-value de cours", fmt.montant(situation["Plus-value de cours"], signe=True)],
        ], fort=1), unsafe_allow_html=True)

ui.methode("Moteur obligataire du dépôt (`traitements/simulateur.py`) : échéancier daté construit "
           "depuis l'échéance, rendement actuariel Exact/365 à composition annuelle, prix en "
           "pourcentage du nominal résiduel. Les effets d'horizon s'additionnent exactement : "
           "coupons perçus, réinvestissement de ces coupons, portage du prix à rendement "
           "inchangé et effet de la variation de rendement. Ce sont des scénarios, pas des "
           "prévisions.")

ui.pied()
