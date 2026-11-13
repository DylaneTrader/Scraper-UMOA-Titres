# -*- coding: utf-8 -*-
"""Marché secondaire : activité, rendements traités, liquidité des titres et fiabilité des prix."""
from __future__ import annotations

import numpy as np
import pandas as pd
import streamlit as st

from traitements import qualite_prix

from plateforme import config
from plateforme.moteur import commentaires as com, formats as fmt, marche
from plateforme.ui import composants as ui, etat, graphiques as gr, theme

PERIODES = {"3 mois": 91, "12 mois": 365, "3 ans": 3 * 365, "Tout l'historique": None}
EN_CLAIR = {"3 mois": "sur les trois derniers mois", "12 mois": "sur les douze derniers mois",
            "3 ans": "sur les trois dernières années", "Tout l'historique": "sur tout l'historique"}
SCORES = [qualite_prix.SCORE_A, qualite_prix.SCORE_B, qualite_prix.SCORE_C, "Non évaluable"]

ctx = etat.contexte()
brutes = etat.transactions()
date_fin = brutes["Date de transaction"].max()
source = etat.courbes()

ui.entete("Marchés", "Marché secondaire",
          "Transactions publiées chaque semaine par UMOA-Titres. Les rendements sont "
          "recalculés à partir du prix, la source les arrondissant au point entier depuis 2024.",
          ui.pastilles_fraicheur(ctx["fraicheur"], ["Marché secondaire"]))

c1, c2, c3 = st.columns([1.25, 2.1, 0.8])
periode = c1.segmented_control("Période", list(PERIODES), default="12 mois",
                               key="secondaire_periode") or "12 mois"
pays_choisis = c2.pills("Émetteurs", config.PAYS, selection_mode="multi", default=config.PAYS,
                        key="secondaire_pays") or config.PAYS
pays_choisis = [p for p in config.PAYS if p in pays_choisis]
with c3.popover("Traitement", icon=":material/tune:", width="stretch"):
    sans_doublons = st.checkbox("Écarter les transactions en double", True, key="sec_doublons")
    sans_negatifs = st.checkbox("Écarter les rendements nuls ou négatifs", True,
                                key="sec_negatifs")
    sans_atypiques = st.checkbox("Écarter les prix atypiques (score C)", False,
                                 key="sec_atypiques")
    profondeur = st.number_input("Transactions minimum par ligne", 1, 20, 1, key="sec_min")
    st.caption("Aucune ligne n'est supprimée des fichiers : ces réglages retirent des lignes "
               "du calcul affiché.")

filtrees = marche.filtrer_transactions(brutes, sans_doublons, sans_negatifs, sans_atypiques,
                                       int(profondeur))
debut = (brutes["Date de transaction"].min() if PERIODES[periode] is None
         else date_fin - pd.Timedelta(days=PERIODES[periode]))
donnees = filtrees[(filtrees["Date de transaction"] > debut)
                   & filtrees["Pays"].isin(pays_choisis)]
if donnees.empty:
    st.info("Aucune transaction pour cette sélection.")
    st.stop()

volume = donnees["Volume global (Mds FCFA)"].sum()
poids = donnees["Volume global (Mds FCFA)"]
atypiques = donnees[donnees["Score"] == qualite_prix.SCORE_C]
rendement = float(np.average(donnees["Rendement retenu"], weights=poids))
vie = float(np.average(donnees["Vie moyenne (années)"].fillna(
    donnees["Maturité résiduelle (années)"]), weights=poids))
