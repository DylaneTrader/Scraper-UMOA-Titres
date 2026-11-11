# -*- coding: utf-8 -*-
"""Attribution : d'où vient la performance du portefeuille, face à celle de son marché."""
from __future__ import annotations

import numpy as np
import pandas as pd
import streamlit as st

from plateforme import config
from plateforme.moteur import attribution as att, commentaires as com, formats as fmt
from plateforme.ui import composants as ui, etat, graphiques as gr, theme

PERIODES = {"1 semaine": 7, "1 mois": 30, "3 mois": 91, "6 mois": 182, "Début d'année": None,
            "12 mois": 365}

ctx = etat.contexte()
source = etat.courbes()
fin = etat.date_reference()

ui.entete("Portefeuille et risque", "Attribution de performance",
          "Ce qu'aurait rapporté le portefeuille actuel, tenu sans mouvement, et la part de "
          "chaque source : le rendement d'achat, le vieillissement des titres, le mouvement "
          "général des taux et celui propre à chaque émetteur.",
          ui.pastilles_fraicheur(ctx["fraicheur"], ["Courbes de taux"]))

periode = st.segmented_control("Période", list(PERIODES), default="3 mois",
                               key="attribution_periode") or "3 mois"
if PERIODES[periode] is None:
    debut = source.dates()[source.dates() <= pd.Timestamp(fin.year - 1, 12, 31)].max()
else:
    debut = source.date_anterieure(fin, PERIODES[periode])
if debut is None or pd.isna(debut):
    st.info("Pas de courbe publiée assez ancienne pour cette période.")
    st.stop()

valorise = etat.valorise()
if valorise.empty:
    st.info("Aucun portefeuille chargé : importez des positions page Portefeuille.")
    st.stop()

detail = att.attribuer(valorise, "Nominal (FCFA)", debut, fin, source)
resume = att.synthese(detail)
reference = att.synthese(etat.attribution_univers(debut, fin))
if not resume:
    st.info("Aucune ligne du portefeuille n'était vivante sur toute la période choisie.")
    st.stop()
comparaison = att.comparer(resume, reference)
ecart_total = resume["Rendement"] - reference.get("Rendement", np.nan)
duree = (pd.Timestamp(fin) - pd.Timestamp(debut)).days / 365.0

ui.kpis([
    ui.indicateur("Rendement du portefeuille", fmt.pourcent(resume["Rendement"], 2, signe=True),
                  note=f"{fmt.montant(resume['Résultat'], signe=True)} sur la période"),
    ui.indicateur("Rendement de l'univers", fmt.pourcent(reference.get("Rendement"), 2,
                                                         signe=True),
                  note="Titres souverains vivants, pondérés par l'encours"),
    ui.indicateur("Écart à l'univers", fmt.points_base(ecart_total * 10_000),
                  sens="bon" if ecart_total > 0 else "mauvais",
                  note="Positif : le portefeuille a fait mieux"),
    ui.indicateur("Rendement annualisé",
                  fmt.pourcent((1 + resume["Rendement"]) ** (1 / duree) - 1) if duree > 0
                  else fmt.ABSENT, note=f"Sur {fmt.nombre(duree * 365, 0)} jours"),
    ui.indicateur("Effet des taux", fmt.pourcent(resume["Taux de zone (part)"]
                                                 + resume["Écart pays (part)"], 2, signe=True),
                  note="Mouvement des courbes, zone et émetteurs"),
])
ui.lecture(com.lire_attribution(resume, debut, fin))
if etat.est_demonstration():
    ui.note("Analyse menée sur le portefeuille fictif de démonstration.")

gauche, droite = st.columns([1.2, 1], gap="medium")
with gauche, ui.carte("cascade", "De quoi est fait le rendement",
                      "Chaque effet en pour cent de la valeur de départ ; le total à droite. "
                      "Vert : effet positif ; rouge : négatif."):
    gr.afficher(gr.cascade(att.EFFETS, [resume[f"{e} (part)"] * 100 for e in att.EFFETS],
                           total="Rendement", unite="%", decimales=2, hauteur=340),
                "attribution_cascade")
with droite, ui.carte("comparaison", "Portefeuille et univers, effet par effet",
                      "Même méthode appliquée aux deux : l'écart dit d'où vient la différence."):
    lignes = [[l["Effet"], fmt.pourcent(l["Portefeuille"], 2, signe=True),
               fmt.pourcent(l["Univers"], 2, signe=True),
               fmt.points_base(l["Écart"] * 10_000)] for _, l in comparaison.iterrows()]
    st.markdown(ui.liste_html(["Effet", "Portefeuille", "Univers", "Écart"], lignes, fort=3),
                unsafe_allow_html=True)
    principal = comparaison.iloc[:-1].assign(a=lambda d: d["Écart"].abs()).sort_values(
        "a", ascending=False).iloc[0]
    ui.lecture(f"L'écart de {fmt.points_base(ecart_total * 10_000)} avec l'univers vient d'abord "
               f"de l'effet « {principal['Effet'].lower()} » "
               f"({fmt.points_base(principal['Écart'] * 10_000)}).")

