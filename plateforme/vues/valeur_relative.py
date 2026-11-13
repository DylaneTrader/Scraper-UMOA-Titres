# -*- coding: utf-8 -*-
"""Valeur relative : quels titres se traitent au-dessus ou au-dessous de leur courbe."""
from __future__ import annotations

import numpy as np
import pandas as pd
import streamlit as st

from plateforme import config
from plateforme.moteur import attribution, commentaires as com, formats as fmt
from plateforme.ui import composants as ui, etat, graphiques as gr, theme

ctx = etat.contexte()
univers = etat.univers()
source = etat.courbes()
date = etat.date_reference()

ui.entete("Marchés", "Valeur relative",
          "Pour chaque titre traité récemment, l'écart entre son rendement et la courbe de son "
          "émetteur, comparé à ce que paient les autres titres du même Trésor.",
          ui.pastilles_fraicheur(ctx["fraicheur"], ["Courbes de taux", "Marché secondaire"]))

c1, c2, c3 = st.columns([2.2, 1, 1])
pays_choisis = c1.pills("Émetteurs", config.PAYS, selection_mode="multi", default=config.PAYS,
                        key="vr_pays") or config.PAYS
pays_choisis = [p for p in config.PAYS if p in pays_choisis]
age_max = c2.select_slider("Dernière transaction depuis moins de", [30, 60, 90, 180], value=90,
                           format_func=lambda j: f"{j} jours", key="vr_age")
classes = c3.multiselect("Liquidité", config.CLASSES_LIQUIDITE,
                         default=config.CLASSES_LIQUIDITE[:3], key="vr_liquidite")

observes = univers[(univers["Source de l'écart"] == "Transaction récente")
                   & univers["Pays"].isin(pays_choisis)
                   & (univers["Jours depuis le dernier échange"] <= age_max)
                   & univers["Liquidité"].isin(classes or config.CLASSES_LIQUIDITE)].copy()
# Écart de chaque titre à l'écart médian de son émetteur : la part propre au titre.
medianes = observes.groupby("Pays")["Écart retenu (pb)"].transform("median")
observes["Écart à l'émetteur (pb)"] = observes["Écart retenu (pb)"] - medianes

if observes.empty:
    st.info("Aucun titre ne répond à ces critères : élargissez l'ancienneté ou la liquidité.")
    st.stop()

dispersion = observes["Écart à l'émetteur (pb)"]
ui.kpis([
    ui.indicateur("Titres observés", fmt.entier(len(observes)),
                  note=f"Sur {fmt.entier((univers['Pays'].isin(pays_choisis)).sum())} titres "
                       "vivants"),
    ui.indicateur("Encours couvert",
                  fmt.pourcent(observes["Encours (Mds FCFA)"].sum()
                               / univers.loc[univers["Pays"].isin(pays_choisis),
                                             "Encours (Mds FCFA)"].sum(), 0),
                  note="Part de l'encours vivant des émetteurs choisis"),
    ui.indicateur("Écart médian à la courbe", fmt.points_base(observes["Écart retenu (pb)"].median()),
                  note="Rendement traité moins courbe publiée"),
    ui.indicateur("Dispersion entre titres",
                  fmt.nombre(dispersion.quantile(0.9) - dispersion.quantile(0.1), 0), unite="pb",
                  note="Entre le 1er et le 9e décile, à émetteur égal"),
])

onglet_carte, onglet_classement, onglet_portage = ui.onglets(
    ["Carte des titres", "Titres décotés et surcotés", "Portage attendu"], "valeur_relative")

COLONNES = ["ISIN", "Pays", "Instrument", "Coupon", "Échéance", "Vie moyenne (années)",
            "Dernier prix", "Rendement", "Taux de courbe", "Écart retenu (pb)",
            "Écart à l'émetteur (pb)", "Dernière transaction", "Séances", "Liquidité",
            "Encours (Mds FCFA)"]
FORMATS = {"Coupon": fmt.pourcent, "Vie moyenne (années)": lambda v: fmt.nombre(v, 1),
           "Dernier prix": lambda v: fmt.nombre(v * 100, 2), "Rendement": fmt.pourcent,
           "Taux de courbe": fmt.pourcent, "Écart retenu (pb)": fmt.points_base,
           "Écart à l'émetteur (pb)": fmt.points_base, "Séances": fmt.entier,
           "Encours (Mds FCFA)": fmt.nombre}

