# -*- coding: utf-8 -*-
"""Portefeuille : positions, valorisation, expositions, flux et contrôle de limites.

Un portefeuille est une liste de positions (ISIN, nominal détenu). Tout le reste se déduit de
l'univers valorisé : prix, rendement, duration et liquidité viennent du même moteur que pour
le marché, ce qui rend le portefeuille directement comparable à son univers.

Le nominal saisi est le nominal **résiduel** détenu aujourd'hui, en FCFA : c'est celui que
montre un relevé de compte-titres, y compris sur un amortissable déjà entamé.
"""
from __future__ import annotations

import io
import unicodedata
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .. import config
from . import valorisation as val
from .courbes_avancees import Courbes, courbes

COLONNES = ["ISIN", "Nominal (FCFA)", "Prix de revient (%)", "Date d'achat"]

#: Graphies acceptées à l'import pour chaque colonne (comparées sans accent ni casse).
_ALIAS = {
    "ISIN": ("isin", "code isin", "code", "titre", "identifiant"),
    "Nominal (FCFA)": ("nominal (fcfa)", "nominal", "montant nominal", "montant", "encours",
                       "nominal fcfa", "valeur nominale"),
    "Prix de revient (%)": ("prix de revient (%)", "prix de revient", "prix d'achat", "prix",
                            "pru", "cours d'achat"),
    "Date d'achat": ("date d'achat", "date achat", "date", "date d'acquisition",
                     "date de valeur"),
}


def _cle(texte) -> str:
    nfkd = unicodedata.normalize("NFKD", str(texte)).replace("’", "'")
    return "".join(c for c in nfkd if not unicodedata.combining(c)).lower().strip()


def _nombre(valeur) -> float:
    """« 1 500 000 000 », « 98,75 » ou 98.75 -> nombre."""
    if valeur is None or (isinstance(valeur, float) and np.isnan(valeur)):
        return np.nan
    if isinstance(valeur, (int, float, np.integer, np.floating)):
        return float(valeur)
    texte = (str(valeur).replace(" ", "").replace(" ", "").replace(" ", "")
             .replace("%", ""))
    if "," in texte and "." in texte:
        texte = texte.replace(".", "")
    try:
        return float(texte.replace(",", "."))
    except ValueError:
        return np.nan


