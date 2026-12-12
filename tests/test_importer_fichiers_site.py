# -*- coding: utf-8 -*-
"""Import des fichiers téléchargés depuis umoatitres.org (scripts/importer_fichiers_site.py)."""
import io
import sys
from pathlib import Path

import openpyxl
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import importer_fichiers_site as F  # noqa: E402
import importer_releve  # noqa: E402

MATURITES = ["3 mois", "6 mois", "9 mois", "1 an"] + [f"{n} ans" for n in range(2, 16)]


def classeur(date_titre="04/12/2026", pourcent=False, pays=("Togo", "Bénin"), points=None) -> bytes:
    """Classeur au format des fichiers hebdomadaires : une feuille par pays, titre en G1,
    tableau Maturité / Zero Coupon / Taux Après Lissage à partir de L13."""
    wb = openpyxl.Workbook()
    wb.active.title = "Feuil1"
    for nom in pays:
        ws = wb.create_sheet(nom)
        ws["G1"] = f"{nom} - COURBE DES TAUX \n{date_titre}" if date_titre else f"{nom} - COURBE DES TAUX"
        ws["L13"], ws["M13"], ws["N13"] = "Maturité", "Zero Coupon", "Taux Après Lissage"
        for i, m in enumerate(MATURITES[:points or len(MATURITES)]):
            zc, tal = 0.05 + i / 1000, 0.055 + i / 1000
            ws.cell(14 + i, 12, m)
            ws.cell(14 + i, 13, zc * 100 if pourcent else zc)
            ws.cell(14 + i, 14, tal * 100 if pourcent else tal)
    tampon = io.BytesIO()
    wb.save(tampon)
    return tampon.getvalue()


def test_lecture_d_un_classeur_hebdomadaire():
    pts = F.lire_courbes(classeur(), "COURBES DE TAUX au 04-12-2026.xlsx")
    assert set(pts["Pays"]) == {"Togo", "Bénin"} and len(pts) == 2 * len(MATURITES)
    assert (pts["Date"] == pd.Timestamp(2026, 12, 4)).all()
    togo = pts[pts["Pays"] == "Togo"].set_index("Maturite")
    assert togo.loc["3 mois", "Maturite_annees"] == pytest.approx(0.25)
    assert togo.loc["3 mois", "Taux_apres_lissage"] == pytest.approx(0.055)
    assert togo.loc["3 mois", "Taux_zero_coupon"] == pytest.approx(0.05)


def test_taux_en_pourcentage_ramenes_en_decimal():
    pts = F.lire_courbes(classeur(pourcent=True), "c.xlsx")
    assert pts["Taux_apres_lissage"].max() < 1


def test_date_prise_dans_le_nom_si_le_titre_n_en_a_pas():
    pts = F.lire_courbes(classeur(date_titre=None), "COURBES-DE-TAUX-2026-11-27.xlsx")
    assert (pts["Date"] == pd.Timestamp(2026, 11, 27)).all()
    with pytest.raises(F.FichierInvalide, match="date"):
        F.lire_courbes(classeur(date_titre=None), "courbes.xlsx")


def test_courbe_incomplete_ou_classeur_etranger_refuses():
    with pytest.raises(F.FichierInvalide, match="incomplètes"):
        F.lire_courbes(classeur(points=3), "c.xlsx")
    with pytest.raises(F.FichierInvalide):
        F.lire_courbes(b"pas un classeur", "c.xlsx")


def test_genre_des_fichiers(tmp_path):
    (tmp_path / "COURBES DE TAUX au 04-12-2026.xls").write_bytes(b"x")
    (tmp_path / "Synthese du Marche primaire - novembre 2026.pdf").write_bytes(b"%PDF")
    (tmp_path / "Liste des titres publics en vie - novembre 2026.xlsx").write_bytes(b"x")
    (tmp_path / "export.xlsx").write_bytes(classeur())
    genres = {p.name: F.genre(p) for p in tmp_path.iterdir()}
    assert genres["COURBES DE TAUX au 04-12-2026.xls"] == "courbes"
    assert genres["Synthese du Marche primaire - novembre 2026.pdf"] == "rapport"
    assert genres["Liste des titres publics en vie - novembre 2026.xlsx"] == "rapport"
    assert genres["export.xlsx"] == "courbes"


def test_aiguillage_depuis_importer_releve(tmp_path, monkeypatch):
    fichier = tmp_path / "COURBES-DE-TAUX-2026-12-04.xlsx"
    fichier.write_bytes(classeur())
    vus = []
    monkeypatch.setattr(F, "importer", lambda fichiers, verifier: vus.append((fichiers, verifier)))
    importer_releve.importer_fichiers([fichier], verifier_seulement=True)
    assert vus == [([fichier], True)]


def test_import_fusionne_avec_l_historique(tmp_path, monkeypatch):
    import scrape_courbes_taux as courbes
    ancien = pd.DataFrame({"Date": pd.to_datetime(["2026-11-20"] * 2), "Pays": ["Togo"] * 2,
                           "Maturite": ["1 an", "2 ans"], "Maturite_annees": [1.0, 2.0],
                           "Taux_zero_coupon": [0.05, 0.06], "Taux_apres_lissage": [0.05, 0.06]})
    csv = tmp_path / "historique.csv"
    ancien.to_csv(csv, index=False)
    ecrit = {}
    monkeypatch.setattr(courbes, "FICHIER_CSV", csv)
    monkeypatch.setattr(courbes, "ecrire", lambda h: ecrit.setdefault("h", h) is None or h["Date"].max())
    resultat = F.integrer_courbes(F.lire_courbes(classeur(), "c.xlsx"))
    h = ecrit["h"]
    assert resultat["dates_nouvelles"] == ["04/12/2026"] and resultat["derniere"] == "04/12/2026"
    assert len(h) == 2 + 2 * len(MATURITES) and h["Date"].min() == pd.Timestamp(2026, 11, 20)
