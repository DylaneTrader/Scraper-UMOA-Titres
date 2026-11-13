# -*- coding: utf-8 -*-
"""Marché primaire : ce que lèvent les Trésors, à quel prix et face à quelle demande."""
from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from plateforme import config
from plateforme.moteur import commentaires as com, formats as fmt, marche
from plateforme.ui import composants as ui, etat, graphiques as gr, theme

PERIODES = {"12 mois": 365, "3 ans": 3 * 365, "Tout l'historique": None}
#: La période choisie, dite dans une phrase de lecture.
EN_CLAIR = {"Année en cours": "depuis le début de l'année", "12 mois": "sur les douze derniers mois",
            "3 ans": "sur les trois dernières années", "Tout l'historique": "sur tout l'historique"}

ctx = etat.contexte()
detail_complet = etat.adjudications()
operations_completes = etat.operations()
date_fin = ctx["primaire"]["derniere_date"]
source = etat.courbes()

ui.entete("Marchés", "Marché primaire",
          "Adjudications classiques des huit Trésors : montants levés, demande des "
          "investisseurs, rendement servi et prime payée par rapport à la courbe.",
          ui.pastilles_fraicheur(ctx["fraicheur"], ["Marché primaire"],
                                 {"Marché primaire": date_fin}))

c1, c2 = st.columns([1, 2.2])
periode = c1.segmented_control("Période", ["Année en cours", *PERIODES], default="12 mois",
                               key="primaire_periode") or "12 mois"
pays_choisis = c2.pills("Émetteurs", config.PAYS, selection_mode="multi", default=config.PAYS,
                        key="primaire_pays") or config.PAYS
pays_choisis = [p for p in config.PAYS if p in pays_choisis]

if periode == "Année en cours":
    debut = pd.Timestamp(date_fin.year, 1, 1)
elif PERIODES[periode] is None:
    debut = operations_completes["Date de l'opération"].min()
else:
    debut = date_fin - pd.Timedelta(days=PERIODES[periode])


def _filtrer(table: pd.DataFrame) -> pd.DataFrame:
    jour = table["Date de l'opération"]
    return table[(jour >= debut) & (jour <= date_fin) & table["Pays"].isin(pays_choisis)]


ops, detail = _filtrer(operations_completes), _filtrer(detail_complet)
en_clair = EN_CLAIR[periode]
selection = ("les huit Trésors" if len(pays_choisis) == len(config.PAYS)
             else com.article(pays_choisis[0]) if len(pays_choisis) == 1
             else f"les {fmt.en_lettres(len(pays_choisis))} émetteurs choisis")
resume = marche.synthese_primaire(ops)
ui.kpis([
    ui.indicateur("Montant levé", fmt.milliards(resume["Retenu"], 0, False),
                  note=fmt.pluriel(resume["Opérations"], "adjudication"), unite="Mds FCFA"),
    ui.indicateur("Enveloppes servies", fmt.pourcent(resume["Taux de réalisation"], 0),
                  note=f"{fmt.milliards(resume['Annoncé'], 0)} annoncés"),
    ui.indicateur("Couverture médiane", fmt.nombre(resume["Couverture médiane"]),
                  note=f"Demande {com.qualifier_couverture(resume['Couverture médiane'])}",
                  unite="fois"),
    ui.indicateur("Rendement moyen pondéré", fmt.pourcent(resume["Rendement moyen"]),
                  note="Pondéré par les montants retenus"),
    ui.indicateur("Maturité moyenne", fmt.nombre(resume["Maturité moyenne"], 1), unite="ans"),
    ui.indicateur("Prime médiane à l'émission", fmt.points_base(resume["Prime médiane (pb)"]),
                  note="Rendement servi moins courbe de la veille"),
])

if ops.empty:
    st.info("Aucune adjudication classique pour cette sélection.")
    st.stop()

onglet_volumes, onglet_cout, onglet_prime, onglet_resultats = ui.onglets(
    ["Volumes et demande", "Coût de financement", "Prime à l'émission", "Résultats détaillés"],
    "primaire")

