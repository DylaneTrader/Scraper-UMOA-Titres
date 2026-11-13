# -*- coding: utf-8 -*-
"""Courbes de taux : niveaux, variations, histoire, écarts entre pays, facteurs et terme."""
from __future__ import annotations

from html import escape

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from plateforme import config
from plateforme.moteur import commentaires as com, courbes_avancees as ca, formats as fmt
from plateforme.ui import composants as ui, etat, graphiques as gr, theme

NIVEAUX = {"Courbe officielle lissée": "officielle", "Zéro coupon brut": "brut"}
COMPARAISONS = [*config.HORIZONS, "Début d'année"]

ctx = etat.contexte()
ui.entete("Marchés", "Courbes de taux",
          "Courbes zéro-coupon publiées chaque semaine par UMOA-Titres pour les huit Trésors : "
          "où sont les taux, comment ils ont bougé et ce que leur forme dit.",
          ui.pastilles_fraicheur(ctx["fraicheur"], ["Courbes de taux"]))

# ------------------------------------------------------------------- filtres
c1, c2, c3 = st.columns([1, 1.6, 1.2])
niveau = NIVEAUX[c1.selectbox("Niveau de lecture", list(NIVEAUX), key="courbes_niveau",
                              help="La courbe officielle est celle qu'UMOA-Titres publie après "
                                   "lissage : c'est la référence de place. Le zéro coupon brut "
                                   "sert à l'audit.")]
source = etat.courbes(niveau)
dates = source.dates()[::-1]
date = c3.selectbox("Date de courbe", dates, format_func=fmt.date_courte, key="courbes_date")
comparaison = c2.segmented_control("Comparer à il y a", COMPARAISONS, default="1 mois",
                                   key="courbes_comparaison") or "1 mois"
pays_choisis = st.pills("Émetteurs", source.pays, selection_mode="multi", default=source.pays,
                        key="courbes_pays") or source.pays
pays_choisis = [p for p in config.PAYS if p in pays_choisis]


def date_comparee(pays: str) -> pd.Timestamp | None:
    reference = source.date_applicable(pays, date)
    if reference is None:
        return None
    if comparaison == "Début d'année":
        return source.date_applicable(pays, pd.Timestamp(reference.year - 1, 12, 31))
    return source.date_anterieure(reference, config.HORIZONS[comparaison], pays)


variations = ca.tableau_variations(source, date)
zone = variations.groupby("Maturité")[["Taux", comparaison]].mean()
panel = source.panel()
panel = panel[panel.index <= pd.Timestamp(date)]
pentes = ca.pentes(panel)
pentes_jour = pentes.sort_values("Date").groupby("Pays").tail(1).set_index("Pays")
a_3_ans = variations[variations["Maturité"] == 3.0].set_index("Pays")["Taux"].dropna()

ui.kpis([
    *[ui.indicateur(f"Zone à {fmt.duree(t)}", fmt.pourcent(zone.loc[t, "Taux"]),
                    ui.delta_pb(zone.loc[t, comparaison], f"en {comparaison}"
                                if comparaison != "Début d'année" else "depuis janvier"))
      for t in (1.0, 3.0, 5.0, 10.0)],
    ui.indicateur("Pente 2-10 ans médiane",
                  fmt.points_base(pentes_jour["Pente 2-10 ans"].median()),
                  note=f"Courbe {com.qualifier_pente(pentes_jour['Pente 2-10 ans'].median())}"),
    ui.indicateur("Écart entre pays à 3 ans",
                  fmt.nombre((a_3_ans.max() - a_3_ans.min()) * 10_000, 0) if len(a_3_ans) else fmt.ABSENT,
                  note=f"De {a_3_ans.idxmin()} à {a_3_ans.idxmax()}" if len(a_3_ans) else "",
                  unite="pb"),
])

onglet_jour, onglet_variations, onglet_histoire, onglet_ecarts, onglet_facteurs, onglet_terme = \
    ui.onglets(["Courbes du jour", "Variations", "Historique", "Écarts et pentes", "Facteurs",
                "Terme et portage"], "courbes")

