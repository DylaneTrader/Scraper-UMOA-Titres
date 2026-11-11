# -*- coding: utf-8 -*-
"""Impact de la politique monétaire de la BCEAO sur les titres publics de l'UMOA.

Trois lectures, de la plus directe à la plus construite :

1. **Niveaux.** Le taux directeur face aux courbes souveraines et aux rendements servis en
   adjudication : l'écart entre le rendement d'un bon à un an et le taux auquel la Banque
   Centrale prête aux banques mesure ce que les Trésors paient au-dessus du coût de la
   liquidité bancaire.
2. **Étude d'événements.** Pour chaque réunion du Comité, la variation des courbes entre la
   dernière publication qui précède la réunion et celle qui suit de une, quatre ou treize
   semaines. Les réunions de maintien servent de témoin : ce que bougent les courbes quand
   la Banque Centrale ne fait rien.
3. **Transmission.** Pour chaque maturité, le rapport entre la variation des courbes et celle
   du taux directeur sur l'ensemble des réunions qui ont changé les taux (pente d'une
   régression sans constante, nette du mouvement moyen des réunions de maintien). Elle sert
   à traduire une décision de taux en déformation de courbe, puis en perte ou gain sur un
   portefeuille, par revalorisation complète.

Limite à garder en tête, et que l'application affiche : le Comité ne change ses taux que
quelques fois par décennie. Une transmission estimée sur une dizaine de décisions dit un
ordre de grandeur, pas une loi ; les courbes bougent aussi pour d'autres raisons (besoins de
financement des Trésors, liquidité bancaire, risque souverain) qu'une réunion ne résume pas.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from traitements import politique_monetaire as pm

from .. import config
from . import formats as fmt, marche
from .courbes_avancees import Courbes, courbes, moyenne_zone, variation_zone
from .risque import HYPOTHETIQUE, TENORS, Scenario

HAUSSE, BAISSE, MAINTIEN = pm.HAUSSE, pm.BAISSE, pm.MAINTIEN
HORIZONS = {"1 semaine": 7, "4 semaines": 28, "13 semaines": 91}
TENORS_ANALYSE = (0.25, 0.5, 1.0, 2.0, 3.0, 5.0, 7.0, 10.0)


# --------------------------------------------------------------------------
# Données
# --------------------------------------------------------------------------
def decisions(date=None) -> pd.DataFrame:
    """Réunions du Comité connues à `date` (par défaut : toutes)."""
    cadre = pm.decisions()
    if date is not None and not cadre.empty:
        cadre = cadre[cadre["Date de réunion"] <= pd.Timestamp(date)]
    return cadre.reset_index(drop=True)


def changements(cadre: pd.DataFrame | None = None) -> pd.DataFrame:
    """Les seules réunions qui ont modifié le taux directeur."""
    cadre = decisions() if cadre is None else cadre
    return cadre[cadre["Décision"].isin([HAUSSE, BAISSE])].reset_index(drop=True)


def situation(cadre: pd.DataFrame | None = None) -> dict:
    """Taux en vigueur, dernière réunion, dernier changement et cycle en cours."""
    cadre = decisions() if cadre is None else cadre
    if cadre.empty:
        return {}
    derniere = cadre.iloc[-1]
    modifs = changements(cadre)
    dernier_changement = modifs.iloc[-1] if len(modifs) else None
    cycle = []
    if dernier_changement is not None:
        sens = dernier_changement["Décision"]
        for _, l in modifs.iloc[::-1].iterrows():
            if l["Décision"] != sens:
                break
            cycle.append(l)
    return {
        "Taux directeur": float(cadre["Taux directeur"].dropna().iloc[-1]),
        "Guichet de prêt marginal": float(cadre["Guichet de prêt marginal"].dropna().iloc[-1])
        if cadre["Guichet de prêt marginal"].notna().any() else np.nan,
        "Réserves obligatoires": float(cadre["Réserves obligatoires"].dropna().iloc[-1])
        if cadre["Réserves obligatoires"].notna().any() else np.nan,
        "Dernière réunion": derniere["Date de réunion"],
        "Dernière décision": derniere["Décision"],
        "Dernier changement": dernier_changement,
        "Cycle": {"Sens": cycle[0]["Décision"], "Décisions": len(cycle),
                  "Cumul (pb)": float(sum(l["Variation (pb)"] for l in cycle)),
                  "Début": cycle[-1]["Date d'effet"]} if cycle else {},
        "Réunions": int(len(cadre)), "Changements": int(len(modifs)),
        "Première réunion": cadre["Date de réunion"].min(),
    }


# --------------------------------------------------------------------------
# 1. Niveaux
# --------------------------------------------------------------------------
def niveaux(source: Courbes | None = None, tenors=(0.25, 1.0, 3.0, 5.0, 10.0),
            fin=None) -> pd.DataFrame:
    """Taux directeur, guichet de prêt marginal et taux moyens de la zone, par date de courbe."""
    source = source or courbes()
    cadre = decisions(fin)
    zone = moyenne_zone(source.panel(tenors=tenors))
    if fin is not None:
        zone = zone[zone.index <= pd.Timestamp(fin)]
    if zone.empty or cadre.empty:
        return pd.DataFrame()
    directeur = pm.serie_taux_directeur(cadre, zone.index.max())
    guichet = pm.serie_taux_directeur(cadre, zone.index.max(), "Guichet de prêt marginal")
    sortie = zone.copy()
    sortie.columns = [f"Zone {config.LIBELLES_TENORS.get(float(t), fmt.duree(t))}"
                      for t in zone.columns]
    sortie.insert(0, "Guichet de prêt marginal", guichet.reindex(zone.index).to_numpy())
    sortie.insert(0, "Taux directeur", directeur.reindex(zone.index).to_numpy())
    return sortie


def primes_sur_directeur(niveaux_: pd.DataFrame) -> pd.DataFrame:
    """Écart (pb) de chaque taux de zone au taux directeur."""
    if niveaux_.empty:
        return pd.DataFrame()
    zones = [c for c in niveaux_.columns if c.startswith("Zone ")]
    return niveaux_[zones].sub(niveaux_["Taux directeur"], axis=0) * 10_000


def adjudications_et_directeur(fin=None) -> pd.DataFrame:
    """Rendement moyen servi chaque mois en adjudication, bons et obligations séparés, face
    au taux directeur moyen du mois."""
    detail = marche.adjudications()
    cadre = decisions(fin)
    if detail.empty or cadre.empty:
        return pd.DataFrame()
    detail = detail[detail["Rendement actuariel"].notna()
                    & (detail["Montant retenu (Mds FCFA)"] > 0)].copy()
    if fin is not None:
        detail = detail[detail["Date de l'opération"] <= pd.Timestamp(fin)]
    detail["Segment"] = np.where(detail["Maturité (années)"] <= 1.0, "Bons (1 an au plus)",
                                 "Obligations (plus d'un an)")
    detail["Mois"] = detail["Date de l'opération"].dt.to_period("M").dt.to_timestamp()
    detail["_p"] = detail["Rendement actuariel"] * detail["Montant retenu (Mds FCFA)"]
    agrege = detail.groupby(["Mois", "Segment"]).agg(_p=("_p", "sum"),
                                                     _m=("Montant retenu (Mds FCFA)", "sum"))
    mensuel = (agrege["_p"] / agrege["_m"]).unstack("Segment")
    directeur = pm.serie_taux_directeur(cadre, mensuel.index.max() + pd.offsets.MonthEnd(0))
    mensuel.insert(0, "Taux directeur",
                   directeur.resample("MS").mean().reindex(mensuel.index).to_numpy())
    return mensuel


# --------------------------------------------------------------------------
# 2. Étude d'événements
# --------------------------------------------------------------------------
def _avant(source: Courbes, date: pd.Timestamp):
    dates = source.dates()
    anterieures = dates[dates < date]
    return pd.Timestamp(anterieures.max()) if len(anterieures) else None


def _apres(source: Courbes, date: pd.Timestamp, jours: int, tolerance: int = 10):
    """Première publication au moins `jours` après la réunion (à `tolerance` jours près)."""
    dates = source.dates()
    cible = date + pd.Timedelta(days=jours)
    posterieures = dates[(dates >= cible) & (dates <= cible + pd.Timedelta(days=tolerance))]
    return pd.Timestamp(posterieures.min()) if len(posterieures) else None


def etude_evenements(source: Courbes | None = None, cadre: pd.DataFrame | None = None,
                     horizons: dict[str, int] | None = None, tenors=TENORS_ANALYSE,
                     pays: list[str] | None = None, fin=None) -> pd.DataFrame:
    """Variation des courbes autour de chaque réunion du Comité, en points de base.

    Une ligne par réunion et horizon : la référence est la dernière courbe publiée avant la
    réunion, la comparaison la première courbe publiée au moins `horizon` jours après. Une
    réunion sans courbe de part et d'autre (avant 2019, ou trop récente) est écartée.
    """
    source = source or courbes()
    cadre = decisions(fin) if cadre is None else cadre
    horizons = horizons or HORIZONS
    fin = pd.Timestamp(fin) if fin is not None else None
    lignes = []
    for _, reunion in cadre.iterrows():
        date = pd.Timestamp(reunion["Date de réunion"])
        avant = _avant(source, date)
        if avant is None or (date - avant).days > 21:
            continue
        for libelle, jours in horizons.items():
            apres = _apres(source, date, jours)
            if apres is None or (fin is not None and apres > fin):
                continue
            variation = variation_zone(source, avant, apres, tenors, pays) * 10_000
            ligne = {"Date de réunion": date, "Décision": reunion["Décision"],
                     "Variation du taux directeur (pb)": reunion["Variation (pb)"]
                     if reunion["Décision"] in (HAUSSE, BAISSE) else 0.0,
                     "Horizon": libelle, "Jours": jours, "Courbe avant": avant,
                     "Courbe après": apres}
            ligne.update({float(t): v for t, v in zip(tenors, variation)})
            lignes.append(ligne)
    return pd.DataFrame(lignes)


def reponse_moyenne(etude: pd.DataFrame, horizon: str) -> pd.DataFrame:
    """Variation moyenne des courbes par type de décision, à un horizon (pb)."""
    if etude.empty:
        return pd.DataFrame()
    bloc = etude[etude["Horizon"] == horizon]
    tenors = [c for c in bloc.columns if isinstance(c, float)]
    moyenne = bloc.groupby("Décision")[tenors].mean()
    moyenne.insert(0, "Réunions", bloc.groupby("Décision").size())
    return moyenne.reindex([d for d in (HAUSSE, MAINTIEN, BAISSE) if d in moyenne.index])


def transmission(etude: pd.DataFrame) -> pd.DataFrame:
    """Part d'une variation du taux directeur retrouvée dans les courbes, par maturité et
    par horizon.

    Pente sans constante de la variation des courbes, nette du mouvement moyen des réunions
    de maintien au même horizon, sur la variation du taux directeur, réunions de changement
    seules. 1 : la courbe suit le taux directeur point pour point ; 0 : elle n'en tient pas
    compte. L'écart-type de la pente et le nombre de décisions accompagnent chaque valeur.
    """
    if etude.empty:
        return pd.DataFrame()
    tenors = [c for c in etude.columns if isinstance(c, float)]
    lignes = []
    for horizon, bloc in etude.groupby("Horizon", sort=False):
        temoin = bloc[bloc["Décision"] == MAINTIEN][tenors].mean().fillna(0.0)
        actifs = bloc[bloc["Décision"].isin([HAUSSE, BAISSE])]
        x = actifs["Variation du taux directeur (pb)"].to_numpy(float)
        for t in tenors:
            y = actifs[t].to_numpy(float) - temoin[t]
            valides = np.isfinite(x) & np.isfinite(y)
            n = int(valides.sum())
            if n == 0 or not np.any(x[valides]):
                beta, erreur = np.nan, np.nan
            else:
                xv, yv = x[valides], y[valides]
                beta = float(np.sum(xv * yv) / np.sum(xv ** 2))
                residus = yv - beta * xv
                erreur = (float(np.sqrt(np.sum(residus ** 2) / (n - 1) / np.sum(xv ** 2)))
                          if n > 1 else np.nan)
            lignes.append({"Horizon": horizon, "Maturité": t, "Transmission": beta,
                           "Écart-type": erreur, "Décisions": n,
                           "Mouvement des maintiens (pb)": float(temoin[t])})
    return pd.DataFrame(lignes)


# --------------------------------------------------------------------------
# 3. Impact sur un portefeuille
# --------------------------------------------------------------------------
def scenario_decision(variation_pb: float, transmission_: pd.DataFrame, horizon: str
                      ) -> Scenario | None:
    """Déformation de courbe attendue après une variation du taux directeur.

    Chaque maturité bouge de `variation_pb` × sa transmission estimée à l'horizon choisi ;
    au-delà de la dernière maturité estimée, la courbe reprend sa valeur. Les transmissions
    non estimables (aucune décision) comptent pour zéro.
    """
    bloc = transmission_[transmission_["Horizon"] == horizon]
    if bloc.empty:
        return None
    maturites = bloc["Maturité"].to_numpy(float)
    coefficients = np.nan_to_num(bloc["Transmission"].to_numpy(float))
    chocs = np.interp(np.asarray(TENORS), maturites, coefficients) * variation_pb / 10_000
    sens = "Hausse" if variation_pb > 0 else "Baisse"
    return Scenario(
        f"{sens} de {abs(variation_pb):g} pb du taux directeur ({horizon})", HYPOTHETIQUE,
        f"Courbes déformées selon la transmission observée à {horizon} après les décisions "
        "du Comité de Politique Monétaire depuis 2019.",
        {"*": (TENORS, tuple(chocs))})


def chocs_scenario(scenario: Scenario, tenors=TENORS_ANALYSE) -> pd.Series:
    """Choc appliqué à chaque maturité, en points de base, pour l'affichage."""
    return pd.Series([scenario.choc_pb("*", t) for t in tenors], index=list(tenors))


