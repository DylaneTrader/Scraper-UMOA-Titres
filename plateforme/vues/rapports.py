# -*- coding: utf-8 -*-
"""Rapports : note quotidienne, revue hebdomadaire, rapport de risque et classeur, à télécharger.

Les fichiers sont produits au clic, sur les données et le portefeuille du moment : ce qu'on
télécharge est exactement ce que montre l'écran. Une date passée reconstitue les rapports
tels qu'ils se présentaient ce jour-là, à partir des seules données connues alors.
"""
from __future__ import annotations

import pandas as pd
import streamlit as st

from plateforme.moteur import commentaires as com, formats as fmt, marche
from plateforme.rapports import classeur, pdf
from plateforme.ui import composants as ui, etat

ctx = etat.contexte()
aujourdhui = pd.Timestamp.today().normalize()

ui.entete("Outils", "Rapports",
          "Les analyses de la plateforme en documents à diffuser : une note pour le jour, une "
          "revue pour la semaine, un rapport de risque pour le portefeuille et un classeur pour "
          "retravailler les chiffres.",
          ui.pastilles_fraicheur(ctx["fraicheur"], ["Courbes de taux", "Marché secondaire",
                                                    "Marché primaire", "Cotations BRVM"],
                                 {"Marché primaire": ctx["primaire"]["derniere_date"]}))

DU_JOUR, PASSE = "Rapports du jour", "Rapports d'une date passée"
derniere_courbe = etat.date_reference()
premiere_date = (etat.courbes().dates().min() + pd.Timedelta(days=30)).date()
with ui.carte("date_rapports", "Date des rapports",
              "Par défaut, les rapports portent sur les données du jour. Une date passée les "
              "reconstitue tels qu'ils se présentaient alors."):
    gauche_date, droite_date = st.columns([1.2, 1], gap="medium")
    mode = gauche_date.segmented_control("Période", [DU_JOUR, PASSE], default=DU_JOUR,
                                         key="rapports_mode") or DU_JOUR
    if mode == PASSE:
        choisie = droite_date.date_input(
            "Date du rapport", value=(aujourdhui - pd.Timedelta(days=7)).date(),
            min_value=premiere_date, max_value=(aujourdhui - pd.Timedelta(days=1)).date(),
            format="DD/MM/YYYY", key="rapports_date")
        jour = pd.Timestamp(choisie).normalize()
    else:
        jour = aujourdhui
    if jour < derniere_courbe:
        contexte_rapport = etat.contexte_a(jour)
        ui.note(f"Rapports reconstitués au {fmt.date_longue(jour)} : courbes publiées, "
                "adjudications, transactions, agenda, cotations et indice tels qu'on les "
                "connaissait ce jour-là. Deux limites : les encours des titres sont ceux "
                "d'aujourd'hui, faute d'historique dans la source, et le rapport de risque "
                "porte sur le portefeuille actif, sans les titres non encore émis à cette date.")
    else:
        contexte_rapport = ctx
        if mode == PASSE:
            ui.note("Aucune courbe n'a été publiée depuis cette date : les rapports sont ceux "
                    "des dernières données.")

debut_semaine, fin_semaine = contexte_rapport["semaine"]
date_valorisation = marche.date_de_valorisation(contexte_rapport["date"])


def _carte(cle: str, titre: str, description: str, contenu: list[str], fichier: str,
           produire, mime: str, icone: str) -> None:
    with ui.carte(cle, titre, description):
        ui.faits(contenu)
        st.download_button(f"Télécharger ({fichier.rsplit('.', 1)[-1].upper()})", produire,
                           file_name=fichier, mime=mime, type="primary",
                           icon=f":material/{icone}:", on_click="ignore", key=f"telecharger_{cle}",
                           width="stretch")


PDF, XLSX = "application/pdf", ("application/vnd.openxmlformats-officedocument."
                                "spreadsheetml.sheet")

