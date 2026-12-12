# -*- coding: utf-8 -*-
"""
Importe les fichiers qu'umoatitres.org publie en téléchargement, enregistrés à la main.

Les pages « Courbes des taux » et « Marché primaire » du site refondu ne montrent pas de
tableau : elles listent des documents à télécharger. Le favori « Capture UMOA » n'y trouve donc
rien à lire (captures du 12/12/2026). La personne qui consulte le site télécharge elle-même les
fichiers d'un clic, les dépose dans data/releves/, et ce script les lit. Il ne fait aucune
requête au site.

Fichiers reconnus :

  * **courbes de taux** (classeur .xls ou .xlsx « COURBES DE TAUX au JJ/MM/AAAA ») : une feuille
    par pays, un tableau Maturité / Zéro coupon / Taux après lissage sous une cellule
    « Maturité ». La date vient du titre de la feuille (« Togo - COURBE DES TAUX 06/11/2026 »),
    à défaut du nom du fichier. Les points sont fusionnés avec l'historique consolidé comme le
    fait scrape_courbes_taux.py (clé date + pays + maturité, le fichier l'emportant) ;
  * **liste mensuelle des titres en vie** (PDF « Liste des titres publics émis par voie
    d'adjudication en vie », UT-LTV-JJ.MM.AAAA.pdf) : un titre par ligne (ISIN, maturité,
    dates de valeur et d'échéance, encours, coupon, amortissement), contrôlé contre le nombre
    de titres et les encours annoncés par pays. Ajoutée à data/umoa_titres/titres_en_vie/ ;
  * **autres rapports mensuels** du marché primaire (« Synthèse du Marché primaire des Titres
    Publics », « Liste des titres publics émis par voie d'adjudication en vie ») : archivés tels
    quels dans data/umoa_titres/rapports_mensuels/, leur lecture sera ajoutée une fois le
    premier fichier réel examiné ;
  * tout autre fichier .xls, .xlsx ou .pdf : archivé dans le même dossier, avec un avertissement.

Usage (le point d'entrée habituel est importer_releve.py, qui aiguille vers ce script) :
    python scripts/importer_fichiers_site.py ~/Downloads/COURBES-DE-TAUX-2026-12-04.xlsx
"""
from __future__ import annotations

import io
import json
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

import umoa_api  # noqa: E402
from utils import (CLE_FICHIERS_SITE, DATA, detecter_pays, log,  # noqa: E402
                   maturite_en_annees, sans_accents)

EXTENSIONS = (".xls", ".xlsx", ".pdf")
JOURNAL = DATA / "sources_conformite.json"
ARCHIVE_COURBES = DATA / "umoa_titres" / "courbes_taux" / "fichiers_site"
ARCHIVE_RAPPORTS = DATA / "umoa_titres" / "rapports_mensuels"
#: Une courbe complète compte au moins une dizaine de maturités par pays.
MINIMUM_POINTS_PAR_PAYS = 8

_DATE_TEXTE = re.compile(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})")
_DATE_ISO = re.compile(r"(\d{4})[-_.](\d{2})[-_.](\d{2})")


class FichierInvalide(ValueError):
    """Fichier illisible, ou classeur de courbes sans courbe exploitable."""


def est_fichier_site(chemin: Path) -> bool:
    return Path(chemin).suffix.lower() in EXTENSIONS


def date_dans(texte: str) -> "pd.Timestamp | None":
    """Première date lisible d'un texte : JJ/MM/AAAA (titre de feuille) ou AAAA-MM-JJ (nom)."""
    texte = str(texte or "")
    for motif, ordre in ((_DATE_TEXTE, (3, 2, 1)), (_DATE_ISO, (1, 2, 3))):
        for m in motif.finditer(texte):
            annee, mois, jour = (int(m.group(i)) for i in ordre)
            try:
                return pd.Timestamp(annee, mois, jour)
            except ValueError:
                continue
    return None


