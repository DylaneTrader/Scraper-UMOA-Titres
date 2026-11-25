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

from traitements import (bulletin_bceao, calendrier as mod_calendrier, chargement,
                         politique_monetaire as pm, qualite_prix)

from .. import config
from . import (cache, courbes_avancees as ca, marche, politique_monetaire as pmo,
               signaux as mod_signaux)


def lundi(date) -> pd.Timestamp:
    date = pd.Timestamp(date).normalize()
    return date - pd.Timedelta(days=date.dayofweek)


# --------------------------------------------------------------------------
# Blocs
# --------------------------------------------------------------------------
def mediane_des_pays(niveaux: pd.Series, variations: pd.DataFrame) -> dict:
    """Médiane entre pays d'une grandeur exprimée en points de base, sa fourchette et la
    variation de la médiane sur chaque horizon.

    `niveaux` est indexé par pays ; `variations` a les mêmes pays en index et une colonne
    par horizon (pb). La variation sur un horizon compare deux médianes calculées sur les
    mêmes pays, ceux qui ont une valeur aux deux dates : un pays qui commence ou cesse de
    publier ne fait pas bouger la médiane à lui seul.
    """
    niveaux = niveaux.dropna()
    if niveaux.empty:
        return {}
    evolutions = {}
    for horizon in variations.columns:
        ecarts = variations[horizon].reindex(niveaux.index).dropna()
        if len(ecarts):
            communs = niveaux[ecarts.index]
            evolutions[horizon] = float(communs.median() - (communs - ecarts).median())
    return {"Médiane": float(niveaux.median()),
            "Minimum": float(niveaux.min()), "Pays minimum": niveaux.idxmin(),
            "Maximum": float(niveaux.max()), "Pays maximum": niveaux.idxmax(),
            "Pays": int(len(niveaux)), "Variations": evolutions}


def courbes_figees(source: ca.Courbes, date, minimum: int = 2) -> dict[str, int]:
    """Pays dont la courbe est strictement identique depuis au moins `minimum` publications,
    avec le nombre de publications consécutives sans mouvement, à la date donnée."""
    figees = {}
    for pays in source.pays:
        dates = source.dates(pays)
        dates = dates[dates <= pd.Timestamp(date)]
        gel = 0
        for recente, ancienne in zip(dates[::-1][:-1], dates[::-1][1:]):
            apres, avant = source.points(pays, recente), source.points(pays, ancienne)
            if (len(apres[0]) == len(avant[0]) and np.array_equal(apres[0], avant[0])
                    and np.allclose(apres[1], avant[1], atol=1e-9)):
                gel += 1
            else:
                break
        if gel >= minimum:
            figees[pays] = gel
    return figees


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
    # Taux et pente médians des pays : la médiane résiste à un émetteur très éloigné des
    # autres (Niger à 3 ans, Sénégal sur la pente), la fourchette dit l'écart entre pays.
    par_tenor = {t: variations[variations["Maturité"] == t].set_index("Pays")
                 for t in (2.0, 3.0, 10.0)}
    taux_3_ans = mediane_des_pays(par_tenor[3.0]["Taux"] * 10_000, par_tenor[3.0][horizons])
    pente_2_10 = mediane_des_pays(
        (par_tenor[10.0]["Taux"] - par_tenor[2.0]["Taux"]) * 10_000,
        par_tenor[10.0][horizons] - par_tenor[2.0][horizons])
    return {
        "date": pd.Timestamp(date),
        "variations": variations,
        "zone": zone,
        # Taux médian à 3 ans (pb) et pente 2-10 ans médiane (pb), avec leur fourchette.
        "taux_3_ans": taux_3_ans, "pente_2_10": pente_2_10,
        # Pays dont la courbe n'a pas bougé d'une publication à l'autre depuis plusieurs
        # semaines : leurs variations nulles traduisent une absence de mise à jour.
        "figees": courbes_figees(source, date),
        "trois_ans": a_3_ans,
        "plus_forte_hausse": (mouvements.idxmax(), float(mouvements.max()))
        if len(mouvements) and mouvements.max() > 0.5 else None,
        "plus_forte_baisse": (mouvements.idxmin(), float(mouvements.min()))
        if len(mouvements) and mouvements.min() < -0.5 else None,
        "inchangees": [p for p in a_3_ans.index
                       if (variations[variations["Pays"] == p]["1 semaine"].abs() < 0.05).all()],
        "pentes": dernieres.reindex([p for p in config.PAYS if p in dernieres.index]),
    }


