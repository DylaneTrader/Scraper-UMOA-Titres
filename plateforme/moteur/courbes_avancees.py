# -*- coding: utf-8 -*-
"""Lecture analytique des courbes souveraines : niveaux, variations, écarts, facteurs, terme.

``traitements/courbes.py`` construit une courbe pour un pays et une date. Ce module travaille
sur l'historique entier : il range les 351 publications hebdomadaires dans un index par pays,
ce qui rend immédiats les calculs dont l'analyse a besoin (variation sur un horizon, position
d'un taux dans son histoire, écart à la zone, décomposition en facteurs) et la valorisation en
masse (un taux par flux, pour des milliers de flux à la fois).

Deux partis pris :

  * **le taux lu est le taux publié.** Entre deux maturités publiées, l'interpolation est
    linéaire ; au-delà de la dernière, le taux est prolongé à plat pour valoriser et laissé
    vide pour afficher. Une case vide dit « non publié », pas « nul ».
  * **une variation se mesure entre deux publications réelles.** L'horizon « 1 mois » compare
    la dernière courbe à la dernière publiée au moins trente jours plus tôt : le calendrier de
    publication a des trous de deux à sept semaines, et un décalage fixe de n lignes les
    ignorerait.
"""
from __future__ import annotations

import functools

import numpy as np
import pandas as pd

from traitements import chargement

from .. import config

COLONNES_NIVEAU = {"officielle": "Taux après lissage", "brut": "Taux zéro coupon"}
ZONE = "UEMOA"


