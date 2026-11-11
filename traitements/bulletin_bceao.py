# -*- coding: utf-8 -*-
"""Bulletin mensuel des statistiques de la BCEAO : lecture des tableaux utiles au dépôt.

Le bulletin (PDF publié chaque mois sur https://www.bceao.int/fr/publications/bulletins)
reprend, dans sa partie « II. Environnement interne » :

  * 2.2.1.1 **Taux directeurs** : chaque modification du taux de prêt marginal et du taux
    minimum de soumission aux injections de liquidité, avec sa **date d'effet** officielle ;
  * 2.2.1.2 **Taux de refinancement** : taux moyen pondéré des adjudications hebdomadaires
    et mensuelles de la BCEAO, semaine par semaine ;
  * 2.2.6.1 **Réserves obligatoires** : coefficients applicables aux banques, par pays, depuis
    1993 ;
  * 2.3.2.1 **Inflation** : glissement annuel des prix par pays et pour l'Union, sur les
    derniers mois, et moyennes annuelles.

Ce module lit le texte des pages (``pdfplumber``) sans réseau : le scraper
(``scripts/scrape_bulletin_statistiques.py``) télécharge les bulletins, ce module les lit,
et les tableaux qu'il rend s'accumulent d'un bulletin à l'autre. La mise en page a varié
depuis 2018 (en-têtes, abréviations des mois, colonnes) : chaque lecteur accepte les variantes
rencontrées et ignore une ligne qu'il ne sait pas lire plutôt que de la deviner.

Taux en décimal, comme dans le reste du dépôt.
"""
from __future__ import annotations

import io
import re
import unicodedata

import numpy as np
import pandas as pd

from .chargement import DOSSIER_BI, _cache, _dates

FICHIER_INFLATION = DOSSIER_BI / "inflation_uemoa.csv"
FICHIER_REFINANCEMENT = DOSSIER_BI / "refinancement_bceao.csv"

PAYS = {"benin": "Bénin", "burkina": "Burkina Faso", "cote d'ivoire": "Côte d'Ivoire",
        "guinee-bissau": "Guinée-Bissau", "mali": "Mali", "niger": "Niger",
        "senegal": "Sénégal", "togo": "Togo", "uemoa": "UEMOA", "umoa": "UEMOA"}
ORDRE_PAYS = ["Bénin", "Burkina Faso", "Côte d'Ivoire", "Guinée-Bissau", "Mali", "Niger",
              "Sénégal", "Togo"]

MOIS = {"janvier": 1, "janv": 1, "jan": 1, "fevrier": 2, "fevr": 2, "fev": 2, "mars": 3,
        "mar": 3, "avril": 4, "avr": 4, "mai": 5, "juin": 6, "juillet": 7, "juil": 7,
        "aout": 8, "septembre": 9, "sept": 9, "sep": 9, "octobre": 10, "oct": 10,
        "novembre": 11, "nov": 11, "decembre": 12, "dec": 12}


def simplifier(texte: str) -> str:
    texte = unicodedata.normalize("NFKD", str(texte))
    texte = "".join(c for c in texte if not unicodedata.combining(c)).lower()
    texte = texte.replace("’", "'").replace("\xa0", " ").replace(" ", " ")
    return re.sub(r"[ \t]+", " ", texte)


def mois(nom: str) -> int | None:
    """Numéro d'un mois écrit en toutes lettres ou abrégé (« sept. », « Fevr », « Juil »)."""
    nom = simplifier(nom).strip(" .-")
    if nom in MOIS:
        return MOIS[nom]
    for cle in sorted(MOIS, key=len, reverse=True):
        if nom.startswith(cle) or (len(nom) >= 3 and cle.startswith(nom)):
            return MOIS[cle]
    return None


# Virgule décimale ; quelques bulletins (novembre 2021) écrivent un point décimal.
_NOMBRE = re.compile(r"(?<![\d,.])-?\d{1,3}(?: \d{3})*(?:[,.]\d+)?(?![\d,.])")


