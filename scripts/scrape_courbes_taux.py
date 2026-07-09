# -*- coding: utf-8 -*-
"""
Courbes des taux des émetteurs du Marché des Titres Publics (UMOA-Titres).

Source : https://www.umoatitres.org/fr/ressources-2/courbe-des-taux/
La page liste un fichier xlsx par semaine depuis fin 2018 (une feuille par
pays : Maturité / Zéro Coupon / Taux Après Lissage). Le script est
incrémental : seules les dates absentes de l'historique consolidé sont
téléchargées et parsées.

Sorties :
  data/umoa_titres/courbes_taux/historique/courbes_taux_historique.csv|.xlsx
  data/umoa_titres/courbes_taux/fichiers_bruts/COURBES-DE-TAUX-<date>.xlsx  (dernier fichier brut)
  data/umoa_titres/courbes_taux/graphiques/dernieres_courbes/courbe_taux_<pays>.png
  data/umoa_titres/courbes_taux/graphiques/comparaison/comparaison_courbes_pays.png
  data/umoa_titres/courbes_taux/graphiques/evolution/evolution_taux_<pays>.png
"""
import io
import re

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import pandas as pd

from utils import (DATA, alerte_fraicheur, detecter_pays, log,
                   maturite_en_annees, sans_accents, session_http,
                   sortie_erreur)

URL_PAGE = "https://www.umoatitres.org/fr/ressources-2/courbe-des-taux/"
DOSSIER = DATA / "umoa_titres" / "courbes_taux"
FICHIER_CSV = DOSSIER / "historique" / "courbes_taux_historique.csv"
FICHIER_XLSX = DOSSIER / "historique" / "courbes_taux_historique.xlsx"

COULEURS_PAYS = {
    "Bénin": "#2e7d32", "Burkina Faso": "#c62828", "Côte d'Ivoire": "#ef6c00",
    "Guinée-Bissau": "#6a1b9a", "Mali": "#1565c0", "Niger": "#f9a825",
    "Sénégal": "#00838f", "Togo": "#4e342e",
}


def lister_fichiers(session) -> list:
    """[(date, url), ...] triés par date croissante, dédoublonnés par date."""
    html = session.get(URL_PAGE, timeout=120).text
    liens = re.findall(
        r'href=["\']([^"\']*COURBES-DE-TAUX[^"\']*\.xlsx)["\']', html, re.I)
    fichiers = {}
    for lien in liens:
        if lien.startswith("//"):
            lien = "https:" + lien
        elif lien.startswith("/"):
            lien = "https://www.umoatitres.org" + lien
        m = re.search(r"(\d{2})[._-](\d{2})[._-](\d{4})", lien)
        if not m:
            continue
        jour, mois, annee = m.groups()
        try:
            date = pd.Timestamp(int(annee), int(mois), int(jour))
        except ValueError:
            continue
        fichiers[date] = lien
    return sorted(fichiers.items())


def parser_fichier(contenu: bytes, date: pd.Timestamp) -> pd.DataFrame:
    """Extrait les courbes de chaque feuille pays d'un fichier hebdomadaire."""
    lignes = []
    xl = pd.ExcelFile(io.BytesIO(contenu))
    for feuille in xl.sheet_names:
        pays = detecter_pays(feuille)
        if not pays:
            continue
        brut = xl.parse(feuille, header=None)
        # Cellule d'ancrage "Maturité" -> le tableau commence dessous
        position = None
        for i in range(min(len(brut), 60)):
            for j in range(len(brut.columns)):
                cellule = brut.iat[i, j]
                if isinstance(cellule, str) and "maturit" in sans_accents(cellule):
                    position = (i, j)
                    break
            if position:
                break
        if not position:
            continue
        i0, j0 = position
        noms = [str(brut.iat[i0, j0 + k]).strip()
                for k in range(1, 3) if j0 + k < len(brut.columns)]
        for i in range(i0 + 1, len(brut)):
            maturite = brut.iat[i, j0]
            if pd.isna(maturite) or not str(maturite).strip():
                break
            ligne = {
                "Date": date, "Pays": pays,
                "Maturite": str(maturite).strip(),
                "Maturite_annees": maturite_en_annees(str(maturite)),
            }
            for k, nom in enumerate(noms, start=1):
                valeur = pd.to_numeric(brut.iat[i, j0 + k], errors="coerce")
                if sans_accents(nom).startswith("zero"):
                    ligne["Taux_zero_coupon"] = valeur
                elif "lissage" in sans_accents(nom) or "taux" in sans_accents(nom):
                    ligne["Taux_apres_lissage"] = valeur
            lignes.append(ligne)
    return pd.DataFrame(lignes)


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