# ------------------------------------------------------------ courbes du jour
with onglet_jour:
    with ui.carte("multiples", "Une courbe par émetteur",
                  f"En couleur, la courbe du {fmt.date_courte(date)} ; en gris, celle d'il y a "
                  f"{comparaison.lower()}. Même échelle partout, pour comparer d'un coup d'œil."
                  if comparaison != "Début d'année" else
                  f"En couleur, la courbe du {fmt.date_courte(date)} ; en gris, la dernière de "
                  "l'année précédente. Même échelle partout."):
        panneaux = {}
        for pays in pays_choisis:
            jour = source.points(pays, date)
            if jour is None:
                continue
            traces = []
            avant = date_comparee(pays)
            if avant is not None:
                m, t = source.points(pays, avant)
                traces.append({"nom": "Courbe de comparaison", "maturites": m, "taux": t,
                               "attenue": True})
            traces.append({"nom": pays, "maturites": jour[0], "taux": jour[1]})
            panneaux[pays] = traces
        if panneaux:
            lignes = int(np.ceil(len(panneaux) / 4))
            gr.afficher(gr.petits_multiples(panneaux, hauteur=60 + 190 * lignes),
                        "courbes_multiples")
        donnees = variations[variations["Pays"].isin(pays_choisis)].assign(
            **{"Maturité": lambda d: d["Maturité"].map(fmt.duree)})
        ui.donnees(donnees, "courbes_du_jour", {
            "Taux": fmt.pourcent,
            **{c: fmt.points_base for c in COMPARAISONS if c in donnees.columns}})

    gauche, droite = st.columns([1.5, 1], gap="medium")
    with gauche, ui.carte("superposees", "Courbes superposées",
                          "Toutes les courbes choisies sur un même axe. Les points sont les "
                          "maturités publiées ; entre deux points, le taux est interpolé."):
        accent = st.selectbox("Mettre en avant", ["Aucun", *pays_choisis], key="courbes_accent")
        traces = []
        for pays in pays_choisis:
            jour = source.points(pays, date)
            if jour is not None:
                traces.append({"nom": pays, "maturites": jour[0], "taux": jour[1],
                               "marques": accent == pays})
        gr.afficher(gr.courbes(traces, accent=None if accent == "Aucun" else accent,
                               maturite_max=15), "courbes_superposees")
    with droite, ui.carte("lecture_pays", "Lecture par émetteur"):
        phrases = []
        for pays in pays_choisis:
            valeurs = source.aux_tenors(pays, date, (1.0, 3.0, 5.0, 10.0))
            ligne = variations[(variations["Pays"] == pays) & (variations["Maturité"] == 3.0)]
            phrases.append(com.lire_courbe_pays(
                pays, dict(zip((1.0, 3.0, 5.0, 10.0), valeurs)),
                pentes_jour["Pente 2-10 ans"].get(pays, np.nan),
                ligne[comparaison].iloc[0] if len(ligne) else np.nan,
                com.libelle_horizon(comparaison)))
        ui.faits(phrases)

# ------------------------------------------------------------------ variations
with onglet_variations:
    with ui.carte("variations", f"Variations sur {comparaison.lower()}",
                  "En points de base, par émetteur et par maturité. Une case grise est une "
                  "courbe inchangée, ce qui peut tenir à une absence de mise à jour."):
        tableau = (variations[variations["Pays"].isin(pays_choisis)]
                   .pivot(index="Pays", columns="Maturité", values=comparaison)
                   .reindex(pays_choisis))
        st.markdown(ui.grille_thermique(
            tableau, lambda v: fmt.nombre(v, 0, signe=True), amplitude=80.0,
            entetes=[fmt.duree(t) for t in tableau.columns], premiere_colonne="En pb")
            + ui.legende_polarite(), unsafe_allow_html=True)
        ui.lecture(com.lire_variations(variations, comparaison, pays_choisis, 3.0,
                                       variations["Date de courbe"].max()))

    gauche, droite = st.columns(2, gap="medium")
    with gauche, ui.carte("classement", "Classement des mouvements",
                          "Variation du taux de chaque émetteur à la maturité choisie."):
        tenor = st.select_slider("Maturité", list(config.TENORS), value=3.0,
                                 format_func=fmt.duree, key="courbes_tenor_classement")
        colonne = tableau[tenor].dropna().sort_values() if tenor in tableau else pd.Series(dtype=float)
        if colonne.empty:
            ui.note("Maturité non publiée pour les émetteurs choisis.")
        else:
            gr.afficher(gr.barres_horizontales(list(colonne.index), colonne.to_numpy(), "pb", 0,
                                               polarite=True), "courbes_classement")
            ui.lecture(com.lire_classement(colonne, tenor, comparaison))
    with droite, ui.carte("zone", "Mouvement moyen de la zone",
                          "Moyenne des variations des émetteurs, maturité par maturité : la "
                          "part du mouvement commune à tous."):
        moyenne = tableau.mean()
        gr.afficher(gr.barres_horizontales([fmt.duree(t) for t in moyenne.index],
                                           moyenne.to_numpy(), "pb", 0, polarite=True),
                    "courbes_zone")
        ui.lecture(com.lire_mouvement_zone(moyenne, comparaison))

