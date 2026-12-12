# -*- coding: utf-8 -*-
"""
Importe un relevé d'umoatitres.org fait dans un navigateur (scripts/releve_navigateur.js).

Depuis novembre 2026, umoatitres.org refuse les requêtes automatiques : la collecte de nuit
ne lit plus les courbes de taux, les émissions et le calendrier. Le relevé est fait à la
main, dans le navigateur d'une personne qui consulte le site, puis importé ici :

    python scripts/importer_releve.py ~/Downloads/umoa_releve_2026-11-27.json.gz

L'importeur ne refait aucun calcul à sa façon. Il remplace les réponses du réseau par
celles du relevé, puis exécute les trois scrapers du dépôt tels quels (conversion, fusion
avec l'historique, garde-fous), et enchaîne les agrégations comme run_all.py :

  1. lecture du fichier (.json ou .json.gz) et contrôle du format ;
  2. contrôle de l'empreinte calculée dans le navigateur (nombre de lignes, sommes) ;
  3. refus d'un relevé plus ancien que les données en place (sauf --force) ;
  4. scrape_calendrier_emissions, scrape_emissions_primaire, scrape_courbes_taux, chacun
     seulement si ses flux sont dans le relevé (le robots.txt du site interdit les flux
     d'émissions depuis le 25/11/2026 : les relevés ne portent plus que les courbes) ;
  5. preparer_donnees_bi, resume_technique_marches, construire_benchmark ;
  6. inscription du relevé dans data/sources_conformite.json.

Le même point d'entrée importe aussi les fichiers que le site publie en téléchargement (courbes
de taux .xls ou .xlsx, rapports mensuels du marché primaire), enregistrés à la main : voir
importer_fichiers_site.py. Il importe enfin les captures de pages (scripts/capture_page.js, format
« umoa-capture », voir importer_capture.py). Avec plusieurs fichiers, le relevé le plus récent
et toutes les captures sont importés, puis les agrégations sont lancées une seule fois.

Autres usages :
    python scripts/importer_releve.py FICHIER --verifier     contrôles seulement
    python scripts/importer_releve.py bookmarklet            adresse du favori de relevé (courbes)
    python scripts/importer_releve.py bookmarklet capture    adresse du favori de capture de page
"""
from __future__ import annotations

import argparse
import gzip
import json
import re
import subprocess
import sys
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

import umoa_api  # noqa: E402
from utils import CLE_RELEVE_NAVIGATEUR, DATA, FLUX_DES_SCRAPERS, ROOT, log  # noqa: E402

FORMAT = "umoa-releve"
VERSIONS = {1, 2}
FLUX = ("courbes", "passe", "avenir", "planifiee")
#: Flux sans lequel un relevé est refusé. Depuis le 25/11/2026, le robots.txt du site
#: interdit /wp-json/ : les flux d'émissions manquent alors au relevé (version 2).
OBLIGATOIRES = ("courbes",)
SCRIPT_NAVIGATEUR = ROOT / "scripts" / "releve_navigateur.js"
SCRIPT_CAPTURE = ROOT / "scripts" / "capture_page.js"
JOURNAL = DATA / "sources_conformite.json"
CLE_JOURNAL = CLE_RELEVE_NAVIGATEUR
AGREGATIONS = ("preparer_donnees_bi.py", "resume_technique_marches.py", "construire_benchmark.py")
#: Écart toléré sur les sommes de contrôle (arrondi au centime dans le navigateur).
TOLERANCE = 0.05


class ReleveInvalide(ValueError):
    """Fichier de relevé illisible, incomplet, altéré ou plus ancien que les données."""


# ------------------------------------------------------------------------- lecture et contrôles
def lire_releve(chemin: Path) -> dict:
    brut = Path(chemin).read_bytes()
    if brut[:2] == b"\x1f\x8b":
        brut = gzip.decompress(brut)
    try:
        releve = json.loads(brut.decode("utf-8"))
    except ValueError as exc:
        raise ReleveInvalide(f"{chemin} : JSON illisible ({exc})") from exc
    if not isinstance(releve, dict) or releve.get("format") != FORMAT:
        raise ReleveInvalide(f"{chemin} : ce n'est pas un relevé « {FORMAT} »")
    if releve.get("version") not in VERSIONS:
        raise ReleveInvalide(f"{chemin} : version {releve.get('version')!r} non prise en charge "
                             f"(attendue : {sorted(VERSIONS)})")
    flux = releve.get("flux") or {}
    interdits = set(flux_interdits(releve))
    manquants = [nom for nom in FLUX if nom not in flux and (nom in OBLIGATOIRES or nom not in interdits)]
    if manquants:
        raise ReleveInvalide(f"{chemin} : flux absents du relevé : {', '.join(manquants)}")
    return releve


