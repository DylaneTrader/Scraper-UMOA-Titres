# -*- coding: utf-8 -*-
"""Fonctions et constantes partagées par tous les scrapers."""
import datetime as dt
import re
import sys
import unicodedata
from pathlib import Path

import requests
from conformite import InterditParRobots, SessionPolie
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# Racine du repo (dossier parent de scripts/)
ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
    ),
    "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8",
}

PAYS_UEMOA = [
    "Bénin", "Burkina Faso", "Côte d'Ivoire", "Guinée-Bissau",
    "Mali", "Niger", "Sénégal", "Togo",
]


def session_http() -> requests.Session:
    """Session « polie » avec retries automatiques : robots.txt lu avant la première requête vers
    chaque domaine, URL interdites refusées, Crawl-delay respecté, journal dans
    data/sources_conformite.json (voir conformite.py)."""
    s = SessionPolie()
    retry = Retry(
        total=4, backoff_factor=2,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET", "HEAD"],
    )
    s.mount("https://", HTTPAdapter(max_retries=retry))
    s.mount("http://", HTTPAdapter(max_retries=retry))
    s.headers.update(HEADERS)
    return s


def sans_accents(texte: str) -> str:
    """'Sénégal' -> 'senegal' (comparaison insensible aux accents/casse)."""
    nfkd = unicodedata.normalize("NFKD", str(texte))
    return "".join(c for c in nfkd if not unicodedata.combining(c)).lower().strip()


def detecter_pays(texte: str) -> str:
    """Retrouve un pays UEMOA mentionné dans un texte libre (titre, nom de feuille...)."""
    t = sans_accents(texte)
    correspondances = {
        "benin": "Bénin",
        "burkina": "Burkina Faso",
        "ivoire": "Côte d'Ivoire",
        "bissau": "Guinée-Bissau",
        "guinee": "Guinée-Bissau",
        "mali": "Mali",
        "niger": "Niger",
        "senegal": "Sénégal",
        "togo": "Togo",
    }
    for cle, pays in correspondances.items():
        if cle in t:
            return pays
    return ""


def maturite_en_annees(maturite: str) -> float:
    """'3 mois' -> 0.25 ; '1 an' -> 1.0 ; '10 ans' -> 10.0. NaN si illisible."""
    t = sans_accents(maturite)
    m = re.search(r"([\d,.]+)", t)
    if not m:
        return float("nan")
    valeur = float(m.group(1).replace(",", "."))
    if "mois" in t:
        return valeur / 12.0
    if "sem" in t:
        return valeur / 52.0
    if "jour" in t:
        return valeur / 365.0
    return valeur


def log(message: str) -> None:
    """print tolérant aux consoles Windows non-UTF8."""
    try:
        print(message, flush=True)
    except UnicodeEncodeError:
        print(message.encode("ascii", "replace").decode("ascii"), flush=True)


#: Entrée du journal de conformité écrite par scripts/importer_releve.py.
CLE_RELEVE_NAVIGATEUR = "umoatitres.org (relevé navigateur)"
#: Entrée du journal écrite par scripts/importer_capture.py (capture d'une page, sans requête).
CLE_CAPTURE_PAGE = "umoatitres.org (capture de page)"
#: Fichiers publiés par le site, téléchargés à la main (scripts/importer_fichiers_site.py).
CLE_FICHIERS_SITE = "umoatitres.org (fichiers téléchargés)"
#: Au-delà, un relevé navigateur est jugé trop ancien. Rythme prévu : un relevé chaque vendredi
#: soir (courbe hebdomadaire, environ trois adjudications par semaine), avec trois jours de marge.
RELEVE_NAVIGATEUR_VALIDITE_JOURS = 10
#: Flux d'umoatitres.org lus par chaque scraper (partagé avec importer_releve.py).
FLUX_DES_SCRAPERS = {
    "scrape_calendrier_emissions": ("avenir", "planifiee"),
    "scrape_emissions_primaire": ("passe",),
    "scrape_courbes_taux": ("courbes",),
}
_TOUS_LES_FLUX = ("courbes", "passe", "avenir", "planifiee")


