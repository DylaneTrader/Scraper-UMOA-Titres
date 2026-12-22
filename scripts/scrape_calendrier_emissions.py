# -*- coding: utf-8 -*-
"""
Calendrier des émissions de titres publics (UMOA-Titres).

Source (site refondu en novembre 2026) :
  https://umoatitres.org/wp-json/uemoa/v1/emissions?status=avenir&post_id=374
  https://umoatitres.org/wp-json/uemoa/v1/emissions?status=planifiee&post_id=374
L'ancien flux « Calendarize It » (``?rhc_action=get_calendar_events``) a disparu
avec la refonte. Le calendrier est désormais reconstitué à partir des émissions
annoncées (avis publié) et planifiées : un événement par opération, c'est-à-dire
par fiche d'émission (pays + date de l'opération + URL de la fiche).

Fusion avec l'historique : les événements passés déjà collectés (1 727 lignes
de l'ancien flux, depuis 2017) sont conservés ; les événements futurs sont
remplacés par l'état actuel de la source (une séance reportée ou annulée
disparaît de l'agenda, elle n'y reste pas en double).

Textes de référence (docs/textes_et_code.md) : Règlement n° 06/2013/CM/UEMOA,
art. 5 et 6 ; Instruction n° 011-09-2015, art. 4.

Le script écrit aussi les émissions annoncées et planifiées, ligne à ligne,
au format de ``emissions_primaire.csv`` (repris par la préparation BI).

Sorties :
  data/umoa_titres/calendrier_emissions/calendrier_emissions.xlsx|.csv|.ics
  data/umoa_titres/emissions_primaire/emissions_a_venir.csv
  data/umoa_titres/emissions_primaire/emissions_planifiees.csv
"""
import re
import sys
from pathlib import Path

import pandas as pd

import umoa_api
from utils import DATA, log, sans_accents, session_http, sortie_erreur

DOSSIER = DATA / "umoa_titres" / "calendrier_emissions"
DOSSIER_PRIMAIRE = DATA / "umoa_titres" / "emissions_primaire"
FICHIER_CSV = DOSSIER / "calendrier_emissions.csv"
COLONNES = ["Date", "Statut", "Pays", "Instrument", "Titre", "Lien",
            "Identifiant", "Derniere_modification"]

LIBELLES = {
    "Émission simultanée (BAT + OAT)": "Émission simultanée de Bons et d'Obligations du Trésor",
    "Réouverture OAT": "Réouverture d'Obligations du Trésor",
    "OAT (Obligations Assimilables du Trésor)": "Émission d'Obligations du Trésor",
    "BAT (Bons Assimilables du Trésor)": "Émission de Bons du Trésor",
    "Rachat": "Rachat de titres du Trésor",
    "Autre": "Émission du Trésor",
}


def detecter_instrument(titre: str) -> str:
    """Instrument d'après un libellé libre (titre d'événement ou slug de fiche)."""
    t = sans_accents(str(titre).replace("-", " "))
    if "rachat" in t and "emission" not in t:
        return "Rachat"
    if "simultan" in t:
        return "Émission simultanée (BAT + OAT)"
    if "reouverture" in t and ("oat" in t or "obligation" in t):
        return "Réouverture OAT"
    if "obligation" in t or re.search(r"\boat\b", t):
        return "OAT (Obligations Assimilables du Trésor)"
    if "bon" in t or re.search(r"\bbat\b", t):
        return "BAT (Bons Assimilables du Trésor)"
    return "Autre"


def instrument_operation(lignes: pd.DataFrame) -> str:
    """Instrument d'une opération : champs ``ins``/``tl`` d'abord, slug de la fiche en repli."""
    codes = {str(x).upper() for x in lignes["Instrument"] if str(x).strip()}
    if "ES" in codes or {"BAT", "OAT"} <= codes or (lignes["Type d'émission"] == "ES").any():
        return "Émission simultanée (BAT + OAT)"
    depuis_slug = detecter_instrument(umoa_api.slug_fiche(lignes["Lien"].iloc[0]))
    if depuis_slug != "Autre":
        return depuis_slug
    if codes == {"OAT"}:
        return "OAT (Obligations Assimilables du Trésor)"
    if codes == {"BAT"}:
        return "BAT (Bons Assimilables du Trésor)"
    return "Autre"


def evenements(emissions: pd.DataFrame) -> pd.DataFrame:
    """Une ligne par opération (pays + date + fiche) à partir des émissions annoncées/planifiées."""
    if emissions.empty:
        return pd.DataFrame(columns=COLONNES)
    emissions = emissions[emissions["Date de l'opération"] != ""].copy()
    emissions["_slug"] = emissions["Lien"].map(umoa_api.slug_fiche)
    lignes = []
    for (pays, date, slug), groupe in emissions.groupby(
            ["Pays", "Date de l'opération", "_slug"], sort=False, dropna=False):
        instrument = instrument_operation(groupe)
        jour = pd.Timestamp(date)
        precisions = sorted({p for p in groupe["Précisions"] if p})
        titre = f"{LIBELLES[instrument]} : {groupe['Émetteur'].iloc[0]}, {jour:%d/%m/%Y}"
        if precisions:
            titre += f" ({', '.join(precisions)})"
        lignes.append({
            "Date": jour, "Pays": pays, "Instrument": instrument, "Titre": titre,
            "Lien": groupe["Lien"].iloc[0], "Identifiant": slug or f"{pays}-{jour:%Y%m%d}",
            "Derniere_modification": pd.NaT,
        })
    return pd.DataFrame(lignes)


