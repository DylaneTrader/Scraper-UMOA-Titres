# -*- coding: utf-8 -*-
"""
umoa_api.py : accès aux flux JSON du site umoatitres.org (refonte de novembre 2026).

Depuis la refonte, le site n'a plus de préfixe ``/fr/`` et ``www.umoatitres.org``
redirige vers ``umoatitres.org``. Les anciennes pages HTML (résultats
d'adjudication, liens xlsx des courbes, flux « Calendarize It ») renvoient 404.
Les données sont désormais servies en JSON :

* courbes de taux : un fichier statique, avec un point d'API WordPress en secours ;
* émissions : ``/wp-json/uemoa/v1/emissions?status=passe|avenir|planifiee``.

Toutes les requêtes passent par la session de ``utils.session_http`` (donc par
``conformite.py`` : robots.txt de ``umoatitres.org`` lu avant la première
requête, URL interdites non demandées). Aucun contournement : un refus
(robots.txt, 403) est remonté tel quel.

Ce module ne fait que des conversions sans réseau en dehors de
``telecharger_json`` ; elles sont testées par ``tests/test_umoa_api.py``.
"""
import re
import time

import pandas as pd
import requests

from utils import detecter_pays, log, maturite_en_annees

HOTE = "https://umoatitres.org"
URL_COURBES = f"{HOTE}/wp-content/uploads/umoa-titres/courbes-taux.json"
URL_COURBES_SECOURS = f"{HOTE}/wp-json/courbe-de-taux/v1/data"
URL_EMISSIONS = f"{HOTE}/wp-json/uemoa/v1/emissions"
POST_ID_EMISSIONS = 374
STATUTS = ("passe", "avenir", "planifiee")

#: Pauses entre les tentatives quand l'API répond 503 (« données en préparation »).
#: S'ajoutent aux 4 relances courtes de la session (backoff 2 s).
PAUSES_503 = (20, 60)

#: Slug de la source -> nom normalisé du projet (secours si ``pays_list`` manque).
PAYS_SLUG = {
    "benin": "Bénin", "burkina-faso": "Burkina Faso", "cote-divoire": "Côte d'Ivoire",
    "guinee-bissau": "Guinée-Bissau", "mali": "Mali", "niger": "Niger",
    "senegal": "Sénégal", "togo": "Togo",
}


# --------------------------------------------------------------------------- réseau
def telecharger_json(session, url: str, params: dict | None = None, timeout: int = 180):
    """GET JSON avec reprise sur 503. Les refus (robots.txt, 401, 403, 404) ne sont pas réessayés."""
    for tentative, pause in enumerate((0, *PAUSES_503)):
        if pause:
            log(f"  API indisponible (503), nouvel essai dans {pause} s ({tentative}/{len(PAUSES_503)})")
            time.sleep(pause)
        try:
            reponse = session.get(url, params=params, timeout=timeout)
        except requests.exceptions.RetryError as exc:   # 503 répétés : relances de la session épuisées
            derniere = exc
            continue
        if reponse.status_code == 503:
            derniere = requests.HTTPError(f"HTTP 503 sur {reponse.url}", response=reponse)
            continue
        reponse.raise_for_status()
        try:
            return reponse.json()
        except ValueError as exc:
            debut = reponse.text[:120].replace("\n", " ")
            raise ValueError(f"réponse non JSON de {reponse.url} : {debut!r}") from exc
    raise derniere


def emissions_brutes(session, statut: str) -> dict:
    """Réponse brute ``{rows, pays_list, flags}`` pour un statut de l'API des émissions."""
    if statut not in STATUTS:
        raise ValueError(f"statut inconnu : {statut}")
    donnees = telecharger_json(session, URL_EMISSIONS,
                               params={"status": statut, "post_id": POST_ID_EMISSIONS})
    if not isinstance(donnees, dict) or not isinstance(donnees.get("rows"), list):
        raise ValueError(f"API émissions ({statut}) : clé « rows » absente ou invalide")
    return donnees


