# -*- coding: utf-8 -*-
"""Données et méthodes : d'où viennent les chiffres, comment ils sont calculés, ce qu'ils
ne disent pas, et le vocabulaire pour les lire."""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
import streamlit as st

from traitements import courbes as mod_courbes, qualite_prix

from plateforme import config
from plateforme.moteur import formats as fmt, marche
from plateforme.ui import composants as ui, etat

ctx = etat.contexte()
ui.entete("Référence", "Données et méthodes",
          "Sources, conventions de calcul, règles des signaux et limites connues. Chaque "
          "chiffre de la plateforme se retrouve à partir de ce qui est écrit ici.",
          ui.pastilles_fraicheur(ctx["fraicheur"]))

onglet_sources, onglet_calculs, onglet_signaux, onglet_limites, onglet_glossaire = ui.onglets(
    ["Sources", "Calculs", "Règles des signaux", "Limites connues", "Glossaire"], "methodes")

# ---------------------------------------------------------------------- sources
with onglet_sources:
    with ui.carte("sources", "Les cinq sources",
                  "Collectées chaque jour ouvré à 18 h UTC par le dépôt, dans le respect du "
                  "fichier robots.txt de chaque site."):
        description = {
            "Marché secondaire": ("UMOA-Titres, récapitulatif des transactions", "Hebdomadaire"),
            "Marché primaire": ("UMOA-Titres, avis et résultats des adjudications",
                                "Après chaque séance"),
            "Courbes de taux": ("UMOA-Titres, courbes zéro-coupon par pays", "Chaque vendredi"),
            "Cotations BRVM": ("BRVM, cours des obligations cotées", "Chaque séance"),
            "Calendrier": ("UMOA-Titres, calendrier des émissions", "En continu"),
        }
        lignes = []
        for _, ligne in ctx["fraicheur"].iterrows():
            origine, rythme = description.get(ligne["Source"], ("", ""))
            lignes.append([ligne["Source"], origine, rythme,
                           fmt.date_courte(min(pd.Timestamp(ligne["Dernière donnée"]),
                                               pd.Timestamp.today().normalize())),
                           fmt.entier(ligne["Lignes"])])
        st.markdown(ui.liste_html(["Source", "Origine", "Publication", "Dernière donnée passée",
                                   "Lignes"], lignes, gauche=3), unsafe_allow_html=True)
    journal = config.RACINE / "data" / "sources_conformite.json"
    if journal.exists():
        with ui.carte("conformite", "Journal de la dernière collecte",
                      "Fichier robots.txt lu avant toute requête ; délai entre deux requêtes "
                      "vers un même site."):
            donnees = json.loads(journal.read_text(encoding="utf-8"))
            lignes = [[d["domaine"], "Oui" if d.get("robots_lu") else "Non",
                       f"{fmt.nombre(d.get('delai_applique'), 1)} s",
                       fmt.entier(d.get("requetes_derniere_execution")),
                       fmt.entier(len(d.get("urls_refusees") or [])),
                       fmt.date_courte(d.get("controle_le"))]
                      for d in donnees.values()]
            st.markdown(ui.liste_html(["Site", "robots.txt lu", "Délai appliqué", "Requêtes",
                                       "Adresses refusées", "Contrôle"], lignes),
                        unsafe_allow_html=True)
    ui.note("La plateforme lit les fichiers de data/_bi/ préparés par le dépôt et n'écrit "
            "jamais dans data/. Ses calculs longs sont mis en cache dans .cache/plateforme/, "
            "sous un nom qui change avec les données : une actualisation n'est jamais masquée "
            "par un résultat ancien.")