# ----------------------------------------------------------- volumes et demande
with onglet_volumes:
    mensuel = (ops.groupby(["Mois de l'opération", "Pays"])["Retenu (Mds FCFA)"].sum()
               .unstack("Pays").fillna(0.0))
    with ui.carte("volumes", "Montants levés par mois",
                  "Milliards de FCFA retenus, empilés par émetteur. Les rachats, échanges et "
                  "adjudications ciblées sont hors périmètre."):
        gr.afficher(gr.barres_temps({p: mensuel[p] for p in pays_choisis if p in mensuel},
                                    hauteur=340, largeur_jours=22), "primaire_volumes")
        ui.lecture(com.lire_primaire(resume, periode=en_clair))
        ui.donnees(mensuel.reset_index().rename(columns={"Mois de l'opération": "Mois"}),
                   "levees_mensuelles", {p: fmt.nombre for p in mensuel.columns})

    gauche, droite = st.columns(2, gap="medium")
    with gauche, ui.carte("couverture", "Couverture des adjudications",
                          "Montant soumis rapporté au montant annoncé, médiane mensuelle des "
                          "opérations. Sous 1, l'enveloppe n'est pas couverte."):
        couverture = ops.groupby("Mois de l'opération")["Taux de couverture"].median()
        figure = gr.lignes_temps({"Couverture médiane": couverture}, unite="fois", hauteur=300,
                                 couleurs={"Couverture médiane": theme.jetons()["primaire"]})
        figure.add_hline(y=1.0, line=dict(color=theme.jetons()["critique"], width=1.4,
                                          dash="dash"),
                         annotation_text="Enveloppe couverte", annotation_position="bottom left",
                         annotation_font=dict(size=11, color=theme.jetons()["encre2"]))
        gr.afficher(figure, "primaire_couverture")
        sous = ops[ops["Taux de couverture"] < 1]
        ui.lecture(f"{com.majuscule(en_clair)}, {fmt.pluriel(len(sous), 'adjudication')} sur "
                   f"{len(ops)} {'ont' if len(sous) > 1 else 'a'} laissé l'enveloppe non couverte "
                   f"({fmt.pourcent(len(sous) / len(ops), 0)}). Couverture médiane : "
                   f"{fmt.fois(resume['Couverture médiane'])}.")
    with droite, ui.carte("cumul", "Levées cumulées depuis le 1er janvier",
                          "L'année en cours face aux trois précédentes, pour les émetteurs "
                          "choisis."):
        base = operations_completes[operations_completes["Pays"].isin(pays_choisis)]
        cumul = marche.cumul_annuel(base)
        annees = sorted(cumul["Année"].unique())[-4:]
        j = theme.jetons()
        figure = go.Figure()
        for annee in annees:
            serie = cumul[cumul["Année"] == annee]
            courante = annee == annees[-1]
            figure.add_trace(go.Scatter(
                x=serie["Jour"], y=serie["Cumul (Mds FCFA)"], name=str(annee), mode="lines",
                line=dict(color=j["primaire"] if courante else j["attenue"],
                          width=2.4 if courante else 1.3, shape="hv"),
                hovertemplate="%{y:.0f} Mds<extra>" + str(annee) + "</extra>"))
        figure.update_layout(**gr.disposition(300), hovermode="x unified")
        figure.update_xaxes(tickvals=[1, 60, 121, 182, 244, 305], range=[1, 366],
                            ticktext=["janv.", "mars", "mai", "juil.", "sept.", "nov."])
        figure.update_yaxes(ticksuffix=" Mds")
        gr.afficher(figure, "primaire_cumul")
        jour_base = base["Date de l'opération"]
        annee_en_cours = base[(jour_base.dt.year == date_fin.year) & (jour_base <= date_fin)]
        meme_date = date_fin - pd.DateOffset(years=1)
        annee_passee = base[(jour_base.dt.year == date_fin.year - 1) & (jour_base <= meme_date)]
        ui.lecture(com.lire_annee_primaire(marche.synthese_primaire(annee_en_cours),
                                           marche.synthese_primaire(annee_passee),
                                           date_fin.year, selection)
                   or f"Aucune adjudication en {date_fin.year} pour {selection}.")

    with ui.carte("emetteurs", "Par émetteur sur la période",
                  "Montants de l'opération entière ; couverture et prime en médiane."):
        lignes = []
        for pays in pays_choisis:
            bloc = ops[ops["Pays"] == pays]
            if bloc.empty:
                continue
            s = marche.synthese_primaire(bloc)
            lignes.append([ui.puce_pays(pays), fmt.entier(s["Opérations"]),
                           fmt.milliards(s["Retenu"], 0, False),
                           fmt.pourcent(s["Retenu"] / resume["Retenu"], 0),
                           fmt.pourcent(s["Taux de réalisation"], 0),
                           fmt.nombre(s["Couverture médiane"]) + " fois",
                           fmt.pourcent(s["Rendement moyen"]), fmt.duree(s["Maturité moyenne"]),
                           fmt.points_base(s["Prime médiane (pb)"])])
        st.markdown(ui.liste_html(
            ["Émetteur", "Adjudications", "Levé (Mds)", "Part", "Enveloppes servies",
             "Couverture", "Rendement moyen", "Maturité moyenne", "Prime médiane"], lignes,
            fort=2), unsafe_allow_html=True)

