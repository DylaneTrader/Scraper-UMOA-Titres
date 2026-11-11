# -*- coding: utf-8 -*-
"""
Décisions de politique monétaire de la BCEAO (Comité de Politique Monétaire).

Source : https://www.bceao.int/fr/reunions, et pour l'historique complet la liste des
communiqués de presse (https://www.bceao.int/fr/communique-presse), filtrée sur
« Comité de Politique Monétaire » : la page des réunions ne montre que les quatre
dernières, la liste des communiqués remonte à la première réunion du Comité (2010).

Collecte incrémentale : les communiqués déjà archivés ne sont pas redemandés. La liste est
parcourue page par page, de la plus récente à la plus ancienne, et s'arrête à la première
page dont tous les communiqués du Comité sont déjà connus (ou à la fin de la liste).

Le texte brut de chaque communiqué est archivé ; l'extraction des taux est faite par
``traitements/politique_monetaire.py`` et peut être rejouée sans réseau.

Sorties :
  data/bceao/politique_monetaire/communiques_cpm.csv   (texte des communiqués)
  data/_bi/politique_monetaire.csv                     (une ligne par réunion : taux, décision)
"""
import re
import sys
import time
from urllib.parse import urljoin

import pandas as pd
from bs4 import BeautifulSoup

from utils import DATA, alerte_fraicheur, log, session_http, sortie_erreur

BASE = "https://www.bceao.int"
URL_REUNIONS = f"{BASE}/fr/reunions"
URL_LISTE = f"{BASE}/fr/communique-presse"
FILTRE = {"body_value": "Comité de Politique Monétaire", "field_date_value[min]": "",
          "field_date_value[max]": "", "field_theme_communiques_target_id": "All"}
DOSSIER = DATA / "bceao" / "politique_monetaire"
FICHIER = DOSSIER / "communiques_cpm.csv"
PAGES_MAX = 60
COLONNES = ["Date de réunion", "Date de publication", "Titre", "Lien", "Texte"]

sys.path.insert(0, str(DATA.parent))
from traitements import politique_monetaire as pm  # noqa: E402


def est_communique_cpm(titre: str) -> bool:
    """Communiqué rendant compte d'une réunion du Comité (et non une annonce de date)."""
    t = pm._simplifier(titre)
    return ("comite de politique monetaire" in t and "reunion" in t
            and "relatif a la reunion" not in t and "report" not in t)


def lire_liste(html: str) -> list[dict]:
    """Communiqués d'une page de liste : date de publication, titre, lien."""
    soupe = BeautifulSoup(html, "lxml")
    sortie = []
    for ligne in soupe.select("div.views-row"):
        lien = ligne.find("a", href=True)
        if not lien or "/communique-presse/" not in lien["href"]:
            continue
        titre = lien.get_text(" ", strip=True) or ligne.get_text(" ", strip=True)
        sortie.append({"Titre": titre, "Lien": urljoin(BASE, lien["href"]),
                       "Date de publication": pm.lire_date(ligne.get_text(" ", strip=True))})
    return sortie


def lire_communique(html: str) -> str:
    """Texte du communiqué, sans menus ni encadrés latéraux."""
    soupe = BeautifulSoup(html, "lxml")
    for parasite in soupe.select("nav, header, footer, script, style, form"):
        parasite.decompose()
    corps = (soupe.select_one("article") or soupe.select_one(".field--name-body")
             or soupe.select_one("main") or soupe.body)
    texte = corps.get_text(" ", strip=True)
    debut = re.search(r"Le Comité de Politique Monétaire|Le Comit[ée] de Politique", texte)
    if debut and corps is soupe.body:
        texte = texte[debut.start():]
    fin = re.search(r"Etats membres Bénin|Inscription à la newsletter", texte)
    return texte[:fin.start()].strip() if fin else texte.strip()


def charger_archive() -> pd.DataFrame:
    if FICHIER.exists():
        archive = pd.read_csv(FICHIER, encoding="utf-8-sig")
        for colonne in ("Date de réunion", "Date de publication"):
            archive[colonne] = pd.to_datetime(archive[colonne], errors="coerce")
        return archive
    return pd.DataFrame(columns=COLONNES)