def nombres(texte: str) -> list[float]:
    """Nombres écrits à la française (« 6 863,05 », « -0,25 ») dans l'ordre du texte."""
    return [float(n.replace(" ", "").replace(",", ".")) for n in _NOMBRE.findall(texte)]



def pages(contenu: bytes) -> list[str]:
    """Texte de chaque page du PDF."""
    import pdfplumber
    with pdfplumber.open(io.BytesIO(contenu)) as pdf:
        return [page.extract_text() or "" for page in pdf.pages]


def _pages(textes: list[str], *motifs: str) -> list[str]:
    """Pages qui portent tous les `motifs` : le tableau, mais aussi la page de commentaire
    qui le cite. Chaque lecteur essaie les candidates dans l'ordre et garde la première
    qui donne un tableau."""
    return [texte for texte in textes
            if all(re.search(m, simplifier(texte)) for m in motifs)]


def _page(textes: list[str], *motifs: str) -> str | None:
    candidates = _pages(textes, *motifs)
    return candidates[0] if candidates else None


def _premier(lecteur, candidates: list[str], colonnes: list[str]) -> pd.DataFrame:
    for page in candidates:
        cadre = lecteur(page)
        if not cadre.empty:
            return cadre
    return pd.DataFrame(columns=colonnes)


# --------------------------------------------------------------------------
# 2.2.1.1 Taux directeurs
# --------------------------------------------------------------------------
_LIGNE_DIRECTEURS = re.compile(
    r"^(?:(\d{4})\s+)?(\d{1,2})[\s-]+([a-z]+)\.?\s+(-?\d+,\d+)\s+(-?\d+,\d+)\s+"
    r"(-?\d+,\d+)\s+(-?\d+,\d+)\s*$")


def taux_directeurs(textes: list[str]) -> pd.DataFrame:
    """Modifications des taux directeurs listées par le bulletin.

    Colonnes : Année (telle qu'imprimée, parfois absente ou décalée d'une ligne), Jour,
    Mois, Guichet de prêt marginal, Variation du guichet, Taux directeur, Variation du taux
    directeur. L'année est rattachée plus tard, par rapprochement avec les réunions du
    Comité (``rapprocher_modifications``) : sur certains bulletins elle est imprimée sur la
    mauvaise ligne.
    """
    colonnes = ["Année imprimée", "Jour", "Mois", "Guichet de prêt marginal",
                "Variation du guichet", "Taux directeur", "Variation du taux directeur"]
    return _premier(lambda page: _lire_directeurs(page, colonnes),
                    _pages(textes, r"taux directeurs de la banque centrale", r"modification",
                           r"marginal"), colonnes)


def _lire_directeurs(page: str, colonnes: list[str]) -> pd.DataFrame:
    t = simplifier(page)
    debut = t.find("taux directeurs de la banque centrale")
    lignes = []
    for ligne in t[debut:].splitlines()[1:]:
        # Fin du tableau : sa source, ou le titre du tableau suivant (taux du marché
        # monétaire, refinancement).
        if ligne.strip().startswith("source") or re.match(r"\s*2\.2\.1\.\s*[12]?\.?\s*-?\s*"
                                                          r"(?:taux du marche|taux et montants)",
                                                          ligne):
            break
        trouve = _LIGNE_DIRECTEURS.match(ligne.strip())
        if not trouve:
            continue
        annee, jour, nom_mois, guichet, var_g, directeur, var_d = trouve.groups()
        numero = mois(nom_mois)
        if numero is None:
            continue
        valeurs = [float(v.replace(",", ".")) / 100 for v in (guichet, var_g, directeur, var_d)]
        lignes.append([int(annee) if annee else np.nan, int(jour), numero, *valeurs])
    return pd.DataFrame(lignes, columns=colonnes)