# ---------------------------------------------------------------------- calculs
with onglet_calculs:
    transactions = etat.transactions()
    anciennes = transactions[transactions["Année"].between(2019, 2023)
                             & (transactions["Instrument"] == "OAT")
                             & (transactions["Mode amortissement"] == "IF")]
    ecart = ((anciennes["Rendement recalculé"] - anciennes["Rendement publié"]) * 10_000).dropna()
    precision = float((ecart.abs() < 5).mean()) if len(ecart) else np.nan
    st.markdown(f"""
#### Conventions obligataires
- **Taux** stockés en décimal (0,065 = 6,5 %), affichés en pour cent.
- **Rendement actuariel**, base Exact/365, composition annuelle : prix = somme des flux
  actualisés à (1 + y) puissance moins t, t en années de 365 jours.
- **Coupons annuels** ; échéancier construit à rebours depuis l'échéance, ce qui place un
  éventuel coupon rompu en première période. **BAT** : zéro-coupon. **Amortissables** :
  amortissement constant ou annuités constantes, avec différé ; quand la date de jouissance
  manque, le profil de remboursement est supposé et le titre est signalé.
- **Bons à l'adjudication** : le rendement monétaire Exact/360 publié est converti en
  rendement actuariel Exact/365 pour être comparable aux obligations et aux courbes.

#### Rendements du marché secondaire
Depuis la mi-2024, la source publie le rendement des transactions arrondi au point entier,
alors que le prix garde quatre décimales. La plateforme recalcule donc le rendement à partir
du prix et du coupon couru. Contrôle sur les {fmt.entier(len(ecart))} transactions d'OAT
in fine de 2019 à 2023, quand le rendement publié était encore précis : le recalcul le
retrouve à moins de 5 pb dans **{fmt.pourcent(precision, 0)}** des cas.

#### Courbes et écart à la courbe
Courbes officielles lissées publiées par UMOA-Titres, lues telles quelles : interpolation
linéaire entre deux maturités publiées, prolongement à plat au-delà pour valoriser, case vide
à l'affichage. L'**écart Z** d'un titre est la marge constante à ajouter à la courbe
zéro-coupon de son émetteur, chaque flux étant actualisé au taux de sa date, pour retrouver
le prix payé.

#### Valorisation des titres
Chaque titre vivant est valorisé sur la courbe de son émetteur, plus un écart choisi dans cet
ordre : l'écart Z de sa dernière transaction fiable de moins de
{config.AGE_MAX_TRANSACTION_JOURS} jours, sinon l'écart médian des transactions fiables de
l'émetteur sur {config.FENETRE_MATRICE_JOURS} jours (au moins
{config.MIN_OBSERVATIONS_MATRICE} transactions), sinon aucun écart. La date de valorisation
est celle de la dernière courbe publiée.

#### Liquidité
Sur douze mois : **Liquide**, au moins 6 séances et la dernière à moins de 60 jours ;
**Intermédiaire**, au moins 3 séances et la dernière à moins de six mois ; **Peu liquide**, au
moins une séance ; **Sans échange**, aucune. Le délai de cession suppose qu'on ne traite pas
plus de {fmt.pourcent(config.PARTICIPATION_LIQUIDATION, 0)} du volume mensuel habituel du titre.

#### Risque
Sensibilités analytiques par taux clé ({fmt.liste([fmt.duree(t) for t in config.TENORS_RISQUE])}),
qui somment à la duration. **Valeur en risque historique** : chaque variation de courbe
observée depuis 2019 sur l'horizon choisi est appliquée, pays par pays, au portefeuille
d'aujourd'hui, revalorisé ligne à ligne. **Tests de résistance** : revalorisation complète
sous des déformations hypothétiques et sous les plus fortes variations historiques.

#### Attribution
Le résultat du portefeuille tenu sans mouvement se décompose exactement en portage,
roulement, mouvement moyen des courbes de la zone et mouvement propre à chaque émetteur.

#### Fiabilité des prix du secondaire
Classement de `traitements/qualite_prix.py` appliqué aux rendements recalculés : passage en
B au-delà de {qualite_prix.ParametresQualite().seuil_courbe_b:g} pb d'écart à la courbe, en C
au-delà de {qualite_prix.ParametresQualite().seuil_courbe_c:g} pb ; déclassement d'un cran
pour une transaction isolée de petit volume ou un écart de plus de
{qualite_prix.ParametresQualite().seuil_adjudication:g} pb au rendement d'adjudication de la
souche. Aucune ligne n'est supprimée des fichiers.
""")

