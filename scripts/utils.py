# -*- coding: utf-8 -*-
"""Fonctions et constantes partagées par tous les scrapers."""
import re
import sys
import unicodedata
from pathlib import Path

import requests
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
    """Session requests avec retries automatiques."""
    s = requests.Session()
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
