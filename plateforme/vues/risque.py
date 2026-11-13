# -*- coding: utf-8 -*-
"""Risque : sensibilités par maturité, valeur en risque historique, tests de résistance,
liquidité et écart au marché."""
from __future__ import annotations

import numpy as np
import pandas as pd
import streamlit as st

from plateforme import config
from plateforme.moteur import commentaires as com, formats as fmt, portefeuille as pf, risque
from plateforme.ui import composants as ui, etat, graphiques as gr, theme

HORIZONS = {"Une semaine": 7, "Un mois": 28, "Trois mois": 91}

ctx = etat.contexte()
source = etat.courbes()
univers = etat.univers()

ui.entete("Portefeuille et risque", "Risque",
          "Ce que le portefeuille peut perdre si les courbes bougent : sensibilité par maturité, "
          "pertes rejouées sur l'histoire des courbes depuis 2019, scénarios, liquidité.",
          ui.pastilles_fraicheur(ctx["fraicheur"], ["Courbes de taux", "Marché secondaire"]))

perimetre = st.segmented_control("Périmètre analysé", ["Portefeuille actif", "Univers de marché"],
                                 default="Portefeuille actif", key="risque_perimetre") \
    or "Portefeuille actif"
sur_portefeuille = perimetre == "Portefeuille actif"
valorise = etat.valorise()
if sur_portefeuille and valorise.empty:
    st.info("Aucun portefeuille chargé : l'analyse porte sur l'univers de marché.")
    sur_portefeuille = False

if sur_portefeuille:
    livre = etat.livre(valorise)
    table = valorise
    colonne_valeur = "Valeur (FCFA)"

    def montant(x, signe: bool = False) -> str:
        return fmt.montant(x, signe)
else:
    livre = etat.livre_univers()
    table = univers.assign(Poids=univers["Valeur (Mds FCFA)"] / univers["Valeur (Mds FCFA)"].sum())
    colonne_valeur = "Valeur (Mds FCFA)"

    def montant(x, signe: bool = False) -> str:
        return fmt.milliards(x, 1, signe=signe)

livre_reference = etat.livre_univers()


def simuler(horizon_jours: int) -> pd.DataFrame:
    if sur_portefeuille:
        return etat.simulation(horizon_jours, valorise)
    resultat = etat.simulation_univers(horizon_jours)
    resultat.attrs["horizon_jours"] = horizon_jours
    return resultat


mesures = pf.sensibilites_cles(livre)
mesures_reference = pf.sensibilites_cles(livre_reference)
duration = float(mesures.to_numpy().sum() / (livre.valeur * 1e-4))
duration_reference = float(mesures_reference.to_numpy().sum() / (livre_reference.valeur * 1e-4))
dv01 = float(mesures.to_numpy().sum())
simulation_mois = simuler(28)
var_mois = risque.valeur_en_risque(simulation_mois, livre.valeur)
suivi = (risque.ecart_de_suivi(simulation_mois, livre.valeur, etat.simulation_univers(28),
                               livre_reference.valeur) if sur_portefeuille else {})
if sur_portefeuille and etat.est_demonstration():
    ui.lecture("Analyse menée sur le portefeuille fictif de démonstration.", "Démonstration")

ui.kpis([
    ui.indicateur("Valeur exposée", montant(livre.valeur),
                  note=f"{fmt.pluriel(len(livre.table), 'ligne')}"),
    ui.indicateur("Duration", fmt.nombre(duration),
                  note=f"Univers de marché : {fmt.nombre(duration_reference)}"),
    ui.indicateur("Perte pour +1 pb", montant(dv01), note=f"Pour +100 pb : {montant(dv01 * 100)}"),
    ui.indicateur("Valeur en risque 99 %, un mois",
                  fmt.pourcent(var_mois.get("VaR 99 % (part)"), 2),
                  note=montant(var_mois.get("VaR 99 %", np.nan))),
    ui.indicateur("Perte moyenne au-delà",
                  fmt.pourcent(var_mois.get("Perte moyenne au-delà 99 % (part)"), 2),
                  note="Quand le seuil de 99 % est franchi"),
    ui.indicateur("Écart de suivi annualisé",
                  fmt.pourcent(suivi.get("Écart de suivi annualisé"), 2) if suivi else fmt.ABSENT,
                  note="Face à l'univers de marché" if suivi else "Sans objet pour l'univers"),
])

