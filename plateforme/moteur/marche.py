# -*- coding: utf-8 -*-
"""Tables de marché enrichies : titres, transactions, liquidité, univers valorisé, adjudications.

Quatre tables alimentent toute la plateforme. Chacune part d'un jeu de ``traitements/`` et lui
ajoute ce que la valorisation sur courbe permet :

  * ``titres()`` : le référentiel, complété des caractéristiques d'échéancier (jouissance
    vérifiée, différé, régime d'amortissement) ;
  * ``transactions()`` : le marché secondaire avec un rendement recalculé depuis le prix, un
    écart Z à la courbe du jour et le score de fiabilité recalculé sur ces rendements ;
  * ``univers()`` : tous les titres souverains vivants valorisés à la date de référence,
    y compris ceux qui n'ont jamais traité ;
  * ``adjudications()`` : le marché primaire avec la prime payée par rapport à la courbe.
"""
from __future__ import annotations

import functools

import numpy as np
import pandas as pd

from traitements import (calendrier as mod_calendrier, chargement, primaire as mod_primaire,
                         qualite_prix, referentiel)

from .. import config
from . import cache, valorisation as val
from .courbes_avancees import Courbes, courbes

CLASSES_MATURITE = config.CLASSES_MATURITE


def classe_maturite(maturites: pd.Series) -> pd.Series:
    bornes, libelles = CLASSES_MATURITE
    return pd.cut(maturites, bins=bornes, labels=libelles, right=False)


# --------------------------------------------------------------------------
# Titres
# --------------------------------------------------------------------------
@cache.memoriser("titres")
def titres() -> pd.DataFrame:
    """Référentiel des titres, enrichi de ce qu'il faut pour dater leurs flux.

    La date de jouissance vient de la première adjudication de la souche. Elle n'est retenue
    que si elle précède la première transaction observée : sur les anciens codes (A600…), le
    primaire ne connaît que des opérations d'échange de 2020 et donnerait une jouissance
    postérieure à des transactions de 2014.

    Le régime d'amortissement lu au marché secondaire prime sur celui du primaire : quand les
    deux divergent (une vingtaine de souches « ACD » notées « In Fine » au primaire, mais
    porteuses d'un différé), c'est le secondaire qui redonne les rendements publiés.
    """
    base = referentiel.construire_referentiel()
    primaire = chargement.emissions_primaire()
    passees = primaire[(primaire["Catégorie"] == "Passée") & primaire["ISIN"].notna()]
    differes = passees.groupby("ISIN")["Différé (années)"].max()

    secondaire = chargement.marche_secondaire().sort_values("Date de transaction")
    par_isin = secondaire.groupby("ISIN")
    premiere = par_isin["Date de transaction"].min()
    mode_secondaire = par_isin["Mode amortissement"].last()

    isin = base["ISIN"]
    mode_brut = isin.map(mode_secondaire).where(isin.map(mode_secondaire).notna(),
                                                base["Amortissement"])
    base["Mode"] = mode_brut.map(val.sim.normaliser_amortissement)
    base["Différé"] = isin.map(differes).fillna(0).astype(int)

    jouissance = base["Date d'émission"]
    premiere_transaction = isin.map(premiere)
    coherente = (jouissance.notna() & (jouissance < base["Échéance"])
                 & (premiere_transaction.isna() | (jouissance <= premiere_transaction)))
    base["Jouissance"] = jouissance.where(coherente)
    coupon = base["Coupon"].fillna(0.0)
    base["Échéancier exact"] = ((coupon == 0) | (base["Mode"] == val.IN_FINE)
                                | base["Jouissance"].notna())
    base["Classe de maturité"] = classe_maturite(base["Maturité résiduelle (années)"]).astype(str)
    return base


def caracteristiques_par_isin(table: pd.DataFrame) -> dict[str, val.Caracteristiques]:
    """Caractéristiques d'échéancier des titres portant un ISIN et une échéance."""
    utiles = table[table["ISIN"].notna() & table["Échéance"].notna()]
    return {
        ligne.ISIN: val.caracteristiques(ligne.Échéance, ligne.Coupon, ligne.Jouissance,
                                         ligne.Mode, ligne.Différé, ligne.ISIN)
        for ligne in utiles[["ISIN", "Échéance", "Coupon", "Jouissance", "Mode",
                             "Différé"]].itertuples(index=False)}


