# -*- coding: utf-8 -*-
"""Signaux : ce qui mérite un regard aujourd'hui, et pourquoi.

Un signal n'est pas une recommandation. C'est une règle simple, écrite ici en clair, qui
désigne un fait sortant de l'ordinaire : une courbe qui bouge bien plus qu'à son habitude,
une adjudication qui ne fait pas le plein, un volume inhabituel, une source en retard. Les
seuils sont dans ``config.py`` ; ils se discutent, et c'est pour cela qu'ils sont visibles.

Trois niveaux : « Alerte » (à regarder en premier), « Attention », « Information ».
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from traitements import chargement, courbes as mod_courbes, qualite_prix

from .. import config
from . import formats as fmt
from .courbes_avancees import Courbes, position_historique

ALERTE, ATTENTION, INFORMATION = "Alerte", "Attention", "Information"
ORDRE = {ALERTE: 0, ATTENTION: 1, INFORMATION: 2}

#: « du Sénégal », « de la Côte d'Ivoire » : pour écrire les seuils propres à un pays.
DE = {"Côte d'Ivoire": "de la Côte d'Ivoire", "Sénégal": "du Sénégal",
      "Burkina Faso": "du Burkina Faso", "Mali": "du Mali", "Bénin": "du Bénin",
      "Togo": "du Togo", "Niger": "du Niger", "Guinée-Bissau": "de la Guinée-Bissau"}

COURBES, PRIMAIRE, SECONDAIRE, CALENDRIER, DONNEES = (
    "Courbes", "Marché primaire", "Marché secondaire", "Calendrier", "Données")


@dataclass(frozen=True)
class Signal:
    niveau: str
    domaine: str
    titre: str
    detail: str
    importance: float = 0.0

    def en_dict(self) -> dict:
        return {"Niveau": self.niveau, "Domaine": self.domaine, "Signal": self.titre,
                "Détail": self.detail}


def trier(signaux: list[Signal]) -> list[Signal]:
    return sorted(signaux, key=lambda s: (ORDRE.get(s.niveau, 9), -abs(s.importance)))


def _mouvement(pb: float) -> str:
    if abs(pb) < 0.5:
        return "est stable"
    verbe = "monte" if pb > 0 else "recule"
    return f"{verbe} de {fmt.nombre(abs(pb), 0)}{fmt.INSECABLE}pb"


# --------------------------------------------------------------------------
# Courbes
# --------------------------------------------------------------------------
def seuils_variation(source: Courbes, pays: str, tenor: float, date) -> dict:
    """Seuils d'attention et d'alerte d'une variation d'une semaine, propres au pays et à
    la maturité.

    L'amplitude habituelle est l'écart-type robuste (1,4826 fois l'écart absolu médian) des
    variations d'une publication à l'autre sur les deux ans qui précèdent `date`. Les
    variations nulles en sont exclues : ce sont des semaines sans mise à jour, qui feraient
    croire à un marché plus calme qu'il n'est. L'écart absolu médian plutôt que l'écart-type,
    parce que quelques sauts de courbe de 150 pb doubleraient sinon les seuils. Sans
    historique suffisant, les seuils fixes de ``config`` s'appliquent.
    """
    date = pd.Timestamp(date)
    serie = source.serie(pays, tenor)
    serie = serie[(serie.index < date)
                  & (serie.index >= date - pd.Timedelta(days=config.SEUIL_VARIATION_FENETRE_JOURS))]
    ecarts = serie.diff().dropna() * 10_000
    ecarts = ecarts[ecarts.abs() > 0.05]
    if len(ecarts) < config.SEUIL_VARIATION_OBSERVATIONS_MIN:
        return {"Attention": config.SEUIL_VARIATION_ATTENTION_PB,
                "Alerte": config.SEUIL_VARIATION_ALERTE_PB, "Amplitude": np.nan,
                "Observations": int(len(ecarts)), "Propres": False}
    amplitude = float(1.4826 * np.median(np.abs(ecarts - np.median(ecarts))))
    return {"Attention": max(config.SEUIL_VARIATION_PLANCHER_ATTENTION_PB,
                             config.SEUIL_VARIATION_MULTIPLE_ATTENTION * amplitude),
            "Alerte": max(config.SEUIL_VARIATION_PLANCHER_ALERTE_PB,
                          config.SEUIL_VARIATION_MULTIPLE_ALERTE * amplitude),
            "Amplitude": amplitude, "Observations": int(len(ecarts)), "Propres": True}


def signaux_courbes(source: Courbes, variations: pd.DataFrame, date) -> list[Signal]:
    """Mouvements hebdomadaires marqués, extrêmes de deux ans, inversions.

    `variations` est le tableau long de ``courbes_avancees.tableau_variations``. Un
    mouvement est jugé contre les seuils du pays et de la maturité (``seuils_variation``) :
    25 pb sont un gros mouvement pour le Togo, une semaine ordinaire pour le Niger.
    """
    signaux = []
    suivis = variations[variations["Maturité"].isin([1.0, 3.0, 5.0])]
    for pays, bloc in suivis.groupby("Pays", sort=False):
        bloc = bloc.dropna(subset=["1 semaine"])
        bloc = bloc[bloc["1 semaine"].abs() > 0.05]
        if bloc.empty:
            continue
        retenu = None
        for _, ligne in bloc.iterrows():
            seuils = seuils_variation(source, pays, ligne["Maturité"], ligne["Date de courbe"])
            rapport = abs(ligne["1 semaine"]) / seuils["Attention"]
            if rapport >= 1 and (retenu is None or rapport > retenu[2]):
                retenu = (ligne, seuils, rapport)
        if retenu is None:
            continue
        ligne, seuils, rapport = retenu
        niveau = ALERTE if abs(ligne["1 semaine"]) >= seuils["Alerte"] else ATTENTION
        if seuils["Propres"]:
            regle = (f"Seuils propres {DE.get(pays, 'de ' + pays)} à "
                     f"{fmt.duree(ligne['Maturité'])} : {fmt.nombre(seuils['Attention'], 0)} pb "
                     f"(attention), {fmt.nombre(seuils['Alerte'], 0)} pb (alerte), pour une "
                     f"variation habituelle de {fmt.nombre(seuils['Amplitude'], 0)} pb par "
                     "semaine sur deux ans.")
        else:
            regle = (f"Historique trop court : seuils fixes de "
                     f"{fmt.nombre(seuils['Attention'], 0)} pb (attention) et "
                     f"{fmt.nombre(seuils['Alerte'], 0)} pb (alerte).")
        detail = (f"Taux à {fmt.pourcent(ligne['Taux'])} sur la courbe du "
                  f"{fmt.date_courte(ligne['Date de courbe'])}")
        if seuils["Propres"] and seuils["Amplitude"] > 0:
            detail += (f", soit {fmt.nombre(abs(ligne['1 semaine']) / seuils['Amplitude'], 1)} "
                       "fois sa variation habituelle")
        signaux.append(Signal(
            niveau, COURBES,
            f"{pays} : le {fmt.duree(ligne['Maturité'])} {_mouvement(ligne['1 semaine'])} "
            "sur la semaine", f"{detail}. {regle}", rapport))

    for pays in source.pays:
        position = position_historique(source.serie(pays, 3.0), date)
        if not position or position["Observations"] < 26:
            continue
        rang = position["Rang centile"]
        if rang >= 97 or rang <= 3:
            extremite = "haut" if rang >= 97 else "bas"
            signaux.append(Signal(
                INFORMATION, COURBES,
                f"{pays} : le 3 ans au plus {extremite} de deux ans",
                f"{fmt.pourcent(position['Niveau'])}, pour une fourchette de "
                f"{fmt.pourcent(position['Minimum'])} à {fmt.pourcent(position['Maximum'])} "
                f"depuis le {fmt.date_courte(position['Début de fenêtre'])}.",
                abs(position["Cote Z"]) if not np.isnan(position["Cote Z"]) else 0.0))

        niveaux = source.aux_tenors(pays, date, (0.25, 2.0, 10.0))
        if not np.isnan(niveaux[1]) and not np.isnan(niveaux[2]):
            pente = (niveaux[2] - niveaux[1]) * 10_000
            if pente < -10:
                signaux.append(Signal(
                    ATTENTION, COURBES, f"{pays} : courbe inversée entre 2 et 10 ans",
                    f"Le 10 ans ({fmt.pourcent(niveaux[2])}) est sous le 2 ans "
                    f"({fmt.pourcent(niveaux[1])}) de {fmt.nombre(-pente, 0)} pb.", -pente))
        if not np.isnan(niveaux[0]) and not np.isnan(niveaux[1]):
            ecart = (niveaux[0] - niveaux[1]) * 10_000
            if ecart > 150:
                signaux.append(Signal(
                    ATTENTION, COURBES, f"{pays} : court terme très au-dessus du 2 ans",
                    f"3 mois à {fmt.pourcent(niveaux[0])}, 2 ans à {fmt.pourcent(niveaux[1])} "
                    f"(écart de {fmt.nombre(ecart, 0)} pb). Le segment court des courbes "
                    "publiées est bruité : à rapprocher des dernières adjudications de bons.",
                    ecart))
    return signaux


def signaux_courbes_figees() -> list[Signal]:
    """Courbes strictement inchangées depuis plusieurs publications : information à partir
    de ``SEUIL_FIGEE_INFORMATION``, attention à partir de ``SEUIL_FIGEE_ATTENTION``."""
    signaux = []
    for _, ligne in mod_courbes.fraicheur_courbes().iterrows():
        figees = ligne["Publications figées"]
        if figees >= config.SEUIL_FIGEE_INFORMATION:
            signaux.append(Signal(
                ATTENTION if figees >= config.SEUIL_FIGEE_ATTENTION else INFORMATION, DONNEES,
                f"{ligne['Pays']} : courbe inchangée depuis "
                f"{int(ligne['Publications figées'])} publications",
                "Une courbe figée traduit une absence de mise à jour, pas un marché calme : "
                "les variations et le risque mesurés sur cet émetteur sont sous-estimés.",
                float(ligne["Publications figées"])))
    return signaux


# --------------------------------------------------------------------------
# Marché primaire
# --------------------------------------------------------------------------
def signaux_primaire(operations_recentes: pd.DataFrame) -> list[Signal]:
    """Adjudications de la période : couverture, enveloppe servie, prime à l'émission."""
    signaux = []
    for _, op in operations_recentes.iterrows():
        date_operation = op["Date de l'opération"]
        entete = f"{op['Pays']}, {fmt.jour_mois(date_operation)}"
        couverture = op["Taux de couverture"]
        if pd.notna(couverture) and couverture < config.SEUIL_COUVERTURE_ATTENTION:
            sous = couverture < config.SEUIL_COUVERTURE_ALERTE
            signaux.append(Signal(
                ALERTE if sous else ATTENTION, PRIMAIRE,
                f"{entete} : adjudication " + ("sous-souscrite" if sous
                                               else "couverte de justesse"),
                f"{fmt.milliards(op['Soumis (Mds FCFA)'])} soumis pour "
                f"{fmt.milliards(op['Annoncé (Mds FCFA)'])} annoncés, soit "
                f"{fmt.fois(couverture)} le montant mis en adjudication.",
                (config.SEUIL_COUVERTURE_ATTENTION - couverture) * 100))
        elif pd.notna(couverture) and couverture >= 3:
            signaux.append(Signal(
                INFORMATION, PRIMAIRE, f"{entete} : demande très forte",
                f"Couverture de {fmt.fois(couverture)} ; "
                f"{fmt.milliards(op['Retenu (Mds FCFA)'])} retenus.", couverture))
        realisation = op["Taux de réalisation"]
        if pd.notna(realisation) and realisation < 0.8 and (pd.isna(couverture)
                                                             or couverture >= 1):
            signaux.append(Signal(
                ATTENTION, PRIMAIRE, f"{entete} : enveloppe servie à {fmt.pourcent(realisation, 0)}",
                f"{fmt.milliards(op['Retenu (Mds FCFA)'])} retenus sur "
                f"{fmt.milliards(op['Annoncé (Mds FCFA)'])} annoncés alors que les "
                "soumissions couvraient l'enveloppe : le Trésor a choisi de ne pas tout servir.",
                (1 - realisation) * 100))
        prime = op["Prime à l'émission (pb)"]
        if pd.notna(prime) and abs(prime) >= config.SEUIL_CONCESSION_PB:
            au_dessus = prime > 0
            signaux.append(Signal(
                ATTENTION if au_dessus else INFORMATION, PRIMAIRE,
                f"{entete} : servi {fmt.nombre(abs(prime), 0)} pb "
                + ("au-dessus" if au_dessus else "en dessous") + " de la courbe",
                f"Rendement moyen pondéré de {fmt.pourcent(op['Rendement moyen'])} pour une "
                f"maturité moyenne de {fmt.duree(op['Maturité moyenne (années)'])}, comparé à "
                "la dernière courbe publiée avant l'opération.", abs(prime)))
    return signaux


# --------------------------------------------------------------------------
# Marché secondaire
# --------------------------------------------------------------------------
def signaux_secondaire(volume_semaine: float, mediane_12: float, part_atypique: float,
                       lignes: int) -> list[Signal]:
    signaux = []
    if mediane_12 and not np.isnan(mediane_12) and mediane_12 > 0:
        ratio = volume_semaine / mediane_12
        if ratio >= 1.75:
            signaux.append(Signal(
                INFORMATION, SECONDAIRE, "Volume inhabituel sur le marché secondaire",
                f"{fmt.milliards(volume_semaine)} échangés sur la semaine, soit "
                f"{fmt.nombre(ratio, 1)} fois la médiane des douze semaines précédentes.",
                ratio))
        elif ratio <= 0.5 and lignes > 0:
            signaux.append(Signal(
                INFORMATION, SECONDAIRE, "Marché secondaire peu actif",
                f"{fmt.milliards(volume_semaine)} échangés sur la semaine, soit "
                f"{fmt.pourcent(ratio, 0)} de la médiane des douze semaines précédentes.",
                1 / max(ratio, 0.01)))
    if part_atypique is not None and not np.isnan(part_atypique) and part_atypique >= 0.2:
        signaux.append(Signal(
            ATTENTION, SECONDAIRE,
            f"{fmt.pourcent(part_atypique, 0)} du volume de la semaine à des prix atypiques",
            f"Transactions classées « {qualite_prix.SCORE_C} » : écart à la courbe supérieur "
            "au seuil, sans profondeur suffisante. Les moyennes de rendement de la semaine "
            "sont à lire hors ces lignes.", part_atypique * 100))
    return signaux


# --------------------------------------------------------------------------
# Calendrier et données
# --------------------------------------------------------------------------
def signaux_calendrier(prochaines: pd.DataFrame, tombees_30j: pd.DataFrame) -> list[Signal]:
    signaux = []
    semaine = prochaines[prochaines["Jours restants"] <= 7] if not prochaines.empty else prochaines
    if len(semaine):
        montant = semaine["Enveloppe (Mds FCFA)"].sum()
        pays = fmt.liste(list(dict.fromkeys(p for p in semaine["Pays"] if isinstance(p, str))))
        signaux.append(Signal(
            INFORMATION, CALENDRIER,
            f"{fmt.pluriel(len(semaine), 'adjudication', lettres=True, feminin=True).capitalize()} "
            "dans les sept jours pour "
            f"{fmt.milliards(montant, 0)}",
            f"Émetteurs attendus : {pays}. Les enveloppes des séances seulement planifiées "
            "sont indicatives.", montant))
    if not tombees_30j.empty:
        par_pays = tombees_30j.groupby("Pays")["Encours (Mds FCFA)"].sum().sort_values(
            ascending=False)
        total = par_pays.sum()
        if total > 0:
            premier = par_pays.index[0]
            signaux.append(Signal(
                INFORMATION, CALENDRIER,
                f"{fmt.milliards(total, 0)} de capital à rembourser dans les trente jours",
                f"Dont {premier} : {fmt.milliards(par_pays.iloc[0], 0)}. À rapprocher des "
                "émissions programmées sur la même période (page Calendrier).", total))
    return signaux


def signaux_donnees() -> list[Signal]:
    """Sources dont la dernière donnée dépasse l'ancienneté tolérée."""
    signaux = []
    for _, ligne in chargement.fraicheur().iterrows():
        seuil = config.SEUIL_FRAICHEUR_JOURS.get(ligne["Source"])
        age = ligne["Ancienneté (jours)"]
        if seuil is not None and pd.notna(age) and age > seuil:
            signaux.append(Signal(
                ATTENTION, DONNEES, f"{ligne['Source']} : dernière donnée vieille de "
                f"{int(age)} jours",
                f"Dernière observation le {fmt.date_courte(ligne['Dernière donnée'])} ; "
                f"ancienneté tolérée : {seuil} jours. Vérifier l'exécution de la collecte.",
                float(age)))
    return signaux
