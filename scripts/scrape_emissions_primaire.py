# -*- coding: utf-8 -*-
"""
Émissions du marché primaire de l'UMOA (adjudications de titres publics).

Source : https://www.umoatitres.org/fr/notices-data-results/
La page rend côté serveur (DataTables purement client) trois tableaux complets ;
aucun appel AJAX n'est nécessaire, mais le HTML pèse ~4,5 Mo :

  * ``emission-hub-passees``  : historique complet des adjudications (~4 000 lignes)
  * ``emission-hub-avenir``   : émissions annoncées (avis d'appel d'offres publié)
  * ``emission-hub-planifie`` : émissions simplement planifiées au calendrier

Plusieurs colonnes utiles sont masquées à l'écran (``display:none``) mais bien
présentes dans le HTML : émetteur sans drapeau, précisions, taux d'intérêt
facial, état de l'opération et clé de regroupement des émissions simultanées.
Les colonnes sont repérées par leur classe CSS (``tb-isin``, ``tb-montant``...)
et non par leur position, afin de résister à un réordonnancement de la source.

Sorties :
  data/umoa_titres/emissions_primaire/emissions_primaire.csv        (passées)
  data/umoa_titres/emissions_primaire/emissions_a_venir.csv
  data/umoa_titres/emissions_primaire/emissions_planifiees.csv
  data/umoa_titres/emissions_primaire/emissions_primaire.xlsx       (3 feuilles)
"""
import re

import pandas as pd
from bs4 import BeautifulSoup

from utils import DATA, alerte_fraicheur, detecter_pays, log, session_http, sortie_erreur

URL = "https://www.umoatitres.org/fr/notices-data-results/"
DOSSIER = DATA / "umoa_titres" / "emissions_primaire"

# Classe CSS de l'en-tête -> nom de colonne en sortie.
# Le tableau des émissions passées porte l'émetteur deux fois : « tb-emetteurs »
# (avec un s) est le clone masqué, sans balise <img> de drapeau, donc plus simple
# à parser. Les deux tableaux prospectifs n'ont que la colonne visible, qui sert
# alors de repli (cf. entetes()).
COLONNES = {
    "tb-emetteurs": "Émetteur",
    "tb-emetteur": "Émetteur (visible)",
    "tb-instrument": "Instrument",
    "tb-precisions": "Précisions",
    "tb-date-operation": "Date de l'opération",
    "tb-date-valeur": "Date de valeur",
    "tb-echeance": "Échéance",
    "tb-maturite": "Maturité (mois)",
    "tb-differe": "Différé (années)",
    "tb-montant": "Montant (millions FCFA)",
    "tb-montant-soumis": "Montant soumis (millions FCFA)",
    "tb-montant-retenu": "Montant retenu (millions FCFA)",
    "tb-isin": "ISIN",
    "t-interet": "Taux d'intérêt (%)",
    "tb-prix-marginal": "Prix marginal",
    "tb-taux-marginal": "Taux marginal (%)",
    "tb-prix-moyen-pondere": "Prix moyen pondéré",
    "tb-taux-moyen-pondere": "Taux moyen pondéré (%)",
    "tb-rendement-moyen-pondere": "Rendement moyen pondéré (%)",
    "tb-type-amortissement": "Type d'amortissement",
    "tb-ponderation": "Pondération (%)",
    "etat": "État",
    "nom-es-filtre": "Opération",
}

COLONNES_DATE = ["Date de l'opération", "Date de valeur", "Échéance"]

COLONNES_NOMBRE = [
    "Maturité (mois)", "Différé (années)",
    "Montant (millions FCFA)", "Montant soumis (millions FCFA)",
    "Montant retenu (millions FCFA)", "Taux d'intérêt (%)",
    "Prix marginal", "Taux marginal (%)", "Prix moyen pondéré",
    "Taux moyen pondéré (%)", "Rendement moyen pondéré (%)", "Pondération (%)",
]

# Ordre de présentation ; les colonnes absentes d'un tableau sont ignorées.
ORDRE = [
    "Pays", "Émetteur", "Type d'émission", "Titre n°", "Instrument", "Précisions",
    "Date de l'opération", "Date de valeur", "Échéance",
    "Maturité (mois)", "Différé (années)",
    "Montant (millions FCFA)", "Montant soumis (millions FCFA)",
    "Montant retenu (millions FCFA)",
    "ISIN", "Taux d'intérêt (%)", "Prix marginal", "Taux marginal (%)",
    "Prix moyen pondéré", "Taux moyen pondéré (%)", "Rendement moyen pondéré (%)",
    "Type d'amortissement", "Pondération (%)", "État", "Opération", "Lien",
]

# (identifiant HTML, fichier CSV, feuille Excel, état forcé)
# Les deux tableaux prospectifs exposent un état codé en dur à « réalisée »
# dans la source : on le remplace par l'état réel du tableau.
TABLEAUX = [
    ("emission-hub-passees", "emissions_primaire.csv", "Passées", None),
    ("emission-hub-avenir", "emissions_a_venir.csv", "À venir", "annoncée"),
    ("emission-hub-planifie", "emissions_planifiees.csv", "Planifiées", "planifiée"),
]


def nombre(serie: pd.Series) -> pd.Series:
    """'-138 033,9100' -> -138033.91 ; '--' et '' -> NaN."""
    texte = (serie.astype(str).str.strip()
             .replace({"--": "", "-": "", "nan": ""})
             .str.replace(r"[\s  ]", "", regex=True)
             .str.replace(",", ".", regex=False))
    return pd.to_numeric(texte, errors="coerce")


