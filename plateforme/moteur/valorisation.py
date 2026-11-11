# -*- coding: utf-8 -*-
"""Valorisation en masse sur courbe zéro-coupon : prix, rendement, écart et sensibilités.

``traitements/simulateur.py`` instruit une décision sur un titre, avec un échéancier daté et
une bissection par appel. Ce module reprend exactement ses conventions (échéancier construit à
rebours depuis l'échéance, coupons annuels, base Exact/365, prix en fraction du nominal
résiduel) mais range des milliers de lignes dans deux matrices, temps et flux, de sorte qu'une
valorisation, un rendement ou un écart se calculent pour toutes les lignes à la fois.

Ce que cela rend possible, et qui ne l'était pas ligne à ligne :

  * actualiser chaque flux au taux zéro-coupon de **sa** date, et non au seul taux de
    l'échéance : l'écart à la courbe (« écart Z ») d'un titre à coupons devient exact ;
  * recalculer le rendement actuariel **depuis le prix**. Depuis mi-2024 la source publie le
    rendement du marché secondaire arrondi au point entier ; le prix, lui, garde quatre
    décimales. Sur les 2 453 transactions d'OAT in fine de 2019 à 2023, où le rendement publié
    était encore précis, le recalcul le retrouve à moins de 5 pb dans 99 % des cas ;
  * revaloriser tout un portefeuille sous des centaines de déformations de courbe (valeur en
    risque historique, tests de résistance) en une fraction de seconde.

Les sensibilités sont analytiques : la dérivée du prix par rapport à un taux clé s'écrit
directement, sans revalorisation par différence.
"""
from __future__ import annotations

import functools
from dataclasses import dataclass

import numpy as np
import pandas as pd

from traitements import simulateur as sim

from .. import config

BASE = 365.0
IN_FINE = sim.AMORTISSEMENT_IN_FINE
CONSTANT = sim.AMORTISSEMENT_CONSTANT
ANNUITES = sim.AMORTISSEMENT_ANNUITES

#: Les échéanciers à jouissance inconnue ne remontent pas plus loin : aucune donnée n'est
#: antérieure à 2014, les flux d'avant ne servent à rien.
_PLANCHER = pd.Timestamp("2005-01-01")


@dataclass(frozen=True)
class Caracteristiques:
    """Ce qu'il faut savoir d'un titre pour dater ses flux."""

    echeance: pd.Timestamp
    coupon: float = 0.0
    jouissance: pd.Timestamp | None = None
    amortissement: str = IN_FINE
    differe: int = 0
    identifiant: str | None = None

    @property
    def zero_coupon(self) -> bool:
        return not self.coupon

    @property
    def echeancier_exact(self) -> bool:
        """Un amortissable dont on ignore la date de jouissance a un profil de
        remboursement supposé, pas lu : ses résultats sont étiquetés approchés."""
        return self.zero_coupon or self.amortissement == IN_FINE or self.jouissance is not None


def caracteristiques(echeance, coupon=0.0, jouissance=None, amortissement=None, differe=0,
                     identifiant=None) -> Caracteristiques:
    """Construit des caractéristiques à partir de valeurs brutes (NaN, graphies des sources)."""
    coupon = 0.0 if coupon is None or pd.isna(coupon) else float(coupon)
    jouissance = None if jouissance is None or pd.isna(jouissance) \
        else pd.Timestamp(jouissance).normalize()
    differe = 0 if differe is None or pd.isna(differe) else int(differe)
    return Caracteristiques(pd.Timestamp(echeance).normalize(), coupon, jouissance,
                            sim.normaliser_amortissement(amortissement), differe, identifiant)