# --------------------------------------------------------------------------
# Transactions du marché secondaire
# --------------------------------------------------------------------------
@cache.memoriser("transactions")
def transactions() -> pd.DataFrame:
    """Marché secondaire, rendement recalculé depuis le prix et écart à la courbe.

    Colonnes ajoutées :

      * ``Prix total`` : prix moyen publié (pied de coupon) plus coupon couru ;
      * ``Rendement recalculé`` : rendement actuariel Exact/365 qui redonne ce prix. Pour un
        BAT c'est un rendement actuariel et non le taux précompté que publie la source ;
      * ``Rendement retenu`` : le recalculé quand l'échéancier est exact, sinon le publié ;
      * ``Écart Z (pb)`` : marge au-dessus de la courbe zéro-coupon du pays, chaque flux
        étant actualisé au taux de sa date ;
      * ``Score``, ``Motifs``, ``Écart courbe (pb)`` : le classement de
        ``traitements.qualite_prix``, appliqué aux rendements retenus.
    """
    brutes = chargement.marche_secondaire()
    table = titres()
    par_isin = table.dropna(subset=["ISIN"]).drop_duplicates("ISIN").set_index("ISIN")
    jouissances = brutes["ISIN"].map(par_isin["Jouissance"])
    differes = brutes["ISIN"].map(par_isin["Différé"])

    lignes = [
        val.caracteristiques(echeance, coupon, jouissance, mode, differe, isin)
        if pd.notna(echeance) else val.caracteristiques(date)
        for echeance, coupon, jouissance, mode, differe, isin, date in zip(
            brutes["Date d'échéance"], brutes["Coupon"], jouissances,
            brutes["Mode amortissement"], differes, brutes["ISIN"],
            brutes["Date de transaction"])]
    grille = val.construire_grille(lignes, brutes["Date de transaction"])

    prix_total = brutes["Prix moyen"].to_numpy(float) + grille.couru
    recalcule = val.rendement_actuariel(grille, prix_total)
    zero = courbes().matrice(brutes["Pays"].to_numpy(), brutes["Date de transaction"],
                             grille.temps)
    ecart = val.ecart_z(grille, prix_total, zero)

    resultat = brutes.copy()
    resultat["Coupon couru (modèle)"] = grille.couru
    resultat["Prix total"] = np.where(grille.valide, prix_total, np.nan)
    resultat["Rendement publié"] = resultat["Rendement moyen"]
    resultat["Rendement recalculé"] = recalcule
    fiable = grille.exact & np.isfinite(recalcule) & (recalcule > -0.05) & (recalcule < 0.5)
    resultat["Rendement retenu"] = np.where(fiable, recalcule, resultat["Rendement moyen"])
    resultat["Origine du rendement"] = np.where(fiable, "Recalculé depuis le prix",
                                                "Publié par la source")
    resultat["Écart Z (pb)"] = np.where(fiable, ecart * 10_000, np.nan)
    resultat["Vie moyenne (années)"] = np.where(grille.valide, grille.vie_moyenne, np.nan)

    # Le score de fiabilité de traitements/ lit la colonne « YTM » : on lui donne le
    # rendement retenu, sans toucher à sa logique ni à ses seuils.
    evaluees = qualite_prix.evaluer(resultat.assign(YTM=resultat["Rendement retenu"]))
    evaluees["YTM"] = resultat["YTM"]  # colonne d'origine, conservée telle quelle
    evaluees["Mois"] = evaluees["Date de transaction"].dt.to_period("M").dt.to_timestamp()
    evaluees["Semaine"] = (evaluees["Date de transaction"]
                           - pd.to_timedelta(evaluees["Date de transaction"].dt.dayofweek,
                                             unit="D")).dt.normalize()
    evaluees["Score"] = evaluees["Score"].astype(str)
    return evaluees


def filtrer_transactions(donnees: pd.DataFrame, exclure_doublons: bool = True,
                         exclure_non_positifs: bool = True, exclure_atypiques: bool = False,
                         min_transactions: int = 1, volume_min_mds: float = 0.0
                         ) -> pd.DataFrame:
    """Transactions retenues pour l'analyse ; ``attrs["retirees"]`` détaille les exclusions."""
    garde = pd.Series(True, index=donnees.index)
    retirees = {}

    def _retirer(motif: str, masque: pd.Series) -> None:
        nonlocal garde
        masque = masque.fillna(False).astype(bool) & garde
        if masque.any():
            retirees[motif] = int(masque.sum())
        garde &= ~masque

    if exclure_doublons and "Doublon" in donnees:
        _retirer("doublon", donnees["Doublon"])
    if exclure_non_positifs:
        _retirer("rendement nul ou négatif", donnees["Rendement retenu"] <= 0)
    if min_transactions > 1:
        _retirer(f"moins de {min_transactions} transactions",
                 donnees["Nombre de transactions"] < min_transactions)
    if volume_min_mds > 0:
        _retirer("volume sous le seuil", donnees["Volume global (Mds FCFA)"] < volume_min_mds)
    if exclure_atypiques:
        _retirer("prix atypique (C)", donnees["Score"] == qualite_prix.SCORE_C)
    resultat = donnees[garde].copy()
    resultat.attrs["retirees"] = retirees
    return resultat


