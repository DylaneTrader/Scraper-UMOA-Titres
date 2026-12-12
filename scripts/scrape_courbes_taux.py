# -*- coding: utf-8 -*-
"""
Courbes des taux des émetteurs du Marché des Titres Publics (UMOA-Titres).

Source (site refondu en novembre 2026) :
  https://umoatitres.org/wp-content/uploads/umoa-titres/courbes-taux.json
  secours : https://umoatitres.org/wp-json/courbe-de-taux/v1/data
Un tableau de publications hebdomadaires depuis le 31/12/2018 ; chacune porte,
pour les 8 pays, les points {maturite, zero_coupon, taux_apres_lissage}, en
pourcentage et en chaînes. Les taux sont stockés en décimal, comme l'historique.

Le fichier JSON contient tout l'historique : il est relu en entier à chaque
passage, puis fusionné avec l'historique consolidé (clé date + pays + maturité,
la source l'emportant ; les points absents de la source sont conservés).

Sorties :
  data/umoa_titres/courbes_taux/historique/courbes_taux_historique.csv|.xlsx
  data/umoa_titres/courbes_taux/fichiers_bruts/courbes-taux.json  (dernier fichier brut)
  data/umoa_titres/courbes_taux/graphiques/dernieres_courbes/courbe_taux_<pays>.png
  data/umoa_titres/courbes_taux/graphiques/comparaison/comparaison_courbes_pays.png
  data/umoa_titres/courbes_taux/graphiques/evolution/evolution_taux_<pays>.png
"""
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import pandas as pd

import umoa_api
from utils import DATA, alerte_fraicheur, log, sans_accents, session_http, sortie_erreur

DOSSIER = DATA / "umoa_titres" / "courbes_taux"
FICHIER_CSV = DOSSIER / "historique" / "courbes_taux_historique.csv"
FICHIER_XLSX = DOSSIER / "historique" / "courbes_taux_historique.xlsx"
FICHIER_BRUT = DOSSIER / "fichiers_bruts" / "courbes-taux.json"
#: En dessous, la réponse est jugée tronquée (406 publications au 24/11/2026).
MINIMUM_PUBLICATIONS = 300

COULEURS_PAYS = {
    "Bénin": "#2e7d32", "Burkina Faso": "#c62828", "Côte d'Ivoire": "#ef6c00",
    "Guinée-Bissau": "#6a1b9a", "Mali": "#1565c0", "Niger": "#f9a825",
    "Sénégal": "#00838f", "Togo": "#4e342e",
}


def generer_graphiques(historique: pd.DataFrame) -> None:
    derniere_date = historique["Date"].max()
    dernier = historique[historique["Date"] == derniere_date]
    date_txt = f"{derniere_date:%d/%m/%Y}"

    # 1. Une courbe par pays (dernière date)
    dossier_courbes = DOSSIER / "graphiques" / "dernieres_courbes"
    for pays, groupe in dernier.groupby("Pays"):
        groupe = groupe.sort_values("Maturite_annees")
        fig, ax = plt.subplots(figsize=(9, 5.5))
        if groupe["Taux_zero_coupon"].notna().any():
            ax.plot(groupe["Maturite_annees"], groupe["Taux_zero_coupon"] * 100,
                    "o--", color="#9e9e9e", label="Taux zéro coupon")
        ax.plot(groupe["Maturite_annees"], groupe["Taux_apres_lissage"] * 100,
                "o-", color=COULEURS_PAYS.get(pays, "#1565c0"), linewidth=2,
                label="Taux après lissage")
        ax.set_title(f"Courbe des taux — {pays} (au {date_txt})",
                     fontsize=13, fontweight="bold")
        ax.set_xlabel("Maturité (années)")
        ax.set_ylabel("Taux (%)")
        ax.yaxis.set_major_formatter(mticker.FormatStrFormatter("%.1f"))
        ax.grid(alpha=0.3)
        ax.legend()
        fig.tight_layout()
        fichier = dossier_courbes / f"courbe_taux_{sans_accents(pays).replace(' ', '_').replace(chr(39), '')}.png"
        fig.savefig(fichier, dpi=130)
        plt.close(fig)

    # 2. Comparaison de tous les pays (dernière date)
    fig, ax = plt.subplots(figsize=(11, 6.5))
    for pays, groupe in dernier.groupby("Pays"):
        groupe = groupe.sort_values("Maturite_annees")
        ax.plot(groupe["Maturite_annees"], groupe["Taux_apres_lissage"] * 100,
                "o-", label=pays, color=COULEURS_PAYS.get(pays), linewidth=1.8,
                markersize=4)
    ax.set_title(f"Courbes des taux des émetteurs UEMOA (au {date_txt})",
                 fontsize=13, fontweight="bold")
    ax.set_xlabel("Maturité (années)")
    ax.set_ylabel("Taux après lissage (%)")
    ax.grid(alpha=0.3)
    ax.legend(ncol=2, fontsize=9)
    fig.tight_layout()
    fig.savefig(DOSSIER / "graphiques" / "comparaison" / "comparaison_courbes_pays.png",
                dpi=130)
    plt.close(fig)

    # 3. Évolution dans le temps par pays (maturités repères)
    dossier_evolution = DOSSIER / "graphiques" / "evolution"
    reperes = [(1.0, "1 an"), (5.0, "5 ans"), (10.0, "10 ans")]
    for pays, groupe in historique.groupby("Pays"):
        fig, ax = plt.subplots(figsize=(11, 5.5))
        trace = False
        for maturite, etiquette in reperes:
            serie = (groupe[(groupe["Maturite_annees"] - maturite).abs() < 0.01]
                     .sort_values("Date"))
            if len(serie) > 1:
                ax.plot(serie["Date"], serie["Taux_apres_lissage"] * 100,
                        label=f"Maturité {etiquette}", linewidth=1.6)
                trace = True
        if not trace:
            plt.close(fig)
            continue
        ax.set_title(f"Évolution des taux — {pays}", fontsize=13, fontweight="bold")
        ax.set_ylabel("Taux après lissage (%)")
        ax.grid(alpha=0.3)
        ax.legend()
        fig.tight_layout()
        fichier = dossier_evolution / f"evolution_taux_{sans_accents(pays).replace(' ', '_').replace(chr(39), '')}.png"
        fig.savefig(fichier, dpi=130)
        plt.close(fig)