# ------------------------------------------------------------- carte des titres
with onglet_carte:
    gauche, droite = st.columns([1.5, 1], gap="medium")
    with gauche, ui.carte("carte", "Les titres face à la courbe de leur émetteur",
                          "Au-dessus de la courbe, un titre rapporte plus que ce que la courbe "
                          "indique pour sa durée : il est décoté. En dessous, il est surcoté."):
        pays = st.selectbox("Émetteur mis en avant", pays_choisis, key="vr_pays_carte")
        bloc = observes[observes["Pays"] == pays]

        def _texte(sous: pd.DataFrame) -> list[str]:
            return [f"{isin}<br>{fmt.pourcent(r)} · {fmt.points_base(e)} sur la courbe<br>"
                    f"dernier échange le {fmt.date_courte(d)}"
                    for isin, r, e, d in zip(sous["ISIN"], sous["Rendement"],
                                             sous["Écart retenu (pb)"],
                                             sous["Dernière transaction"])]

        courbe = source.points(pays, date)
        lignes = ([{"nom": f"Courbe {pays}", "x": courbe[0], "y": courbe[1] * 100,
                    "couleur": theme.jetons()["encre2"]}] if courbe is not None else [])
        figure = gr.nuage([{"nom": pays, "x": bloc["Vie moyenne (années)"],
                            "y": bloc["Rendement"] * 100, "couleur": theme.couleur_pays(pays),
                            "taille": 11, "texte": _texte(bloc)}],
                          "Vie moyenne du titre (années)", "Rendement", hauteur=400,
                          lignes=lignes)
        figure.update_xaxes(range=[0, max(8.0, float(bloc["Vie moyenne (années)"].max()) + 0.5)
                                   if len(bloc) else 8.0])
        gr.afficher(figure, "vr_carte")
    with droite, ui.carte("ecarts_pays", "Écart médian par émetteur",
                          "Sur les titres observés. Il mesure le décalage entre la courbe "
                          "publiée et le marché, pas la valeur d'un titre."):
        par_pays = observes.groupby("Pays")["Écart retenu (pb)"].agg(["median", "count"]).reindex(
            pays_choisis).dropna().sort_values("median", ascending=False)
        gr.afficher(gr.barres_horizontales(
            list(par_pays.index), par_pays["median"].to_numpy(), "pb", 0, polarite=True,
            texte=[f"{fmt.points_base(m)} · {fmt.pluriel(n, 'titre')}"
                   for m, n in zip(par_pays["median"], par_pays["count"])]), "vr_ecarts_pays")
        constat = ""
        if len(par_pays) > 1:
            constat = (f"Sur les titres traités depuis moins de {age_max} jours, l'écart médian "
                       f"va de {fmt.points_base(par_pays['median'].iloc[-1])} pour "
                       f"{com.article(par_pays.index[-1])} à "
                       f"{fmt.points_base(par_pays['median'].iloc[0])} pour "
                       f"{com.article(par_pays.index[0])}. ")
        elif len(par_pays) == 1:
            constat = (f"Sur les titres traités depuis moins de {age_max} jours, "
                       f"{com.article(par_pays.index[0])} se traite en médiane à "
                       f"{fmt.points_base(par_pays['median'].iloc[0])} de sa courbe. ")
        ui.lecture(constat + "Pour juger un titre, on retire cet écart commun : ce qui reste, "
                   "l'écart à l'émetteur, est propre au titre. C'est la colonne qui classe "
                   "l'onglet suivant.")

# ------------------------------------------------------ décotés et surcotés
with onglet_classement:
    tri = observes.sort_values("Écart à l'émetteur (pb)", ascending=False)
    gauche, droite = st.columns(2, gap="medium")
    with gauche, ui.carte("decotes", "Titres les plus décotés",
                          "Rendement au-dessus de celui des autres titres du même émetteur, "
                          "une fois la courbe prise en compte."):
        ui.tableau(tri.head(15)[COLONNES], FORMATS, hauteur=420)
    with droite, ui.carte("surcotes", "Titres les plus surcotés",
                          "Rendement en dessous de celui des autres titres du même émetteur."):
        ui.tableau(tri.tail(15).iloc[::-1][COLONNES], FORMATS, hauteur=420)
    premier, dernier = tri.iloc[0], tri.iloc[-1]
    ecart_haut, ecart_bas = premier["Écart à l'émetteur (pb)"], dernier["Écart à l'émetteur (pb)"]
    ui.lecture(f"Titre le plus décoté : {premier['ISIN']} ({premier['Pays']}, échéance "
               f"{fmt.date_courte(premier['Échéance'])}), {fmt.nombre(ecart_haut, 0)} pb "
               f"au-dessus des titres comparables. Le plus surcoté : {dernier['ISIN']} "
               f"({dernier['Pays']}), {fmt.nombre(abs(ecart_bas), 0)} pb en dessous.")
    ui.note("Un écart n'est pas une recommandation. Il peut rémunérer une liquidité plus faible, "
            "tenir à une transaction isolée ou à un prix vieux de plusieurs semaines : regarder "
            "la date du dernier échange et le nombre de séances avant de conclure.")
    st.download_button("Télécharger tous les titres observés (CSV)", ui.csv(tri[COLONNES]),
                       file_name="valeur_relative.csv", mime="text/csv",
                       icon=":material/download:", on_click="ignore")

