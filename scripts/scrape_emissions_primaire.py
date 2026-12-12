# -*- coding: utf-8 -*-
"""
Émissions du marché primaire de l'UMOA (adjudications de titres publics).

Source (site refondu en novembre 2026) :
  https://umoatitres.org/wp-json/uemoa/v1/emissions?status=passe&post_id=374
Toutes les émissions réalisées depuis 2014, une ligne par titre, en JSON
(``rows`` + ``pays_list``). L'API peut répondre 503 le temps de préparer les
données : ``umoa_api.telecharger_json`` réessaie avec attente.

Les champs courts de l'API (``mt``, ``mr``, ``rmp``...) sont convertis vers les
colonnes historiques du fichier (``Montant (millions FCFA)``...), pour que la
préparation BI, ``traitements/`` et Power BI restent inchangés : voir
``umoa_api.lignes_emissions`` et DOCUMENTATION.md. Les taux restent en %.

Fusion avec l'historique : un couple ISIN + date de l'opération présent dans
la source remplace toutes les lignes historiques de ce couple ; les couples
absents de la source sont conservés (aucune perte d'historique).

Les émissions à venir et planifiées (``status=avenir|planifiee``) sont lues par
``scrape_calendrier_emissions.py``, qui écrit ``emissions_a_venir.csv`` et
``emissions_planifiees.csv`` ; ce script les reprend dans le classeur Excel.

Sorties :
  data/umoa_titres/emissions_primaire/emissions_primaire.csv        (passées)
  data/umoa_titres/emissions_primaire/emissions_primaire.xlsx       (3 feuilles)
"""
import pandas as pd

import umoa_api
from utils import DATA, alerte_fraicheur, log, session_http, sortie_erreur

DOSSIER = DATA / "umoa_titres" / "emissions_primaire"
FICHIER_CSV = DOSSIER / "emissions_primaire.csv"
#: En dessous, la réponse est jugée tronquée (l'ancien site en publiait déjà 4 184).
MINIMUM_LIGNES = 3000

# Ordre des colonnes, identique à l'ancien fichier, plus « Taux d'intérêt multiple ».
ORDRE = [
    "Pays", "Émetteur", "Type d'émission", "Titre n°", "Instrument", "Précisions",
    "Date de l'opération", "Date de valeur", "Échéance",
    "Maturité (mois)", "Différé (années)",
    "Montant (millions FCFA)", "Montant soumis (millions FCFA)",
    "Montant retenu (millions FCFA)",
    "ISIN", "Taux d'intérêt (%)", "Taux d'intérêt multiple",
    "Prix marginal", "Taux marginal (%)",
    "Prix moyen pondéré", "Taux moyen pondéré (%)", "Rendement moyen pondéré (%)",
    "Type d'amortissement", "Pondération (%)", "État", "Opération", "Lien",
]


def lire_historique(chemin) -> pd.DataFrame:
    if not chemin.exists():
        return pd.DataFrame(columns=ORDRE)
    df = pd.read_csv(chemin, dtype={"ISIN": str, "Précisions": str})
    if "Taux d'intérêt multiple" not in df.columns:      # fichiers de l'ancien site
        df["Taux d'intérêt multiple"] = False
    df["Titre n°"] = pd.to_numeric(df["Titre n°"], errors="coerce").astype("Int64")
    return df


def main() -> None:
    session = session_http()
    log(f"Téléchargement : {umoa_api.URL_EMISSIONS}?status=passe")
    donnees = umoa_api.emissions_brutes(session, "passe")
    source = umoa_api.ecarter_lignes_vides(umoa_api.lignes_emissions(donnees), "primaire")
    dates = source["Date de l'opération"].replace("", pd.NA).dropna()
    log(f"  {len(source)} émissions réalisées dans la source ({dates.min()} -> {dates.max()})")
    if len(source) < MINIMUM_LIGNES:
        raise ValueError(f"Historique des émissions suspect ({len(source)} lignes)")
    sans_pays = (source["Pays"] == "").sum()
    if sans_pays:
        log(f"::warning::[primaire] {sans_pays} lignes dont le pays n'est pas reconnu")
    multiples = int(source["Taux d'intérêt multiple"].sum())
    if multiples:
        log(f"  {multiples} titres à taux d'intérêt « multiple » (taux laissé vide)")

    passees = umoa_api.fusionner(lire_historique(FICHIER_CSV), source[ORDRE],
                                 umoa_api.cle_emission, "primaire")
    enregistrer(passees)


def enregistrer(passees: pd.DataFrame) -> None:
    """Trie et écrit les adjudications passées (CSV, classeur Excel), avec le contrôle de fraîcheur.

    Partagé avec ``importer_capture.py`` (captures de pages faites dans un navigateur)."""
    passees = (passees.assign(_date=passees["Date de l'opération"].fillna(""))
               .sort_values(["_date", "Pays", "Opération", "Titre n°"],
                            ascending=[False, True, True, True], na_position="last")
               .drop(columns="_date")[ORDRE].reset_index(drop=True))

    DOSSIER.mkdir(parents=True, exist_ok=True)
    passees.to_csv(FICHIER_CSV, index=False, encoding="utf-8-sig")
    with pd.ExcelWriter(DOSSIER / "emissions_primaire.xlsx", engine="openpyxl") as writer:
        passees.to_excel(writer, sheet_name="Passées", index=False)
        for fichier, feuille in (("emissions_a_venir.csv", "À venir"),
                                 ("emissions_planifiees.csv", "Planifiées")):
            if (DOSSIER / fichier).exists():
                pd.read_csv(DOSSIER / fichier).to_excel(writer, sheet_name=feuille, index=False)

    montant = pd.to_numeric(passees["Montant retenu (millions FCFA)"], errors="coerce").sum() / 1e3
    log(f"OK émissions primaire : {len(passees)} adjudications, "
        f"{montant:,.1f} Mds FCFA retenus (cumul historique)".replace(",", " "))

    # Adjudications hebdomadaires, avec des trêves (fêtes, fin d'année) : 21 j.
    derniere = passees["Date de l'opération"].replace("", pd.NA).dropna().max()
    alerte_fraicheur("Émissions marché primaire", derniere, seuil_jours=21)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sortie_erreur("scrape_emissions_primaire", exc, releve_navigateur=True)