noms_onglets = ["Sensibilités", "Valeur en risque", "Tests de résistance"]
if sur_portefeuille:
    noms_onglets += ["Liquidité et concentration", "Écart au marché"]
onglets = ui.onglets(noms_onglets, "risque")

# ----------------------------------------------------------------- sensibilités
with onglets[0]:
    par_tenor = mesures.sum(axis=0) / (livre.valeur * 1e-4)
    par_tenor_reference = mesures_reference.sum(axis=0) / (livre_reference.valeur * 1e-4)
    gauche, droite = st.columns([1.15, 1], gap="medium")
    with gauche, ui.carte("cles", "Duration par maturité de la courbe",
                          "Part de la duration portée par chaque taux clé : la perte, en pour "
                          "cent de la valeur, si ce seul taux monte de 100 pb chez tous les "
                          "émetteurs."):
        libelles = [fmt.duree(t) for t in par_tenor.index]
        if sur_portefeuille:
            gr.afficher(gr.barres_comparees(
                libelles, {"Portefeuille": par_tenor.tolist(),
                           "Univers": par_tenor_reference.tolist()}, decimales=2), "risque_cles")
        else:
            gr.afficher(gr.barres_horizontales(libelles, par_tenor.to_numpy(), "%", 2),
                        "risque_cles")
        principal = par_tenor.idxmax()
        ui.lecture(f"Le risque est concentré sur le taux à {fmt.duree(principal)} "
                   f"({fmt.pourcent(par_tenor.max() / duration, 0)} de la duration). Une hausse "
                   f"de 100 pb de toutes les courbes coûterait environ "
                   f"{fmt.pourcent(duration / 100, 2)} de la valeur, soit {montant(dv01 * 100)}.")
    with droite, ui.carte("par_emetteur", "Sensibilité par émetteur",
                          "Perte pour une hausse d'un point de base de la courbe de chaque "
                          "émetteur, toutes maturités ensemble."):
        par_pays = mesures.sum(axis=1).sort_values(ascending=False)
        gr.afficher(gr.barres_horizontales(
            list(par_pays.index), par_pays.to_numpy(), "", 0,
            couleurs=[theme.couleur_pays(p) for p in par_pays.index],
            texte=[f"{montant(v)} · {fmt.pourcent(v / dv01, 0)}" for v in par_pays]),
            "risque_par_emetteur")
        ui.note("Ici la couleur désigne l'émetteur, comme sur toutes les pages.")
    with ui.carte("matrice", "Carte des sensibilités : émetteur et maturité",
                  "Perte par point de base, en " + ("millions de FCFA" if sur_portefeuille
                                                    else "milliards de FCFA")
                  + ". Plus la case est foncée, plus l'exposition est forte."):
        echelle = 1e6 if sur_portefeuille else 1.0
        grille = (mesures / echelle).loc[:, (mesures.abs().sum(axis=0) > 0)]
        grille = grille.where(grille.abs() > 1e-9)
        st.markdown(ui.grille_thermique(
            grille, lambda v: fmt.nombre(v, 2), polarite=False,
            entetes=[fmt.duree(t) for t in grille.columns],
            premiere_colonne="Par point de base"), unsafe_allow_html=True)
        ui.methode("Chaque titre est revalorisé analytiquement pour une hausse d'un point de "
                   "base d'un seul taux clé de la courbe de son émetteur ; un flux situé entre "
                   "deux taux clés se répartit entre eux au prorata. La somme d'une ligne est la "
                   "sensibilité à l'émetteur, la somme du tableau celle du périmètre entier.")