# ------------------------------------------------------------ coût de financement
with onglet_cout:
    with ui.carte("grille", "Ce que paie chaque Trésor aujourd'hui",
                  "Dernier rendement actuariel servi sur trois mois, par émetteur et par "
                  "maturité standard. Plus la case est foncée, plus le taux est élevé."):
        grille = marche.grille_des_taux(detail_complet[detail_complet["Pays"].isin(pays_choisis)],
                                        date_fin)
        if grille.empty:
            ui.note("Aucune adjudication sur les trois derniers mois.")
        else:
            st.markdown(ui.grille_thermique(
                grille, lambda v: fmt.nombre(v * 100, 2), polarite=False,
                entetes=[fmt.duree(t) for t in grille.columns], premiere_colonne="Rendement en %"),
                unsafe_allow_html=True)
            plus_cher = grille.stack().idxmax()
            moins_cher = grille.stack().idxmin()
            constat = (f"Rendement le plus élevé servi sur trois mois : "
                       f"{fmt.pourcent(grille.stack().max())} ({plus_cher[0]}, "
                       f"{fmt.duree(plus_cher[1])}).")
            if grille.stack().size > 1:
                constat += (f" Le plus bas : {fmt.pourcent(grille.stack().min())} "
                            f"({moins_cher[0]}, {fmt.duree(moins_cher[1])}).")
            ui.lecture(constat + " Les BAT sont convertis en rendement actuariel pour être "
                       "comparables aux obligations.")

    gauche, droite = st.columns(2, gap="medium")
    with gauche, ui.carte("cout_temps", "Rendement servi dans le temps",
                          "Moyenne trimestrielle pondérée par les montants retenus, à la "
                          "maturité standard choisie."):
        disponibles = sorted(detail["Maturité standard"].dropna().unique())
        tenor = st.select_slider("Maturité", disponibles,
                                 value=3.0 if 3.0 in disponibles else disponibles[0],
                                 format_func=fmt.duree, key="primaire_tenor")
        bloc = detail[detail["Maturité standard"] == tenor].copy()
        bloc["Trimestre"] = bloc["Date de l'opération"].dt.to_period("Q").dt.to_timestamp()
        bloc["_p"] = bloc["Montant retenu (Mds FCFA)"].clip(lower=0)
        bloc["_r"] = bloc["Rendement actuariel"] * bloc["_p"]
        agrege = bloc.groupby(["Trimestre", "Pays"])[["_r", "_p"]].sum()
        trimestriel = (agrege["_r"] / agrege["_p"].where(agrege["_p"] > 0)).unstack("Pays") * 100
        gr.afficher(gr.lignes_temps({p: trimestriel[p].dropna() for p in pays_choisis
                                     if p in trimestriel}, hauteur=320), "primaire_cout")
        if not trimestriel.empty:
            dernier = trimestriel.index.max()
            derniers = trimestriel.loc[dernier].dropna()
            if len(derniers):
                rang = (dernier.month - 1) // 3 + 1
                trimestre = f"{'1er' if rang == 1 else f'{rang}e'} trimestre {dernier.year}"
                if len(derniers) == 1:
                    phrase = (f"À {fmt.duree(tenor)}, au {trimestre}, le rendement moyen servi "
                              f"{com.de(derniers.index[0])} est de "
                              f"{fmt.pourcent(derniers.iloc[0] / 100)}")
                else:
                    phrase = (f"À {fmt.duree(tenor)}, au {trimestre}, le rendement servi le plus "
                              f"élevé est celui {com.de(derniers.idxmax())} "
                              f"({fmt.pourcent(derniers.max() / 100)}), le plus bas celui "
                              f"{com.de(derniers.idxmin())} "
                              f"({fmt.pourcent(derniers.min() / 100)})")
                ui.lecture(phrase + ".")
    with droite, ui.carte("face_courbe", "Les adjudications face à la courbe",
                          "Chaque point est un titre adjugé ; la ligne est la courbe du jour "
                          "de l'émetteur. En couleur, les trois derniers mois."):
        pays = st.selectbox("Émetteur", pays_choisis, key="primaire_pays_courbe")
        bloc = detail_complet[(detail_complet["Pays"] == pays)
                              & (detail_complet["Date de l'opération"]
                                 > date_fin - pd.Timedelta(days=365))]
        recents = bloc["Date de l'opération"] > date_fin - pd.Timedelta(days=91)

        def _groupe(sous: pd.DataFrame, nom: str, attenue: bool) -> dict:
            return {"nom": nom, "x": sous["Maturité (années)"],
                    "y": sous["Rendement actuariel"] * 100, "attenue": attenue,
                    "couleur": theme.couleur_pays(pays),
                    "taille": 11,
                    "texte": [f"{fmt.date_courte(d)} · {i} {fmt.duree(m)}<br>"
                              f"{fmt.pourcent(r)} · {fmt.milliards(v)} retenus"
                              for d, i, m, r, v in zip(sous["Date de l'opération"],
                                                       sous["Instrument"],
                                                       sous["Maturité (années)"],
                                                       sous["Rendement actuariel"],
                                                       sous["Montant retenu (Mds FCFA)"])]}

        courbe = source.points(pays, ctx["date"])
        lignes = ([{"nom": f"Courbe du {fmt.date_courte(ctx['date'])}", "x": courbe[0],
                    "y": courbe[1] * 100, "couleur": theme.jetons()["encre2"]}]
                  if courbe is not None else [])
        figure = gr.nuage([_groupe(bloc[~recents], "Entre 3 et 12 mois", True),
                           _groupe(bloc[recents], "Trois derniers mois", False)],
                          "Maturité (années)", "Rendement actuariel", hauteur=330,
                          lignes=lignes)
        figure.update_xaxes(range=[0, max(10.5, bloc["Maturité (années)"].max() + 0.5)
                                   if len(bloc) else 10.5])
        gr.afficher(figure, "primaire_face_courbe")
        trois_mois = bloc[recents]
        primes_recentes = (trois_mois["Prime à l'émission (pb)"].dropna()
                           if "Prime à l'émission (pb)" in trois_mois else pd.Series(dtype=float))
        if trois_mois.empty:
            ui.lecture(f"Aucun titre adjugé pour {com.article(pays)} sur les trois derniers mois.")
        else:
            phrase = (f"{com.majuscule(com.article(pays))} : "
                      f"{fmt.pluriel(len(trois_mois), 'titre')} adjugé"
                      f"{'s' if len(trois_mois) > 1 else ''} sur trois mois, pour "
                      f"{fmt.milliards(trois_mois['Montant retenu (Mds FCFA)'].sum())} retenus.")
            if len(primes_recentes):
                phrase += (f" Prime médiane face à la courbe de la veille : "
                           f"{fmt.points_base(primes_recentes.median())}.")
            ui.lecture(phrase)