def ecrire(historique: pd.DataFrame) -> pd.Timestamp:
    """Écrit l'historique consolidé (CSV, classeur avec la dernière courbe) et les graphiques ;
    rend la date de la dernière courbe. Partagé avec scripts/importer_fichiers_site.py."""
    for sous_dossier in ["historique", "graphiques/dernieres_courbes",
                         "graphiques/comparaison", "graphiques/evolution"]:
        (DOSSIER / sous_dossier).mkdir(parents=True, exist_ok=True)
    historique.to_csv(FICHIER_CSV, index=False, encoding="utf-8-sig")
    derniere_date = historique["Date"].max()
    dernier_pivot = (historique[historique["Date"] == derniere_date]
                     .pivot_table(index=["Maturite_annees", "Maturite"],
                                  columns="Pays", values="Taux_apres_lissage")
                     .reset_index())
    with pd.ExcelWriter(FICHIER_XLSX, engine="openpyxl") as writer:
        historique.to_excel(writer, sheet_name="Historique_complet", index=False)
        dernier_pivot.to_excel(writer, sheet_name="Derniere_courbe", index=False)
    log("Génération des graphiques...")
    generer_graphiques(historique)
    log(f"OK courbes de taux : {len(historique)} points, "
        f"{historique['Date'].nunique()} dates, dernière au {derniere_date:%d/%m/%Y}")
    return derniere_date


def main() -> None:
    session = session_http()
    for sous_dossier in ["historique", "fichiers_bruts",
                         "graphiques/dernieres_courbes",
                         "graphiques/comparaison", "graphiques/evolution"]:
        (DOSSIER / sous_dossier).mkdir(parents=True, exist_ok=True)

    log(f"Téléchargement : {umoa_api.URL_COURBES}")
    publications = umoa_api.courbes_brutes(session)
    log(f"{len(publications)} publications de courbes dans la source")
    if len(publications) < MINIMUM_PUBLICATIONS:
        raise ValueError(f"Source des courbes suspecte ({len(publications)} publications)")
    source = umoa_api.lignes_courbes(publications)
    if source.empty:
        raise ValueError("Aucun point de courbe extrait de la source")
    illisibles = source["Maturite_annees"].isna().sum()
    if illisibles:
        log(f"::warning::[courbes] {illisibles} maturités illisibles : "
            f"{sorted(source.loc[source['Maturite_annees'].isna(), 'Maturite'].unique())[:5]}")

    ancien = (pd.read_csv(FICHIER_CSV, parse_dates=["Date"])
              if FICHIER_CSV.exists() else pd.DataFrame())
    historique = (umoa_api.fusionner(ancien, source, umoa_api.cle_courbe, "courbes")
                  .sort_values(["Date", "Pays", "Maturite_annees"])
                  .reset_index(drop=True))
    if not ancien.empty and historique["Date"].min() > ancien["Date"].min():
        raise AssertionError("courbes : la fusion a perdu le début de l'historique")

    derniere_date = ecrire(historique)

    # Archive du dernier fichier brut (remplace les anciens xlsx hebdomadaires).
    for ancien_brut in (DOSSIER / "fichiers_bruts").glob("*.xlsx"):
        ancien_brut.unlink()
    FICHIER_BRUT.write_text(json.dumps(publications, ensure_ascii=False), encoding="utf-8")
    # Publication hebdomadaire le vendredi : on tolère 10 j.
    alerte_fraicheur("Courbes de taux", derniere_date, seuil_jours=10)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sortie_erreur("scrape_courbes_taux", exc, releve_navigateur=True)
