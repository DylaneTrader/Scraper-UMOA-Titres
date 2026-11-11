# -*- coding: utf-8 -*-
"""Attribution de performance : d'où vient le résultat d'un portefeuille entre deux dates.

Le portefeuille est supposé détenu sans mouvement sur la période. Son résultat se décompose
en quatre effets qui s'additionnent exactement :

    Portage        ce que rapporte le rendement d'achat pendant la période ;
    Roulement      le gain d'un titre qui vieillit sur une courbe restée telle quelle ;
    Taux de zone   l'effet du mouvement moyen des courbes souveraines de l'UMOA ;
    Écart pays     l'effet du mouvement propre à la courbe de chaque émetteur.

Chaque effet est une revalorisation complète, pas une approximation par la duration : on
passe de la valeur initiale à la valeur finale en changeant une seule chose à la fois, dans
cet ordre (la date, puis la zone, puis le pays). L'écart à la courbe de chaque titre est tenu
constant, ce qui est la limite de l'exercice : la source ne donne pas de prix quotidien par
titre, donc pas d'effet de sélection mesurable.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .. import config
from . import valorisation as val
from .courbes_avancees import Courbes, courbes, variation_zone

EFFETS = ["Portage", "Roulement", "Taux de zone", "Écart pays"]


def attribuer(table: pd.DataFrame, colonne_nominal: str, debut, fin,
              source: Courbes | None = None) -> pd.DataFrame:
    """Décompose le résultat de chaque ligne entre `debut` et `fin`.

    `table` est une table valorisée (portefeuille ou univers) : elle porte les
    caractéristiques des titres, l'écart retenu et le nominal détenu à sa date de
    valorisation. Les titres émis après `debut` ou échus avant sont écartés et comptés dans
    ``attrs["ecartes"]``.

    Colonnes rendues, dans l'unité du nominal : Valeur initiale, les quatre effets, Flux
    perçus, Valeur finale, Résultat, puis Rendement (Résultat / Valeur initiale).
    """
    source = source or courbes()
    debut, fin = pd.Timestamp(debut).normalize(), pd.Timestamp(fin).normalize()
    vide = pd.DataFrame(columns=["ISIN", "Pays", "Valeur initiale", *EFFETS, "Flux perçus",
                                 "Valeur finale", "Résultat", "Rendement"])
    vide.attrs["ecartes"] = 0
    if table is None or table.empty or fin <= debut:
        return vide

    presents = (table["Échéance"] > debut) & (table["Jouissance"].isna()
                                              | (table["Jouissance"] <= debut))
    presents &= table["Prix total"].notna() & (table[colonne_nominal] > 0)
    retenus = table[presents].reset_index(drop=True)
    if retenus.empty:
        vide.attrs["ecartes"] = int(len(table))
        return vide

    titres = [val.caracteristiques(l.Échéance, l.Coupon, l.Jouissance, l.Mode, l.Différé, l.ISIN)
              for l in retenus[["ISIN", "Échéance", "Coupon", "Jouissance", "Mode",
                                "Différé"]].itertuples(index=False)]
    pays = retenus["Pays"].to_numpy(dtype=object)
    ecart = retenus["Écart retenu (pb)"].to_numpy(float) / 10_000

    # Le nominal détenu est exprimé à la date de valorisation de la table : on remonte au
    # nominal d'origine pour suivre correctement un amortissable d'une date à l'autre.
    reference = pd.Timestamp(retenus["Date de valorisation"].iloc[0])
    residuel_reference = val.construire_grille(titres, reference).residuel
    origine = retenus[colonne_nominal].to_numpy(float) / np.where(residuel_reference > 0,
                                                                  residuel_reference, np.nan)

    initiale = val.construire_grille(titres, debut)
    finale = val.construire_grille(titres, fin)
    courbe_debut = source.matrice(pays, debut, initiale.temps)
    prix_debut = val.prix_sur_courbe(initiale, courbe_debut, ecart)
    valeur_debut = origine * initiale.residuel * prix_debut

    # Courbe de début lue aux maturités de fin : rien n'a bougé, le titre a seulement vieilli.
    inchangee = source.matrice(pays, debut, finale.temps)
    nominal_fin = origine * finale.residuel
    valeur_inchangee = nominal_fin * np.nan_to_num(
        val.prix_sur_courbe(finale, inchangee, ecart))
    zone = val.choc_par_flux(finale.temps, pays, {
        "*": (config.TENORS_RISQUE, variation_zone(source, debut, fin))})
    valeur_zone = nominal_fin * np.nan_to_num(
        val.prix_sur_courbe(finale, inchangee, ecart, zone))
    courbe_fin = source.matrice(pays, fin, finale.temps)
    valeur_fin = nominal_fin * np.nan_to_num(val.prix_sur_courbe(finale, courbe_fin, ecart))

    # Flux tombés dans la période, par unité de nominal d'origine.
    percus = np.zeros(len(titres))
    for i, titre in enumerate(titres):
        jours, interets, amortissements = val.plan(titre, debut)
        dans = (jours > np.datetime64(debut, "D")) & (jours <= np.datetime64(fin, "D"))
        percus[i] = (interets[dans] + amortissements[dans]).sum()
    flux = origine * percus

    duree = (fin - debut).days / val.BASE
    rendement_debut = val.rendement_actuariel(initiale, prix_debut)
    portage = valeur_debut * ((1 + rendement_debut) ** duree - 1)
    temps = valeur_inchangee + flux - valeur_debut

    resultat = pd.DataFrame({
        "ISIN": retenus["ISIN"], "Pays": pays,
        "Classe de maturité": retenus["Classe de maturité"],
        "Valeur initiale": valeur_debut,
        "Portage": portage,
        "Roulement": temps - portage,
        "Taux de zone": valeur_zone - valeur_inchangee,
        "Écart pays": valeur_fin - valeur_zone,
        "Flux perçus": flux,
        "Valeur finale": valeur_fin,
    })
    resultat["Résultat"] = resultat["Valeur finale"] + resultat["Flux perçus"] \
        - resultat["Valeur initiale"]
    resultat["Rendement"] = resultat["Résultat"] / resultat["Valeur initiale"]
    resultat = resultat[np.isfinite(resultat["Valeur initiale"])
                        & (resultat["Valeur initiale"] > 0)].reset_index(drop=True)
    resultat.attrs["ecartes"] = int(len(table) - len(resultat))
    resultat.attrs["debut"], resultat.attrs["fin"] = debut, fin
    return resultat


def synthese(detail: pd.DataFrame) -> dict:
    """Effets agrégés, en montant et en part de la valeur initiale."""
    if detail.empty:
        return {}
    initiale = float(detail["Valeur initiale"].sum())
    sortie = {"Valeur initiale": initiale, "Résultat": float(detail["Résultat"].sum()),
              "Rendement": float(detail["Résultat"].sum() / initiale) if initiale else np.nan,
              "Lignes": int(len(detail))}
    for effet in EFFETS:
        sortie[effet] = float(detail[effet].sum())
        sortie[f"{effet} (part)"] = float(detail[effet].sum() / initiale) if initiale else np.nan
    return sortie


def par_modalite(detail: pd.DataFrame, cle: str = "Pays") -> pd.DataFrame:
    """Effets par émetteur ou par classe de maturité, en part de la valeur initiale totale.

    Rapportés à la valeur du portefeuille entier : les contributions d'une colonne somment à
    l'effet global, ce qui permet de lire qui a fait la performance.
    """
    if detail.empty or cle not in detail.columns:
        return pd.DataFrame(columns=[cle, "Poids initial", *EFFETS, "Contribution"])
    total = detail["Valeur initiale"].sum()
    agrege = detail.groupby(cle, observed=True)[["Valeur initiale", *EFFETS, "Résultat"]].sum()
    sortie = pd.DataFrame({"Poids initial": agrege["Valeur initiale"] / total})
    for effet in EFFETS:
        sortie[effet] = agrege[effet] / total
    sortie["Contribution"] = agrege["Résultat"] / total
    sortie["Rendement propre"] = agrege["Résultat"] / agrege["Valeur initiale"]
    if cle == "Pays":
        sortie = sortie.reindex([p for p in config.PAYS if p in sortie.index])
    return sortie.reset_index()


def comparer(portefeuille: dict, reference: dict) -> pd.DataFrame:
    """Portefeuille et univers côte à côte, effet par effet, avec l'écart."""
    if not portefeuille or not reference:
        return pd.DataFrame(columns=["Effet", "Portefeuille", "Univers", "Écart"])
    lignes = []
    for effet in EFFETS:
        a, b = portefeuille[f"{effet} (part)"], reference[f"{effet} (part)"]
        lignes.append({"Effet": effet, "Portefeuille": a, "Univers": b, "Écart": a - b})
    lignes.append({"Effet": "Total", "Portefeuille": portefeuille["Rendement"],
                   "Univers": reference["Rendement"],
                   "Écart": portefeuille["Rendement"] - reference["Rendement"]})
    return pd.DataFrame(lignes)
