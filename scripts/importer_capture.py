# -*- coding: utf-8 -*-
"""
Importe une capture de page d'umoatitres.org faite dans un navigateur (scripts/capture_page.js).

Depuis le 25/11/2026, le robots.txt d'umoatitres.org interdit /wp-json/ aux programmes : les
adjudications du marché primaire et le calendrier des émissions ne sont plus collectés. Le
favori « capture » ne fait aucune requête : il garde ce que la page affichée par la personne
contient (tableaux, définitions, texte). Ce module en tire les lignes d'émissions :

  1. lecture du fichier (.json ou .json.gz), contrôle du format et de l'empreinte ;
  2. archivage de la capture brute dans data/umoa_titres/captures_pages/ (pour vérifier et
     ajuster la lecture des tableaux, la structure des pages n'étant pas documentée) ;
  3. reconnaissance des colonnes d'après leurs en-têtes (« ISIN », « Montant retenu »,
     « Taux moyen pondéré »...), tableaux en lignes ou en colonnes (fiche d'une émission),
     valeurs de la page (pays, date) en repli ;
  4. conversion au format de l'API (champs ``isin``, ``mr``, ``ref``...), puis au format des
     CSV par ``umoa_api.lignes_emissions``, comme la collecte d'avant le blocage ;
  5. adjudications réalisées : seules les opérations ABSENTES de l'historique sont ajoutées
     (une capture peut n'avoir qu'une partie des colonnes : elle ne remplace jamais une ligne
     complète venue de l'API) ;
  6. émissions annoncées et planifiées : fichiers « à venir » et agenda, journée par journée ;
  7. inscription au journal de conformité (data/sources_conformite.json).

Une capture dont aucun tableau n'est reconnu n'échoue pas : elle est archivée et signalée,
pour que la lecture soit ajustée sur un exemple réel.

    python scripts/importer_releve.py data/releves/umoa_capture_2026-12-12_101500_emissions.json.gz
"""
from __future__ import annotations

import gzip
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

import umoa_api
from utils import CLE_CAPTURE_PAGE, DATA, detecter_pays, log, sans_accents

FORMAT = "umoa-capture"
VERSIONS = {1}
ARCHIVE = DATA / "umoa_titres" / "captures_pages"
JOURNAL = DATA / "sources_conformite.json"

#: En-tête normalisé (sans accents, minuscules) -> champ de l'API. L'ordre compte : la première
#: expression trouvée dans l'en-tête l'emporte (« taux moyen pondéré » avant « taux »).
COLONNES = [
    (r"rendement moyen", "rmp"),
    (r"taux moyen", "tmp"),
    (r"taux marginal", "tm"),
    (r"prix moyen", "ppm"),
    (r"prix marginal", "pm"),
    (r"montant (des )?soumi|soumissions|montant propose|offres", "ms"),
    (r"montant (retenu|servi|adjuge|accepte)|retenu", "mr"),
    (r"montant|mis en adjudication|volume|enveloppe", "mt"),
    (r"\bisin\b|code isin", "isin"),
    (r"date (de |d')?valeur|jouissance", "dat"),
    (r"echeance|date de remboursement", "ech"),
    (r"date (de |d')?(l')?(operation|adjudication|emission|seance)|^date$|^jour$", "ref"),
    (r"maturite|duree", "mat"),
    (r"differe", "dif"),
    (r"taux (d'interet|nominal|facial|du coupon|coupon)|^taux$|coupon", "tx"),
    (r"amortissement", "am"),
    (r"ponderation", "pd"),
    (r"\betat\b|statut", "eta"),
    (r"precision", "pre"),
    (r"instrument|type de titre|nature", "ins"),
    (r"^titre|n° de titre|tranche", "tl"),
    (r"pays|emetteur|etat emetteur", "pays"),
]
#: Un tableau est retenu s'il a au moins ce nombre de colonnes reconnues, dont une d'identité.
MINIMUM_COLONNES = 3
IDENTITE = {"isin", "ref", "pays"}
RESULTATS = ("ms", "mr", "tm", "tmp", "rmp", "pm", "ppm")
MOIS = {"janv": 1, "fevr": 2, "mars": 3, "avr": 4, "mai": 5, "juin": 6, "juil": 7, "aout": 8,
        "sept": 9, "oct": 10, "nov": 11, "dec": 12}