# ------------------------------------------------------------ valeur en risque
with onglets[1]:
    c1, c2 = st.columns([1.3, 1])
    horizon_nom = c1.segmented_control("Horizon", list(HORIZONS), default="Un mois",
                                       key="risque_horizon") or "Un mois"
    niveau = c2.segmented_control("Niveau de confiance", ["95 %", "99 %"], default="99 %",
                                  key="risque_niveau") or "99 %"
    horizon_jours = HORIZONS[horizon_nom]
    simulation = simuler(horizon_jours)
    resultat = risque.valeur_en_risque(simulation, livre.valeur)
    if not resultat:
        st.info("Historique de courbes insuffisant pour cet horizon.")
    else:
        echelle = 1e6 if sur_portefeuille else 1.0
        unite = "M FCFA" if sur_portefeuille else "Mds FCFA"
        gauche, droite = st.columns([1.35, 1], gap="medium")
        with gauche, ui.carte("distribution", "Résultats rejoués sur l'histoire des courbes",
                              f"Chaque fenêtre de {horizon_nom.lower()} observée depuis 2019 est "
                              "appliquée au périmètre d'aujourd'hui. À gauche, les pertes."):
            gr.afficher(gr.histogramme(
                simulation["Total"] / echelle,
                {f"Valeur en risque {niveau}": -resultat[f"VaR {niveau}"] / echelle},
                unite=unite), "risque_distribution")
            ui.lecture(com.lire_var(resultat, horizon_jours, niveau)
                       if sur_portefeuille else
                       f"Sur {horizon_nom.lower()}, l'univers ne perd plus de "
                       f"{fmt.pourcent(resultat[f'VaR {niveau} (part)'], 2)} de sa valeur que "
                       f"dans {fmt.nombre(100 - float(niveau.split()[0]), 0)} % des "
                       f"{resultat['Observations']} fenêtres rejouées. Pire fenêtre : celle qui "
                       f"s'achève le {fmt.date_courte(resultat['Date du pire résultat'])}.")
        with droite, ui.carte("queue", "Qui porte les pertes extrêmes",
                              "Perte moyenne de chaque émetteur dans les fenêtres au-delà de la "
                              "valeur en risque. Les barres somment à la perte moyenne au-delà."):
            contributions = risque.contributions_a_la_queue(
                simulation, float(niveau.split()[0]) / 100).sort_values("Contribution",
                                                                        ascending=False)
            gr.afficher(gr.barres_horizontales(
                list(contributions["Pays"]), contributions["Contribution"].to_numpy() / echelle,
                unite, 1 if sur_portefeuille else 2,
                couleurs=[theme.couleur_pays(p) for p in contributions["Pays"]],
                texte=[f"{montant(v)} · {fmt.pourcent(p, 0)}" for v, p in zip(
                    contributions["Contribution"], contributions["Part"])]), "risque_queue")
        with ui.carte("chronique", "Quand les pertes se sont produites",
                      "Résultat de chaque fenêtre, datée par sa fin. Les périodes de tension "
                      "se lisent d'un coup d'œil."):
            j = theme.jetons()
            figure = gr.barres_temps({"Résultat": simulation["Total"] / echelle}, unite=unite,
                                     hauteur=280, largeur_jours=5)
            figure.update_traces(marker_color=[j["critique"] if v < -resultat[f"VaR {niveau}"]
                                               else j["attenue"] for v in simulation["Total"]])
            gr.afficher(figure, "risque_chronique")
            ui.note("En rouge, les fenêtres dont la perte dépasse la valeur en risque ; en gris, "
                    "les autres.")
        pires = simulation.sort_values("Total").head(10)
        with ui.carte("pires", "Les dix pires fenêtres"):
            lignes = [[fmt.date_courte(l["Début"]), fmt.date_courte(fin), montant(l["Total"], True),
                       fmt.pourcent(l["Total"] / livre.valeur, 2, signe=True),
                       fmt.points_base(risque.mouvement_zone_pb(source, l["Début"], fin))]
                      for fin, l in pires.iterrows()]
            st.markdown(ui.liste_html(["Début", "Fin", "Résultat", "En part de la valeur",
                                       "Zone à 3 ans sur la fenêtre"], lignes, gauche=2, fort=2),
                        unsafe_allow_html=True)
        ui.methode("**Simulation historique** : pour chaque date de courbe depuis 2019, on "
                   "mesure la variation de la courbe de chaque émetteur sur l'horizon, on "
                   "l'applique à sa courbe d'aujourd'hui et on revalorise toutes les lignes. "
                   "Aucune loi de probabilité n'est supposée. **Limites** : les courbes publiées "
                   "restent inchangées d'une semaine à l'autre dans 36 % à 77 % des cas selon "
                   "l'émetteur, ce qui sous-estime le risque aux horizons courts ; les écarts "
                   "des titres à leur courbe sont tenus constants ; le risque de défaut n'est "
                   "pas mesuré.")

