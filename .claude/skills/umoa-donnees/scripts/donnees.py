"""Accès en lecture seule aux données de Scraper-UMOA-Titres, pour toutes les skills.

    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "umoa-donnees" / "scripts"))
    import donnees as d
    d.chargement.courbes_taux()          # lecteurs de data/_bi (traitements/chargement.py)
    d.courbes.construire_courbe(...)     # calculs du dépôt (traitements/)
    d.finance.metriques(T, coupon, y, mode)   # conventions obligataires (scripts/finance.py)

Aucune règle n'est recopiée ici : tout vient de ``traitements/`` et de ``scripts/finance.py``.
Le dépôt est trouvé à partir de ce fichier, ou par la variable d'environnement UMOA_DEPOT.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

for _flux in (sys.stdout, sys.stderr):  # console Windows : accents lisibles
    if hasattr(_flux, "reconfigure") and (_flux.encoding or "").lower() != "utf-8":
        _flux.reconfigure(encoding="utf-8")

RACINE = Path(os.environ.get("UMOA_DEPOT") or Path(__file__).resolve().parents[4])
DATA = RACINE / "data"
if not (DATA / "_bi").exists():
    raise FileNotFoundError(f"Données UMOA introuvables : {DATA / '_bi'} (régler UMOA_DEPOT)")

sys.path[:0] = [str(RACINE), str(RACINE / "scripts")]

import finance  # noqa: E402,F401  (conventions obligataires)
from traitements import (  # noqa: E402,F401
    benchmark, calendrier, chargement, courbes, primaire, qualite_prix, referentiel, risque,
    secondaire, simulateur,
)

PAYS = chargement.PAYS_UEMOA


def fraicheur():
    """Dernière date et ancienneté de chaque source (voir chargement.fraicheur)."""
    return chargement.fraicheur()
