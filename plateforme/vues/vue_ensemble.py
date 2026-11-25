# -*- coding: utf-8 -*-
"""Vue d'ensemble : l'état du marché en une page, et ce qui mérite un regard aujourd'hui."""
from __future__ import annotations

from html import escape

import pandas as pd
import streamlit as st

from traitements import calendrier as mod_calendrier

from plateforme import config
from plateforme.moteur import commentaires as com, formats as fmt, portefeuille as pf
from plateforme.ui import composants as ui, etat, graphiques as gr, theme

ctx = etat.contexte()
courbes_, primaire, secondaire = ctx["courbes"], ctx["primaire"], ctx["secondaire"]
agenda, indice = ctx["agenda"], ctx["benchmark"]

ui.entete("Pilotage", "Vue d'ensemble",
          "Taux, adjudications, échanges et agenda de la semaine du "
          f"{fmt.jour_mois(ctx['semaine'][0])} au {fmt.jour_mois(ctx['semaine'][1])}, et les "
          "signaux à regarder en premier.",
          ui.pastilles_fraicheur(ctx["fraicheur"], ["Courbes de taux", "Marché secondaire",
                                                    "Marché primaire", "Cotations BRVM"],
                                 {"Marché primaire": primaire["derniere_date"]}))

# ---------------------------------------------------------------- indicateurs
taux_3, pente = courbes_["taux_3_ans"], courbes_["pente_2_10"]
synthese, precedente = primaire["synthese"], primaire["precedente"]
ecart_levees = (synthese["Retenu"] / precedente["Retenu"] - 1
                if precedente.get("Retenu") else float("nan"))
ecart_volume = (secondaire["volume"] / secondaire["mediane_12"] - 1
                if secondaire["mediane_12"] else float("nan"))
ecart_hebdo = (secondaire["volume"] / secondaire["precedente"] - 1
               if secondaire["precedente"] else float("nan"))
code = config.CODES_PAYS.get


def _taux(pb) -> str:
    return fmt.pourcent(pb / 10_000)


ui.kpis([
    ui.indicateur("Taux médian de la zone à 3 ans",
                  _taux(taux_3["Médiane"]) if taux_3 else fmt.ABSENT,
                  ui.delta_pb(taux_3["Variations"].get("1 semaine"), "sur la semaine")
                  if taux_3 else "",
                  bas=ui.fourchette_kpi(taux_3["Minimum"], taux_3["Médiane"], taux_3["Maximum"],
                                    f"{_taux(taux_3['Minimum'])} {code(taux_3['Pays minimum'])}",
                                    f"{_taux(taux_3['Maximum'])} {code(taux_3['Pays maximum'])}")
                  if taux_3 else ""),
    ui.indicateur("Pente 2-10 ans, médiane des pays",
                  fmt.points_base(pente["Médiane"]) if pente else fmt.ABSENT,
                  ui.delta_pb(pente["Variations"].get("1 semaine"), "sur la semaine")
                  if pente else "",
                  note=(f"{pente['Pays']} pays sur {len(config.PAYS)} publient un 10 ans"
                        if pente and pente["Pays"] < len(config.PAYS) else ""),
                  bas=ui.fourchette_kpi(pente["Minimum"], pente["Médiane"], pente["Maximum"],
                                    f"{fmt.points_base(pente['Minimum'])} "
                                    f"{code(pente['Pays minimum'])}",
                                    f"{fmt.points_base(pente['Maximum'])} "
                                    f"{code(pente['Pays maximum'])}")
                  if pente else ""),
    ui.indicateur("Levées de la semaine", fmt.milliards(synthese["Retenu"], unite=False),
                  ui.delta_pct(ecart_levees, "sur une semaine"),
                  note=f"{fmt.pluriel(synthese['Opérations'], 'adjudication')}, "
                       f"{fmt.pourcent(synthese['Taux de réalisation'], 0)} des enveloppes",
                  unite="Mds FCFA"),
    ui.indicateur("Couverture des adjudications", fmt.nombre(synthese["Couverture globale"]),
                  note=f"Soumis / annoncé, toutes opérations. Demande "
                       f"{com.qualifier_couverture(synthese['Couverture globale'])} ; "
                       f"quatre semaines : "
                       f"{fmt.nombre(primaire['quatre_semaines']['Couverture globale'])} fois",
                  unite="fois"),
    ui.indicateur("Volume du marché secondaire", fmt.milliards(secondaire["volume"], unite=False),
                  ui.delta_pct(ecart_volume, "contre sa médiane de 12 sem."),
                  note=(f"{fmt.pourcent(ecart_hebdo, 0, signe=True)} contre la semaine "
                        "précédente" if not fmt.manquant(ecart_hebdo) else ""),
                  serie=secondaire["serie_hebdo"].tail(26).tolist(), unite="Mds FCFA"),
    ui.indicateur("Indice obligataire 30/70", fmt.nombre(indice.get("niveau")),
                  f"{fmt.pourcent(indice.get('annee'), 2, signe=True)} | depuis le 1er janvier",
                  sens="bon" if (indice.get("annee") or 0) > 0 else "mauvais",
                  serie=indice["serie"]["Indice obligataire (30/70)"].tail(24).tolist()
                  if indice else None),
])

