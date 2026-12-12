# -*- coding: utf-8 -*-
"""Capture d'une page d'umoatitres.org (scripts/capture_page.js, scripts/importer_capture.py), sans réseau.

La structure des captures reprend celle que produit le favori sur une page d'essai (tableaux
avec en-têtes, liens des lignes, définitions). La mise en page réelle du site n'étant pas
documentée, ces tests fixent la lecture par en-têtes et la règle de prudence : une capture
n'écrase jamais une adjudication déjà dans l'historique.
"""
import gzip
import json
from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

import importer_capture as cap
import importer_releve
import scrape_calendrier_emissions as calendrier
import scrape_emissions_primaire as primaire
import utils

ENTETES = ["Pays", "Date de l'opération", "Instrument", "ISIN", "Échéance",
           "Montant mis en adjudication (millions FCFA)", "Montant des soumissions", "Montant retenu",
           "Taux marginal", "Taux moyen pondéré", "Rendement moyen pondéré"]


def _ligne(cellules, liens=()):
    return {"cellules": list(cellules), "liens": list(liens), "masquee": False}


def capture(tableaux, definitions=(), url="https://umoatitres.org/emissions/", quand=None):
    quand = quand or datetime.now(timezone.utc)
    return {
        "format": "umoa-capture", "version": 1, "capture_le": quand.isoformat(),
        "page": {"url": url, "titre": "Émissions | UMOA-Titres", "h1": "Résultats", "langue": "fr"},
        "navigateur": "test", "pagination": False,
        "empreinte": {"tableaux": len(tableaux), "lignes": sum(len(t["lignes"]) for t in tableaux),
                      "cellules": 0, "definitions": len(definitions)},
        "tableaux": list(tableaux), "definitions": list(definitions), "texte": "",
    }


def ecrire(tmp_path, contenu, nom="umoa_capture_2026-12-12_101500_emissions.json.gz"):
    chemin = tmp_path / nom
    chemin.write_bytes(gzip.compress(json.dumps(contenu).encode("utf-8")))
    return chemin


@pytest.fixture
def isole(tmp_path, monkeypatch):
    base = tmp_path / "umoa_titres"
    monkeypatch.setattr(primaire, "DOSSIER", base / "emissions_primaire")
    monkeypatch.setattr(primaire, "FICHIER_CSV", base / "emissions_primaire/emissions_primaire.csv")
    monkeypatch.setattr(calendrier, "DOSSIER", base / "calendrier_emissions")
    monkeypatch.setattr(calendrier, "DOSSIER_PRIMAIRE", base / "emissions_primaire")
    monkeypatch.setattr(calendrier, "FICHIER_CSV", base / "calendrier_emissions/calendrier_emissions.csv")
    monkeypatch.setattr(cap, "ARCHIVE", base / "captures_pages")
    monkeypatch.setattr(cap, "JOURNAL", tmp_path / "sources_conformite.json")
    # Historique : une adjudication complète du Sénégal le 20/11/2026.
    historique = pd.DataFrame([{c: None for c in primaire.ORDRE}])
    historique = historique.assign(**{
        "Pays": "Sénégal", "Émetteur": "Sénégal", "Type d'émission": "Simple", "Instrument": "OAT",
        "Date de l'opération": "2026-11-20", "ISIN": "SN0000001111",
        "Montant (millions FCFA)": 50000.0, "Montant retenu (millions FCFA)": 52000.0,
        "Prix marginal": 9950.0, "Rendement moyen pondéré (%)": 6.5, "État": "réalisée",
        "Taux d'intérêt multiple": False, "Opération": "Sénégal 20/11/2026"})
    primaire.FICHIER_CSV.parent.mkdir(parents=True)
    historique.to_csv(primaire.FICHIER_CSV, index=False)
    return base


# ------------------------------------------------------------------------- conversions
@pytest.mark.parametrize("texte, attendu", [
    ("20/11/2026", 20261120), ("20-11-26", 20261120), ("2026-11-20", 20261120),
    ("Vendredi 20 novembre 2026", 20261120), ("1er déc. 2026", 20261201), ("bientôt", None),
])
def test_dates(texte, attendu):
    assert cap.date_ref(texte) == attendu


@pytest.mark.parametrize("texte, entete, attendu", [
    ("50 000", "Montant (millions FCFA)", 50000.0),
    ("71 250,5", "Montant des soumissions", 71250.5),
    ("100 milliards", "Montant", 100000.0),
    ("25 000 000 000 FCFA", "Montant", 25000.0),
])
def test_montants_en_millions(texte, entete, attendu):
    assert cap.montant_millions(texte, entete) == pytest.approx(attendu)


def test_nombres_et_maturites():
    assert cap.nombre_fr("6,35 %") == pytest.approx(6.35)
    assert cap.nombre_fr("1.234,5") == pytest.approx(1234.5)
    assert cap.maturite_mois("5 ans") == 60 and cap.maturite_mois("364 jours") == 12
    assert cap.instrument("Obligations du Trésor") == "OAT" and cap.instrument("Bons") == "BAT"