class CaptureInvalide(ValueError):
    """Fichier de capture illisible, d'un autre format ou altéré."""


# ------------------------------------------------------------------------- lecture
def lire_capture(chemin: Path) -> dict:
    brut = Path(chemin).read_bytes()
    if brut[:2] == b"\x1f\x8b":
        brut = gzip.decompress(brut)
    try:
        capture = json.loads(brut.decode("utf-8"))
    except ValueError as exc:
        raise CaptureInvalide(f"{chemin} : JSON illisible ({exc})") from exc
    if not isinstance(capture, dict) or capture.get("format") != FORMAT:
        raise CaptureInvalide(f"{chemin} : ce n'est pas une capture « {FORMAT} »")
    if capture.get("version") not in VERSIONS:
        raise CaptureInvalide(f"{chemin} : version {capture.get('version')!r} non prise en charge")
    hote = str((capture.get("page") or {}).get("url") or "")
    if not re.match(r"^https://([a-z0-9-]+\.)*umoatitres\.org(/|$)", hote):
        raise CaptureInvalide(f"{chemin} : page hors d'umoatitres.org ({hote or 'adresse absente'})")
    tableaux = capture.get("tableaux") or []
    lignes = sum(len(t.get("lignes") or []) for t in tableaux)
    annoncee = capture.get("empreinte") or {}
    if annoncee.get("tableaux") != len(tableaux) or annoncee.get("lignes") != lignes:
        raise CaptureInvalide(f"{chemin} : empreinte différente de celle du navigateur "
                              f"({annoncee.get('tableaux')} tableaux / {annoncee.get('lignes')} lignes "
                              f"annoncés, {len(tableaux)} / {lignes} dans le fichier)")
    return capture


def est_capture(chemin: Path) -> bool:
    try:
        lire_capture(chemin)
        return True
    except (CaptureInvalide, OSError):
        return False


# ------------------------------------------------------------------- conversions
def champ(entete: str) -> str:
    """En-tête de colonne -> champ de l'API ('' si inconnu)."""
    t = re.sub(r"\s+", " ", sans_accents(entete).replace("’", "'")).strip(" :")
    if not t:
        return ""
    for motif, cle in COLONNES:
        if re.search(motif, t):
            return cle
    return ""


def date_ref(texte) -> "int | None":
    """'20/11/2026', '20-11-26', '2026-11-20', '20 nov. 2026', 'Vendredi 20 novembre 2026' -> 20261120."""
    t = sans_accents(str(texte or "")).replace("er ", " ")
    m = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", t)
    if m:
        a, mo, j = int(m.group(1)), int(m.group(2)), int(m.group(3))
    else:
        m = re.search(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})", t)
        if m:
            j, mo, a = int(m.group(1)), int(m.group(2)), int(m.group(3))
        else:
            m = re.search(r"(\d{1,2})\s+([a-z]+)\.?\s+(\d{4})", t)
            if not m:
                return None
            mo = next((n for cle, n in MOIS.items() if m.group(2).startswith(cle)), 0)
            j, a = int(m.group(1)), int(m.group(3))
    if a < 100:
        a += 2000
    try:
        return int(datetime(a, mo, j).strftime("%Y%m%d"))
    except ValueError:
        return None


def nombre_fr(texte) -> "float | None":
    """'6,35 %' -> 6.35 ; '25 000' -> 25000 ; '1.234,5' -> 1234.5 ; illisible -> None."""
    t = re.sub(r"[\s  %]|fcfa|xof|f cfa", "", sans_accents(str(texte or "")))
    m = re.search(r"-?[\d.,]+", t)
    if not m:
        return None
    n = m.group(0).strip(".,")
    if "," in n and "." in n:
        n = n.replace(".", "").replace(",", ".")
    elif n.count(",") == 1 and len(n.split(",")[1]) != 3:
        n = n.replace(",", ".")
    elif n.count(".") > 1 or n.count(",") > 0:
        n = n.replace(".", "").replace(",", "")
    try:
        return float(n)
    except ValueError:
        return None