def main() -> None:
    session = session_http()
    for sous_dossier in ["historique", "fichiers_bruts",
                         "graphiques/dernieres_courbes",
                         "graphiques/comparaison", "graphiques/evolution"]:
        (DOSSIER / sous_dossier).mkdir(parents=True, exist_ok=True)

    fichiers = lister_fichiers(session)
    log(f"{len(fichiers)} fichiers de courbes recensés sur la page")
    if not fichiers:
        raise ValueError("Aucun fichier COURBES-DE-TAUX trouvé sur la page")

    if FICHIER_CSV.exists():
        historique = pd.read_csv(FICHIER_CSV, parse_dates=["Date"])
        dates_connues = set(historique["Date"].dt.normalize().unique())
    else:
        historique = pd.DataFrame()
        dates_connues = set()

    nouveaux = [(d, u) for d, u in fichiers if pd.Timestamp(d).normalize() not in dates_connues]
    log(f"{len(nouveaux)} nouveaux fichiers à intégrer")

    morceaux = [historique] if not historique.empty else []
    ajouts = 0
    for date, url in nouveaux:
        try:
            reponse = session.get(url, timeout=120)
            reponse.raise_for_status()
            df = parser_fichier(reponse.content, date)
            if df.empty:
                log(f"  [ATTENTION] aucune donnée extraite : {url}")
                continue
            morceaux.append(df)
            ajouts += 1
            log(f"  + {date:%d/%m/%Y} : {len(df)} points")
            # Point de sauvegarde régulier : un backfill interrompu reprendra ici
            if ajouts % 20 == 0:
                pd.concat(morceaux, ignore_index=True).to_csv(
                    FICHIER_CSV, index=False, encoding="utf-8-sig")
        except Exception as exc:
            log(f"  [ATTENTION] échec sur {url} : {exc!r}")

    if not morceaux:
        raise ValueError("Aucune donnée de courbe disponible")
    historique = (pd.concat(morceaux, ignore_index=True)
                  .drop_duplicates(subset=["Date", "Pays", "Maturite"])
                  .sort_values(["Date", "Pays", "Maturite_annees"])
                  .reset_index(drop=True))

    historique.to_csv(FICHIER_CSV, index=False, encoding="utf-8-sig")
    derniere_date = historique["Date"].max()
    dernier_pivot = (historique[historique["Date"] == derniere_date]
                     .pivot_table(index=["Maturite_annees", "Maturite"],
                                  columns="Pays", values="Taux_apres_lissage")
                     .reset_index())
    with pd.ExcelWriter(FICHIER_XLSX, engine="openpyxl") as writer:
        historique.to_excel(writer, sheet_name="Historique_complet", index=False)
        dernier_pivot.to_excel(writer, sheet_name="Derniere_courbe", index=False)

    # Archive du dernier fichier brut publié
    date_brut, url_brut = fichiers[-1]
    reponse = session.get(url_brut, timeout=120)
    if reponse.ok:
        for ancien in (DOSSIER / "fichiers_bruts").glob("*.xlsx"):
            ancien.unlink()
        nom = f"COURBES-DE-TAUX-{date_brut:%Y-%m-%d}.xlsx"
        (DOSSIER / "fichiers_bruts" / nom).write_bytes(reponse.content)

    log("Génération des graphiques...")
    generer_graphiques(historique)
    log(f"OK courbes de taux : {len(historique)} points, "
        f"{historique['Date'].nunique()} dates, dernière au {derniere_date:%d/%m/%Y}")
    # Fichier hebdomadaire publié le vendredi : on tolère 10 j.
    alerte_fraicheur("Courbes de taux", derniere_date, seuil_jours=10)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sortie_erreur("scrape_courbes_taux", exc)