def rapprocher_modifications(modifications: pd.DataFrame,
                             decisions: pd.DataFrame) -> pd.DataFrame:
    """Date d'effet de chaque modification du bulletin, rattachée à la réunion qui l'a
    décidée.

    Une modification est rattachée à la première réunion qui suit la précédente
    modification et dont les nouveaux taux sont ceux de la ligne (taux directeur et
    guichet). La date d'effet est le jour et le mois imprimés, dans l'année qui suit
    immédiatement la réunion (au plus 90 jours après) : l'année imprimée n'est pas
    utilisée, elle est parfois sur la mauvaise ligne.
    """
    colonnes = ["Date de réunion", "Date d'effet (bulletin)", "Taux directeur",
                "Guichet de prêt marginal"]
    if modifications.empty or decisions.empty:
        return pd.DataFrame(columns=colonnes)
    sortie = []
    for _, m in modifications.drop_duplicates(["Jour", "Mois", "Taux directeur",
                                               "Guichet de prêt marginal"]).iterrows():
        meme = decisions[
            np.isclose(decisions["Taux directeur"], m["Taux directeur"], atol=1e-6)
            & np.isclose(decisions["Guichet de prêt marginal"], m["Guichet de prêt marginal"],
                         atol=1e-6)]
        changement = meme[(meme["Variation (pb)"].abs() > 0.5)
                          | (meme["Variation du guichet (pb)"].abs() > 0.5)]
        for _, reunion in changement.iterrows():
            date = reunion["Date de réunion"]
            for annee in (date.year, date.year + 1):
                try:
                    effet = pd.Timestamp(annee, int(m["Mois"]), int(m["Jour"]))
                except ValueError:
                    continue
                if pd.Timedelta(0) <= effet - date <= pd.Timedelta(days=90):
                    sortie.append({"Date de réunion": date, "Date d'effet (bulletin)": effet,
                                   "Taux directeur": m["Taux directeur"],
                                   "Guichet de prêt marginal": m["Guichet de prêt marginal"]})
                    break
    return (pd.DataFrame(sortie, columns=colonnes).drop_duplicates("Date de réunion")
            .sort_values("Date de réunion").reset_index(drop=True))


# --------------------------------------------------------------------------
# 2.2.1.2 Taux de refinancement
# --------------------------------------------------------------------------
_SEMAINE = re.compile(r"^(\d{1,2})(?:er)?\s+([a-z]+)\.?\s+(\d{4})\s+(.*)$")


def refinancement(textes: list[str]) -> pd.DataFrame:
    """Taux moyen pondéré des adjudications de la BCEAO, date par date.

    Seules les lignes datées au jour sont lues : le premier taux est celui de l'adjudication
    hebdomadaire, le second (quand il existe) celui de l'adjudication mensuelle du jour. Les
    montants (au-delà de 100) sont ceux du refinancement accordé aux banques. Les bulletins
    antérieurs à 2019 présentent un autre tableau (taux marginaux et taux moyen mensuel),
    non repris ici.
    """
    colonnes = ["Date", "Adjudication hebdomadaire", "Adjudication mensuelle",
                "Refinancement aux banques (Mds FCFA)"]
    # L'en-tête est imprimé à la verticale sur les bulletins récents : on reconnaît la page
    # à son titre autant qu'à l'en-tête.
    candidates = (_pages(textes, r"taux moyen pondere", r"adjudication hebdomadaire")
                  + _pages(textes, r"taux moyen pondere",
                           r"refinancement sur le marche monetaire")
                  + _pages(textes, r"taux moyen pondere", r"taux du marche monetaire"))
    return _premier(lambda page: _lire_refinancement(page, colonnes), candidates, colonnes)


def _lire_refinancement(page: str, colonnes: list[str]) -> pd.DataFrame:
    t = simplifier(page)
    lignes = []
    for ligne in t[t.find("taux moyen pondere"):].splitlines():
        if ligne.strip().startswith("source"):
            break
        trouve = _SEMAINE.match(ligne.strip())
        if not trouve:
            continue
        jour, nom_mois, annee, reste = trouve.groups()
        numero = mois(nom_mois)
        if numero is None:
            continue
        valeurs = nombres(reste)
        taux = [v for v in valeurs if 0 < v < 20]
        montants = [v for v in valeurs if v >= 100]
        if not taux:
            continue
        try:
            date = pd.Timestamp(int(annee), numero, int(jour))
        except ValueError:
            continue
        lignes.append([date, taux[0] / 100, taux[1] / 100 if len(taux) > 1 else np.nan,
                       montants[0] if montants else np.nan])
    return pd.DataFrame(lignes, columns=colonnes)