# --------------------------------------------------------------------------
# Échéancier
# --------------------------------------------------------------------------
@functools.lru_cache(maxsize=100_000)
def _plan(echeance: pd.Timestamp, coupon: float, origine: pd.Timestamp, amortissement: str,
          differe: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(dates, intérêts, amortissements) pour 1 de nominal d'origine.

    Même construction que ``traitements.simulateur._plan`` : dates à rebours depuis
    l'échéance, un an à la fois, ce qui fait tomber le dernier flux exactement à l'échéance.
    """
    dates, courante = [], echeance
    while courante > origine and len(dates) < 600:
        dates.append(courante)
        courante = courante - pd.DateOffset(years=1)
    dates.reverse()
    n = len(dates)
    if n == 0:
        vide = np.empty(0)
        return np.empty(0, dtype="datetime64[D]"), vide, vide

    if not coupon or amortissement == IN_FINE:
        amortissements = [0.0] * (n - 1) + [1.0]
    else:
        attente = int(min(max(differe, 0), n - 1))
        restantes = n - attente
        if amortissement == CONSTANT or coupon <= 0:
            amortissements = [0.0] * attente + [1.0 / restantes] * restantes
        else:  # annuités constantes sur la période non différée
            annuite = coupon / (1 - (1 + coupon) ** -restantes)
            amortissements, encours = [0.0] * attente, 1.0
            for _ in range(restantes):
                part = min(annuite - coupon * encours, encours)
                amortissements.append(part)
                encours -= part
            amortissements[-1] += encours

    interets, encours = [], 1.0
    for amortissement_periode in amortissements:
        interets.append(coupon * encours if coupon else 0.0)
        encours -= amortissement_periode
    return (pd.DatetimeIndex(dates).to_numpy().astype("datetime64[D]"),
            np.asarray(interets, dtype=float), np.asarray(amortissements, dtype=float))


def plan(titre: Caracteristiques, date=None) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Échéancier contractuel d'un titre.

    Jouissance connue : l'échéancier part d'elle. Inconnue sur un in fine : on remonte assez
    loin, les flux passés ne comptent pas. Inconnue sur un amortissable : le capital restant
    est supposé remboursé à parts égales sur les échéances postérieures à `date`.
    """
    if titre.jouissance is not None:
        origine = titre.jouissance
    elif titre.echeancier_exact or date is None:
        origine = min(_PLANCHER, titre.echeance - pd.DateOffset(years=1))
    else:
        origine = pd.Timestamp(date).normalize() - pd.Timedelta(days=1)
    return _plan(titre.echeance, titre.coupon, origine, titre.amortissement, titre.differe)


def coupon_couru(titre: Caracteristiques, date) -> float:
    """Coupon couru en fraction du nominal résiduel, base Exact/365.

    Compté depuis le dernier anniversaire de l'échéance, ou depuis la jouissance si elle est
    plus récente. Vérifié contre la colonne « Intérêt couru » du marché secondaire : écart
    inférieur à 1e-8 sur les transactions d'OAT in fine.
    """
    if titre.zero_coupon:
        return 0.0
    date = pd.Timestamp(date).normalize()
    if date >= titre.echeance:
        return 0.0
    prochaine = titre.echeance
    while prochaine - pd.DateOffset(years=1) > date:
        prochaine = prochaine - pd.DateOffset(years=1)
    debut = prochaine - pd.DateOffset(years=1)
    if titre.jouissance is not None:
        debut = max(debut, titre.jouissance)
    if date <= debut:
        return 0.0
    return titre.coupon * min((date - debut).days, (prochaine - debut).days) / BASE


# --------------------------------------------------------------------------
# Grille : N lignes, F flux
# --------------------------------------------------------------------------
@dataclass
class Grille:
    """Flux à venir de N lignes, rangés pour le calcul vectoriel.

    `temps` et `flux` sont de forme (N, F), complétés par des zéros : un flux nul à la date
    zéro ne pèse rien dans une somme actualisée. Les flux sont exprimés par unité de nominal
    **résiduel** à la date de la ligne, comme tous les prix du marché.
    """

    temps: np.ndarray
    flux: np.ndarray
    amortissements: np.ndarray
    couru: np.ndarray
    residuel: np.ndarray
    exact: np.ndarray

    def __len__(self) -> int:
        return self.temps.shape[0]

    @property
    def valide(self) -> np.ndarray:
        """Lignes ayant encore au moins un flux à recevoir."""
        return self.flux.sum(axis=1) > 0

    @property
    def maturite(self) -> np.ndarray:
        return self.temps.max(axis=1) if self.temps.size else np.zeros(len(self))

    @property
    def vie_moyenne(self) -> np.ndarray:
        """Maturité moyenne pondérée par les remboursements de capital : c'est elle, et non
        l'échéance finale, qui situe un amortissable sur la courbe."""
        total = self.amortissements.sum(axis=1)
        with np.errstate(invalid="ignore", divide="ignore"):
            return np.where(total > 0, (self.temps * self.amortissements).sum(axis=1) / total,
                            self.maturite)

    def extraire(self, lignes) -> "Grille":
        """Sous-grille (masque booléen ou indices)."""
        return Grille(self.temps[lignes], self.flux[lignes], self.amortissements[lignes],
                      self.couru[lignes], self.residuel[lignes], self.exact[lignes])


def construire_grille(titres, dates) -> Grille:
    """Grille des flux postérieurs à `dates` (une date commune, ou une par titre)."""
    titres = list(titres)
    if np.ndim(dates) == 0:
        dates = [pd.Timestamp(dates).normalize()] * len(titres)
    else:
        dates = [pd.Timestamp(d).normalize() for d in dates]

    lignes = []
    for titre, date in zip(titres, dates):
        jours, interets, amortissements = plan(titre, date)
        garde = jours > np.datetime64(date, "D")
        residuel = float(amortissements[garde].sum())
        if residuel <= 0:
            lignes.append((np.empty(0), np.empty(0), np.empty(0), 0.0, 0.0))
            continue
        temps = (jours[garde] - np.datetime64(date, "D")).astype(float) / BASE
        lignes.append((temps, (interets[garde] + amortissements[garde]) / residuel,
                       amortissements[garde] / residuel, coupon_couru(titre, date), residuel))

    largeur = max((len(l[0]) for l in lignes), default=0) or 1
    n = len(lignes)
    temps = np.zeros((n, largeur))
    flux = np.zeros((n, largeur))
    amortissements = np.zeros((n, largeur))
    for i, (t, f, a, _, _) in enumerate(lignes):
        temps[i, :len(t)], flux[i, :len(f)], amortissements[i, :len(a)] = t, f, a
    return Grille(temps, flux, amortissements,
                  np.array([l[3] for l in lignes], dtype=float),
                  np.array([l[4] for l in lignes], dtype=float),
                  np.array([t.echeancier_exact for t in titres], dtype=bool))


# --------------------------------------------------------------------------
# Prix, rendement, écart
# --------------------------------------------------------------------------
def prix_au_taux(grille: Grille, taux) -> np.ndarray:
    """Prix total (coupon couru inclus) au rendement actuariel `taux`, un par ligne."""
    taux = np.broadcast_to(np.asarray(taux, dtype=float), (len(grille),))[:, None]
    with np.errstate(invalid="ignore", over="ignore"):
        prix = (grille.flux * (1 + taux) ** -grille.temps).sum(axis=1)
    return np.where(grille.valide, prix, np.nan)


def prix_sur_courbe(grille: Grille, taux_zero: np.ndarray, ecart=0.0,
                    choc: np.ndarray | float = 0.0) -> np.ndarray:
    """Prix total, chaque flux étant actualisé au taux zéro-coupon de sa date.

    `ecart` est l'écart Z de la ligne (un nombre ou un par ligne), `choc` une déformation de
    courbe déjà ramenée à chaque flux (même forme que `taux_zero`).
    """
    ecart = np.broadcast_to(np.asarray(ecart, dtype=float), (len(grille),))[:, None]
    with np.errstate(invalid="ignore", over="ignore"):
        prix = (grille.flux * (1 + taux_zero + ecart + choc) ** -grille.temps).sum(axis=1)
    return np.where(grille.valide, prix, np.nan)


def _newton(grille: Grille, cible: np.ndarray, base: np.ndarray, depart: float = 0.06,
            iterations: int = 80) -> np.ndarray:
    """Résout, ligne par ligne, Σ flux · (1 + base + x)^(−t) = cible.

    Le prix est décroissant et convexe en x : parti de n'importe où, un pas de Newton se
    retrouve à gauche de la racine et n'en repart plus, si bien que la méthode converge sans
    encadrement préalable. Les bornes écartent seulement les prix sans solution plausible.
    """
    cible = np.asarray(cible, dtype=float)
    x = np.full(len(grille), depart)
    actif = grille.valide & np.isfinite(cible) & (cible > 0) & np.isfinite(base).all(axis=1)
    if not actif.any():
        return np.full(len(grille), np.nan)
    # Borne basse : le facteur d'actualisation 1 + base + x doit rester positif.
    plancher = -np.where(actif, base.min(axis=1), 0.0) - 0.95
    for _ in range(iterations):
        facteur = 1 + base + x[:, None]
        with np.errstate(invalid="ignore", over="ignore", divide="ignore"):
            valeur = (grille.flux * facteur ** -grille.temps).sum(axis=1) - cible
            pente = -(grille.temps * grille.flux * facteur ** (-grille.temps - 1)).sum(axis=1)
            pas = np.where(actif & (pente < 0), valeur / pente, 0.0)
        suivant = np.clip(x - pas, plancher, 5.0)
        if np.nanmax(np.abs(suivant - x)[actif]) < 1e-13:
            x = suivant
            break
        x = suivant
    facteur = 1 + base + x[:, None]
    with np.errstate(invalid="ignore", over="ignore"):
        residu = (grille.flux * facteur ** -grille.temps).sum(axis=1) - cible
    return np.where(actif & (np.abs(residu) < 1e-8), x, np.nan)


def rendement_actuariel(grille: Grille, prix_total) -> np.ndarray:
    """Rendement actuariel (Exact/365, composition annuelle) qui redonne le prix total."""
    return _newton(grille, prix_total, np.zeros_like(grille.temps))


def ecart_z(grille: Grille, prix_total, taux_zero: np.ndarray) -> np.ndarray:
    """Écart Z : la marge constante à ajouter à la courbe pour retrouver le prix total."""
    return _newton(grille, prix_total, taux_zero, depart=0.0)


def _poids_tenors(temps: np.ndarray, tenors) -> np.ndarray:
    """Poids de chaque taux clé sur chaque flux, de forme (K, N, F).

    Fonctions « tente » : un flux à 4 ans dépend pour moitié du 3 ans et pour moitié du
    5 ans. Les poids somment à 1, donc les sensibilités par taux clé somment à la duration.
    """
    tenors = np.asarray(tenors, dtype=float)
    return np.stack([np.interp(temps, tenors, np.eye(len(tenors))[k])
                     for k in range(len(tenors))])


def sensibilites(grille: Grille, taux_zero: np.ndarray, ecart=0.0,
                 tenors=config.TENORS_RISQUE) -> dict:
    """Prix, duration, convexité et sensibilités par taux clé, toutes analytiques.

    La duration est la sensibilité à une translation de la courbe zéro-coupon : −(dP/dz)/P.
    Sur une courbe plate elle coïncide avec la duration modifiée usuelle.
    """
    ecart = np.broadcast_to(np.asarray(ecart, dtype=float), (len(grille),))[:, None]
    facteur = 1 + taux_zero + ecart
    with np.errstate(invalid="ignore", over="ignore", divide="ignore"):
        actualises = grille.flux * facteur ** -grille.temps
        prix = actualises.sum(axis=1)
        derives = grille.temps * actualises / facteur
        duration = derives.sum(axis=1) / prix
        convexite = (grille.temps * (grille.temps + 1) * actualises / facteur ** 2
                     ).sum(axis=1) / prix
        macaulay = (grille.temps * actualises).sum(axis=1) / prix
        cles = (_poids_tenors(grille.temps, tenors) * derives).sum(axis=2) / prix
    invalide = ~grille.valide
    for tableau in (prix, duration, convexite, macaulay):
        tableau[invalide] = np.nan
    cles[:, invalide] = np.nan
    return {"Prix total": prix, "Duration": duration, "Duration Macaulay": macaulay,
            "Convexité": convexite, "Taux clés": cles.T, "Maturités clés": tuple(tenors)}


def choc_par_flux(temps: np.ndarray, pays, chocs: dict) -> np.ndarray:
    """Ramène une déformation de courbe à chaque flux.

    `chocs` associe à un pays (ou à « * », valable pour tous) un couple (maturités,
    variations en décimal). Entre deux maturités le choc est interpolé, au-delà il est
    prolongé à plat.
    """
    pays = np.asarray(pays, dtype=object)
    resultat = np.zeros(temps.shape)
    defaut = chocs.get("*")
    for nom in pd.unique(pays):
        choc = chocs.get(nom, defaut)
        if choc is None:
            continue
        maturites, valeurs = choc
        valeurs = np.asarray(valeurs, dtype=float)
        if np.isnan(valeurs).all():
            continue
        lignes = pays == nom
        resultat[lignes] = np.interp(temps[lignes], np.asarray(maturites, dtype=float),
                                     np.nan_to_num(valeurs))
    return resultat