# --------------------------------------------------------------------------
# Liquidité
# --------------------------------------------------------------------------
def liquidite(donnees: pd.DataFrame, table: pd.DataFrame, date,
              fenetre_jours: int = config.FENETRE_LIQUIDITE_JOURS) -> pd.DataFrame:
    """Activité de chaque titre sur la fenêtre, et classe de liquidité.

    Le classement est une règle lisible plutôt qu'un score opaque :

      * **Liquide** : traité au moins une séance tous les deux mois (6 sur un an) et il y a
        moins de 60 jours. Le seuil est bas parce que le marché l'est : sur un an, 18 titres
        vivants seulement traitent une séance par mois ;
      * **Intermédiaire** : au moins trois séances sur la fenêtre, la dernière à moins de six
        mois ;
      * **Peu liquide** : au moins une séance sur la fenêtre ;
      * **Sans échange** : aucune.

    ``Volume mensuel moyen`` sert ensuite à estimer un délai de cession.
    """
    date = pd.Timestamp(date)
    debut = date - pd.Timedelta(days=fenetre_jours)
    recentes = donnees[(donnees["Date de transaction"] > debut)
                       & (donnees["Date de transaction"] <= date) & donnees["ISIN"].notna()]
    activite = recentes.groupby("ISIN").agg(**{
        "Séances": ("Date de transaction", "nunique"),
        "Transactions": ("Nombre de transactions", "sum"),
        "Volume (Mds FCFA)": ("Volume global (Mds FCFA)", "sum"),
        "Dernier échange": ("Date de transaction", "max"),
    })
    vivants = table[(table["Statut"] == "Vivant") & table["ISIN"].notna()]
    resultat = vivants[["ISIN", "Pays", "Instrument", "Coupon", "Échéance",
                        "Maturité résiduelle (années)", "Encours (Mds FCFA)"]].merge(
        activite, left_on="ISIN", right_index=True, how="left")
    for colonne in ("Séances", "Transactions", "Volume (Mds FCFA)"):
        resultat[colonne] = resultat[colonne].fillna(0.0)
    resultat["Jours depuis le dernier échange"] = (date - resultat["Dernier échange"]).dt.days
    resultat["Rotation"] = (resultat["Volume (Mds FCFA)"]
                            / resultat["Encours (Mds FCFA)"].where(
                                resultat["Encours (Mds FCFA)"] > 0))
    resultat["Volume mensuel moyen (Mds FCFA)"] = (resultat["Volume (Mds FCFA)"]
                                                   / (fenetre_jours / 30.4375))
    seances, age = resultat["Séances"], resultat["Jours depuis le dernier échange"]
    resultat["Liquidité"] = np.select(
        [(seances >= 6) & (age <= 60), (seances >= 3) & (age <= 182), seances >= 1],
        config.CLASSES_LIQUIDITE[:3], default=config.CLASSES_LIQUIDITE[3])
    return resultat.reset_index(drop=True)


# --------------------------------------------------------------------------
# Univers valorisé
# --------------------------------------------------------------------------
def _ecarts_de_valorisation(donnees: pd.DataFrame, date: pd.Timestamp) -> tuple[pd.DataFrame,
                                                                                pd.Series]:
    """Écart Z retenu par titre (dernières transactions) et écart moyen par émetteur.

    Les transactions classées atypiques n'alimentent ni l'un ni l'autre : un prix de
    complaisance ne doit pas devenir un prix de valorisation.
    """
    utiles = donnees[(donnees["Date de transaction"] <= date) & donnees["Écart Z (pb)"].notna()
                     & (donnees["Score"] != qualite_prix.SCORE_C) & donnees["ISIN"].notna()]
    recentes = utiles[utiles["Date de transaction"]
                      > date - pd.Timedelta(days=config.AGE_MAX_TRANSACTION_JOURS)]
    dernieres = recentes.sort_values("Date de transaction").groupby("ISIN").tail(1)
    propres = dernieres.set_index("ISIN")[["Écart Z (pb)", "Date de transaction", "Prix moyen",
                                           "Rendement retenu"]]
    propres.columns = ["Écart propre (pb)", "Dernière transaction", "Dernier prix",
                       "Dernier rendement"]

    fenetre = utiles[utiles["Date de transaction"]
                     > date - pd.Timedelta(days=config.FENETRE_MATRICE_JOURS)]
    par_pays = fenetre.groupby("Pays")["Écart Z (pb)"].agg(["median", "size"])
    matrice = par_pays.loc[par_pays["size"] >= config.MIN_OBSERVATIONS_MATRICE, "median"]
    return propres, matrice