@pytest.mark.parametrize("entete, cle", [
    ("Taux moyen pondéré", "tmp"), ("Rendement moyen pondéré (%)", "rmp"), ("Taux marginal", "tm"),
    ("Montant retenu", "mr"), ("Montant des soumissions", "ms"), ("Montant mis en adjudication", "mt"),
    ("Code ISIN", "isin"), ("Date de valeur", "dat"), ("Échéance", "ech"), ("Date", "ref"),
    ("Taux d'intérêt", "tx"), ("Émetteur", "pays"), ("Statut", "eta"), ("Colonne inconnue", ""),
])
def test_en_tetes_reconnus(entete, cle):
    assert cap.champ(entete) == cle


# ------------------------------------------------------------------------------ import
def test_capture_ajoute_sans_ecraser(isole, tmp_path):
    futur = (datetime.now() + timedelta(days=7)).strftime("%d/%m/%Y")
    contenu = capture([
        {"titre": "Émissions réalisées", "entetes": ENTETES, "lignes": [
            # Déjà à l'historique, avec moins de colonnes : gardée telle quelle.
            _ligne(["Sénégal", "20/11/2026", "OAT", "SN0000001111", "", "50 000", "", "1", "", "", ""]),
            _ligne(["Sénégal", "27/11/2026", "OAT", "SN0000009999", "27/11/2031", "50 000",
                    "71 250,5", "55 000", "6,40 %", "6,35 %", "6,52 %"],
                   ["https://umoatitres.org/emission/senegal-emission-oat-27-11-2026/"]),
        ]},
        {"titre": "Émissions à venir", "entetes": ["Date", "Émetteur", "Instrument", "Montant", "Statut"],
         "lignes": [_ligne([futur, "Côte d'Ivoire", "Obligations du Trésor", "100 milliards", "À venir"])]},
    ])
    ajouts = cap.importer(ecrire(tmp_path, contenu))
    assert ajouts == {"passe": 1, "calendrier": 1}

    df = pd.read_csv(primaire.FICHIER_CSV, dtype={"ISIN": str})
    ancienne = df[df["ISIN"] == "SN0000001111"].iloc[0]
    assert ancienne["Montant retenu (millions FCFA)"] == 52000 and ancienne["Prix marginal"] == 9950
    nouvelle = df[df["ISIN"] == "SN0000009999"].iloc[0]
    assert nouvelle["Date de l'opération"] == "2026-11-27" and nouvelle["Émetteur"] == "Sénégal"
    assert nouvelle["Montant retenu (millions FCFA)"] == 55000
    assert nouvelle["Rendement moyen pondéré (%)"] == pytest.approx(6.52)
    assert nouvelle["Lien"].endswith("/senegal-emission-oat-27-11-2026/")

    agenda = pd.read_csv(calendrier.FICHIER_CSV)
    assert (agenda["Pays"] == "Côte d'Ivoire").sum() == 1 and agenda["Statut"].iloc[0] == "À venir"
    a_venir = pd.read_csv(calendrier.DOSSIER_PRIMAIRE / "emissions_a_venir.csv")
    assert a_venir["Montant (millions FCFA)"].iloc[0] == 100000

    assert len(list(cap.ARCHIVE.glob("*.json.gz"))) == 1
    journal = json.loads(cap.JOURNAL.read_text(encoding="utf-8"))[utils.CLE_CAPTURE_PAGE]
    assert journal["requetes_derniere_execution"] == 0 and "passe" in journal["flux_releves"]


def test_fiche_d_emission_en_colonnes(isole, tmp_path):
    """Fiche d'une émission simultanée : libellés en première colonne, un titre par colonne."""
    contenu = capture(
        [{"titre": "Résultats", "entetes": ["", "Titre 1", "Titre 2"], "lignes": [
            _ligne(["ISIN", "ML0000002222", "ML0000003333"]),
            _ligne(["Échéance", "04/12/2027", "04/12/2031"]),
            _ligne(["Montant retenu", "20 000", "35 000"]),
            _ligne(["Rendement moyen pondéré", "6,10 %", "6,80 %"]),
        ]}],
        definitions=[{"terme": "Émetteur", "valeur": "Mali"},
                     {"terme": "Date de l'opération", "valeur": "04/12/2026"}],
        url="https://umoatitres.org/emission/mali-emission-simultanee-04-12-2026/")
    assert cap.importer(ecrire(tmp_path, contenu))["passe"] == 2
    df = pd.read_csv(primaire.FICHIER_CSV, dtype={"ISIN": str})
    mali = df[df["Pays"] == "Mali"].sort_values("ISIN")
    assert list(mali["ISIN"]) == ["ML0000002222", "ML0000003333"]
    assert set(mali["Date de l'opération"]) == {"2026-12-04"}
    assert mali["Lien"].str.endswith("04-12-2026/").all()


