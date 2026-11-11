# -*- coding: utf-8 -*-
"""Contexte de marché : tous les chiffres de tête, calculés une fois.

La vue d'ensemble, la note quotidienne et la revue hebdomadaire racontent la même semaine.
Pour qu'elles donnent les mêmes chiffres, elles lisent toutes le dictionnaire construit ici,
plutôt que de recalculer chacune leur version.

La semaine de référence est celle de la dernière courbe publiée, du lundi au dimanche : les
courbes sortent le vendredi, les adjudications s'étalent du lundi au vendredi, et une fenêtre
glissante de sept jours couperait la semaine en deux.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from traitements import calendrier as mod_calendrier, chargement, qualite_prix

from .. import config
from . import cache, courbes_avancees as ca, marche, signaux as mod_signaux


def lundi(date) -> pd.Timestamp:
    date = pd.Timestamp(date).normalize()
    return date - pd.Timedelta(days=date.dayofweek)


# --------------------------------------------------------------------------
# Blocs
# --------------------------------------------------------------------------
def bloc_courbes(source: ca.Courbes, date) -> dict:
    variations = ca.tableau_variations(source, date)
    horizons = [c for c in variations.columns
                if c not in ("Pays", "Maturité", "Date de courbe", "Taux")]
    zone = variations.groupby("Maturité")[["Taux", *horizons]].mean()
    zone["Pays publiés"] = variations.dropna(subset=["Taux"]).groupby("Maturité")["Pays"].count()

    a_3_ans = variations[variations["Maturité"] == 3.0].set_index("Pays")
    mouvements = a_3_ans["1 semaine"].dropna()
    panel = source.panel()
    panel = panel[panel.index <= pd.Timestamp(date)]
    pentes = ca.pentes(panel)
    dernieres = pentes.sort_values("Date").groupby("Pays").tail(1).set_index("Pays")
    pente_mediane = pentes.pivot(index="Date", columns="Pays",
                                 values="Pente 2-10 ans").median(axis=1).dropna()
    return {
        "date": pd.Timestamp(date),
        "variations": variations,
        "zone": zone,
        # Séries longues, pour les courbes miniatures des indicateurs de tête.
        "serie_zone": ca.moyenne_zone(panel),
        "serie_pente_mediane": pente_mediane,
        "trois_ans": a_3_ans,
        "plus_forte_hausse": (mouvements.idxmax(), float(mouvements.max()))
        if len(mouvements) and mouvements.max() > 0.5 else None,
        "plus_forte_baisse": (mouvements.idxmin(), float(mouvements.min()))
        if len(mouvements) and mouvements.min() < -0.5 else None,
        "inchangees": [p for p in a_3_ans.index
                       if (variations[variations["Pays"] == p]["1 semaine"].abs() < 0.05).all()],
        "pentes": dernieres.reindex([p for p in config.PAYS if p in dernieres.index]),
    }


def bloc_primaire(date) -> dict:
    """Adjudications de la semaine, de la précédente, des quatre dernières et de l'année."""
    date = pd.Timestamp(date)
    detail = marche.adjudications()
    ops = marche.operations(detail)
    debut = lundi(date)
    fin = debut + pd.Timedelta(days=6)
    jour = ops["Date de l'opération"]
    semaine = ops[(jour >= debut) & (jour <= fin)]
    precedente = ops[(jour >= debut - pd.Timedelta(days=7)) & (jour < debut)]
    quatre = ops[(jour > fin - pd.Timedelta(days=28)) & (jour <= fin)]
    annee = ops[(jour.dt.year == date.year) & (jour <= fin)]
    meme_date = fin - pd.DateOffset(years=1)
    annee_precedente = ops[(jour.dt.year == date.year - 1) & (jour <= meme_date)]
    return {
        "debut": debut, "fin": fin,
        "operations": ops, "detail": detail,
        "semaine": semaine, "synthese": marche.synthese_primaire(semaine),
        "detail_semaine": detail[(detail["Date de l'opération"] >= debut)
                                 & (detail["Date de l'opération"] <= fin)],
        "precedente": marche.synthese_primaire(precedente),
        "quatre_semaines": marche.synthese_primaire(quatre),
        "annee": marche.synthese_primaire(annee),
        "annee_precedente": marche.synthese_primaire(annee_precedente),
        "derniere_date": jour.max() if len(ops) else pd.NaT,
    }


