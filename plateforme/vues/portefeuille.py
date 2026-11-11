# -*- coding: utf-8 -*-
"""Portefeuille : positions, valorisation, expositions, flux à venir et limites de gestion."""
from __future__ import annotations

import numpy as np
import pandas as pd
import streamlit as st

from plateforme import config
from plateforme.moteur import commentaires as com, formats as fmt, portefeuille as pf
from plateforme.ui import composants as ui, etat, graphiques as gr, theme

ctx = etat.contexte()
univers = etat.univers()
date = etat.date_reference()

ui.entete("Portefeuille et risque", "Portefeuille",
          "Les positions valorisées sur la courbe de chaque émetteur, leurs expositions face au "
          "marché, les flux à recevoir et le respect des limites.",
          ui.pastilles_fraicheur(ctx["fraicheur"], ["Courbes de taux", "Marché secondaire"]))

# ------------------------------------------------------------ source des positions
with st.expander("Charger ou modifier le portefeuille",
                 icon=":material/upload_file:", expanded=False):
    gauche, droite = st.columns([1.2, 1], gap="large")
    with gauche:
        st.markdown("**Importer un fichier** (CSV ou Excel) avec les colonnes « ISIN » et "
                    "« Nominal (FCFA) », et si possible « Prix de revient (%) » et "
                    "« Date d'achat ».")
        fichier = st.file_uploader("Fichier de positions", type=["csv", "xlsx"],
                                   key="pf_fichier", label_visibility="collapsed")
        if fichier is not None and st.session_state.get("pf_fichier_lu") != fichier.file_id:
            lues, anomalies = pf.lire_fichier(fichier.getvalue(), fichier.name)
            st.session_state["pf_fichier_lu"] = fichier.file_id
            if lues.empty:
                st.error(" ".join(anomalies) or "Aucune position lisible dans ce fichier.")
            else:
                etat.definir_positions(lues, fichier.name.rsplit(".", 1)[0])
                st.session_state["pf_anomalies"] = anomalies
                st.rerun()
        for anomalie in st.session_state.get("pf_anomalies", []):
            st.warning(anomalie)
    with droite:
        st.download_button("Télécharger le modèle de fichier", pf.modele_csv(),
                           file_name="modele_portefeuille.csv", mime="text/csv",
                           icon=":material/download:", on_click="ignore", width="stretch")
        st.download_button("Enregistrer les positions actuelles", ui.csv(etat.positions()),
                           file_name="positions.csv", mime="text/csv",
                           icon=":material/save:", on_click="ignore", width="stretch")
        if st.button("Revenir au portefeuille de démonstration", icon=":material/restart_alt:",
                     width="stretch", disabled=etat.est_demonstration()):
            etat.definir_positions(pf.demonstration(univers), etat.DEMONSTRATION)
            st.session_state.pop("pf_anomalies", None)
            st.rerun()
    st.markdown("**Modifier à la main** : ajouter, corriger ou supprimer des lignes, puis "
                "valider.")
    edite = st.data_editor(
        etat.positions(), num_rows="dynamic", key="pf_editeur", hide_index=True,
        column_config={
            "ISIN": st.column_config.TextColumn("ISIN", required=True),
            "Nominal (FCFA)": st.column_config.NumberColumn("Nominal (FCFA)", min_value=0,
                                                            format="localized", required=True),
            "Prix de revient (%)": st.column_config.NumberColumn("Prix de revient (%)",
                                                                 format="%.2f"),
            "Date d'achat": st.column_config.DateColumn("Date d'achat", format="DD/MM/YYYY")})
    if st.button("Valider les modifications", type="primary", icon=":material/check:"):
        nettoye, anomalies = pf.normaliser(pd.DataFrame(edite))
        etat.definir_positions(nettoye, etat.nom_portefeuille()
                               if not etat.est_demonstration() else "Portefeuille saisi")
        st.session_state["pf_anomalies"] = anomalies
        st.rerun()
    st.caption("Les positions restent dans la session du navigateur : enregistrez-les pour les "
               "retrouver. Le nominal est le nominal résiduel détenu, en FCFA.")

valorise = etat.valorise()
if etat.est_demonstration():
    ui.lecture("Portefeuille fictif de démonstration, construit sur les titres les plus traités "
               "de chaque émetteur. Importez vos positions pour travailler sur les vôtres.",
               "Démonstration")
rejets = valorise.attrs.get("rejets") or []
if rejets:
    st.warning(f"{len(rejets)} code(s) sans valorisation, laissés hors du portefeuille : "
               f"{', '.join(rejets[:8])}{'…' if len(rejets) > 8 else ''}. Titre échu, hors du "
               "périmètre des adjudications souveraines ou code inconnu.")