ui.kpis([
    ui.indicateur("Volume échangé", fmt.milliards(volume, 0, False), unite="Mds FCFA",
                  note=f"Du {fmt.date_courte(donnees['Date de transaction'].min())} au "
                       f"{fmt.date_courte(date_fin)}"),
    ui.indicateur("Lignes traitées", fmt.entier(len(donnees)),
                  note=f"{fmt.entier(donnees['Nombre de transactions'].sum())} transactions"),
    ui.indicateur("Titres négociés", fmt.entier(donnees["ISIN"].nunique())),
    ui.indicateur("Rendement moyen pondéré", fmt.pourcent(rendement),
                  note="Recalculé depuis les prix, pondéré par les volumes"),
    ui.indicateur("Vie moyenne des titres échangés", fmt.nombre(vie, 1), unite="ans"),
    ui.indicateur("Volume à prix atypique",
                  fmt.pourcent(atypiques["Volume global (Mds FCFA)"].sum() / volume, 0),
                  note=f"{fmt.pluriel(len(atypiques), 'ligne')} classées C"),
])
retirees = filtrees.attrs.get("retirees") or {}
if retirees:
    ui.note("Lignes écartées par le traitement, sur tout l'historique : "
            + fmt.liste([f"{n} pour {motif}" for motif, n in retirees.items()]) + ".")

onglet_activite, onglet_rendements, onglet_liquidite, onglet_qualite, onglet_table = ui.onglets(
    ["Activité", "Rendements traités", "Liquidité des titres", "Fiabilité des prix",
     "Transactions"], "secondaire")

# -------------------------------------------------------------------- activité
with onglet_activite:
    hebdomadaire = PERIODES[periode] is not None and PERIODES[periode] <= 365
    cle_temps = "Semaine" if hebdomadaire else "Mois"
    serie = donnees.groupby([cle_temps, "Pays"])["Volume global (Mds FCFA)"].sum().unstack(
        "Pays").fillna(0.0)
    with ui.carte("volumes", f"Volumes échangés par {'semaine' if hebdomadaire else 'mois'}",
                  "Milliards de FCFA (prix et coupon couru compris), empilés par émetteur."):
        gr.afficher(gr.barres_temps({p: serie[p] for p in pays_choisis if p in serie},
                                    hauteur=340, largeur_jours=5 if hebdomadaire else 22),
                    "secondaire_volumes")
        ui.lecture(com.lire_volumes(
            serie.sum(axis=1), donnees.groupby("Pays")["Volume global (Mds FCFA)"].sum()
            .sort_values(ascending=False), rendement, EN_CLAIR[periode],
            "semaine" if hebdomadaire else "mois"))
        ui.donnees(serie.reset_index(), "volumes_secondaire",
                   {p: fmt.nombre for p in serie.columns})

    gauche, droite = st.columns(2, gap="medium")
    with gauche, ui.carte("par_pays", "Répartition par émetteur",
                          "Part du volume échangé sur la période."):
        par_pays = (donnees.groupby("Pays")["Volume global (Mds FCFA)"].sum()
                    .reindex(pays_choisis).dropna().sort_values(ascending=False))
        gr.afficher(gr.barres_horizontales(
            list(par_pays.index), par_pays.to_numpy(), "Mds", 0,
            texte=[f"{fmt.milliards(v, 0, False)} Mds · {fmt.pourcent(v / volume, 0)}"
                   for v in par_pays]), "secondaire_par_pays")
    with droite, ui.carte("rotation", "Rotation de l'encours sur douze mois",
                          "Volume échangé sur un an rapporté à l'encours vivant de l'émetteur : "
                          "ce qui distingue un compartiment actif d'un compartiment "
                          "simplement gros."):
        univers = etat.univers()
        encours = univers.groupby("Pays")["Encours (Mds FCFA)"].sum()
        annuel = filtrees[filtrees["Date de transaction"] > date_fin - pd.Timedelta(days=365)]
        rotation = (annuel.groupby("Pays")["Volume global (Mds FCFA)"].sum() / encours
                    ).reindex(pays_choisis).dropna().sort_values(ascending=False)
        gr.afficher(gr.barres_horizontales(list(rotation.index), rotation.to_numpy() * 100, "%",
                                           0), "secondaire_rotation")
        encours_choisis = encours.reindex(pays_choisis).sum()
        volume_choisis = annuel.loc[annuel["Pays"].isin(pays_choisis),
                                    "Volume global (Mds FCFA)"].sum()
        ensemble = (fmt.pourcent(volume_choisis / encours_choisis, 0)
                    if encours_choisis else fmt.ABSENT)
        if rotation.empty:
            ui.lecture("Aucun encours vivant connu pour les émetteurs choisis.")
        elif len(rotation) == 1:
            ui.lecture(f"Sur un an, {com.article(rotation.index[0])} a échangé "
                       f"{fmt.pourcent(rotation.iloc[0], 0)} de son encours vivant.")
        else:
            ui.lecture(f"Sur un an, {com.article(rotation.index[0])} a échangé "
                       f"{fmt.pourcent(rotation.iloc[0], 0)} de son encours vivant, "
                       f"{com.article(rotation.index[-1])} {fmt.pourcent(rotation.iloc[-1], 0)}. "
                       + ("Pour l'ensemble de la zone : "
                          if len(pays_choisis) == len(config.PAYS)
                          else "Pour l'ensemble des émetteurs choisis : ") + f"{ensemble}.")