def montant_millions(texte, entete: str) -> "float | None":
    """Montant affiché -> millions de FCFA (unité du CSV), d'après l'en-tête ou l'ordre de grandeur."""
    valeur = nombre_fr(texte)
    if valeur is None:
        return None
    contexte = sans_accents(f"{entete} {texte}")
    if "milliard" in contexte or re.search(r"\bmds?\b", contexte):
        return valeur * 1000
    if "million" in contexte or re.search(r"\bm(ns)?\b", contexte):
        return valeur
    return valeur / 1e6 if abs(valeur) >= 1e6 else valeur


def maturite_mois(texte) -> "float | None":
    t = sans_accents(str(texte or ""))
    valeur = nombre_fr(t)
    if valeur is None:
        return None
    if "jour" in t:
        return float(round(valeur / 365 * 12))
    if "sem" in t:
        return float(round(valeur / 52 * 12))
    if "an" in t:
        return valeur * 12
    return valeur


def instrument(texte) -> str:
    t = sans_accents(str(texte or ""))
    if re.search(r"\boat\b|obligation", t):
        return "OAT"
    if re.search(r"\bbat\b|\bbons?\b", t):
        return "BAT"
    return str(texte or "").strip()


def valeur(cle: str, texte: str, entete: str):
    """Texte d'une cellule -> valeur au format du champ ``cle`` de l'API."""
    texte = str(texte or "").strip()
    if not texte or texte in ("-", "--", "—", "N/A", "n/a", "ND"):
        return None
    if cle in ("ref", "dat", "ech"):
        return date_ref(texte)
    if cle in ("mt", "ms", "mr"):
        return montant_millions(texte, entete)
    if cle == "mat":
        return maturite_mois(texte)
    if cle == "dif":
        return nombre_fr(texte)
    if cle == "tx" and "multiple" in texte.lower():
        return "multiple"
    if cle in ("tx", "tm", "tmp", "rmp", "pm", "ppm", "pd"):
        return nombre_fr(texte)
    if cle == "ins":
        return instrument(texte)
    if cle == "isin":
        m = re.search(r"\b[A-Z]{2}[A-Z0-9]{9}\d\b", texte.upper())
        return m.group(0) if m else None
    return texte


#: « SénégalES (Titre 3) » : la page Émissions colle au pays une pastille « ES (Titre n) »
#: (émission simultanée, rang du titre) ou « OS ».
_EMETTEUR_ET_TITRE = re.compile(r"^(?P<pays>.*?)\s*(?P<titre>(?:ES|OS)\s*(?:\(\s*Titre\s*\d+\s*\))?)\s*$")


def separer_emetteur(brute: dict) -> None:
    """Pays et pastille d'émission (type et rang du titre) lus dans la même cellule."""
    texte = str(brute.get("pays") or "")
    m = _EMETTEUR_ET_TITRE.match(texte)
    if m and detecter_pays(m.group("pays")):
        brute["pays"] = m.group("pays").strip()
        brute.setdefault("tl", m.group("titre").strip())


def marquer_rachat(brute: dict) -> None:
    """Un rachat est publié en montants négatifs : il reste dans l'historique comme ceux de
    l'API, avec la précision « Rachat simultané » qui le met à part dans les tables BI."""
    if any(isinstance(brute.get(c), (int, float)) and brute[c] < 0 for c in ("mt", "ms", "mr")):
        brute.setdefault("pre", "Rachat simultané")


# ------------------------------------------------------------- lecture des tableaux
def _ligne_vers_brute(cles, entetes, cellules) -> dict:
    brute = {}
    for cle, entete, texte in zip(cles, entetes, cellules):
        if cle and brute.get(cle) is None:
            v = valeur(cle, texte, entete)
            if v is not None:
                brute[cle] = v
    return brute


def valeurs_de_page(capture: dict) -> dict:
    """Champs communs à la page : définitions (dt/dd), tableaux à deux colonnes libellé/valeur,
    pays du titre de la page, URL de la page si c'est une fiche d'émission."""
    commun = {}
    paires = [(d.get("terme"), d.get("valeur")) for d in capture.get("definitions") or []]
    for t in capture.get("tableaux") or []:
        for ligne in t.get("lignes") or []:
            cellules = ligne.get("cellules") or []
            if len(cellules) == 2:
                paires.append((cellules[0], cellules[1]))
    for terme, texte in paires:
        cle = champ(terme or "")
        if cle in ("pays", "ref", "dat", "eta", "ins", "pre") and cle not in commun:
            v = valeur(cle, texte, terme or "")
            if v is not None:
                commun[cle] = v
    page = capture.get("page") or {}
    if "pays" not in commun:
        pays = detecter_pays(f"{page.get('h1', '')} {page.get('titre', '')}")
        if pays:
            commun["pays"] = pays
    if "/emission/" in str(page.get("url") or ""):
        commun["url"] = str(page["url"]).split("?")[0].split("#")[0]
    return commun