# --------------------------------------------------------------------------
# Lectures
# --------------------------------------------------------------------------
def lire_situation(etat: dict) -> str:
    if not etat:
        return "Aucune décision de politique monétaire archivée."
    phrase = (f"Le principal taux directeur de la BCEAO est à "
              f"{fmt.pourcent(etat['Taux directeur'])} et le guichet de prêt marginal à "
              f"{fmt.pourcent(etat['Guichet de prêt marginal'])}. Dernière réunion du Comité "
              f"le {fmt.date_courte(etat['Dernière réunion'])} : "
              f"{etat['Dernière décision'].lower() or 'décision non lue'}.")
    changement = etat["Dernier changement"]
    if changement is not None:
        effet = changement["Date d'effet"]
        phrase += (f" Dernier changement : {changement['Décision'].lower()} de "
                   f"{fmt.nombre(abs(changement['Variation (pb)']), 0)} pb, effective le "
                   f"{fmt.date_courte(effet)}.")
    cycle = etat.get("Cycle") or {}
    if cycle.get("Décisions", 0) > 1:
        phrase += (f" Le cycle de {cycle['Sens'].lower()} en cours compte "
                   f"{cycle['Décisions']} décisions pour {fmt.points_base(cycle['Cumul (pb)'])} "
                   f"depuis le {fmt.date_courte(cycle['Début'])}.")
    return phrase