def _perimetre(table: pd.DataFrame, date: pd.Timestamp) -> pd.Series:
    """Titres souverains vivants portant un ISIN."""
    return ((table["Segment"] == chargement.SEGMENT_SOUVERAIN) & table["ISIN"].notna()
            & table["Échéance"].notna() & (table["Échéance"] > date))


def _coupon_connu(table: pd.DataFrame) -> pd.Series:
    """Un bon sans coupon est un zéro-coupon ; une obligation sans coupon est une obligation
    dont la source ne donne pas le taux, et la valoriser comme un zéro-coupon donnerait un
    prix absurde (44 % du pair pour une OAT à 12 ans)."""
    return table["Instrument"].eq("BAT") | table["Coupon"].notna()


def _valorisable(table: pd.DataFrame, date: pd.Timestamp, source: Courbes) -> pd.Series:
    return _perimetre(table, date) & _coupon_connu(table) & table["Pays"].isin(source.pays)


def non_valorises(table: pd.DataFrame, date=None, source: Courbes | None = None
                  ) -> pd.DataFrame:
    """Titres souverains vivants laissés hors de la valorisation, avec le motif."""
    source = source or courbes()
    date = pd.Timestamp(date).normalize() if date is not None else date_de_reference()
    ecartes = table[_perimetre(table, date) & ~_valorisable(table, date, source)].copy()
    ecartes["Motif"] = np.where(~_coupon_connu(ecartes), "Coupon absent de la source",
                                "Aucune courbe publiée pour l'émetteur")
    return ecartes[["ISIN", "Pays", "Instrument", "Échéance", "Encours (Mds FCFA)",
                    "Motif"]].reset_index(drop=True)


def valoriser_titres(table: pd.DataFrame, donnees: pd.DataFrame, date,
                     source: Courbes | None = None) -> pd.DataFrame:
    """Valorise à `date` les titres souverains vivants de `table`.

    Chaque titre est actualisé sur la courbe de son émetteur, augmentée d'un écart choisi
    dans cet ordre, et la colonne ``Source de l'écart`` dit lequel :

      1. **Transaction récente** : l'écart Z de sa dernière transaction fiable de moins de
         six mois ;
      2. **Matrice émetteur** : l'écart médian des transactions fiables de l'émetteur sur six
         mois, quand il y en a assez ;
      3. **Courbe seule** : aucun écart, faute d'observation.

    C'est une valorisation par modèle : elle donne un prix à tout titre, y compris ceux qui
    ne traitent pas, et elle ne remplace pas une cotation.
    """
    source = source or courbes()
    date = pd.Timestamp(date).normalize()
    retenus = table[_valorisable(table, date, source)].copy()
    if retenus.empty:
        return retenus
    lignes = [val.caracteristiques(l.Échéance, l.Coupon, l.Jouissance, l.Mode, l.Différé, l.ISIN)
              for l in retenus[["ISIN", "Échéance", "Coupon", "Jouissance", "Mode",
                                "Différé"]].itertuples(index=False)]
    grille = val.construire_grille(lignes, date)
    zero = source.matrice(retenus["Pays"].to_numpy(), date, grille.temps)

    propres, matrice = _ecarts_de_valorisation(donnees, date)
    retenus = retenus.join(propres, on="ISIN")
    ecart_matrice = retenus["Pays"].map(matrice)
    retenus["Source de l'écart"] = np.select(
        [retenus["Écart propre (pb)"].notna(), ecart_matrice.notna()],
        ["Transaction récente", "Matrice émetteur"], default="Courbe seule")
    retenus["Écart retenu (pb)"] = (retenus["Écart propre (pb)"].fillna(ecart_matrice)
                                    .fillna(0.0))
    ecart = retenus["Écart retenu (pb)"].to_numpy(float) / 10_000

    mesures = val.sensibilites(grille, zero, ecart)
    prix = mesures["Prix total"]
    retenus["Coupon couru"] = grille.couru
    retenus["Prix total"] = prix
    retenus["Prix pied de coupon"] = prix - grille.couru
    retenus["Rendement"] = val.rendement_actuariel(grille, prix)
    retenus["Taux de courbe"] = source.matrice(retenus["Pays"].to_numpy(), date,
                                               grille.vie_moyenne[:, None])[:, 0]
    retenus["Duration"] = mesures["Duration"]
    retenus["Duration Macaulay"] = mesures["Duration Macaulay"]
    retenus["Convexité"] = mesures["Convexité"]
    retenus["Maturité (années)"] = grille.maturite
    retenus["Vie moyenne (années)"] = grille.vie_moyenne
    retenus["Classe de maturité"] = classe_maturite(retenus["Vie moyenne (années)"]).astype(str)
    retenus["Nominal résiduel"] = grille.residuel
    # DV01 pour 1 M FCFA de nominal : perte de valeur pour 1 pb de hausse de la courbe.
    retenus["DV01 (FCFA / M nominal)"] = mesures["Duration"] * prix * 100.0
    for k, tenor in enumerate(mesures["Maturités clés"]):
        retenus[f"Clé {tenor:g}"] = mesures["Taux clés"][:, k]
    retenus["Date de valorisation"] = date
    retenus["Date de courbe"] = [source.date_applicable(p, date) for p in retenus["Pays"]]
    retenus["Valeur (Mds FCFA)"] = retenus["Encours (Mds FCFA)"] * prix
    return retenus[np.isfinite(prix)].reset_index(drop=True)


