# -*- coding: utf-8 -*-
"""Simulation d'ordres : ce qu'un achat ou une vente change au portefeuille, avant de traiter."""
from __future__ import annotations

import numpy as np
import pandas as pd
import streamlit as st

from plateforme import config
from plateforme.moteur import (formats as fmt, marche, portefeuille as pf, risque,
                               valorisation as val)
from plateforme.ui import composants as ui, etat, graphiques as gr, theme

ctx = etat.contexte()
univers = etat.univers()
transactions = marche.filtrer_transactions(etat.transactions())
source = etat.courbes()
date = etat.date_reference()

ui.entete("Portefeuille et risque", "Simulation d'ordres",
          "Avant de traiter : le prix proposé est-il dans le marché, que devient le portefeuille "
          "après l'opération, et reste-t-il dans ses limites ?",
          ui.pastilles_fraicheur(ctx["fraicheur"], ["Courbes de taux", "Marché secondaire"]))

positions = etat.positions()
detenus = set(positions["ISIN"])
catalogue = univers.sort_values(["Séances", "Encours (Mds FCFA)"], ascending=False)
libelles = {
    l.ISIN: ("● " if l.ISIN in detenus else "") + f"{l.ISIN} · {l.Pays} · {l.Instrument}"
            + (f" {fmt.nombre(l.Coupon * 100, 2)} %" if pd.notna(l.Coupon) and l.Coupon else "")
            + f" · {fmt.date_courte(l.Échéance)}"
    for l in catalogue[["ISIN", "Pays", "Instrument", "Coupon", "Échéance"]].itertuples()}

with ui.carte("saisie", "L'ordre envisagé",
              "Les titres déjà détenus sont marqués d'un point. Le prix se saisit pied de "
              "coupon, en pour cent du nominal."):
    c1, c2, c3, c4 = st.columns([0.8, 2.6, 1.2, 1.1])
    sens = c1.segmented_control("Sens", ["Achat", "Vente"], default="Achat",
                                key="ordre_sens") or "Achat"
    choix = [i for i in libelles if i in detenus] if sens == "Vente" else list(libelles)
    if not choix:
        st.info("Aucune ligne à vendre : le portefeuille est vide.")
        st.stop()
    isin = c2.selectbox("Titre", choix, format_func=libelles.get, key=f"ordre_isin_{sens}")
    titre = univers[univers["ISIN"] == isin].iloc[0]
    detenu = float(positions.loc[positions["ISIN"] == isin, "Nominal (FCFA)"].sum())
    nominal = c3.number_input("Nominal (M FCFA)", 10.0, 500_000.0,
                              min(1_000.0, detenu / 1e6) if sens == "Vente" else 1_000.0,
                              50.0, key=f"ordre_nominal_{sens}") * 1e6
    prix_modele = float(titre["Prix pied de coupon"]) * 100
    prix = c4.number_input("Prix (% du nominal)", 50.0, 150.0, round(prix_modele, 2), 0.05,
                           format="%.2f", key=f"ordre_prix_{isin}")
if sens == "Vente" and nominal > detenu:
    st.warning(f"La position n'est que de {fmt.montant(detenu)} : la vente sera limitée à ce "
               "montant.")
    nominal = detenu

# ----------------------------------------------------------- le prix est-il dans le marché
caracteristiques = val.caracteristiques(titre["Échéance"], titre["Coupon"], titre["Jouissance"],
                                        titre["Mode"], titre["Différé"], isin)
grille = val.construire_grille([caracteristiques], date)
prix_total = prix / 100 + grille.couru[0]
rendement = float(val.rendement_actuariel(grille, np.array([prix_total]))[0])
zero = source.matrice([titre["Pays"]], date, grille.temps)
ecart_ordre = float(val.ecart_z(grille, np.array([prix_total]), zero)[0]) * 10_000
ecart_modele = float(titre["Écart retenu (pb)"])
difference_pb = (rendement - float(titre["Rendement"])) * 10_000
montant_ordre = prix_total * nominal
gain_acheteur = (float(titre["Prix total"]) - prix_total) * nominal

