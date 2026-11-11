# -*- coding: utf-8 -*-
"""Rapports de la plateforme : production sur les données du dépôt, contenu et propriétés."""
import io
import sys
import zipfile
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from plateforme import config  # noqa: E402
from plateforme.moteur import marche, portefeuille as pf, synthese  # noqa: E402
from plateforme.rapports import classeur, pdf  # noqa: E402
from plateforme.rapports.__main__ import main  # noqa: E402

pypdf = pytest.importorskip("pypdf")


@pytest.fixture(scope="module")
def contexte():
    return synthese.contexte()


def _lire(contenu: bytes):
    lecteur = pypdf.PdfReader(io.BytesIO(contenu))
    texte = " ".join(page.extract_text() or "" for page in lecteur.pages)
    return lecteur, texte


def _proprietes_propres(lecteur) -> None:
    meta = lecteur.metadata
    assert meta.get("/Author") == config.AUTEUR
    assert not meta.get("/Producer") and not meta.get("/Creator")


def test_note_quotidienne(contexte):
    lecteur, texte = _lire(pdf.note_quotidienne(contexte, pd.Timestamp("2026-11-11")))
    assert 2 <= len(lecteur.pages) <= 4
    _proprietes_propres(lecteur)
    for attendu in ("retenir", "Carte des taux", "Adjudications de la semaine", "page 1 sur",
                    "Politique monétaire", "Taux directeur"):
        assert attendu in texte
    assert "nan" not in texte.split()


def test_revue_hebdomadaire(contexte):
    lecteur, texte = _lire(pdf.revue_hebdomadaire(contexte))
    assert len(lecteur.pages) >= 3
    _proprietes_propres(lecteur)
    for attendu in ("Courbes de taux", "Marché primaire", "Marché secondaire", "Indice obligataire",
                    "Politique monétaire", "Dernières réunions du Comité"):
        assert attendu in texte


def test_rapport_de_risque(contexte):
    positions = pf.demonstration(marche.univers())
    lecteur, texte = _lire(pdf.rapport_risque(positions, "Essai", ctx=contexte))
    assert len(lecteur.pages) >= 3
    for attendu in ("Limites de gestion", "Valeur en risque historique", "Tests de résistance",
                    "positions"):
        assert attendu in texte
    vide = pdf.rapport_risque(positions.iloc[0:0], "Vide", ctx=contexte)
    assert vide.startswith(b"%PDF")


def test_classeur(contexte):
    positions = pf.demonstration(marche.univers())
    contenu = classeur.classeur(contexte, positions, "Essai")
    archive = zipfile.ZipFile(io.BytesIO(contenu))
    proprietes = archive.read("docProps/core.xml").decode("utf-8")
    assert config.AUTEUR in proprietes
    assert "<Application>" not in archive.read("docProps/app.xml").decode("utf-8")
    feuilles = pd.ExcelFile(io.BytesIO(contenu)).sheet_names
    for attendu in ("Synthèse", "Courbes du jour", "Adjudications 12 mois", "Univers valorisé",
                    "Portefeuille", "Scénarios", "Politique monétaire"):
        assert attendu in feuilles
    univers = pd.read_excel(io.BytesIO(contenu), sheet_name="Univers valorisé", header=3)
    assert len(univers) > 500 and univers["Rendement"].between(0, 0.3).all()


def test_ligne_de_commande(tmp_path):
    assert main(["--quotidien", "--classeur", "--sortie", str(tmp_path)]) == 0
    produits = sorted(p.name for p in tmp_path.iterdir())
    assert any(n.startswith("Note_quotidienne_UMOA_") and n.endswith(".pdf") for n in produits)
    assert any(n.startswith("Donnees_marche_UMOA_") and n.endswith(".xlsx") for n in produits)


# --------------------------------------------------------------------------
# Rapports d'une date passée
# --------------------------------------------------------------------------
DATE_PASSEE = pd.Timestamp("2025-06-11")


@pytest.fixture(scope="module")
def contexte_passe():
    return synthese.contexte(DATE_PASSEE)


def test_contexte_passe_sans_donnee_posterieure(contexte_passe):
    ctx = contexte_passe
    fin_semaine = ctx["semaine"][1]
    assert ctx["historique"] and ctx["jour"] == DATE_PASSEE and fin_semaine == DATE_PASSEE
    assert (ctx["primaire"]["semaine"]["Date de l'opération"] <= fin_semaine).all()
    assert (ctx["secondaire"]["semaine"]["Date de transaction"] <= fin_semaine).all()
    assert (ctx["courbes"]["variations"]["Date de courbe"] <= DATE_PASSEE).all()
    assert (ctx["agenda"]["prochaines"]["Date"] >= DATE_PASSEE).all()
    assert (ctx["agenda"]["prochaines"]["Date"] <= DATE_PASSEE + pd.Timedelta(days=14)).all()
    assert (ctx["tombees"]["Échéance"] > DATE_PASSEE).all()
    if ctx["benchmark"]:
        assert ctx["benchmark"]["date"] <= DATE_PASSEE
    assert not any(s.domaine == "Données" for s in ctx["signaux"])


def test_univers_a_date_passee():
    univers = marche.univers_a_date(DATE_PASSEE)
    date = marche.date_de_valorisation(DATE_PASSEE)
    assert date <= DATE_PASSEE
    assert (univers["Date de valorisation"] == date).all()
    assert (univers["Échéance"] > date).all()
    assert len(univers) > 300 and univers["Rendement"].between(0, 0.3).all()
    assert (univers["Dernière transaction"].dropna() <= date).all()


def test_rapports_passes(contexte_passe):
    _, texte = _lire(pdf.note_quotidienne(contexte_passe, DATE_PASSEE))
    assert "reconstitué" in texte and "11 juin 2025" in texte
    _, texte = _lire(pdf.revue_hebdomadaire(contexte_passe))
    assert "reconstitué" in texte
    positions = pf.demonstration(marche.univers())
    _, texte = _lire(pdf.rapport_risque(positions, "Essai", ctx=contexte_passe))
    assert "Valeur en risque historique" in texte
    contenu = classeur.classeur(contexte_passe, positions, "Essai")
    univers = pd.read_excel(io.BytesIO(contenu), sheet_name="Univers valorisé", header=3)
    assert univers["Échéance"].min() > marche.date_de_valorisation(DATE_PASSEE)


def test_ligne_de_commande_date_passee(tmp_path):
    assert main(["--quotidien", "--date", "2025-06-11", "--sortie", str(tmp_path)]) == 0
    assert [p.name for p in tmp_path.iterdir()] == ["Note_quotidienne_UMOA_2025-06-11.pdf"]