# --------------------------------------------------------------------------
# 2.2.6.1 Réserves obligatoires
# --------------------------------------------------------------------------
_DATE_LONGUE = re.compile(r"(\d{1,2})(?:er)?\s+([a-z]+)(?:\s+(\d{4}))?")


def reserves_obligatoires(textes: list[str]) -> pd.DataFrame:
    """Coefficients de réserves obligatoires applicables aux banques, par période et par
    pays. La date de début de chaque période est celle de la colonne de gauche ; une année
    omise (« Du 16 août au 15 novembre 1998 ») est celle de la fin de période."""
    colonnes = ["Début", *ORDRE_PAYS]
    return _premier(lambda page: _lire_reserves(page, colonnes),
                    _pages(textes, r"coefficients de reserves obligatoires applicables aux "
                                   r"banques"), colonnes)


def _lire_reserves(page: str, colonnes: list[str]) -> pd.DataFrame:
    t = simplifier(page)
    debut = t.find("coefficients de reserves obligatoires applicables aux banques")
    fin = t.find("etablissements financiers", debut)
    lignes = []
    for ligne in t[debut:fin if fin > 0 else None].splitlines():
        ligne = ligne.strip()
        if not (ligne.startswith("du ") or ligne.startswith("depuis")):
            continue
        trouvees = [d for d in _DATE_LONGUE.finditer(ligne) if mois(d.group(2))]
        if not trouvees:
            continue
        j, m, a = trouvees[0].groups()
        annee = a or next((d.group(3) for d in trouvees[1:] if d.group(3)), None)
        if not annee:
            continue
        # Après la dernière date : huit cases, un nombre ou « - » (case vide).
        cases = re.findall(r"(?<!\S)(-|\d+,\d+)(?!\S)", ligne[trouvees[-1].end():])
        valeurs = [np.nan if c == "-" else float(c.replace(",", ".")) / 100 for c in cases]
        if len(valeurs) != 8:
            continue
        try:
            date = pd.Timestamp(int(annee), mois(m), int(j))
        except ValueError:
            continue
        lignes.append([date, *valeurs])
    return pd.DataFrame(lignes, columns=colonnes).sort_values("Début").reset_index(drop=True)


# --------------------------------------------------------------------------
# 2.3.2.1 Inflation
# --------------------------------------------------------------------------
_ENTETE = re.compile(r"(?<![a-z])(\d{4})(?!\d)|([a-z]{3,9})\.?[\s.-]*(\d{2})(?!\d)")


def _entete_inflation(ligne: str) -> list[tuple[str, pd.Timestamp]] | None:
    """Colonnes d'un en-tête du tableau d'inflation : (« Année », 2025) ou (« Mois »,
    sept. 2026). None si la ligne n'est pas un en-tête."""
    colonnes = []
    ligne = ligne.replace("*", "")
    reste = ligne
    for trouve in _ENTETE.finditer(ligne):
        annee, nom, aa = trouve.groups()
        if annee:
            colonnes.append(("Année", pd.Timestamp(int(annee), 12, 31)))
        else:
            numero = mois(nom)
            if numero is None:
                return None
            colonnes.append(("Mois", pd.Timestamp(2000 + int(aa), numero, 1)))
        reste = reste.replace(trouve.group(0), "", 1)
    if len(colonnes) < 3 or re.search(r"[a-z]{3,}|\d", reste.replace("(%)", "")):
        return None
    return colonnes