# ---------------------------------------------------------- rendements traités
with onglet_rendements:
    annee = int(date_fin.year)
    courant = brutes[brutes["Année"] == annee]
    arrondis = np.isclose(courant["Rendement publié"] * 100,
                          (courant["Rendement publié"] * 100).round(0), atol=1e-6).mean()
    ui.lecture(com.lire_precision_rendements(arrondis, 2024), "À savoir")
    gauche, droite = st.columns([1.45, 1], gap="medium")
    with gauche, ui.carte("nuage", "Où se traitent les titres par rapport à la courbe",
                          "Chaque point est une ligne traitée ; la surface du point suit le "
                          "volume. La ligne est la dernière courbe de l'émetteur."):
        pays = st.selectbox("Émetteur", pays_choisis, key="secondaire_pays_nuage")
        bloc = donnees[donnees["Pays"] == pays]
        recents = bloc["Date de transaction"] > date_fin - pd.Timedelta(days=30)

        def _groupe(sous: pd.DataFrame, nom: str, attenue: bool) -> dict:
            echeance = sous["Vie moyenne (années)"].fillna(sous["Maturité résiduelle (années)"])
            return {"nom": nom, "x": echeance, "y": sous["Rendement retenu"] * 100,
                    "attenue": attenue, "couleur": theme.couleur_pays(pays),
                    "taille": np.clip(sous["Volume global (Mds FCFA)"].to_numpy() * 9, 20, 420),
                    "texte": [f"{isin} · {fmt.date_courte(d)}<br>{fmt.pourcent(r)} à "
                              f"{fmt.nombre(p * 100, 2)} % du pair<br>{fmt.milliards(v)}"
                              for isin, d, r, p, v in zip(
                                  sous["ISIN"], sous["Date de transaction"],
                                  sous["Rendement retenu"], sous["Prix moyen"],
                                  sous["Volume global (Mds FCFA)"])]}

        courbe = source.points(pays, date_fin)
        lignes = ([{"nom": "Courbe de l'émetteur", "x": courbe[0], "y": courbe[1] * 100,
                    "couleur": theme.jetons()["encre2"]}] if courbe is not None else [])
        figure = gr.nuage([_groupe(bloc[~recents], "Plus ancien sur la période", True),
                           _groupe(bloc[recents], "Trente derniers jours", False)],
                          "Vie moyenne du titre (années)", "Rendement recalculé", hauteur=400,
                          lignes=lignes)
        figure.update_xaxes(range=[0, 10.5])
        gr.afficher(figure, "secondaire_nuage")
    with droite, ui.carte("ecarts", "Écart à la courbe par émetteur",
                          "Écart Z médian des lignes fiables de la période : la marge à "
                          "laquelle le marché traite au-dessus (rouge) ou au-dessous (bleu) de "
                          "la courbe publiée."):
        fiables = donnees[(donnees["Score"] != qualite_prix.SCORE_C)
                          & donnees["Écart Z (pb)"].notna()]
        ecarts = fiables.groupby("Pays")["Écart Z (pb)"].median().reindex(pays_choisis).dropna()
        ecarts = ecarts.sort_values(ascending=False)
        gr.afficher(gr.barres_horizontales(list(ecarts.index), ecarts.to_numpy(), "pb", 0,
                                           polarite=True), "secondaire_ecarts")
        extremes = ""
        if len(ecarts) > 1:
            extremes = (f" De {fmt.points_base(ecarts.iloc[-1])} pour "
                        f"{com.article(ecarts.index[-1])} à {fmt.points_base(ecarts.iloc[0])} "
                        f"pour {com.article(ecarts.index[0])}.")
        ui.lecture(f"{com.majuscule(EN_CLAIR[periode])}, écart médian des émetteurs choisis : "
                   f"{fmt.points_base(fiables['Écart Z (pb)'].median())}.{extremes} Un écart négatif "
                   "durable signifie que les titres se traitent à un rendement inférieur à "
                   "celui de la courbe publiée : c'est cet écart, émetteur par émetteur, qui "
                   "sert à valoriser les titres sans transaction récente.")
        ui.methode("**Écart Z** : marge constante à ajouter à la courbe zéro-coupon de "
                   "l'émetteur pour retrouver le prix payé, chaque flux étant actualisé au taux "
                   "de sa date. Il se calcule sur la courbe publiée le jour de la transaction "
                   "ou avant. Les lignes classées C en sont exclues.")