def courbes_brutes(session) -> list:
    """Publications de courbes de taux : fichier statique, sinon point d'API de secours."""
    try:
        donnees = telecharger_json(session, URL_COURBES)
    except requests.HTTPError as exc:
        log(f"  fichier des courbes indisponible ({exc}), essai du point d'API de secours")
        donnees = telecharger_json(session, URL_COURBES_SECOURS)
    if isinstance(donnees, dict):                     # enveloppe éventuelle {"data": [...]}
        donnees = donnees.get("data", donnees.get("rows"))
    if not isinstance(donnees, list):
        raise ValueError("courbes de taux : la réponse n'est pas une liste de publications")
    return donnees


# --------------------------------------------------------------------- conversions
def nombre(valeur) -> float:
    """'4.2906', 4.29, '50 000', '6,3' -> float ; None, '', '--', 'multiple' -> NaN."""
    if valeur is None:
        return float("nan")
    if isinstance(valeur, (int, float)):
        return float(valeur)
    texte = re.sub(r"[\s  ]", "", str(valeur)).replace(",", ".")
    try:
        return float(texte)
    except ValueError:
        return float("nan")


def date_aaaammjj(valeur) -> str:
    """20261120 ou '20261120' -> '2026-11-20' ; absente ou illisible -> ''."""
    if valeur is None or (isinstance(valeur, float) and valeur != valeur):
        return ""
    texte = str(valeur).strip().split(".")[0]
    date = pd.to_datetime(texte, format="%Y%m%d", errors="coerce")
    return "" if pd.isna(date) else f"{date:%Y-%m-%d}"


def maturite_en_mois(maturite: str) -> float:
    """'3 mois' -> 3 ; '1 an' -> 12 ; '10 ans' -> 120 ; illisible -> NaN."""
    annees = maturite_en_annees(maturite)
    return float("nan") if annees != annees else round(annees * 12, 6)


def nom_pays(slug, pays_list: dict | None = None) -> tuple[str, str]:
    """(pays normalisé du projet, libellé de la source) pour un slug de l'API."""
    slug = str(slug or "").strip().lower()
    libelle = (pays_list or {}).get(slug) or PAYS_SLUG.get(slug, slug)
    return (PAYS_SLUG.get(slug) or detecter_pays(libelle) or detecter_pays(slug)), libelle


def slug_fiche(url) -> str:
    """Dernier segment de l'URL d'une fiche d'émission, en minuscules.

    Clé stable entre l'ancien site (``www.umoatitres.org/fr/emission/<slug>/``)
    et le nouveau (``umoatitres.org/emission/<slug>/``)."""
    if not isinstance(url, str) or not url.strip():
        return ""
    return url.strip().rstrip("/").rsplit("/", 1)[-1].lower()


def type_et_numero(titre) -> tuple[str, "int | None"]:
    """« ES (Titre 2) » -> ('ES', 2) ; « OS (Titre 1) » -> ('OS', 1) ; vide -> ('Simple', None)."""
    texte = str(titre or "").strip()
    type_ = re.match(r"^([A-Z]{2})\b", texte)
    numero = re.search(r"(\d+)", texte)
    return (type_.group(1) if type_ else "Simple"), (int(numero.group(1)) if numero else None)


#: État de l'API -> état écrit dans les CSV historiques (« annoncée » pour une émission à venir).
ETATS = {"à venir": "annoncée", "a venir": "annoncée"}