def bloc_primaire(date, historique: bool = False) -> dict:
    """Adjudications de la semaine, de la précédente, des quatre dernières et de l'année.
    Pour un rapport passé (`historique`), la semaine s'arrête à `date`."""
    date = pd.Timestamp(date)
    detail = marche.adjudications()
    ops = marche.operations(detail)
    debut = lundi(date)
    fin = debut + pd.Timedelta(days=6)
    if historique:
        fin = min(fin, date)
        ops = ops[ops["Date de l'opération"] <= fin]
        detail = detail[detail["Date de l'opération"] <= fin]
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


def bloc_secondaire(date, historique: bool = False) -> dict:
    date = pd.Timestamp(date)
    donnees = marche.filtrer_transactions(marche.transactions())
    debut = lundi(date)
    fin = debut + pd.Timedelta(days=6)
    if historique:
        fin = min(fin, date)
        donnees = donnees[donnees["Date de transaction"] <= fin]
    jour = donnees["Date de transaction"]
    semaine = donnees[(jour >= debut) & (jour <= fin)]
    hebdo = (donnees[jour <= fin].groupby("Semaine")["Volume global (Mds FCFA)"].sum()
             .sort_index())
    # Référence : médiane des douze semaines précédentes, glissante, qui ne se laisse pas
    # tirer par une semaine exceptionnelle (un gros échange isolé double le volume).
    precedentes = hebdo[hebdo.index < debut].tail(12)
    semaine_precedente = debut - pd.Timedelta(days=7)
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
        "mediane_12": float(precedentes.median()) if len(precedentes) else float("nan"),
        "precedente": (float(hebdo.get(semaine_precedente, 0.0))
                       if len(hebdo[hebdo.index <= semaine_precedente]) else float("nan")),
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


def agenda_a_date(date) -> pd.DataFrame:
    """Séances inscrites au calendrier après `date`, telles qu'on pouvait les lire ce jour-là :
    l'enveloppe est celle de l'avis d'adjudication, quand la séance a bien eu lieu."""
    date = pd.Timestamp(date).normalize()
    evenements = mod_calendrier.evenements()
    futurs = evenements[evenements["Date"] >= date].copy()
    futurs["Jours restants"] = (futurs["Date"] - date).dt.days
    lignes = chargement.emissions_primaire().copy()
    lignes["Clé lien"] = mod_calendrier._cle_lien(lignes["Lien"])
    enveloppes = lignes.groupby("Clé lien").agg(**{
        "Enveloppe (Mds FCFA)": mod_calendrier.enveloppe_operation(lignes),
        "Catégorie": ("Catégorie", "first"), "Date de valeur": ("Date de valeur", "first"),
    }).reset_index()
    futurs = futurs.merge(enveloppes, on="Clé lien", how="left")
    futurs["État attendu"] = np.where(futurs["Enveloppe (Mds FCFA)"].notna(),
                                      mod_calendrier.ETAT_ANNONCEE,
                                      mod_calendrier.ETAT_CALENDRIER)
    return futurs.sort_values("Date").reset_index(drop=True)


def bloc_agenda(date, horizon_jours: int = 14, historique: bool = False) -> dict:
    """Séances à venir. L'agenda se lit contre l'horloge, sauf pour un rapport passé
    (`historique`) : il se lit alors à partir de `date`."""
    agenda = agenda_a_date(date) if historique else mod_calendrier.agenda()
    proches = agenda[agenda["Jours restants"] <= horizon_jours]
    annoncees = proches[proches["État attendu"] == mod_calendrier.ETAT_ANNONCEE]
    return {
        "tout": agenda, "prochaines": proches, "nombre": int(len(proches)),
        "enveloppe": float(proches["Enveloppe (Mds FCFA)"].sum()),
        "enveloppe_annoncee": float(annoncees["Enveloppe (Mds FCFA)"].sum()),
        "horizon_jours": horizon_jours,
    }


def bloc_benchmark(date=None) -> dict:
    serie = chargement.benchmark()
    if date is not None and not serie.empty:
        serie = serie[serie["Date"] <= pd.Timestamp(date)]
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