par_pays = att.par_modalite(detail, "Pays")
par_classe = att.par_modalite(detail, "Classe de maturité")
ordre_classes = config.CLASSES_MATURITE[1]
par_classe = par_classe.set_index("Classe de maturité").reindex(
    [c for c in ordre_classes if c in set(par_classe["Classe de maturité"])]).reset_index()

gauche, droite = st.columns(2, gap="medium")
with gauche, ui.carte("par_pays", "Contribution par émetteur",
                      "Part du rendement total apportée par les lignes de chaque émetteur ; les "
                      "barres somment au rendement du portefeuille."):
    tri = par_pays.sort_values("Contribution", ascending=False)
    gr.afficher(gr.barres_horizontales(
        list(tri["Pays"]), tri["Contribution"].to_numpy() * 100, "%", 2,
        couleurs=[theme.couleur_pays(p) for p in tri["Pays"]],
        texte=[fmt.pourcent(c, 2, signe=True) for c in tri["Contribution"]]),
        "attribution_pays")
with droite, ui.carte("par_classe", "Contribution par classe de maturité",
                      "Même lecture, par durée résiduelle des titres."):
    gr.afficher(gr.barres_horizontales(
        list(par_classe["Classe de maturité"]), par_classe["Contribution"].to_numpy() * 100,
        "%", 2, texte=[fmt.pourcent(c, 2, signe=True) for c in par_classe["Contribution"]]),
        "attribution_classes")

with ui.carte("tableau_pays", "Effets par émetteur",
              "En pour cent de la valeur totale de départ : chaque colonne somme à l'effet "
              "global du portefeuille."):
    formats = {c: (lambda v: fmt.pourcent(v, 2, signe=True)) for c in [*att.EFFETS,
                                                                        "Contribution"]}
    formats.update({"Poids initial": lambda v: fmt.pourcent(v, 1),
                    "Rendement propre": lambda v: fmt.pourcent(v, 2, signe=True)})
    ui.tableau(par_pays, formats)

with ui.carte("lignes", "Lignes qui ont le plus pesé",
              "Résultat de chaque ligne sur la période, du plus fort au plus faible."):
    lignes_tri = detail.sort_values("Résultat", ascending=False)
    colonnes = ["ISIN", "Pays", "Classe de maturité", "Valeur initiale", *att.EFFETS,
                "Flux perçus", "Résultat", "Rendement"]
    ui.tableau(lignes_tri[colonnes], {
        "Valeur initiale": fmt.entier, **{e: (lambda v: fmt.nombre(v, 0, signe=True))
                                          for e in att.EFFETS},
        "Flux perçus": fmt.entier, "Résultat": lambda v: fmt.nombre(v, 0, signe=True),
        "Rendement": lambda v: fmt.pourcent(v, 2, signe=True)},
        hauteur=min(60 + 36 * len(lignes_tri), 460))
    ecartes = detail.attrs.get("ecartes", 0)
    if ecartes:
        ui.note(f"{fmt.pluriel(ecartes, 'ligne')} du portefeuille "
                f"{'ont' if ecartes > 1 else 'a'} été laissée{'s' if ecartes > 1 else ''} de "
                "côté : titre émis après le début de la période.")
    st.download_button("Télécharger l'attribution ligne à ligne (CSV)", ui.csv(lignes_tri[colonnes]),
                       file_name=f"attribution_{pd.Timestamp(debut):%Y%m%d}_{pd.Timestamp(fin):%Y%m%d}.csv",
                       mime="text/csv", icon=":material/download:", on_click="ignore")

ui.methode(
    "Le portefeuille actuel est supposé détenu sans mouvement du "
    f"{fmt.date_courte(debut)} au {fmt.date_courte(fin)}. Son résultat se décompose en quatre "
    "effets qui s'additionnent exactement, chacun obtenu par une revalorisation complète en "
    "ne changeant qu'une chose à la fois :\n\n"
    "- **Portage** : le rendement d'achat appliqué à la durée de la période ;\n"
    "- **Roulement** : le reste du gain d'un titre qui vieillit sur une courbe inchangée, "
    "coupons et remboursements compris ;\n"
    "- **Taux de zone** : l'effet du mouvement moyen des courbes des huit Trésors ;\n"
    "- **Écart pays** : l'effet du mouvement propre à la courbe de chaque émetteur.\n\n"
    "L'écart de chaque titre à sa courbe est tenu constant : faute de prix quotidien par titre, "
    "l'effet de sélection n'est pas mesurable. Ce n'est pas la performance réalisée d'un fonds, "
    "qui dépend aussi des achats, des ventes et des frais.")

ui.pied()
