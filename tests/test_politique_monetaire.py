# -*- coding: utf-8 -*-
"""Politique monétaire de la BCEAO : extraction des communiqués, série des taux, analyse.

Les phrases d'essai reprennent les tournures réelles des communiqués du Comité de Politique
Monétaire, d'une époque à l'autre ; aucun accès réseau. Le dernier bloc vérifie des points
de repère sur les données archivées dans le dépôt.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))
sys.path.insert(0, str(RACINE / "scripts"))

from traitements import politique_monetaire as pm  # noqa: E402

# --------------------------------------------------------------------------
# Extraction
# --------------------------------------------------------------------------
MAINTIEN_RECENT = (
    "Le Comité de Politique Monétaire (CPM) de la Banque Centrale des États de l'Afrique de "
    "l'Ouest (BCEAO) a décidé, à l’issue de sa réunion tenue le 9 septembre 2026, de maintenir "
    "le principal taux directeur auquel la Banque Centrale prête ses ressources aux banques à "
    "3,00%, ainsi que le taux d’intérêt sur le guichet de prêt marginal à 5,00%, niveaux en "
    "vigueur depuis le 16 mars 2026. Le Comité a également décidé de maintenir à 3,00%, le "
    "coefficient des réserves obligatoires applicable aux établissements assujettis.")
TAUX_AVANT_LE_NOM = (
    "Le Comité a décidé, à l’issue de sa réunion tenue le 17 septembre 2025, de maintenir à "
    "3,25% le principal taux directeur auquel la Banque Centrale prête ses ressources aux "
    "banques et à 5,25% le taux d’intérêt sur le guichet de prêt marginal, niveaux en vigueur "
    "depuis le 16 juin 2025. Le Comité a également décidé de laisser inchangé à 3,0%, le "
    "coefficient des réserves obligatoires applicable aux banques de l’Union.")
BAISSE_RECENTE = (
    "Le Comité de Politique Monétaire de la Banque Centrale des États de l'Afrique de l'Ouest "
    "a décidé, à l’issue de sa réunion tenue le 4 mars 2026, de baisser de 25 points de base "
    "les taux directeurs de la Banque Centrale, à compter du 16 mars 2026. Ainsi, le principal "
    "taux directeur auquel la Banque Centrale prête ses ressources aux banques passe de 3,25% "
    "à 3,00%, et le taux d’intérêt sur le guichet de prêt marginal de 5,25% à 5,00%.")
RESPECTIVEMENT_FIXES = (
    "Le Comité de Politique Monétaire a décidé de maintenir inchangés les taux directeurs de "
    "la BCEAO. Ainsi, le taux minimum de soumission aux opérations d'open market et le taux "
    "des opérations sur le guichet de prêt marginal restent respectivement fixés à 3,25% et "
    "4,25%. Par ailleurs, le Comité a décidé de maintenir le coefficient des réserves "
    "obligatoires à 7,0%.")
RESPECTIVEMENT_PASSENT = (
    "Le Comité a décidé de baisser de 25 points de base le taux d'intérêt minimum de "
    "soumission aux opérations d'appels d'offres d'injection de liquidité et le taux "
    "d'intérêt du guichet de prêt marginal, qui passent respectivement de 3,25% à 3,00% et "
    "de 4,25% à 4,00%, à compter du 18 juin 2012.")


#: Communiqué du 2 décembre 2026 : le taux directeur n'est plus nommé « principal taux directeur ».
TAUX_AUQUEL_LA_BANQUE_PRETE = (
    "Le Comité de Politique Monétaire a décidé, à l'issue de sa réunion tenue le 2 décembre 2026, "
    "de maintenir inchangés ses taux directeurs. Ainsi, le principal taux auquel la Banque Centrale "
    "prête ses ressources aux banques demeure fixé à 3,00%, tandis que celui du guichet de prêt "
    "marginal reste à 5,00%. Ces taux sont en vigueur depuis le 16 mars 2026. Le Comité a également "
    "décidé de maintenir à 3,00%, le coefficient des réserves obligatoires.")


@pytest.mark.parametrize("texte, directeur, guichet, reserves, sens", [
    (TAUX_AUQUEL_LA_BANQUE_PRETE, 0.03, 0.05, 0.03, pm.MAINTIEN),
    (MAINTIEN_RECENT, 0.03, 0.05, 0.03, pm.MAINTIEN),
    (TAUX_AVANT_LE_NOM, 0.0325, 0.0525, 0.03, pm.MAINTIEN),
    (BAISSE_RECENTE, 0.03, 0.05, np.nan, pm.BAISSE),
    (RESPECTIVEMENT_FIXES, 0.0325, 0.0425, 0.07, pm.MAINTIEN),
    (RESPECTIVEMENT_PASSENT, 0.03, 0.04, np.nan, pm.BAISSE),
])
def test_extraction_des_taux(texte, directeur, guichet, reserves, sens):
    decision = pm.extraire_decision(texte)
    assert decision["Taux directeur"] == pytest.approx(directeur)
    assert decision["Guichet de prêt marginal"] == pytest.approx(guichet)
    if np.isnan(reserves):
        assert np.isnan(decision["Réserves obligatoires"])
    else:
        assert decision["Réserves obligatoires"] == pytest.approx(reserves)
    assert decision["Décision"] == sens


def test_dates_lues():
    assert pm.extraire_decision(BAISSE_RECENTE)["Date d'effet annoncée"] == \
        pd.Timestamp("2026-03-16")
    assert pm.extraire_decision(MAINTIEN_RECENT)["En vigueur depuis"] == \
        pd.Timestamp("2026-03-16")
    assert pm.lire_date("tenue à Dakar le 1er mars 2017") == pd.Timestamp("2017-03-01")
    # Le titre l'emporte : il donne la date de la réunion, pas celle de la publication.
    assert pm.date_reunion("28 Septembre 2020 Communiqué de presse de la réunion du Comité de "
                           "Politique Monétaire du 21 septembre 2020") == \
        pd.Timestamp("2020-09-21")
    assert pm.date_reunion("Réunion ordinaire", "a tenu, le lundi 22 juin 2020, sa deuxième "
                           "réunion") == pd.Timestamp("2020-06-22")


def _communiques(*lignes):
    return pd.DataFrame([{"Date de réunion": pd.NaT, "Date de publication": pd.NaT,
                          "Titre": titre, "Lien": f"https://exemple/{i}", "Texte": texte}
                         for i, (titre, texte) in enumerate(lignes)])


def test_construire_decisions():
    hausse = ("Le Comité a décidé de relever de 25 points de base les taux directeurs de la "
              "Banque Centrale, à compter du 16 septembre 2023. Ainsi, le principal taux "
              "directeur auquel la Banque Centrale prête ses ressources aux banques passe de "
              "3,00% à 3,25%.")
    annonce = ("La BCEAO organise la première réunion de son Comité de Politique Monétaire le "
               "mercredi 6 mars 2024. Les décisions seront annoncées au public.")
    cadre = pm.construire_decisions(_communiques(
        ("Réunion du Comité de Politique Monétaire tenue le 7 juin 2023",
         "Le Comité a décidé de maintenir le principal taux directeur à 3,00% et le taux "
         "d'intérêt sur le guichet de prêt marginal à 5,00%."),
        ("Réunion du Comité de Politique Monétaire tenue le 6 septembre 2023", hausse),
        ("Réunion du Comité de Politique Monétaire, le 4 mars 2024", annonce),
        ("Réunion du Comité de Politique Monétaire tenue le 6 mars 2024",
         "Le Comité a décidé de maintenir à 3,50% le principal taux directeur et à 5,50% le "
         "taux d'intérêt sur le guichet de prêt marginal.")))
    # L'annonce, sans taux et suivie d'un compte rendu deux jours après, est écartée.
    assert list(cadre["Date de réunion"]) == [pd.Timestamp("2023-06-07"),
                                              pd.Timestamp("2023-09-06"),
                                              pd.Timestamp("2024-03-06")]
    hausse_ = cadre.iloc[1]
    assert hausse_["Décision"] == pm.HAUSSE and hausse_["Variation (pb)"] == 25
    assert hausse_["Date d'effet"] == pd.Timestamp("2023-09-16")
    # Guichet non cité : l'écart de 200 pb au taux directeur est reconduit, et signalé.
    assert hausse_["Guichet de prêt marginal"] == pytest.approx(0.0525)
    assert bool(hausse_["Guichet déduit"])
    # Le taux mesuré prime sur le verbe : 3,25 % → 3,50 % est une hausse, même « maintenue ».
    assert cadre.iloc[2]["Décision"] == pm.HAUSSE
    assert pd.isna(cadre.iloc[0]["Date d'effet"])


def test_serie_en_escalier():
    cadre = pd.DataFrame({
        "Date de réunion": pd.to_datetime(["2022-03-02", "2022-06-01", "2022-09-14"]),
        "Taux directeur": [0.02, 0.0225, 0.025],
        "Date d'effet": pd.to_datetime([None, "2022-06-16", "2022-09-16"])})
    serie = pm.serie_taux_directeur(cadre, "2022-12-31")
    assert serie["2022-06-15"] == pytest.approx(0.02)
    assert serie["2022-06-16"] == pytest.approx(0.0225)
    assert serie.index.max() == pd.Timestamp("2022-12-31")
    assert pm.taux_a_date("2022-10-01", cadre) == pytest.approx(0.025)


# --------------------------------------------------------------------------
# Scraper (sans réseau)
# --------------------------------------------------------------------------
def test_lecture_des_pages():
    import scrape_politique_monetaire as scraper
    liste = """<div class="views-row"><span>le 09 Septembre 2026</span>
      <a href="/fr/communique-presse/communique-cpm-19">Communiqué de presse de la réunion
      ordinaire du Comité de Politique Monétaire de la BCEAO tenue le 9 septembre 2026</a></div>
      <div class="views-row"><a href="/fr/evenement/reunion">Réunion du Comité</a></div>"""
    items = scraper.lire_liste(liste)
    assert len(items) == 1 and items[0]["Lien"].startswith("https://www.bceao.int/fr/")
    assert items[0]["Date de publication"] == pd.Timestamp("2026-09-09")
    assert scraper.est_communique_cpm(items[0]["Titre"])
    assert not scraper.est_communique_cpm(
        "Communiqué de la BCEAO relatif à la réunion du Comité de Politique Monétaire du 11 "
        "septembre 2024")
    page = ("<html><body><nav>Menu Taux directeurs 3,5 %</nav><article><p>"
            + MAINTIEN_RECENT + "</p></article><footer>Contact</footer></body></html>")
    assert scraper.lire_communique(page).startswith("Le Comité de Politique Monétaire")


# --------------------------------------------------------------------------
# Données du dépôt
# --------------------------------------------------------------------------
@pytest.fixture(scope="module")
def decisions():
    cadre = pm.decisions()
    if cadre.empty:
        pytest.skip("data/_bi/politique_monetaire.csv absent")
    return cadre


def test_reperes_historiques(decisions):
    assert decisions["Date de réunion"].min() <= pd.Timestamp("2010-12-31")
    assert decisions["Taux directeur"].notna().all()
    assert decisions["Taux directeur"].between(0.01, 0.06).all()
    ecart = decisions["Guichet de prêt marginal"] - decisions["Taux directeur"]
    assert ecart.between(0.0099, 0.0201).all()
    covid = decisions[decisions["Date de réunion"] == pd.Timestamp("2020-06-22")].iloc[0]
    assert covid["Décision"] == pm.BAISSE and covid["Taux directeur"] == pytest.approx(0.02)
    assert covid["Date d'effet"] == pd.Timestamp("2020-06-24")
    hausses = decisions[(decisions["Décision"] == pm.HAUSSE)
                        & decisions["Date de réunion"].between("2022-01-01", "2023-12-31")]
    assert len(hausses) == 6 and hausses["Variation (pb)"].sum() == 150


def test_analyse_d_impact(decisions):
    from plateforme.moteur import politique_monetaire as pmo
    etude = pmo.etude_evenements()
    assert not etude.empty
    assert (etude["Courbe avant"] < etude["Date de réunion"]).all()
    assert (etude["Courbe après"] >= etude["Date de réunion"]
            + pd.to_timedelta(etude["Jours"], unit="D")).all()
    table = pmo.transmission(etude)
    bloc = table[table["Horizon"] == "4 semaines"]
    assert len(bloc) == 8 and bloc["Transmission"].notna().all()
    scenario = pmo.scenario_decision(100, table, "4 semaines")
    chocs = pmo.chocs_scenario(scenario)
    assert chocs.loc[1.0] == pytest.approx(
        bloc.set_index("Maturité").loc[1.0, "Transmission"] * 100)
    situation = pmo.situation(decisions)
    assert situation["Taux directeur"] == pytest.approx(decisions["Taux directeur"].iloc[-1])
    niveaux = pmo.niveaux()
    assert {"Taux directeur", "Zone 1 an", "Zone 5 ans"} <= set(niveaux.columns)
    assert "zone à un an" in pmo.lire_primes(pmo.primes_sur_directeur(niveaux))