def bloc_politique(date, zone_1an=None) -> dict:
    """Politique monétaire connue à `date` : taux en vigueur, dernière décision, inflation
    de l'Union la plus récente publiée et taux directeur réel."""
    date = pd.Timestamp(date)
    decisions = pmo.decisions(date)
    if decisions.empty:
        return {}
    bloc = pmo.situation(decisions)
    # Le taux en vigueur à la date, et non celui de la dernière réunion : une décision prend
    # effet quelques jours après la réunion.
    bloc["Taux directeur"] = pm.taux_a_date(date, decisions)
    bloc["Guichet de prêt marginal"] = pm.taux_a_date(date, decisions,
                                                      "Guichet de prêt marginal")
    inflation = bulletin_bceao.inflation_uemoa()
    if not inflation.empty:
        union = inflation[(inflation["Pays"] == "UEMOA") & (inflation["Période"] == "Mois")
                          & (inflation["Date"] <= date)]
        # Ce que l'on savait à la date : le bulletin paraît environ six semaines après le
        # mois qu'il couvre.
        if "Bulletin" in union:
            union = union[union["Bulletin"] + pd.Timedelta(days=65) <= date]
        if len(union):
            derniere = union.sort_values("Date").iloc[-1]
            bloc["Inflation"] = float(derniere["Inflation"])
            bloc["Mois de l'inflation"] = derniere["Date"]
            bloc["Taux réel"] = bloc["Taux directeur"] - bloc["Inflation"]
            par_pays = inflation[(inflation["Période"] == "Mois")
                                 & (inflation["Date"] == derniere["Date"])]
            bloc["Inflation par pays"] = par_pays.set_index("Pays")["Inflation"]
    if zone_1an is not None and zone_1an == zone_1an:
        bloc["Zone 1 an"] = float(zone_1an)
        bloc["Écart zone 1 an (pb)"] = (float(zone_1an) - bloc["Taux directeur"]) * 10_000
    bloc["Décisions"] = decisions
    return bloc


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


def bloc_brvm(date=None) -> dict:
    """Dernière séance BRVM comparée à la précédente : lignes cotées, lignes qui ont bougé.
    Avec `date`, la dernière séance archivée à cette date."""
    cours = cotations_brvm()
    if date is not None and not cours.empty:
        cours = cours[cours["Date"] <= pd.Timestamp(date)]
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
    (par défaut la dernière courbe publiée).

    Une date antérieure à la dernière courbe donne un contexte « historique » : chaque bloc
    ne lit que ce qui était connu ce jour-là (courbes, adjudications, transactions, agenda,
    tombées, cotations, indice), pour reproduire un rapport passé.
    """
    source = ca.courbes()
    reference = marche.date_de_reference()
    date = pd.Timestamp(date).normalize() if date is not None else reference
    historique = date < reference
    courbes_ = bloc_courbes(source, date)
    primaire = bloc_primaire(date, historique)
    secondaire = bloc_secondaire(date, historique)
    agenda = bloc_agenda(date, historique=historique)
    table = marche.titres()
    jour = date if historique else pd.Timestamp.today().normalize()
    tombees = marche.tombees(table, jour)
    tombees_30j = tombees[tombees["Échéance"] <= jour + pd.Timedelta(days=30)]

    liste = []
    liste += mod_signaux.signaux_courbes(source, courbes_["variations"], date)
    liste += mod_signaux.signaux_primaire(primaire["semaine"])
    liste += mod_signaux.signaux_secondaire(secondaire["volume"], secondaire["mediane_12"],
                                            secondaire["part_atypique"], secondaire["lignes"])
    liste += mod_signaux.signaux_calendrier(agenda["tout"], tombees_30j)
    if not historique:
        # Fraîcheur des sources et courbes figées : des constats sur la collecte du jour,
        # sans objet pour un rapport passé.
        liste += mod_signaux.signaux_donnees()
        liste += mod_signaux.signaux_courbes_figees()
    return {
        "date": date,
        "semaine": (lundi(date), min(lundi(date) + pd.Timedelta(days=6), date) if historique
                    else lundi(date) + pd.Timedelta(days=6)),
        "historique": historique, "jour": jour,
        "fraicheur": chargement.fraicheur(),
        "courbes": courbes_, "primaire": primaire, "secondaire": secondaire,
        "agenda": agenda,
        "politique": bloc_politique(
            date, courbes_["zone"]["Taux"].get(1.0) if "Taux" in courbes_["zone"] else None),
        "benchmark": bloc_benchmark(date if historique else None),
        "brvm": bloc_brvm(date if historique else None),
        "tombees": tombees, "tombees_30j": tombees_30j,
        "signaux": mod_signaux.trier(liste),
    }
