# -*- coding: utf-8 -*-
"""Risque de taux d'un livre : scénarios, tests de résistance et valeur en risque.

``traitements/risque.py`` applique un choc à la duration de chaque titre (approximation
d'ordre 2). Ici le livre est **revalorisé** : chaque déformation de courbe est ramenée à
chaque flux, puis tous les prix sont recalculés. Trois conséquences :

  * un choc peut avoir n'importe quelle forme (parallèle, pente, un seul pays) sans
    hypothèse supplémentaire ;
  * le résultat se décompose exactement par émetteur, chaque titre ne dépendant que de la
    courbe de son Trésor ;
  * la valeur en risque est historique : on rejoue sur le livre d'aujourd'hui les variations
    de courbe réellement observées depuis 2019, pays par pays, sans supposer de loi.

Limite à garder en tête, et que l'application affiche : les courbes publiées restent
inchangées d'une semaine à l'autre dans 36 % à 77 % des cas selon l'émetteur. Une courbe
figée n'est pas un marché calme, et la valeur en risque à une semaine en est sous-estimée ;
l'horizon d'un mois y est moins sensible.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .. import config
from . import formats as fmt
from .courbes_avancees import Courbes, courbes, variation_zone
from .portefeuille import Livre

TENORS = config.TENORS_RISQUE
HYPOTHETIQUE, HISTORIQUE = "Hypothétique", "Historique"


@dataclass(frozen=True)
class Scenario:
    """Une déformation de courbe : par pays (ou « * » pour tous), des variations en décimal
    aux maturités clés."""

    nom: str
    famille: str
    description: str
    chocs: dict = field(default_factory=dict, hash=False, compare=False)

    def choc_pb(self, pays: str, maturite: float) -> float:
        """Variation appliquée à un pays à une maturité, en points de base."""
        choc = self.chocs.get(pays, self.chocs.get("*"))
        if choc is None:
            return 0.0
        return float(np.interp(maturite, choc[0], np.nan_to_num(choc[1])) * 10_000)


# --------------------------------------------------------------------------
# Scénarios hypothétiques
# --------------------------------------------------------------------------
def _uniforme(pb_par_tenor) -> dict:
    return {"*": (TENORS, tuple(np.asarray(pb_par_tenor, dtype=float) / 10_000))}


def parallele(pb: float) -> Scenario:
    sens = "Hausse" if pb > 0 else "Baisse"
    return Scenario(f"{sens} parallèle de {abs(pb):g} pb", HYPOTHETIQUE,
                    f"Toutes les courbes se déplacent de {fmt.points_base(pb)} à toutes les "
                    "maturités.", _uniforme([pb] * len(TENORS)))


def rotation(court_pb: float, long_pb: float, nom: str | None = None) -> Scenario:
    """Rotation de la courbe : `court_pb` à 3 mois, `long_pb` à 10 ans et au-delà, variation
    linéaire entre les deux."""
    tenors = np.asarray(TENORS)
    valeurs = np.interp(tenors, [0.25, 10.0], [court_pb, long_pb])
    libelle = nom or ("Pentification" if long_pb > court_pb else "Aplatissement")
    return Scenario(libelle, HYPOTHETIQUE,
                    f"{fmt.points_base(court_pb)} à 3 mois, {fmt.points_base(long_pb)} à 10 ans "
                    "et au-delà, variation linéaire entre les deux.", _uniforme(valeurs))


def tension_monetaire(pb: float = 150.0) -> Scenario:
    """Hausse concentrée sur le court terme, qui s'éteint à 5 ans."""
    tenors = np.asarray(TENORS)
    valeurs = np.interp(tenors, [1.0, 5.0], [pb, 0.0])
    return Scenario("Tension sur le court terme", HYPOTHETIQUE,
                    f"{fmt.points_base(pb)} jusqu'à 1 an, effet décroissant jusqu'à s'annuler "
                    "à 5 ans : resserrement de la liquidité bancaire.", _uniforme(valeurs))


