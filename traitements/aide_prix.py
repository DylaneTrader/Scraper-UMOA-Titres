# -*- coding: utf-8 -*-
"""Aide à la détermination du prix et du rendement exigé, d'après le seul marché secondaire.

Trois filtres sur les transactions récentes (fenêtre glissante, durée résiduelle proche du titre
évalué, nombre minimal de transactions), puis min, max, moyenne et mode des rendements et des prix.
Le mode porte sur le « Rendement moyen » publié, arrondi au point de base près : la source le publie
déjà arrondi, ce qui donne un mode lisible.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def filtrer_comparables(secondaire: pd.DataFrame, date_fin: pd.Timestamp, jours: int,
                        maturite_min: float, maturite_max: float,
                        transactions_min: int, pays: str | None = None) -> pd.DataFrame:
    """Transactions des `jours` derniers jours (jusqu'à `date_fin` inclus) dont la maturité
    résiduelle est dans [maturite_min, maturite_max] et le nombre de transactions ≥ minimum."""
    df = secondaire
    date_fin = pd.Timestamp(date_fin).normalize()
    debut = date_fin - pd.Timedelta(days=int(jours))
    garde = ((df["Date de transaction"] > debut) & (df["Date de transaction"] <= date_fin)
             & df["Maturité résiduelle (années)"].between(maturite_min, maturite_max)
             & (df["Nombre de transactions"] >= transactions_min)
             & (df["Rendement moyen"] > 0))
    if pays:
        garde &= df["Pays"] == pays
    return df[garde].copy()


def _mode(valeurs: pd.Series, arrondi: int) -> float:
    v = valeurs.dropna().round(arrondi)
    if v.empty:
        return np.nan
    modes = v.mode()
    # Plusieurs modes : on retient le plus proche de la médiane, choix stable et neutre.
    return float(modes.iloc[(modes - v.median()).abs().argmin()])


def statistiques(comparables: pd.DataFrame) -> pd.DataFrame:
    """Min, max, moyenne, moyenne pondérée par le volume et mode, pour le rendement et le prix."""
    lignes = {}
    poids = comparables.get("Volume nominal échangé")
    for colonne, arrondi in (("Rendement moyen", 4), ("YTM", 4), ("Prix moyen", 4)):
        s = comparables[colonne].astype(float)
        pondere = (float(np.average(s, weights=poids)) if poids is not None and len(s)
                   and poids.fillna(0).sum() > 0 else np.nan)
        lignes[colonne] = {"Min": s.min(), "Max": s.max(), "Moyenne": s.mean(),
                           "Moyenne pondérée (volume)": pondere,
                           "Mode": _mode(s, arrondi), "Observations": int(s.count())}
    return pd.DataFrame(lignes).T


def interpreter(rendement_saisi: float, prix_saisi: float, rendement_marche: float,
                prix_marche: float, nominal: float) -> dict:
    """Lecture acheteur et vendeur d'un couple (prix, rendement) face au rendement de marché.

    `prix_*` en fraction du nominal résiduel (pied de coupon). L'écart en FCFA est calculé sur
    le nominal saisi : positif, il profite à l'acheteur (il paie moins que la valeur de marché).
    """
    if any(pd.isna(x) for x in (rendement_saisi, rendement_marche, prix_saisi, prix_marche)):
        return {}
    ecart_pb = (rendement_saisi - rendement_marche) * 10_000
    gain_acheteur = (prix_marche - prix_saisi) * nominal
    if abs(ecart_pb) < 5:
        verdict = "aligné sur le marché"
        acheteur = ("Le prix correspond au marché récent : l'acheteur obtient un rendement "
                    "conforme à ce qui se traite sur des titres comparables.")
        vendeur = ("Le vendeur cède au prix du marché : ni décote ni prime notable.")
    elif ecart_pb > 0:
        verdict = "favorable à l'acheteur"
        acheteur = (f"Rendement supérieur de {ecart_pb:.0f} pb au marché : l'acheteur paie "
                    f"{gain_acheteur:,.0f} FCFA de moins que la valeur de marché. "
                    "Position intéressante si le risque de l'émetteur est comparable.")
        vendeur = (f"Le vendeur cède avec une décote de {gain_acheteur:,.0f} FCFA face au marché : "
                   "à n'accepter que s'il a besoin de liquidité rapidement ou si le titre "
                   "s'échange peu.")
    else:
        verdict = "favorable au vendeur"
        acheteur = (f"Rendement inférieur de {-ecart_pb:.0f} pb au marché : l'acheteur paie "
                    f"{-gain_acheteur:,.0f} FCFA de plus que la valeur de marché. "
                    "À négocier, sauf rareté du titre ou besoin précis de cette échéance.")
        vendeur = (f"Le vendeur obtient une prime de {-gain_acheteur:,.0f} FCFA sur le marché : "
                   "prix de sortie attractif.")
    return {"Écart (pb)": ecart_pb, "Gain acheteur (FCFA)": gain_acheteur,
            "Verdict": verdict, "Acheteur": acheteur.replace(",", " "),
            "Vendeur": vendeur.replace(",", " ")}