# Un écart de rendement positif profite à l'acheteur (il paie moins cher que le modèle).
favorable = difference_pb > 0 if sens == "Achat" else difference_pb < 0
if abs(difference_pb) < 5:
    verdict, classe = "Dans le marché", "bon"
elif favorable:
    verdict, classe = "Favorable à votre sens", "bon"
elif abs(difference_pb) < 25:
    verdict, classe = "Légèrement défavorable", "attention"
else:
    verdict, classe = "Défavorable", "critique"

source_ecart = str(titre["Source de l'écart"])
recentes = transactions[(transactions["ISIN"] == isin)
                        & (transactions["Date de transaction"]
                           > date - pd.Timedelta(days=180))].sort_values("Date de transaction")
comparables = transactions[
    (transactions["Pays"] == titre["Pays"]) & (transactions["ISIN"] != isin)
    & (transactions["Date de transaction"] > date - pd.Timedelta(days=60))
    & ((transactions["Vie moyenne (années)"] - titre["Vie moyenne (années)"]).abs() <= 1.0)]

ui.kpis([
    ui.indicateur("Montant à régler" if sens == "Achat" else "Montant à recevoir",
                  fmt.montant(montant_ordre),
                  note=f"Dont coupon couru {fmt.montant(grille.couru[0] * nominal)}"),
    ui.indicateur("Rendement de l'ordre", fmt.pourcent(rendement),
                  ui.delta_pb(difference_pb, "face au prix de modèle")),
    ui.indicateur("Prix de modèle", fmt.nombre(prix_modele, 2), unite="%",
                  note=source_ecart),
    ui.indicateur("Écart à la courbe de l'ordre", fmt.points_base(ecart_ordre),
                  note=f"Modèle : {fmt.points_base(ecart_modele)}"),
    ui.indicateur("Écart de valeur", fmt.montant(abs(gain_acheteur)),
                  note="En faveur de l'acheteur" if gain_acheteur > 0
                  else "En faveur du vendeur"),
])

gauche, droite = st.columns([1, 1.25], gap="medium")
with gauche, ui.carte("verdict", "Le prix est-il dans le marché ?"):
    st.markdown(ui.etat(verdict, classe), unsafe_allow_html=True)
    lignes = [["Prix proposé", f"{fmt.nombre(prix, 2)} %"],
              ["Prix de modèle", f"{fmt.nombre(prix_modele, 2)} %"],
              ["Rendement proposé", fmt.pourcent(rendement)],
              ["Rendement de modèle", fmt.pourcent(titre["Rendement"])]]
    if len(recentes):
        derniere = recentes.iloc[-1]
        lignes += [["Dernier prix traité", f"{fmt.nombre(derniere['Prix moyen'] * 100, 2)} % le "
                                           f"{fmt.date_courte(derniere['Date de transaction'])}"],
                   ["Séances sur six mois", fmt.entier(len(recentes))]]
    if len(comparables):
        lignes += [["Rendement médian des comparables",
                    f"{fmt.pourcent(comparables['Rendement retenu'].median())} "
                    f"({fmt.pluriel(len(comparables), 'ligne')})"]]
    st.markdown(ui.liste_html(["", ""], lignes, fort=1), unsafe_allow_html=True)
    if abs(difference_pb) < 0.5:
        ui.lecture("L'ordre se traiterait au prix de modèle, à l'arrondi du prix près. Le modèle "
                   f"repose sur : {source_ecart.lower()}.")
    else:
        sens_ecart = "au-dessus" if difference_pb > 0 else "en dessous"
        ui.lecture(f"L'ordre se traiterait à un rendement de {fmt.nombre(abs(difference_pb), 0)} "
                   f"pb {sens_ecart} du prix de modèle, soit {fmt.montant(abs(gain_acheteur))} "
                   f"{'de moins' if gain_acheteur > 0 else 'de plus'} que la valeur de modèle "
                   f"pour l'acheteur. Le modèle repose sur : {source_ecart.lower()}.")
    ui.note("Le prix de modèle n'est pas une cotation. Sur un titre sans transaction récente il "
            "reflète l'écart moyen de l'émetteur : un écart de quelques dizaines de points de "
            "base ne suffit pas à dire qu'un prix est hors marché.")
