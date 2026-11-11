# -*- coding: utf-8 -*-
"""Politique monétaire : historique des taux directeurs de la BCEAO et impact des décisions
du Comité de Politique Monétaire sur les titres publics."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from traitements import bulletin_bceao

from plateforme import config
from plateforme.moteur import formats as fmt, politique_monetaire as pmo, risque
from plateforme.ui import composants as ui, etat, graphiques as gr, theme

ctx = etat.contexte()
source = etat.courbes()

ui.entete("Marchés", "Politique monétaire",
          "Les décisions du Comité de Politique Monétaire de la BCEAO depuis sa première "
          "réunion, le taux directeur face aux courbes souveraines, et ce que ses décisions "
          "ont fait aux rendements des titres publics.",
          ui.pastilles_fraicheur(ctx["fraicheur"], ["Courbes de taux", "Marché primaire"],
                                 {"Marché primaire": ctx["primaire"]["derniere_date"]}))

decisions = pmo.decisions()
if decisions.empty:
    st.info("Aucune décision archivée : lancer `python scripts/scrape_politique_monetaire.py`.")
    st.stop()


@st.cache_data(show_spinner="Variations des courbes autour des réunions du Comité…")
def _etude() -> pd.DataFrame:
    return pmo.etude_evenements(etat.courbes())


@st.cache_data(show_spinner=False)
def _niveaux() -> pd.DataFrame:
    return pmo.niveaux(etat.courbes())


@st.cache_data(show_spinner=False)
def _adjudications() -> pd.DataFrame:
    return pmo.adjudications_et_directeur()


situation = pmo.situation(decisions)
politique = ctx.get("politique") or {}
mois_inflation = politique.get("Mois de l'inflation")
inflation = bulletin_bceao.inflation_uemoa()
refinancement = bulletin_bceao.taux_refinancement()
niveaux = _niveaux()
primes = pmo.primes_sur_directeur(niveaux)
etude = _etude()
transmission = pmo.transmission(etude)
prime_1an = primes["Zone 1 an"].dropna() if "Zone 1 an" in primes else pd.Series(dtype=float)
cycle = situation.get("Cycle") or {}
changement = situation["Dernier changement"]

ui.kpis([
    ui.indicateur("Taux directeur", fmt.pourcent(situation["Taux directeur"]),
                  note="Taux auquel la BCEAO prête aux banques"),
    ui.indicateur("Guichet de prêt marginal", fmt.pourcent(situation["Guichet de prêt marginal"]),
                  note="Plafond du corridor"),
    ui.indicateur("Taux directeur réel", fmt.pourcent(politique.get("Taux réel"), 1, signe=True)
                  if politique.get("Taux réel") is not None else fmt.ABSENT,
                  note=(f"Inflation de l'Union : {fmt.pourcent(politique['Inflation'], 1)} en "
                        f"{fmt.mois_annee(mois_inflation)}"
                        if politique.get("Inflation") is not None else "Bulletin non lu")),
    ui.indicateur("Dernier changement",
                  fmt.points_base(changement["Variation (pb)"]) if changement is not None
                  else fmt.ABSENT,
                  note=("Effectif le " + fmt.date_courte(changement["Date d'effet"])
                        if changement is not None else "")),
    ui.indicateur("Cycle en cours", fmt.points_base(cycle.get("Cumul (pb)"))
                  if cycle else fmt.ABSENT,
                  note=(f"{fmt.pluriel(cycle['Décisions'], 'décision')} de "
                        f"{cycle['Sens'].lower()}" if cycle else "")),
    ui.indicateur("Zone à 1 an sur le directeur",
                  fmt.points_base(prime_1an.iloc[-1]) if len(prime_1an) else fmt.ABSENT,
                  note=f"Au {fmt.date_courte(prime_1an.index[-1])}" if len(prime_1an) else "",
                  serie=prime_1an.tail(104) if len(prime_1an) else None),
])
ui.lecture(pmo.lire_situation(situation))

onglets = ui.onglets(["Historique des taux", "Taux directeur et courbes",
                      "Réaction des courbes", "Impact sur un portefeuille"], "politique")

# ------------------------------------------------------------------ historique
with onglets[0]:
    with ui.carte("historique", "Taux directeurs de la BCEAO depuis 2010",
                  f"{fmt.pluriel(situation['Réunions'], 'réunion')} du Comité depuis le "
                  f"{fmt.date_courte(situation['Première réunion'])}, dont "
                  f"{fmt.pluriel(situation['Changements'], 'changement')} de taux."):
        j = theme.jetons()
        directeur = pmo.pm.serie_taux_directeur(decisions)
        guichet = pmo.pm.serie_taux_directeur(decisions, colonne="Guichet de prêt marginal")
        figure = gr.lignes_temps({"Taux directeur": directeur * 100,
                                  "Guichet de prêt marginal": guichet * 100}, unite="%",
                                 accent="Taux directeur", hauteur=340,
                                 couleurs={"Taux directeur": j["primaire"]})
        figure.update_traces(line_shape="hv")
        gr.afficher(figure, "politique_historique")
        ui.note("Un taux s'applique à partir de sa date d'effet, en général le lendemain ou "
                "quelques jours après la réunion. Le guichet de prêt marginal borne le "
                "corridor par le haut.")
    with ui.carte("decisions", "Les réunions du Comité",
                  "Une ligne par réunion, la plus récente en tête. Taux lus dans le texte du "
                  "communiqué de presse publié par la BCEAO."):
        table = decisions.sort_values("Date de réunion", ascending=False)[
            ["Date de réunion", "Décision", "Taux directeur", "Guichet de prêt marginal",
             "Réserves obligatoires", "Variation (pb)", "Date d'effet",
             "Source de la date d'effet", "Lien"]]
        ui.tableau(table, {"Taux directeur": fmt.pourcent,
                           "Guichet de prêt marginal": fmt.pourcent,
                           "Réserves obligatoires": lambda v: fmt.pourcent(v, 1),
                           "Variation (pb)": fmt.points_base}, hauteur=420,
                   colonnes={"Lien": st.column_config.LinkColumn("Communiqué",
                                                                 display_text="Lire")})
        ui.donnees(table, "decisions_politique_monetaire",
                   {"Taux directeur": fmt.pourcent, "Guichet de prêt marginal": fmt.pourcent})

# ------------------------------------------------------------- niveaux
with onglets[1]:
    if niveaux.empty:
        st.info("Courbes indisponibles.")
    else:
        gauche, droite = st.columns([1.4, 1], gap="medium")
        with gauche, ui.carte("niveaux", "Taux directeur et courbes souveraines",
                              "Taux moyen des huit émetteurs à trois maturités, face au taux "
                              "directeur. Pourcentages."):
            j = theme.jetons()
            series = {"Taux directeur": niveaux["Taux directeur"] * 100}
            for colonne in ("Zone 3 mois", "Zone 1 an", "Zone 5 ans", "Zone 10 ans"):
                if colonne in niveaux:
                    series[colonne] = niveaux[colonne] * 100
            figure = gr.lignes_temps(series, unite="%", hauteur=360,
                                     couleurs={"Taux directeur": j["encre"]})
            gr.afficher(figure, "politique_niveaux")
        with droite, ui.carte("primes", "Écart au taux directeur",
                              "Taux moyen de la zone moins taux directeur, en points de base."):
            gr.afficher(gr.lignes_temps({c.replace("Zone ", "À "): primes[c] for c in primes
                                         if c in ("Zone 3 mois", "Zone 1 an", "Zone 5 ans")},
                                        unite="pb", decimales=0, hauteur=360, zero=True),
                        "politique_primes")
        ui.lecture(pmo.lire_primes(primes))
        if not inflation.empty:
            gauche, droite = st.columns(2, gap="medium")
            union = inflation[(inflation["Pays"] == "UEMOA") & (inflation["Période"] == "Mois")]
            union = union.set_index("Date")["Inflation"].sort_index()
            directeur_mensuel = pmo.pm.serie_taux_directeur(decisions).resample("MS").mean()
            with gauche, ui.carte("inflation", "Inflation et taux directeur réel",
                                  "Inflation de l'Union sur un an et taux directeur moins "
                                  "inflation, chaque mois. Pourcentages. Source : bulletin "
                                  "mensuel des statistiques de la BCEAO."):
                reel = (directeur_mensuel.reindex(union.index) - union).dropna()
                j = theme.jetons()
                gr.afficher(gr.lignes_temps(
                    {"Inflation de l'Union": union * 100,
                     "Taux directeur": directeur_mensuel.reindex(union.index) * 100,
                     "Taux directeur réel": reel * 100}, unite="%", decimales=1, hauteur=320,
                    zero=True, couleurs={"Inflation de l'Union": j["serieux"],
                                         "Taux directeur": j["encre"],
                                         "Taux directeur réel": j["primaire"]}),
                    "politique_inflation")
            with droite, ui.carte("inflation_pays", "Inflation par pays",
                                  "Glissement annuel du dernier mois publié."):
                dernier = union.index.max()
                par_pays = inflation[(inflation["Période"] == "Mois")
                                     & (inflation["Date"] == dernier)
                                     & (inflation["Pays"] != "UEMOA")]
                par_pays = par_pays.set_index("Pays")["Inflation"].sort_values()
                gr.afficher(gr.barres_horizontales(
                    list(par_pays.index), par_pays.to_numpy() * 100, "%", 1, polarite=True),
                    "politique_inflation_pays")
                ui.note(f"Mois : {fmt.mois_annee(dernier)}. Union : "
                        f"{fmt.pourcent(union.iloc[-1], 1)}.")
        if not refinancement.empty:
            with ui.carte("refinancement", "Taux de refinancement de la BCEAO",
                          "Taux moyen pondéré des adjudications hebdomadaires de liquidité, "
                          "face au corridor des taux directeurs. Pourcentages."):
                serie = refinancement.set_index("Date")["Adjudication hebdomadaire"].sort_index()
                bornes = pmo.pm.serie_taux_directeur(decisions)
                guichet = pmo.pm.serie_taux_directeur(decisions,
                                                      colonne="Guichet de prêt marginal")
                gr.afficher(gr.lignes_temps(
                    {"Taux moyen pondéré des adjudications": serie * 100,
                     "Taux directeur": bornes.reindex(serie.index) * 100,
                     "Guichet de prêt marginal": guichet.reindex(serie.index) * 100},
                    unite="%", hauteur=300,
                    couleurs={"Taux moyen pondéré des adjudications": theme.jetons()["primaire"],
                              "Taux directeur": theme.jetons()["encre"],
                              "Guichet de prêt marginal": theme.jetons()["serieux"]}),
                    "politique_refinancement")
                ui.note("Au-dessus du taux directeur, le taux moyen pondéré signale une "
                        "liquidité bancaire tendue : les banques paient plus cher que le "
                        "taux minimum pour obtenir les ressources de la BCEAO.")
        mensuel = _adjudications()
        if not mensuel.empty:
            with ui.carte("adjudications", "Rendements servis en adjudication",
                          "Rendement actuariel moyen pondéré par les montants retenus, chaque "
                          "mois, face au taux directeur moyen du mois. Pourcentages."):
                gr.afficher(gr.lignes_temps(
                    {c: mensuel[c] * 100 for c in mensuel.columns}, unite="%", hauteur=320,
                    couleurs={"Taux directeur": theme.jetons()["encre"]}),
                    "politique_adjudications")
                ui.note("Les bons (un an au plus) suivent le taux directeur de plus près que "
                        "les obligations, dont le rendement intègre aussi la durée et le "
                        "risque propre à chaque Trésor.")

# ------------------------------------------------------------- réaction
with onglets[2]:
    if etude.empty:
        st.info("Pas de réunion couverte par l'historique des courbes.")
    else:
        horizon = st.segmented_control("Horizon après la réunion", list(pmo.HORIZONS),
                                       default="4 semaines", key="politique_horizon") \
            or "4 semaines"
        moyenne = pmo.reponse_moyenne(etude, horizon)
        tenors = [c for c in moyenne.columns if isinstance(c, float)]
        gauche, droite = st.columns([1.5, 1], gap="medium")
        with gauche, ui.carte("reponse", "Variation moyenne des courbes après une réunion",
                              f"Points de base, de la dernière courbe avant la réunion à la "
                              f"première publiée {horizon} après. Moyenne des huit émetteurs."):
            st.markdown(ui.grille_thermique(
                moyenne[tenors], lambda v: fmt.points_base(v), entetes=[fmt.duree(t)
                                                                        for t in tenors],
                sous_texte=None, premiere_colonne="Décision"), unsafe_allow_html=True)
            st.markdown(ui.legende_polarite(), unsafe_allow_html=True)
            ui.note("Réunions couvertes : " + ", ".join(
                f"{d.lower()} {int(n)}" for d, n in moyenne["Réunions"].items()) + ".")
        with droite, ui.carte("transmission", "Transmission par maturité",
                              "Variation des courbes pour 100 pb de variation du taux "
                              "directeur, nette du mouvement des réunions de maintien."):
            bloc = transmission[transmission["Horizon"] == horizon]
            gr.afficher(gr.barres_horizontales(
                [fmt.duree(t) for t in bloc["Maturité"]], bloc["Transmission"].to_numpy() * 100,
                "pb", 0, polarite=True,
                texte=[f"{fmt.points_base(b * 100)} (± {fmt.nombre(e * 100, 0)})"
                       if pd.notna(b) else fmt.ABSENT
                       for b, e in zip(bloc["Transmission"], bloc["Écart-type"])]),
                "politique_transmission")
        ui.lecture(pmo.lire_transmission(transmission, horizon))
        with ui.carte("evenements", "Chaque décision de taux",
                      "Variation des courbes (pb) autour des réunions qui ont modifié le taux "
                      "directeur, à l'horizon choisi."):
            actifs = etude[(etude["Horizon"] == horizon)
                           & etude["Décision"].isin([pmo.HAUSSE, pmo.BAISSE])]
            affiche = actifs[["Date de réunion", "Décision", "Variation du taux directeur (pb)",
                              "Courbe avant", "Courbe après", *tenors]].rename(
                columns={t: fmt.duree(t) for t in tenors})
            ui.tableau(affiche.sort_values("Date de réunion", ascending=False),
                       {"Variation du taux directeur (pb)": fmt.points_base,
                        **{fmt.duree(t): fmt.points_base for t in tenors}})
            ui.donnees(etude.rename(columns={t: fmt.duree(t) for t in tenors}),
                       "etude_evenements_politique_monetaire")
        ui.methode(
            "**Étude d'événements.** Pour chaque réunion, la référence est la dernière courbe "
            "publiée avant la réunion (au plus trois semaines avant), la comparaison la "
            "première courbe publiée au moins une, quatre ou treize semaines après. La "
            "variation est la moyenne des variations des huit émetteurs. **Transmission** : "
            "pente sans constante de ces variations, diminuées du mouvement moyen des réunions "
            "de maintien au même horizon, sur la variation du taux directeur. **Limites** : "
            "les courbes ne sont publiées que depuis 2019, ce qui ne laisse qu'une dizaine "
            "de décisions de taux ; d'autres causes (besoins de financement des Trésors, "
            "liquidité bancaire, risque souverain) font bouger les courbes dans les mêmes "
            "semaines. La transmission est un ordre de grandeur, pas une loi.")

# ------------------------------------------------------------- impact
with onglets[3]:
    if transmission.empty:
        st.info("Transmission non estimable : pas assez de décisions couvertes par les courbes.")
    else:
        c1, c2, c3 = st.columns([1.2, 1, 1])
        variation = c1.select_slider("Décision supposée du Comité (pb)",
                                     options=[-100, -75, -50, -25, 25, 50, 75, 100], value=25,
                                     key="politique_variation",
                                     format_func=lambda v: fmt.points_base(v))
        horizon_impact = c2.segmented_control("Horizon", list(pmo.HORIZONS),
                                              default="4 semaines",
                                              key="politique_horizon_impact") or "4 semaines"
        perimetre = c3.segmented_control("Périmètre", ["Portefeuille actif", "Univers de marché"],
                                         default="Portefeuille actif",
                                         key="politique_perimetre") or "Portefeuille actif"
        scenario = pmo.scenario_decision(variation, transmission, horizon_impact)
        valorise = etat.valorise()
        sur_portefeuille = perimetre == "Portefeuille actif" and not valorise.empty
        livre = etat.livre(valorise) if sur_portefeuille else etat.livre_univers()
        montant = fmt.montant if sur_portefeuille else (lambda v, signe=False:
                                                        fmt.milliards(v, 1, signe=signe))
        comparaison = risque.parallele(variation)
        tableau_ = risque.tableau_scenarios(livre, [scenario, comparaison])
        estime, translation = tableau_.iloc[0], tableau_.iloc[1]
        ui.kpis([
            ui.indicateur("Effet estimé sur la valeur",
                          fmt.pourcent(estime["Variation"], 2, signe=True),
                          note=montant(estime["Résultat"], signe=True)),
            ui.indicateur("Si toute la courbe suivait",
                          fmt.pourcent(translation["Variation"], 2, signe=True),
                          note=f"Translation de {fmt.points_base(variation)}"),
            ui.indicateur("Part transmise", fmt.pourcent(
                estime["Résultat"] / translation["Résultat"], 0)
                if translation["Résultat"] else fmt.ABSENT,
                note="Effet estimé rapporté à la translation"),
            ui.indicateur("Valeur exposée", montant(livre.valeur),
                          note=perimetre if sur_portefeuille else "Univers de marché"),
        ])
        gauche, droite = st.columns(2, gap="medium")
        with gauche, ui.carte("chocs", "Déformation de courbe appliquée",
                              "Choc par maturité, en points de base : la décision multipliée "
                              "par la transmission estimée."):
            chocs = pmo.chocs_scenario(scenario)
            gr.afficher(gr.barres_horizontales([fmt.duree(t) for t in chocs.index],
                                               chocs.to_numpy(), "pb", 0, polarite=True),
                        "politique_chocs")
        with droite, ui.carte("par_emetteur", "Effet par émetteur",
                              "Revalorisation complète de chaque ligne sous la courbe déformée."):
            par_pays = pd.Series({p: estime[p] for p in config.PAYS if p in estime.index
                                  and pd.notna(estime[p])}).sort_values()
            gr.afficher(gr.barres_horizontales(
                list(par_pays.index), par_pays.to_numpy() / (1e6 if sur_portefeuille else 1.0),
                "M FCFA" if sur_portefeuille else "Mds FCFA", 1,
                couleurs=[theme.couleur_pays(p) for p in par_pays.index],
                texte=[montant(v, True) for v in par_pays]), "politique_par_emetteur")
        if perimetre == "Portefeuille actif" and valorise.empty:
            ui.note("Aucun portefeuille chargé : l'effet est mesuré sur l'univers de marché.")
        ui.lecture(
            f"Une {('hausse' if variation > 0 else 'baisse')} de {fmt.nombre(abs(variation), 0)} "
            f"pb du taux directeur, transmise aux courbes comme les décisions passées l'ont été "
            f"à {horizon_impact}, ferait varier la valeur du périmètre de "
            f"{fmt.pourcent(estime['Variation'], 2, signe=True)}, soit "
            f"{montant(estime['Résultat'], True)} ; une translation complète de la courbe "
            f"donnerait {fmt.pourcent(translation['Variation'], 2, signe=True)}.")
        ui.methode("Le périmètre est revalorisé ligne à ligne sous la courbe déformée, comme "
                   "les tests de résistance de la page Risque. Les écarts des titres à leur "
                   "courbe sont tenus constants. La transmission est estimée sur peu de "
                   "décisions : lire le résultat comme un ordre de grandeur, à comparer à la "
                   "translation complète, qui en est la borne prudente.")

ui.pied()