def choc_emetteur(pays: str, pb: float = 200.0, contagion_pb: float = 25.0) -> Scenario:
    """Écartement d'un émetteur, avec une contagion limitée aux autres."""
    chocs = {"*": (TENORS, tuple([contagion_pb / 10_000] * len(TENORS))),
             pays: (TENORS, tuple([pb / 10_000] * len(TENORS)))}
    return Scenario(f"Tension sur {pays}", HYPOTHETIQUE,
                    f"{fmt.points_base(pb)} sur la courbe de {pays}, "
                    f"{fmt.points_base(contagion_pb)} sur celles des autres émetteurs.", chocs)


def personnalise(parallele_pb: float = 0.0, court_pb: float = 0.0, long_pb: float = 0.0,
                 pays: str | None = None, pays_pb: float = 0.0) -> Scenario:
    """Scénario composé à la main : translation, rotation et choc propre à un émetteur."""
    tenors = np.asarray(TENORS)
    base = parallele_pb + np.interp(tenors, [0.25, 10.0], [court_pb, long_pb])
    chocs = {"*": (TENORS, tuple(base / 10_000))}
    if pays and pays_pb:
        chocs[pays] = (TENORS, tuple((base + pays_pb) / 10_000))
    return Scenario("Scénario personnalisé", HYPOTHETIQUE, "Paramètres choisis à l'écran.", chocs)


# --------------------------------------------------------------------------
# Scénarios historiques
# --------------------------------------------------------------------------
def historique(source: Courbes, debut, fin, nom: str | None = None,
               description: str | None = None) -> Scenario:
    """Rejoue la variation de chaque courbe entre deux dates."""
    debut, fin = pd.Timestamp(debut), pd.Timestamp(fin)
    chocs = {pays: (TENORS, tuple(source.variation(pays, debut, fin, TENORS)))
             for pays in source.pays}
    return Scenario(nom or f"Du {fmt.date_courte(debut)} au {fmt.date_courte(fin)}", HISTORIQUE,
                    description or (f"Variation de chaque courbe souveraine entre le "
                                    f"{fmt.date_courte(debut)} et le {fmt.date_courte(fin)}."),
                    chocs)


def episodes_marquants(source: Courbes, tenor: float = 3.0) -> list[dict]:
    """Fenêtres historiques où le taux moyen de la zone a le plus bougé.

    Choisies par le calcul et non par un récit : la plus forte hausse et la plus forte
    baisse du taux moyen à 3 ans, sur trois mois et sur un an. Chaque fenêtre est désignée
    par ses dates, que l'utilisateur peut rapprocher de ce qu'il sait de la période.
    """
    panel = source.panel(tenors=(tenor,))
    if panel.empty:
        return []
    moyenne = panel.mean(axis=1).dropna()
    episodes = []
    for libelle, jours in (("trois mois", 91), ("un an", 365)):
        dates = moyenne.index
        variations = []
        for fin in dates:
            avant = dates[dates <= fin - pd.Timedelta(days=jours)]
            if len(avant) and (fin - avant[-1]).days <= jours + 28:
                variations.append((avant[-1], fin, moyenne[fin] - moyenne[avant[-1]]))
        if not variations:
            continue
        hausse = max(variations, key=lambda v: v[2])
        baisse = min(variations, key=lambda v: v[2])
        episodes.append({"Nom": f"Plus forte hausse sur {libelle}", "Début": hausse[0],
                         "Fin": hausse[1], "Variation moyenne (pb)": hausse[2] * 10_000})
        episodes.append({"Nom": f"Plus forte baisse sur {libelle}", "Début": baisse[0],
                         "Fin": baisse[1], "Variation moyenne (pb)": baisse[2] * 10_000})
    return episodes


