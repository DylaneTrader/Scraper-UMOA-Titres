"""
conformite.py : respect du robots.txt des sites consultés
=========================================================

Toutes les requêtes des scrapers passent par ``SessionPolie`` (créée par
``utils.session_http``) :

1. avant la première requête vers un domaine, son ``robots.txt`` est lu
   et interprété selon le standard RFC 9309 (groupes User-agent, Allow /
   Disallow avec jokers ``*`` et ``$``, règle la plus longue prioritaire,
   Crawl-delay) ; il est relu à chaque exécution du scraping ;
2. une URL interdite par le robots.txt n'est pas demandée : l'appel lève
   ``InterditParRobots`` et l'URL est journalisée ;
3. deux requêtes vers un même domaine sont espacées d'au moins
   max(Crawl-delay du site, délai minimal du dépôt) ;
4. en fin d'exécution, ``data/sources_conformite.json`` reçoit, par
   domaine : robots.txt lu ou non, Crawl-delay, délai appliqué, chemins
   consultés (généralisés), nombre de requêtes, URL refusées, date.

Repris tel quel de DylaneTrader/Scraper-BRVM (scraper/conformite.py).

Le robots.txt est une convention technique d'accès pour les robots, pas une
licence d'utilisation des contenus : les conditions d'utilisation des sites
restent applicables.
"""

from __future__ import annotations

import atexit
import json
import logging
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

import requests

log = logging.getLogger("umoa.conformite")

JOURNAL = Path(__file__).resolve().parents[1] / "data" / "sources_conformite.json"
DELAI_MINIMAL = 0.5          # secondes entre deux requêtes vers un même domaine, a minima
AGENT_ROBOTS = "*"           # règles génériques (les scrapers ne revendiquent pas de nom de robot)

_verrou = threading.Lock()
_domaines: dict[str, dict] = {}
_journal_enregistre = False


class InterditParRobots(requests.exceptions.RequestException):
    """URL interdite par le robots.txt du site : non demandée."""


class Robots:
    """Règles d'un robots.txt pour un agent (RFC 9309)."""

    def __init__(self, texte: str = "", agent: str = AGENT_ROBOTS, tout_interdit: bool = False):
        self.tout_interdit = tout_interdit
        self.regles: list[tuple[bool, str]] = []   # (autorise, motif)
        self.derniere_regle: str | None = None
        self.crawl_delay: float | None = None
        groupes, courant, dans_regles = [], None, False
        for brute in texte.splitlines():
            ligne = brute.split("#", 1)[0].strip()
            if ":" not in ligne:
                continue
            cle, valeur = (x.strip() for x in ligne.split(":", 1))
            cle = cle.lower()
            if cle == "user-agent":
                if courant is None or dans_regles:
                    courant = {"agents": [], "regles": [], "delai": None}
                    groupes.append(courant)
                    dans_regles = False
                courant["agents"].append(valeur.lower())
            elif courant is not None and cle in ("allow", "disallow"):
                dans_regles = True
                if valeur:
                    courant["regles"].append((cle == "allow", valeur))
            elif courant is not None and cle == "crawl-delay":
                dans_regles = True
                try:
                    courant["delai"] = float(valeur)
                except ValueError:
                    pass
        agent = agent.lower()
        choisis = [g for g in groupes if agent != "*" and any(a != "*" and a in agent for a in g["agents"])]             or [g for g in groupes if "*" in g["agents"]]
        for g in choisis:
            self.regles += g["regles"]
            if g["delai"] is not None:
                self.crawl_delay = g["delai"]

    @staticmethod
    def _regex(motif: str) -> re.Pattern:
        fin = motif.endswith("$")
        corps = re.escape(motif[:-1] if fin else motif).replace(r"\*", ".*")
        return re.compile("^" + corps + ("$" if fin else ""))

    def autorise(self, url: str) -> bool:
        if self.tout_interdit:
            self.derniere_regle = "accès au robots.txt refusé ou robots.txt injoignable : tout est interdit"
            return False
        parts = urlsplit(url)
        chemin = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        meilleur = None                               # (longueur, autorise)
        for autorise, motif in self.regles:
            if self._regex(motif).match(chemin):
                cle = (len(motif), autorise)          # à longueur égale, Allow l'emporte
                if meilleur is None or cle[:2] > meilleur[:2]:
                    meilleur = (*cle, motif)
        if meilleur is None:
            self.derniere_regle = None
            return True
        self.derniere_regle = f"{'Allow' if meilleur[1] else 'Disallow'}: {meilleur[2]}"
        return meilleur[1]