# ------------------------------------------------------------- prime à l'émission
with onglet_prime:
    gauche, droite = st.columns([1, 1.3], gap="medium")
    avec_prime = ops.dropna(subset=["Prime à l'émission (pb)"])
    with gauche, ui.carte("prime_pays", "Prime médiane par émetteur",
                          "Rouge : l'émetteur paie plus que sa courbe pour placer ses titres ; "
                          "bleu : il est servi en dessous."):
        medianes = (avec_prime.groupby("Pays")["Prime à l'émission (pb)"].median()
                    .reindex(pays_choisis).dropna().sort_values(ascending=False))
        if medianes.empty:
            ui.note("Prime non calculable sur la période (courbe absente).")
        else:
            gr.afficher(gr.barres_horizontales(list(medianes.index), medianes.to_numpy(), "pb", 0,
                                               polarite=True), "primaire_prime_pays")
            ui.lecture(com.lire_primes_medianes(medianes, en_clair))
    with droite, ui.carte("prime_temps", "Prime à l'émission dans le temps",
                          "Médiane mensuelle des opérations des émetteurs choisis, en points "
                          "de base."):
        serie = avec_prime.groupby("Mois de l'opération")["Prime à l'émission (pb)"].median()
        gr.afficher(gr.lignes_temps({"Prime médiane": serie}, unite="pb", decimales=0,
                                    hauteur=300, zero=True,
                                    couleurs={"Prime médiane": theme.jetons()["primaire"]}),
                    "primaire_prime_temps")
    with ui.carte("tension", "Dispersion des offres retenues",
                  "Écart entre le taux marginal (la dernière offre servie) et le taux moyen "
                  "pondéré : large, le Trésor a dû aller chercher des offres chères pour "
                  "remplir son enveloppe. Le taux marginal n'est publié que pour une partie "
                  "des titres."):
        tension = detail.dropna(subset=["Taux marginal (déc.)", "Taux moyen pondéré (déc.)"])
        tension = tension.assign(**{"Écart (pb)": (tension["Taux marginal (déc.)"]
                                                   - tension["Taux moyen pondéré (déc.)"])
                                    * 10_000})
        par_pays = tension.groupby("Pays")["Écart (pb)"].agg(["median", "count"]).reindex(
            pays_choisis).dropna()
        if par_pays.empty:
            ui.note("Taux marginal non publié sur la période.")
        else:
            lignes = [[ui.puce_pays(p), fmt.points_base(l["median"], signe=False),
                       fmt.entier(l["count"])] for p, l in par_pays.iterrows()]
            st.markdown(ui.liste_html(["Émetteur", "Écart médian marginal moins moyen",
                                       "Titres avec taux marginal"], lignes),
                        unsafe_allow_html=True)
    ui.methode("**Prime à l'émission** : rendement actuariel servi moins taux de la courbe de "
               "l'émetteur à la même maturité, lue sur la dernière courbe publiée **avant** "
               "l'adjudication. Pour une opération à plusieurs titres, moyenne pondérée par les "
               "montants retenus. Les BAT sont convertis du rendement monétaire Exact/360 au "
               "rendement actuariel Exact/365. Une prime isolée peut tenir au bruit de la "
               "courbe plus qu'à l'adjudication : la médiane sur plusieurs opérations est plus "
               "fiable.")