def date_iso(serie: pd.Series) -> pd.Series:
    """'10/08/2026' -> '2026-08-10' ; '--' -> chaîne vide."""
    dates = pd.to_datetime(serie.astype(str).str.strip(),
                           format="%d/%m/%Y", errors="coerce")
    return dates.dt.strftime("%Y-%m-%d").fillna("")


def entetes(table) -> dict:
    """Position de colonne -> nom de sortie, d'après les classes CSS des <th>."""
    trouvees = {}
    for index, th in enumerate(table.find("thead").find("tr").find_all(["th", "td"])):
        classes = th.get("class", [])
        if "notexport" in classes and "all" in classes:
            trouvees[index] = "Lien"  # colonne « Plus d'infos » : on garde l'URL
            continue
        for classe in classes:
            if classe in COLONNES:
                trouvees[index] = COLONNES[classe]
                break
    if "Émetteur" in trouvees.values():
        return {i: nom for i, nom in trouvees.items() if nom != "Émetteur (visible)"}
    return {i: ("Émetteur" if nom == "Émetteur (visible)" else nom)
            for i, nom in trouvees.items()}


def parser_emetteur(cellule) -> tuple:
    """« Côte d’Ivoire <br><i>ES (Titre 1)</i> » -> (émetteur, marqueur)."""
    marqueur = cellule.find("i")
    marqueur = marqueur.get_text(" ", strip=True) if marqueur else ""
    pays = cellule.find(string=True, recursive=False)
    pays = str(pays).strip() if pays else cellule.get_text(" ", strip=True)
    return pays, marqueur


def parser_tableau(table, etat: str = None) -> pd.DataFrame:
    positions = entetes(table)
    if not positions:
        raise ValueError("En-têtes du tableau non reconnues")

    lignes = []
    for tr in table.find("tbody").find_all("tr"):
        cellules = tr.find_all("td")
        ligne = {}
        for index, nom in positions.items():
            if index >= len(cellules):
                continue
            cellule = cellules[index]
            if nom == "Lien":
                lien = cellule.find("a")
                ligne[nom] = lien.get("href", "") if lien else ""
            elif nom == "Émetteur":
                ligne["Émetteur"], ligne["_marqueur"] = parser_emetteur(cellule)
            else:
                # « -- » est le marqueur de valeur absente de la source.
                texte = cellule.get_text(" ", strip=True)
                ligne[nom] = "" if texte == "--" else texte
        lignes.append(ligne)

    df = pd.DataFrame(lignes)
    if df.empty:
        return df

    # La source contient quelques lignes fantômes (aucune donnée, un seul lien).
    identifiants = ["Émetteur", "ISIN", "Date de l'opération"]
    presentes = [c for c in identifiants if c in df.columns]
    df = df[df[presentes].fillna("").ne("").any(axis=1)].reset_index(drop=True)

    df["Pays"] = df["Émetteur"].map(detecter_pays)
    # « ES (Titre 2) » : émission simultanée, 2e titre du même appel d'offres.
    marqueur = df.pop("_marqueur").fillna("")
    df["Type d'émission"] = (marqueur.str.extract(r"^([A-Z]{2})", expand=False)
                             .fillna("Simple"))
    df["Titre n°"] = nombre(marqueur.str.extract(r"(\d+)", expand=False)).astype("Int64")
    if etat is not None:
        df["État"] = etat

    for colonne in COLONNES_DATE:
        if colonne in df:
            df[colonne] = date_iso(df[colonne])
    for colonne in COLONNES_NOMBRE:
        if colonne in df:
            df[colonne] = nombre(df[colonne])
    return df[[c for c in ORDRE if c in df.columns]]


def main() -> None:
    session = session_http()
    log(f"Téléchargement : {URL}")
    reponse = session.get(URL, timeout=180)
    reponse.raise_for_status()
    reponse.encoding = "utf-8"
    # Le HTML contient un commentaire mal fermé (« --!> ») qui fait dérailler
    # html.parser : lxml est indispensable ici.
    soup = BeautifulSoup(reponse.text, "lxml")

    resultats = {}
    for identifiant, fichier, feuille, etat in TABLEAUX:
        table = soup.find("table", id=identifiant)
        if table is None:
            raise ValueError(f"Tableau « {identifiant} » introuvable sur la page")
        df = parser_tableau(table, etat)
        log(f"  {feuille:<11} : {len(df):>5} lignes, {len(df.columns)} colonnes")
        resultats[identifiant] = (df, fichier, feuille)

    passees = resultats["emission-hub-passees"][0]
    if len(passees) < 3000:
        raise ValueError(f"Historique des émissions suspect ({len(passees)} lignes)")

    DOSSIER.mkdir(parents=True, exist_ok=True)
    for df, fichier, _ in resultats.values():
        df.to_csv(DOSSIER / fichier, index=False, encoding="utf-8-sig")

    with pd.ExcelWriter(DOSSIER / "emissions_primaire.xlsx", engine="openpyxl") as writer:
        for df, _, feuille in resultats.values():
            df.to_excel(writer, sheet_name=feuille, index=False)

    montant = passees["Montant retenu (millions FCFA)"].sum() / 1e3
    log(f"OK émissions primaire : {len(passees)} adjudications, "
        f"{montant:,.1f} Mds FCFA retenus (cumul historique)".replace(",", " "))

    # Adjudications hebdomadaires, avec des trêves (fêtes, fin d'année) : 21 j.
    derniere = passees["Date de l'opération"].replace("", pd.NA).dropna().max()
    alerte_fraicheur("Émissions marché primaire", derniere, seuil_jours=21)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sortie_erreur("scrape_emissions_primaire", exc)