# ------------------------------------------------------------------ historique
with onglet_histoire:
    c1, c2, c3 = st.columns([1.2, 1, 1.4])
    tenor_h = c1.select_slider("Maturité suivie", list(config.TENORS), value=3.0,
                               format_func=fmt.duree, key="courbes_tenor_histoire")
    periode = c2.segmented_control("Période", ["1 an", "3 ans", "Tout"], default="3 ans",
                                   key="courbes_periode") or "3 ans"
    accent_h = c3.selectbox("Mettre en avant", ["Aucun", *pays_choisis],
                            index=1 if pays_choisis else 0, key="courbes_accent_histoire")
    debut = {"1 an": pd.Timestamp(date) - pd.DateOffset(years=1),
             "3 ans": pd.Timestamp(date) - pd.DateOffset(years=3), "Tout": pd.Timestamp.min}[periode]
    series = {}
    for pays in pays_choisis:
        serie = source.serie(pays, tenor_h)
        serie = serie[(serie.index >= debut) & (serie.index <= pd.Timestamp(date))]
        if len(serie):
            series[pays] = serie * 100
    with ui.carte("histoire", f"Taux à {fmt.duree(tenor_h)}",
                  "Une valeur par publication hebdomadaire. Un palier horizontal est une courbe "
                  "restée inchangée."):
        if series:
            gr.afficher(gr.lignes_temps(series, accent=None if accent_h == "Aucun" else accent_h,
                                        hauteur=380), "courbes_histoire")
            ui.donnees(pd.DataFrame(series).reset_index().rename(columns={"index": "Date"}),
                       f"historique_taux_{fmt.tenor(tenor_h)}",
                       {p: (lambda v: fmt.nombre(v, 2)) for p in series})
        else:
            ui.note("Aucune publication à cette maturité sur la période.")

    with ui.carte("positions", "Où en est chaque taux dans sa fourchette de deux ans",
                  "Le point situe le taux du jour entre son minimum et son maximum de deux "
                  "ans ; le trait fin marque la moyenne."):
        positions = ca.tableau_positions(source, tenor_h, date)
        positions = positions[positions["Pays"].isin(pays_choisis)]
        lignes = [[ui.puce_pays(l["Pays"]), fmt.pourcent(l["Niveau"]), fmt.pourcent(l["Minimum"]),
                   ui.fourchette(l["Minimum"], l["Maximum"], l["Niveau"], l["Moyenne"]),
                   fmt.pourcent(l["Maximum"]), f"{fmt.nombre(l['Rang centile'], 0)} %",
                   fmt.nombre(l["Cote Z"], 1, signe=True)]
                  for _, l in positions.iterrows()]
        st.markdown(ui.liste_html(["Émetteur", "Taux du jour", "Minimum", "Position", "Maximum",
                                   "Rang centile", "Cote Z"], lignes, fort=1),
                    unsafe_allow_html=True)
        choisi = accent_h if accent_h != "Aucun" else (pays_choisis[0] if pays_choisis else None)
        if choisi:
            ui.lecture(com.lire_position(choisi, tenor_h, ca.position_historique(
                source.serie(choisi, tenor_h), date)))
        ui.methode("**Rang centile** : part des publications des deux dernières années où le "
                   "taux était à ce niveau ou plus bas. **Cote Z** : écart à la moyenne de la "
                   "période, en nombre d'écarts-types. Le rang centile est le plus sûr des deux : "
                   "les séries évoluent par paliers et ne suivent pas une loi normale.")