class Courbes:
    """Historique des courbes d'un niveau de lecture, indexé par pays et par date."""

    def __init__(self, donnees: pd.DataFrame, colonne: str = "Taux après lissage"):
        self.colonne = colonne
        self._dates: dict[str, np.ndarray] = {}
        self._points: dict[str, list[tuple[np.ndarray, np.ndarray]]] = {}
        utiles = donnees.loc[donnees[colonne].notna() & donnees["Pays"].notna(),
                             ["Pays", "Date", "Maturité (années)", colonne]]
        for pays, bloc in utiles.groupby("Pays", sort=False):
            dates, points = [], []
            for date, courbe in bloc.groupby("Date", sort=True):
                courbe = courbe.groupby("Maturité (années)")[colonne].mean().sort_index()
                if len(courbe) < 2:  # un point isolé ne fait pas une courbe
                    continue
                dates.append(np.datetime64(pd.Timestamp(date), "D"))
                points.append((courbe.index.to_numpy(float), courbe.to_numpy(float)))
            if dates:
                self._dates[pays] = np.array(dates, dtype="datetime64[D]")
                self._points[pays] = points

    # ------------------------------------------------------------------ accès
    @property
    def pays(self) -> list[str]:
        """Émetteurs disposant d'au moins une courbe, dans l'ordre fixe de la plateforme."""
        connus = [p for p in config.PAYS if p in self._dates]
        return connus + sorted(p for p in self._dates if p not in connus)

    def dates(self, pays: str | None = None) -> pd.DatetimeIndex:
        """Dates de publication d'un pays, ou de l'ensemble des pays."""
        if pays is not None:
            return pd.DatetimeIndex(self._dates.get(pays, np.array([], dtype="datetime64[D]")))
        if not self._dates:
            return pd.DatetimeIndex([])
        return pd.DatetimeIndex(np.unique(np.concatenate(list(self._dates.values()))))

    def derniere_date(self) -> pd.Timestamp | None:
        dates = self.dates()
        return dates.max() if len(dates) else None

    def _position(self, pays: str, date) -> int:
        dates = self._dates.get(pays)
        if dates is None:
            return -1
        return int(np.searchsorted(dates, np.datetime64(pd.Timestamp(date), "D"), "right")) - 1

    def date_applicable(self, pays: str, date) -> pd.Timestamp | None:
        """Dernière courbe publiée à la date donnée ou avant : celle qu'un opérateur avait
        sous les yeux ce jour-là."""
        i = self._position(pays, date)
        return pd.Timestamp(self._dates[pays][i]) if i >= 0 else None

    def date_anterieure(self, date, jours: int, pays: str | None = None) -> pd.Timestamp | None:
        """Dernière publication antérieure d'au moins `jours` jours à `date`."""
        cible = pd.Timestamp(date) - pd.Timedelta(days=int(jours))
        dates = self.dates(pays)
        avant = dates[dates <= cible]
        return avant.max() if len(avant) else None

    def points(self, pays: str, date) -> tuple[np.ndarray, np.ndarray] | None:
        """(maturités, taux) de la courbe applicable, ou None si aucune n'est publiée."""
        i = self._position(pays, date)
        return self._points[pays][i] if i >= 0 else None

    # ------------------------------------------------------------- évaluation
    def taux(self, pays: str, date, temps, extrapoler: bool = True) -> np.ndarray:
        """Taux aux maturités `temps` (tableau de forme quelconque).

        `extrapoler=False` rend NaN hors de l'intervalle publié : c'est le mode d'affichage.
        """
        temps = np.asarray(temps, dtype=float)
        courbe = self.points(pays, date)
        if courbe is None:
            return np.full(temps.shape, np.nan)
        maturites, taux = courbe
        if extrapoler:
            return np.interp(temps, maturites, taux)
        return np.interp(temps, maturites, taux, left=np.nan, right=np.nan)

    def aux_tenors(self, pays: str, date, tenors=config.TENORS,
                   extrapoler: bool = False) -> np.ndarray:
        return self.taux(pays, date, np.asarray(tenors, dtype=float), extrapoler)

    def matrice(self, pays, dates, temps: np.ndarray) -> np.ndarray:
        """Un taux par case de `temps` (N lignes, F flux), la ligne i étant lue sur la courbe
        du pays `pays[i]` applicable à `dates[i]`. Lignes sans courbe : NaN."""
        temps = np.asarray(temps, dtype=float)
        resultat = np.full(temps.shape, np.nan)
        pays = np.asarray(pays, dtype=object)
        if np.ndim(dates) == 0:
            dates = np.repeat(np.datetime64(pd.Timestamp(dates), "D"), len(pays))
        else:
            dates = pd.DatetimeIndex(dates).to_numpy().astype("datetime64[D]")
        for nom in pd.unique(pays):
            connues = self._dates.get(nom)
            if connues is None:
                continue
            lignes = np.flatnonzero(pays == nom)
            positions = np.searchsorted(connues, dates[lignes], "right") - 1
            for position in np.unique(positions):
                if position < 0:
                    continue
                cible = lignes[positions == position]
                maturites, taux = self._points[nom][position]
                resultat[cible] = np.interp(temps[cible], maturites, taux)
        return resultat

    def variation(self, pays: str, debut, fin, tenors=config.TENORS_RISQUE) -> np.ndarray:
        """Variation de taux (décimal) entre deux dates, aux maturités demandées.

        Les maturités non publiées reprennent la variation de la maturité publiée la plus
        proche : c'est la variation qu'applique de fait une courbe prolongée à plat.
        """
        tenors = np.asarray(tenors, dtype=float)
        avant, apres = self.points(pays, debut), self.points(pays, fin)
        if avant is None or apres is None:
            return np.full(tenors.shape, np.nan)
        # Restreint aux maturités publiées aux deux dates : un prolongement à plat d'un seul
        # côté fabriquerait une variation qui n'est qu'un changement de grille.
        bas = max(avant[0][0], apres[0][0])
        haut = min(avant[0][-1], apres[0][-1])
        bornes = np.clip(tenors, bas, haut)
        return np.interp(bornes, *apres) - np.interp(bornes, *avant)

    # ---------------------------------------------------------------- tableaux
    def panel(self, tenors=config.TENORS, pays: list[str] | None = None,
              extrapoler: bool = False) -> pd.DataFrame:
        """Taux par date (lignes) et par couple (pays, maturité) en colonnes."""
        tenors = np.asarray(tenors, dtype=float)
        blocs = {}
        for nom in (pays or self.pays):
            if nom not in self._dates:
                continue
            valeurs = np.vstack([
                np.interp(tenors, m, t) if extrapoler
                else np.interp(tenors, m, t, left=np.nan, right=np.nan)
                for m, t in self._points[nom]])
            blocs[nom] = pd.DataFrame(valeurs, index=pd.DatetimeIndex(self._dates[nom]),
                                      columns=[float(t) for t in tenors])
        if not blocs:
            return pd.DataFrame()
        resultat = pd.concat(blocs, axis=1).sort_index()
        resultat.columns.names = ["Pays", "Maturité"]
        resultat.index.name = "Date"
        return resultat

    def serie(self, pays: str, tenor: float) -> pd.Series:
        """Historique du taux d'un pays à une maturité."""
        if pays not in self._dates:
            return pd.Series(dtype=float)
        valeurs = [float(np.interp(tenor, m, t, left=np.nan, right=np.nan))
                   for m, t in self._points[pays]]
        return pd.Series(valeurs, index=pd.DatetimeIndex(self._dates[pays]), name=pays).dropna()


