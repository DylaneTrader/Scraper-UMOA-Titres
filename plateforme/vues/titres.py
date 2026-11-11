# -*- coding: utf-8 -*-
"""Titres : l'univers des titres vivants et la fiche complète de l'un d'eux."""
from __future__ import annotations

import numpy as np
import pandas as pd
import streamlit as st

from plateforme import config
from plateforme.moteur import formats as fmt, marche, valorisation as val
from plateforme.ui import composants as ui, etat, graphiques as gr, theme

ctx = etat.contexte()
univers = etat.univers()
titres = etat.titres()
transactions = etat.transactions()
adjudications = etat.adjudications()
source = etat.courbes()
date = etat.date_reference()

ui.entete("Marchés", "Titres",
          "Les titres souverains vivants issus des adjudications, valorisés sur la courbe de "
          "leur émetteur, et la fiche détaillée de chacun.",
          ui.pastilles_fraicheur(ctx["fraicheur"], ["Courbes de taux", "Marché secondaire"]))

onglet_fiche, onglet_univers = ui.onglets(["Fiche d'un titre", "Univers des titres"], "titres")

# ----------------------------------------------------------- univers des titres
with onglet_univers:
    c1, c2, c3 = st.columns([2, 1, 1])
    pays_choisis = c1.pills("Émetteurs", config.PAYS, selection_mode="multi",
                            default=config.PAYS, key="titres_pays") or config.PAYS
    instruments = c2.multiselect("Instrument", ["BAT", "OAT"], default=["BAT", "OAT"],
                                 key="titres_instrument")
    liquidites = c3.multiselect("Liquidité", config.CLASSES_LIQUIDITE,
                                default=config.CLASSES_LIQUIDITE, key="titres_liquidite")
    selection = univers[univers["Pays"].isin(pays_choisis)
                        & univers["Instrument"].isin(instruments or ["BAT", "OAT"])
                        & univers["Liquidité"].isin(liquidites or config.CLASSES_LIQUIDITE)]
    poids = selection["Encours (Mds FCFA)"].fillna(0)
    ui.kpis([
        ui.indicateur("Titres", fmt.entier(len(selection))),
        ui.indicateur("Encours", fmt.milliards(poids.sum(), 0, False), unite="Mds FCFA"),
        ui.indicateur("Rendement moyen",
                      fmt.pourcent(np.average(selection["Rendement"], weights=poids))
                      if poids.sum() > 0 else fmt.ABSENT, note="Pondéré par l'encours"),
        ui.indicateur("Duration moyenne",
                      fmt.nombre(np.average(selection["Duration"], weights=poids))
                      if poids.sum() > 0 else fmt.ABSENT),
        ui.indicateur("Valorisés sur transaction",
                      fmt.pourcent((selection["Source de l'écart"] == "Transaction récente")
                                   .mean(), 0) if len(selection) else fmt.ABSENT,
                      note="Les autres le sont par l'écart moyen de l'émetteur"),
    ])
    with ui.carte("univers", "Titres vivants valorisés",
                  f"Valorisation par modèle au {fmt.date_courte(date)} : courbe de l'émetteur "
                  "plus un écart observé ou, à défaut, l'écart médian de l'émetteur."):
        colonnes = ["ISIN", "Pays", "Instrument", "Coupon", "Échéance", "Vie moyenne (années)",
                    "Encours (Mds FCFA)", "Prix pied de coupon", "Rendement",
                    "Écart retenu (pb)", "Source de l'écart", "Duration", "Convexité",
                    "Liquidité", "Dernière transaction"]
        ui.tableau(selection[colonnes].sort_values(["Pays", "Échéance"]), {
            "Coupon": fmt.pourcent, "Vie moyenne (années)": lambda v: fmt.nombre(v, 1),
            "Encours (Mds FCFA)": fmt.nombre,
            "Prix pied de coupon": lambda v: fmt.nombre(v * 100, 2), "Rendement": fmt.pourcent,
            "Écart retenu (pb)": fmt.points_base, "Duration": fmt.nombre,
            "Convexité": lambda v: fmt.nombre(v, 1)}, hauteur=520)
        st.download_button("Télécharger l'univers valorisé (CSV)", ui.csv(selection[colonnes]),
                           file_name="univers_titres_valorises.csv", mime="text/csv",
                           icon=":material/download:", on_click="ignore")
    ecartes = marche.non_valorises(titres)
    if len(ecartes):
        with st.expander(f"{len(ecartes)} titres vivants non valorisés"):
            ui.tableau(ecartes, {"Encours (Mds FCFA)": fmt.nombre})