# ---------------------------------------------------------- tests de résistance
with onglets[2]:
    premier = table.groupby("Pays")[colonne_valeur].sum().idxmax()
    scenarios = risque.bibliotheque(source, premier)
    tableau = risque.tableau_scenarios(livre, scenarios)
    gauche, droite = st.columns([1.25, 1], gap="medium")
    with gauche, ui.carte("scenarios", "Résultat par scénario",
                          "Revalorisation complète du périmètre sous chaque déformation de "
                          "courbe. Vert : gain ; rouge : perte."):
        j = theme.jetons()
        tri = tableau.sort_values("Résultat")
        gr.afficher(gr.barres_horizontales(
            list(tri["Scénario"]), tri["Variation"].to_numpy() * 100, "%", 2,
            couleurs=[j["critique"] if v < 0 else j["bon"] for v in tri["Résultat"]],
            texte=[f"{fmt.pourcent(v, 2, signe=True)} · {montant(r, True)}"
                   for v, r in zip(tri["Variation"], tri["Résultat"])]), "risque_scenarios")
        ui.lecture(com.lire_scenarios(tableau))
    with droite, ui.carte("detail_scenario", "Détail d'un scénario"):
        nom = st.selectbox("Scénario", list(tableau["Scénario"]),
                           index=int(tableau["Résultat"].idxmin()), key="risque_scenario")
        choisi = next(s for s in scenarios if s.nom == nom)
        st.caption(f"{choisi.famille}. {choisi.description}")
        ligne = tableau[tableau["Scénario"] == nom].iloc[0]
        par_pays = pd.Series({p: ligne[p] for p in config.PAYS if p in ligne.index
                              and pd.notna(ligne[p])}).sort_values()
        gr.afficher(gr.barres_horizontales(
            list(par_pays.index), par_pays.to_numpy() / (1e6 if sur_portefeuille else 1.0),
            "M FCFA" if sur_portefeuille else "Mds FCFA", 1,
            couleurs=[theme.couleur_pays(p) for p in par_pays.index],
            texte=[montant(v, True) for v in par_pays]), "risque_scenario_pays")
        if len(par_pays):
            ui.lecture(f"Sous « {nom} », le périmètre varie de "
                       f"{fmt.pourcent(ligne['Variation'], 2, signe=True)}. Effet le plus "
                       f"défavorable : {par_pays.index[0]} ({montant(par_pays.iloc[0], True)})"
                       + (f" ; {'le plus favorable' if par_pays.iloc[-1] >= 0 else 'le moins défavorable'}"
                          f" : {par_pays.index[-1]} "
                          f"({montant(par_pays.iloc[-1], True)})."
                          if len(par_pays) > 1 and par_pays.iloc[-1] > par_pays.iloc[0] else "."))
    with ui.carte("lignes_scenario", f"Lignes les plus touchées : {nom}",
                  "Choc appliqué à la vie moyenne du titre et variation de prix qui en résulte."):
        detail = risque.appliquer(livre, choisi).sort_values("Résultat").head(15)
        detail["Résultat affiché"] = detail["Résultat"].map(lambda v: montant(v, True))
        ui.tableau(detail[["ISIN", "Pays", "Classe de maturité", "Choc (pb)", "Variation",
                           "Résultat affiché"]].rename(columns={"Résultat affiché": "Résultat"}),
                   {"Choc (pb)": fmt.points_base,
                    "Variation": lambda v: fmt.pourcent(v, 2, signe=True)}, hauteur=330)

    with ui.carte("personnalise", "Composer un scénario",
                  "Translation de toutes les courbes, rotation entre le court et le long, et "
                  "choc propre à un émetteur. Tout s'additionne."):
        c1, c2, c3, c4, c5 = st.columns(5)
        translation = c1.number_input("Translation (pb)", -500, 500, 50, 25, key="sc_translation")
        court = c2.number_input("À 3 mois (pb)", -500, 500, 0, 25, key="sc_court")
        long_ = c3.number_input("À 10 ans (pb)", -500, 500, 0, 25, key="sc_long")
        pays_choc = c4.selectbox("Émetteur visé", ["Aucun", *config.PAYS], key="sc_pays")
        ecart = c5.number_input("Choc propre (pb)", -500, 1000, 0, 25, key="sc_ecart")
        compose = risque.personnalise(translation, court, long_,
                                      None if pays_choc == "Aucun" else pays_choc, ecart)
        issue = risque.tableau_scenarios(livre, [compose]).iloc[0]
        gauche, droite = st.columns([1, 2], gap="medium")
        gauche.markdown(ui.liste_html(["", ""], [
            ["Résultat", montant(issue["Résultat"], True)],
            ["En part de la valeur", fmt.pourcent(issue["Variation"], 2, signe=True)],
            ["Approximation par la duration",
             fmt.pourcent(-duration * translation / 10_000, 2, signe=True)],
        ], fort=1), unsafe_allow_html=True)
        droite.markdown(
            '<div class="note">L\'approximation par la duration ne retient que la translation : '
            "l'écart avec le résultat mesure ce que la rotation, le choc propre et la convexité "
            "ajoutent. C'est la raison de revaloriser ligne à ligne plutôt que de multiplier "
            "une duration par un choc.</div>", unsafe_allow_html=True)
        approximation = -duration * translation / 10_000
        composantes = [f"translation de {fmt.points_base(translation)}"]
        if court or long_:
            composantes.append(f"{fmt.points_base(court)} à 3 mois et "
                               f"{fmt.points_base(long_)} à 10 ans")
        if pays_choc != "Aucun" and ecart:
            composantes.append(f"{fmt.points_base(ecart)} sur {com.article(pays_choc)}")
        ui.lecture(f"Ce scénario ({fmt.liste(composantes)}) ferait varier le périmètre de "
                   f"{fmt.pourcent(issue['Variation'], 2, signe=True)}, soit "
                   f"{montant(issue['Résultat'], True)} ; la duration seule en annonçait "
                   f"{fmt.pourcent(approximation, 2, signe=True)}, un écart de "
                   f"{fmt.points_base((issue['Variation'] - approximation) * 10_000)}.")