def lire_transmission(table: pd.DataFrame, horizon: str) -> str:
    bloc = table[(table["Horizon"] == horizon) & table["Transmission"].notna()]
    if bloc.empty:
        return "Pas assez de décisions de taux couvertes par les courbes pour estimer la " \
               "transmission."
    court = bloc[bloc["Maturité"] <= 1.0]
    long_ = bloc[bloc["Maturité"] >= 5.0]
    n = int(bloc["Décisions"].max())
    phrase = (f"À {horizon}, sur {fmt.pluriel(n, 'décision')} de taux couvertes par les "
              f"courbes, une hausse de 100 pb du taux directeur s'est accompagnée en moyenne "
              f"de {fmt.points_base(court['Transmission'].mean() * 100)} sur les maturités "
              f"d'un an au plus")
    if len(long_):
        phrase += f" et de {fmt.points_base(long_['Transmission'].mean() * 100)} à cinq ans " \
                  "et au-delà"
    incertitude = float(court["Écart-type"].mean() * 100)
    phrase += ", net du mouvement observé après les réunions de maintien"
    if incertitude == incertitude:
        phrase += (f". L'écart-type de l'estimation sur le court terme est de "
                   f"{fmt.nombre(incertitude, 0)}{fmt.INSECABLE}pb : ")
        phrase += ("l'ordre de grandeur est assez net." if incertitude < 0.5 * abs(
            court["Transmission"].mean() * 100) else "la mesure est fragile, d'autres "
                   "facteurs ont fait bouger les courbes dans les mêmes semaines.")
        return phrase
    return phrase + "."