def normaliser(brut: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """Ramène un tableau importé aux colonnes attendues ; renvoie aussi les anomalies lues.

    Un prix de revient saisi en fraction (0,9875) est accepté et converti en pourcentage.
    Les lignes d'un même ISIN sont regroupées, le prix de revient étant pondéré par le nominal.
    """
    anomalies: list[str] = []
    correspondance = {}
    for colonne in brut.columns:
        cle = _cle(colonne)
        for cible, alias in _ALIAS.items():
            if cle in alias and cible not in correspondance.values():
                correspondance[colonne] = cible
                break
    cadre = brut.rename(columns=correspondance)
    if "ISIN" not in cadre or "Nominal (FCFA)" not in cadre:
        return (pd.DataFrame(columns=COLONNES),
                ["Colonnes « ISIN » et « Nominal (FCFA) » introuvables dans le fichier."])

    cadre = cadre[[c for c in COLONNES if c in cadre.columns]].copy()
    cadre["ISIN"] = cadre["ISIN"].astype(str).str.strip().str.upper()
    cadre = cadre[~cadre["ISIN"].isin(["", "NAN", "NONE"])]
    cadre["Nominal (FCFA)"] = cadre["Nominal (FCFA)"].map(_nombre)
    invalides = cadre["Nominal (FCFA)"].isna() | (cadre["Nominal (FCFA)"] <= 0)
    if invalides.any():
        anomalies.append(f"{int(invalides.sum())} ligne(s) sans nominal positif, écartée(s).")
    cadre = cadre[~invalides]

    if "Prix de revient (%)" in cadre:
        prix = cadre["Prix de revient (%)"].map(_nombre)
        cadre["Prix de revient (%)"] = np.where(prix < 2, prix * 100, prix)
    else:
        cadre["Prix de revient (%)"] = np.nan
    if "Date d'achat" in cadre:
        cadre["Date d'achat"] = pd.to_datetime(cadre["Date d'achat"], errors="coerce",
                                               dayfirst=True)
    else:
        cadre["Date d'achat"] = pd.NaT

    if cadre["ISIN"].duplicated().any():
        anomalies.append("Plusieurs lignes pour un même ISIN : elles ont été regroupées.")
        poids = cadre["Nominal (FCFA)"]
        cadre = cadre.assign(_pp=cadre["Prix de revient (%)"] * poids,
                             _p=poids.where(cadre["Prix de revient (%)"].notna()))
        groupe = cadre.groupby("ISIN", sort=False).agg(**{
            "Nominal (FCFA)": ("Nominal (FCFA)", "sum"), "_pp": ("_pp", "sum"),
            "_p": ("_p", "sum"), "Date d'achat": ("Date d'achat", "min")}).reset_index()
        groupe["Prix de revient (%)"] = groupe["_pp"] / groupe["_p"].where(groupe["_p"] > 0)
        cadre = groupe
    return cadre[COLONNES].reset_index(drop=True), anomalies


def lire_fichier(contenu: bytes, nom: str) -> tuple[pd.DataFrame, list[str]]:
    """Lit un portefeuille au format CSV (virgule ou point-virgule) ou Excel."""
    try:
        if nom.lower().endswith((".xlsx", ".xls")):
            brut = pd.read_excel(io.BytesIO(contenu))
        else:
            texte = contenu.decode("utf-8-sig", errors="replace")
            separateur = ";" if texte.count(";") > texte.count(",") else ","
            brut = pd.read_csv(io.StringIO(texte), sep=separateur, dtype=str)
    except Exception as erreur:
        return pd.DataFrame(columns=COLONNES), [f"Fichier illisible : {erreur}"]
    return normaliser(brut)


def modele_csv() -> bytes:
    """Fichier modèle d'import, lisible tel quel dans Excel en version française."""
    lignes = ["ISIN;Nominal (FCFA);Prix de revient (%);Date d'achat",
              "CI0000009296;2000000000;99,70;15/06/2026",
              "SN0000005042;1500000000;96,50;02/03/2026"]
    return ("\n".join(lignes) + "\n").encode("utf-8-sig")


# --------------------------------------------------------------------------
# Portefeuille de démonstration
# --------------------------------------------------------------------------
#: Répartition visée du portefeuille de démonstration, proche du poids des émetteurs.
_POIDS_DEMO = {"Côte d'Ivoire": 0.30, "Sénégal": 0.22, "Burkina Faso": 0.12, "Mali": 0.10,
               "Bénin": 0.08, "Togo": 0.08, "Niger": 0.06, "Guinée-Bissau": 0.04}


def demonstration(univers: pd.DataFrame, taille: float = 50e9) -> pd.DataFrame:
    """Portefeuille fictif de 50 Mds FCFA, construit sur les titres les plus traités.

    Sert à parcourir l'application sans rien importer. La sélection est déterministe : pour
    chaque émetteur, les titres les plus actifs de chaque classe de maturité, sans tirage
    aléatoire, afin que deux utilisateurs voient les mêmes chiffres.
    """
    lignes = []
    for pays, poids in _POIDS_DEMO.items():
        candidats = univers[(univers["Pays"] == pays) & univers["Prix total"].notna()
                            & (univers["Maturité (années)"] > 0.25)]
        if candidats.empty:
            continue
        candidats = candidats.sort_values(["Séances", "Encours (Mds FCFA)", "ISIN"],
                                          ascending=[False, False, True])
        choisis = candidats.groupby("Classe de maturité", sort=False).head(1)
        nombre = 4 if poids >= 0.2 else 3 if poids >= 0.08 else 2
        choisis = pd.concat([choisis, candidats.drop(choisis.index)]).head(nombre)
        parts = np.linspace(1.4, 0.6, len(choisis))
        parts = parts / parts.sum()
        for (_, titre), part in zip(choisis.iterrows(), parts):
            nominal = round(taille * poids * part / 50e6) * 50e6
            # Plafonné à 5 % de l'encours : une position plus lourde ne serait pas crédible.
            plafond = (titre["Encours (Mds FCFA)"] or 0) * 1e9 * 0.05
            if plafond > 0:
                nominal = min(nominal, max(round(plafond / 50e6) * 50e6, 50e6))
            decalage = ((sum(ord(c) for c in titre["ISIN"]) % 9) - 4) * 0.15
            lignes.append({
                "ISIN": titre["ISIN"], "Nominal (FCFA)": float(nominal),
                "Prix de revient (%)": round(titre["Prix pied de coupon"] * 100 + decalage, 2),
                "Date d'achat": (pd.Timestamp(titre["Date de valorisation"])
                                 - pd.Timedelta(days=60 + (sum(ord(c) for c in titre["ISIN"])
                                                           % 240))).normalize()})
    return pd.DataFrame(lignes, columns=COLONNES)


# --------------------------------------------------------------------------
# Valorisation
# --------------------------------------------------------------------------
def valoriser(positions: pd.DataFrame, univers: pd.DataFrame) -> pd.DataFrame:
    """Joint les positions à l'univers valorisé et calcule leurs montants.

    ``attrs["rejets"]`` liste les ISIN sans valorisation : titre échu, hors du périmètre des
    adjudications souveraines, ou code inconnu.
    """
    if positions.empty:
        vide = pd.DataFrame(columns=list(univers.columns) + COLONNES[1:])
        vide.attrs["rejets"] = []
        return vide
    cadre = positions.merge(univers, on="ISIN", how="left")
    rejets = cadre.loc[cadre["Prix total"].isna(), "ISIN"].tolist()
    cadre = cadre[cadre["Prix total"].notna()].copy()
    cadre["Valeur (FCFA)"] = cadre["Nominal (FCFA)"] * cadre["Prix total"]
    cadre["Couru (FCFA)"] = cadre["Nominal (FCFA)"] * cadre["Coupon couru"]
    total = cadre["Valeur (FCFA)"].sum()
    cadre["Poids"] = cadre["Valeur (FCFA)"] / total if total else np.nan
    cadre["DV01 (FCFA)"] = cadre["Duration"] * cadre["Valeur (FCFA)"] * 1e-4
    cadre["Contribution à la duration"] = cadre["Poids"] * cadre["Duration"]
    cadre["Plus-value latente (FCFA)"] = (
        (cadre["Prix pied de coupon"] - cadre["Prix de revient (%)"] / 100.0)
        * cadre["Nominal (FCFA)"])
    cadre = cadre.sort_values("Valeur (FCFA)", ascending=False).reset_index(drop=True)
    cadre.attrs["rejets"] = rejets
    return cadre


def _moyenne(cadre: pd.DataFrame, colonne: str, poids: str = "Valeur (FCFA)") -> float:
    valides = cadre[colonne].notna() & (cadre[poids] > 0)
    if not valides.any():
        return float("nan")
    return float(np.average(cadre.loc[valides, colonne], weights=cadre.loc[valides, poids]))


def herfindahl(poids: pd.Series) -> float:
    """Indice de concentration (somme des carrés des poids), de 1/n à 1."""
    poids = poids.dropna()
    return float((poids ** 2).sum()) if len(poids) else float("nan")


def synthese(valorise: pd.DataFrame) -> dict:
    """Indicateurs de tête. Les moyennes sont pondérées par la valeur de marché."""
    if valorise.empty:
        return {}
    valeur = float(valorise["Valeur (FCFA)"].sum())
    par_pays = valorise.groupby("Pays")["Valeur (FCFA)"].sum() / valeur
    liquides = valorise["Liquidité"].isin(config.CLASSES_LIQUIDITE[:2])
    cout = valorise["Prix de revient (%)"].notna()
    return {
        "Valeur": valeur,
        "Nominal": float(valorise["Nominal (FCFA)"].sum()),
        "Coupon couru": float(valorise["Couru (FCFA)"].sum()),
        "Lignes": int(len(valorise)),
        "Émetteurs": int(valorise["Pays"].nunique()),
        "Rendement": _moyenne(valorise, "Rendement"),
        "Coupon moyen": _moyenne(valorise.assign(Coupon=valorise["Coupon"].fillna(0)), "Coupon"),
        "Duration": _moyenne(valorise, "Duration"),
        "Convexité": _moyenne(valorise, "Convexité"),
        "Vie moyenne": _moyenne(valorise, "Vie moyenne (années)"),
        "Écart moyen (pb)": _moyenne(valorise, "Écart retenu (pb)"),
        "DV01": float(valorise["DV01 (FCFA)"].sum()),
        "Plus-value latente": (float(valorise.loc[cout, "Plus-value latente (FCFA)"].sum())
                               if cout.any() else float("nan")),
        "Part liquide": float(valorise.loc[liquides, "Valeur (FCFA)"].sum() / valeur),
        "Part valorisée sur transaction": float(
            valorise.loc[valorise["Source de l'écart"] == "Transaction récente",
                         "Valeur (FCFA)"].sum() / valeur),
        "Part sans prix": float(
            valorise.loc[valorise["Source de l'écart"] == "Courbe seule",
                         "Valeur (FCFA)"].sum() / valeur),
        "Premier émetteur": par_pays.idxmax(),
        "Poids du premier émetteur": float(par_pays.max()),
        "Poids de la première ligne": float(valorise["Poids"].max()),
        "Concentration émetteurs": herfindahl(par_pays),
        "Concentration lignes": herfindahl(valorise["Poids"]),
    }


def expositions(valorise: pd.DataFrame, cle: str, reference: pd.DataFrame | None = None,
                ordre: list[str] | None = None) -> pd.DataFrame:
    """Ventilation du portefeuille selon `cle`, et écart à l'univers de référence.

    `reference` est l'univers valorisé : son poids est celui de l'encours en valeur. L'écart
    de poids et l'écart de contribution à la duration sont les deux paris du portefeuille.
    """
    colonnes = [cle, "Lignes", "Valeur (FCFA)", "Poids", "Duration", "Rendement",
                "Contribution à la duration", "DV01 (FCFA)"]
    if valorise.empty or cle not in valorise.columns:
        return pd.DataFrame(columns=colonnes)
    total = valorise["Valeur (FCFA)"].sum()
    lignes = []
    for modalite, groupe in valorise.groupby(cle, observed=True, sort=False):
        lignes.append({
            cle: modalite, "Lignes": len(groupe),
            "Valeur (FCFA)": groupe["Valeur (FCFA)"].sum(),
            "Poids": groupe["Valeur (FCFA)"].sum() / total,
            "Duration": _moyenne(groupe, "Duration"), "Rendement": _moyenne(groupe, "Rendement"),
            "Contribution à la duration": groupe["Contribution à la duration"].sum(),
            "DV01 (FCFA)": groupe["DV01 (FCFA)"].sum()})
    resultat = pd.DataFrame(lignes, columns=colonnes)
    if reference is not None and not reference.empty and cle in reference.columns:
        valeur_ref = reference["Valeur (Mds FCFA)"]
        base = reference.assign(_v=valeur_ref, _d=valeur_ref * reference["Duration"])
        agrege = base.groupby(cle, observed=True).agg(_v=("_v", "sum"), _d=("_d", "sum"))
        agrege["Poids de l'univers"] = agrege["_v"] / valeur_ref.sum()
        agrege["Contribution de l'univers"] = agrege["_d"] / valeur_ref.sum()
        agrege = agrege[["Poids de l'univers", "Contribution de l'univers"]].reset_index()
        resultat = resultat.merge(agrege, on=cle, how="outer")
        for colonne in ("Poids", "Contribution à la duration", "Valeur (FCFA)",
                        "DV01 (FCFA)", "Lignes", "Poids de l'univers",
                        "Contribution de l'univers"):
            resultat[colonne] = resultat[colonne].fillna(0.0)
        resultat["Écart de poids"] = resultat["Poids"] - resultat["Poids de l'univers"]
        resultat["Écart de duration"] = (resultat["Contribution à la duration"]
                                         - resultat["Contribution de l'univers"])
    if ordre:
        rang = {nom: i for i, nom in enumerate(ordre)}
        resultat = resultat.sort_values(cle, key=lambda s: s.map(rang).fillna(len(rang)))
    else:
        resultat = resultat.sort_values("Valeur (FCFA)", ascending=False)
    return resultat.reset_index(drop=True)


# --------------------------------------------------------------------------
# Flux à venir
# --------------------------------------------------------------------------
def flux_a_venir(valorise: pd.DataFrame, date=None) -> pd.DataFrame:
    """Coupons et remboursements attendus, ligne par ligne, en FCFA.

    C'est l'échéancier de trésorerie du portefeuille : ce qui tombe, quand, et de qui.
    """
    colonnes = ["Date", "ISIN", "Pays", "Intérêts (FCFA)", "Capital (FCFA)", "Flux (FCFA)"]
    if valorise.empty:
        return pd.DataFrame(columns=colonnes)
    lignes = []
    for _, position in valorise.iterrows():
        reference = pd.Timestamp(date if date is not None else position["Date de valorisation"])
        titre = val.caracteristiques(position["Échéance"], position["Coupon"],
                                     position["Jouissance"], position["Mode"],
                                     position["Différé"], position["ISIN"])
        jours, interets, amortissements = val.plan(titre, reference)
        garde = jours > np.datetime64(reference, "D")
        residuel = amortissements[garde].sum()
        if residuel <= 0:
            continue
        echelle = position["Nominal (FCFA)"] / residuel
        for jour, interet, capital in zip(jours[garde], interets[garde], amortissements[garde]):
            lignes.append({"Date": pd.Timestamp(jour), "ISIN": position["ISIN"],
                           "Pays": position["Pays"], "Intérêts (FCFA)": interet * echelle,
                           "Capital (FCFA)": capital * echelle,
                           "Flux (FCFA)": (interet + capital) * echelle})
    cadre = pd.DataFrame(lignes, columns=colonnes)
    if not cadre.empty:
        cadre["Année"] = cadre["Date"].dt.year
        cadre["Mois"] = cadre["Date"].dt.to_period("M").dt.to_timestamp()
    return cadre.sort_values("Date").reset_index(drop=True)


# --------------------------------------------------------------------------
# Livre : le portefeuille rangé pour le calcul de risque
# --------------------------------------------------------------------------
@dataclass
class Livre:
    """Un ensemble de lignes valorisées, prêt à être revalorisé sous une déformation de courbe.

    `nominal` porte l'unité du livre : des FCFA pour un portefeuille, des milliards pour
    l'univers. Tous les montants rendus par le module de risque sont dans cette unité.
    """

    table: pd.DataFrame
    nominal: np.ndarray
    grille: val.Grille
    zero: np.ndarray
    ecart: np.ndarray
    prix: np.ndarray
    date: pd.Timestamp

    @property
    def pays(self) -> np.ndarray:
        return self.table["Pays"].to_numpy(dtype=object)

    @property
    def valeurs(self) -> np.ndarray:
        return self.nominal * self.prix

    @property
    def valeur(self) -> float:
        return float(np.nansum(self.valeurs))

    def prix_choque(self, chocs: dict) -> np.ndarray:
        """Prix total de chaque ligne sous la déformation `chocs` (voir `choc_par_flux`)."""
        choc = val.choc_par_flux(self.grille.temps, self.pays, chocs)
        return val.prix_sur_courbe(self.grille, self.zero, self.ecart, choc)

    def resultat(self, chocs: dict) -> np.ndarray:
        """Gain ou perte de chaque ligne, dans l'unité du livre."""
        return self.nominal * (self.prix_choque(chocs) - self.prix)


def construire_livre(table: pd.DataFrame, colonne_nominal: str,
                     source: Courbes | None = None) -> Livre | None:
    """Range une table valorisée (portefeuille ou univers) en livre de risque."""
    if table is None or table.empty:
        return None
    source = source or courbes()
    table = table[table["Prix total"].notna() & table[colonne_nominal].notna()
                  & (table[colonne_nominal] > 0)].reset_index(drop=True)
    if table.empty:
        return None
    date = pd.Timestamp(table["Date de valorisation"].iloc[0])
    lignes = [val.caracteristiques(l.Échéance, l.Coupon, l.Jouissance, l.Mode, l.Différé, l.ISIN)
              for l in table[["ISIN", "Échéance", "Coupon", "Jouissance", "Mode",
                              "Différé"]].itertuples(index=False)]
    grille = val.construire_grille(lignes, date)
    zero = source.matrice(table["Pays"].to_numpy(), date, grille.temps)
    ecart = table["Écart retenu (pb)"].to_numpy(float) / 10_000
    prix = val.prix_sur_courbe(grille, zero, ecart)
    return Livre(table, table[colonne_nominal].to_numpy(float), grille, zero, ecart, prix, date)


def sensibilites_cles(livre: Livre) -> pd.DataFrame:
    """Sensibilité par émetteur et par taux clé, dans l'unité du livre par point de base.

    Positive : une hausse d'un point de base de ce taux coûte ce montant. La somme d'une
    ligne est le DV01 de l'émetteur, la somme du tableau celui du livre.
    """
    mesures = val.sensibilites(livre.grille, livre.zero, livre.ecart)
    cles = mesures["Taux clés"] * (livre.valeurs * 1e-4)[:, None]
    cadre = pd.DataFrame(cles, columns=[float(t) for t in mesures["Maturités clés"]])
    cadre.insert(0, "Pays", livre.pays)
    agrege = cadre.groupby("Pays").sum()
    return agrege.reindex([p for p in config.PAYS if p in agrege.index])


# --------------------------------------------------------------------------
# Liquidité du portefeuille
# --------------------------------------------------------------------------
TRANCHES_CESSION = ["Moins d'une semaine", "Une semaine à un mois", "Un à trois mois",
                    "Trois mois à un an", "Plus d'un an ou indéterminé"]


def delais_de_cession(valorise: pd.DataFrame,
                      participation: float = config.PARTICIPATION_LIQUIDATION) -> pd.DataFrame:
    """Délai estimé pour céder chaque ligne sans peser sur le marché.

    Hypothèse : on ne traite pas plus de `participation` du volume mensuel moyen du titre.
    Un titre qui n'a pas traité sur un an n'a pas de délai calculable : il est rangé dans la
    dernière tranche, ce qui est la lecture prudente.
    """
    cadre = valorise[["ISIN", "Pays", "Valeur (FCFA)", "Poids", "Liquidité",
                      "Volume mensuel moyen (Mds FCFA)", "Jours depuis le dernier échange",
                      "Séances"]].copy()
    capacite = cadre["Volume mensuel moyen (Mds FCFA)"] * 1e9 * participation
    cadre["Délai (mois)"] = cadre["Valeur (FCFA)"] / capacite.where(capacite > 0)
    delai = cadre["Délai (mois)"]
    cadre["Tranche"] = np.select(
        [delai <= 0.25, delai <= 1, delai <= 3, delai <= 12],
        TRANCHES_CESSION[:4], default=TRANCHES_CESSION[4])
    return cadre


def profil_de_cession(delais: pd.DataFrame) -> pd.DataFrame:
    """Part du portefeuille cessible par tranche de délai, et part cumulée."""
    parts = (delais.groupby("Tranche")["Poids"].sum()
             .reindex(TRANCHES_CESSION).fillna(0.0))
    return pd.DataFrame({"Tranche": parts.index, "Part": parts.to_numpy(),
                         "Part cumulée": parts.cumsum().to_numpy()})


# --------------------------------------------------------------------------
# Limites
# --------------------------------------------------------------------------
CONFORME, PROCHE, DEPASSEMENT = "Conforme", "Proche du seuil", "Dépassement"


def _statut(mesure: float, seuil: float, plafond: bool = True, marge: float = 0.9) -> str:
    """Statut d'une mesure face à un plafond (ou à un plancher si `plafond` est faux)."""
    if mesure is None or np.isnan(mesure):
        return CONFORME
    if plafond:
        return DEPASSEMENT if mesure > seuil else PROCHE if mesure > seuil * marge else CONFORME
    return DEPASSEMENT if mesure < seuil else PROCHE if mesure < seuil / marge else CONFORME


def controler(valorise: pd.DataFrame, limites: dict | None = None,
              var_relative: float | None = None) -> pd.DataFrame:
    """Confronte le portefeuille à ses limites de gestion.

    Colonnes : Règle, Seuil, Mesure, Statut, Détail, plus ``Nature`` (« ratio », « nombre »)
    pour la mise en forme. « Proche du seuil » signale une mesure à moins de 10 % de sa limite.
    """
    limites = {**config.LIMITES_DEFAUT, **(limites or {})}
    colonnes = ["Règle", "Seuil", "Mesure", "Statut", "Détail", "Nature"]
    if valorise.empty:
        return pd.DataFrame(columns=colonnes)
    resume = synthese(valorise)
    par_pays = valorise.groupby("Pays")["Poids"].sum().sort_values(ascending=False)
    premiere = valorise.loc[valorise["Poids"].idxmax()]
    plus_longue = valorise.loc[valorise["Maturité (années)"].idxmax()]
    lignes = [
        ("Poids maximal d'un émetteur", limites["poids_max_emetteur"], par_pays.iloc[0],
         _statut(par_pays.iloc[0], limites["poids_max_emetteur"]), par_pays.index[0], "ratio"),
        ("Poids maximal d'une ligne", limites["poids_max_ligne"], premiere["Poids"],
         _statut(premiere["Poids"], limites["poids_max_ligne"]), premiere["ISIN"], "ratio"),
        ("Duration minimale", limites["duration_min"], resume["Duration"],
         _statut(resume["Duration"], limites["duration_min"], plafond=False), "", "nombre"),
        ("Duration maximale", limites["duration_max"], resume["Duration"],
         _statut(resume["Duration"], limites["duration_max"]), "", "nombre"),
        ("Maturité maximale d'une ligne (années)", limites["maturite_max_ligne"],
         plus_longue["Maturité (années)"],
         _statut(plus_longue["Maturité (années)"], limites["maturite_max_ligne"]),
         plus_longue["ISIN"], "nombre"),
        ("Part minimale de titres liquides", limites["part_min_liquide"],
         resume["Part liquide"],
         _statut(resume["Part liquide"], limites["part_min_liquide"], plafond=False),
         "classes Liquide et Intermédiaire", "ratio"),
        ("Part maximale valorisée sans observation", limites["part_max_sans_prix"],
         resume["Part sans prix"],
         _statut(resume["Part sans prix"], limites["part_max_sans_prix"]),
         "lignes valorisées sur la courbe seule", "ratio"),
    ]
    if var_relative is not None and not np.isnan(var_relative):
        lignes.append(("Valeur en risque maximale (99 %, un mois)", limites["var_max"],
                       var_relative, _statut(var_relative, limites["var_max"]),
                       "simulation historique", "ratio"))
    return pd.DataFrame(lignes, columns=colonnes)


# --------------------------------------------------------------------------
# Ordres
# --------------------------------------------------------------------------
def appliquer_ordre(positions: pd.DataFrame, isin: str, sens: str, nominal: float,
                    prix: float | None = None, date=None) -> pd.DataFrame:
    """Positions après un achat ou une vente. Une vente ne peut pas dépasser la position.

    Le prix de revient d'une ligne renforcée devient la moyenne pondérée des deux prix.
    """
    cadre = positions.copy()
    existe = cadre["ISIN"] == isin
    if sens == "Achat":
        if existe.any():
            i = cadre.index[existe][0]
            ancien = cadre.at[i, "Nominal (FCFA)"]
            ancien_prix = cadre.at[i, "Prix de revient (%)"]
            if prix is not None and not pd.isna(ancien_prix):
                cadre.at[i, "Prix de revient (%)"] = ((ancien * ancien_prix + nominal * prix)
                                                      / (ancien + nominal))
            cadre.at[i, "Nominal (FCFA)"] = ancien + nominal
        else:
            nouvelle = {"ISIN": isin, "Nominal (FCFA)": float(nominal),
                        "Prix de revient (%)": prix if prix is not None else np.nan,
                        "Date d'achat": pd.Timestamp(date) if date is not None else pd.NaT}
            cadre = pd.concat([cadre, pd.DataFrame([nouvelle])], ignore_index=True)
    elif existe.any():
        i = cadre.index[existe][0]
        reste = cadre.at[i, "Nominal (FCFA)"] - min(nominal, cadre.at[i, "Nominal (FCFA)"])
        if reste <= 0:
            cadre = cadre.drop(index=i)
        else:
            cadre.at[i, "Nominal (FCFA)"] = reste
    return cadre[COLONNES].reset_index(drop=True)