@functools.lru_cache(maxsize=4)
def courbes(niveau: str = "officielle") -> Courbes:
    """Index des courbes publiées, construit une fois par processus."""
    return Courbes(chargement.courbes_taux(), COLONNES_NIVEAU.get(niveau,
                                                                  COLONNES_NIVEAU["officielle"]))


# --------------------------------------------------------------------------
# Zone : la moyenne des pays, à composition constante
# --------------------------------------------------------------------------
def moyenne_zone(panel: pd.DataFrame) -> pd.DataFrame:
    """Taux moyen des pays par date et par maturité (moyenne simple des pays publiés)."""
    if panel.empty:
        return pd.DataFrame()
    return panel.T.groupby(level="Maturité").mean().T


def variation_zone(source: Courbes, debut, fin, tenors=config.TENORS_RISQUE,
                   pays: list[str] | None = None) -> np.ndarray:
    """Variation moyenne des courbes de la zone entre deux dates.

    Moyenne des variations pays par pays, et non variation de la moyenne : un pays qui
    commence ou cesse de publier une maturité entre les deux dates ferait sinon bouger la
    « zone » sans qu'aucun taux n'ait changé.
    """
    variations = [source.variation(nom, debut, fin, tenors) for nom in (pays or source.pays)]
    variations = [v for v in variations if not np.isnan(v).all()]
    if not variations:
        return np.full(len(tenors), np.nan)
    return np.nanmean(np.vstack(variations), axis=0)


# --------------------------------------------------------------------------
# Variations et position dans l'histoire
# --------------------------------------------------------------------------
def tableau_variations(source: Courbes, date, tenors=config.TENORS,
                       horizons: dict[str, int] | None = None) -> pd.DataFrame:
    """Niveau et variations (pb) par pays et maturité, format long.

    Colonnes : Pays, Maturité, Taux, puis une colonne par horizon. Le début d'année se lit
    contre la dernière courbe de l'année précédente.
    """
    horizons = horizons or config.HORIZONS
    date = pd.Timestamp(date)
    lignes = []
    for pays in source.pays:
        reference = source.date_applicable(pays, date)
        if reference is None:
            continue
        niveaux = source.aux_tenors(pays, reference, tenors)
        variations = {}
        for libelle, jours in horizons.items():
            avant = source.date_anterieure(reference, jours, pays)
            variations[libelle] = (niveaux - source.aux_tenors(pays, avant, tenors)
                                   if avant is not None else np.full(len(tenors), np.nan))
        fin_annee = source.date_applicable(pays, pd.Timestamp(reference.year - 1, 12, 31))
        variations["Début d'année"] = (niveaux - source.aux_tenors(pays, fin_annee, tenors)
                                       if fin_annee is not None
                                       else np.full(len(tenors), np.nan))
        for i, tenor in enumerate(tenors):
            ligne = {"Pays": pays, "Maturité": float(tenor), "Date de courbe": reference,
                     "Taux": niveaux[i]}
            ligne.update({libelle: valeurs[i] * 10_000
                          for libelle, valeurs in variations.items()})
            lignes.append(ligne)
    return pd.DataFrame(lignes)


def position_historique(serie: pd.Series, date=None, fenetre_jours: int = 730) -> dict:
    """Où se situe le dernier taux dans son histoire récente.

    Renvoie niveau, minimum, maximum, moyenne, écart-type, cote Z et rang centile sur la
    fenêtre. Le rang centile se lit sans hypothèse de loi, ce qui compte ici : les séries
    sont en paliers (courbes inchangées d'une semaine à l'autre) et rien moins que normales.
    """
    serie = serie.dropna()
    if date is not None:
        serie = serie[serie.index <= pd.Timestamp(date)]
    if serie.empty:
        return {}
    fin = serie.index.max()
    fenetre = serie[serie.index >= fin - pd.Timedelta(days=fenetre_jours)]
    niveau = float(serie.iloc[-1])
    ecart_type = float(fenetre.std(ddof=0)) if len(fenetre) > 1 else np.nan
    return {
        "Niveau": niveau,
        "Minimum": float(fenetre.min()),
        "Maximum": float(fenetre.max()),
        "Moyenne": float(fenetre.mean()),
        "Écart-type": ecart_type,
        "Cote Z": ((niveau - float(fenetre.mean())) / ecart_type
                   if ecart_type and ecart_type > 0 else np.nan),
        "Rang centile": float((fenetre <= niveau).mean() * 100),
        "Observations": int(len(fenetre)),
        "Début de fenêtre": fenetre.index.min(),
    }