if valorise.empty:
    st.info("Aucune position valorisable : chargez un portefeuille ci-dessus.")
    st.stop()

resume = pf.synthese(valorise)
mesure = etat.var_portefeuille(28)
ui.kpis([
    ui.indicateur("Valeur de marché", fmt.milliards(resume["Valeur"] / 1e9, 2, False),
                  unite="Mds FCFA",
                  note=f"{fmt.pluriel(resume['Lignes'], 'ligne')}, "
                       f"{fmt.pluriel(resume['Émetteurs'], 'émetteur')}"),
    ui.indicateur("Rendement actuariel", fmt.pourcent(resume["Rendement"]),
                  note=f"Coupon moyen {fmt.pourcent(resume['Coupon moyen'])}"),
    ui.indicateur("Duration", fmt.nombre(resume["Duration"]),
                  note=f"Vie moyenne {fmt.nombre(resume['Vie moyenne'], 1)} ans"),
    ui.indicateur("Perte pour +100 pb", fmt.milliards(resume["DV01"] * 100 / 1e9, 2, False),
                  unite="Mds FCFA", note=f"{fmt.montant(resume['DV01'])} par point de base"),
    ui.indicateur("Valeur en risque 99 %, un mois",
                  fmt.pourcent(mesure.get("VaR 99 % (part)"), 2) if mesure else fmt.ABSENT,
                  note=fmt.montant(mesure.get("VaR 99 %")) if mesure else ""),
    ui.indicateur("Plus-value latente", fmt.montant(resume["Plus-value latente"], signe=True)
                  if not np.isnan(resume["Plus-value latente"]) else fmt.ABSENT,
                  sens="bon" if resume["Plus-value latente"] >= 0 else "mauvais",
                  note="Prix de marché moins prix de revient, hors coupon"),
])
ui.lecture(com.lire_portefeuille(resume) + " " + com.lire_concentration(resume))

onglet_positions, onglet_expositions, onglet_flux, onglet_limites = ui.onglets(
    ["Positions", "Expositions", "Flux à venir", "Limites"], "portefeuille")

# -------------------------------------------------------------------- positions
with onglet_positions, ui.carte("positions", "Positions valorisées",
                                f"Prix de modèle au {fmt.date_courte(date)}. La colonne "
                                "« Source de l'écart » dit sur quoi repose le prix de chaque "
                                "ligne."):
    colonnes = ["ISIN", "Pays", "Instrument", "Coupon", "Échéance", "Nominal (FCFA)",
                "Prix pied de coupon", "Valeur (FCFA)", "Poids", "Rendement",
                "Écart retenu (pb)", "Duration", "DV01 (FCFA)", "Prix de revient (%)",
                "Plus-value latente (FCFA)", "Source de l'écart", "Liquidité"]
    ui.tableau(valorise[colonnes], {
        "Coupon": fmt.pourcent, "Nominal (FCFA)": fmt.entier,
        "Prix pied de coupon": lambda v: fmt.nombre(v * 100, 2), "Valeur (FCFA)": fmt.entier,
        "Poids": lambda v: fmt.pourcent(v, 1), "Rendement": fmt.pourcent,
        "Écart retenu (pb)": fmt.points_base, "Duration": fmt.nombre, "DV01 (FCFA)": fmt.entier,
        "Prix de revient (%)": fmt.nombre,
        "Plus-value latente (FCFA)": lambda v: fmt.nombre(v, 0, signe=True)},
        hauteur=min(60 + 36 * len(valorise), 620))
    st.download_button("Télécharger les positions valorisées (CSV)", ui.csv(valorise[colonnes]),
                       file_name="portefeuille_valorise.csv", mime="text/csv",
                       icon=":material/download:", on_click="ignore")
    ui.methode("Chaque ligne est actualisée sur la courbe zéro-coupon de son émetteur, "
               "augmentée d'un écart : celui de sa dernière transaction fiable de moins de six "
               "mois (« Transaction récente »), à défaut l'écart médian des transactions de "
               "l'émetteur (« Matrice émetteur »), à défaut aucun (« Courbe seule »). C'est une "
               "valorisation par modèle, pas une cotation.")