@cache.memoriser("univers")
def univers() -> pd.DataFrame:
    """Titres souverains vivants valorisés à la date de référence, avec leur liquidité."""
    table, donnees = titres(), transactions()
    date = date_de_reference()
    valorises = valoriser_titres(table, donnees, date)
    classes = liquidite(donnees, table, date)[
        ["ISIN", "Séances", "Volume (Mds FCFA)", "Dernier échange",
         "Jours depuis le dernier échange", "Rotation", "Volume mensuel moyen (Mds FCFA)",
         "Liquidité"]]
    return valorises.merge(classes.rename(columns={
        "Volume (Mds FCFA)": "Volume 12 mois (Mds FCFA)"}), on="ISIN", how="left")


@functools.lru_cache(maxsize=8)
def _univers_passe(date: pd.Timestamp) -> pd.DataFrame:
    table, donnees = titres(), transactions()
    # Le référentiel décrit les titres d'aujourd'hui : on écarte ceux qui n'étaient pas encore
    # émis et l'on remet vivants ceux qui l'étaient à la date et sont échus depuis.
    emis = table["Date d'émission"].isna() | (table["Date d'émission"] <= date)
    table = table[emis].copy()
    vivant = table["Échéance"].notna() & (table["Échéance"] > date)
    table.loc[vivant, "Statut"] = "Vivant"
    donnees = donnees[donnees["Date de transaction"] <= date]
    valorises = valoriser_titres(table, donnees, date)
    classes = liquidite(donnees, table, date)[
        ["ISIN", "Séances", "Volume (Mds FCFA)", "Dernier échange",
         "Jours depuis le dernier échange", "Rotation", "Volume mensuel moyen (Mds FCFA)",
         "Liquidité"]]
    return valorises.merge(classes.rename(columns={
        "Volume (Mds FCFA)": "Volume 12 mois (Mds FCFA)"}), on="ISIN", how="left")


def date_de_valorisation(date=None) -> pd.Timestamp:
    """Dernière courbe publiée à `date` (par défaut : la date de référence)."""
    reference = date_de_reference()
    if date is None:
        return reference
    date = pd.Timestamp(date).normalize()
    if date >= reference:
        return reference
    dates = courbes().dates()
    anterieures = dates[dates <= date]
    return pd.Timestamp(anterieures.max()) if len(anterieures) else pd.Timestamp(dates.min())


def univers_a_date(date=None) -> pd.DataFrame:
    """Univers valorisé tel qu'il se présentait à `date`, sur la dernière courbe publiée à
    cette date et les seules transactions connues alors.

    Limite : l'encours de chaque titre est celui d'aujourd'hui (la source ne donne pas
    l'historique des encours), ce qui pèse sur les pondérations de l'univers.
    """
    date = date_de_valorisation(date)
    if date >= date_de_reference():
        return univers()
    return _univers_passe(date).copy()


