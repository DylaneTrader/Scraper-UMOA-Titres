# -*- coding: utf-8 -*-
"""
Calendrier des émissions de titres publics (UMOA-Titres).

Source : https://www.umoatitres.org/fr/calendrier-des-emissions-2/
Le calendrier est servi par le plugin WordPress « Calendarize It » via un flux
JSON (?rhc_action=get_calendar_events). On interroge le flux par fenêtres de
6 mois depuis 2017 jusqu'à 24 mois dans le futur, puis on déduit pays et type
d'instrument depuis le titre de chaque événement.
Le flux iCal complet est également archivé tel quel.

Sorties :
  data/umoa_titres/calendrier_emissions/calendrier_emissions.xlsx
  data/umoa_titres/calendrier_emissions/calendrier_emissions.csv
  data/umoa_titres/calendrier_emissions/calendrier_emissions.ics
"""
import datetime as dt
import re

import pandas as pd

from utils import DATA, detecter_pays, log, sans_accents, session_http, sortie_erreur

URL_JSON = "https://www.umoatitres.org/fr"
URL_ICAL = ("https://www.umoatitres.org/fr/"
            "?rhc_action=get_icalendar_events&post_type[]=events&ics=1")
DOSSIER = DATA / "umoa_titres" / "calendrier_emissions"
ANNEE_DEBUT = 2017


def detecter_instrument(titre: str) -> str:
    t = sans_accents(titre)
    if "simultan" in t:
        return "Émission simultanée (BAT + OAT)"
    if "reouverture" in t and "oat" in t:
        return "Réouverture OAT"
    if "obligation" in t or re.search(r"\boat\b", t):
        return "OAT (Obligations Assimilables du Trésor)"
    if "bon" in t or re.search(r"\bbat\b", t):
        return "BAT (Bons Assimilables du Trésor)"
    return "Autre"


def recuperer_evenements(session) -> list:
    evenements, ids_vus = [], set()
    debut = dt.datetime(ANNEE_DEBUT, 1, 1)
    fin_totale = dt.datetime.now() + dt.timedelta(days=730)
    while debut < fin_totale:
        fin = min(debut + dt.timedelta(days=183), fin_totale)
        params = {
            "rhc_action": "get_calendar_events",
            "post_type[]": "events",
            "start": int(debut.timestamp()),
            "end": int(fin.timestamp()),
        }
        reponse = session.get(URL_JSON, params=params, timeout=90)
        reponse.raise_for_status()
        for ev in reponse.json().get("EVENTS", []):
            if ev.get("id") not in ids_vus:
                ids_vus.add(ev.get("id"))
                evenements.append(ev)
        debut = fin
    return evenements


def main() -> None:
    session = session_http()
    log("Interrogation du flux JSON du calendrier...")
    evenements = recuperer_evenements(session)
    log(f"{len(evenements)} événements récupérés")

    lignes = []
    for ev in evenements:
        titre = str(ev.get("title", ""))
        lignes.append({
            "Date": ev.get("start", ""),
            "Titre": titre,
            "Pays": detecter_pays(titre),
            "Instrument": detecter_instrument(titre),
            "Lien": ev.get("url", ""),
            "Identifiant": ev.get("id", ""),
            "Derniere_modification": ev.get("dtstamp", ""),
        })
    df = pd.DataFrame(lignes)
    df["Date"] = pd.to_datetime(df["Date"], errors="coerce")
    df = df.sort_values("Date", ascending=False).reset_index(drop=True)
    df["Statut"] = df["Date"].apply(
        lambda d: "À venir" if pd.notna(d) and d >= pd.Timestamp.now().normalize()
        else "Passée"
    )
    colonnes = ["Date", "Statut", "Pays", "Instrument", "Titre", "Lien",
                "Identifiant", "Derniere_modification"]
    df = df[colonnes]

    DOSSIER.mkdir(parents=True, exist_ok=True)
    df.to_excel(DOSSIER / "calendrier_emissions.xlsx",
                sheet_name="Calendrier", index=False)
    df.to_csv(DOSSIER / "calendrier_emissions.csv", index=False, encoding="utf-8-sig")

    log("Archivage du flux iCal complet...")
    ical = session.get(URL_ICAL, timeout=120)
    ical.raise_for_status()
    (DOSSIER / "calendrier_emissions.ics").write_bytes(ical.content)

    a_venir = (df["Statut"] == "À venir").sum()
    log(f"OK calendrier : {len(df)} émissions dont {a_venir} à venir")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sortie_erreur("scrape_calendrier_emissions", exc)