def bloc_secondaire(date) -> dict:
    date = pd.Timestamp(date)
    donnees = marche.filtrer_transactions(marche.transactions())
    debut = lundi(date)
    fin = debut + pd.Timedelta(days=6)
    jour = donnees["Date de transaction"]
    semaine = donnees[(jour >= debut) & (jour <= fin)]
    hebdo = (donnees[jour <= fin].groupby("Semaine")["Volume global (Mds FCFA)"].sum()
             .sort_index())
    precedentes = hebdo[hebdo.index < debut].tail(12)
    volume = float(semaine["Volume global (Mds FCFA)"].sum())
    atypiques = semaine[semaine["Score"] == qualite_prix.SCORE_C]
    poids = semaine["Volume global (Mds FCFA)"]
    rendement = (float(np.average(semaine["Rendement retenu"], weights=poids))
                 if len(semaine) and poids.sum() > 0 else float("nan"))
    derniere_seance = jour.max() if len(donnees) else pd.NaT
    return {
        "debut": debut, "fin": fin, "donnees": donnees,
        "semaine": semaine, "volume": volume, "lignes": int(len(semaine)),
        "titres": int(semaine["ISIN"].nunique()),
        "moyenne_12": float(precedentes.mean()) if len(precedentes) else float("nan"),
        "serie_hebdo": hebdo.tail(53),
        "rendement": rendement,
        "part_atypique": (float(atypiques["Volume global (Mds FCFA)"].sum() / volume)
                          if volume > 0 else float("nan")),
        "par_pays": (semaine.groupby("Pays")["Volume global (Mds FCFA)"].sum()
                     .sort_values(ascending=False)),
        "plus_echanges": semaine.sort_values("Volume global (Mds FCFA)",
                                             ascending=False).head(10),
        "derniere_seance": derniere_seance,
        "seance": donnees[jour == derniere_seance] if pd.notna(derniere_seance) else donnees.iloc[0:0],
    }


def bloc_agenda(date, horizon_jours: int = 14) -> dict:
    """Séances à venir. L'agenda se lit contre l'horloge : c'est le seul bloc qui ne dépend
    pas de la date de la dernière courbe."""
    agenda = mod_calendrier.agenda()
    proches = agenda[agenda["Jours restants"] <= horizon_jours]
    annoncees = proches[proches["État attendu"] == mod_calendrier.ETAT_ANNONCEE]
    return {
        "tout": agenda, "prochaines": proches, "nombre": int(len(proches)),
        "enveloppe": float(proches["Enveloppe (Mds FCFA)"].sum()),
        "enveloppe_annoncee": float(annoncees["Enveloppe (Mds FCFA)"].sum()),
        "horizon_jours": horizon_jours,
    }


def bloc_benchmark() -> dict:
    serie = chargement.benchmark()
    if serie.empty:
        return {}
    serie = serie.sort_values("Date").reset_index(drop=True)
    fin = serie.iloc[-1]
    colonne = "Indice obligataire (30/70)"

    def _depuis(date_limite) -> float:
        avant = serie[serie["Date"] <= date_limite]
        return float(fin[colonne] / avant.iloc[-1][colonne] - 1) if len(avant) else float("nan")

    date_fin = fin["Date"]
    return {
        "date": date_fin, "niveau": float(fin[colonne]),
        "mois": float(fin["Rendement obligataire"]),
        "annee": _depuis(pd.Timestamp(date_fin.year - 1, 12, 31)),
        "douze_mois": _depuis(date_fin - pd.DateOffset(years=1)),
        "cote": float(fin["Indice coté"]), "non_cote": float(fin["Indice non coté"]),
        "serie": serie,
    }


# --------------------------------------------------------------------------
# Cotations BRVM au jour le jour
# --------------------------------------------------------------------------
def _nombre(valeur) -> float:
    if valeur is None or (isinstance(valeur, float) and np.isnan(valeur)):
        return np.nan
    try:
        return float(str(valeur).replace(" ", "").replace(" ", "").replace(" ", "")
                     .replace(",", "."))
    except ValueError:
        return np.nan