def bibliotheque(source: Courbes | None = None, premier_emetteur: str | None = None
                 ) -> list[Scenario]:
    """Jeu de scénarios proposé par défaut : sept hypothétiques, quatre historiques."""
    source = source or courbes()
    scenarios = [parallele(50), parallele(100), parallele(200), parallele(-100),
                 rotation(-50, 50), rotation(50, -50), tension_monetaire()]
    if premier_emetteur:
        scenarios.append(choc_emetteur(premier_emetteur))
    for episode in episodes_marquants(source):
        scenarios.append(historique(
            source, episode["Début"], episode["Fin"],
            nom=f"{episode['Nom']} ({episode['Début']:%m/%Y} à {episode['Fin']:%m/%Y})",
            description=(f"Variation de chaque courbe entre le "
                         f"{fmt.date_courte(episode['Début'])} et le "
                         f"{fmt.date_courte(episode['Fin'])} ; taux moyen de la zone à 3 ans : "
                         f"{fmt.points_base(episode['Variation moyenne (pb)'])}.")))
    return scenarios


# --------------------------------------------------------------------------
# Application d'un scénario
# --------------------------------------------------------------------------
def appliquer(livre: Livre, scenario: Scenario) -> pd.DataFrame:
    """Résultat d'un scénario ligne à ligne : choc à la vie moyenne, variation de prix, gain."""
    prix = livre.prix_choque(scenario.chocs)
    table = livre.table[["ISIN", "Pays", "Classe de maturité"]].copy()
    table["Choc (pb)"] = [scenario.choc_pb(pays, vie)
                          for pays, vie in zip(livre.pays, livre.grille.vie_moyenne)]
    table["Valeur"] = livre.valeurs
    table["Variation"] = prix / livre.prix - 1
    table["Résultat"] = livre.nominal * (prix - livre.prix)
    return table


def tableau_scenarios(livre: Livre, scenarios: list[Scenario]) -> pd.DataFrame:
    """Résultat du livre sous chaque scénario, au total et par émetteur."""
    lignes = []
    for scenario in scenarios:
        resultat = livre.resultat(scenario.chocs)
        ligne = {"Scénario": scenario.nom, "Famille": scenario.famille,
                 "Description": scenario.description,
                 "Résultat": float(np.nansum(resultat)),
                 "Variation": float(np.nansum(resultat) / livre.valeur) if livre.valeur else np.nan}
        par_pays = pd.Series(resultat).groupby(livre.pays).sum()
        ligne.update({pays: float(par_pays.get(pays, 0.0)) for pays in config.PAYS
                      if pays in par_pays.index})
        lignes.append(ligne)
    return pd.DataFrame(lignes)


# --------------------------------------------------------------------------
# Simulation historique et valeur en risque
# --------------------------------------------------------------------------
def simulation_historique(livre: Livre, source: Courbes | None = None, horizon_jours: int = 7,
                          tolerance_jours: int = 21) -> pd.DataFrame:
    """Rejoue sur le livre d'aujourd'hui chaque variation de courbe observée sur l'horizon.

    Une ligne par date de fin de fenêtre : le résultat par émetteur et le total, dans l'unité
    du livre. Une fenêtre n'est retenue que si une courbe existe à moins de
    `tolerance_jours` jours de son début théorique : au-delà, la variation porterait sur une
    durée nettement plus longue que l'horizon.
    """
    source = source or courbes()
    dates = source.dates()
    pays_du_livre = [p for p in config.PAYS if p in set(livre.pays)]
    lignes, index = [], []
    for fin in dates:
        cible = fin - pd.Timedelta(days=horizon_jours)
        avant = dates[dates <= cible]
        if not len(avant) or (cible - avant[-1]).days > tolerance_jours:
            continue
        debut = avant[-1]
        chocs = {pays: (TENORS, source.variation(pays, debut, fin, TENORS))
                 for pays in pays_du_livre}
        resultat = pd.Series(livre.resultat(chocs)).groupby(livre.pays).sum()
        ligne = {pays: float(resultat.get(pays, 0.0)) for pays in pays_du_livre}
        ligne["Total"] = float(sum(ligne.values()))
        ligne["Début"] = debut
        lignes.append(ligne)
        index.append(fin)
    cadre = pd.DataFrame(lignes, index=pd.DatetimeIndex(index, name="Fin"))
    cadre.attrs["horizon_jours"] = horizon_jours
    return cadre