# ------------------------------------------------------------------ expositions
with onglet_expositions:
    axe = st.segmented_control("Ventiler par", ["Émetteur", "Maturité", "Liquidité"],
                               default="Émetteur", key="pf_axe") or "Émetteur"
    cle, ordre = {"Émetteur": ("Pays", config.PAYS),
                  "Maturité": ("Classe de maturité", config.CLASSES_MATURITE[1]),
                  "Liquidité": ("Liquidité", config.CLASSES_LIQUIDITE)}[axe]
    expositions = pf.expositions(valorise, cle, univers, ordre)
    gauche, droite = st.columns(2, gap="medium")
    with gauche, ui.carte("poids", "Poids du portefeuille et de l'univers",
                          "En pour cent de la valeur. L'univers est l'ensemble des titres "
                          "souverains vivants, pondéré par l'encours."):
        gr.afficher(gr.barres_comparees(
            [str(v) for v in expositions[cle]],
            {"Portefeuille": (expositions["Poids"] * 100).tolist(),
             "Univers": (expositions["Poids de l'univers"] * 100).tolist()}, decimales=1),
            "pf_poids")
    with droite, ui.carte("durations", "Contribution à la duration",
                          "Poids multiplié par la duration : ce que chaque poche apporte à la "
                          "sensibilité du portefeuille."):
        gr.afficher(gr.barres_comparees(
            [str(v) for v in expositions[cle]],
            {"Portefeuille": expositions["Contribution à la duration"].tolist(),
             "Univers": expositions["Contribution de l'univers"].tolist()}, unite="",
            decimales=2), "pf_durations")
    ui.lecture(com.lire_ecart_univers(expositions, cle))
    with ui.carte("expositions", "Détail des expositions"):
        ui.tableau(expositions[[cle, "Lignes", "Valeur (FCFA)", "Poids", "Poids de l'univers",
                                "Écart de poids", "Duration", "Rendement",
                                "Contribution à la duration", "Écart de duration",
                                "DV01 (FCFA)"]], {
            "Lignes": fmt.entier, "Valeur (FCFA)": fmt.entier,
            "Poids": lambda v: fmt.pourcent(v, 1),
            "Poids de l'univers": lambda v: fmt.pourcent(v, 1),
            "Écart de poids": lambda v: fmt.nombre(v * 100, 1, signe=True),
            "Duration": fmt.nombre, "Rendement": fmt.pourcent,
            "Contribution à la duration": fmt.nombre,
            "Écart de duration": lambda v: fmt.nombre(v, 2, signe=True),
            "DV01 (FCFA)": fmt.entier})

# ----------------------------------------------------------------- flux à venir
with onglet_flux:
    flux = pf.flux_a_venir(valorise)
    annuel = flux.groupby("Année")[["Intérêts (FCFA)", "Capital (FCFA)"]].sum() / 1e9
    douze = flux[flux["Date"] <= date + pd.DateOffset(years=1)]
    ui.kpis([
        ui.indicateur("À recevoir sous douze mois",
                      fmt.milliards(douze["Flux (FCFA)"].sum() / 1e9, 2, False), unite="Mds FCFA",
                      note=f"{fmt.pourcent(douze['Flux (FCFA)'].sum() / resume['Valeur'], 0)} "
                           "de la valeur"),
        ui.indicateur("Dont coupons", fmt.milliards(douze["Intérêts (FCFA)"].sum() / 1e9, 2,
                                                    False), unite="Mds FCFA"),
        ui.indicateur("Dont capital", fmt.milliards(douze["Capital (FCFA)"].sum() / 1e9, 2,
                                                    False), unite="Mds FCFA",
                      note="À réinvestir aux taux du moment"),
        ui.indicateur("Prochain flux",
                      fmt.date_courte(flux["Date"].min()) if len(flux) else fmt.ABSENT,
                      note=fmt.montant(flux.loc[flux["Date"] == flux["Date"].min(),
                                                "Flux (FCFA)"].sum()) if len(flux) else ""),
    ])
    j = theme.jetons()
    gauche, droite = st.columns([1.2, 1], gap="medium")
    with gauche, ui.carte("flux_annee", "Flux par année",
                          "Coupons et remboursements de capital attendus, en milliards de FCFA."):
        gr.afficher(gr.barres_empilees(
            [str(a) for a in annuel.index],
            {"Coupons": annuel["Intérêts (FCFA)"].tolist(),
             "Capital": annuel["Capital (FCFA)"].tolist()}, decimales=2,
            couleurs={"Coupons": theme.melanger(j["surface"], j["primaire"], 0.45),
                      "Capital": j["primaire"]}, hauteur=320), "pf_flux_annee")
    with droite, ui.carte("flux_mois", "Douze prochains mois",
                          "Trésorerie attendue mois par mois."):
        mensuel = douze.groupby("Mois")[["Intérêts (FCFA)", "Capital (FCFA)"]].sum() / 1e9
        gr.afficher(gr.barres_empilees(
            [f"{m:%m/%y}" for m in mensuel.index],
            {"Coupons": mensuel["Intérêts (FCFA)"].tolist(),
             "Capital": mensuel["Capital (FCFA)"].tolist()}, decimales=2,
            couleurs={"Coupons": theme.melanger(j["surface"], j["primaire"], 0.45),
                      "Capital": j["primaire"]}, hauteur=320), "pf_flux_mois")
    ui.donnees(flux[["Date", "ISIN", "Pays", "Intérêts (FCFA)", "Capital (FCFA)",
                     "Flux (FCFA)"]], "echeancier_portefeuille",
               {"Intérêts (FCFA)": fmt.entier, "Capital (FCFA)": fmt.entier,
                "Flux (FCFA)": fmt.entier}, libelle="Échéancier détaillé")