@cache.memoriser("brvm_seances")
def cotations_brvm() -> pd.DataFrame:
    """Cours des obligations cotées, séance par séance, depuis les archives quotidiennes.

    ``data/_bi/brvm_obligations.csv`` ne garde que la dernière séance ; les archives du
    dépôt permettent de comparer deux séances et de repérer les lignes qui ont bougé.
    """
    dossier = config.RACINE / "data" / "brvm" / "obligations" / "archives"
    blocs = []
    for chemin in sorted(dossier.glob("obligations_brvm_*.xlsx")):
        try:
            feuille = pd.read_excel(chemin, sheet_name=0, dtype=str)
        except Exception:
            continue
        if "Code obligation" not in feuille.columns:
            continue
        blocs.append(pd.DataFrame({
            "Date": pd.to_datetime(chemin.stem.rsplit("_", 1)[-1], errors="coerce"),
            "Code": feuille["Code obligation"], "Nom": feuille.get("Nom"),
            "Cours": feuille.get("Cours du jour en valeur", pd.Series(dtype=str)).map(_nombre),
            "Coupon couru": feuille.get("Coupon Couru", pd.Series(dtype=str)).map(_nombre),
        }))
    if not blocs:
        return pd.DataFrame(columns=["Date", "Code", "Nom", "Cours", "Coupon couru"])
    return pd.concat(blocs, ignore_index=True).dropna(subset=["Date", "Code"])


def bloc_brvm() -> dict:
    """Dernière séance BRVM comparée à la précédente : lignes cotées, lignes qui ont bougé."""
    cours = cotations_brvm()
    if cours.empty:
        return {}
    dates = sorted(cours["Date"].unique())
    derniere = pd.Timestamp(dates[-1])
    seance = cours[cours["Date"] == derniere].set_index("Code")
    sortie = {"date": derniere, "lignes": int(len(seance)), "seances_archivees": len(dates),
              "mouvements": pd.DataFrame()}
    if len(dates) > 1:
        veille = pd.Timestamp(dates[-2])
        precedent = cours[cours["Date"] == veille].set_index("Code")["Cours"]
        compare = seance.assign(**{"Cours précédent": precedent})
        compare["Variation"] = compare["Cours"] / compare["Cours précédent"] - 1
        bouge = compare[compare["Variation"].abs() > 1e-9].sort_values(
            "Variation", key=np.abs, ascending=False)
        sortie.update({"veille": veille, "mouvements": bouge.reset_index(),
                       "lignes_en_mouvement": int(len(bouge))})
    return sortie


# --------------------------------------------------------------------------
# Contexte complet
# --------------------------------------------------------------------------
def contexte(date=None) -> dict:
    """Tout ce dont une page de synthèse ou un rapport a besoin, à la date demandée
    (par défaut la dernière courbe publiée)."""
    source = ca.courbes()
    date = pd.Timestamp(date) if date is not None else marche.date_de_reference()
    courbes_ = bloc_courbes(source, date)
    primaire = bloc_primaire(date)
    secondaire = bloc_secondaire(date)
    agenda = bloc_agenda(date)
    table = marche.titres()
    tombees = marche.tombees(table, pd.Timestamp.today().normalize())
    tombees_30j = tombees[tombees["Échéance"]
                          <= pd.Timestamp.today().normalize() + pd.Timedelta(days=30)]

    liste = []
    liste += mod_signaux.signaux_courbes(source, courbes_["variations"], date)
    liste += mod_signaux.signaux_primaire(primaire["semaine"])
    liste += mod_signaux.signaux_secondaire(secondaire["volume"], secondaire["moyenne_12"],
                                            secondaire["part_atypique"], secondaire["lignes"])
    liste += mod_signaux.signaux_calendrier(agenda["tout"], tombees_30j)
    liste += mod_signaux.signaux_donnees()
    liste += mod_signaux.signaux_courbes_figees()
    return {
        "date": date, "semaine": (lundi(date), lundi(date) + pd.Timedelta(days=6)),
        "fraicheur": chargement.fraicheur(),
        "courbes": courbes_, "primaire": primaire, "secondaire": secondaire,
        "agenda": agenda, "benchmark": bloc_benchmark(), "brvm": bloc_brvm(),
        "tombees": tombees, "tombees_30j": tombees_30j,
        "signaux": mod_signaux.trier(liste),
    }
