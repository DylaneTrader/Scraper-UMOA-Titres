# -*- coding: utf-8 -*-
"""Politique monétaire de la BCEAO : lecture des communiqués du Comité de Politique Monétaire.

Le scraper (``scripts/scrape_politique_monetaire.py``) archive le texte brut de chaque
communiqué ; ce module en extrait, sans réseau, ce que le Comité a décidé :

  * le **principal taux directeur** : taux minimum de soumission aux appels d'offres
    d'injection de liquidité, devenu en 2020 un taux fixe auquel la Banque Centrale prête
    ses ressources aux banques ;
  * le **taux du guichet de prêt marginal**, plafond du corridor ;
  * le **coefficient des réserves obligatoires**, quand le communiqué le cite ;
  * la **date d'effet** d'un changement (« à compter du … ») et le sens de la décision.

Le texte des communiqués varie d'une époque à l'autre ; l'extraction cherche chaque taux
dans la phrase qui le nomme et garde le premier pourcentage qui suit. Ce qui n'est pas
trouvé reste vide : une valeur absente se lit, une valeur devinée se lit mal.

Taux en décimal (0,03 pour 3 %), comme dans le reste du dépôt.
"""
from __future__ import annotations

import re
import unicodedata

import numpy as np
import pandas as pd

from .chargement import DOSSIER_BI, _cache, _dates

FICHIER_BI = DOSSIER_BI / "politique_monetaire.csv"

HAUSSE, BAISSE, MAINTIEN = "Hausse", "Baisse", "Maintien"

MOIS = {"janvier": 1, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6,
        "juillet": 7, "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11,
        "decembre": 12}


def _simplifier(texte: str) -> str:
    """Minuscules sans accents, apostrophes et espaces uniformisés."""
    texte = unicodedata.normalize("NFKD", str(texte))
    texte = "".join(c for c in texte if not unicodedata.combining(c)).lower()
    texte = texte.replace("’", "'").replace("‘", "'").replace("`", "'")
    return re.sub(r"\s+", " ", texte.replace("\xa0", " ").replace(" ", " "))


_DATE = re.compile(r"\b(\d{1,2})(?:er)?\s+(" + "|".join(MOIS) + r")\s+(\d{4})\b")
_POURCENT = re.compile(r"(\d{1,2}(?:[,.]\d{1,3})?)\s*(?:%|pour\s*cent)")


def lire_date(texte: str) -> pd.Timestamp:
    """Première date écrite en toutes lettres (« 1er mars 2017 ») d'un texte simplifié."""
    trouve = _DATE.search(_simplifier(texte))
    if not trouve:
        return pd.NaT
    jour, mois, annee = trouve.groups()
    try:
        return pd.Timestamp(int(annee), MOIS[mois], int(jour))
    except ValueError:
        return pd.NaT


_NOMBRE = r"(\d{1,2}(?:[,.]\d{1,3})?)\s*(?:%|pour\s*cent)"
#: « à 3,25 % le principal taux directeur » : le taux écrit avant le nom de l'instrument.
_AVANT = re.compile(r"\ba\s+" + _NOMBRE + r"\s*,?\s*(?:le|les|l')?\s*$")
#: « de 3,25 % à 3,00 % » : l'ancien taux puis le nouveau, seul le second compte.
_DE_A = re.compile(r"^\s*(?:a|en)\s+" + _NOMBRE)


def _valeur(texte: str) -> float:
    valeur = float(texte.replace(",", ".")) / 100
    return valeur if 0 <= valeur < 0.25 else float("nan")


def _phrase(texte: str, debut: int, portee: int) -> str:
    suite = texte[debut:debut + portee]
    # Fin de phrase : un point suivi d'une espace (« … le 16 juin 2025. Le Comité »), pas le
    # point d'un nombre écrit à l'anglaise.
    return re.split(r"\.(?=\s|$)|;", suite, maxsplit=1)[0]


