# -*- coding: utf-8 -*-
"""Réglages communs à toute la plateforme.

Tout ce qui se discute (nom, seuils d'alerte, limites par défaut, grille de maturités) est ici,
pour qu'un changement de convention se fasse en un seul endroit.
"""
from __future__ import annotations

import os
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
DOSSIER_PLATEFORME = Path(__file__).resolve().parent
#: Les rapports archivés vont hors de data/ : seuls les scrapers et run_all.py écrivent dans data/.
DOSSIER_RAPPORTS = RACINE / "rapports"

#: Nom affiché dans la barre latérale et en tête des rapports. Provisoire : le cauri a servi de
#: monnaie dans toute la sous-région, et le nom évite toute confusion avec l'agence UMOA-Titres.
NOM = os.environ.get("PLATEFORME_NOM", "Cauris")
BASELINE = "Centre d'analyse obligataire UMOA"
#: Auteur inscrit dans les métadonnées des rapports produits.
AUTEUR = os.environ.get("PLATEFORME_AUTEUR", "Sameve Eunice Milka SOKOU")
MENTION_SOURCES = ("Données publiques UMOA-Titres et BRVM. Plateforme indépendante : calculs "
                   "indicatifs, qui ne constituent pas un conseil en investissement.")

#: Ordre fixe des émetteurs : il porte l'affectation des couleurs, qui ne doit jamais dépendre
#: d'un filtre ou d'un classement (un pays garde sa teinte sur toutes les pages).
PAYS = ["Côte d'Ivoire", "Sénégal", "Burkina Faso", "Mali", "Bénin", "Togo", "Niger",
        "Guinée-Bissau"]
CODES_PAYS = {"Côte d'Ivoire": "CI", "Sénégal": "SN", "Burkina Faso": "BF", "Mali": "ML",
              "Bénin": "BJ", "Togo": "TG", "Niger": "NE", "Guinée-Bissau": "GW"}

#: Maturités de lecture des courbes (années) et leurs libellés.
TENORS = (0.25, 0.5, 1.0, 2.0, 3.0, 5.0, 7.0, 10.0)
#: Maturités clés des sensibilités : la grille de lecture, prolongée à 15 ans.
TENORS_RISQUE = (0.25, 0.5, 1.0, 2.0, 3.0, 5.0, 7.0, 10.0, 15.0)
LIBELLES_TENORS = {1 / 12: "1 mois", 0.25: "3 mois", 0.5: "6 mois", 0.75: "9 mois", 1.0: "1 an",
                   2.0: "2 ans", 3.0: "3 ans", 4.0: "4 ans", 5.0: "5 ans", 6.0: "6 ans",
                   7.0: "7 ans", 8.0: "8 ans", 9.0: "9 ans", 10.0: "10 ans", 15.0: "15 ans"}

#: Classes de maturité résiduelle (bornes en années, borne haute exclue).
CLASSES_MATURITE = ([0, 1, 3, 5, 7, 10, float("inf")],
                    ["Moins de 1 an", "1 à 3 ans", "3 à 5 ans", "5 à 7 ans", "7 à 10 ans",
                     "Plus de 10 ans"])

#: Horizons de comparaison des courbes, en jours calendaires.
HORIZONS = {"1 semaine": 7, "1 mois": 30, "3 mois": 91, "6 mois": 182, "1 an": 365}

# --- Valorisation -----------------------------------------------------------------------------
#: Ancienneté maximale d'une transaction pour que son écart à la courbe serve à valoriser le titre.
AGE_MAX_TRANSACTION_JOURS = 180
#: Fenêtre des transactions d'un émetteur qui alimentent son écart moyen (valorisation matricielle).
FENETRE_MATRICE_JOURS = 180
#: Nombre minimal de transactions d'un émetteur pour retenir son écart moyen.
MIN_OBSERVATIONS_MATRICE = 5

# --- Liquidité --------------------------------------------------------------------------------
FENETRE_LIQUIDITE_JOURS = 365
#: Part du volume habituel d'un titre que l'on suppose pouvoir traiter sans peser sur le prix.
PARTICIPATION_LIQUIDATION = 0.25
CLASSES_LIQUIDITE = ["Liquide", "Intermédiaire", "Peu liquide", "Sans échange"]

# --- Signaux ----------------------------------------------------------------------------------
#: Variation d'une semaine : seuils propres à chaque pays et maturité, en multiples de
#: l'amplitude habituelle d'une semaine (écart-type robuste des variations non nulles sur
#: deux ans), avec un plancher pour les courbes très calmes.
SEUIL_VARIATION_MULTIPLE_ATTENTION = 2.0
SEUIL_VARIATION_MULTIPLE_ALERTE = 3.0
SEUIL_VARIATION_PLANCHER_ATTENTION_PB = 10.0
SEUIL_VARIATION_PLANCHER_ALERTE_PB = 20.0
SEUIL_VARIATION_FENETRE_JOURS = 730
SEUIL_VARIATION_OBSERVATIONS_MIN = 20
#: Seuils fixes, appliqués quand l'historique du pays est trop court.
SEUIL_VARIATION_ATTENTION_PB = 25.0
SEUIL_VARIATION_ALERTE_PB = 50.0
SEUIL_COUVERTURE_ALERTE = 1.0
SEUIL_COUVERTURE_ATTENTION = 1.2
SEUIL_CONCESSION_PB = 50.0
#: Courbe strictement inchangée : information à partir de 4 publications, attention à partir
#: de 8 (deux mois sans mise à jour faussent les variations et les médianes de la zone).
SEUIL_FIGEE_INFORMATION = 4
SEUIL_FIGEE_ATTENTION = 8
SEUIL_FRAICHEUR_JOURS = {"Marché secondaire": 10, "Marché primaire": 10, "Courbes de taux": 14,
                         "Cotations BRVM": 5}

# --- Limites de gestion par défaut (modifiables dans l'application) -----------------------------
LIMITES_DEFAUT = {
    "poids_max_emetteur": 0.35,
    "poids_max_ligne": 0.10,
    "duration_min": 1.0,
    "duration_max": 5.0,
    "maturite_max_ligne": 10.0,
    "part_min_liquide": 0.40,
    "part_max_sans_prix": 0.25,
    "var_max": 0.03,
}