def lignes_de_tableau(tableau: dict) -> tuple[list[dict], str]:
    """Lignes au format de l'API d'un tableau, et la façon dont il a été lu ('' si non reconnu)."""
    lignes = tableau.get("lignes") or []
    entetes = list(tableau.get("entetes") or [])
    largeur = max((len(l.get("cellules") or []) for l in lignes), default=0)
    if not entetes and lignes and lignes[0].get("etiquettes"):
        entetes = lignes[0]["etiquettes"]
    entetes += [""] * (largeur - len(entetes))
    cles = [champ(e) for e in entetes]
    reconnues = {c for c in cles if c}
    if len(reconnues) >= MINIMUM_COLONNES and reconnues & IDENTITE:
        resultat = []
        for ligne in lignes:
            brute = _ligne_vers_brute(cles, entetes, ligne.get("cellules") or [])
            liens = [h for h in ligne.get("liens") or [] if "/emission/" in h]
            if liens:
                brute["url"] = liens[0]
            separer_emetteur(brute)
            marquer_rachat(brute)
            if brute:
                resultat.append(brute)
        return resultat, "en lignes"

    # Fiche d'une émission : libellés en première colonne, un titre par colonne suivante.
    premiere = [champ((l.get("cellules") or [""])[0]) for l in lignes]
    reconnues = {c for c in premiere if c}
    if largeur >= 3 and len(reconnues) >= MINIMUM_COLONNES:
        resultat = []
        for colonne in range(1, largeur):
            brute = {}
            for cle, ligne in zip(premiere, lignes):
                cellules = ligne.get("cellules") or []
                if cle and colonne < len(cellules) and brute.get(cle) is None:
                    v = valeur(cle, cellules[colonne], cellules[0])
                    if v is not None:
                        brute[cle] = v
            if brute:
                if colonne < len(entetes) and entetes[colonne] and "tl" not in brute:
                    brute["tl"] = entetes[colonne]
                resultat.append(brute)
        return resultat, "en colonnes"
    return [], ""


def statut(brute: dict, jour_capture: int, titre: str) -> str:
    """passe, avenir ou planifiee ('' si indécidable)."""
    etat = sans_accents(str(brute.get("eta") or ""))
    contexte = sans_accents(titre)
    if "realis" in etat or "cloture" in etat:
        return "passe"
    if "planif" in etat:
        return "planifiee"
    if "venir" in etat or "annonc" in etat:
        return "avenir"
    if any(brute.get(c) is not None for c in RESULTATS):
        return "passe"
    if brute.get("ref") and brute["ref"] >= jour_capture:
        # Opération annoncée : instrument et échéance connus. Opération seulement planifiée
        # (calendrier prévisionnel) : un montant, ni instrument ni échéance.
        if "planif" in contexte or not (brute.get("ins") or brute.get("ech")):
            return "planifiee"
        return "avenir"
    return ""