# --------------------------------------------------- liquidité et concentration
if sur_portefeuille:
    with onglets[3]:
        resume = pf.synthese(valorise)
        delais = pf.delais_de_cession(valorise)
        profil = pf.profil_de_cession(delais)
        gauche, droite = st.columns(2, gap="medium")
        with gauche, ui.carte("cession", "Délai de cession du portefeuille",
                              "Part cessible par tranche de délai, en ne traitant pas plus d'un "
                              "quart du volume mensuel habituel de chaque titre."):
            gr.afficher(gr.barres_horizontales(
                list(profil["Tranche"]), profil["Part"].to_numpy() * 100, "%", 0,
                texte=[f"{fmt.pourcent(p, 0)} · cumul {fmt.pourcent(c, 0)}"
                       for p, c in zip(profil["Part"], profil["Part cumulée"])]),
                "risque_cession")
            ui.lecture(com.lire_liquidite(profil, resume))
        with droite, ui.carte("classes", "Répartition par classe de liquidité",
                              "En part de la valeur du portefeuille."):
            par_classe = valorise.groupby("Liquidité")["Poids"].sum().reindex(
                config.CLASSES_LIQUIDITE).fillna(0.0)
            gr.afficher(gr.barres_horizontales(list(par_classe.index),
                                               par_classe.to_numpy() * 100, "%", 0),
                        "risque_classes")
            ui.lecture(com.lire_concentration(resume))
        with ui.carte("lignes_cession", "Lignes les plus longues à céder",
                      "Délai en mois ; vide quand le titre n'a pas traité sur un an."):
            longues = delais.sort_values("Délai (mois)", ascending=False, na_position="first")
            ui.tableau(longues[["ISIN", "Pays", "Valeur (FCFA)", "Poids", "Liquidité", "Séances",
                                "Volume mensuel moyen (Mds FCFA)", "Délai (mois)", "Tranche"]], {
                "Valeur (FCFA)": fmt.entier, "Poids": lambda v: fmt.pourcent(v, 1),
                "Séances": fmt.entier, "Volume mensuel moyen (Mds FCFA)": fmt.nombre,
                "Délai (mois)": lambda v: fmt.nombre(v, 1)}, hauteur=360)
        ui.methode("Le délai de cession suppose qu'on ne traite pas plus de 25 % du volume "
                   "mensuel moyen du titre sur douze mois, pour ne pas peser sur le prix. C'est "
                   "un ordre de grandeur : le marché secondaire est étroit et une vente de "
                   "bloc se négocie de gré à gré, hors de cette règle.")

    # -------------------------------------------------------------- écart au marché
    with onglets[4]:
        ecart_cles = par_tenor - par_tenor_reference
        gauche, droite = st.columns(2, gap="medium")
        with gauche, ui.carte("paris_tenor", "Paris de courbe face à l'univers",
                              "Écart de duration par taux clé. Rouge : le portefeuille est plus "
                              "exposé que le marché à ce taux ; bleu : moins."):
            gr.afficher(gr.barres_horizontales([fmt.duree(t) for t in ecart_cles.index],
                                               ecart_cles.to_numpy(), "", 2, polarite=True),
                        "risque_paris_tenor")
            total = float(ecart_cles.sum())
            ui.lecture(f"Le portefeuille a {fmt.nombre(abs(total))} année(s) de duration de "
                       f"{'plus' if total > 0 else 'moins'} que l'univers. Son plus gros pari de "
                       f"courbe porte sur le taux à {fmt.duree(ecart_cles.abs().idxmax())}.")
        with droite, ui.carte("paris_pays", "Paris par émetteur",
                              "Écart de contribution à la duration, émetteur par émetteur."):
            expositions = pf.expositions(valorise, "Pays", univers, config.PAYS)
            paris = expositions.set_index("Pays")["Écart de duration"].sort_values(
                ascending=False)
            gr.afficher(gr.barres_horizontales(list(paris.index), paris.to_numpy(), "", 2,
                                               polarite=True), "risque_paris_pays")
        if suivi:
            with ui.carte("suivi", "Écart de performance rejoué sur l'histoire",
                          "Rendement du portefeuille moins celui de l'univers sur chaque fenêtre "
                          "d'un mois depuis 2019, en points de base."):
                gr.afficher(gr.lignes_temps(
                    {"Écart de performance": suivi["Série"] * 10_000}, unite="pb", decimales=0,
                    hauteur=280, zero=True,
                    couleurs={"Écart de performance": theme.jetons()["primaire"]}),
                    "risque_suivi")
                ui.lecture(f"Écart de suivi : {fmt.pourcent(suivi['Écart de suivi annualisé'], 2)} "
                           f"par an. Pire fenêtre d'un mois : "
                           f"{fmt.points_base(suivi['Pire écart'] * 10_000)} face à l'univers, "
                           f"en {fmt.mois_annee(suivi['Date du pire écart'])}.")
        ui.methode("L'univers de référence est l'ensemble des titres souverains vivants issus "
                   "des adjudications, pondéré par l'encours et valorisé par le même moteur que "
                   "le portefeuille : les deux sont donc directement comparables. Il ne couvre "
                   "pas les obligations cotées à la BRVM.")

ui.pied()