def releve_navigateur_recent(aujourdhui: "dt.datetime | None" = None,
                             flux: "tuple[str, ...]" = ()) -> "tuple[str, str] | None":
    """Dernier relevé navigateur d'umoatitres.org s'il a moins de
    ``RELEVE_NAVIGATEUR_VALIDITE_JOURS`` jours (lu dans sources_conformite.json).

    Rend ``(date, statut)`` : statut « relevé » si tous les ``flux`` demandés ont été
    relevés, « interdit » si le robots.txt du site les interdisait lors du relevé ; None si
    le relevé est trop ancien, absent, ou ne couvre pas ces flux. Un relevé de version 1
    (sans liste de flux) couvre les quatre flux.
    """
    import json
    chemin = DATA / "sources_conformite.json"
    try:
        journal = json.loads(chemin.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    aujourdhui = aujourdhui or dt.datetime.now(dt.timezone.utc)
    interdit = None
    # Une capture de page (scripts/importer_capture.py) couvre les flux qu'elle a lus.
    for cle in (CLE_RELEVE_NAVIGATEUR, CLE_CAPTURE_PAGE, CLE_FICHIERS_SITE):
        entree = journal.get(cle) or {} if isinstance(journal, dict) else {}
        try:
            date = dt.datetime.fromisoformat(str(entree["releve_le"]).replace("Z", "+00:00"))
        except (ValueError, KeyError, TypeError):
            continue
        if date.tzinfo is None:
            date = date.replace(tzinfo=dt.timezone.utc)
        if (aujourdhui - date).days >= RELEVE_NAVIGATEUR_VALIDITE_JOURS:
            continue
        defaut = _TOUS_LES_FLUX if cle == CLE_RELEVE_NAVIGATEUR else ()
        releves = set(entree.get("flux_releves") or defaut)
        interdits = set(entree.get("flux_interdits") or ())
        if releves and set(flux) <= releves:
            return f"{date:%d/%m/%Y}", "relevé"
        if interdit is None and set(flux) <= releves | interdits and (releves | interdits):
            interdit = (f"{date:%d/%m/%Y}", "interdit")
    return interdit


def sortie_erreur(nom_script: str, exc: Exception, releve_navigateur: bool = False) -> None:
    """Termine un scraper en échec (code 1).

    ``releve_navigateur`` : pour les sources d'umoatitres.org. Un refus (robots.txt, HTTP 401
    ou 403) n'est alors qu'un avertissement (code 0) si un relevé navigateur de moins de
    ``RELEVE_NAVIGATEUR_VALIDITE_JOURS`` jours a été importé et qu'il couvre les flux du scraper : soit il les a relevés (les
    données en place sont les siennes), soit le robots.txt du site les interdisait (la
    source est figée par choix du site, la fraîcheur le signale dans le contrôle qualité).
    """
    refus = isinstance(exc, InterditParRobots) or (
        isinstance(exc, requests.HTTPError)
        and getattr(exc.response, "status_code", None) in (401, 403))
    if releve_navigateur and refus:
        etat = releve_navigateur_recent(flux=FLUX_DES_SCRAPERS.get(nom_script, _TOUS_LES_FLUX))
        if etat and etat[1] == "relevé":
            log(f"::warning::{nom_script} : umoatitres.org refuse la collecte automatique ({exc}). "
                f"Données du relevé navigateur du {etat[0]} conservées ; prochain relevé à faire "
                f"avant {RELEVE_NAVIGATEUR_VALIDITE_JOURS} jours (docs/releve_navigateur.md).")
            sys.exit(0)
        if etat:
            log(f"::warning::{nom_script} : source interdite par le robots.txt d'umoatitres.org "
                f"(constaté au relevé navigateur du {etat[0]}). Données figées à leur dernière "
                f"collecte ; accès officiel à demander au site (docs/releve_navigateur.md).")
            sys.exit(0)
    log(f"[ERREUR] {nom_script}: {exc!r}")
    sys.exit(1)


def _en_date(valeur) -> "dt.date | None":
    """Normalise str / date / datetime / pandas.Timestamp en datetime.date."""
    if valeur is None:
        return None
    # NaT / NaN : seule valeur différente d'elle-même.
    try:
        if valeur != valeur:
            return None
    except (TypeError, ValueError):
        pass
    # datetime.datetime et pandas.Timestamp (sous-classe de datetime) -> .date().
    # Ce test précède datetime.date car datetime hérite de date.
    if isinstance(valeur, dt.datetime):
        return valeur.date()
    if isinstance(valeur, dt.date):
        return valeur
    # Objet exposant .date() sans hériter de datetime (selon versions de pandas).
    methode = getattr(valeur, "date", None)
    if callable(methode):
        try:
            resultat = methode()
            if isinstance(resultat, dt.date):
                return resultat
        except Exception:
            pass
    texte = str(valeur).strip()[:10]
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return dt.datetime.strptime(texte, fmt).date()
        except ValueError:
            continue
    return None


def alerte_fraicheur(source: str, date_donnee, seuil_jours: int,
                     aujourdhui: "dt.date | None" = None) -> bool:
    """Compare la date de la donnée la plus récente à aujourd'hui.

    Émet un avertissement — visible dans GitHub Actions via l'annotation
    ``::warning::`` — lorsque l'écart dépasse ``seuil_jours``, signe que la
    *source amont* n'a probablement pas été rafraîchie. Ne fait jamais échouer
    le run (c'est une alerte, pas une erreur). Retourne True si la donnée est
    fraîche, False sinon.
    """
    date_donnee = _en_date(date_donnee)
    if date_donnee is None:
        log(f"::warning::[fraîcheur] {source} : aucune date exploitable "
            f"pour évaluer la fraîcheur des données.")
        return False
    aujourdhui = aujourdhui or dt.date.today()
    age = (aujourdhui - date_donnee).days
    if age > seuil_jours:
        log(f"::warning::[fraîcheur] {source} : donnée la plus récente au "
            f"{date_donnee:%d/%m/%Y} ({age} j, seuil {seuil_jours} j). "
            f"La source amont n'a vraisemblablement pas encore été actualisée.")
        return False
    log(f"[fraîcheur] {source} : à jour "
        f"({date_donnee:%d/%m/%Y}, {age} j <= {seuil_jours} j).")
    return True