# ------------------------------------------------------------ résultats détaillés
with onglet_resultats:
    with ui.carte("resultats", "Adjudications de la période",
                  "Une ligne par opération, la plus récente d'abord. Sélectionnez une ligne "
                  "pour voir ses titres."):
        table = ops.sort_values("Date de l'opération", ascending=False).reset_index(drop=True)
        colonnes = ["Date de l'opération", "Pays", "Instruments", "Titres", "Annoncé (Mds FCFA)",
                    "Soumis (Mds FCFA)", "Retenu (Mds FCFA)", "Taux de couverture",
                    "Taux de réalisation", "Rendement moyen", "Maturité moyenne (années)",
                    "Prime à l'émission (pb)"]
        choix = ui.tableau(table[colonnes], {
            "Annoncé (Mds FCFA)": fmt.nombre, "Soumis (Mds FCFA)": fmt.nombre,
            "Retenu (Mds FCFA)": fmt.nombre, "Taux de couverture": fmt.nombre,
            "Taux de réalisation": lambda v: fmt.pourcent(v, 0),
            "Rendement moyen": fmt.pourcent,
            "Maturité moyenne (années)": lambda v: fmt.nombre(v, 1),
            "Prime à l'émission (pb)": fmt.points_base}, hauteur=420, cle="primaire_table",
            selection=True)
        st.download_button("Télécharger en CSV", ui.csv(table[colonnes]),
                           file_name="adjudications.csv", mime="text/csv",
                           icon=":material/download:", on_click="ignore")
    if choix is not None:
        operation = table.iloc[choix]
        titres = detail[(detail["Opération"] == operation["Opération"])
                        & (detail["Date de l'opération"] == operation["Date de l'opération"])]
        date_operation = operation["Date de l'opération"]
        with ui.carte("operation", f"{operation['Pays']}, {fmt.date_longue(date_operation)}",
                      "Résultat titre par titre."):
            ui.tableau(titres[["ISIN", "Instrument", "Échéance", "Maturité (années)",
                               "Montant soumis (Mds FCFA)", "Montant retenu (Mds FCFA)",
                               "Taux de service", "Taux marginal (déc.)", "Rendement actuariel",
                               "Taux de courbe", "Prime à l'émission (pb)", "Variation (pb)"]], {
                "Maturité (années)": lambda v: fmt.nombre(v, 1),
                "Montant soumis (Mds FCFA)": fmt.nombre, "Montant retenu (Mds FCFA)": fmt.nombre,
                "Taux de service": lambda v: fmt.pourcent(v, 0),
                "Taux marginal (déc.)": fmt.pourcent, "Rendement actuariel": fmt.pourcent,
                "Taux de courbe": fmt.pourcent, "Prime à l'émission (pb)": fmt.points_base,
                "Variation (pb)": fmt.points_base})
            ui.lecture(com.lire_prime(operation["Prime à l'émission (pb)"], operation["Pays"]))
            if isinstance(operation.get("Lien"), str) and operation["Lien"].startswith("http"):
                st.link_button("Fiche de l'émission sur umoatitres.org", operation["Lien"],
                               icon=":material/open_in_new:")

ui.pied()