def date_reunion(titre: str = "", texte: str = "", publication=None) -> pd.Timestamp:
    """Date de la réunion : celle que donne le titre (« … du 21 septembre 2020 », la dernière
    date du titre, l'autre étant souvent la date de publication), sinon celle du texte, sinon
    la date de publication."""
    dates = []
    for trouve in _DATE.finditer(_simplifier(titre)):
        jour, mois, annee = trouve.groups()
        try:
            dates.append(pd.Timestamp(int(annee), MOIS[mois], int(jour)))
        except ValueError:
            pass
    if len(dates) >= 2 or (dates and re.search(r"(?:\bdu|tenue|\ble)\s+\d", _simplifier(titre))):
        return dates[-1]
    lue = extraire_decision(texte)["Date de réunion (texte)"] if texte else pd.NaT
    if pd.notna(lue):
        return lue
    return pd.Timestamp(publication) if publication is not None and pd.notna(publication) \
        else (dates[-1] if dates else pd.NaT)


def _taux_apres(texte: str, motifs: list[str], portee: int = 260) -> float:
    """Taux associé au premier des `motifs` trouvé : écrit juste avant le nom (« à 3,25 %
    le … »), sinon premier pourcentage de la même phrase, et le nouveau taux quand la phrase
    donne un passage « de X % à Y % »."""
    for motif in motifs:
        for trouve in re.finditer(motif, texte):
            avant = _AVANT.search(texte[max(0, trouve.start() - 45):trouve.start()])
            if avant:
                valeur = _valeur(avant.group(1))
                if valeur == valeur:
                    return valeur
            suite = _phrase(texte, trouve.end(), portee)
            pourcent = _POURCENT.search(suite)
            if not pourcent:
                continue
            nouveau = _DE_A.search(suite[pourcent.end():])
            valeur = _valeur((nouveau or pourcent).group(1))
            if valeur == valeur:
                return valeur
    return float("nan")


_RESPECTIVEMENT = re.compile(
    r"(taux[^.;]{0,220}?)\s+et\s+(?:du |le |de |au )?(taux[^.;]{0,220}?),?\s*(?:qui\s+)?"
    r"(?:(?:passent|restent|demeurent|sont(?:\s+(?:portes|ramenes|fixes|maintenus))?|"
    r"s'etablissent|ressortent)\s+)?respectivement\s+(?:(?:fixes|maintenus|portes|ramenes)\s+)?(?:de\s+" + _NOMBRE + r"\s+a\s+" + _NOMBRE
    + r"\s+et\s+de\s+" + _NOMBRE + r"\s+a\s+" + _NOMBRE + r"|a\s+" + _NOMBRE
    + r"\s+et\s+(?:a\s+)?" + _NOMBRE + r")")


def _respectivement(texte: str) -> dict:
    """Deux taux énumérés puis chiffrés ensemble : « le taux minimum de soumission … et le
    taux de prêt marginal, qui passent respectivement de 3,25 % à 3,00 % et de 4,25 % à
    4,00 % »."""
    sortie = {}
    for trouve in _RESPECTIVEMENT.finditer(texte):
        g = trouve.groups()
        premier, second = (g[3], g[5]) if g[2] is not None else (g[6], g[7])
        for nom, valeur in ((g[0], premier), (g[1], second)):
            for role, motifs in (("Taux directeur", _MOTIFS_DIRECTEUR),
                                 ("Guichet de prêt marginal", _MOTIFS_GUICHET)):
                if role not in sortie and any(re.search(m, nom) for m in motifs):
                    sortie[role] = _valeur(valeur)
    return sortie


_MOTIFS_DIRECTEUR = [
    r"principal taux directeur",
    # « le principal taux auquel la Banque Centrale prête ses ressources aux banques demeure
    # fixé à 3,00 % » (communiqué du 2 décembre 2026)
    r"principal taux auquel la banque centrale prete ses ressources",
    r"taux (?:d'interet )?minimum de soumission aux (?:operations d')?appels? d'offres",
    r"taux (?:d'interet )?minimum de soumission",
    r"taux (?:d'interet )?(?:fixe )?(?:des|aux) appels? d'offres d'injection",
]
_MOTIFS_GUICHET = [
    r"guichet de pret marginal",
    r"taux (?:d'interet )?(?:du|sur le|applicable au) guichet",
    r"taux (?:d'interet )?(?:du |de )?pret marginal",
    r"taux de (?:la )?pension",
]
_MOTIFS_RESERVES = [r"coefficient (?:de|des) reserves? obligatoires?"]