# ------------------------------------------------------------ écarts et pentes
with onglet_ecarts:
    c1, c2 = st.columns([1.2, 1.6])
    tenor_e = c1.select_slider("Maturité comparée", list(config.TENORS), value=3.0,
                               format_func=fmt.duree, key="courbes_tenor_ecarts")
    reference = c2.segmented_control("Référence", ["UEMOA", "Côte d'Ivoire"], default="UEMOA",
                                     key="courbes_reference") or "UEMOA"
    ecarts = ca.ecarts_pays(panel, tenor_e, reference)
    gauche, droite = st.columns([1.5, 1], gap="medium")
    with gauche, ui.carte("ecarts_temps", f"Écart à {fmt.duree(tenor_e)} dans le temps",
                          "En points de base, par rapport à la moyenne des émetteurs publiés "
                          "(UEMOA) ou à la courbe ivoirienne, la plus profonde."):
        recents = ecarts[ecarts.index >= pd.Timestamp(date) - pd.DateOffset(years=3)]
        series = {p: recents[p].dropna() for p in pays_choisis
                  if p in recents and p != reference}
        gr.afficher(gr.lignes_temps(series, unite="pb", decimales=0, hauteur=360, zero=True),
                    "courbes_ecarts")
    with droite, ui.carte("ecarts_jour", f"Écart au {fmt.date_courte(date)}",
                          "Rouge : l'émetteur paie plus que la référence ; bleu : moins."):
        if len(ecarts):
            jour = ecarts.iloc[-1].dropna()
            jour = jour[[p for p in pays_choisis if p in jour.index and p != reference]]
            jour = jour.sort_values(ascending=False)
            gr.afficher(gr.barres_horizontales(list(jour.index), jour.to_numpy(), "pb", 0,
                                               polarite=True), "courbes_ecarts_jour")
            ui.lecture(com.lire_ecarts(jour, tenor_e, reference))

    with ui.carte("pentes", "Forme des courbes",
                  "Pentes entre deux maturités et courbure, en points de base. Une pente "
                  "négative est une courbe inversée : le court paie plus que le long."):
        table = pentes_jour.reindex([p for p in pays_choisis if p in pentes_jour.index])
        lignes = []
        for pays, l in table.iterrows():
            qualite = com.qualifier_pente(l["Pente 2-10 ans"])
            classe = {"inversée": "attention", "plate": "info"}.get(qualite, "bon")
            lignes.append([ui.puce_pays(pays), fmt.points_base(l["Pente 3 mois-2 ans"]),
                           fmt.points_base(l["Pente 2-5 ans"]), fmt.points_base(l["Pente 2-10 ans"]),
                           fmt.points_base(l["Courbure 2-5-10"]),
                           ui.etat(qualite.capitalize(), classe) if qualite != "non mesurable"
                           else escape("10 ans non publié")])
        st.markdown(ui.liste_html(["Émetteur", "3 mois à 2 ans", "2 à 5 ans", "2 à 10 ans",
                                   "Courbure 2-5-10", "Forme entre 2 et 10 ans"], lignes),
                    unsafe_allow_html=True)
        historique = pentes.pivot(index="Date", columns="Pays", values="Pente 2-5 ans")
        historique = historique[historique.index >= pd.Timestamp(date) - pd.DateOffset(years=3)]
        gr.afficher(gr.lignes_temps({p: historique[p].dropna() for p in pays_choisis
                                     if p in historique}, unite="pb", decimales=0, hauteur=320,
                                    zero=True, titre_y="Pente 2-5 ans"), "courbes_pentes")
        sans_10_ans = [p for p in table.index if pd.isna(table.loc[p, "Pente 2-10 ans"])]
        ui.note("La pente 2-5 ans est tracée parce qu'elle est publiée par tous les émetteurs"
                + (f" ; le 10 ans manque pour {fmt.liste([com.article(p) for p in sans_10_ans])}."
                   if sans_10_ans else "."))

# -------------------------------------------------------------------- facteurs
with onglet_facteurs:
    pays_acp = st.selectbox("Émetteur analysé", pays_choisis, key="courbes_pays_acp")
    tenors_acp = (0.25, 0.5, 1.0, 2.0, 3.0, 5.0, 7.0)
    bloc = source.panel(tenors=tenors_acp, pays=[pays_acp])
    bloc = bloc[bloc.index <= pd.Timestamp(date)] if not bloc.empty else bloc
    resultat = ca.acp(ca.variations_periodiques(bloc[pays_acp])) if not bloc.empty else {}
    gauche, droite = st.columns([1.5, 1], gap="medium")
    with gauche, ui.carte("acp", "Les trois mouvements types de la courbe",
                          "Chaque ligne montre comment un facteur déplace les taux selon la "
                          "maturité : tous ensemble (niveau), court contre long (pente), milieu "
                          "contre extrémités (courbure)."):
        if resultat:
            charges = resultat["Charges"]
            figure = go.Figure()
            for nom, couleur in zip(charges.columns, theme.teintes()[:3]):
                figure.add_trace(go.Scatter(
                    x=[fmt.duree(t) for t in charges.index], y=charges[nom], name=nom,
                    mode="lines+markers", line=dict(color=couleur, width=2.2),
                    marker=dict(size=8, color=couleur,
                                line=dict(width=2, color=theme.jetons()["surface"])),
                    hovertemplate="%{y:.2f}<extra>" + nom + "</extra>"))
            figure.update_layout(**gr.disposition(340), hovermode="x unified")
            figure.update_yaxes(zeroline=True, title_text="Poids du facteur")
            figure.update_xaxes(type="category")
            gr.afficher(figure, "courbes_acp")
        else:
            ui.note("Historique insuffisant pour cet émetteur.")
    with droite, ui.carte("acp_parts", "Part des mouvements expliquée"):
        if resultat:
            parts = resultat["Variance expliquée"]
            gr.afficher(gr.barres_horizontales(list(parts.index), parts.to_numpy() * 100, "%", 0),
                        "courbes_acp_parts")
            ui.lecture(com.lire_acp(resultat, pays_acp))
        ui.methode("Analyse en composantes principales des variations entre deux publications "
                   "consécutives (hors trous de calendrier de plus de dix jours), sur les "
                   "maturités de 3 mois à 7 ans. Les facteurs sont classés par part de variance "
                   "expliquée ; leur nom décrit la forme habituelle, à vérifier sur le graphique.")