def extraire(capture: dict) -> tuple[dict, list[str]]:
    """Capture -> {statut: [lignes au format de l'API]} et notes de lecture par tableau."""
    commun = valeurs_de_page(capture)
    jour = int(str(capture.get("capture_le") or "")[:10].replace("-", "") or 0)
    flux, notes = {"passe": [], "avenir": [], "planifiee": []}, []
    # Une même opération peut figurer dans deux onglets de la page (réalisées et planifiées).
    vues = {"passe": set(), "avenir": set(), "planifiee": set()}
    for i, tableau in enumerate(capture.get("tableaux") or [], 1):
        nom = tableau.get("titre") or tableau.get("legende") or f"tableau {i}"
        lignes, lecture = lignes_de_tableau(tableau)
        if not lecture:
            entetes = ", ".join(e for e in tableau.get("entetes") or [] if e)[:120]
            notes.append(f"{nom} : non reconnu (en-têtes : {entetes or 'aucun'})")
            continue
        comptes = {"passe": 0, "avenir": 0, "planifiee": 0, "": 0, "doublons": 0}
        for brute in lignes:
            for cle, v in commun.items():
                brute.setdefault(cle, v)
            if not (brute.get("isin") or brute.get("ref")):
                comptes[""] += 1
                continue
            s = statut(brute, jour, f"{nom} {(capture.get('page') or {}).get('url', '')}")
            if s == "passe":
                brute.setdefault("eta", "réalisée")
            empreinte_ligne = json.dumps(brute, sort_keys=True, ensure_ascii=False)
            if s and empreinte_ligne in vues[s]:
                comptes["doublons"] += 1
                continue
            comptes[s] += 1
            if s:
                vues[s].add(empreinte_ligne)
                flux[s].append(brute)
        notes.append(f"{nom} : lu {lecture}, {comptes['passe']} réalisées, {comptes['avenir']} à venir, "
                     f"{comptes['planifiee']} planifiées, {comptes['']} écartées"
                     + (f", {comptes['doublons']} déjà lues dans un autre tableau" if comptes["doublons"] else ""))
    return flux, notes


# ------------------------------------------------------------------------ intégration
def _pays_date(df: pd.DataFrame) -> pd.Series:
    return (df["Pays"].fillna("").astype(str).map(sans_accents) + "|"
            + df["Date de l'opération"].fillna("").astype(str).str[:10])


def en_flux_api(rows: list[dict]) -> dict:
    """Lignes lues -> réponse au format de l'API : pays en slug, libellé d'origine dans pays_list."""
    slugs = {nom: slug for slug, nom in umoa_api.PAYS_SLUG.items()}
    pays_list, sortie = {}, []
    for brute in rows:
        brute = dict(brute)
        texte = str(brute.get("pays") or "").strip()
        slug = slugs.get(detecter_pays(texte))
        if slug:
            brute["pays"] = slug
            pays_list.setdefault(slug, texte if texte.lower() != slug else umoa_api.PAYS_SLUG[slug])
        sortie.append(brute)
    return {"rows": sortie, "pays_list": pays_list}


def integrer_passees(rows: list[dict]) -> int:
    """Ajoute les adjudications absentes de l'historique ; rend le nombre de lignes ajoutées."""
    import scrape_emissions_primaire as primaire
    if not rows:
        return 0
    source = umoa_api.ecarter_lignes_vides(umoa_api.lignes_emissions(en_flux_api(rows)), "capture")
    historique = primaire.lire_historique(primaire.FICHIER_CSV)
    cles = umoa_api.cle_emission(source)
    connues = cles.isin(set(umoa_api.cle_emission(historique)))
    sans_isin = source["ISIN"].fillna("").astype(str).str.strip() == ""
    connues |= sans_isin & _pays_date(source).isin(set(_pays_date(historique)))
    if connues.any():
        log(f"  {int(connues.sum())} lignes déjà dans l'historique, gardées telles quelles")
    nouvelles = source[~connues]
    if nouvelles.empty:
        return 0
    # Une séance déjà lue sans ISIN (page Émissions : ni ISIN, ni taux) puis relue avec ses
    # résultats (fiche de la séance) : la lecture complète remplace la lecture partielle.
    avec_isin = nouvelles["ISIN"].fillna("").astype(str).str.strip() != ""
    partielles = (historique["ISIN"].fillna("").astype(str).str.strip() == "") & \
        _pays_date(historique).isin(set(_pays_date(nouvelles[avec_isin])))
    if partielles.any():
        log(f"  {int(partielles.sum())} lignes sans ISIN remplacées par la lecture complète de leur séance")
        historique = historique[~partielles]
    dates = nouvelles["Date de l'opération"]
    log(f"  {len(nouvelles)} lignes d'adjudication nouvelles ({dates.min()} -> {dates.max()})")
    passees = umoa_api.fusionner(historique, nouvelles[primaire.ORDRE], umoa_api.cle_emission, "capture")
    primaire.enregistrer(passees)
    return len(nouvelles)