# --------------------------------------------------------------------- signaux
with onglet_signaux:
    regles = [
        ("Courbes", "Variation sur une semaine du 1, 3 ou 5 ans",
         "Seuils propres à chaque pays et maturité : attention à "
         f"{config.SEUIL_VARIATION_MULTIPLE_ATTENTION:g} fois, alerte à "
         f"{config.SEUIL_VARIATION_MULTIPLE_ALERTE:g} fois la variation habituelle d'une "
         "semaine (écart-type robuste des variations non nulles sur deux ans), avec des "
         f"planchers de {config.SEUIL_VARIATION_PLANCHER_ATTENTION_PB:g} et "
         f"{config.SEUIL_VARIATION_PLANCHER_ALERTE_PB:g} pb ; faute d'historique, "
         f"{config.SEUIL_VARIATION_ATTENTION_PB:g} et {config.SEUIL_VARIATION_ALERTE_PB:g} pb"),
        ("Courbes", "Taux à 3 ans au plus haut ou au plus bas de deux ans",
         "Rang centile au-delà de 97 ou en deçà de 3, information"),
        ("Courbes", "Courbe inversée", "10 ans sous le 2 ans de plus de 10 pb, attention"),
        ("Courbes", "Court terme très au-dessus du 2 ans",
         "3 mois au-dessus du 2 ans de plus de 150 pb, attention"),
        ("Marché primaire", "Couverture d'une adjudication",
         f"Attention sous {config.SEUIL_COUVERTURE_ATTENTION:g} fois, alerte sous "
         f"{config.SEUIL_COUVERTURE_ALERTE:g} fois ; information au-delà de 3 fois"),
        ("Marché primaire", "Enveloppe servie à moins de 80 %",
         "Alors que la demande la couvrait, attention"),
        ("Marché primaire", "Prime à l'émission",
         f"Écart au taux de courbe de plus de {config.SEUIL_CONCESSION_PB:g} pb"),
        ("Marché secondaire", "Volume de la semaine",
         "Au-delà de 1,75 fois ou en deçà de la moitié de la médiane des douze semaines "
         "précédentes, information"),
        ("Marché secondaire", "Part du volume à prix atypiques", "20 % ou plus, attention"),
        ("Calendrier", "Adjudications des sept prochains jours", "Information"),
        ("Calendrier", "Capital à rembourser dans les trente jours", "Information"),
        ("Données", "Source en retard",
         "Au-delà de " + fmt.liste([f"{j} jours ({s.lower()})"
                                    for s, j in config.SEUIL_FRAICHEUR_JOURS.items()])),
        ("Données", "Courbe strictement inchangée",
         f"Information à partir de {config.SEUIL_FIGEE_INFORMATION} publications, attention à "
         f"partir de {config.SEUIL_FIGEE_ATTENTION}"),
    ]
    with ui.carte("regles", "Règles des signaux",
                  "Un signal désigne un fait qui sort de l'ordinaire ; ce n'est pas une "
                  "recommandation. Les seuils se règlent dans plateforme/config.py."):
        st.markdown(ui.liste_html(["Domaine", "Signal", "Règle"],
                                  [list(r) for r in regles], gauche=3), unsafe_allow_html=True)