def inflation(textes: list[str]) -> pd.DataFrame:
    """Glissement annuel des prix (mois) et moyennes annuelles (années), par pays.

    Colonnes : Pays, Période (« Mois » ou « Année »), Date (premier jour du mois, ou 31
    décembre de l'année), Inflation (décimal).
    """
    colonnes = ["Pays", "Période", "Date", "Inflation"]
    return _premier(lambda page: _lire_inflation(page, colonnes),
                    _pages(textes, r"evolution de l'inflation dans les pays membres"),
                    colonnes)


def _lire_inflation(page: str, colonnes: list[str]) -> pd.DataFrame:
    t = simplifier(page)
    debut = t.find("evolution de l'inflation dans les pays membres")
    fin = t.find("contributions", debut)
    entete, lignes = None, []
    for ligne in t[debut:fin if fin > 0 else None].splitlines()[1:]:
        ligne = ligne.strip()
        if entete is None:
            entete = _entete_inflation(ligne)
            continue
        cle = next((c for c in PAYS if ligne.startswith(c)), None)
        if cle is None:
            continue
        valeurs = nombres(ligne[len(cle):])
        if len(valeurs) != len(entete):
            continue
        for (periode, date), valeur in zip(entete, valeurs):
            lignes.append([PAYS[cle], periode, date, valeur / 100])
    return pd.DataFrame(lignes, columns=colonnes)


def mois_du_bulletin(titre: str) -> pd.Timestamp:
    """« Bulletin mensuel des statistiques - Septembre 2026 » -> 2026-09-01."""
    # Le mois suit « statistiques - » ; la ligne de la liste porte aussi la date de
    # publication, qu'il ne faut pas prendre pour le mois couvert.
    trouve = (re.search(r"statistiques\s*-\s*([a-z]+)\s+(\d{4})", simplifier(titre))
              or re.search(r"([a-z]+)\s+(\d{4})\s*$", simplifier(titre).strip()))
    if not trouve or mois(trouve.group(1)) is None:
        return pd.NaT
    return pd.Timestamp(int(trouve.group(2)), mois(trouve.group(1)), 1)


# --------------------------------------------------------------------------
# Accumulation d'un bulletin à l'autre
# --------------------------------------------------------------------------
def cumuler(ancien: pd.DataFrame, nouveau: pd.DataFrame, cles: list[str]) -> pd.DataFrame:
    """Ajoute les lignes d'un bulletin à l'historique. Pour une même clé, la valeur du
    bulletin le plus récent l'emporte : les chiffres provisoires sont révisés d'un mois à
    l'autre (l'inflation notamment)."""
    if ancien is None or ancien.empty:
        return nouveau.reset_index(drop=True)
    if nouveau.empty:
        return ancien.reset_index(drop=True)
    tout = pd.concat([ancien, nouveau], ignore_index=True)
    tout = tout.sort_values("Bulletin", kind="stable")
    return tout.drop_duplicates(cles, keep="last").sort_values(cles).reset_index(drop=True)


# --------------------------------------------------------------------------
# Lecture des données préparées
# --------------------------------------------------------------------------
def _signature(chemin) -> str:
    if not chemin.exists():
        return ""
    etat = chemin.stat()
    return f"{etat.st_size}-{etat.st_mtime_ns}"


@_cache
def _lire(nom: str, signature: str) -> pd.DataFrame:
    """Lecture mise en cache selon la signature du fichier : un fichier actualisé est relu,
    même si l'application n'a pas redémarré."""
    chemin = DOSSIER_BI / nom
    if not signature or not chemin.exists():
        return pd.DataFrame()
    return _dates(pd.read_csv(chemin, encoding="utf-8"), ["Date", "Bulletin"])


def inflation_uemoa() -> pd.DataFrame:
    """Inflation par pays (``data/_bi/inflation_uemoa.csv``), glissement annuel mensuel et
    moyennes annuelles."""
    return _lire(FICHIER_INFLATION.name, _signature(FICHIER_INFLATION)).copy()


def taux_refinancement() -> pd.DataFrame:
    """Taux moyen pondéré des adjudications de la BCEAO (``data/_bi/refinancement_bceao.csv``)."""
    return _lire(FICHIER_REFINANCEMENT.name, _signature(FICHIER_REFINANCEMENT)).copy()