def _sens(texte: str) -> str:
    """Sens de la décision sur les taux directeurs, d'après les verbes de la phrase qui dit
    ce que le Comité a décidé."""
    decide = re.search(r"(?:a|ont) decide[^.]{0,400}", texte)
    t = decide.group(0) if decide else texte[:900]
    if re.search(r"(?:de |d')(?:relever|rehausser|augmenter)|a decide d'augmenter|relevement",
                 t):
        return HAUSSE
    if re.search(r"(?:de |d')(?:baisser|reduire|diminuer|abaisser)|reduction|baisse de", t):
        return BAISSE
    if re.search(r"maintenir|maintien|inchange", t):
        return MAINTIEN
    return ""


def extraire_decision(texte: str) -> dict:
    """Ce qu'a décidé le Comité, lu dans le texte d'un communiqué."""
    t = _simplifier(texte)
    effet = re.search(r"(?:a compter du|a partir du|avec effet au|prenant effet le|"
                      r"entrent? en vigueur (?:le|a compter du))\s+(.{0,40})", t)
    depuis = re.search(r"en vigueur depuis le\s+(.{0,40})", t)
    reunion = re.search(r"(?:reunion|session)[^.]{0,80}?(?:tenue|du|le)\s+(?:a dakar,?\s+)?"
                        r"(?:le\s+)?(\d{1,2}(?:er)?\s+[a-z]+\s+\d{4})", t)
    if not reunion:
        # « a tenu, le lundi 22 juin 2020, sa deuxième réunion ordinaire »
        reunion = re.search(r"a tenu,?\s+(?:le\s+)?(?:[a-z]+\s+)?"
                            r"(\d{1,2}(?:er)?\s+[a-z]+\s+\d{4})", t)
    enumeres = _respectivement(t)
    return {
        "Date de réunion (texte)": lire_date(reunion.group(1)) if reunion else pd.NaT,
        "Taux directeur": enumeres.get("Taux directeur", _taux_apres(t, _MOTIFS_DIRECTEUR)),
        "Guichet de prêt marginal": enumeres.get("Guichet de prêt marginal",
                                                 _taux_apres(t, _MOTIFS_GUICHET)),
        "Réserves obligatoires": _taux_apres(t, _MOTIFS_RESERVES),
        "Décision": _sens(t),
        "Date d'effet annoncée": lire_date(effet.group(1)) if effet else pd.NaT,
        "En vigueur depuis": lire_date(depuis.group(1)) if depuis else pd.NaT,
    }


DOSSIER_COMMUNIQUES = DOSSIER_BI.parent / "bceao" / "politique_monetaire"
DOSSIER_BULLETIN = DOSSIER_BI.parent / "bceao" / "bulletin_statistiques"

SOURCE_BULLETIN, SOURCE_COMMUNIQUE, SOURCE_CONVENTION = (
    "Bulletin mensuel des statistiques", "Communiqué", "Lendemain de la réunion (convention)")


def charger_communiques() -> pd.DataFrame:
    """Texte archivé des communiqués du Comité."""
    chemin = DOSSIER_COMMUNIQUES / "communiques_cpm.csv"
    if not chemin.exists():
        return pd.DataFrame()
    return _dates(pd.read_csv(chemin, encoding="utf-8-sig"),
                  ["Date de réunion", "Date de publication"])


def charger_bulletin() -> tuple[pd.DataFrame | None, pd.DataFrame | None]:
    """Modifications des taux directeurs et réserves obligatoires lues dans le bulletin
    mensuel des statistiques, quand le scraper du bulletin les a produites."""
    sortie = []
    for nom, dates in (("taux_directeurs_bulletin.csv", []),
                       ("reserves_obligatoires.csv", ["Début"])):
        chemin = DOSSIER_BULLETIN / nom
        sortie.append(_dates(pd.read_csv(chemin, encoding="utf-8"), dates)
                      if chemin.exists() else None)
    return sortie[0], sortie[1]