def lignes_emissions(donnees: dict) -> pd.DataFrame:
    """Lignes de l'API des émissions -> colonnes historiques de ``emissions_primaire.csv``.

    Champs : pays, url, tl, ins, pre, ref, dat, ech, mat, dif, mt, ms, mr, isin, tx,
    pm, tm, ppm, tmp, rmp, am, pd, eta (libellés officiels dans DOCUMENTATION.md).
    Les taux restent en pourcentage, comme dans l'historique.

    Textes de référence (docs/textes_et_code.md) : le taux marginal, le prix marginal,
    les taux et prix moyens pondérés et le rendement moyen sont les statistiques du
    procès-verbal d'adjudication (Règlement n° 06/2013/CM/UEMOA, art. 15 ; Instruction
    n° 011-09-2015, art. 11 et annexe 2). Ils sont lus tels que publiés, pas recalculés.
    """
    pays_list = donnees.get("pays_list") or {}
    lignes = []
    for brute in donnees.get("rows", []):
        pays, emetteur = nom_pays(brute.get("pays"), pays_list)
        type_, numero = type_et_numero(brute.get("tl"))
        date_op = date_aaaammjj(brute.get("ref"))
        if type_ in ("ES", "OS"):
            operation = f"{type_} - {emetteur} {date_op[8:10]}/{date_op[5:7]}/{date_op[:4]}"
        else:
            operation = f"{emetteur} {date_op[8:10]}/{date_op[5:7]}/{date_op[:4]}"
        etat = str(brute.get("eta") or "").strip()
        taux = brute.get("tx")
        lignes.append({
            "Pays": pays,
            "Émetteur": emetteur,
            "Type d'émission": type_,
            "Titre n°": numero,
            "Instrument": brute.get("ins") or "",
            "Précisions": (brute.get("pre") or "").strip(),
            "Date de l'opération": date_op,
            "Date de valeur": date_aaaammjj(brute.get("dat")),
            "Échéance": date_aaaammjj(brute.get("ech")),
            "Maturité (mois)": nombre(brute.get("mat")),
            "Différé (années)": nombre(brute.get("dif")),
            "Montant (millions FCFA)": nombre(brute.get("mt")),
            "Montant soumis (millions FCFA)": nombre(brute.get("ms")),
            "Montant retenu (millions FCFA)": nombre(brute.get("mr")),
            "ISIN": (brute.get("isin") or "").strip(),
            "Taux d'intérêt (%)": nombre(taux),
            "Taux d'intérêt multiple": isinstance(taux, str) and "multiple" in taux.lower(),
            "Prix marginal": nombre(brute.get("pm")),
            "Taux marginal (%)": nombre(brute.get("tm")),
            "Prix moyen pondéré": nombre(brute.get("ppm")),
            "Taux moyen pondéré (%)": nombre(brute.get("tmp")),
            "Rendement moyen pondéré (%)": nombre(brute.get("rmp")),
            "Type d'amortissement": brute.get("am") or "",
            "Pondération (%)": nombre(brute.get("pd")),
            "État": ETATS.get(etat.lower(), etat),
            "Opération": operation if date_op else emetteur,
            "Lien": brute.get("url") or "",
        })
    df = pd.DataFrame(lignes)
    if not df.empty:
        df["Titre n°"] = df["Titre n°"].astype("Int64")
    return df


def _vide(serie: pd.Series) -> pd.Series:
    return serie.isna() | serie.astype(str).str.strip().isin(["", "nan", "<NA>"])


def lignes_vides(df: pd.DataFrame) -> pd.Series:
    """Lignes sans contenu : ni ISIN, ni instrument, ni échéance, ni montant soumis ou retenu.

    L'API du site refondu complète chaque fiche d'émission avec des titres numérotés vides
    (« ES (Titre 5) » à « ES (Titre 21) ») : 17 000 lignes environ sur 21 650 dans le flux
    des émissions passées en novembre 2026. Une émission annulée ou reportée de l'ancien
    site garde son instrument : elle n'est pas vide au sens de cette fonction.
    """
    return (_vide(df["ISIN"]) & _vide(df["Instrument"]) & _vide(df["Échéance"])
            & df["Montant soumis (millions FCFA)"].isna()
            & df["Montant retenu (millions FCFA)"].isna())


def ecarter_lignes_vides(df: pd.DataFrame, nom: str) -> pd.DataFrame:
    """Retire les titres vides ajoutés par l'API, sans perdre aucune opération.

    Par fiche d'émission (lien, à défaut pays et date) : si la fiche a au moins un titre
    renseigné, ses lignes vides sont retirées ; si elle n'a que des lignes vides (émission
    planifiée, séance sans détail publié), une seule est gardée, sans numéro de titre.
    """
    if df.empty:
        return df
    vide = lignes_vides(df)
    if not vide.any():
        return df
    fiche = df["Lien"].map(slug_fiche)
    fiche = fiche.where(fiche != "", df["Pays"].astype(str) + "|" + df["Date de l'opération"].astype(str))
    renseignee = fiche.isin(set(fiche[~vide]))
    garde = ~vide | (~renseignee & ~fiche.duplicated())
    resultat = df[garde].copy()
    seules = vide[garde] & ~renseignee[garde]
    resultat.loc[seules, "Titre n°"] = pd.NA
    log(f"  [{nom}] {int((~garde).sum())} titres vides de l'API écartés "
        f"({int(seules.sum())} fiches sans détail gardées sur une ligne)")
    return resultat.reset_index(drop=True)


