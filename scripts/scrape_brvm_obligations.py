# -*- coding: utf-8 -*-
"""
Cours des obligations cotées à la BRVM (journée de cotation).

Source : https://www.brvm.org/fr/cours-obligations/0
La page publie un tableau HTML unique (~270 lignes, cours différés de 15 min)
ainsi qu'un encart « Activités du marché ». On enregistre un fichier « latest »
écrasé à chaque exécution et une archive datée par jour de cotation.

Sorties :
  data/brvm/obligations/obligations_brvm_latest.xlsx
  data/brvm/obligations/obligations_brvm_latest.csv
  data/brvm/obligations/archives/obligations_brvm_<date>.xlsx
"""
import datetime as dt
import re

import pandas as pd
from bs4 import BeautifulSoup

from utils import DATA, alerte_fraicheur, log, session_http, sortie_erreur

URL = "https://www.brvm.org/fr/cours-obligations/0"
DOSSIER = DATA / "brvm" / "obligations"


def extraire_date_cotation(soup: BeautifulSoup) -> str:
    """Cherche « Lundi, 6 juillet, 2026 - 13:04 » dans la page."""
    mois = {"janvier": 1, "février": 2, "mars": 3, "avril": 4, "mai": 5,
            "juin": 6, "juillet": 7, "août": 8, "septembre": 9,
            "octobre": 10, "novembre": 11, "décembre": 12}
    texte = soup.get_text(" ", strip=True)
    m = re.search(r"(\d{1,2})\s+(" + "|".join(mois) + r"),?\s+(\d{4})", texte)
    if m:
        return f"{int(m.group(3))}-{mois[m.group(2)]:02d}-{int(m.group(1)):02d}"
    return dt.date.today().isoformat()


def parser_tableau(table) -> pd.DataFrame:
    lignes = table.find_all("tr")
    entetes = [c.get_text(strip=True) for c in lignes[0].find_all(["th", "td"])]
    donnees = []
    for tr in lignes[1:]:
        cellules = [c.get_text(strip=True) for c in tr.find_all("td")]
        if cellules:
            cellules = (cellules + [""] * len(entetes))[:len(entetes)]
            donnees.append(cellules)
    return pd.DataFrame(donnees, columns=entetes)


def main() -> None:
    session = session_http()
    log(f"Téléchargement : {URL}")
    reponse = session.get(URL, timeout=120)
    reponse.raise_for_status()
    soup = BeautifulSoup(reponse.content, "html.parser")

    tables = soup.find_all("table")
    if not tables:
        raise ValueError("Aucun tableau trouvé sur la page BRVM")
    principale = max(tables, key=lambda t: len(t.find_all("tr")))
    df = parser_tableau(principale)
    if len(df) < 10:
        raise ValueError(f"Tableau des obligations suspect ({len(df)} lignes)")

    date_cotation = extraire_date_cotation(soup)
    df.insert(0, "Date de cotation", date_cotation)

    # Encart « Activités du marché »
    activite = pd.DataFrame()
    for table in tables:
        if "activit" in " ".join(table.get("class", [])).lower():
            paires = [[c.get_text(strip=True) for c in tr.find_all(["th", "td"])]
                      for tr in table.find_all("tr")]
            activite = pd.DataFrame(
                [p[:2] for p in paires if len(p) >= 2 and p[0]],
                columns=["Indicateur", "Valeur"])
            break

    DOSSIER.mkdir(parents=True, exist_ok=True)
    (DOSSIER / "archives").mkdir(exist_ok=True)

    with pd.ExcelWriter(DOSSIER / "obligations_brvm_latest.xlsx",
                        engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="Obligations", index=False)
        if not activite.empty:
            activite.to_excel(writer, sheet_name="Activite_marche", index=False)
    df.to_csv(DOSSIER / "obligations_brvm_latest.csv",
              index=False, encoding="utf-8-sig")

    archive = DOSSIER / "archives" / f"obligations_brvm_{date_cotation}.xlsx"
    with pd.ExcelWriter(archive, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="Obligations", index=False)
        if not activite.empty:
            activite.to_excel(writer, sheet_name="Activite_marche", index=False)

    log(f"OK BRVM : {len(df)} obligations cotées au {date_cotation}")
    # Cotation quotidienne : tolère week-ends et jours fériés (4 j).
    alerte_fraicheur("BRVM obligations", date_cotation, seuil_jours=4)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sortie_erreur("scrape_brvm_obligations", exc)