def construire_decisions(communiques: pd.DataFrame, modifications: pd.DataFrame | None = None,
                         reserves: pd.DataFrame | None = None) -> pd.DataFrame:
    """Une ligne par réunion du Comité, taux et décision extraits.

    `communiques` porte au moins « Date de réunion », « Titre », « Lien » et « Texte ».
    Quand le texte ne dit pas le sens de la décision, il est déduit de la variation du
    taux directeur d'une réunion à l'autre.

    Date d'effet d'un changement, par ordre de préférence : celle du tableau des taux
    directeurs du bulletin mensuel des statistiques (`modifications`, source officielle),
    celle annoncée par le communiqué, sinon le lendemain de la réunion. L'écart entre le
    bulletin et le communiqué est gardé, pour contrôle. Les réserves obligatoires que le
    communiqué ne cite pas sont lues dans le tableau du bulletin (`reserves`).
    """
    colonnes = ["Date de réunion", "Taux directeur", "Guichet de prêt marginal",
                "Réserves obligatoires", "Décision", "Variation (pb)", "Date d'effet",
                "Source de la date d'effet", "Date d'effet annoncée",
                "Écart de date d'effet (jours)", "Variation du guichet (pb)", "Guichet déduit",
                "Titre", "Lien"]
    if communiques is None or communiques.empty:
        return pd.DataFrame(columns=colonnes)
    lignes = []
    for _, c in communiques.iterrows():
        texte = c["Texte"] if isinstance(c["Texte"], str) else ""
        decision = extraire_decision(texte)
        date = date_reunion(str(c.get("Titre", "")), texte, c.get("Date de publication"))
        if pd.isna(date) and pd.notna(c.get("Date de réunion")):
            date = pd.Timestamp(c["Date de réunion"])
        lignes.append({"Date de réunion": date, **decision,
                       "Titre": c.get("Titre", ""), "Lien": c.get("Lien", "")})
    cadre = pd.DataFrame(lignes).dropna(subset=["Date de réunion"])
    # Deux communiqués pour une même réunion (annonce et compte rendu, ou doublon du site) :
    # on garde celui qui donne le plus de taux.
    cadre["_lus"] = cadre[["Taux directeur", "Guichet de prêt marginal"]].notna().sum(axis=1)
    cadre = (cadre.sort_values(["Date de réunion", "_lus"])
             .drop_duplicates("Date de réunion", keep="last"))
    # Une annonce de réunion (« les décisions seront annoncées ») n'est pas une réunion :
    # sans aucun taux, elle est écartée quand un compte rendu existe à moins de 15 jours.
    sans_taux = cadre["_lus"] == 0
    proche = cadre["Date de réunion"].apply(
        lambda d: ((cadre["Date de réunion"] - d).abs() <= pd.Timedelta(days=15)).sum() > 1)
    cadre = cadre[~(sans_taux & proche)].drop(columns="_lus").reset_index(drop=True)
    precedent = cadre["Taux directeur"].ffill().shift(1)
    cadre["Variation (pb)"] = 0.0 + ((cadre["Taux directeur"] - precedent) * 10_000).round(1)
    deduit = np.select([cadre["Variation (pb)"] > 0.5, cadre["Variation (pb)"] < -0.5,
                        cadre["Variation (pb)"].abs() <= 0.5], [HAUSSE, BAISSE, MAINTIEN],
                       default="")
    # La variation mesurée l'emporte sur le verbe : un communiqué qui « maintient » un
    # taux tout en relevant l'autre borne du corridor reste une décision de taux.
    cadre["Décision"] = np.where(deduit != "", deduit, cadre["Décision"])
    # Guichet non cité : le Comité déplace les deux bornes ensemble (« les taux directeurs »),
    # l'écart au taux directeur est donc reconduit. La valeur est signalée comme déduite.
    cadre["Guichet déduit"] = cadre["Guichet de prêt marginal"].isna() \
        & cadre["Taux directeur"].notna()
    ecart = (cadre["Guichet de prêt marginal"] - cadre["Taux directeur"]).ffill()
    cadre["Guichet de prêt marginal"] = cadre["Guichet de prêt marginal"].fillna(
        cadre["Taux directeur"] + ecart)
    cadre["Guichet déduit"] &= cadre["Guichet de prêt marginal"].notna()
    precedent_guichet = cadre["Guichet de prêt marginal"].ffill().shift(1)
    cadre["Variation du guichet (pb)"] = 0.0 + ((cadre["Guichet de prêt marginal"]
                                          - precedent_guichet) * 10_000).round(1)

    # Date d'effet : de toute modification d'une borne du corridor (décembre 2016 n'a
    # relevé que le guichet).
    change = (cadre["Décision"].isin([HAUSSE, BAISSE])
              | (cadre["Variation du guichet (pb)"].abs() > 0.5))
    lendemain = cadre["Date de réunion"] + pd.Timedelta(days=1)
    annonce = cadre["Date d'effet annoncée"].where(
        cadre["Date d'effet annoncée"] >= cadre["Date de réunion"])
    provisoire = annonce.fillna(lendemain).where(change)
    cadre["Source de la date d'effet"] = np.where(
        change, np.where(annonce.notna(), SOURCE_COMMUNIQUE, SOURCE_CONVENTION), "")
    cadre["Date d'effet"] = provisoire
    cadre["Écart de date d'effet (jours)"] = np.nan
    if modifications is not None and not modifications.empty:
        from .bulletin_bceao import rapprocher_modifications
        officielles = rapprocher_modifications(modifications, cadre).set_index(
            "Date de réunion")["Date d'effet (bulletin)"]
        bulletin = cadre["Date de réunion"].map(officielles).where(change)
        trouve = bulletin.notna()
        cadre.loc[trouve, "Écart de date d'effet (jours)"] = (
            bulletin[trouve] - provisoire[trouve]).dt.days
        cadre.loc[trouve, "Date d'effet"] = bulletin[trouve]
        cadre.loc[trouve, "Source de la date d'effet"] = SOURCE_BULLETIN
    if reserves is not None and not reserves.empty:
        # Coefficient de l'Union : commun aux huit pays depuis décembre 2010.
        pays = [c for c in reserves.columns if c not in ("Début", "Bulletin")]
        uniforme = reserves[pays].nunique(axis=1, dropna=False) == 1
        periodes = reserves.loc[uniforme, ["Début", pays[0]]].sort_values("Début")
        if not periodes.empty:
            lu = pd.merge_asof(cadre[["Date de réunion"]].sort_values("Date de réunion"),
                               periodes.rename(columns={pays[0]: "_ro"}),
                               left_on="Date de réunion", right_on="Début")
            cadre["Réserves obligatoires"] = cadre["Réserves obligatoires"].fillna(
                cadre["Date de réunion"].map(lu.set_index("Date de réunion")["_ro"]))
    return cadre[colonnes]