def tableau_positions(source: Courbes, tenor: float, date=None,
                      fenetre_jours: int = 730) -> pd.DataFrame:
    """Position historique du taux à une maturité, pays par pays."""
    lignes = []
    for pays in source.pays:
        position = position_historique(source.serie(pays, tenor), date, fenetre_jours)
        if position:
            lignes.append({"Pays": pays, **position})
    return pd.DataFrame(lignes)


# --------------------------------------------------------------------------
# Pente, courbure, écarts entre pays
# --------------------------------------------------------------------------
def pentes(panel: pd.DataFrame) -> pd.DataFrame:
    """Pentes et courbure par pays et par date, en points de base (format long).

    La courbure 2-5-10 vaut deux fois le 5 ans moins le 2 ans et le 10 ans : positive, le
    milieu de courbe est cher payé par rapport à ses ailes.
    """
    lignes = []
    for pays in panel.columns.get_level_values("Pays").unique():
        bloc = panel[pays]

        def _taux(tenor):
            return bloc[tenor] if tenor in bloc.columns else pd.Series(np.nan, index=bloc.index)

        cadre = pd.DataFrame({
            "Pente 3 mois-2 ans": (_taux(2.0) - _taux(0.25)) * 10_000,
            "Pente 2-5 ans": (_taux(5.0) - _taux(2.0)) * 10_000,
            "Pente 2-10 ans": (_taux(10.0) - _taux(2.0)) * 10_000,
            "Courbure 2-5-10": (2 * _taux(5.0) - _taux(2.0) - _taux(10.0)) * 10_000,
        })
        cadre.insert(0, "Pays", pays)
        lignes.append(cadre.reset_index())
    return pd.concat(lignes, ignore_index=True) if lignes else pd.DataFrame()


def ecarts_pays(panel: pd.DataFrame, tenor: float, reference: str = ZONE) -> pd.DataFrame:
    """Écart de chaque pays à la référence, à une maturité, en points de base.

    `reference` est « UEMOA » (moyenne des pays publiés à cette date) ou un pays. Tableau
    large : une colonne par pays.
    """
    if panel.empty:
        return pd.DataFrame()
    taux = panel.xs(float(tenor), axis=1, level="Maturité")
    base = taux.mean(axis=1) if reference == ZONE else taux.get(reference)
    if base is None:
        return pd.DataFrame()
    return taux.sub(base, axis=0) * 10_000


# --------------------------------------------------------------------------
# Facteurs : analyse en composantes principales des variations hebdomadaires
# --------------------------------------------------------------------------
def variations_periodiques(panel_pays: pd.DataFrame, jours_max: int = 10) -> pd.DataFrame:
    """Variations entre publications consécutives, hors trous de calendrier.

    Une variation mesurée sur trois semaines n'est pas une variation hebdomadaire : au-delà de
    `jours_max` jours entre deux publications, la ligne est écartée.
    """
    ecarts = panel_pays.index.to_series().diff().dt.days
    variations = panel_pays.diff()
    return variations[(ecarts <= jours_max).to_numpy()].dropna(how="any")


def acp(variations: pd.DataFrame, composantes: int = 3) -> dict:
    """Composantes principales d'un tableau de variations (dates en lignes, maturités en colonnes).

    Renvoie les charges (une colonne par facteur), la part de variance expliquée et les
    scores. Les signes sont fixés pour la lecture : le premier facteur monte partout
    (niveau), le deuxième monte avec la maturité (pente), le troisième est positif aux
    extrémités (courbure).
    """
    propres = variations.dropna(how="any")
    if len(propres) < 20 or propres.shape[1] < 3:
        return {}
    centrees = propres - propres.mean()
    valeurs, vecteurs = np.linalg.eigh(np.cov(centrees.to_numpy().T))
    ordre = np.argsort(valeurs)[::-1]
    valeurs, vecteurs = valeurs[ordre], vecteurs[:, ordre]
    k = min(composantes, vecteurs.shape[1])
    charges = vecteurs[:, :k].copy()
    if charges[:, 0].sum() < 0:
        charges[:, 0] *= -1
    if k > 1 and charges[-1, 1] - charges[0, 1] < 0:
        charges[:, 1] *= -1
    if k > 2 and charges[0, 2] + charges[-1, 2] < 0:
        charges[:, 2] *= -1
    noms = ["Niveau", "Pente", "Courbure"][:k]
    total = valeurs.sum()
    return {
        "Charges": pd.DataFrame(charges, index=propres.columns, columns=noms),
        "Variance expliquée": pd.Series(valeurs[:k] / total if total > 0 else np.nan,
                                        index=noms),
        "Scores": pd.DataFrame(centrees.to_numpy() @ charges, index=propres.index,
                               columns=noms),
        "Observations": int(len(propres)),
        # Écart-type d'un facteur, en pb : amplitude typique d'un mouvement hebdomadaire.
        "Amplitude (pb)": pd.Series(np.sqrt(np.maximum(valeurs[:k], 0)) * 10_000, index=noms),
    }