# ---------------------------------------------------------------------- limites
with onglet_limites:
    limites = etat.limites()
    with st.expander("Régler les limites", icon=":material/tune:"):
        c1, c2, c3, c4 = st.columns(4)
        limites["poids_max_emetteur"] = c1.number_input(
            "Poids maximal d'un émetteur (%)", 5.0, 100.0, limites["poids_max_emetteur"] * 100,
            5.0, key="lim_emetteur") / 100
        limites["poids_max_ligne"] = c2.number_input(
            "Poids maximal d'une ligne (%)", 1.0, 100.0, limites["poids_max_ligne"] * 100, 1.0,
            key="lim_ligne") / 100
        limites["duration_min"] = c3.number_input("Duration minimale", 0.0, 15.0,
                                                  limites["duration_min"], 0.25, key="lim_dmin")
        limites["duration_max"] = c4.number_input("Duration maximale", 0.5, 20.0,
                                                  limites["duration_max"], 0.25, key="lim_dmax")
        limites["maturite_max_ligne"] = c1.number_input(
            "Maturité maximale d'une ligne (ans)", 1.0, 30.0, limites["maturite_max_ligne"], 1.0,
            key="lim_maturite")
        limites["part_min_liquide"] = c2.number_input(
            "Part minimale de titres liquides (%)", 0.0, 100.0,
            limites["part_min_liquide"] * 100, 5.0, key="lim_liquide") / 100
        limites["part_max_sans_prix"] = c3.number_input(
            "Part maximale sans observation (%)", 0.0, 100.0,
            limites["part_max_sans_prix"] * 100, 5.0, key="lim_sans_prix") / 100
        limites["var_max"] = c4.number_input(
            "Valeur en risque maximale (%)", 0.1, 20.0, limites["var_max"] * 100, 0.1,
            key="lim_var") / 100
    controle = pf.controler(valorise, limites, mesure.get("VaR 99 % (part)") if mesure else None)

    def _ecrire(valeur: float, nature: str) -> str:
        return fmt.pourcent(valeur, 1) if nature == "ratio" else fmt.nombre(valeur, 2)

    with ui.carte("limites", "Respect des limites de gestion",
                  "« Proche du seuil » : la mesure est à moins de 10 % de sa limite."):
        lignes = [[l["Règle"], _ecrire(l["Seuil"], l["Nature"]), _ecrire(l["Mesure"], l["Nature"]),
                   ui.etat(l["Statut"]), str(l["Détail"])] for _, l in controle.iterrows()]
        st.markdown(ui.liste_html(["Règle", "Limite", "Mesure", "Statut", "Précision"], lignes,
                                  fort=2), unsafe_allow_html=True)
        ui.lecture(com.lire_limites(controle))
    gauche, droite = st.columns(2, gap="medium")
    with gauche, ui.carte("limite_emetteurs", "Poids par émetteur face à la limite",
                          "Le trait vertical marque la limite."):
        par_pays = valorise.groupby("Pays")["Poids"].sum().sort_values(ascending=False)
        st.markdown("".join(ui.jauge(p, v, limites["poids_max_emetteur"],
                                     lambda x: fmt.pourcent(x, 1), maximum=max(
                                         par_pays.max(), limites["poids_max_emetteur"]) * 1.2)
                            for p, v in par_pays.items()), unsafe_allow_html=True)
    with droite, ui.carte("limite_lignes", "Plus grosses lignes face à la limite",
                          "Les huit premières positions."):
        st.markdown("".join(ui.jauge(l["ISIN"], l["Poids"], limites["poids_max_ligne"],
                                     lambda x: fmt.pourcent(x, 1), maximum=max(
                                         valorise["Poids"].max(), limites["poids_max_ligne"]) * 1.2)
                            for _, l in valorise.head(8).iterrows()), unsafe_allow_html=True)

ui.pied()