def valeur_en_risque(simulation: pd.DataFrame, valeur: float,
                     niveaux=(0.95, 0.99)) -> dict:
    """Valeur en risque et perte moyenne au-delà, lues sur la simulation historique.

    Les montants sont des pertes, donc positifs quand le livre perd. ``Perte moyenne
    au-delà`` (expected shortfall) est la moyenne des résultats pires que la valeur en
    risque : elle dit ce qu'on perd quand le seuil est franchi, ce que la valeur en risque
    seule ne dit pas.
    """
    if simulation.empty or not valeur:
        return {}
    resultats = simulation["Total"].to_numpy(float)
    sortie = {"Observations": int(len(resultats)), "Valeur": float(valeur),
              "Pire résultat": float(resultats.min()),
              "Date du pire résultat": simulation["Total"].idxmin(),
              "Meilleur résultat": float(resultats.max()),
              "Écart-type": float(resultats.std(ddof=0)),
              "Part de fenêtres sans mouvement": float((np.abs(resultats) < 1e-9 * valeur).mean())}
    for niveau in niveaux:
        seuil = float(np.quantile(resultats, 1 - niveau))
        queue = resultats[resultats <= seuil]
        cle = f"{niveau:.0%}".replace("%", " %")
        sortie[f"VaR {cle}"] = -seuil
        sortie[f"VaR {cle} (part)"] = -seuil / valeur
        sortie[f"Perte moyenne au-delà {cle}"] = -float(queue.mean()) if len(queue) else np.nan
        sortie[f"Perte moyenne au-delà {cle} (part)"] = (-float(queue.mean()) / valeur
                                                         if len(queue) else np.nan)
    return sortie


def contributions_a_la_queue(simulation: pd.DataFrame, niveau: float = 0.95) -> pd.DataFrame:
    """Ce que chaque émetteur perd en moyenne dans les pires fenêtres.

    Les contributions somment à la perte moyenne au-delà de la valeur en risque : c'est une
    décomposition exacte du risque de queue, pas une répartition au prorata.
    """
    if simulation.empty:
        return pd.DataFrame(columns=["Pays", "Contribution", "Part"])
    seuil = simulation["Total"].quantile(1 - niveau)
    queue = simulation[simulation["Total"] <= seuil]
    pays = [c for c in simulation.columns if c in config.PAYS]
    contributions = -queue[pays].mean()
    total = contributions.sum()
    return pd.DataFrame({"Pays": contributions.index, "Contribution": contributions.to_numpy(),
                         "Part": (contributions / total).to_numpy() if total else np.nan})


def ecart_de_suivi(simulation: pd.DataFrame, valeur: float, simulation_reference: pd.DataFrame,
                   valeur_reference: float) -> dict:
    """Dispersion de l'écart de performance entre le portefeuille et son univers.

    Calculée sur les mêmes fenêtres historiques, en rendement. Annualisée par la racine du
    nombre de fenêtres par an, ce qui suppose des écarts indépendants d'une fenêtre à l'autre.
    """
    communes = simulation.index.intersection(simulation_reference.index)
    if not len(communes) or not valeur or not valeur_reference:
        return {}
    ecarts = (simulation.loc[communes, "Total"] / valeur
              - simulation_reference.loc[communes, "Total"] / valeur_reference)
    horizon = simulation.attrs.get("horizon_jours", 7)
    return {"Écart de suivi (période)": float(ecarts.std(ddof=0)),
            "Écart de suivi annualisé": float(ecarts.std(ddof=0) * np.sqrt(365.0 / horizon)),
            "Pire écart": float(ecarts.min()), "Date du pire écart": ecarts.idxmin(),
            "Observations": int(len(ecarts)), "Série": ecarts}


def mouvement_zone_pb(source: Courbes, debut, fin, tenor: float = 3.0) -> float:
    """Variation moyenne des courbes de la zone à une maturité, en points de base."""
    variation = variation_zone(source, debut, fin, (tenor,))
    return float(variation[0] * 10_000) if len(variation) else float("nan")