# -------------------------------------------------------------- terme et portage
with onglet_terme:
    c1, c2 = st.columns(2)
    pays_terme = c1.selectbox("Émetteur", pays_choisis, key="courbes_pays_terme")
    horizon = c2.segmented_control("Horizon", [0.25, 0.5, 1.0, 2.0], default=1.0,
                                   format_func=fmt.duree, key="courbes_horizon") or 1.0
    points = source.points(pays_terme, date)
    if points is None:
        ui.note("Aucune courbe publiée pour cet émetteur à cette date.")
    else:
        maturites, taux = points
        terme = ca.courbe_a_terme(maturites, taux, horizon).dropna(subset=["Taux à terme"])
        portage = ca.portage_roulement(maturites, taux, horizon)
        gauche, droite = st.columns(2, gap="medium")
        with gauche, ui.carte("terme", f"Courbe implicite dans {fmt.duree(horizon)}",
                              "La courbe à terme est celle que la courbe d'aujourd'hui « prévoit » "
                              "à l'horizon : si elle se réalise, toutes les maturités rapportent "
                              "autant."):
            gr.afficher(gr.courbes([
                {"nom": "Au comptant", "maturites": terme["Maturité"],
                 "taux": terme["Taux au comptant"], "couleur": theme.couleur_pays(pays_terme),
                 "marques": True},
                {"nom": f"À terme dans {fmt.duree(horizon)}", "maturites": terme["Maturité"],
                 "taux": terme["Taux à terme"], "couleur": theme.jetons()["encre2"],
                 "pointille": True, "marques": True}], hauteur=340), "courbes_terme")
            ui.donnees(terme.assign(**{"Maturité": terme["Maturité"].map(fmt.duree)}),
                       f"courbe_a_terme_{pays_terme}",
                       {"Taux au comptant": fmt.pourcent, "Taux à terme": fmt.pourcent,
                        "Écart (pb)": fmt.points_base})
        with droite, ui.carte("portage", "Portage et roulement à courbe inchangée",
                              f"Rendement annualisé d'un titre de chaque maturité tenu "
                              f"{fmt.duree(horizon)}, si la courbe ne bouge pas."):
            if portage.empty:
                ui.note("Courbe trop courte pour cet horizon.")
            else:
                lignes = [[fmt.duree(l["Maturité"]), fmt.pourcent(l["Taux d'achat"]),
                           fmt.pourcent(l["Portage"]), fmt.pourcent(l["Roulement"], 2, signe=True),
                           fmt.pourcent(l["Rendement annualisé"]),
                           fmt.nombre(l["Coussin (pb)"], 0) + " pb"]
                          for _, l in portage.iterrows()]
                st.markdown(ui.liste_html(["Maturité", "Taux d'achat", "Portage", "Roulement",
                                           "Rendement annualisé", "Coussin"], lignes, fort=4),
                            unsafe_allow_html=True)
                ui.lecture(com.lire_portage(portage, horizon))
            ui.methode("**Portage** : ce que rapporte le taux d'achat sur la période. "
                       "**Roulement** : gain de prix d'un titre qui vieillit et se valorise au "
                       "taux d'une maturité plus courte. **Coussin** : hausse du taux, à "
                       "l'horizon, qui annulerait le gain. La courbe inchangée est une hypothèse "
                       "de travail, pas une prévision ; le calcul porte sur un titre zéro-coupon.")

ui.pied()