# ------------------------------------------------------------- limites connues
with onglet_limites:
    figees = mod_courbes.fraicheur_courbes()
    univers = etat.univers()
    ecartes = marche.non_valorises(etat.titres())
    with ui.carte("figees", "Courbes inchangées d'une semaine à l'autre",
                  "Une courbe identique à la précédente traduit une absence de mise à jour "
                  "plus qu'un marché calme."):
        lignes = [[ui.puce_pays(l["Pays"]), fmt.pourcent(l["Part de semaines inchangées"], 0),
                   fmt.entier(l["Publications figées"]), fmt.entier(l["Points publiés"])]
                  for _, l in figees.iterrows()]
        st.markdown(ui.liste_html(["Émetteur", "Semaines sans changement",
                                   "Publications figées en cours", "Maturités publiées"],
                                  lignes), unsafe_allow_html=True)
    st.markdown(f"""
- **Variations et risque sous-estimés aux horizons courts** pour les émetteurs dont la courbe
  bouge rarement : préférer l'horizon d'un mois pour la valeur en risque.
- **Segment court des courbes bruité** : le 3 mois s'écarte parfois du 1 an de plusieurs
  centaines de points de base ; les adjudications de bons récentes sont un meilleur repère.
- **Univers valorisé** : {fmt.entier(len(univers))} titres souverains vivants issus des
  adjudications. {fmt.pluriel(len(ecartes), 'titre')} n'{'ont' if len(ecartes) > 1 else 'a'}
  pas de valorisation (coupon absent de la source). Les obligations cotées à la BRVM, émises
  pour la plupart par appel public à l'épargne, ne sont pas rapprochées des ISIN des
  adjudications et restent hors de l'univers.
- **Écart des titres tenu constant** dans la valeur en risque, les tests de résistance et
  l'attribution : le risque propre à un titre (liquidité, transaction isolée) n'y figure pas.
- **Risque de défaut non mesuré** : un écart de taux entre émetteurs en est l'expression de
  marché, pas une probabilité.
- **Encours estimé** pour les titres jamais traités au secondaire : cumul des montants levés
  en adjudication, sans les rachats éventuels.
""")

# ------------------------------------------------------------------- glossaire
with onglet_glossaire:
    termes = [
        ("Adjudication", "Vente aux enchères de titres d'un Trésor, organisée par UMOA-Titres. "
                         "Les investisseurs soumettent des offres ; le Trésor retient les moins "
                         "chères pour lui."),
        ("BAT", "Bon assimilable du Trésor : titre court, sans coupon, émis en dessous du pair."),
        ("OAT", "Obligation assimilable du Trésor : titre à coupon annuel, de 2 à 15 ans."),
        ("Couverture", "Montant soumis rapporté au montant annoncé. Au-dessus de 1, la demande "
                       "couvre l'enveloppe."),
        ("Taux de réalisation", "Montant retenu rapporté au montant annoncé."),
        ("Prime à l'émission", "Rendement servi à l'adjudication moins le taux de la courbe de "
                               "l'émetteur à la même maturité, la veille."),
        ("Courbe zéro-coupon", "Taux d'un placement sans flux intermédiaire, par maturité. "
                               "C'est la référence pour actualiser chaque flux d'un titre."),
        ("Pente", "Écart entre un taux long et un taux court de la même courbe. Négative, la "
                  "courbe est dite inversée."),
        ("Écart Z", "Marge constante au-dessus de la courbe zéro-coupon qui redonne le prix "
                    "d'un titre."),
        ("Duration", "Perte de valeur, en pour cent, pour une hausse de 1 point (100 pb) de "
                     "toute la courbe. Une duration de 3 signifie environ 3 % de perte."),
        ("Convexité", "Courbure de la relation prix-taux : elle rend la perte un peu plus "
                      "faible et le gain un peu plus fort que ne l'indique la duration."),
        ("DV01", "Perte de valeur pour une hausse d'un point de base."),
        ("Portage", "Ce que rapporte un titre par le seul passage du temps, à taux inchangés."),
        ("Roulement", "Gain d'un titre qui vieillit et se valorise à un taux de maturité plus "
                      "courte, plus bas sur une courbe croissante."),
        ("Valeur en risque", "Perte qui n'est dépassée que dans une petite part des cas (1 % ou "
                             "5 %) sur un horizon donné."),
        ("Perte moyenne au-delà", "Moyenne des pertes quand la valeur en risque est dépassée : "
                                  "ce qu'on perd dans les mauvais cas."),
        ("Écart de suivi", "Dispersion de l'écart de performance entre un portefeuille et son "
                           "marché, ramenée à un an."),
        ("Point de base", "Un centième de point de pourcentage : 25 pb valent 0,25 %."),
    ]
    with ui.carte("glossaire", "Glossaire"):
        st.markdown(ui.liste_html(["Terme", "Définition"],
                                  [[t, d] for t, d in termes], gauche=2),
                    unsafe_allow_html=True)

ui.pied()
