# -*- coding: utf-8 -*-
"""Calendrier : les séances à venir, l'offre nette qu'elles représentent et les tombées.

L'agenda lui-même est celui de l'application existante (``app/vue_calendrier.py``), repris tel
quel : une seule mise en page à maintenir. Cette page l'encadre de deux lectures qu'il ne
donnait pas : ce que les Trésors viennent chercher une fois déduits leurs remboursements, et
le calendrier de ces remboursements.
"""
from __future__ import annotations

import sys

import pandas as pd
import streamlit as st

from plateforme import config
from plateforme.moteur import commentaires as com, formats as fmt, marche
from plateforme.ui import composants as ui, etat, graphiques as gr, theme

if str(config.RACINE / "app") not in sys.path:
    sys.path.insert(0, str(config.RACINE / "app"))
import vue_calendrier  # noqa: E402

ctx = etat.contexte()
titres = etat.titres()
aujourdhui = pd.Timestamp.today().normalize()

ui.entete("Marchés", "Calendrier",
          "Adjudications annoncées ou planifiées, offre nette des Trésors et capital à "
          "rembourser.",
          ui.pastilles_fraicheur(ctx["fraicheur"], ["Calendrier", "Marché primaire"],
                                 {"Marché primaire": ctx["primaire"]["derniere_date"],
                                  "Calendrier": ctx["primaire"]["derniere_date"]}))

# Classes attendues par l'agenda existant, définies jusqu'ici dans la feuille du simulateur.
st.markdown("""<style>
.resume { display: flex; flex-wrap: wrap; gap: .25rem 2.5rem; }
.resume .libelle { display: block; font-size: .875rem; opacity: .75; }
.resume .valeur { display: block; font-size: 1.7rem; font-weight: 600; line-height: 1.2;
  white-space: nowrap; letter-spacing: -.01em; }
.resume-detail { margin: .25rem 0 .5rem; font-size: .875rem; opacity: .75;
  font-variant-numeric: tabular-nums; }
.st-key-carte_calendrier { background: var(--surface) !important;
  border-color: var(--trait) !important; }
</style>""", unsafe_allow_html=True)

onglet_agenda, onglet_offre, onglet_tombees = ui.onglets(
    ["Agenda des adjudications", "Offre nette à venir", "Capital à rembourser"], "calendrier")

with onglet_agenda:
    vue_calendrier.afficher()