gauche, droite = st.columns(2, gap="medium")
with gauche:
    _carte("quotidien", "Note quotidienne",
           f"Deux à trois pages, datées du {fmt.date_courte(jour)}.",
           ["Chiffres clés et faits marquants du marché", "Signaux du jour, classés par niveau",
            "Carte des taux souverains et variations de la semaine",
            "Adjudications de la semaine, séances des quatorze prochains jours",
            "Mouvements de cours des obligations cotées à la BRVM"],
           f"Note_quotidienne_UMOA_{jour:%Y-%m-%d}.pdf",
           lambda: pdf.note_quotidienne(contexte_rapport, jour), PDF, "today")
    _carte("risque", "Rapport de risque du portefeuille",
           f"Portefeuille actif : {etat.nom_portefeuille()}, valorisé au "
           f"{fmt.date_courte(date_valorisation)}.",
           ["Valeur, rendement, duration, perte pour 100 pb", "Limites de gestion et statuts",
            "Expositions et sensibilités par maturité face à l'univers",
            "Valeur en risque historique à trois horizons, tests de résistance",
            "Liquidité, attribution sur trois mois et positions en annexe"],
           f"Rapport_de_risque_{date_valorisation:%Y-%m-%d}.pdf",
           lambda: pdf.rapport_risque(etat.positions(), etat.nom_portefeuille(), etat.limites(),
                                      contexte_rapport), PDF, "shield")
with droite:
    _carte("hebdomadaire", "Revue hebdomadaire",
           f"Semaine du {fmt.date_courte(debut_semaine)} au {fmt.date_courte(fin_semaine)}, "
           "cinq pages environ.",
           ["Synthèse, signaux et faits marquants de la semaine",
            "Courbes par émetteur, variations sur un mois, forme et position historique",
            "Marché primaire : opérations, levées mensuelles, grille des rendements servis",
            "Marché secondaire : volumes, plus gros échanges, écarts à la courbe",
            "Agenda, offre nette des quatre semaines à venir, indice obligataire"],
           f"Revue_hebdomadaire_UMOA_{fin_semaine:%Y-%m-%d}.pdf",
           lambda: pdf.revue_hebdomadaire(contexte_rapport), PDF, "date_range")
    _carte("classeur", "Classeur de données",
           "Excel, une feuille par sujet, nombres bruts et formats natifs.",
           ["Synthèse, faits marquants et signaux",
            "Courbes du jour et historique hebdomadaire sur trois ans",
            "Adjudications de douze mois et grille des rendements servis",
            "Transactions recalculées de trois mois, univers valorisé, agenda, tombées",
            "Portefeuille actif : positions, expositions, scénarios et flux à venir"],
           f"Donnees_marche_UMOA_{contexte_rapport['date']:%Y-%m-%d}.xlsx",
           lambda: classeur.classeur(contexte_rapport, etat.positions(),
                                     etat.nom_portefeuille()),
           XLSX, "table_view")

with ui.carte("apercu", "Aperçu de la note" + (" du jour" if jour == aujourdhui else ""),
              "Le texte d'ouverture de la note."):
    ui.faits(com.faits_marquants(contexte_rapport))

with ui.carte("automatique", "Production automatique",
              "Les mêmes fichiers, sans ouvrir l'application."):
    st.markdown("En ligne de commande, depuis la racine du dépôt :")
    st.code("python -m plateforme.rapports --tout --sortie rapports/\n"
            "python -m plateforme.rapports --risque --portefeuille positions.csv --nom \"Fonds A\"\n"
            "python -m plateforme.rapports --tout --date 2025-06-13",
            language="bash")
    st.markdown("Le workflow GitHub Actions « Rapports » les produit après chaque actualisation "
                "des données et les garde 90 jours dans l'onglet Actions du dépôt (rubrique "
                "Artifacts). Il peut aussi être lancé à la main.")

ui.pied()