def sans_operations_realisees(df: pd.DataFrame, nom: str) -> pd.DataFrame:
    """Retire d'un flux « à venir » ou « planifiée » les titres déjà réalisés.

    Le flux des émissions planifiées reprend des opérations dénouées, avec leurs résultats :
    elles figurent déjà dans le flux des émissions passées, qui fait foi.
    """
    if df.empty or "État" not in df.columns:
        return df
    realisee = df["État"].fillna("").astype(str).str.strip().str.lower().eq("réalisée")
    if realisee.any():
        log(f"  [{nom}] {int(realisee.sum())} titres déjà réalisés écartés "
            f"(repris du flux des émissions passées)")
    return df[~realisee].reset_index(drop=True)


def derniere_publication_par_date(publications: list) -> list:
    """Une seule publication par date : la plus récente (identifiant le plus élevé).

    Le site republie parfois la courbe d'une même date sans retirer la première version :
    deux publications du 10/10/2025 (56773 puis 56804), deux du 09/09/2024 (56454, où le
    Niger 9 mois vaut 0 %, puis 56750 qui le corrige). La dernière fait foi ; garder les
    deux donnerait deux taux différents pour un même pays, une même maturité et une même date.
    """
    retenues: dict = {}
    for publication in publications:
        date = str(publication.get("date") or "")
        actuelle = retenues.get(date)
        if actuelle is None or _identifiant(publication) > _identifiant(actuelle):
            retenues[date] = publication
    ecartees = len(publications) - len(retenues)
    if ecartees:
        doublees = sorted({str(p.get("date")) for p in publications}
                          - {d for d, n in _compter_dates(publications).items() if n == 1})
        log(f"  [courbes] {ecartees} publications antérieures écartées : date republiée "
            f"({', '.join(doublees)}), la plus récente fait foi")
    return [p for p in publications if retenues.get(str(p.get("date") or "")) is p]


def _identifiant(publication: dict) -> int:
    try:
        return int(publication.get("id"))
    except (TypeError, ValueError):
        return -1


def _compter_dates(publications: list) -> dict:
    compte: dict = {}
    for publication in publications:
        date = str(publication.get("date"))
        compte[date] = compte.get(date, 0) + 1
    return compte


def lignes_courbes(publications: list) -> pd.DataFrame:
    """Publications JSON -> colonnes de ``courbes_taux_historique.csv`` (taux en décimal).

    Une date publiée deux fois n'est lue que dans sa publication la plus récente."""
    lignes = []
    for publication in derniere_publication_par_date(publications):
        date = pd.to_datetime(publication.get("date"), errors="coerce")
        if pd.isna(date):
            continue
        for bloc in publication.get("post_datas") or []:
            pays = detecter_pays(bloc.get("nom_pays", ""))
            if not pays:
                continue
            for point in bloc.get("datas") or []:
                maturite = re.sub(r"\s+", " ", str(point.get("maturite") or "")).strip()
                if not maturite:
                    continue
                lignes.append({
                    "Date": date.normalize(),
                    "Pays": pays,
                    "Maturite": maturite,
                    "Maturite_annees": maturite_en_annees(maturite),
                    # Publiés en % dans la source, stockés en décimal comme l'historique.
                    "Taux_zero_coupon": nombre(point.get("zero_coupon")) / 100,
                    "Taux_apres_lissage": nombre(point.get("taux_apres_lissage")) / 100,
                })
    return pd.DataFrame(lignes, columns=["Date", "Pays", "Maturite", "Maturite_annees",
                                         "Taux_zero_coupon", "Taux_apres_lissage"])


