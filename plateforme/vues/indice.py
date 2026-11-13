# -*- coding: utf-8 -*-
"""Indice obligataire : niveau, performance, régularité, et ce qu'il ne mesure pas."""
from __future__ import annotations

import numpy as np
import pandas as pd
import streamlit as st

from traitements import benchmark as mod_benchmark

from plateforme.moteur import commentaires as com, formats as fmt
from plateforme.ui import composants as ui, etat, graphiques as gr, theme

ctx = etat.contexte()
serie = mod_benchmark.serie()

ui.entete("Marchés", "Indice obligataire",
          "Indice de référence du dépôt, base 100 au 31 décembre 2019 : un sous-indice coté "
          "(obligations de la BRVM) et un sous-indice non coté (titres publics UMOA).",
          ui.pastilles_fraicheur(ctx["fraicheur"], ["Cotations BRVM", "Marché primaire"],
                                 {"Marché primaire": ctx["primaire"]["derniere_date"]}))
if serie.empty:
    st.info("Indice indisponible : lancer `python scripts/construire_benchmark.py`.")
    st.stop()

c1, c2 = st.columns([1, 1.6])
part_cotee = c1.slider("Part de l'indice coté dans le composite", 0, 100, 30, 5, format="%d %%",
                       key="indice_part",
                       help="Le classeur du dépôt publie le composite 30/70. Changer la part "
                            "recompose l'indice en pondérant les rendements mensuels.") / 100
periode = c2.segmented_control("Période", ["1 an", "3 ans", "Depuis 2019"],
                               default="Depuis 2019", key="indice_periode") or "Depuis 2019"
composite = mod_benchmark.composite(serie, part_cotee)
nom_composite = mod_benchmark.libelle_composite(part_cotee)
cadre = serie.assign(Composite=composite["Indice"].to_numpy(),
                     **{"Rendement composite": composite["Rendement"].to_numpy()})
fin = cadre["Date"].max()
debut = {"1 an": fin - pd.DateOffset(years=1), "3 ans": fin - pd.DateOffset(years=3),
         "Depuis 2019": cadre["Date"].min()}[periode]
fenetre = cadre[cadre["Date"] >= debut].set_index("Date")


def _performance(colonne: str, depuis) -> float:
    avant = cadre[cadre["Date"] <= depuis]
    return float(cadre[colonne].iloc[-1] / avant[colonne].iloc[-1] - 1) if len(avant) else np.nan


rendements = cadre.set_index("Date")["Rendement composite"].iloc[1:]
complets = rendements[rendements.index < fin]  # le dernier mois est en cours
cumul = cadre.set_index("Date")["Composite"]
creux = float((cumul / cumul.cummax() - 1).min())
ui.kpis([
    ui.indicateur(nom_composite, fmt.nombre(cadre["Composite"].iloc[-1]),
                  note=f"Au {fmt.date_courte(fin)}"),
    ui.indicateur("Depuis le 1er janvier",
                  fmt.pourcent(_performance("Composite", pd.Timestamp(fin.year - 1, 12, 31)), 2,
                               signe=True)),
    ui.indicateur("Sur douze mois",
                  fmt.pourcent(_performance("Composite", fin - pd.DateOffset(years=1)), 2,
                               signe=True)),
    ui.indicateur("Annualisé depuis 2019",
                  fmt.pourcent((cadre["Composite"].iloc[-1] / 100)
                               ** (365.25 / (fin - cadre["Date"].min()).days) - 1)),
    ui.indicateur("Volatilité annualisée", fmt.pourcent(complets.std(ddof=0) * np.sqrt(12)),
                  note="Sur les rendements mensuels"),
    ui.indicateur("Plus forte baisse depuis un sommet", fmt.pourcent(creux, 2),
                  note="Aucune si l'indice n'a jamais reculé" if creux > -1e-4 else ""),
])