def nouveaux_communiques(session, connus: set[str]) -> list[dict]:
    """Parcourt la liste filtrée jusqu'à retrouver des communiqués déjà archivés."""
    trouves, vus = [], set()
    # La page des réunions est la source annoncée : elle donne les plus récentes.
    reponse = session.get(URL_REUNIONS, timeout=60)
    reponse.raise_for_status()
    for item in lire_liste(reponse.text):
        if est_communique_cpm(item["Titre"]) and item["Lien"] not in connus | vus:
            trouves.append(item)
            vus.add(item["Lien"])
    for page in range(PAGES_MAX):
        # La recherche plein texte du site est lente (5 à 15 s par page) : délai large.
        reponse = session.get(URL_LISTE, params={**FILTRE, "page": page}, timeout=120)
        reponse.raise_for_status()
        items = lire_liste(reponse.text)
        log(f"  liste, page {page + 1} : {len(items)} communiqués")
        if not items:
            break
        cpm = [i for i in items if est_communique_cpm(i["Titre"])]
        nouveaux = [i for i in cpm if i["Lien"] not in connus | vus]
        trouves += nouveaux
        vus.update(i["Lien"] for i in nouveaux)
        if cpm and not nouveaux and connus:
            break
    return trouves


def main() -> None:
    session = session_http()
    archive = charger_archive()
    connus = set(archive["Lien"].dropna())
    log(f"{len(connus)} communiqués du Comité déjà archivés")
    nouveaux = nouveaux_communiques(session, connus)
    log(f"{len(nouveaux)} nouveaux communiqués à lire")
    lignes = []
    for numero, item in enumerate(nouveaux, start=1):
        log(f"  [{numero}/{len(nouveaux)}] {item['Titre'][:90]}")
        # Le site renvoie par moments vers l'accueil au lieu de la page demandée : on
        # réessaie avant de conclure qu'un communiqué a été retiré.
        for essai in range(3):
            reponse = session.get(item["Lien"], timeout=60)
            reponse.raise_for_status()
            retire = bool(reponse.history) and "/communique-presse/" not in reponse.url
            if not retire:
                break
            time.sleep(5 * (essai + 1))
        texte = "" if retire else lire_communique(reponse.text)
        if retire:
            log(f"::warning::[politique monétaire] communiqué retiré du site : {item['Lien']}")
        date = pm.date_reunion(item["Titre"], texte, item["Date de publication"])
        lignes.append({**item, "Texte": texte, "Date de réunion": date})
    tout = pd.concat([archive, pd.DataFrame(lignes, columns=COLONNES)], ignore_index=True)
    tout = (tout.drop_duplicates("Lien", keep="last")
            .sort_values(["Date de réunion", "Date de publication"], ascending=False)
            .reset_index(drop=True))
    DOSSIER.mkdir(parents=True, exist_ok=True)
    tout[COLONNES].to_csv(FICHIER, index=False, encoding="utf-8-sig",
                          date_format="%Y-%m-%d")

    # Dates d'effet officielles et réserves obligatoires du bulletin mensuel, s'il a été lu.
    decisions = pm.construire_decisions(tout, *pm.charger_bulletin())
    decisions.to_csv(pm.FICHIER_BI, index=False, encoding="utf-8", date_format="%Y-%m-%d")
    sans_taux = decisions["Taux directeur"].isna().sum()
    if sans_taux:
        log(f"::warning::[politique monétaire] {sans_taux} réunion(s) sans taux directeur "
            "lisible dans le communiqué : voir data/bceao/politique_monetaire/.")
    derniere = decisions.iloc[-1]
    log(f"OK politique monétaire : {len(decisions)} réunions de "
        f"{decisions['Date de réunion'].min():%m/%Y} à {derniere['Date de réunion']:%d/%m/%Y} ; "
        f"taux directeur {derniere['Taux directeur']:.2%}, "
        f"guichet de prêt marginal {derniere['Guichet de prêt marginal']:.2%}")
    # Le Comité se réunit chaque trimestre : au-delà de quatre mois, la collecte a un problème.
    alerte_fraicheur("Politique monétaire (BCEAO)", derniere["Date de réunion"], 120)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sortie_erreur("scrape_politique_monetaire", exc)