# ------------------------------------------------------------- fusion avec l'historique
def fusionner(ancien: pd.DataFrame, nouveau: pd.DataFrame, groupe, nom: str) -> pd.DataFrame:
    """Historique ∪ source, par groupes : la source remplace en bloc chaque groupe qu'elle contient.

    ``groupe`` : fonction DataFrame -> Series de clés de groupe (chaînes). Un groupe
    présent dans la source remplace toutes les lignes historiques du même groupe ;
    un groupe absent de la source est conservé tel quel. La fusion ne perd donc
    aucun groupe de l'historique (assertion finale), et ne fusionne jamais deux
    lignes distinctes d'un même groupe (deux titres d'une même opération, une
    émission et un échange du même ISIN le même jour...). Seules les lignes
    strictement identiques de la source sont dédoublonnées.
    """
    avant = len(nouveau)
    nouveau = nouveau.drop_duplicates().copy()
    if len(nouveau) < avant:
        log(f"  [{nom}] {avant - len(nouveau)} lignes identiques en double dans la source écartées")
    nouveau["_groupe"] = groupe(nouveau)
    if ancien is None or ancien.empty:
        log(f"  [{nom}] pas d'historique : {len(nouveau)} lignes de la source")
        return nouveau.drop(columns="_groupe").reset_index(drop=True)

    ancien = ancien.copy()
    ancien["_groupe"] = groupe(ancien)
    groupes_source = set(nouveau["_groupe"])
    remplace = ancien["_groupe"].isin(groupes_source)
    conserve = ancien[~remplace]
    fusion = pd.concat([nouveau, conserve], ignore_index=True)

    # Garde-fous : aucun groupe perdu ; signaler les groupes qui rétrécissent.
    perdus = set(ancien["_groupe"]) - set(fusion["_groupe"])
    if perdus:
        raise AssertionError(f"[{nom}] {len(perdus)} groupes de l'historique perdus à la fusion")
    taille_avant = ancien[remplace].groupby("_groupe").size()
    taille_apres = nouveau.groupby("_groupe").size().reindex(taille_avant.index)
    retrecis = taille_avant[taille_apres < taille_avant]
    if len(retrecis):
        log(f"::warning::[{nom}] {len(retrecis)} groupes ont moins de lignes dans la source que "
            f"dans l'historique ({int((retrecis - taille_apres[retrecis.index]).sum())} lignes), "
            f"ex. {list(retrecis.index[:3])}")
    nouveaux_groupes = len(groupes_source - set(ancien["_groupe"]))
    log(f"  [{nom}] historique {len(ancien)} lignes : {int(remplace.sum())} remplacées par la source, "
        f"{len(conserve)} absentes de la source conservées ; {nouveaux_groupes} nouveaux groupes, "
        f"{len(fusion)} lignes au total")
    return fusion.drop(columns="_groupe").reset_index(drop=True)


def _texte_cle(serie: pd.Series) -> pd.Series:
    """Normalisation d'un champ de clé : casse, accents, espaces."""
    from utils import sans_accents
    return (serie.fillna("").astype(str).map(sans_accents)
            .str.replace("[\\s\u00a0]+", " ", regex=True).str.strip())


def cle_emission(df: pd.DataFrame) -> pd.Series:
    """Groupe de fusion d'une adjudication : ISIN + date de l'opération.

    Sans ISIN (émissions annulées ou reportées, lignes fantômes), repli sur
    pays + date de l'opération, et sur la fiche quand la date manque aussi.

    La date fait partie de la clé parce qu'une même ligne peut faire l'objet
    d'émissions successives conservant les mêmes caractéristiques (Règlement
    n° 06/2013/CM/UEMOA, art. 6 ; art. 13 pour le code ISIN de chaque ligne).
    """
    isin = df["ISIN"].fillna("").astype(str).str.strip().str.upper()
    date = df["Date de l'opération"].fillna("").astype(str).str[:10]
    sans_isin = "S|" + _texte_cle(df["Pays"]) + "|" + date
    sans_date = sans_isin + "|" + df["Lien"].map(slug_fiche)
    return ("I|" + isin + "|" + date).where(isin != "", sans_isin.where(date != "", sans_date))


def cle_courbe(df: pd.DataFrame) -> pd.Series:
    """Date + pays + maturité (en années, arrondie : « 1 an » et « 12 mois » se confondent)."""
    date = pd.to_datetime(df["Date"], errors="coerce").dt.strftime("%Y-%m-%d")
    return (date + "|" + df["Pays"].astype(str) + "|"
            + pd.to_numeric(df["Maturite_annees"], errors="coerce").round(4).astype(str))
