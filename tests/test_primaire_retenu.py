"""Fichier des adjudications retenues (scripts/preparer_donnees_bi.filtrer_emissions_retenues)."""
import pandas as pd

import preparer_donnees_bi as P
from traitements import chargement as C


def _ligne(op, rendement, retenu, precision=None, montant=100.0, soumis=50.0):
    return {"Catégorie": "Passée", "Opération": op, "Date de l'opération": "2026-10-15",
            "Émetteur": "Mali", "Rendement moyen pondéré (%)": rendement,
            "Montant retenu (millions FCFA)": retenu, "Précisions": precision,
            "Montant (millions FCFA)": montant, "Montant soumis (millions FCFA)": soumis}


def test_trois_filtres_dans_l_ordre_et_agregats_recalcules():
    df = pd.DataFrame([
        _ligne("A", 6.5, 40.0),            # gardée
        _ligne("A", None, 30.0),           # rendement vide
        _ligne("A", -1.0, 30.0),           # rendement négatif
        _ligne("B", 7.0, None),            # montant retenu vide
        _ligne("B", 7.0, -20.0),           # rachat
        _ligne("B", 7.0, 25.0, "Echange"),  # précision renseignée
        _ligne("B", 7.1, 35.0, "  "),       # précision vide (espaces) : gardée
    ])
    garde = P.filtrer_emissions_retenues(df)
    assert list(garde["Montant retenu (millions FCFA)"]) == [40.0, 35.0]
    assert garde["Premier titre de l'opération"].all()
    assert list(garde["Montant retenu opération (Mds FCFA)"]) == [0.04, 0.035]
    assert list(garde["Nombre de titres"]) == [1, 1]


def test_fichier_du_depot():
    complet, retenu = C.emissions_primaire(), C.emissions_primaire_retenues()
    assert 0 < len(retenu) < len(complet)
    assert (retenu["Catégorie"] == "Passée").all()
    assert (retenu["Rendement moyen pondéré (%)"] >= 0).all()
    assert (retenu["Montant retenu (millions FCFA)"] >= 0).all()
    assert retenu["Précisions"].fillna("").astype(str).str.strip().eq("").all()
    ops = retenu.groupby(["Opération", "Date de l'opération"]).size()
    assert int(retenu["Premier titre de l'opération"].sum()) == len(ops)