def _taux(valeur) -> float:
    """Taux en décimal : 0.0597 reste tel quel ; 5,97 ou « 5,97 % » devient 0.0597."""
    if isinstance(valeur, str):
        valeur = valeur.replace("%", "").replace(" ", "").replace(" ", "").replace(",", ".")
    nombre = pd.to_numeric(valeur, errors="coerce")
    if pd.isna(nombre):
        return float("nan")
    return float(nombre) / 100 if abs(float(nombre)) > 1 else float(nombre)


def _ancre(brut: pd.DataFrame) -> "tuple[int, int] | None":
    for i in range(min(len(brut), 80)):
        for j in range(len(brut.columns)):
            cellule = brut.iat[i, j]
            if isinstance(cellule, str) and "maturit" in sans_accents(cellule):
                return i, j
    return None


def _titre(brut: pd.DataFrame, jusqua: int) -> str:
    """Textes des lignes au-dessus du tableau : titre de la feuille, avec la date."""
    morceaux = []
    for i in range(min(jusqua, len(brut))):
        morceaux += [str(v) for v in brut.iloc[i].tolist() if isinstance(v, str)]
    return " ".join(morceaux)


def lire_courbes(contenu: bytes, nom: str) -> pd.DataFrame:
    """Points de courbe d'un classeur hebdomadaire, au format de l'historique consolidé."""
    try:
        classeur = pd.ExcelFile(io.BytesIO(contenu))
    except Exception as exc:  # noqa: BLE001 (xlrd, openpyxl : erreurs de natures diverses)
        raise FichierInvalide(f"{nom} : classeur illisible ({exc})") from exc
    date_du_nom = date_dans(nom)
    lignes = []
    for feuille in classeur.sheet_names:
        brut = classeur.parse(feuille, header=None)
        position = _ancre(brut)
        if position is None:
            continue
        i0, j0 = position
        titre = _titre(brut, i0)
        pays = detecter_pays(feuille) or detecter_pays(titre)
        if not pays:
            continue
        date = date_dans(titre) or date_du_nom
        if date is None:
            raise FichierInvalide(f"{nom} : date de la courbe introuvable (feuille {feuille})")
        noms = [sans_accents(str(brut.iat[i0, j0 + k])) for k in range(1, 3) if j0 + k < len(brut.columns)]
        for i in range(i0 + 1, len(brut)):
            maturite = brut.iat[i, j0]
            if pd.isna(maturite) or not str(maturite).strip():
                break
            ligne = {"Date": date, "Pays": pays, "Maturite": str(maturite).strip(),
                     "Maturite_annees": maturite_en_annees(str(maturite)),
                     "Taux_zero_coupon": float("nan"), "Taux_apres_lissage": float("nan")}
            for k, entete in enumerate(noms, start=1):
                if entete.startswith("zero"):
                    ligne["Taux_zero_coupon"] = _taux(brut.iat[i, j0 + k])
                elif "lissage" in entete or "taux" in entete:
                    ligne["Taux_apres_lissage"] = _taux(brut.iat[i, j0 + k])
            lignes.append(ligne)
    points = pd.DataFrame(lignes)
    if points.empty:
        raise FichierInvalide(f"{nom} : aucune courbe reconnue (ni cellule « Maturité », ni feuille pays)")
    points = points.dropna(subset=["Maturite_annees", "Taux_apres_lissage"], how="any")
    courts = points.groupby("Pays").size()
    courts = courts[courts < MINIMUM_POINTS_PAR_PAYS]
    if not courts.empty:
        raise FichierInvalide(f"{nom} : courbes incomplètes ({', '.join(f'{p} {n} points' for p, n in courts.items())})")
    if points["Date"].nunique() > 1:
        log(f"::warning::{nom} : plusieurs dates dans le classeur ({sorted(points['Date'].dt.strftime('%d/%m/%Y').unique())}).")
    return points.reset_index(drop=True)


# --------------------------------------------------------- liste mensuelle des titres en vie
ARCHIVE_TITRES_EN_VIE = DATA / "umoa_titres" / "titres_en_vie"
FICHIER_TITRES_EN_VIE = ARCHIVE_TITRES_EN_VIE / "titres_en_vie.csv"
_MOIS_COURTS = {"janv": 1, "fevr": 2, "mars": 3, "avr": 4, "mai": 5, "juin": 6, "juil": 7,
                "aout": 8, "sept": 9, "oct": 10, "nov": 11, "dec": 12}