def cle_evenement(df: pd.DataFrame) -> pd.Series:
    """Groupe de fusion : pays + jour (un pays n'adjuge qu'exceptionnellement deux fois le même jour)."""
    return (df["Pays"].fillna("").astype(str) + "|"
            + pd.to_datetime(df["Date"], errors="coerce").dt.strftime("%Y-%m-%d"))


def ecrire_ics(df: pd.DataFrame, chemin: Path) -> None:
    """Agenda iCalendar (journées entières), généré par traitements.calendrier.ics."""
    sys.path.insert(0, str(DATA.parent))
    from traitements.calendrier import ics
    export = df.rename(columns={"Derniere_modification": "Dernière modification"})
    chemin.write_text(ics(export), encoding="utf-8", newline="")


def main() -> None:
    session = session_http()
    morceaux = {}
    for statut, fichier in (("avenir", "emissions_a_venir.csv"),
                            ("planifiee", "emissions_planifiees.csv")):
        log(f"Téléchargement : {umoa_api.URL_EMISSIONS}?status={statut}")
        df = umoa_api.lignes_emissions(umoa_api.emissions_brutes(session, statut))
        df = umoa_api.ecarter_lignes_vides(umoa_api.sans_operations_realisees(df, statut), statut)
        log(f"  {statut:<9} : {len(df)} lignes")
        morceaux[fichier] = df

    DOSSIER_PRIMAIRE.mkdir(parents=True, exist_ok=True)
    for fichier, df in morceaux.items():
        df.to_csv(DOSSIER_PRIMAIRE / fichier, index=False, encoding="utf-8-sig")

    # Annoncée (lue en premier) l'emporte sur planifiée pour un même pays et un même jour.
    source = evenements(pd.concat(morceaux.values(), ignore_index=True))
    integrer(source.drop_duplicates(subset=["Pays", "Date"]))


def integrer(source: pd.DataFrame, remplacer_futurs: bool = True) -> None:
    """Fusionne des événements (une ligne par opération) avec l'agenda et écrit ses trois formats.

    ``remplacer_futurs`` : la source est le calendrier complet, ses événements futurs remplacent
    tous ceux de l'agenda. À False (capture d'une page par ``importer_capture.py``, peut-être
    partielle), seules les journées présentes dans la source sont remplacées."""
    aujourdhui = pd.Timestamp.now().normalize()
    if FICHIER_CSV.exists():
        ancien = pd.read_csv(FICHIER_CSV)
        ancien["Date"] = pd.to_datetime(ancien["Date"], errors="coerce", format="mixed")
        futurs = (ancien["Date"] >= aujourdhui) & remplacer_futurs
        if futurs.any():
            log(f"  {int(futurs.sum())} événements futurs de l'historique remplacés "
                f"par l'état actuel de la source")
        ancien = ancien[~futurs]
    else:
        ancien = pd.DataFrame(columns=COLONNES)

    # Séances passées : l'historique fait foi. Le flux « planifiée » garde des fiches périmées
    # (séance tenue sous une autre fiche, émission et rachat le même jour) qui remplaceraient
    # un agenda complet par une seule ligne. Il ne fait que combler les journées absentes.
    passees_connues = (source["Date"] < aujourdhui) & cle_evenement(source).isin(
        set(cle_evenement(ancien)))
    if passees_connues.any():
        log(f"  {int(passees_connues.sum())} séances passées déjà à l'historique : "
            f"version de l'historique conservée")
    source = source[~passees_connues]

    df = umoa_api.fusionner(ancien, source, cle_evenement, "calendrier")
    df["Date"] = pd.to_datetime(df["Date"], errors="coerce")
    df["Statut"] = df["Date"].apply(
        lambda d: "À venir" if pd.notna(d) and d >= aujourdhui else "Passée")
    df = df.sort_values("Date", ascending=False).reset_index(drop=True)[COLONNES]

    DOSSIER.mkdir(parents=True, exist_ok=True)
    df.to_excel(DOSSIER / "calendrier_emissions.xlsx", sheet_name="Calendrier", index=False)
    df.to_csv(FICHIER_CSV, index=False, encoding="utf-8-sig")
    ecrire_ics(df.assign(Derniere_modification=pd.to_datetime(
        df["Derniere_modification"], errors="coerce")), DOSSIER / "calendrier_emissions.ics")

    a_venir = (df["Statut"] == "À venir").sum()
    log(f"OK calendrier : {len(df)} émissions dont {a_venir} à venir")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sortie_erreur("scrape_calendrier_emissions", exc, releve_navigateur=True)