def flux_interdits(releve: dict) -> list[str]:
    """Flux que le robots.txt du site interdisait au moment du relevé (version 2)."""
    return [nom for nom in (releve.get("robots") or {}).get("interdits") or [] if nom in FLUX]


def flux_releves(releve: dict) -> list[str]:
    return [nom for nom in FLUX if nom in (releve.get("flux") or {})]


def _arrondi(x: float) -> float:
    return round(x * 100) / 100


def _nombre(valeur) -> float:
    try:
        return float(valeur)
    except (TypeError, ValueError):
        return 0.0


def empreinte(flux: dict) -> dict:
    """Mêmes mesures que le navigateur (empreinteEmissions, bloc courbes de releve_navigateur.js),
    pour les seuls flux présents."""
    courbes = flux["courbes"] if isinstance(flux["courbes"], list) else []
    resultat = {"courbes": {
        "publications": len(courbes),
        "derniere_date": max((str(p.get("date") or "") for p in courbes), default=""),
        "points": sum(len(b.get("datas") or []) for p in courbes for b in (p.get("post_datas") or [])),
    }}
    for nom in ("passe", "avenir", "planifiee"):
        if nom not in flux:
            continue
        lignes = (flux[nom] or {}).get("rows") or []
        resultat[nom] = {
            "lignes": len(lignes),
            "isin": sum(1 for r in lignes if r.get("isin")),
            "montant": _arrondi(sum(_nombre(r.get("mt")) for r in lignes)),
            "montant_retenu": _arrondi(sum(_nombre(r.get("mr")) for r in lignes)),
            "derniere_operation": max((int(_nombre(r.get("ref"))) for r in lignes), default=0),
        }
    return resultat


def verifier_empreinte(releve: dict) -> dict:
    """Recalcule l'empreinte et la compare à celle du navigateur : un écart signale un fichier
    tronqué ou modifié après le relevé."""
    annoncee, calculee = releve.get("empreinte") or {}, empreinte(releve["flux"])
    ecarts = []
    for bloc, mesures in calculee.items():
        for cle, valeur in mesures.items():
            attendu = (annoncee.get(bloc) or {}).get(cle)
            egal = (abs(float(attendu) - float(valeur)) <= TOLERANCE
                    if isinstance(valeur, float) and attendu is not None else attendu == valeur)
            if not egal:
                ecarts.append(f"{bloc}.{cle} : navigateur {attendu!r}, fichier {valeur!r}")
    if ecarts:
        raise ReleveInvalide("empreinte différente de celle du navigateur : " + " ; ".join(ecarts))
    return calculee


def dates_en_place() -> dict:
    """Dernière courbe et dernière adjudication des données du dépôt."""
    dates = {"courbes": "", "passe": ""}
    courbes = DATA / "umoa_titres" / "courbes_taux" / "historique" / "courbes_taux_historique.csv"
    if courbes.exists():
        dates["courbes"] = str(pd.read_csv(courbes, usecols=["Date"])["Date"].max())[:10]
    primaire = DATA / "umoa_titres" / "emissions_primaire" / "emissions_primaire.csv"
    if primaire.exists():
        colonne = pd.read_csv(primaire, usecols=["Date de l'opération"])["Date de l'opération"]
        dates["passe"] = str(colonne.dropna().max())[:10]
    return dates


def verifier_anteriorite(calculee: dict, en_place: dict) -> list[str]:
    """Écarts où le relevé est plus ancien que les données du dépôt (liste vide : relevé à jour)."""
    releve = {"courbes": calculee["courbes"]["derniere_date"]}
    if "passe" in calculee:
        releve["passe"] = umoa_api.date_aaaammjj(calculee["passe"]["derniere_operation"])
    libelles = {"courbes": "dernière courbe", "passe": "dernière adjudication"}
    return [f"{libelles[k]} du relevé au {releve[k] or '?'}, données en place au {en_place[k]}"
            for k in releve if en_place[k] and (releve[k] or "") < en_place[k]]