# ------------------------------------------------------------- blocs de cartes
def _carte_taux() -> None:
    with ui.carte("taux", "Carte des taux souverains",
                  "Taux de la dernière courbe publiée par émetteur et par maturité. La couleur "
                  "donne le sens et l'ampleur de la variation sur la période choisie."):
        variations = courbes_["variations"]
        horizons = [c for c in variations.columns
                    if c not in ("Pays", "Maturité", "Date de courbe", "Taux")]
        horizon = st.segmented_control("Variation sur", horizons, default=horizons[0],
                                       key="accueil_horizon", label_visibility="collapsed") \
            or horizons[0]
        pays = [p for p in config.PAYS if p in set(variations["Pays"])]
        niveaux = variations.pivot(index="Pays", columns="Maturité", values="Taux").reindex(pays)
        ecarts = variations.pivot(index="Pays", columns="Maturité", values=horizon).reindex(pays)
        st.markdown(ui.grille_thermique(
            niveaux, lambda v: fmt.nombre(v * 100, 2), couleurs=ecarts, amplitude=60.0,
            sous_texte=ecarts.map(lambda v: fmt.points_base(v) if pd.notna(v) else None),
            entetes=[fmt.duree(t) for t in niveaux.columns], premiere_colonne="Taux en %")
            + ui.legende_polarite(), unsafe_allow_html=True)
        ui.lecture(com.lire_carte_taux(variations, horizon, date=courbes_["date"],
                                       figees=courbes_["figees"], agenda=agenda["prochaines"]))
        st.page_link(etat.PAGES["courbes"], label="Analyser les courbes",
                     icon=":material/show_chart:")


def _carte_adjudications() -> None:
    with ui.carte("adjudications", "Adjudications de la semaine",
                  "Une ligne par opération. La prime compare le rendement servi à la courbe "
                  "publiée avant la séance."):
        semaine = primaire["semaine"]
        if semaine.empty:
            ui.note("Aucune adjudication classique sur la semaine.")
        else:
            lignes = []
            for _, op in semaine.sort_values("Date de l'opération", ascending=False).iterrows():
                couverture = op["Taux de couverture"]
                niveau = ("critique" if couverture < config.SEUIL_COUVERTURE_ALERTE
                          else "attention" if couverture < config.SEUIL_COUVERTURE_ATTENTION
                          else "bon")
                date_operation = op["Date de l'opération"]
                lignes.append([
                    f"{date_operation:%d/%m}", ui.puce_pays(op["Pays"]),
                    f"{fmt.milliards(op['Retenu (Mds FCFA)'], 1, False)} / "
                    f"{fmt.milliards(op['Annoncé (Mds FCFA)'], 0, False)}",
                    ui.etat(f"{fmt.nombre(couverture)} fois", niveau),
                    fmt.pourcent(op["Rendement moyen"]),
                    fmt.points_base(op["Prime à l'émission (pb)"])])
            st.markdown(ui.liste_html(
                ["Date", "Émetteur", "Retenu / annoncé (Mds)", "Couverture", "Rendement",
                 "Prime"], lignes, gauche=2), unsafe_allow_html=True)
        ui.lecture(com.lire_primaire(synthese, precedente=precedente) + " "
                   + com.lire_annee_primaire(primaire["annee"], primaire["annee_precedente"],
                                             ctx["date"].year))
        st.page_link(etat.PAGES["primaire"], label="Analyser le marché primaire",
                     icon=":material/gavel:")