def _generaliser(chemin: str) -> str:
    """/marches/societe/SNTS.sn -> /marches/societe/…  ; /marches/a_64526 -> /marches/a_…"""
    parties = [p for p in chemin.split("/") if p]
    sortie = []
    for i, p in enumerate(parties):
        if re.search(r"\d", p) or (i >= 2 and "." in p) or len(sortie) >= 3:
            sortie.append(re.sub(r"^([A-Za-z_]+?_)?.*$", lambda m: (m.group(1) or "") + "…", p))
            break
        sortie.append(p)
    return "/" + "/".join(sortie)


def _domaine(url: str, session: requests.Session) -> dict:
    parts = urlsplit(url)
    hote = parts.netloc.lower()
    with _verrou:
        d = _domaines.get(hote)
        if d is not None:
            return d
        d = {"domaine": hote, "robots_url": f"{parts.scheme}://{hote}/robots.txt", "robots_lu": False,
             "crawl_delay": None, "parser": None, "dernier": 0.0, "requetes": 0, "chemins": set(), "refusees": []}
        _domaines[hote] = d
    rp, erreur = None, None
    for tentative, pause in enumerate((0, 5, 15)):
        time.sleep(pause)
        try:
            r = requests.get(d["robots_url"], headers={"User-Agent": session.headers.get("User-Agent", "")},
                             timeout=20, verify=session.verify)
        except Exception as exc:  # noqa: BLE001
            erreur = exc
            continue
        d["robots_statut"] = r.status_code
        if r.status_code == 200:
            rp = Robots(r.content.decode("utf-8-sig", errors="replace"))
            d["robots_lu"] = True
        elif r.status_code >= 500:
            erreur = f"HTTP {r.status_code}"
            continue
        elif r.status_code in (401, 403):
            rp = Robots(tout_interdit=True)        # accès refusé au robots.txt : tout est interdit
            d["robots_lu"] = True
        else:
            rp = Robots()                          # 4xx (absent) : aucune restriction déclarée
        break
    if rp is None:
        # RFC 9309 § 2.3.1.4 : robots.txt injoignable -> tout est interdit pour cette exécution.
        log.error("robots.txt de %s injoignable (%s) : aucune page de ce site ne sera demandée", hote, erreur)
        rp = Robots(tout_interdit=True)
        d["injoignable"] = str(erreur)
    d["crawl_delay"] = rp.crawl_delay
    d["parser"] = rp
    return d


def delai(domaine: dict) -> float:
    return max(float(domaine["crawl_delay"] or 0), DELAI_MINIMAL)


class SessionPolie(requests.Session):
    """Session qui respecte le robots.txt et le Crawl-delay de chaque domaine."""

    def request(self, method, url, *args, **kwargs):  # noqa: D401
        d = _domaine(url, self)
        if not d["parser"].autorise(url):
            with _verrou:
                if len(d["refusees"]) < 50:
                    d["refusees"].append(url)
            regle = d["parser"].derniere_regle
            d["regle_refus"] = regle
            _enregistrer_a_la_fin()
            log.warning("robots.txt de %s (HTTP %s) interdit %s [%s] : requête non envoyée",
                        d["domaine"], d.get("robots_statut"), url, regle)
            raise InterditParRobots(f"interdit par {d['robots_url']} : {url}")
        with _verrou:
            attente = d["dernier"] + delai(d) - time.monotonic()
        if attente > 0:
            time.sleep(attente)
        try:
            return super().request(method, url, *args, **kwargs)
        finally:
            with _verrou:
                d["dernier"] = time.monotonic()
                d["requetes"] += 1
                d["chemins"].add(_generaliser(urlsplit(url).path))
                _enregistrer_a_la_fin()


def _enregistrer_a_la_fin() -> None:
    global _journal_enregistre
    if not _journal_enregistre:
        _journal_enregistre = True
        atexit.register(enregistrer_controle)


def enregistrer_controle() -> None:
    """Fusionne le contrôle de cette exécution dans data/sources_conformite.json."""
    try:
        existant = json.loads(JOURNAL.read_text(encoding="utf-8")) if JOURNAL.exists() else {}
    except (OSError, json.JSONDecodeError):
        existant = {}
    maintenant = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for hote, d in _domaines.items():
        precedent = existant.get(hote, {})
        existant[hote] = {
            "domaine": hote,
            "robots_url": d["robots_url"],
            "robots_lu": d["robots_lu"],
            "robots_injoignable": d.get("injoignable"),
            "robots_statut_http": d.get("robots_statut"),
            "regle_de_refus": d.get("regle_refus"),
            "crawl_delay": d["crawl_delay"],
            "delai_applique": delai(d),
            "chemins": sorted(set(precedent.get("chemins", [])) | d["chemins"]),
            "requetes_derniere_execution": d["requetes"],
            "urls_refusees": d["refusees"],
            "controle_le": maintenant,
        }
    JOURNAL.parent.mkdir(parents=True, exist_ok=True)
    JOURNAL.write_text(json.dumps(existant, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