# ----------------------------------------------------------------------------- injection
def injecter(flux: dict) -> None:
    """Remplace l'accès réseau des scrapers par les réponses du relevé.

    Seul ``umoa_api.telecharger_json`` est remplacé : ``emissions_brutes`` et
    ``courbes_brutes`` gardent leurs contrôles de structure.
    """
    def depuis_releve(session, url, params=None, timeout=None):  # noqa: ARG001
        if url == umoa_api.URL_COURBES:
            return flux["courbes"]
        if url == umoa_api.URL_EMISSIONS and (params or {}).get("status") in flux:
            return flux[params["status"]]
        raise ReleveInvalide(f"adresse absente du relevé : {url} {params or ''}")

    umoa_api.telecharger_json = depuis_releve


def inscrire_au_journal(releve: dict, chemin: Path) -> None:
    """Trace du relevé dans le journal de conformité, à côté de l'entrée de la collecte de nuit."""
    try:
        journal = json.loads(JOURNAL.read_text(encoding="utf-8")) if JOURNAL.exists() else {}
    except (OSError, ValueError):
        journal = {}
    robots = releve.get("robots") or {}
    journal[CLE_JOURNAL] = {
        "domaine": "umoatitres.org",
        "mode": "relevé manuel dans un navigateur (scripts/releve_navigateur.js)",
        "releve_le": releve.get("releve_le"),
        "importe_le": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "fichier": Path(chemin).name,
        "robots_lu": True,
        "robots_statut_http": robots.get("statut_http"),
        "regles_agent_etoile": robots.get("regles_agent_etoile"),
        "chemins": ["/wp-content/uploads/umoa-titres/courbes-taux.json",
                    "/wp-json/uemoa/v1/emissions"],
        "crawl_delay": robots.get("crawl_delay"),
        "flux_releves": flux_releves(releve),
        "flux_interdits": flux_interdits(releve),
        "requetes_derniere_execution": 1 + len(flux_releves(releve)),
        "urls_refusees": [],
    }
    JOURNAL.write_text(json.dumps(journal, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


# ------------------------------------------------------------------------------- favori
def bookmarklet(script: Path = SCRIPT_NAVIGATEUR) -> str:
    """Adresse « javascript: » d'un favori, construite depuis releve_navigateur.js (ou capture_page.js)."""
    code = Path(script).read_text(encoding="utf-8")
    code = re.sub(r"/\*.*?\*/", "", code, flags=re.S)
    code = "\n".join(ligne.strip() for ligne in code.splitlines() if ligne.strip())
    return "javascript:" + urllib.parse.quote(code, safe="")


# --------------------------------------------------------------------------------- principal
def importer(chemin: Path, verifier_seulement: bool = False, force: bool = False,
             agregations: bool = True) -> None:
    releve = lire_releve(chemin)
    calculee = verifier_empreinte(releve)
    emissions = ""
    if "passe" in calculee:
        emissions += (f", {calculee['passe']['lignes']} lignes d'émissions passées (dernière au "
                      f"{umoa_api.date_aaaammjj(calculee['passe']['derniere_operation'])})")
    for nom, libelle in (("avenir", "à venir"), ("planifiee", "planifiées")):
        if nom in calculee:
            emissions += f", {calculee[nom]['lignes']} {libelle}"
    log(f"Relevé du {str(releve.get('releve_le'))[:16].replace('T', ' ')} UTC ({Path(chemin).name}) : "
        f"{calculee['courbes']['publications']} publications de courbes "
        f"(dernière au {calculee['courbes']['derniere_date']}){emissions}. Empreinte conforme.")
    interdits = flux_interdits(releve)
    if interdits:
        log(f"::warning::Flux non relevés, interdits par le robots.txt du site : {', '.join(interdits)}. "
            f"Les données correspondantes restent celles en place.")
    anterieur = verifier_anteriorite(calculee, dates_en_place())
    if anterieur and not force:
        raise ReleveInvalide("relevé plus ancien que les données en place : " + " ; ".join(anterieur)
                             + " (--force pour l'importer quand même)")
    for ecart in anterieur:
        log(f"::warning::{ecart} (import forcé)")
    if verifier_seulement:
        log("Vérification seule : aucune donnée modifiée.")
        return

    injecter(releve["flux"])
    import scrape_calendrier_emissions
    import scrape_courbes_taux
    import scrape_emissions_primaire
    presents = set(flux_releves(releve))
    for module in (scrape_calendrier_emissions, scrape_emissions_primaire, scrape_courbes_taux):
        manquants = [nom for nom in FLUX_DES_SCRAPERS[module.__name__] if nom not in presents]
        if manquants:
            log(f"\n>>> {module.__name__} non exécuté : flux {', '.join(manquants)} absents du relevé")
            continue
        log(f"\n{'=' * 60}\n>>> {module.__name__} (depuis le relevé)\n{'=' * 60}")
        module.main()
    inscrire_au_journal(releve, chemin)

    if agregations:
        agreger()
        log("\nImport terminé. Vérifier puis commiter : git add data/ && git commit")


def agreger() -> None:
    for script in AGREGATIONS:
        log(f"\n{'=' * 60}\n>>> {script}\n{'=' * 60}")
        if subprocess.run([sys.executable, str(ROOT / "scripts" / script)]).returncode:
            raise RuntimeError(f"{script} a échoué : données importées, agrégations à relancer")


def importer_fichiers(fichiers: list[Path], verifier_seulement: bool = False, force: bool = False,
                      agregations: bool = True) -> None:
    """Relevé le plus récent (ordre des noms, qui portent la date), captures dans l'ordre, puis
    fichiers téléchargés depuis le site (.xls, .xlsx, .pdf : importer_fichiers_site.py)."""
    import importer_capture
    import importer_fichiers_site
    telecharges = sorted(f for f in fichiers if importer_fichiers_site.est_fichier_site(f))
    captures = sorted(f for f in fichiers if f not in telecharges and importer_capture.est_capture(f))
    releves = sorted(f for f in fichiers if f not in captures and f not in telecharges)
    for f in releves[:-1]:
        log(f"::notice::{f.name} écarté au profit de {releves[-1].name}, plus récent.")
    if releves:
        importer(releves[-1], verifier_seulement, force, agregations=False)
    for f in captures:
        log(f"\n{'=' * 60}\n>>> Capture de page {f.name}\n{'=' * 60}")
        importer_capture.importer(f, verifier_seulement)
    if telecharges:
        log(f"\n{'=' * 60}\n>>> Fichiers téléchargés depuis le site ({len(telecharges)})\n{'=' * 60}")
        importer_fichiers_site.importer(telecharges, verifier_seulement)
    if agregations and not verifier_seulement:
        agreger()
        log("\nImport terminé. Vérifier puis commiter : git add data/ && git commit")


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["bookmarklet"]:
        print(bookmarklet(SCRIPT_CAPTURE if argv[1:2] == ["capture"] else SCRIPT_NAVIGATEUR))
        return 0
    ap = argparse.ArgumentParser(description="Importe des relevés et captures umoatitres.org faits "
                                             "dans un navigateur.")
    ap.add_argument("fichiers", type=Path, nargs="+",
                    help="umoa_releve_AAAA-MM-JJ.json.gz, umoa_capture_….json.gz (ou .json), "
                         "fichiers téléchargés du site (.xls, .xlsx, .pdf)")
    ap.add_argument("--verifier", action="store_true", help="contrôler les fichiers sans rien importer")
    ap.add_argument("--force", action="store_true", help="importer un relevé plus ancien que les données")
    ap.add_argument("--sans-agregations", action="store_true",
                    help="ne pas relancer préparation BI, résumé technique et benchmark")
    args = ap.parse_args(argv)
    import importer_capture
    import importer_fichiers_site
    try:
        importer_fichiers(args.fichiers, args.verifier, args.force, not args.sans_agregations)
    except (ReleveInvalide, importer_capture.CaptureInvalide, importer_fichiers_site.FichierInvalide) as exc:
        log(f"[ERREUR] fichier refusé : {exc}")
        return 2
    except Exception as exc:  # noqa: BLE001
        log(f"[ERREUR] import interrompu : {exc!r}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