def date_de_reference() -> pd.Timestamp:
    """Date à laquelle la plateforme valorise : la dernière courbe publiée.

    Valoriser à une date postérieure à la courbe ferait vieillir les titres sans faire
    bouger les taux ; on s'aligne donc sur la publication la plus récente, et l'en-tête de
    chaque page rappelle cette date.
    """
    derniere = courbes().derniere_date()
    return derniere if derniere is not None else chargement.date_reference()


# --------------------------------------------------------------------------
# Marché primaire
# --------------------------------------------------------------------------
def _tenor_standard(maturites: pd.Series) -> pd.Series:
    """Maturité standard la plus proche (3 mois, 6 mois, 1, 2, 3, 5, 7, 10 ans)."""
    grille = np.array(config.TENORS)
    valeurs = maturites.to_numpy(float)
    indices = np.abs(valeurs[:, None] - grille[None, :]).argmin(axis=1)
    return pd.Series(np.where(np.isnan(valeurs), np.nan, grille[indices]), index=maturites.index)


@cache.memoriser("adjudications")
def adjudications() -> pd.DataFrame:
    """Adjudications classiques passées, situées par rapport à la courbe de la veille.

    Colonnes ajoutées :

      * ``Rendement actuariel`` : le rendement moyen pondéré des OAT, et pour les BAT le
        rendement monétaire Exact/360 converti en actuariel Exact/365, seul comparable à
        une courbe zéro-coupon ;
      * ``Taux de courbe`` : taux de l'émetteur à la maturité du titre, lu sur la dernière
        courbe publiée **avant** l'opération ;
      * ``Prime à l'émission (pb)`` : rendement actuariel moins taux de courbe. Positive,
        l'émetteur a payé plus que ne l'indiquait sa courbe pour placer le titre ;
      * ``Variation (pb)`` : écart au rendement de l'adjudication précédente du même
        émetteur sur la même maturité standard.
    """
    source = courbes()
    detail = chargement.emissions_primaire_retenues().copy()
    detail = detail[detail["Date de l'opération"].notna()
                    & detail["Maturité (années)"].notna()].copy()
    rendement = detail["Rendement moyen pondéré (déc.)"]
    jours = (detail["Échéance"] - detail["Date de valeur"]).dt.days
    est_bat = detail["Instrument"].eq("BAT") & jours.gt(0)
    prix_bat = 1 / (1 + rendement * jours / 360.0)
    with np.errstate(invalid="ignore", divide="ignore"):
        detail["Rendement actuariel"] = np.where(est_bat, prix_bat ** (-365.0 / jours) - 1,
                                                 rendement)

    veille = detail["Date de l'opération"] - pd.Timedelta(days=1)
    maturites = detail["Maturité (années)"].to_numpy(float)[:, None]
    detail["Taux de courbe"] = source.matrice(detail["Pays"].to_numpy(), veille,
                                              maturites)[:, 0]
    detail["Prime à l'émission (pb)"] = (detail["Rendement actuariel"]
                                         - detail["Taux de courbe"]) * 10_000
    detail["Maturité standard"] = _tenor_standard(detail["Maturité (années)"])
    detail["Classe de maturité"] = classe_maturite(detail["Maturité (années)"]).astype(str)
    detail = detail.sort_values(["Pays", "Maturité standard", "Date de l'opération"])
    detail["Variation (pb)"] = (detail.groupby(["Pays", "Maturité standard"])
                                ["Rendement actuariel"].diff() * 10_000)
    detail["Semaine"] = (detail["Date de l'opération"]
                         - pd.to_timedelta(detail["Date de l'opération"].dt.dayofweek,
                                           unit="D")).dt.normalize()
    detail["Mois de l'opération"] = (detail["Date de l'opération"].dt.to_period("M")
                                     .dt.to_timestamp())
    return detail.sort_values("Date de l'opération").reset_index(drop=True)


