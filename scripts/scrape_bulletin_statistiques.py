# -*- coding: utf-8 -*-
"""
Bulletin mensuel des statistiques de la BCEAO (partie II, environnement interne).

Source : https://www.bceao.int/fr/publications/bulletins, série « Bulletin mensuel des
statistiques » (publiée depuis 2018). Chaque bulletin est un PDF ; on en lit quatre
tableaux (voir ``traitements/bulletin_bceao.py``) :

  2.2.1.1  taux directeurs : date d'effet officielle de chaque modification ;
  2.2.1.2  taux moyen pondéré des adjudications de refinancement, semaine par semaine ;
  2.2.6.1  coefficients de réserves obligatoires, par pays, depuis 1993 ;
  2.3.2.1  inflation par pays : glissement annuel des derniers mois et moyennes annuelles.

Collecte incrémentale : les bulletins déjà lus (registre ``bulletins_lus.csv``) ne sont pas
retéléchargés ; la liste s'arrête à la première page dont tous les bulletins mensuels sont
connus. Les PDF ne sont pas conservés : seuls les tableaux lus le sont, cumulés d'un
bulletin à l'autre (le plus récent l'emporte, l'inflation étant révisée).

Les dates d'effet du bulletin complètent ensuite les décisions du Comité de Politique
Monétaire (``data/_bi/politique_monetaire.csv``), et les écarts avec les communiqués sont
signalés.

Sorties :
  data/bceao/bulletin_statistiques/bulletins_lus.csv
  data/bceao/bulletin_statistiques/taux_directeurs_bulletin.csv
  data/bceao/bulletin_statistiques/reserves_obligatoires.csv
  data/_bi/inflation_uemoa.csv
  data/_bi/refinancement_bceao.csv
  data/_bi/politique_monetaire.csv                  (dates d'effet et réserves complétées)
"""
import re
import sys
from urllib.parse import unquote, urljoin

import pandas as pd
import requests
from bs4 import BeautifulSoup

from utils import DATA, alerte_fraicheur, log, session_http, sortie_erreur

sys.path.insert(0, str(DATA.parent))
from traitements import bulletin_bceao as bb  # noqa: E402
from traitements import politique_monetaire as pm  # noqa: E402

BASE = "https://www.bceao.int"
URL_LISTE = f"{BASE}/fr/publications/bulletins"
DOSSIER = DATA / "bceao" / "bulletin_statistiques"
REGISTRE = DOSSIER / "bulletins_lus.csv"
FICHIER_DIRECTEURS = DOSSIER / "taux_directeurs_bulletin.csv"
FICHIER_RESERVES = DOSSIER / "reserves_obligatoires.csv"
PAGES_MAX = 40
#: Le « Bulletin mensuel des statistiques » commence en avril 2018 ; les séries antérieures
#: (statistiques monétaires et financières, statistiques économiques de l'UEMOA) ont une
#: autre présentation.
PREMIER_MOIS = pd.Timestamp("2018-04-01")


def est_bulletin_mensuel(titre: str) -> bool:
    t = bb.simplifier(titre)
    return bool(re.search(r"bulletin mensuel de[s]? statistiques\s*-", t))


def lire_liste(html: str) -> list[dict]:
    soupe = BeautifulSoup(html, "lxml")
    sortie = []
    for ligne in soupe.select("div.views-row"):
        for lien in ligne.find_all("a", href=True):
            titre = lien.get_text(" ", strip=True)
            if "/publications/" in lien["href"] and est_bulletin_mensuel(titre):
                sortie.append({"Titre": titre, "Page": urljoin(BASE, lien["href"].strip()),
                               "Bulletin": bb.mois_du_bulletin(titre)})
                break
    return sortie