# --------------------------------------------------------------------------
# Structure par terme : taux à terme, portage et roulement
# --------------------------------------------------------------------------
def taux_a_terme(maturites, taux, depart: float, duree: float) -> float:
    """Taux implicite, vu d'aujourd'hui, d'un placement de `duree` années démarrant dans
    `depart` années : (1 + z2)^t2 = (1 + z1)^t1 · (1 + f)^(t2 − t1)."""
    if duree <= 0:
        return float("nan")
    maturites, taux = np.asarray(maturites, float), np.asarray(taux, float)
    fin = depart + duree
    if depart < 0 or fin > maturites[-1] + 1e-9:
        return float("nan")
    z2 = float(np.interp(fin, maturites, taux))
    if depart <= 1e-9:
        return z2
    z1 = float(np.interp(depart, maturites, taux))
    return ((1 + z2) ** fin / (1 + z1) ** depart) ** (1 / duree) - 1


def courbe_a_terme(maturites, taux, depart: float, tenors=config.TENORS) -> pd.DataFrame:
    """Courbe implicite dans `depart` années, à comparer à la courbe au comptant."""
    lignes = []
    for tenor in tenors:
        comptant = float(np.interp(tenor, maturites, taux, left=np.nan, right=np.nan))
        terme = taux_a_terme(maturites, taux, depart, tenor)
        lignes.append({"Maturité": float(tenor), "Taux au comptant": comptant,
                       "Taux à terme": terme,
                       "Écart (pb)": (terme - comptant) * 10_000})
    return pd.DataFrame(lignes)


def portage_roulement(maturites, taux, horizon: float = 1.0,
                      tenors=config.TENORS) -> pd.DataFrame:
    """Rendement d'une position zéro-coupon tenue `horizon` années à courbe inchangée.

    Pour chaque maturité m > horizon :

      * **portage** : ce que rapporte le taux d'achat sur la période, (1 + z_m)^h − 1 ;
      * **roulement** : le gain de prix d'un titre qui, en vieillissant, se valorise au taux
        de la maturité m − h, plus bas sur une courbe croissante ;
      * **coussin** : la hausse du taux, à l'horizon, qui ramène le rendement de la période à
        zéro. Il mesure la marge d'erreur de la position.

    La courbe inchangée est une hypothèse de travail, pas une prévision.
    """
    maturites, taux = np.asarray(maturites, float), np.asarray(taux, float)
    lignes = []
    for tenor in tenors:
        reste = tenor - horizon
        if reste <= 1e-9 or tenor > maturites[-1] + 1e-9 or reste < maturites[0] - 1e-9:
            continue
        z_achat = float(np.interp(tenor, maturites, taux))
        z_revente = float(np.interp(reste, maturites, taux))
        prix_achat = (1 + z_achat) ** -tenor
        prix_revente = (1 + z_revente) ** -reste
        total = prix_revente / prix_achat - 1
        portage = (1 + z_achat) ** horizon - 1
        # Taux de revente qui annule le gain : prix de revente égal au prix d'achat.
        taux_neutre = prix_achat ** (-1 / reste) - 1
        lignes.append({
            "Maturité": float(tenor), "Taux d'achat": z_achat,
            "Taux de revente (courbe inchangée)": z_revente,
            "Portage": portage, "Roulement": total - portage, "Rendement de la période": total,
            "Rendement annualisé": (1 + total) ** (1 / horizon) - 1,
            "Coussin (pb)": (taux_neutre - z_revente) * 10_000,
        })
    return pd.DataFrame(lignes)