# --------------------------------------------------------- liquidité des titres
with onglet_liquidite:
    liquidite = etat.liquidite()
    liquidite = liquidite[liquidite["Pays"].isin(pays_choisis)]
    repartition = liquidite.groupby("Liquidité").agg(
        Titres=("ISIN", "count"), Encours=("Encours (Mds FCFA)", "sum")).reindex(
        config.CLASSES_LIQUIDITE).fillna(0.0)
    gauche, droite = st.columns([1, 1.5], gap="medium")
    with gauche, ui.carte("classes", "Classes de liquidité des titres vivants",
                          "Selon l'activité des douze derniers mois."):
        total = repartition["Encours"].sum()
        lignes = [[classe, fmt.entier(l["Titres"]), fmt.milliards(l["Encours"], 0, False),
                   fmt.pourcent(l["Encours"] / total if total else np.nan, 0)]
                  for classe, l in repartition.iterrows()]
        st.markdown(ui.liste_html(["Classe", "Titres", "Encours (Mds)", "Part de l'encours"],
                                  lignes, fort=3), unsafe_allow_html=True)
        liquides = repartition.loc[config.CLASSES_LIQUIDITE[:2], "Encours"].sum()
        ui.lecture(f"{fmt.pourcent(liquides / total if total else np.nan, 0)} de l'encours "
                   "vivant est porté par des titres classés liquides ou intermédiaires ; "
                   f"{fmt.pourcent(repartition.loc['Sans échange', 'Encours'] / total if total else np.nan, 0)}"
                   " n'a pas traité une seule fois en un an.")
        ui.methode("**Liquide** : au moins 6 séances sur un an, la dernière à moins de 60 jours. "
                   "**Intermédiaire** : au moins 3 séances, la dernière à moins de six mois. "
                   "**Peu liquide** : au moins une séance. **Sans échange** : aucune. Les seuils "
                   "sont bas parce que le marché l'est ; ils se règlent dans `config.py`.")
    with droite, ui.carte("actifs", "Titres les plus actifs",
                          "Classés par nombre de séances traitées sur douze mois."):
        actifs = liquidite.sort_values(["Séances", "Volume (Mds FCFA)"], ascending=False).head(40)
        ui.tableau(actifs[["ISIN", "Pays", "Instrument", "Échéance", "Encours (Mds FCFA)",
                           "Séances", "Volume (Mds FCFA)", "Rotation",
                           "Jours depuis le dernier échange", "Liquidité"]], {
            "Encours (Mds FCFA)": fmt.nombre, "Séances": fmt.entier,
            "Volume (Mds FCFA)": fmt.nombre, "Rotation": lambda v: fmt.pourcent(v, 0),
            "Jours depuis le dernier échange": fmt.entier}, hauteur=380)

