"""Benchmark à pondération libre (traitements.benchmark.composite) et traitement réglable du marché
secondaire (traitements.secondaire.filtrer)."""
import pandas as pd
import pytest

from traitements import benchmark as B
from traitements import secondaire as S


def _serie():
    return pd.DataFrame({
        "Date": pd.to_datetime(["2019-12-31", "2020-01-31", "2020-02-29", "2020-03-31"]),
        "Mois": ["2019-12", "2020-01", "2020-02", "2020-03"],
        "Rendement non coté": [0.0, 0.01, 0.01, 0.01],
        "Rendement coté": [0.0, 0.02, None, 0.04],
        "Couverture": ["Base", "Coté + non coté", "Non coté seul", "Coté + non coté"],
    })


def test_composite_pondere_les_rendements_et_se_replie_sur_le_non_cote():
    c = B.composite(_serie(), 0.30)
    assert c["Libellé"].iloc[0] == "Indice obligataire (30/70)"
    assert c["Rendement"].round(6).tolist() == [0.0, 0.013, 0.01, 0.019]
    assert c["Repli"].tolist() == [False, False, True, False]
    assert c["Indice"].iloc[0] == 100.0


def test_composite_extremes():
    assert B.composite(_serie(), 1.0)["Libellé"].iloc[0] == "Indice coté seul"
    assert B.composite(_serie(), 1.0)["Rendement"].tolist() == [0.0, 0.02, 0.0, 0.04]
    assert B.composite(_serie(), 0.0)["Rendement"].tolist() == [0.0, 0.01, 0.01, 0.01]
    with pytest.raises(ValueError):
        B.composite(_serie(), 1.5)


def test_composite_30_70_egal_au_classeur():
    d = B.serie()
    c = B.composite(d, 0.30)
    assert c["Indice"].iloc[-1] == pytest.approx(d["Indice obligataire (30/70)"].iloc[-1], rel=1e-9)


def test_filtre_secondaire():
    d = pd.DataFrame({"Doublon": [False, True, False, False, False],
                      "Rendement moyen": [0.06, 0.06, 0.0, 0.07, 0.065],
                      "Nombre de transactions": [1, 1, 3, 2, 5],
                      "Volume global (Mds FCFA)": [1.0, 1.0, 2.0, 0.1, 3.0],
                      "Score": ["A", "A", "A", S.qualite_prix.SCORE_C, "A"]})
    assert len(S.filtrer(d)) == 3
    r = S.filtrer(d, S.FiltreSecondaire(min_transactions=3))
    assert len(r) == 1 and r.attrs["retirees"]["moins de 3 transactions"] == 2
    r = S.filtrer(d, S.FiltreSecondaire(exclure_doublons=False, exclure_rendements_non_positifs=False,
                                        exclure_atypiques=True, volume_min_mds=0.5))
    assert len(r) == 4


def test_colonnes_de_traitement_du_fichier_bi():
    d = pd.read_csv("data/_bi/marche_secondaire.csv")
    for col in ("Doublon", "Rendement nul ou négatif", "Score qualité", "Écart courbe (pb)"):
        assert col in d.columns
    assert set(d["Score qualité"]) <= {"A cohérent", "B à surveiller", "C atypique", "Non évaluable"}