def integrer_calendrier(par_statut: dict) -> int:
    """Émissions annoncées et planifiées : fichiers « à venir » et agenda ; rend le nombre d'opérations."""
    import scrape_calendrier_emissions as calendrier
    aujourdhui = pd.Timestamp.now().normalize().strftime("%Y-%m-%d")
    morceaux = []
    for statut_, fichier in (("avenir", "emissions_a_venir.csv"), ("planifiee", "emissions_planifiees.csv")):
        rows = par_statut.get(statut_) or []
        if not rows:
            continue
        df = umoa_api.ecarter_lignes_vides(umoa_api.lignes_emissions(en_flux_api(rows)), statut_)
        chemin = calendrier.DOSSIER_PRIMAIRE / fichier
        ancien = pd.read_csv(chemin, dtype={"ISIN": str}) if chemin.exists() else pd.DataFrame(columns=df.columns)
        ancien = ancien[ancien["Date de l'opération"].fillna("").astype(str) >= aujourdhui]
        fusion = umoa_api.fusionner(ancien, df, umoa_api.cle_emission, f"capture {statut_}")
        calendrier.DOSSIER_PRIMAIRE.mkdir(parents=True, exist_ok=True)
        fusion.to_csv(chemin, index=False, encoding="utf-8-sig")
        morceaux.append(df)
    if not morceaux:
        return 0
    evenements = calendrier.evenements(pd.concat(morceaux, ignore_index=True))
    evenements = evenements.drop_duplicates(subset=["Pays", "Date"])
    calendrier.integrer(evenements, remplacer_futurs=False)
    return len(evenements)


def archiver(chemin: Path, capture: dict) -> Path:
    ARCHIVE.mkdir(parents=True, exist_ok=True)
    nom = Path(chemin).name
    if not nom.endswith(".gz"):
        nom += ".gz"
    cible = ARCHIVE / nom
    cible.write_bytes(gzip.compress(json.dumps(capture, ensure_ascii=False).encode("utf-8")))
    return cible


def inscrire_au_journal(capture: dict, chemin: Path, flux: list[str], ajouts: dict) -> None:
    try:
        journal = json.loads(JOURNAL.read_text(encoding="utf-8")) if JOURNAL.exists() else {}
    except (OSError, ValueError):
        journal = {}
    page = capture.get("page") or {}
    journal[CLE_CAPTURE_PAGE] = {
        "domaine": "umoatitres.org",
        "mode": "capture de la page affichée dans un navigateur, sans requête (scripts/capture_page.js)",
        "releve_le": capture.get("capture_le"),
        "importe_le": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "fichier": Path(chemin).name,
        "page": page.get("url"),
        "requetes_derniere_execution": 0,
        "flux_releves": flux,
        "lignes_ajoutees": ajouts,
    }
    JOURNAL.write_text(json.dumps(journal, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def importer(chemin: Path, verifier_seulement: bool = False) -> dict:
    """Importe une capture ; rend le nombre de lignes intégrées par flux."""
    capture = lire_capture(chemin)
    page = capture.get("page") or {}
    log(f"Capture du {str(capture.get('capture_le'))[:16].replace('T', ' ')} UTC ({Path(chemin).name}) : "
        f"{page.get('url')}, {capture['empreinte']['tableaux']} tableaux, {capture['empreinte']['lignes']} lignes.")
    if capture.get("pagination"):
        log("::warning::La page capturée était paginée : seules ses lignes affichées sont dans la capture.")
    flux, notes = extraire(capture)
    for note in notes:
        log(f"  - {note}")
    if verifier_seulement:
        log("Vérification seule : aucune donnée modifiée.")
        return {k: len(v) for k, v in flux.items()}
    archive = archiver(chemin, capture)
    ajouts = {"passe": integrer_passees(flux["passe"]),
              "calendrier": integrer_calendrier(flux)}
    lus = [k for k in ("passe", "avenir", "planifiee") if flux[k]]
    if not lus:
        log(f"::warning::Capture {Path(chemin).name} : aucune ligne d'émission reconnue dans la page "
            f"{page.get('url')}. Capture brute archivée (data/umoa_titres/captures_pages/{archive.name}) "
            f"pour ajuster la lecture.")
    couverts = (["passe"] if flux["passe"] else []) + (
        ["avenir", "planifiee"] if flux["avenir"] or flux["planifiee"] else [])
    inscrire_au_journal(capture, chemin, couverts, ajouts)
    log(f"OK capture : {ajouts['passe']} lignes d'adjudication ajoutées, "
        f"{ajouts['calendrier']} opérations à venir ou planifiées intégrées à l'agenda.")
    return ajouts