def lien_pdf(html: str, page: str) -> str | None:
    """Lien du PDF du bulletin. Le lien n'est pas toujours dans le corps de la page : on
    prend le premier PDF dont le nom évoque un bulletin, en écartant ceux du menu du site
    (rapports sur la politique monétaire)."""
    soupe = BeautifulSoup(html, "lxml")
    pdfs = [urljoin(page, a["href"].strip()) for a in soupe.find_all("a", href=True)
            if a["href"].lower().split("?")[0].strip().endswith(".pdf")]
    noms = [bb.simplifier(unquote(u)) for u in pdfs]
    for url, nom in zip(pdfs, noms):
        if "bulletin" in nom:
            return url
    for url, nom in zip(pdfs, noms):
        if "rapport sur la politique" not in nom:
            return url
    return None


def obtenir(session, url: str, essais: int = 3):
    """Page ou fichier demandé. Le site renvoie par moments vers sa page d'accueil au lieu
    de la page demandée : on réessaie après une pause avant de conclure."""
    import time
    reponse = None
    for essai in range(essais):
        reponse = session.get(url, timeout=180)
        reponse.raise_for_status()
        if not reponse.history or "/fr" != reponse.url.rstrip("/")[-3:]:
            return reponse
        time.sleep(5 * (essai + 1))
    return reponse


def charger(chemin, dates=()) -> pd.DataFrame:
    if not chemin.exists():
        return pd.DataFrame()
    cadre = pd.read_csv(chemin, encoding="utf-8")
    for colonne in dates:
        if colonne in cadre:
            cadre[colonne] = pd.to_datetime(cadre[colonne], errors="coerce")
    return cadre


NOMS_MOIS = ["janvier", "fevrier", "mars", "avril", "mai", "juin", "juillet", "aout",
             "septembre", "octobre", "novembre", "decembre"]


def derniere_page(html: str) -> int:
    numeros = [int(n) for n in re.findall(r"[?&]page=(\d+)", html)]
    return max(numeros) if numeros else 0


def a_lire(session, registre: pd.DataFrame) -> list[dict]:
    """Bulletins mensuels de la liste qui ne sont pas encore lus.

    Sans registre (première collecte), toute la liste est parcourue : sa pagination n'est
    pas stable d'une requête à l'autre, un arrêt anticipé laisserait des trous. Ensuite, la
    liste s'arrête à la première page dont tous les bulletins sont connus.
    """
    # Un bulletin dont le PDF n'a pas pu être obtenu sera redemandé à la prochaine exécution.
    connus = (set(registre.loc[registre["PDF"].notna(), "Page"]) if not registre.empty
              else set())
    trouves, vus, derniere = [], set(), PAGES_MAX - 1
    for page in range(PAGES_MAX):
        if page > derniere:
            break
        reponse = obtenir(session, f"{URL_LISTE}?page={page}")
        if page == 0:
            derniere = min(derniere_page(reponse.text), PAGES_MAX - 1)
        items = [i for i in lire_liste(reponse.text)
                 if pd.notna(i["Bulletin"]) and i["Bulletin"] >= PREMIER_MOIS]
        nouveaux = [i for i in items if i["Page"] not in connus | vus]
        trouves += nouveaux
        vus.update(i["Page"] for i in nouveaux)
        log(f"  liste, page {page + 1} : {len(items)} bulletins mensuels, "
            f"{len(nouveaux)} nouveaux")
        if connus and items and not nouveaux:
            break
    return trouves


def mois_manquants(registre: pd.DataFrame, trouves: list[dict]) -> list[dict]:
    """Bulletins attendus (un par mois depuis 2018 jusqu'au dernier connu) que ni le
    registre ni la liste ne fournissent : on les cherche à leur adresse habituelle."""
    lus = set(registre.loc[registre["PDF"].notna(), "Bulletin"]) if not registre.empty \
        else set()
    connus = lus | {i["Bulletin"] for i in trouves}
    if not connus:
        return []
    attendus = pd.date_range(PREMIER_MOIS, max(connus), freq="MS")
    sortie = []
    for mois in attendus:
        if mois in connus:
            continue
        nom = f"{NOMS_MOIS[mois.month - 1]}-{mois.year}"
        sortie.append({"Titre": f"Bulletin mensuel des statistiques - {nom}",
                       "Pages candidates": [f"{BASE}/fr/publications/bulletin-mensuel-des-"
                                            f"statistiques-{nom}",
                                            f"{BASE}/fr/publications/bulletin-mensuel-de-"
                                            f"statistiques-{nom}"],
                       "Bulletin": mois})
    return sortie