def operations(detail: pd.DataFrame) -> pd.DataFrame:
    """Une ligne par opération d'adjudication : montants de l'opération entière, taux pondérés.

    Les montants annoncé, soumis et retenu sont ceux de l'opération (répétés à l'identique
    sur chacun de ses titres) : on ne garde que le premier titre pour ne pas les compter
    plusieurs fois.
    """
    if detail.empty:
        return detail
    poids = detail["Montant retenu (Mds FCFA)"].clip(lower=0)
    pondere = detail.assign(_p=poids, _r=detail["Rendement actuariel"] * poids,
                            _m=detail["Maturité (années)"] * poids,
                            _c=detail["Prime à l'émission (pb)"] * poids.where(
                                detail["Prime à l'émission (pb)"].notna()),
                            _pc=poids.where(detail["Prime à l'émission (pb)"].notna()))
    cles = ["Opération", "Date de l'opération", "Pays"]
    agregats = pondere.groupby(cles, sort=False).agg(
        _p=("_p", "sum"), _r=("_r", "sum"), _m=("_m", "sum"), _c=("_c", "sum"),
        _pc=("_pc", "sum"), titres=("ISIN", "size"),
        instruments=("Instrument", lambda s: " + ".join(sorted(set(s.dropna())))))
    entetes = detail[detail["Premier titre de l'opération"].fillna(False)].set_index(cles)
    resultat = entetes[["Montant annoncé opération (Mds FCFA)",
                        "Montant soumis opération (Mds FCFA)",
                        "Montant retenu opération (Mds FCFA)", "Taux de couverture",
                        "Semaine", "Mois de l'opération", "Lien"]].join(agregats, how="left")
    resultat = resultat.rename(columns={
        "Montant annoncé opération (Mds FCFA)": "Annoncé (Mds FCFA)",
        "Montant soumis opération (Mds FCFA)": "Soumis (Mds FCFA)",
        "Montant retenu opération (Mds FCFA)": "Retenu (Mds FCFA)",
        "titres": "Titres", "instruments": "Instruments"})
    with np.errstate(invalid="ignore", divide="ignore"):
        resultat["Rendement moyen"] = resultat["_r"] / resultat["_p"].where(resultat["_p"] > 0)
        resultat["Maturité moyenne (années)"] = (resultat["_m"]
                                                 / resultat["_p"].where(resultat["_p"] > 0))
        resultat["Prime à l'émission (pb)"] = (resultat["_c"]
                                               / resultat["_pc"].where(resultat["_pc"] > 0))
        resultat["Taux de réalisation"] = (resultat["Retenu (Mds FCFA)"]
                                           / resultat["Annoncé (Mds FCFA)"].where(
                                               resultat["Annoncé (Mds FCFA)"] > 0))
    return (resultat.drop(columns=["_p", "_r", "_m", "_c", "_pc"]).reset_index()
            .sort_values("Date de l'opération").reset_index(drop=True))


def synthese_primaire(ops: pd.DataFrame) -> dict:
    """Indicateurs d'un ensemble d'opérations.

    Deux couvertures sont rendues. La « Couverture globale », chiffre de tête, rapporte le
    total soumis au total annoncé : c'est une moyenne des couvertures pondérée par les
    montants annoncés, qui mesure la demande en milliards. La « Couverture médiane » est la
    médiane des couvertures opération par opération : elle donne l'opération typique, sans
    se laisser tirer par une petite émission couverte plusieurs centaines de fois.
    """
    if ops.empty:
        return {"Opérations": 0, "Annoncé": 0.0, "Soumis": 0.0, "Retenu": 0.0,
                "Couverture médiane": np.nan, "Couverture globale": np.nan,
                "Taux de réalisation": np.nan, "Rendement moyen": np.nan,
                "Maturité moyenne": np.nan, "Prime médiane (pb)": np.nan}
    annonce, soumis = ops["Annoncé (Mds FCFA)"].sum(), ops["Soumis (Mds FCFA)"].sum()
    retenu = ops["Retenu (Mds FCFA)"].sum()
    poids = ops["Retenu (Mds FCFA)"].clip(lower=0)

    def _pondere(colonne: str) -> float:
        valides = ops[colonne].notna() & (poids > 0)
        return (float(np.average(ops.loc[valides, colonne], weights=poids[valides]))
                if valides.any() else float("nan"))

    return {
        "Opérations": int(len(ops)), "Annoncé": float(annonce), "Soumis": float(soumis),
        "Retenu": float(retenu),
        "Couverture médiane": float(ops["Taux de couverture"].median()),
        "Couverture globale": float(soumis / annonce) if annonce > 0 else np.nan,
        "Taux de réalisation": float(retenu / annonce) if annonce > 0 else np.nan,
        "Rendement moyen": _pondere("Rendement moyen"),
        "Maturité moyenne": _pondere("Maturité moyenne (années)"),
        "Prime médiane (pb)": float(ops["Prime à l'émission (pb)"].median()),
    }


