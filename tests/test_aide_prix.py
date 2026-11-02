# -*- coding: utf-8 -*-
"""Aide au rendement exigé : filtres, statistiques et risque relatif."""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from traitements import aide_prix  # noqa: E402


def _comparables():
    return pd.DataFrame({
        "Date de transaction": pd.to_datetime(["2026-10-01", "2026-10-10", "2026-10-20",
                                               "2025-01-01"]),
        "Maturité résiduelle (années)": [3.0, 3.2, 2.9, 3.0],
        "Nombre de transactions": [2, 3, 1, 5],
        "Rendement moyen": [0.06, 0.06, 0.07, 0.05],
        "YTM": [0.06, 0.061, 0.07, 0.05],
        "Prix moyen": [1.0, 0.99, 0.98, 1.01],
        "Volume nominal échangé": [1e6, 2e6, 1e6, 1e6],
        "Duration modifiée": [2.7, 2.9, 2.6, 2.7],
        "Convexité": [10.0, 11.0, 9.5, 10.0],
        "DV01 (FCFA / M nominal)": [270.0, 290.0, 255.0, 270.0],
        "Pays": ["Bénin"] * 4,
    })


def test_filtres_et_mode():
    comp = aide_prix.filtrer_comparables(_comparables(), pd.Timestamp("2026-10-30"), 60,
                                         2.5, 3.5, 2)
    assert len(comp) == 2  # 1 transaction écartée, 2025 hors période
    stats = aide_prix.statistiques(comp)
    assert stats.loc["Rendement moyen", "Mode"] == 0.06
    assert stats.loc["Rendement moyen", "Min"] == 0.06


def test_risque_relatif_titre_plus_sensible():
    titre = {"Maturité résiduelle (années)": 4.0, "Duration modifiée": 3.6, "Convexité": 15.0,
             "DV01 (FCFA / M nominal)": 360.0, "YTM": 0.065}
    tableau, phrases = aide_prix.risque_relatif(titre, _comparables())
    assert tableau.loc["Duration modifiée", "Rang centile du titre"] == 100
    assert "plus sensible" in phrases[0]
    # Duration trop courte : ratio rendement / duration non calculé
    court = dict(titre, **{"Duration modifiée": 0.01})
    tableau, _ = aide_prix.risque_relatif(court, _comparables())
    assert pd.isna(tableau.loc["Rendement par unité de duration", "Titre simulé"])