# ------------------------------------------------------------------ fiche
with onglet_fiche:
    catalogue = univers.sort_values(["Séances", "Encours (Mds FCFA)"], ascending=False)
    libelles = {
        l.ISIN: f"{l.ISIN} · {l.Pays} · {l.Instrument}"
                + (f" {fmt.nombre(l.Coupon * 100, 2)} %" if pd.notna(l.Coupon) and l.Coupon else "")
                + f" · {fmt.date_courte(l.Échéance)}"
        for l in catalogue[["ISIN", "Pays", "Instrument", "Coupon", "Échéance"]].itertuples()}
    isin = st.selectbox("Titre (code ISIN, émetteur, coupon, échéance)", list(libelles),
                        format_func=libelles.get, key="titres_isin",
                        help="Les titres les plus traités sont proposés en premier. Tapez un "
                             "code ou un pays pour filtrer.")
    titre = univers[univers["ISIN"] == isin].iloc[0]
    couleur = theme.couleur_pays(titre["Pays"])
    caracteristiques = val.caracteristiques(titre["Échéance"], titre["Coupon"],
                                            titre["Jouissance"], titre["Mode"], titre["Différé"],
                                            isin)
    regime = {"IF": "In fine", "CA": "Amortissement constant", "AN": "Annuités constantes"}
    ui.kpis([
        ui.indicateur("Prix pied de coupon", fmt.nombre(titre["Prix pied de coupon"] * 100, 2),
                      unite="% du nominal",
                      note=f"Couru {fmt.nombre(titre['Coupon couru'] * 100, 2)} %"),
        ui.indicateur("Rendement actuariel", fmt.pourcent(titre["Rendement"]),
                      note=f"Courbe à cette durée : {fmt.pourcent(titre['Taux de courbe'])}"),
        ui.indicateur("Écart à la courbe", fmt.points_base(titre["Écart retenu (pb)"]),
                      note=titre["Source de l'écart"]),
        ui.indicateur("Duration", fmt.nombre(titre["Duration"]),
                      note=f"Convexité {fmt.nombre(titre['Convexité'], 1)}"),
        ui.indicateur("Perte pour +100 pb", fmt.pourcent(titre["Duration"] / 100, 2),
                      note=f"{fmt.nombre(titre['DV01 (FCFA / M nominal)'], 0)} FCFA par pb et "
                           "par million"),
        ui.indicateur("Liquidité", str(titre["Liquidité"]),
                      note=f"{fmt.pluriel(titre['Séances'], 'séance')} sur douze mois"),
    ])

    gauche, droite = st.columns([1, 1.4], gap="medium")
    with gauche, ui.carte("identite", "Caractéristiques"):
        derniere = titre["Dernière transaction"]
        st.markdown(ui.liste_html(["", ""], [
            ["Émetteur", ui.puce_pays(titre["Pays"])],
            ["Instrument", str(titre["Instrument"])],
            ["Coupon", fmt.pourcent(titre["Coupon"]) if pd.notna(titre["Coupon"])
             and titre["Coupon"] else "Sans coupon (précompté)"],
            ["Date de jouissance", fmt.date_courte(titre["Jouissance"])],
            ["Échéance", fmt.date_courte(titre["Échéance"])],
            ["Remboursement", regime.get(titre["Mode"], str(titre["Mode"]))
             + (f", différé de {int(titre['Différé'])} ans" if titre["Différé"] else "")],
            ["Vie moyenne", fmt.duree(titre["Vie moyenne (années)"])],
            ["Encours", fmt.milliards(titre["Encours (Mds FCFA)"])
             + (" (estimé)" if titre["Encours estimé"] else "")],
            ["Adjudications de la souche", fmt.entier(titre["Nb tranches"])],
            ["Dernière transaction", fmt.date_courte(derniere) if pd.notna(derniere)
             else "Aucune sur six mois"],
        ], fort=1), unsafe_allow_html=True)
        if not titre["Échéancier exact"]:
            ui.note("Échéancier approché : la date de jouissance de ce titre amortissable "
                    "n'est pas connue, son profil de remboursement est supposé.")
    with droite, ui.carte("cles", "Sensibilité par maturité de la courbe",
                          "Répartition de la duration entre les taux clés : ce titre perd "
                          "cette fraction de sa valeur, en pour cent, si le seul taux indiqué "
                          "monte de 100 pb."):
        cles = {float(c.split(" ")[1]): titre[c] for c in univers.columns if c.startswith("Clé ")}
        cles = {t: v for t, v in cles.items() if abs(v) > 1e-6}
        gr.afficher(gr.barres_horizontales([fmt.duree(t) for t in cles], list(cles.values()),
                                           "%", 2, couleurs=couleur), "titre_cles")
        principal = max(cles, key=cles.get) if cles else None
        if principal is not None:
            ui.lecture(f"Le titre dépend surtout du taux à {fmt.duree(principal)} "
                       f"({fmt.pourcent(cles[principal] / titre['Duration'], 0)} de sa "
                       "duration). La somme des barres est la duration.")

    gauche, droite = st.columns([1.4, 1], gap="medium")
    with gauche, ui.carte("historique", "Rendements traités au marché secondaire",
                          "Rendement recalculé de chaque séance et taux de la courbe à la même "
                          "date pour la même durée."):
        historique = transactions[transactions["ISIN"] == isin].sort_values("Date de transaction")
        if historique.empty:
            ui.note("Ce titre n'a jamais traité au marché secondaire : son prix vient de la "
                    "courbe et de l'écart moyen de l'émetteur.")
        else:
            serie = historique.set_index("Date de transaction")
            figure = gr.lignes_temps(
                {"Courbe de l'émetteur": serie["Taux courbe"] * 100,
                 "Rendement traité": serie["Rendement retenu"] * 100},
                couleurs={"Rendement traité": couleur,
                          "Courbe de l'émetteur": theme.jetons()["attenue"]}, hauteur=320)
            figure.update_traces(mode="lines+markers", marker=dict(size=7),
                                 selector=dict(name="Rendement traité"))
            gr.afficher(figure, "titre_historique")
            ui.donnees(historique[["Date de transaction", "Prix moyen", "Rendement publié",
                                   "Rendement recalculé", "Écart Z (pb)",
                                   "Nombre de transactions", "Volume global (Mds FCFA)",
                                   "Score"]], f"transactions_{isin}", {
                "Prix moyen": lambda v: fmt.nombre(v * 100, 2), "Rendement publié": fmt.pourcent,
                "Rendement recalculé": fmt.pourcent, "Écart Z (pb)": fmt.points_base,
                "Nombre de transactions": fmt.entier, "Volume global (Mds FCFA)": fmt.nombre})
    with droite, ui.carte("flux", "Flux à venir",
                          "Pour 1 million de FCFA de nominal détenu aujourd'hui."):
        jours, interets, amortissements = val.plan(caracteristiques, date)
        garde = jours > np.datetime64(date, "D")
        residuel = amortissements[garde].sum() or 1.0
        echeancier = pd.DataFrame({
            "Date": pd.DatetimeIndex(jours[garde]),
            "Intérêts": interets[garde] / residuel * 1e6,
            "Capital": amortissements[garde] / residuel * 1e6})
        j = theme.jetons()
        gr.afficher(gr.barres_empilees(
            [f"{d:%m/%Y}" for d in echeancier["Date"]],
            {"Intérêts": echeancier["Intérêts"].tolist(),
             "Capital": echeancier["Capital"].tolist()}, unite="FCFA", decimales=0,
            couleurs={"Intérêts": theme.melanger(j["surface"], couleur, 0.5),
                      "Capital": couleur}, hauteur=320), "titre_flux")

    gauche, droite = st.columns(2, gap="medium")
    with gauche, ui.carte("adjudications", "Adjudications de la souche",
                          "Chaque passage du titre au marché primaire."):
        tranches = adjudications[adjudications["ISIN"] == isin].sort_values(
            "Date de l'opération", ascending=False)
        if tranches.empty:
            ui.note("Aucune adjudication classique retrouvée pour ce code.")
        else:
            ui.tableau(tranches[["Date de l'opération", "Montant soumis (Mds FCFA)",
                                 "Montant retenu (Mds FCFA)", "Taux de couverture",
                                 "Rendement actuariel", "Prime à l'émission (pb)"]], {
                "Montant soumis (Mds FCFA)": fmt.nombre, "Montant retenu (Mds FCFA)": fmt.nombre,
                "Taux de couverture": fmt.nombre, "Rendement actuariel": fmt.pourcent,
                "Prime à l'émission (pb)": fmt.points_base}, hauteur=260)
    with droite, ui.carte("comparables", "Titres comparables",
                          "Même émetteur, vie moyenne à un an près."):
        voisins = univers[(univers["Pays"] == titre["Pays"]) & (univers["ISIN"] != isin)
                          & ((univers["Vie moyenne (années)"] - titre["Vie moyenne (années)"])
                             .abs() <= 1.0)].copy()
        voisins["Écart de rendement (pb)"] = (voisins["Rendement"] - titre["Rendement"]) * 10_000
        voisins = voisins.sort_values(["Séances", "Encours (Mds FCFA)"], ascending=False).head(12)
        if voisins.empty:
            ui.note("Aucun titre comparable chez cet émetteur.")
        else:
            ui.tableau(voisins[["ISIN", "Coupon", "Échéance", "Rendement",
                                "Écart de rendement (pb)", "Source de l'écart", "Liquidité"]], {
                "Coupon": fmt.pourcent, "Rendement": fmt.pourcent,
                "Écart de rendement (pb)": fmt.points_base}, hauteur=260)

ui.pied()