_MOIS_LONGS = {"janvier": 1, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7,
               "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11, "decembre": 12}
#: Une ligne de titre : ISIN, maturité à l'émission, durée restante, date de valeur, échéance,
#: encours (milliards), coupon (absent pour un BAT), périodicité, amortissement, différé.
_LIGNE_TITRE = re.compile(
    r"^\s*(?P<isin>[A-Z]{2}[A-Z0-9]{9}\d)\s+(?P<mat>\d+(?:,\d+)?\s*(?:ans?|mois))\s+"
    r"(?P<reste>\d+(?:,\d+)?)\s*ans?\s+(?P<valeur>\d{1,2}\.\S+?\.\d{2})\s+"
    r"(?P<echeance>\d{1,2}\.\S+?\.\d{2})\s+(?P<encours>\d{1,3}(?:[ \u202f]\d{3})*,\d{2})\s+"
    r"(?:(?P<coupon>\d+,\d+)\s+)?(?P<periodicite>[A-Z])\s+(?P<amortissement>[A-Z]+)"
    r"(?:\s+(?P<differe>\d+))?\s*$")
_EN_TETE_PAYS = re.compile(r"Au\s+(?P<jour>\d{1,2})\s+(?P<mois>[a-zéû ]+?)\s+(?P<annee>\d{4}),\s+sur le MTP,"
                           r".*?compte au total\s+(?P<nombre>\d+)\s+Titres en Vie pour un Encours Total de\s+"
                           r"(?P<encours>[\d \u202f]+,\d{2})", re.I)
_TOTAL = re.compile(r"Total (?P<sorte>Obligations|Bons) Assimilables du Tr[ée]sor\s+(?P<encours>[\d \u202f]+,\d{2})")


class _Pdf(Exception):
    pass


def _nombre_fr(texte: str) -> float:
    return float(str(texte).replace("\u202f", "").replace(" ", "").replace(",", "."))


def _date_courte(texte: str) -> pd.Timestamp:
    """« 19.janv.24 » -> 2024-01-19."""
    jour, mois, annee = texte.split(".")
    numero = _MOIS_COURTS.get(sans_accents(mois).rstrip(".")[:4]) or _MOIS_COURTS.get(sans_accents(mois)[:3])
    if numero is None:
        raise FichierInvalide(f"mois illisible : {texte}")
    return pd.Timestamp(2000 + int(annee), numero, int(jour))


def texte_pdf(contenu: bytes) -> str:
    import pdfplumber
    try:
        with pdfplumber.open(io.BytesIO(contenu)) as pdf:
            return "\n".join(page.extract_text() or "" for page in pdf.pages)
    except Exception as exc:  # noqa: BLE001 (pdfminer : erreurs de natures diverses)
        raise FichierInvalide(f"PDF illisible ({exc})") from exc


def est_liste_titres_en_vie(texte: str) -> bool:
    t = sans_accents(texte[:4000]).replace("\n", " ")
    return "titres publics" in t and "en vie" in t and "adjudication" in t


def lire_titres_en_vie(texte: str, nom: str) -> pd.DataFrame:
    """Titres en vie par pays et par instrument, contrôlés contre les totaux du document."""
    lignes, controles, pays, sorte, arrete = [], [], "", "", None
    for ligne in texte.splitlines():
        entete = _EN_TETE_PAYS.search(ligne.replace("nov embre", "novembre"))
        if entete:
            pays = detecter_pays(ligne)
            mois = _MOIS_LONGS.get(sans_accents(entete["mois"]).replace(" ", ""))
            if mois:
                arrete = pd.Timestamp(int(entete["annee"]), mois, int(entete["jour"]))
            controles.append({"pays": pays, "nombre": int(entete["nombre"]),
                              "encours": _nombre_fr(entete["encours"]), "sortes": {}})
            sorte = "OAT"      # chaque pays ouvre sur ses obligations, puis ses bons
            continue
        t = sans_accents(ligne)
        if "obligations assimilables" in t and "total" not in t:
            sorte = "OAT"
        elif "bons assimilables" in t and "total" not in t:
            sorte = "BAT"
        total = _TOTAL.search(ligne)
        if total and controles:
            controles[-1]["sortes"]["OAT" if total["sorte"] == "Obligations" else "BAT"] = _nombre_fr(total["encours"])
            continue
        m = _LIGNE_TITRE.match(ligne)
        if not m:
            continue
        if not pays:
            raise FichierInvalide(f"{nom} : titre {m['isin']} avant tout en-tête de pays")
        lignes.append({
            "Pays": pays, "Instrument": sorte or ("BAT" if m["coupon"] is None else "OAT"),
            "ISIN": m["isin"], "Maturité à l'émission": re.sub(r"\s+", " ", m["mat"]),
            "Maturité (mois)": maturite_en_annees(m["mat"]) * 12,
            "Durée moyenne restante (années)": _nombre_fr(m["reste"]),
            "Date de valeur": _date_courte(m["valeur"]), "Échéance": _date_courte(m["echeance"]),
            "Encours (milliards FCFA)": _nombre_fr(m["encours"]),
            "Taux coupon (%)": _nombre_fr(m["coupon"]) if m["coupon"] else float("nan"),
            "Périodicité": m["periodicite"], "Mode d'amortissement": m["amortissement"],
            "Différé (années)": float(m["differe"]) if m["differe"] else float("nan"),
        })
    titres = pd.DataFrame(lignes)
    if titres.empty or arrete is None:
        raise FichierInvalide(f"{nom} : aucun titre ou date d'arrêté introuvable")
    titres.insert(0, "Date d'arrêté", arrete)
    ecarts = []
    for c in controles:
        du_pays = titres[titres["Pays"] == c["pays"]]
        if len(du_pays) != c["nombre"]:
            ecarts.append(f"{c['pays']} : {len(du_pays)} titres lus, {c['nombre']} annoncés")
        if abs(du_pays["Encours (milliards FCFA)"].sum() - c["encours"]) > 0.05 + 0.005 * len(du_pays):
            ecarts.append(f"{c['pays']} : encours lu {du_pays['Encours (milliards FCFA)'].sum():.2f}, "
                          f"annoncé {c['encours']:.2f}")
        for instrument, attendu in c["sortes"].items():
            lu = du_pays.loc[du_pays["Instrument"] == instrument, "Encours (milliards FCFA)"].sum()
            if abs(lu - attendu) > 0.05 + 0.005 * len(du_pays):
                ecarts.append(f"{c['pays']} {instrument} : encours lu {lu:.2f}, annoncé {attendu:.2f}")
    if ecarts or not controles:
        raise FichierInvalide(f"{nom} : lecture incomplète ({'; '.join(ecarts) or 'aucun total de contrôle'})")
    return titres


def integrer_titres_en_vie(titres: pd.DataFrame) -> dict:
    """Ajoute la liste du mois à l'historique (clé : date d'arrêté + ISIN, la liste l'emporte)."""
    ARCHIVE_TITRES_EN_VIE.mkdir(parents=True, exist_ok=True)
    ancien = (pd.read_csv(FICHIER_TITRES_EN_VIE, parse_dates=["Date d'arrêté", "Date de valeur", "Échéance"])
              if FICHIER_TITRES_EN_VIE.exists() else pd.DataFrame(columns=titres.columns))
    arrete = titres["Date d'arrêté"].iloc[0]
    garde = ancien[pd.to_datetime(ancien["Date d'arrêté"]) != arrete] if not ancien.empty else ancien
    historique = (pd.concat([garde, titres], ignore_index=True)
                  .sort_values(["Date d'arrêté", "Pays", "Instrument", "Échéance", "ISIN"]).reset_index(drop=True))
    historique.to_csv(FICHIER_TITRES_EN_VIE, index=False, encoding="utf-8-sig")
    return {"arrete": f"{arrete:%d/%m/%Y}", "titres": len(titres),
            "encours_milliards": round(float(titres["Encours (milliards FCFA)"].sum()), 2),
            "mois_dans_l_historique": int(pd.to_datetime(historique["Date d'arrêté"]).nunique())}


def nouveaux_titres_du_mois(titres: pd.DataFrame) -> pd.DataFrame:
    """Titres de la liste mis en place dans le mois d'arrêté et absents des adjudications connues."""
    import scrape_emissions_primaire as primaire
    arrete = titres["Date d'arrêté"].iloc[0]
    du_mois = titres[(titres["Date de valeur"].dt.year == arrete.year) & (titres["Date de valeur"].dt.month == arrete.month)]
    connus = set(primaire.lire_historique(primaire.FICHIER_CSV)["ISIN"].dropna().astype(str).str.upper())
    return du_mois[~du_mois["ISIN"].str.upper().isin(connus)]


def genre(chemin: Path) -> str:
    """« courbes », « rapport » ou « autre », d'après le nom puis le contenu du fichier."""
    nom = sans_accents(Path(chemin).name)
    if "courbe" in nom:
        return "courbes"
    if Path(chemin).suffix.lower() == ".pdf" and ("ltv" in nom or "en vie" in nom or "en-vie" in nom
                                                  or "en_vie" in nom):
        return "titres_en_vie"
    if any(m in nom for m in ("synthese", "titres publics", "titres_publics", "titres-publics",
                              "en vie", "en_vie", "en-vie", "marche primaire", "marche-primaire")):
        return "rapport"
    if Path(chemin).suffix.lower() in (".xls", ".xlsx"):
        try:
            lire_courbes(Path(chemin).read_bytes(), Path(chemin).name)
            return "courbes"
        except FichierInvalide:
            pass
    if Path(chemin).suffix.lower() == ".pdf":
        try:
            if est_liste_titres_en_vie(texte_pdf(Path(chemin).read_bytes())):
                return "titres_en_vie"
        except FichierInvalide:
            pass
        return "rapport"
    return "autre"


def integrer_courbes(points: pd.DataFrame) -> dict:
    """Fusionne les points avec l'historique et réécrit les sorties des courbes."""
    import scrape_courbes_taux as courbes

    ancien = (pd.read_csv(courbes.FICHIER_CSV, parse_dates=["Date"])
              if courbes.FICHIER_CSV.exists() else pd.DataFrame())
    dates_avant = set(ancien["Date"].dt.normalize()) if not ancien.empty else set()
    historique = (umoa_api.fusionner(ancien, points, umoa_api.cle_courbe, "courbes")
                  .sort_values(["Date", "Pays", "Maturite_annees"]).reset_index(drop=True))
    if not ancien.empty and historique["Date"].min() > ancien["Date"].min():
        raise AssertionError("courbes : la fusion a perdu le début de l'historique")
    courbes.ecrire(historique)
    nouvelles = sorted(set(points["Date"].dt.normalize()) - dates_avant)
    return {"points": len(points), "dates_nouvelles": [f"{d:%d/%m/%Y}" for d in nouvelles],
            "derniere": f"{historique['Date'].max():%d/%m/%Y}"}


def archiver(chemin: Path, dossier: Path, nom: "str | None" = None) -> Path:
    dossier.mkdir(parents=True, exist_ok=True)
    cible = dossier / (nom or Path(chemin).name)
    if Path(chemin).resolve() != cible.resolve():
        shutil.copyfile(chemin, cible)
    return cible


def inscrire_au_journal(fichiers: list[dict]) -> None:
    try:
        journal = json.loads(JOURNAL.read_text(encoding="utf-8")) if JOURNAL.exists() else {}
    except (OSError, ValueError):
        journal = {}
    maintenant = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    courbes = [f for f in fichiers if f["genre"] == "courbes"]
    journal[CLE_FICHIERS_SITE] = {
        "domaine": "umoatitres.org",
        "mode": "fichiers publiés par le site, téléchargés à la main dans un navigateur puis déposés "
                "dans data/releves/ (scripts/importer_fichiers_site.py), sans requête automatique",
        "releve_le": maintenant,
        "importe_le": maintenant,
        "requetes_derniere_execution": 0,
        "flux_releves": ["courbes"] if courbes else [],
        "fichiers": fichiers,
    }
    JOURNAL.write_text(json.dumps(journal, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def importer(fichiers: list[Path], verifier_seulement: bool = False) -> list[dict]:
    """Importe des fichiers téléchargés ; rend, pour chacun, ce qui en a été fait."""
    bilan, points = [], []
    for chemin in sorted(Path(f) for f in fichiers):
        sorte = genre(chemin)
        entree = {"fichier": chemin.name, "genre": sorte}
        if sorte == "courbes":
            lus = lire_courbes(chemin.read_bytes(), chemin.name)
            dates = sorted(lus["Date"].dt.normalize().unique())
            entree.update(points=len(lus), pays=int(lus["Pays"].nunique()),
                          dates=[f"{pd.Timestamp(d):%d/%m/%Y}" for d in dates])
            log(f"{chemin.name} : courbes du {', '.join(entree['dates'])}, {entree['pays']} pays, "
                f"{entree['points']} points.")
            points.append(lus)
            if not verifier_seulement:
                date = pd.Timestamp(dates[-1])
                archiver(chemin, ARCHIVE_COURBES, f"COURBES-DE-TAUX-{date:%Y-%m-%d}{chemin.suffix.lower()}")
        elif sorte == "titres_en_vie":
            titres = lire_titres_en_vie(texte_pdf(chemin.read_bytes()), chemin.name)
            arrete = titres["Date d'arrêté"].iloc[0]
            entree.update(arrete=f"{arrete:%d/%m/%Y}", titres=len(titres),
                          encours_milliards=round(float(titres["Encours (milliards FCFA)"].sum()), 2))
            log(f"{chemin.name} : titres en vie au {entree['arrete']}, {len(titres)} titres, "
                f"encours {entree['encours_milliards']:,.2f} milliards FCFA (totaux du document vérifiés).")
            nouveaux = nouveaux_titres_du_mois(titres)
            entree["nouveaux_du_mois"] = len(nouveaux)
            if len(nouveaux):
                log(f"  {len(nouveaux)} titres mis en place en {arrete:%m/%Y} absents des adjudications connues : "
                    + ", ".join(f"{r.Pays} {r.Instrument} {r.ISIN}" for r in nouveaux.itertuples()))
            if not verifier_seulement:
                integrer_titres_en_vie(titres)
                archiver(chemin, ARCHIVE_TITRES_EN_VIE)
        else:
            log(f"{'::warning::' if sorte == 'autre' else ''}{chemin.name} : "
                f"{'rapport mensuel' if sorte == 'rapport' else 'fichier non reconnu'}, archivé dans "
                f"data/umoa_titres/rapports_mensuels/ (lecture à ajouter d'après ce premier fichier).")
            if not verifier_seulement:
                archiver(chemin, ARCHIVE_RAPPORTS)
        bilan.append(entree)
    if verifier_seulement:
        log("Vérification seule : aucune donnée modifiée.")
        return bilan
    if points:
        resultat = integrer_courbes(pd.concat(points, ignore_index=True))
        nouvelles = ", ".join(resultat["dates_nouvelles"]) or "aucune (dates déjà connues, valeurs remplacées)"
        log(f"OK courbes : dates nouvelles {nouvelles} ; dernière courbe au {resultat['derniere']}.")
    inscrire_au_journal(bilan)
    return bilan


def main(argv: "list[str] | None" = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Importe des fichiers téléchargés depuis umoatitres.org.")
    ap.add_argument("fichiers", type=Path, nargs="+")
    ap.add_argument("--verifier", action="store_true", help="contrôler sans rien importer")
    args = ap.parse_args(argv)
    try:
        importer(args.fichiers, args.verifier)
    except FichierInvalide as exc:
        log(f"[ERREUR] fichier refusé : {exc}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