def grille_des_taux(detail: pd.DataFrame, date, fenetre_jours: int = 91) -> pd.DataFrame:
    """Dernier rendement servi par pays et par maturité standard, sur la fenêtre.

    Tableau large (pays en lignes, maturités en colonnes) : c'est la « grille » de ce que
    paie aujourd'hui chaque Trésor, à lire à côté de sa courbe.
    """
    date = pd.Timestamp(date)
    recents = detail[(detail["Date de l'opération"] <= date)
                     & (detail["Date de l'opération"] > date - pd.Timedelta(days=fenetre_jours))]
    if recents.empty:
        return pd.DataFrame()
    derniers = (recents.sort_values("Date de l'opération")
                .groupby(["Pays", "Maturité standard"]).tail(1))
    grille = derniers.pivot(index="Pays", columns="Maturité standard",
                            values="Rendement actuariel")
    return grille.reindex([p for p in config.PAYS if p in grille.index])


def cumul_annuel(ops: pd.DataFrame) -> pd.DataFrame:
    """Montants retenus cumulés depuis le 1er janvier, par année et jour de l'année."""
    if ops.empty:
        return pd.DataFrame(columns=["Année", "Jour", "Cumul (Mds FCFA)"])
    cadre = ops[["Date de l'opération", "Retenu (Mds FCFA)"]].dropna().copy()
    cadre["Année"] = cadre["Date de l'opération"].dt.year
    cadre["Jour"] = cadre["Date de l'opération"].dt.dayofyear
    cadre = cadre.groupby(["Année", "Jour"], as_index=False)["Retenu (Mds FCFA)"].sum()
    cadre["Cumul (Mds FCFA)"] = cadre.groupby("Année")["Retenu (Mds FCFA)"].cumsum()
    return cadre[["Année", "Jour", "Cumul (Mds FCFA)"]]


# --------------------------------------------------------------------------
# Remboursements et offre à venir
# --------------------------------------------------------------------------
def tombees(table: pd.DataFrame, date) -> pd.DataFrame:
    """Encours arrivant à échéance, titre par titre, à partir de `date`.

    Lecture au capital final : un amortissable est compté en entier à son échéance, ce qui
    surestime légèrement les dernières années de la poignée de souches concernées.
    """
    date = pd.Timestamp(date)
    vivants = table[(table["Segment"] == chargement.SEGMENT_SOUVERAIN)
                    & (table["Échéance"] > date) & table["Encours (Mds FCFA)"].notna()
                    & table["Pays"].isin(config.PAYS)]
    cadre = vivants[["ISIN", "Pays", "Instrument", "Échéance", "Encours (Mds FCFA)",
                     "Encours estimé"]].copy()
    cadre["Année"] = cadre["Échéance"].dt.year
    cadre["Mois"] = cadre["Échéance"].dt.to_period("M").dt.to_timestamp()
    return cadre.sort_values("Échéance").reset_index(drop=True)


def offre_nette(table: pd.DataFrame, date, semaines: int = 8,
                agenda: pd.DataFrame | None = None) -> pd.DataFrame:
    """Émissions programmées et tombées de capital, semaine par semaine et pays par pays.

    L'offre nette (émissions moins tombées) dit si un Trésor vient chercher de l'argent
    frais ou s'il refinance ce qui arrive à échéance. Les enveloppes des séances seulement
    planifiées sont indicatives.
    """
    date = pd.Timestamp(date).normalize()
    fin = date + pd.Timedelta(weeks=semaines)
    agenda = mod_calendrier.agenda() if agenda is None else agenda
    agenda = agenda[(agenda["Date"] >= date) & (agenda["Date"] < fin) & agenda["Pays"].notna()]
    lundi = lambda dates: (dates - pd.to_timedelta(dates.dt.dayofweek, unit="D")).dt.normalize()
    emissions = (agenda.assign(Semaine=lundi(agenda["Date"]))
                 .groupby(["Semaine", "Pays"])["Enveloppe (Mds FCFA)"].sum()
                 .rename("Émissions (Mds FCFA)"))
    echeances = tombees(table, date)
    echeances = echeances[echeances["Échéance"] < fin]
    remboursements = (echeances.assign(Semaine=lundi(echeances["Échéance"]))
                      .groupby(["Semaine", "Pays"])["Encours (Mds FCFA)"].sum()
                      .rename("Tombées (Mds FCFA)"))
    resultat = pd.concat([emissions, remboursements], axis=1).fillna(0.0).reset_index()
    resultat["Offre nette (Mds FCFA)"] = (resultat["Émissions (Mds FCFA)"]
                                          - resultat["Tombées (Mds FCFA)"])
    return resultat.sort_values(["Semaine", "Pays"]).reset_index(drop=True)


def operations_toutes() -> pd.DataFrame:
    """Toutes les opérations passées de la source (rachats et échanges compris), au grain de
    l'opération : sert au décompte et à la tenue du calendrier, pas aux taux."""
    return mod_primaire.operations()