def lire_primes(primes: pd.DataFrame) -> str:
    if primes.empty:
        return ""
    derniere = primes.dropna(how="all").iloc[-1]
    if "Zone 1 an" not in primes.columns:
        return ""
    colonne = "Zone 1 an"
    historique = primes[colonne].dropna()
    rang = float((historique <= derniere[colonne]).mean() * 100)
    ecart = float(derniere[colonne])
    position = "au-dessus" if ecart >= 0 else "au-dessous"
    return (f"Le taux moyen de la zone à un an se situe à "
            f"{fmt.nombre(abs(ecart), 0)}{fmt.INSECABLE}pb {position} du taux directeur ; "
            f"l'écart est supérieur ou égal à celui de {fmt.nombre(rang, 0)} % des semaines "
            f"observées depuis {historique.index.min().year}.")


def lire_politique(bloc: dict) -> str:
    """Le paragraphe des rapports : taux en vigueur, dernière décision, inflation, taux réel
    et écart des titres à un an au taux directeur."""
    if not bloc:
        return ""
    phrase = lire_situation(bloc)
    inflation = bloc.get("Inflation")
    if inflation is not None and inflation == inflation:
        reel, mois = bloc["Taux réel"], bloc["Mois de l'inflation"]
        lecture = (", une politique restrictive" if reel > 0.01
                   else ", une politique accommodante" if reel < 0 else "")
        phrase += (f" L'inflation de l'Union est de {fmt.pourcent(inflation, 1)} sur un an en "
                   f"{fmt.mois_annee(mois)} : le taux directeur réel ressort à "
                   f"{fmt.pourcent(reel, 1, signe=True)}{lecture}.")
    ecart = bloc.get("Écart zone 1 an (pb)")
    if ecart is not None and ecart == ecart:
        phrase += (f" Les titres à un an rapportent en moyenne {fmt.pourcent(bloc['Zone 1 an'])}, "
                   f"soit {fmt.nombre(ecart, 0)}{fmt.INSECABLE}pb au-dessus du taux directeur.")
    return phrase