gauche, droite = st.columns([1.5, 1], gap="medium")
with gauche, ui.carte("niveaux", "Les trois indices",
                      "Le composite en couleur, ses deux composantes en gris."):
    gr.afficher(gr.lignes_temps(
        {"Indice coté": fenetre["Indice coté"], "Indice non coté": fenetre["Indice non coté"],
         nom_composite: fenetre["Composite"]}, unite="", accent=nom_composite,
        couleurs={nom_composite: theme.jetons()["primaire"]}, hauteur=360), "indice_niveaux")
    sur_periode = {"1 an": "Sur un an", "3 ans": "Sur trois ans",
                   "Depuis 2019": "Depuis fin 2019"}[periode]
    variations_periode = {nom: fenetre[nom].iloc[-1] / fenetre[nom].iloc[0] - 1
                          for nom in ("Composite", "Indice coté", "Indice non coté")}
    niveau = (com.lire_benchmark(ctx["benchmark"]) if abs(part_cotee - 0.30) < 1e-9 else
              f"Avec {fmt.pourcent(part_cotee, 0)} de coté, le composite est à "
              f"{fmt.nombre(cadre['Composite'].iloc[-1])} contre "
              f"{fmt.nombre(cadre['Indice obligataire (30/70)'].iloc[-1])} pour le 30/70 publié.")
    ui.lecture(f"{niveau} {sur_periode}, l'évolution est de "
               f"{fmt.pourcent(variations_periode['Composite'], 2, signe=True)} pour le "
               f"composite, {fmt.pourcent(variations_periode['Indice coté'], 2, signe=True)} "
               f"pour le coté et "
               f"{fmt.pourcent(variations_periode['Indice non coté'], 2, signe=True)} pour le "
               "non coté.")
    ui.donnees(fenetre.reset_index()[["Date", "Composite", "Indice coté", "Indice non coté",
                                      "Rendement composite", "Couverture"]],
               "indice_obligataire", {"Composite": fmt.nombre, "Indice coté": fmt.nombre,
                                      "Indice non coté": fmt.nombre,
                                      "Rendement composite": fmt.pourcent})
with droite, ui.carte("annees", "Performance par année",
                      "Composite recomposé avec la part choisie."):
    annuelles = cadre.assign(Année=cadre["Date"].dt.year).groupby("Année").agg(
        fin=("Composite", "last"), cote=("Indice coté", "last"),
        non_cote=("Indice non coté", "last"), mois=("Coté disponible", "sum"),
        total=("Date", "count"))
    lignes = []
    precedent = None
    for annee, l in annuelles.iterrows():
        if precedent is not None:
            lignes.append([str(annee),
                           fmt.pourcent(l["fin"] / precedent["fin"] - 1, 2, signe=True),
                           fmt.pourcent(l["cote"] / precedent["cote"] - 1, 2, signe=True),
                           fmt.pourcent(l["non_cote"] / precedent["non_cote"] - 1, 2, signe=True),
                           f"{int(l['mois'])} / {int(l['total'])}"])
        precedent = l
    st.markdown(ui.liste_html(["Année", "Composite", "Coté", "Non coté", "Mois avec cotation"],
                              lignes[::-1], fort=1), unsafe_allow_html=True)
    ui.note("Année en cours : performance depuis le 1er janvier. « Mois avec cotation » : mois "
            "disposant d'un bulletin BRVM ; les autres se replient sur le seul non coté.")

gauche, droite = st.columns(2, gap="medium")
with gauche, ui.carte("mensuel", "Rendements mensuels du composite",
                      "En pour cent. Un mois en gris est un mois sans bulletin BRVM, où le "
                      "composite ne reflète que le non coté."):
    j = theme.jetons()
    mensuel = fenetre.iloc[1:] if len(fenetre) > 1 else fenetre
    figure = gr.barres_temps({"Rendement mensuel": mensuel["Rendement composite"] * 100},
                             unite="%", decimales=2, hauteur=300, largeur_jours=22)
    figure.update_traces(marker_color=[j["primaire"] if d else j["attenue"]
                                       for d in mensuel["Coté disponible"]])
    gr.afficher(figure, "indice_mensuel")
with droite, ui.carte("contributions", "D'où vient la performance",
                      "Contribution de chaque composante au rendement mensuel du composite, "
                      "cumulée sur la période."):
    contributions = mod_benchmark.contributions(serie, part_cotee)
    contributions = contributions[contributions["Date"] >= debut].iloc[1:]
    cotee = contributions["Contribution cotée"].sum() * 100
    non_cotee = contributions["Contribution non cotée"].sum() * 100
    gr.afficher(gr.barres_horizontales(["Sous-indice non coté", "Sous-indice coté"],
                                       [non_cotee, cotee], "pts", 1), "indice_contributions")
    ui.lecture(f"{sur_periode}, le non coté apporte {fmt.nombre(non_cotee, 1)} points de "
               f"rendement cumulé et le coté {fmt.nombre(cotee, 1)}. "
               f"{fmt.pluriel(int(contributions['Repli'].sum()), 'mois', 'mois')} sans cotation BRVM "
               "comptent pour le seul non coté.")

with ui.carte("limites", "Ce que l'indice ne mesure pas",
              "Limites de construction documentées par le dépôt. Elles conditionnent la "
              "lecture de toute mesure de risque tirée de l'indice."):
    for titre, constat, consequence in mod_benchmark.LIMITES:
        st.markdown(f"**{titre}.** {constat} {consequence}")
    ui.note("Pour comparer un portefeuille à son marché, la page Portefeuille utilise "
            "l'univers des titres vivants valorisés, pondéré par l'encours, qui n'a pas ces "
            "limites mais ne couvre pas le compartiment coté.")

ui.pied()