def test_page_non_reconnue_archivee_sans_erreur(isole, tmp_path):
    contenu = capture([{"titre": "Actualités", "entetes": ["Titre", "Résumé"],
                        "lignes": [_ligne(["Séminaire", "Les SVT réunis à Dakar"])]}])
    avant = primaire.FICHIER_CSV.read_bytes()
    assert cap.importer(ecrire(tmp_path, contenu)) == {"passe": 0, "calendrier": 0}
    assert primaire.FICHIER_CSV.read_bytes() == avant
    assert len(list(cap.ARCHIVE.glob("*.json.gz"))) == 1


def test_capture_alteree_ou_hors_site(tmp_path):
    contenu = capture([{"titre": "x", "entetes": ENTETES, "lignes": [_ligne(["a"])]}])
    contenu["empreinte"]["lignes"] = 5
    with pytest.raises(cap.CaptureInvalide, match="empreinte"):
        cap.lire_capture(ecrire(tmp_path, contenu))
    autre = capture([], url="https://exemple.org/umoatitres.org/")
    with pytest.raises(cap.CaptureInvalide, match="hors d'umoatitres"):
        cap.lire_capture(ecrire(tmp_path, autre, "autre.json.gz"))


def test_point_d_entree_commun(isole, tmp_path):
    contenu = capture([{"titre": "Émissions réalisées", "entetes": ENTETES, "lignes": [
        _ligne(["Togo", "02/12/2026", "BAT", "TG0000004444", "01/12/2027", "25 000",
                "40 000", "27 500", "5,90 %", "5,80 %", "5,95 %"])]}])
    assert importer_releve.main([str(ecrire(tmp_path, contenu)), "--sans-agregations"]) == 0
    df = pd.read_csv(primaire.FICHIER_CSV, dtype={"ISIN": str})
    assert "TG0000004444" in set(df["ISIN"])


def test_capture_recente_couvre_la_collecte(tmp_path, monkeypatch):
    monkeypatch.setattr(utils, "DATA", tmp_path)
    il_y_a = (datetime.now(timezone.utc) - timedelta(days=3)).isoformat()
    (tmp_path / "sources_conformite.json").write_text(json.dumps(
        {utils.CLE_CAPTURE_PAGE: {"releve_le": il_y_a, "flux_releves": ["passe"]}}), encoding="utf-8")
    assert utils.releve_navigateur_recent(flux=("passe",))[1] == "relevé"
    assert utils.releve_navigateur_recent(flux=("courbes",)) is None


def test_adresse_du_favori_de_capture():
    adresse = importer_releve.bookmarklet(importer_releve.SCRIPT_CAPTURE)
    assert adresse.startswith("javascript:") and "umoa-capture" in adresse
    assert "fetch" not in adresse and "wp-json" not in adresse.replace("wp-json%2F", "wp-json/")


# ---------------------------------------------- page Émissions du site refondu (12/12/2026)
def _capture_emissions():
    entetes = ["", "Émetteur", "Instrument", "Date de l'opération", "Date de valeur", "Échéance",
               "Maturité (mois)", "Montant (millions de FCFA)", "Montant soumis (millions de FCFA)", ""]
    def ligne(*c):
        return {"cellules": ["", *c, "Plus d'infos"]}
    realisees = {"titre": "{title}", "entetes": entetes, "lignes": [
        ligne("SénégalES (Titre 3)", "OAT", "04/12/2026", "07/12/2026", "07/12/2031", "60", "70 000", "32 481,67"),
        ligne("SénégalES (Titre 1)", "BAT", "04/12/2026", "07/12/2026", "08/12/2026", "0,07", "-8 000", "-5 000"),
        ligne("Niger", "OAT", "07/12/2026", "08/12/2026", "08/12/2031", "60", "80 000", "87 399,23"),
    ]}
    planifiees = {"titre": "{title}", "entetes": entetes, "lignes": [
        ligne("Côte d’Ivoire", "—", "29/12/2026", "30/12/2026", "—", "—", "75 000", "—"),
        ligne("Togo", "—", "13/11/2026", "16/11/2026", "—", "—", "25 000", "—"),
        ligne("Niger", "OAT", "07/12/2026", "08/12/2026", "08/12/2031", "60", "80 000", "87 399,23"),
    ]}
    return {"format": "umoa-capture", "version": 1, "capture_le": "2026-12-12T19:02:55Z",
            "page": {"url": "https://umoatitres.org/emissions/", "titre": "Émissions", "h1": "Émissions"},
            "tableaux": [realisees, planifiees], "definitions": []}


def test_page_emissions_pastille_rachat_planifiee_et_doublons():
    import importer_capture
    flux, notes = importer_capture.extraire(_capture_emissions())
    passe = flux["passe"]
    assert len(passe) == 3                                   # la ligne répétée n'est lue qu'une fois
    senegal = passe[0]
    assert senegal["pays"] == "Sénégal" and senegal["tl"] == "ES (Titre 3)" and senegal["eta"] == "réalisée"
    rachat = passe[1]
    assert rachat["mt"] == -8000 and rachat["pre"] == "Rachat simultané"
    assert [r["pays"] for r in flux["planifiee"]] == ["Côte d’Ivoire"]   # passée sans résultat : écartée
    assert not flux["avenir"] and any("déjà lues" in n for n in notes)