def dans_la_periode(cadre: pd.DataFrame, colonne: str) -> pd.DataFrame:
    """Lignes datées entre 13 mois avant et 2 mois après le mois couvert par le bulletin."""
    if cadre.empty:
        return cadre
    bulletin = pd.to_datetime(cadre["Bulletin"])
    date = pd.to_datetime(cadre[colonne])
    garde = (date >= bulletin - pd.DateOffset(months=13)) & \
        (date <= bulletin + pd.DateOffset(months=2))
    if (~garde).any():
        log(f"  {int((~garde).sum())} ligne(s) hors de la période du bulletin écartée(s)")
    return cadre[garde].reset_index(drop=True)


def main() -> None:
    session = session_http()
    DOSSIER.mkdir(parents=True, exist_ok=True)
    registre = charger(REGISTRE, ["Bulletin", "Lu le"])
    directeurs = charger(FICHIER_DIRECTEURS, ["Bulletin"])
    reserves = charger(FICHIER_RESERVES, ["Début", "Bulletin"])
    inflation = charger(bb.FICHIER_INFLATION, ["Date", "Bulletin"])
    refinancement = charger(bb.FICHIER_REFINANCEMENT, ["Date", "Bulletin"])

    nouveaux = a_lire(session, registre)
    for item in mois_manquants(registre, nouveaux):
        for page in item.pop("Pages candidates"):
            try:
                reponse = obtenir(session, page)
            except requests.HTTPError:
                continue
            if "/publications/" in reponse.url and reponse.url.rstrip("/").endswith(
                    page.rsplit("/", 1)[-1]):
                nouveaux.append({**item, "Page": page})
                log(f"  {item['Titre']} : absent de la liste, trouvé à son adresse")
                break
        else:
            log(f"::warning::[bulletin BCEAO] {item['Titre']} : introuvable sur le site")
    nouveaux = sorted(nouveaux, key=lambda i: i["Bulletin"])
    log(f"{len(nouveaux)} bulletins à lire")
    lus = []
    for numero, item in enumerate(nouveaux, start=1):
        mois = item["Bulletin"]
        etat = {**item, "PDF": None, "Lu le": pd.Timestamp.today().normalize(),
                "Tableaux lus": ""}
        page = obtenir(session, item["Page"])
        pdf = lien_pdf(page.text, item["Page"]) if "/publications/" in page.url else None
        if pdf is None:
            log(f"::warning::[bulletin BCEAO] {item['Titre']} : PDF introuvable")
            lus.append(etat)
            continue
        etat["PDF"] = pdf
        contenu = obtenir(session, pdf)
        if not contenu.content.startswith(b"%PDF"):
            log(f"::warning::[bulletin BCEAO] {item['Titre']} : le fichier reçu n'est pas un PDF")
            etat["PDF"] = None
            lus.append(etat)
            continue
        try:
            textes = bb.pages(contenu.content)
        except Exception as exc:  # PDF illisible : signalé, les autres bulletins continuent
            # Un PDF corrompu sur le site le restera : il est noté comme lu, sans tableau,
            # pour ne pas le retélécharger chaque jour.
            log(f"::warning::[bulletin BCEAO] {item['Titre']} : PDF illisible ({exc!r})")
            lus.append(etat)
            continue
        tableaux = {
            "taux directeurs": bb.taux_directeurs(textes),
            "refinancement": bb.refinancement(textes),
            "réserves obligatoires": bb.reserves_obligatoires(textes),
            "inflation": bb.inflation(textes),
        }
        for cadre in tableaux.values():
            cadre["Bulletin"] = mois
        # Une même modification est datée différemment selon les éditions du bulletin (la
        # baisse de mars 2013 : 19 mars en 2020, 16 mars en 2024) : la plus récente l'emporte.
        directeurs = bb.cumuler(directeurs, tableaux["taux directeurs"],
                                ["Taux directeur", "Guichet de prêt marginal",
                                 "Variation du taux directeur", "Variation du guichet"])
        refinancement = bb.cumuler(refinancement, tableaux["refinancement"], ["Date"])
        reserves = bb.cumuler(reserves, tableaux["réserves obligatoires"], ["Début"])
        inflation = bb.cumuler(inflation, tableaux["inflation"], ["Pays", "Période", "Date"])
        etat["Tableaux lus"] = ", ".join(n for n, c in tableaux.items() if not c.empty)
        log(f"  [{numero}/{len(nouveaux)}] {item['Titre']} : {etat['Tableaux lus'] or 'aucun'}")
        if tableaux["inflation"].empty:
            log(f"::warning::[bulletin BCEAO] {item['Titre']} : tableau d'inflation non lu")
        lus.append(etat)

    # Une date hors de la période que couvre le bulletin est une coquille (le bulletin de
    # novembre 2019 imprime « 2009 » pour quatre adjudications de 2019) : écartée.
    refinancement = dans_la_periode(refinancement, "Date")
    if not inflation.empty:
        mensuel = inflation["Période"] == "Mois"
        inflation = pd.concat([inflation[~mensuel], dans_la_periode(inflation[mensuel], "Date")],
                              ignore_index=True).sort_values(["Pays", "Période", "Date"])

    if lus:
        registre = pd.concat([registre, pd.DataFrame(lus)], ignore_index=True) \
            .drop_duplicates("Page", keep="last").sort_values("Bulletin", ascending=False)
    ecrire = dict(index=False, encoding="utf-8", date_format="%Y-%m-%d")
    registre.to_csv(REGISTRE, **ecrire)
    directeurs.to_csv(FICHIER_DIRECTEURS, **ecrire)
    reserves.to_csv(FICHIER_RESERVES, **ecrire)
    inflation.to_csv(bb.FICHIER_INFLATION, **ecrire)
    refinancement.to_csv(bb.FICHIER_REFINANCEMENT, **ecrire)

    # Les décisions du Comité, complétées des dates d'effet et des réserves du bulletin.
    communiques = pm.charger_communiques()
    if not communiques.empty:
        decisions = pm.construire_decisions(communiques, directeurs, reserves)
        decisions.to_csv(pm.FICHIER_BI, index=False, encoding="utf-8", date_format="%Y-%m-%d")
        ecarts = decisions[decisions["Écart de date d'effet (jours)"].abs() > 0]
        for _, e in ecarts.iterrows():
            reunion, effet = e["Date de réunion"], e["Date d'effet"]
            annonce = e["Date d'effet annoncée"]
            texte = f", communiqué {annonce:%d/%m/%Y}" if pd.notna(annonce) else ""
            log(f"  date d'effet : réunion du {reunion:%d/%m/%Y}{texte}, "
                f"bulletin {effet:%d/%m/%Y}")

    mensuel = inflation[(inflation.get("Période") == "Mois") & (inflation.get("Pays") == "UEMOA")] \
        if not inflation.empty else inflation
    if mensuel.empty:
        log("::warning::[bulletin BCEAO] aucune inflation lue")
        return
    derniere = mensuel.sort_values("Date").iloc[-1]
    log(f"OK bulletin BCEAO : {len(registre)} bulletins lus ; inflation de l'Union "
        f"{derniere['Inflation']:.1%} en {derniere['Date']:%m/%Y} ; "
        f"{len(refinancement)} adjudications de refinancement, "
        f"{len(directeurs)} modifications de taux directeurs")
    # Le bulletin paraît environ six semaines après le mois qu'il couvre.
    alerte_fraicheur("Bulletin mensuel des statistiques (BCEAO)",
                     registre["Bulletin"].max() + pd.offsets.MonthEnd(0), 100)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sortie_erreur("scrape_bulletin_statistiques", exc)