# --------------------------------------------------------------------------
# Lecture des données préparées
# --------------------------------------------------------------------------
def signature_fichier(chemin) -> str:
    """Taille et date de modification d'un fichier : la clé de cache change dès que le
    fichier est actualisé, sans attendre un redémarrage de l'application."""
    if not chemin.exists():
        return ""
    etat = chemin.stat()
    return f"{etat.st_size}-{etat.st_mtime_ns}"


@_cache
def _decisions(signature: str) -> pd.DataFrame:
    if not signature:
        return pd.DataFrame()
    cadre = pd.read_csv(FICHIER_BI, encoding="utf-8")
    return _dates(cadre, ["Date de réunion", "Date d'effet", "Date d'effet annoncée"])


def decisions() -> pd.DataFrame:
    """Décisions du Comité de Politique Monétaire (``data/_bi/politique_monetaire.csv``)."""
    return _decisions(signature_fichier(FICHIER_BI)).copy()


def serie_taux_directeur(cadre: pd.DataFrame | None = None, fin=None,
                         colonne: str = "Taux directeur") -> pd.Series:
    """Taux en vigueur jour par jour, de la première réunion à `fin` (par défaut aujourd'hui).

    Un taux s'applique à partir de sa date d'effet ; un maintien prolonge le taux en cours.
    """
    cadre = decisions() if cadre is None else cadre
    if cadre.empty:
        return pd.Series(dtype=float, name=colonne)
    changements = cadre.dropna(subset=[colonne]).copy()
    changements["Début"] = changements["Date d'effet"].fillna(changements["Date de réunion"])
    changements = changements.sort_values("Début").drop_duplicates("Début", keep="last")
    fin = pd.Timestamp(fin if fin is not None else pd.Timestamp.today()).normalize()
    jours = pd.date_range(changements["Début"].min(), max(fin, changements["Début"].max()),
                          freq="D")
    serie = changements.set_index("Début")[colonne].reindex(jours).ffill()
    serie.name = colonne
    return serie


def taux_a_date(date, cadre: pd.DataFrame | None = None,
                colonne: str = "Taux directeur") -> float:
    serie = serie_taux_directeur(cadre, date, colonne)
    if serie.empty:
        return float("nan")
    date = pd.Timestamp(date).normalize()
    serie = serie[serie.index <= date]
    return float(serie.iloc[-1]) if len(serie) else float("nan")