# ------------------------------------------------------------- portage attendu
with onglet_portage:
    horizon = st.segmented_control("Horizon de détention", [0.25, 0.5, 1.0], default=1.0,
                                   format_func=fmt.duree, key="vr_horizon") or 1.0
    fin = date + pd.Timedelta(days=round(365 * horizon))
    eligibles = univers[univers["Pays"].isin(pays_choisis)
                        & univers["Liquidité"].isin(classes or config.CLASSES_LIQUIDITE)
                        & (univers["Maturité (années)"] > horizon)]
    # Entre la date de valorisation et une date future, la dernière courbe connue s'applique
    # aux deux bouts : l'attribution ne garde donc que le portage et le roulement.
    detail = attribution.attribuer(eligibles, "Encours (Mds FCFA)", date, fin, source)
    if detail.empty:
        st.info("Aucun titre assez long pour cet horizon dans la sélection.")
    else:
        # L'attribution rend déjà une colonne « Rendement » (résultat sur valeur initiale) :
        # le rendement actuariel du titre est renommé pour ne pas la masquer.
        detail = detail.drop(columns="Rendement").merge(
            eligibles[["ISIN", "Coupon", "Échéance", "Duration", "Rendement", "Liquidité",
                       "Source de l'écart"]], on="ISIN")
        detail["Portage (part)"] = detail["Portage"] / detail["Valeur initiale"]
        detail["Roulement (part)"] = detail["Roulement"] / detail["Valeur initiale"]
        detail["Rendement de la période"] = detail["Portage (part)"] + detail["Roulement (part)"]
        detail["Rendement annualisé"] = (1 + detail["Rendement de la période"]) ** (1 / horizon) - 1
        # Hausse de taux qui efface le gain : rendement de la période rapporté à la duration
        # restante à l'horizon (approximation de premier ordre).
        duration_restante = (detail["Duration"] - horizon).clip(lower=0.05)
        detail["Coussin (pb)"] = detail["Rendement de la période"] / duration_restante * 10_000
        gauche, droite = st.columns([1.25, 1], gap="medium")
        with gauche, ui.carte("portage_nuage", "Rendement attendu et sensibilité",
                              "À courbe et écart inchangés. Plus un titre est à droite, plus "
                              "son prix est sensible aux taux."):
            groupes = []
            for pays, couleur in zip(pays_choisis[:3], theme.teintes()[:3]):
                bloc = detail[detail["Pays"] == pays]
                groupes.append({"nom": pays, "x": bloc["Duration"],
                                "y": bloc["Rendement annualisé"] * 100,
                                "couleur": theme.couleur_pays(pays), "taille": 9,
                                "texte": [f"{i}<br>{fmt.pourcent(r)} annualisés"
                                          for i, r in zip(bloc["ISIN"],
                                                          bloc["Rendement annualisé"])]})
            reste = detail[~detail["Pays"].isin(pays_choisis[:3])]
            if len(reste):
                groupes.insert(0, {"nom": "Autres émetteurs", "x": reste["Duration"],
                                   "y": reste["Rendement annualisé"] * 100, "attenue": True,
                                   "taille": 8,
                                   "texte": [f"{i} ({p})<br>{fmt.pourcent(r)} annualisés"
                                             for i, p, r in zip(reste["ISIN"], reste["Pays"],
                                                                reste["Rendement annualisé"])]})
            gr.afficher(gr.nuage(groupes, "Duration", "Rendement annualisé attendu",
                                 hauteur=400), "vr_portage")
            ui.note("Trois émetteurs au plus sont en couleur, les premiers de la sélection ; "
                    "les autres sont en gris. Au-delà, les teintes se confondraient.")
        with droite, ui.carte("portage_table", "Meilleurs portages",
                              f"Rendement annualisé sur {fmt.duree(horizon)}, portage et "
                              "roulement compris."):
            meilleurs = detail.sort_values("Rendement annualisé", ascending=False).head(15)
            ui.tableau(meilleurs[["ISIN", "Pays", "Échéance", "Rendement", "Portage (part)",
                                  "Roulement (part)", "Rendement annualisé", "Coussin (pb)",
                                  "Liquidité"]], {
                "Rendement": fmt.pourcent, "Portage (part)": fmt.pourcent,
                "Roulement (part)": lambda v: fmt.pourcent(v, 2, signe=True),
                "Rendement annualisé": fmt.pourcent,
                "Coussin (pb)": lambda v: fmt.nombre(v, 0)}, hauteur=400)
            meilleur = meilleurs.iloc[0]
            ui.lecture(f"Sur {fmt.duree(horizon)}, à courbe et écart inchangés, le meilleur "
                       f"portage de la sélection est {meilleur['ISIN']} ({meilleur['Pays']}) : "
                       f"{fmt.pourcent(meilleur['Rendement annualisé'])} annualisés, pour une "
                       f"duration de {fmt.nombre(meilleur['Duration'])}. Médiane des "
                       f"{fmt.pluriel(len(detail), 'titre')} éligibles : "
                       f"{fmt.pourcent(detail['Rendement annualisé'].median())}.")
        ui.methode("Chaque titre est revalorisé à l'horizon sur la courbe d'aujourd'hui, avec le "
                   "même écart : la différence de valeur, coupons et remboursements compris, se "
                   "partage entre **portage** (le rendement d'achat appliqué à la durée) et "
                   "**roulement** (le titre vieillit et se valorise à un taux de maturité plus "
                   "courte). Le **coussin** est la hausse de taux qui effacerait ce gain. C'est "
                   "un scénario, pas une prévision : les taux bougeront.")

ui.pied()