with droite, ui.carte("contexte", "Transactions récentes du titre et de ses comparables",
                      "Rendements traités sur soixante jours pour le même émetteur et une durée "
                      "voisine ; en couleur, le titre lui-même sur six mois."):
    j = theme.jetons()
    groupes = []
    if len(comparables):
        groupes.append({"nom": "Comparables", "x": comparables["Date de transaction"],
                        "y": comparables["Rendement retenu"] * 100, "attenue": True, "taille": 9,
                        "texte": [f"{i}<br>{fmt.pourcent(r)}" for i, r in zip(
                            comparables["ISIN"], comparables["Rendement retenu"])]})
    if len(recentes):
        groupes.append({"nom": "Ce titre", "x": recentes["Date de transaction"],
                        "y": recentes["Rendement retenu"] * 100, "taille": 11,
                        "couleur": theme.couleur_pays(titre["Pays"]),
                        "texte": [f"{fmt.date_courte(d)}<br>{fmt.pourcent(r)}" for d, r in zip(
                            recentes["Date de transaction"], recentes["Rendement retenu"])]})
    if groupes:
        figure = gr.nuage(groupes, "", "Rendement traité", hauteur=330)
        figure.add_hline(y=rendement * 100, line=dict(color=j["primaire"], width=1.6, dash="dash"),
                         annotation_text="Rendement de l'ordre", annotation_position="top left",
                         annotation_font=dict(size=11, color=j["encre2"]))
        figure.update_xaxes(tickformat="%d/%m/%y")
        gr.afficher(figure, "ordre_contexte")
    else:
        ui.note("Aucune transaction récente sur ce titre ni sur des titres comparables : le prix "
                "ne peut être rapproché que de la courbe.")

# --------------------------------------------------------- portefeuille avant et après
apres_positions = pf.appliquer_ordre(positions, isin, sens, nominal, prix, date)
avant = etat.valorise(positions)
apres = etat.valorise(apres_positions)
limites = etat.limites()


def _etat(table: pd.DataFrame) -> tuple[dict, dict, pd.DataFrame]:
    if table.empty:
        return {}, {}, pd.DataFrame()
    resume = pf.synthese(table)
    mesure = risque.valeur_en_risque(etat.simulation(28, table), etat.livre(table).valeur)
    return resume, mesure, pf.controler(table, limites, mesure.get("VaR 99 % (part)"))


resume_avant, var_avant, controle_avant = _etat(avant)
resume_apres, var_apres, controle_apres = _etat(apres)