def _carte_agenda() -> None:
    with ui.carte("agenda", "Prochaines adjudications",
                  "Séances annoncées (avis publié) ou planifiées (enveloppe indicative)."):
        prochaines = agenda["prochaines"].head(8)
        if prochaines.empty:
            ui.note("Aucune séance inscrite au calendrier.")
        else:
            lignes = []
            for _, seance in prochaines.iterrows():
                pays = seance["Pays"] if isinstance(seance["Pays"], str) else "Non précisé"
                detail = (f"{mod_calendrier.instrument_court(seance['Instrument'])} · "
                          f"{str(seance['État attendu']).lower()}")
                lignes.append([
                    f"{fmt.JOURS[seance['Date'].dayofweek][:3]}. {seance['Date']:%d/%m}",
                    f"{ui.puce_pays(pays)}<div class='note' style='margin:0 0 0 1.05rem'>"
                    f"{escape(detail)}</div>",
                    fmt.milliards(seance["Enveloppe (Mds FCFA)"], 0, False)])
            st.markdown(ui.liste_html(["Séance", "Émetteur", "Enveloppe (Mds)"], lignes,
                                      gauche=2, fort=2), unsafe_allow_html=True)
        ui.lecture(com.lire_agenda(agenda))
        st.page_link(etat.PAGES["calendrier"], label="Ouvrir le calendrier",
                     icon=":material/event:")


def _carte_secondaire() -> None:
    with ui.carte("secondaire", "Marché secondaire : volumes hebdomadaires",
                  "Milliards de FCFA échangés par semaine, six derniers mois."):
        hebdo = secondaire["serie_hebdo"].tail(26)
        gr.afficher(gr.barres_temps({"Volume échangé": hebdo}, hauteur=250, largeur_jours=4.6),
                    "accueil_secondaire")
        ui.lecture(com.lire_secondaire(secondaire))
        st.page_link(etat.PAGES["secondaire"], label="Analyser le marché secondaire",
                     icon=":material/swap_horiz:")


def _carte_indice() -> None:
    with ui.carte("indice", "Indice obligataire",
                  "Base 100 au 31 décembre 2019, composite 30 % coté et 70 % non coté."):
        serie = indice["serie"].set_index("Date").tail(36)
        gr.afficher(gr.lignes_temps(
            {"Composite 30/70": serie["Indice obligataire (30/70)"], "Coté": serie["Indice coté"],
             "Non coté": serie["Indice non coté"]}, unite="", accent="Composite 30/70",
            couleurs={"Composite 30/70": theme.jetons()["primaire"]}, hauteur=250),
            "accueil_indice")
        ui.lecture(com.lire_benchmark(indice))


def _carte_portefeuille() -> None:
    with ui.carte("portefeuille", "Portefeuille actif", etat.nom_portefeuille()):
        valorise = etat.valorise()
        if valorise.empty:
            ui.note("Aucun portefeuille chargé.")
        else:
            resume = pf.synthese(valorise)
            mesure = etat.var_portefeuille(28)
            st.markdown(ui.liste_html(["", ""], [
                ["Valeur", fmt.montant(resume["Valeur"])],
                ["Rendement", fmt.pourcent(resume["Rendement"])],
                ["Duration", fmt.nombre(resume["Duration"])],
                ["Perte pour une hausse de 100 pb", fmt.montant(resume["DV01"] * 100)],
                ["Valeur en risque à 99 %, un mois",
                 fmt.pourcent(mesure.get("VaR 99 % (part)"), 2) if mesure else fmt.ABSENT],
            ], fort=1), unsafe_allow_html=True)
            if etat.est_demonstration():
                ui.note("Positions fictives, pour parcourir l'outil. Importez les vôtres page "
                        "Portefeuille.")
        st.page_link(etat.PAGES["portefeuille"], label="Ouvrir le portefeuille",
                     icon=":material/work:")


# Deux colonnes indépendantes : chaque carte prend la hauteur de son contenu, sans laisser
# de vide en face d'une voisine plus longue.
gauche, droite = st.columns([1.6, 1], gap="medium")
with gauche:
    _carte_taux()
    _carte_adjudications()
    _carte_secondaire()
    _carte_indice()
with droite:
    with ui.carte("faits", "À retenir cette semaine"):
        ui.faits(com.faits_marquants(ctx)[2:])
    with ui.carte("signaux", "Signaux",
                  "Faits qui sortent de l'ordinaire, selon des règles affichées page Méthodes."):
        ui.signaux(ctx["signaux"], maximum=6)
        reste = len(ctx["signaux"]) - 6
        if reste > 0:
            with st.expander(f"Voir les {reste} autres signaux"):
                ui.signaux(ctx["signaux"][6:])
    _carte_agenda()
    _carte_portefeuille()

ui.pied()