# ----------------------------------------------------------- fiabilité des prix
with onglet_qualite:
    gauche, droite = st.columns([1, 1.5], gap="medium")
    with gauche, ui.carte("scores", "Classement des lignes de la période",
                          "A : cohérent avec la courbe. B : à surveiller. C : atypique, "
                          "c'est-à-dire écarté de la courbe sans profondeur suffisante."):
        synthese = donnees.groupby("Score").agg(
            Lignes=("ISIN", "size"), Volume=("Volume global (Mds FCFA)", "sum")).reindex(
            SCORES).fillna(0.0)
        classes = {SCORES[0]: "bon", SCORES[1]: "attention", SCORES[2]: "critique"}
        # Les libellés de traitements/ sont de la forme « A, tiret, qualificatif ».
        lignes = [[ui.etat(score.split(" ", 2)[-1].capitalize() if score in classes else score,
                           classes.get(score, "info")),
                   fmt.entier(l["Lignes"]), fmt.pourcent(l["Lignes"] / len(donnees), 0),
                   fmt.milliards(l["Volume"], 0, False), fmt.pourcent(l["Volume"] / volume, 0)]
                  for score, l in synthese.iterrows()]
        st.markdown(ui.liste_html(["Classement", "Lignes", "Part", "Volume (Mds)",
                                   "Part du volume"], lignes), unsafe_allow_html=True)
        retenu = donnees[donnees["Score"] != qualite_prix.SCORE_C]
        rendement_retenu = float(np.average(retenu["Rendement retenu"],
                                            weights=retenu["Volume global (Mds FCFA)"]))
        ui.lecture(f"Rendement moyen pondéré de toutes les lignes : {fmt.pourcent(rendement)} ; "
                   f"hors lignes atypiques : {fmt.pourcent(rendement_retenu)}. L'écart de "
                   f"{fmt.points_base((rendement_retenu - rendement) * 10_000, signe=False)} "
                   "mesure ce que les transactions hors marché coûtent à la lecture du marché.")
    with droite, ui.carte("atypiques", "Lignes atypiques, les plus gros volumes d'abord",
                          "À regarder avant d'utiliser un prix : une ligne isolée très écartée "
                          "de la courbe est un transfert plus qu'un prix de marché."):
        table = atypiques.sort_values("Volume global (Mds FCFA)", ascending=False).head(100)
        ui.tableau(table[["Date de transaction", "Pays", "ISIN", "Vie moyenne (années)",
                          "Prix moyen", "Rendement retenu", "Écart courbe (pb)",
                          "Nombre de transactions", "Volume global (Mds FCFA)", "Motifs"]], {
            "Vie moyenne (années)": lambda v: fmt.nombre(v, 1),
            "Prix moyen": lambda v: fmt.nombre(v * 100, 2), "Rendement retenu": fmt.pourcent,
            "Écart courbe (pb)": fmt.points_base, "Nombre de transactions": fmt.entier,
            "Volume global (Mds FCFA)": fmt.nombre}, hauteur=380)

# ----------------------------------------------------------------- transactions
with onglet_table, ui.carte("transactions", "Transactions de la période",
                            "Rendement publié par la source et rendement recalculé depuis le "
                            "prix, côte à côte."):
    table = donnees.sort_values("Date de transaction", ascending=False)
    colonnes = ["Date de transaction", "Pays", "Instrument", "ISIN", "Coupon", "Date d'échéance",
                "Prix moyen", "Rendement publié", "Rendement recalculé", "Écart Z (pb)",
                "Nombre de transactions", "Volume global (Mds FCFA)", "Score",
                "Origine du rendement"]
    ui.tableau(table[colonnes].head(2000), {
        "Coupon": fmt.pourcent, "Prix moyen": lambda v: fmt.nombre(v * 100, 2),
        "Rendement publié": fmt.pourcent, "Rendement recalculé": fmt.pourcent,
        "Écart Z (pb)": fmt.points_base, "Nombre de transactions": fmt.entier,
        "Volume global (Mds FCFA)": fmt.nombre}, hauteur=520)
    if len(table) > 2000:
        ui.note(f"Tableau limité aux 2 000 lignes les plus récentes sur {fmt.entier(len(table))} ; "
                "l'export contient tout.")
    st.download_button("Télécharger en CSV", ui.csv(table[colonnes]),
                       file_name="transactions_marche_secondaire.csv", mime="text/csv",
                       icon=":material/download:", on_click="ignore")

ui.pied()