with ui.carte("impact", "Le portefeuille avant et après l'ordre",
              "À portefeuille par ailleurs inchangé. Un achat s'ajoute à la valeur, il n'est "
              "pas financé par une vente."):
    if not resume_apres:
        ui.note("Après cette vente, le portefeuille est vide.")
    else:
        def _ligne(nom: str, cle: str, ecrire, source_avant=resume_avant,
                   source_apres=resume_apres, ecart=None) -> list[str]:
            a, b = source_avant.get(cle, np.nan), source_apres.get(cle, np.nan)
            return [nom, ecrire(a), ecrire(b), (ecart or ecrire)(b - a)]

        poids_avant = avant.groupby("Pays")["Poids"].sum().get(titre["Pays"], 0.0)
        poids_apres = apres.groupby("Pays")["Poids"].sum().get(titre["Pays"], 0.0)
        lignes = [
            _ligne("Valeur de marché", "Valeur", fmt.montant, ecart=lambda v: fmt.montant(v, True)),
            _ligne("Rendement actuariel", "Rendement", fmt.pourcent,
                   ecart=lambda v: fmt.points_base(v * 10_000)),
            _ligne("Duration", "Duration", fmt.nombre, ecart=lambda v: fmt.nombre(v, 2, True)),
            _ligne("Perte pour +1 pb", "DV01", fmt.montant, ecart=lambda v: fmt.montant(v, True)),
            _ligne("Valeur en risque 99 %, un mois", "VaR 99 % (part)",
                   lambda v: fmt.pourcent(v, 2), var_avant, var_apres,
                   lambda v: fmt.points_base(v * 10_000)),
            [f"Poids de {titre['Pays']}", fmt.pourcent(poids_avant, 1),
             fmt.pourcent(poids_apres, 1), fmt.nombre((poids_apres - poids_avant) * 100, 1, True)
             + " pts"],
            _ligne("Part liquide", "Part liquide", lambda v: fmt.pourcent(v, 0),
                   ecart=lambda v: fmt.nombre(v * 100, 1, True) + " pts"),
        ]
        st.markdown(ui.liste_html(["Mesure", "Avant", "Après", "Variation"], lignes, fort=2),
                    unsafe_allow_html=True)

if len(controle_apres):
    with ui.carte("conformite", "Limites après l'ordre",
                  "Contrôle avant opération : chaque limite du portefeuille, recalculée comme si "
                  "l'ordre était exécuté."):
        avant_statuts = (controle_avant.set_index("Règle")["Statut"] if len(controle_avant)
                         else pd.Series(dtype=str))

        def _ecrire(valeur: float, nature: str) -> str:
            return fmt.pourcent(valeur, 1) if nature == "ratio" else fmt.nombre(valeur, 2)

        lignes = []
        for _, l in controle_apres.iterrows():
            ancien = avant_statuts.get(l["Règle"], "")
            evolution = ("Inchangé" if ancien == l["Statut"]
                         else f"{ancien} avant l'ordre" if ancien else "")
            lignes.append([l["Règle"], _ecrire(l["Seuil"], l["Nature"]),
                           _ecrire(l["Mesure"], l["Nature"]), ui.etat(l["Statut"]), evolution])
        st.markdown(ui.liste_html(["Règle", "Limite", "Mesure après l'ordre", "Statut",
                                   "Par rapport à avant"], lignes, fort=2),
                    unsafe_allow_html=True)
        nouveaux = [l["Règle"] for _, l in controle_apres.iterrows()
                    if l["Statut"] == pf.DEPASSEMENT
                    and avant_statuts.get(l["Règle"]) != pf.DEPASSEMENT]
        leves = [r for r, s in avant_statuts.items() if s == pf.DEPASSEMENT
                 and r in set(controle_apres.loc[controle_apres["Statut"] != pf.DEPASSEMENT,
                                                 "Règle"])]
        if nouveaux:
            ui.lecture("L'ordre ferait franchir une limite : " + fmt.liste(
                [n.lower() for n in nouveaux]) + ".", "Attention")
        elif leves:
            ui.lecture("L'ordre ramènerait dans sa limite : " + fmt.liste(
                [n.lower() for n in leves]) + ".")
        else:
            ui.lecture("L'ordre ne fait franchir aucune limite supplémentaire.")

c1, c2 = st.columns([1, 3])
if c1.button("Intégrer l'ordre au portefeuille", type="primary", icon=":material/add_task:",
             width="stretch"):
    nom = etat.nom_portefeuille()
    etat.definir_positions(apres_positions,
                           nom if not etat.est_demonstration() else "Portefeuille modifié")
    st.toast("Ordre intégré au portefeuille de travail.")
    st.rerun()
c2.caption("L'ordre est ajouté aux positions de la session, pour enchaîner plusieurs "
           "simulations. Rien n'est transmis à un marché : c'est un outil d'analyse.")

ui.pied()
