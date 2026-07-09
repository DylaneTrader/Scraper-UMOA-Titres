# -*- coding: utf-8 -*-
"""
Récapitulatif des transactions du marché secondaire des Titres Publics (UMOA-Titres).

Source : https://www.umoatitres.org/fr/donnees-du-marche-secondaire/
La page publie un Google Sheet public ; on l'exporte directement en xlsx,
puis on nettoie la feuille 'Donnees' (en-tête détecté automatiquement).

Sorties :
  data/umoa_titres/marche_secondaire/transactions_marche_secondaire.xlsx
  data/umoa_titres/marche_secondaire/transactions_marche_secondaire.csv
"""
import io

import pandas as pd

from utils import DATA, alerte_fraicheur, log, session_http, sortie_erreur

URL_EXPORT = (
    "https://docs.google.com/spreadsheets/d/"
    "1JTftgpHLKdKZmaInMNCj4JxM4AZ7WoHFbiosEDwKVkw/export?format=xlsx"
)
DOSSIER = DATA / "umoa_titres" / "marche_secondaire"


def trouver_ligne_entete(df: pd.DataFrame) -> int:
    for i, ligne in df.head(30).iterrows():
        valeurs = [str(v).strip().lower() for v in ligne.tolist() if pd.notna(v)]
        if any("date de transaction" in v for v in valeurs):
            return i
    raise ValueError("Ligne d'en-tête 'Date de Transaction' introuvable")


def main() -> None:
    session = session_http()
    log(f"Téléchargement du Google Sheet : {URL_EXPORT}")
    reponse = session.get(URL_EXPORT, timeout=180)
    reponse.raise_for_status()

    brut = pd.read_excel(io.BytesIO(reponse.content), sheet_name="Donnees", header=None)
    i_entete = trouver_ligne_entete(brut)

    entete = brut.iloc[i_entete].tolist()
    df = brut.iloc[i_entete + 1:].copy()
    df.columns = [str(c).strip() if pd.notna(c) else f"col_{j}" for j, c in enumerate(entete)]
    # Colonnes et lignes entièrement vides
    df = df.dropna(axis=1, how="all").dropna(axis=0, how="all").reset_index(drop=True)
    df = df[df["Date de Transaction"].notna()]
    df["Date de Transaction"] = pd.to_datetime(df["Date de Transaction"], errors="coerce")
    df = df.sort_values("Date de Transaction").reset_index(drop=True)

    DOSSIER.mkdir(parents=True, exist_ok=True)
    df.to_excel(DOSSIER / "transactions_marche_secondaire.xlsx",
                sheet_name="Transactions", index=False)
    df.to_csv(DOSSIER / "transactions_marche_secondaire.csv",
              index=False, encoding="utf-8-sig")
    log(f"OK marché secondaire : {len(df)} transactions "
        f"({df['Date de Transaction'].min():%d/%m/%Y} -> "
        f"{df['Date de Transaction'].max():%d/%m/%Y})")
    # Saisie manuelle décalée côté UMOA-Titres : on tolère 10 j de latence.
    alerte_fraicheur("Marché secondaire", df["Date de Transaction"].max(),
                     seuil_jours=10)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sortie_erreur("scrape_marche_secondaire", exc)
