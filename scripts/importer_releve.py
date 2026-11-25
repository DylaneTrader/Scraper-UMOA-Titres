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
  4. scrape_calendrier_emissions, scrape_emissions_primaire, scrape_courbes_taux ;
  5. preparer_donnees_bi, resume_technique_marches, construire_benchmark ;
  6. inscription du relevé dans data/sources_conformite.json.

Autres usages :
    python scripts/importer_releve.py FICHIER --verifier     contrôles 1 à 3 seulement
    python scripts/importer_releve.py bookmarklet            adresse du favori à installer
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
from utils import CLE_RELEVE_NAVIGATEUR, DATA, ROOT, log  # noqa: E402

FORMAT = "umoa-releve"
VERSIONS = {1}
FLUX = ("courbes", "passe", "avenir", "planifiee")
SCRIPT_NAVIGATEUR = ROOT / "scripts" / "releve_navigateur.js"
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
    manquants = [nom for nom in FLUX if nom not in (releve.get("flux") or {})]
    if manquants:
        raise ReleveInvalide(f"{chemin} : flux absents du relevé : {', '.join(manquants)}")
    return releve


def _arrondi(x: float) -> float:
    return round(x * 100) / 100


def _nombre(valeur) -> float:
    try:
        return float(valeur)
    except (TypeError, ValueError):
        return 0.0


def empreinte(flux: dict) -> dict:
    """Mêmes mesures que le navigateur (empreinteEmissions, bloc courbes de releve_navigateur.js)."""
    courbes = flux["courbes"] if isinstance(flux["courbes"], list) else []
    resultat = {"courbes": {
        "publications": len(courbes),
        "derniere_date": max((str(p.get("date") or "") for p in courbes), default=""),
        "points": sum(len(b.get("datas") or []) for p in courbes for b in (p.get("post_datas") or [])),
    }}
    for nom in ("passe", "avenir", "planifiee"):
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
    releve = {"courbes": calculee["courbes"]["derniere_date"],
              "passe": umoa_api.date_aaaammjj(calculee["passe"]["derniere_operation"])}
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
        if url == umoa_api.URL_EMISSIONS and (params or {}).get("status") in umoa_api.STATUTS:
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
        "requetes_derniere_execution": 5,
        "urls_refusees": [],
    }
    JOURNAL.write_text(json.dumps(journal, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


# ------------------------------------------------------------------------------- favori
def bookmarklet() -> str:
    """Adresse « javascript: » du favori, construite depuis releve_navigateur.js."""
    code = SCRIPT_NAVIGATEUR.read_text(encoding="utf-8")
    code = re.sub(r"/\*.*?\*/", "", code, flags=re.S)
    code = "\n".join(ligne.strip() for ligne in code.splitlines() if ligne.strip())
    return "javascript:" + urllib.parse.quote(code, safe="")


# --------------------------------------------------------------------------------- principal
def importer(chemin: Path, verifier_seulement: bool = False, force: bool = False,
             agregations: bool = True) -> None:
    releve = lire_releve(chemin)
    calculee = verifier_empreinte(releve)
    log(f"Relevé du {str(releve.get('releve_le'))[:16].replace('T', ' ')} UTC ({Path(chemin).name}) : "
        f"{calculee['courbes']['publications']} publications de courbes "
        f"(dernière au {calculee['courbes']['derniere_date']}), "
        f"{calculee['passe']['lignes']} lignes d'émissions passées "
        f"(dernière au {umoa_api.date_aaaammjj(calculee['passe']['derniere_operation'])}), "
        f"{calculee['avenir']['lignes']} à venir, {calculee['planifiee']['lignes']} planifiées. "
        f"Empreinte conforme.")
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
    for module in (scrape_calendrier_emissions, scrape_emissions_primaire, scrape_courbes_taux):
        log(f"\n{'=' * 60}\n>>> {module.__name__} (depuis le relevé)\n{'=' * 60}")
        module.main()
    inscrire_au_journal(releve, chemin)

    if agregations:
        for script in AGREGATIONS:
            log(f"\n{'=' * 60}\n>>> {script}\n{'=' * 60}")
            if subprocess.run([sys.executable, str(ROOT / "scripts" / script)]).returncode:
                raise RuntimeError(f"{script} a échoué : données du relevé importées, agrégations à relancer")
    log("\nImport terminé. Vérifier puis commiter : git add data/ && git commit")


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["bookmarklet"]:
        print(bookmarklet())
        return 0
    ap = argparse.ArgumentParser(description="Importe un relevé umoatitres.org fait dans un navigateur.")
    ap.add_argument("fichier", type=Path, help="umoa_releve_AAAA-MM-JJ.json.gz (ou .json)")
    ap.add_argument("--verifier", action="store_true", help="contrôler le fichier sans rien importer")
    ap.add_argument("--force", action="store_true", help="importer un relevé plus ancien que les données")
    ap.add_argument("--sans-agregations", action="store_true",
                    help="ne pas relancer préparation BI, résumé technique et benchmark")
    args = ap.parse_args(argv)
    try:
        importer(args.fichier, args.verifier, args.force, not args.sans_agregations)
    except ReleveInvalide as exc:
        log(f"[ERREUR] relevé refusé : {exc}")
        return 2
    except Exception as exc:  # noqa: BLE001
        log(f"[ERREUR] import interrompu : {exc!r}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
