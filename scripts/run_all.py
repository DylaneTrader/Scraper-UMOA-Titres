# -*- coding: utf-8 -*-
"""
Collecte de nuit : exécute les scrapers des sources encore accessibles aux programmes, puis
les 3 étapes d'agrégation (préparation BI, résumé technique des marchés, benchmark obligataire).
Un échec sur une source n'empêche pas les autres de tourner ;
le code de sortie est non nul si au moins une étape a échoué.

Les trois sources d'umoatitres.org (calendrier, émissions du marché primaire, courbes de taux)
ne sont plus lancées la nuit : depuis le 25/11/2026, le robots.txt du site interdit leurs
adresses aux programmes, et elles échouaient chaque jour. Leurs données viennent des relevés
et captures faits dans un navigateur, importés par le workflow « Import d'un relevé
navigateur » (docs/releve_navigateur.md). Pour les relancer si le site les autorise à
nouveau (le robots.txt est toujours lu avant toute requête) :

    python scripts/run_all.py --avec-umoatitres
"""
import subprocess
import sys
from pathlib import Path

#: Sources d'umoatitres.org, hors de la collecte de nuit tant que le robots.txt les interdit.
SCRIPTS_UMOATITRES = [
    "scrape_calendrier_emissions.py",
    "scrape_emissions_primaire.py",
    "scrape_courbes_taux.py",
]
SCRAPERS = [
    "scrape_marche_secondaire.py",
    "scrape_brvm_obligations.py",
    "scrape_politique_monetaire.py",  # décisions du Comité de Politique Monétaire (BCEAO)
    "scrape_bulletin_statistiques.py",  # bulletin mensuel BCEAO : dates d'effet, inflation
    "nettoyer_historique_brvm.py",  # archive BRVM 2018-2025 nettoyée (import manuel)
]
AGREGATIONS = [
    "preparer_donnees_bi.py",       # consolide les CSV « prêts pour la BI » (data/_bi/)
    "resume_technique_marches.py",  # synthèse xlsx des deux marchés (data/synthese/)
    "construire_benchmark.py",      # indice obligataire base 100 (data/benchmark/)
]
SCRIPTS = SCRAPERS + AGREGATIONS


def main() -> int:
    dossier = Path(__file__).resolve().parent
    scripts = SCRIPTS
    if "--avec-umoatitres" in sys.argv[1:]:
        scripts = SCRIPTS_UMOATITRES + SCRIPTS
    echecs = []
    for script in scripts:
        print(f"\n{'=' * 60}\n>>> {script}\n{'=' * 60}", flush=True)
        resultat = subprocess.run([sys.executable, str(dossier / script)])
        if resultat.returncode != 0:
            echecs.append(script)
    print(f"\n{'=' * 60}", flush=True)
    if echecs:
        print(f"ÉCHECS : {', '.join(echecs)}", flush=True)
        return 1
    print("Toutes les sources ont été actualisées avec succès.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
