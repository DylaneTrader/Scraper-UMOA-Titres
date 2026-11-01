# -*- coding: utf-8 -*-
"""Fonctions et constantes partagées par tous les scrapers."""
import datetime as dt
import re
import sys
import unicodedata
from pathlib import Path

import requests
from conformite import SessionPolie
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


def sortie_erreur(nom_script: str, exc: Exception) -> None:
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