# ----------------------------------------------------------------- offre nette
with onglet_offre:
    semaines = st.segmented_control("Horizon", [4, 8, 12], default=8, key="cal_semaines",
                                    format_func=lambda n: f"{n} semaines") or 8
    offre = marche.offre_nette(titres, aujourdhui, semaines)
    if offre.empty:
        st.info("Aucune séance ni aucune tombée sur cet horizon.")
    else:
        par_semaine = offre.groupby("Semaine")[["Émissions (Mds FCFA)", "Tombées (Mds FCFA)",
                                                "Offre nette (Mds FCFA)"]].sum()
        par_pays = offre.groupby("Pays")[["Émissions (Mds FCFA)", "Tombées (Mds FCFA)",
                                          "Offre nette (Mds FCFA)"]].sum().reindex(
            [p for p in config.PAYS if p in set(offre["Pays"])])
        emissions = par_semaine["Émissions (Mds FCFA)"].sum()
        remboursements = par_semaine["Tombées (Mds FCFA)"].sum()
        ui.kpis([
            ui.indicateur("Émissions programmées", fmt.milliards(emissions, 0, False),
                          unite="Mds FCFA", note=f"Sur {semaines} semaines"),
            ui.indicateur("Capital à rembourser", fmt.milliards(remboursements, 0, False),
                          unite="Mds FCFA"),
            ui.indicateur("Offre nette", fmt.milliards(emissions - remboursements, 0, False,
                                                       signe=True), unite="Mds FCFA",
                          note="Émissions moins remboursements"),
            ui.indicateur("Part refinancée",
                          fmt.pourcent(min(remboursements / emissions, 9.99), 0)
                          if emissions else fmt.ABSENT,
                          note="Remboursements rapportés aux émissions"),
        ])
        gauche, droite = st.columns([1.4, 1], gap="medium")
        j = theme.jetons()
        with gauche, ui.carte("offre_semaine", "Émissions et remboursements par semaine",
                              "Milliards de FCFA. Une semaine où les remboursements dépassent "
                              "les émissions rend de la liquidité aux investisseurs."):
            libelles = [f"{s:%d/%m}" for s in par_semaine.index]
            gr.afficher(gr.barres_comparees(
                libelles, {"Émissions programmées": par_semaine["Émissions (Mds FCFA)"].tolist(),
                           "Capital remboursé": par_semaine["Tombées (Mds FCFA)"].tolist()},
                unite="Mds", decimales=0, couleurs=[j["primaire"], j["attenue"]]),
                "calendrier_offre")
            ui.lecture(f"Sur {semaines} semaines, les Trésors prévoient d'émettre "
                       f"{fmt.milliards(emissions, 0)} et de rembourser "
                       f"{fmt.milliards(remboursements, 0)} : l'offre nette est de "
                       f"{fmt.milliards(emissions - remboursements, 0, signe=True)}.")
        with droite, ui.carte("offre_pays", "Offre nette par émetteur",
                              "Rouge : l'émetteur lève plus qu'il ne rembourse ; bleu : il "
                              "rembourse plus qu'il ne lève."):
            nette = par_pays["Offre nette (Mds FCFA)"].sort_values(ascending=False)
            gr.afficher(gr.barres_horizontales(list(nette.index), nette.to_numpy(), "Mds", 0,
                                               polarite=True), "calendrier_offre_pays")
        ui.note("Les enveloppes des séances seulement planifiées sont indicatives et peuvent "
                "changer ; les remboursements sont comptés au capital, sans les coupons.")
        ui.donnees(offre, "offre_nette", {c: fmt.nombre for c in offre.columns if "Mds" in c})

# --------------------------------------------------------- capital à rembourser
with onglet_tombees:
    tombees = marche.tombees(titres, aujourdhui)
    un_an = tombees[tombees["Échéance"] <= aujourdhui + pd.DateOffset(years=1)]
    mensuel = un_an.groupby(["Mois", "Pays"])["Encours (Mds FCFA)"].sum().unstack("Pays").fillna(0)
    with ui.carte("tombees_mois", "Capital à rembourser, mois par mois",
                  "Encours arrivant à échéance dans les douze prochains mois, par émetteur."):
        gr.afficher(gr.barres_temps({p: mensuel[p] for p in config.PAYS if p in mensuel},
                                    hauteur=340, largeur_jours=22), "calendrier_tombees")
        total = mensuel.sum(axis=1)
        if len(total):
            pic = total.idxmax()
            ui.lecture(f"{fmt.milliards(total.sum(), 0)} arrivent à échéance en douze mois. "
                       f"Mois le plus chargé : {fmt.mois_annee(pic)}, avec "
                       f"{fmt.milliards(total.max(), 0)}, dont "
                       f"{mensuel.loc[pic].idxmax()} pour "
                       f"{fmt.milliards(mensuel.loc[pic].max(), 0)}.")
    with ui.carte("tombees_liste", "Prochaines échéances",
                  "Les cinquante prochains titres à rembourser."):
        ui.tableau(tombees.head(50)[["Échéance", "Pays", "Instrument", "ISIN",
                                     "Encours (Mds FCFA)", "Encours estimé"]],
                   {"Encours (Mds FCFA)": fmt.nombre}, hauteur=380)
        ui.note("« Encours estimé » : le titre n'a jamais traité au marché secondaire, son "
                "encours est le cumul des montants levés en adjudication.")

ui.pied()
