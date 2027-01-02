# -*- coding: utf-8 -*-
"""Collecte UMOA-Titres après la refonte du site (API JSON), sans réseau.

Les fixtures de ``tests/fixtures/umoa_api/`` reprennent la structure des réponses
de ``umoatitres.org`` relevée le 24/11/2026 : fichier des courbes de taux et
API ``/wp-json/uemoa/v1/emissions`` (statuts passe, avenir, planifiee).
"""
import json
from pathlib import Path

import pandas as pd
import pytest
import requests

import conformite
import preparer_donnees_bi as bi
import scrape_calendrier_emissions as calendrier
import scrape_courbes_taux as courbes
import scrape_emissions_primaire as primaire
import umoa_api

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "umoa_api"


def fixture(nom: str):
    return json.loads((FIXTURES / nom).read_text(encoding="utf-8"))


class Reponse:
    def __init__(self, url, donnees=None, statut=200, texte=None):
        self.url, self.status_code, self._donnees = url, statut, donnees
        self.text = texte if texte is not None else json.dumps(donnees)

    def json(self):
        return json.loads(self.text)

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}", response=self)


class FausseSession:
    """Répond aux URL de l'API à partir des fixtures ; ``reponses`` force une suite de statuts."""

    def __init__(self, reponses=None):
        self.appels, self.reponses = [], list(reponses or [])

    def get(self, url, params=None, timeout=None):
        self.appels.append((url, dict(params or {})))
        if self.reponses:
            statut = self.reponses.pop(0)
            if statut != 200:
                return Reponse(url, statut=statut, texte="")
        if url == umoa_api.URL_COURBES:
            return Reponse(url, fixture("courbes-taux.json"))
        if url == umoa_api.URL_EMISSIONS:
            return Reponse(url, fixture(f"emissions-{params['status']}.json"))
        return Reponse(url, statut=404, texte="")


@pytest.fixture(autouse=True)
def sans_attente(monkeypatch):
    monkeypatch.setattr(umoa_api, "PAUSES_503", (0, 0))


# ------------------------------------------------------------------ conversions
def test_conversions_elementaires():
    assert umoa_api.nombre("4.2906") == pytest.approx(4.2906)
    assert umoa_api.nombre("50 000") == 50000
    assert umoa_api.nombre("6,3") == pytest.approx(6.3)
    assert pd.isna(umoa_api.nombre("multiple")) and pd.isna(umoa_api.nombre(None))
    assert umoa_api.date_aaaammjj(20261120) == "2026-11-20"
    assert umoa_api.date_aaaammjj("20291123") == "2029-11-23"
    assert umoa_api.date_aaaammjj(None) == "" and umoa_api.date_aaaammjj("2026") == ""
    assert umoa_api.maturite_en_mois("3 mois") == 3
    assert umoa_api.maturite_en_mois("1 an") == 12
    assert umoa_api.maturite_en_mois("10 ans") == 120
    assert umoa_api.type_et_numero("ES (Titre 2)") == ("ES", 2)
    assert umoa_api.type_et_numero(None) == ("Simple", None)
    assert umoa_api.nom_pays("cote-divoire", {"cote-divoire": "Côte d’Ivoire"}) == (
        "Côte d'Ivoire", "Côte d’Ivoire")
    assert umoa_api.nom_pays("guinee-bissau")[0] == "Guinée-Bissau"


def test_slug_identique_ancien_et_nouveau_site():
    ancien = "https://www.umoatitres.org/fr/emission/emission-du-tresor-du-mali-du-22-05-2025/"
    nouveau = "https://umoatitres.org/emission/emission-du-tresor-du-mali-du-22-05-2025"
    assert umoa_api.slug_fiche(ancien) == umoa_api.slug_fiche(nouveau)
    assert umoa_api.slug_fiche(None) == ""


def test_lignes_emissions_colonnes_historiques():
    df = umoa_api.lignes_emissions(fixture("emissions-passe.json"))
    assert list(df.columns) == [c for c in primaire.ORDRE]
    oat = df[df["ISIN"] == "SN0000005562"].iloc[0]
    assert oat["Pays"] == "Sénégal" and oat["Instrument"] == "OAT"
    assert (oat["Type d'émission"], oat["Titre n°"]) == ("ES", 2)
    assert oat["Date de l'opération"] == "2026-11-20" and oat["Échéance"] == "2029-11-23"
    assert oat["Maturité (mois)"] == 36
    assert oat["Montant (millions FCFA)"] == 50000
    assert oat["Montant soumis (millions FCFA)"] == pytest.approx(47506.01)
    assert oat["Montant retenu (millions FCFA)"] == 31770
    assert oat["Taux d'intérêt (%)"] == pytest.approx(6.3)          # reste en %
    assert oat["Prix moyen pondéré"] == pytest.approx(9754.94)
    assert oat["Rendement moyen pondéré (%)"] == pytest.approx(7.24)
    assert oat["Opération"] == "ES - Sénégal 20/11/2026"
    multiple = df[df["Taux d'intérêt multiple"]]
    assert len(multiple) == 1 and pd.isna(multiple["Taux d'intérêt (%)"].iloc[0])
    annulee = df[df["Pays"] == "Guinée-Bissau"].iloc[0]
    assert annulee["Type d'émission"] == "Simple" and annulee["État"] == "annulée"
    assert annulee["Opération"] == "Guinée-Bissau 05/11/2026"


def test_etat_a_venir_devient_annoncee():
    df = umoa_api.lignes_emissions(fixture("emissions-avenir.json"))
    assert set(df["État"]) == {"annoncée"}


def test_lignes_courbes_en_decimal():
    df = umoa_api.lignes_courbes(fixture("courbes-taux.json"))
    assert df["Pays"].nunique() == 8 and df["Date"].nunique() == 3
    point = df[(df["Pays"] == "Bénin") & (df["Date"] == "2026-11-20") & (df["Maturite"] == "1 mois")]
    assert point["Taux_zero_coupon"].iloc[0] == pytest.approx(0.042906)
    assert point["Taux_apres_lissage"].iloc[0] == pytest.approx(0.044906)
    assert point["Maturite_annees"].iloc[0] == pytest.approx(1 / 12)
    assert set(df["Pays"]) >= {"Côte d'Ivoire", "Guinée-Bissau"}


# ----------------------------------------------------------------------- réseau
def test_reprise_sur_503_puis_succes():
    session = FausseSession(reponses=[503, 503])
    donnees = umoa_api.emissions_brutes(session, "avenir")
    assert len(donnees["rows"]) == 3 and len(session.appels) == 3
    assert session.appels[0][1] == {"status": "avenir", "post_id": 374}


def test_503_persistant_remonte_une_erreur():
    with pytest.raises(requests.HTTPError):
        umoa_api.emissions_brutes(FausseSession(reponses=[503, 503, 503]), "passe")


def test_refus_robots_non_reessaye():
    class Interdite:
        appels = 0

        def get(self, *a, **k):
            Interdite.appels += 1
            raise conformite.InterditParRobots("interdit")

    with pytest.raises(conformite.InterditParRobots):
        umoa_api.emissions_brutes(Interdite(), "passe")
    assert Interdite.appels == 1


def test_refus_403_non_reessaye():
    session = FausseSession(reponses=[403])
    with pytest.raises(requests.HTTPError):
        umoa_api.emissions_brutes(session, "passe")
    assert len(session.appels) == 1


def test_reponse_html_signalee():
    class Html:
        def get(self, url, **k):
            return Reponse(url, texte="<html>challenge</html>")

    with pytest.raises(ValueError, match="non JSON"):
        umoa_api.courbes_brutes(Html())


def test_courbes_point_de_secours():
    class Secours(FausseSession):
        def get(self, url, params=None, timeout=None):
            if url == umoa_api.URL_COURBES:
                return Reponse(url, statut=404, texte="")
            if url == umoa_api.URL_COURBES_SECOURS:
                return Reponse(url, fixture("courbes-taux.json"))
            return super().get(url, params, timeout)

    assert len(umoa_api.courbes_brutes(Secours())) == 3


def test_urls_sans_www_ni_prefixe_fr():
    for url in (umoa_api.URL_COURBES, umoa_api.URL_COURBES_SECOURS, umoa_api.URL_EMISSIONS):
        assert url.startswith("https://umoatitres.org/") and "/fr/" not in url


# ------------------------------------------------------------------------ fusion
def test_fusion_par_groupe_ne_perd_rien():
    ancien = pd.DataFrame({
        "ISIN": ["SN1", "SN1", "SN2", ""],
        "Date de l'opération": ["2026-04-10", "2026-04-10", "2020-01-01", "2019-05-05"],
        "Précisions": ["Echange", "", "", ""],
        "Pays": ["Sénégal"] * 4,
        "Lien": ["a", "a", "b", "c"],
        "Montant retenu (millions FCFA)": [1.0, 2.0, 3.0, 4.0],
    })
    # La source corrige le groupe SN1 (deux lignes : émission + échange) et ajoute SN3.
    nouveau = pd.DataFrame({
        "ISIN": ["SN1", "SN1", "SN3", "SN3"],
        "Date de l'opération": ["2026-04-10", "2026-04-10", "2026-11-20", "2026-11-20"],
        "Précisions": ["Echange", "", "", ""],
        "Pays": ["Sénégal"] * 4,
        "Lien": ["a2", "a2", "d", "d"],
        "Montant retenu (millions FCFA)": [10.0, 20.0, 30.0, 30.0],
    })
    fusion = umoa_api.fusionner(ancien, nouveau, umoa_api.cle_emission, "test")
    # SN3 en double strict : une seule ligne ; SN1 remplacé (2 lignes) ; SN2 et la ligne sans ISIN gardés.
    assert len(fusion) == 5
    assert sorted(fusion.loc[fusion["ISIN"] == "SN1", "Montant retenu (millions FCFA)"]) == [10, 20]
    assert set(fusion["ISIN"]) == {"SN1", "SN2", "SN3", ""}


def test_fusion_courbes_la_source_l_emporte():
    ancien = pd.DataFrame({"Date": pd.to_datetime(["2019-01-18", "2026-11-13"]),
                           "Pays": ["Mali", "Mali"], "Maturite": ["1 an", "1 an"],
                           "Maturite_annees": [1.0, 1.0],
                           "Taux_zero_coupon": [0.05, 0.99], "Taux_apres_lissage": [0.05, 0.99]})
    source = umoa_api.lignes_courbes(fixture("courbes-taux.json"))
    fusion = umoa_api.fusionner(ancien, source, umoa_api.cle_courbe, "courbes")
    assert (fusion["Date"] == "2019-01-18").sum() == 1                       # conservé
    corrige = fusion[(fusion["Date"] == "2026-11-13") & (fusion["Pays"] == "Mali")
                     & (fusion["Maturite"] == "1 an")]
    assert len(corrige) == 1 and corrige["Taux_apres_lissage"].iloc[0] < 0.2  # remplacé


# ------------------------------------------------------------- scrapers complets
@pytest.fixture
def dossiers(tmp_path, monkeypatch):
    base = tmp_path / "umoa_titres"
    monkeypatch.setattr(courbes, "DOSSIER", base / "courbes_taux")
    monkeypatch.setattr(courbes, "FICHIER_CSV", base / "courbes_taux/historique/courbes_taux_historique.csv")
    monkeypatch.setattr(courbes, "FICHIER_XLSX", base / "courbes_taux/historique/courbes_taux_historique.xlsx")
    monkeypatch.setattr(courbes, "FICHIER_BRUT", base / "courbes_taux/fichiers_bruts/courbes-taux.json")
    monkeypatch.setattr(courbes, "MINIMUM_PUBLICATIONS", 1)
    monkeypatch.setattr(primaire, "DOSSIER", base / "emissions_primaire")
    monkeypatch.setattr(primaire, "FICHIER_CSV", base / "emissions_primaire/emissions_primaire.csv")
    monkeypatch.setattr(primaire, "MINIMUM_LIGNES", 1)
    monkeypatch.setattr(calendrier, "DOSSIER", base / "calendrier_emissions")
    monkeypatch.setattr(calendrier, "DOSSIER_PRIMAIRE", base / "emissions_primaire")
    monkeypatch.setattr(calendrier, "FICHIER_CSV", base / "calendrier_emissions/calendrier_emissions.csv")
    for module in (courbes, primaire, calendrier):
        monkeypatch.setattr(module, "session_http", FausseSession)
    return base


def test_scraper_courbes_fusionne_et_archive(dossiers):
    historique = dossiers / "courbes_taux/historique/courbes_taux_historique.csv"
    historique.parent.mkdir(parents=True)
    pd.DataFrame({"Date": ["2019-01-18"], "Pays": ["Mali"], "Maturite": ["1 an"],
                  "Maturite_annees": [1.0], "Taux_zero_coupon": [0.05],
                  "Taux_apres_lissage": [0.051]}).to_csv(historique, index=False)
    brut = dossiers / "courbes_taux/fichiers_bruts"
    brut.mkdir(parents=True)
    (brut / "COURBES-DE-TAUX-2026-11-06.xlsx").write_bytes(b"x")

    courbes.main()
    df = pd.read_csv(historique, parse_dates=["Date"])
    assert df["Date"].min() == pd.Timestamp("2018-12-31")
    assert (df["Date"] == "2019-01-18").sum() == 1
    assert df["Date"].max() == pd.Timestamp("2026-11-20")
    assert df["Taux_apres_lissage"].max() < 0.2
    assert [p.name for p in brut.iterdir()] == ["courbes-taux.json"]


def test_scraper_primaire_garde_l_historique(dossiers):
    chemin = dossiers / "emissions_primaire/emissions_primaire.csv"
    chemin.parent.mkdir(parents=True)
    ancien = pd.DataFrame([{
        "Pays": "Mali", "Émetteur": "Mali", "Type d'émission": "Simple", "Titre n°": None,
        "Instrument": "BAT", "Précisions": None, "Date de l'opération": "2014-01-08",
        "ISIN": "ML0000000001", "Montant retenu (millions FCFA)": 10000,
        "Rendement moyen pondéré (%)": 5.1, "État": "réalisée", "Opération": "Mali 08/01/2014",
        "Lien": "https://www.umoatitres.org/fr/emission/emission-de-bons-du-tresor-du-mali-du-08-01-2014/",
    }, {
        "Pays": "Sénégal", "Émetteur": "Sénégal", "Type d'émission": "ES", "Titre n°": 2,
        "Instrument": "OAT", "Précisions": None, "Date de l'opération": "2026-11-20",
        "ISIN": "SN0000005562", "Montant retenu (millions FCFA)": 1,
        "Rendement moyen pondéré (%)": 1.0, "État": "réalisée", "Opération": "ancien",
        "Lien": "https://www.umoatitres.org/fr/emission/x/",
    }])
    ancien.to_csv(chemin, index=False)

    primaire.main()
    df = pd.read_csv(chemin, dtype={"ISIN": str})
    assert list(df.columns) == primaire.ORDRE
    assert (df["ISIN"] == "ML0000000001").sum() == 1                       # historique gardé
    senegal = df[df["ISIN"] == "SN0000005562"]
    assert len(senegal) == 1 and senegal["Montant retenu (millions FCFA)"].iloc[0] == 31770
    # Émission + rachat du même ISIN le même jour : deux lignes distinctes gardées.
    assert (df["ISIN"] == "CI0000006946").sum() == 2
    assert len(df) == 6
    assert (dossiers / "emissions_primaire/emissions_primaire.xlsx").exists()


def test_scraper_calendrier(dossiers):
    chemin = dossiers / "calendrier_emissions/calendrier_emissions.csv"
    chemin.parent.mkdir(parents=True)
    pd.DataFrame([
        {"Date": "2017-03-01 09:00:00", "Statut": "Passée", "Pays": "Togo",
         "Instrument": "BAT (Bons Assimilables du Trésor)", "Titre": "Emission de Bons du Togo",
         "Lien": "https://www.umoatitres.org/fr/emission/a/", "Identifiant": "1-emission",
         "Derniere_modification": "2017-02-20 10:00:00"},
        {"Date": "2099-01-01 09:00:00", "Statut": "À venir", "Pays": "Mali",
         "Instrument": "Autre", "Titre": "Séance retirée de la source",
         "Lien": "https://www.umoatitres.org/fr/emission/b/", "Identifiant": "2-emission",
         "Derniere_modification": "2026-10-01 10:00:00"},
    ]).to_csv(chemin, index=False)

    calendrier.main()
    df = pd.read_csv(chemin)
    assert list(df.columns) == calendrier.COLONNES
    assert "2017-03-01" in df["Date"].str[:10].tolist()          # passé conservé
    assert "Séance retirée de la source" not in df["Titre"].tolist()
    assert len(df) == 4                                          # historique + 3 opérations
    burkina = df[df["Pays"] == "Burkina Faso"].iloc[0]
    assert burkina["Instrument"] == "Émission simultanée (BAT + OAT)"
    assert burkina["Identifiant"].startswith("emission-simultanee")
    togo = df[(df["Pays"] == "Togo") & (df["Date"].str[:10] == "2026-11-27")]
    assert len(togo) == 1 and togo["Instrument"].iloc[0].startswith("OAT")  # annoncée gagne
    assert len(pd.read_csv(dossiers / "emissions_primaire/emissions_a_venir.csv")) == 3
    assert len(pd.read_csv(dossiers / "emissions_primaire/emissions_planifiees.csv")) == 2
    ics = (dossiers / "calendrier_emissions/calendrier_emissions.ics").read_text(encoding="utf-8")
    assert ics.count("BEGIN:VEVENT") == 4


# ------------------------------------------------------------------- BI retenu
def test_filtre_retenu_sur_lignes_de_l_api():
    df = umoa_api.lignes_emissions(fixture("emissions-passe.json"))
    df.insert(0, "Catégorie", "Passée")
    retenues = bi.filtrer_emissions_retenues(df)
    # Gardées : les deux titres sénégalais et l'émission ivoirienne sans précision ;
    # écartés : le rachat (précision, montant négatif) et l'émission annulée (sans rendement).
    assert sorted(retenues["ISIN"]) == ["CI0000006946", "SN0000005554", "SN0000005562"]
    assert retenues["Premier titre de l'opération"].sum() == 2


# ------------------------------------------------------- titres vides et flux planifiés
def _ligne_api(**champs):
    base = {"pays": "niger", "url": "https://umoatitres.org/emission/x-du-21-05-2026/", "ref": 20260521,
            "dat": 20260522, "ech": 0, "mat": None, "dif": None, "mt": 50000, "ms": None, "mr": None,
            "isin": "", "tx": None, "pm": None, "tm": None, "ppm": None, "tmp": None, "rmp": None,
            "am": "", "pd": None, "eta": "réalisée", "tl": "", "ins": "", "pre": ""}
    base.update(champs)
    return base


def test_titres_vides_ecartes_sans_perdre_d_operation():
    renseigne = _ligne_api(isin="NE0000002748", ins="OAT", ech=20290522, mat=36, ms=10, mr=10,
                           tl="ES (Titre 1)")
    vides = [_ligne_api(tl=f"ES (Titre {k})") for k in range(2, 22)]
    seule = [_ligne_api(url="https://umoatitres.org/emission/y-du-04-06-2026/", ref=20260604,
                        eta="planifiée", tl=f"ES (Titre {k})") for k in range(1, 22)]
    annulee = _ligne_api(url="https://umoatitres.org/emission/z/", ref=20240926, ins="BAT",
                         eta="annulée", tl="ES (Titre 1)")
    df = umoa_api.lignes_emissions({"rows": [renseigne, *vides, *seule, annulee]})
    assert umoa_api.lignes_vides(df).sum() == 41
    garde = umoa_api.ecarter_lignes_vides(df, "test")
    assert len(garde) == 3
    assert garde["ISIN"].tolist()[0] == "NE0000002748"
    fiche_seule = garde[garde["Date de l'opération"] == "2026-06-04"]
    assert len(fiche_seule) == 1 and pd.isna(fiche_seule["Titre n°"].iloc[0])
    assert (garde["État"] == "annulée").sum() == 1          # annulée avec instrument : gardée


def test_flux_planifie_sans_operations_realisees():
    df = umoa_api.lignes_emissions({"rows": [_ligne_api(eta="réalisée", isin="NE1", ins="OAT"),
                                             _ligne_api(eta="planifiée", ref=20261203)]})
    reste = umoa_api.sans_operations_realisees(df, "planifiee")
    assert reste["État"].tolist() == ["planifiée"]


def test_rachat_reconnu_dans_le_calendrier():
    assert calendrier.detecter_instrument("rachat-de-dobligations-du-tresor-du-mali-du-02-09-2026") == "Rachat"
    assert calendrier.detecter_instrument(
        "rachat-et-emission-de-bons-et-dobligations-du-tresor-du-niger-05-02-2026") != "Rachat"
    lignes = umoa_api.lignes_emissions({"rows": [_ligne_api(
        url="https://umoatitres.org/emission/rachat-de-dobligations-du-tresor-du-mali-du-02-09-2026/",
        pays="mali", ins="OAT", isin="ML0000002583", mr=-9050)]})
    assert calendrier.instrument_operation(lignes) == "Rachat"
    assert calendrier.LIBELLES["Rachat"].startswith("Rachat")


def test_calendrier_seance_passee_connue_gardee(dossiers, monkeypatch):
    """Une fiche planifiée périmée ne remplace pas une journée passée déjà à l'historique."""
    chemin = dossiers / "calendrier_emissions/calendrier_emissions.csv"
    chemin.parent.mkdir(parents=True)
    historique = [
        {"Date": "2026-05-21 00:00:00", "Statut": "Passée", "Pays": "Niger", "Instrument": "Autre",
         "Titre": "Emission et rachat du Niger", "Lien": "https://www.umoatitres.org/fr/emission/a/",
         "Identifiant": "a", "Derniere_modification": ""},
        {"Date": "2026-05-21 00:00:00", "Statut": "Passée", "Pays": "Niger",
         "Instrument": "Émission simultanée (BAT + OAT)", "Titre": "Emission simultanée du Niger",
         "Lien": "https://www.umoatitres.org/fr/emission/b/", "Identifiant": "b",
         "Derniere_modification": ""}]
    pd.DataFrame(historique).to_csv(chemin, index=False)
    flux = {"avenir": {"rows": []},
            "planifiee": {"rows": [_ligne_api(eta="planifiée", tl=f"ES (Titre {k})") for k in (1, 2)]}}
    monkeypatch.setattr(umoa_api, "emissions_brutes", lambda session, statut: flux[statut])
    calendrier.main()
    df = pd.read_csv(chemin)
    assert sorted(df["Identifiant"]) == ["a", "b"]


# ------------------------------------------------------------- relevé navigateur
import gzip  # noqa: E402

import importer_releve  # noqa: E402
import utils  # noqa: E402


def _releve(tmp_path, alterer=None, nom="umoa_releve_2026-11-25.json.gz"):
    flux = {"courbes": fixture("courbes-taux.json"), "passe": fixture("emissions-passe.json"),
            "avenir": fixture("emissions-avenir.json"), "planifiee": fixture("emissions-planifiee.json")}
    releve = {"format": "umoa-releve", "version": 1, "releve_le": "2026-11-25T08:58:00.000Z",
              "source": "https://umoatitres.org", "robots": {"statut_http": 200, "regles_agent_etoile": 0},
              "empreinte": importer_releve.empreinte(flux), "flux": flux}
    if alterer:
        alterer(releve)
    chemin = tmp_path / nom
    chemin.write_bytes(gzip.compress(json.dumps(releve).encode("utf-8")))
    return chemin


@pytest.fixture
def import_isole(dossiers, tmp_path, monkeypatch):
    """Importeur branché sur les dossiers temporaires, journal compris."""
    monkeypatch.setattr(umoa_api, "telecharger_json", umoa_api.telecharger_json)   # restauré après
    monkeypatch.setattr(importer_releve, "JOURNAL", tmp_path / "sources_conformite.json")
    monkeypatch.setattr(importer_releve, "dates_en_place", lambda: {"courbes": "2026-11-06",
                                                                    "passe": "2026-11-11"})
    return dossiers


def test_import_releve_complet(import_isole, tmp_path):
    importer_releve.importer(_releve(tmp_path), agregations=False)
    base = import_isole
    courbes_hist = pd.read_csv(base / "courbes_taux/historique/courbes_taux_historique.csv")
    assert courbes_hist["Date"].max()[:10] == "2026-11-20"
    assert len(pd.read_csv(base / "emissions_primaire/emissions_primaire.csv")) > 0
    assert len(pd.read_csv(base / "calendrier_emissions/calendrier_emissions.csv")) > 0
    journal = json.loads((tmp_path / "sources_conformite.json").read_text(encoding="utf-8"))
    entree = journal[utils.CLE_RELEVE_NAVIGATEUR]
    assert entree["releve_le"].startswith("2026-11-25") and entree["urls_refusees"] == []


def test_import_refuse_un_releve_altere(import_isole, tmp_path):
    def tronquer(releve):
        releve["flux"]["passe"]["rows"] = releve["flux"]["passe"]["rows"][:-1]
    with pytest.raises(importer_releve.ReleveInvalide, match="empreinte"):
        importer_releve.importer(_releve(tmp_path, tronquer), agregations=False)


def test_import_refuse_un_releve_ancien(import_isole, tmp_path, monkeypatch):
    monkeypatch.setattr(importer_releve, "dates_en_place", lambda: {"courbes": "2026-12-04",
                                                                    "passe": "2026-12-03"})
    with pytest.raises(importer_releve.ReleveInvalide, match="plus ancien"):
        importer_releve.importer(_releve(tmp_path), agregations=False)
    assert not (import_isole / "courbes_taux").exists()           # rien d'écrit


def test_import_refuse_un_autre_fichier(tmp_path):
    chemin = tmp_path / "autre.json"
    chemin.write_text('{"format": "autre"}', encoding="utf-8")
    with pytest.raises(importer_releve.ReleveInvalide):
        importer_releve.lire_releve(chemin)
    assert importer_releve.main([str(chemin)]) == 2


def test_empreinte_identique_au_navigateur():
    """Règles du navigateur : Number(x) || 0 (texte, vide ou null comptent 0)."""
    flux = {"courbes": [], "avenir": {"rows": []}, "planifiee": {"rows": []},
            "passe": {"rows": [{"mt": "50 000", "mr": None, "ref": 20261124, "isin": "X"},
                               {"mt": 1.005, "mr": "2,50%", "ref": "20261120", "isin": ""}]}}
    passe = importer_releve.empreinte(flux)["passe"]
    assert passe == {"lignes": 2, "isin": 1, "montant": 1.0, "montant_retenu": 0.0,
                     "derniere_operation": 20261124}


def test_bookmarklet_genere():
    adresse = importer_releve.bookmarklet()
    assert adresse.startswith("javascript:") and "%2F%2A" not in adresse      # sans commentaire
    import shutil
    import subprocess
    import urllib.parse
    if shutil.which("node"):
        code = urllib.parse.unquote(adresse[len("javascript:"):])
        assert subprocess.run(["node", "--check", "-"], input=code.encode(), capture_output=True,
                              ).returncode == 0


def test_collecte_de_nuit_tolere_un_releve_recent(tmp_path, monkeypatch):
    monkeypatch.setattr(utils, "DATA", tmp_path)
    refus = conformite.InterditParRobots("interdit par https://umoatitres.org/robots.txt")
    assert utils.releve_navigateur_recent() is None
    with pytest.raises(SystemExit) as sortie:
        utils.sortie_erreur("scrape_courbes_taux", refus, releve_navigateur=True)
    assert sortie.value.code == 1                                    # pas de relevé : échec

    import datetime as dt
    il_y_a = lambda jours: (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=jours)).isoformat()
    journal = tmp_path / "sources_conformite.json"
    journal.write_text(json.dumps({utils.CLE_RELEVE_NAVIGATEUR: {"releve_le": il_y_a(2)}}), encoding="utf-8")
    with pytest.raises(SystemExit) as sortie:
        utils.sortie_erreur("scrape_courbes_taux", refus, releve_navigateur=True)
    assert sortie.value.code == 0                                    # relevé récent : avertissement
    with pytest.raises(SystemExit) as sortie:
        utils.sortie_erreur("scrape_courbes_taux", ValueError("autre panne"), releve_navigateur=True)
    assert sortie.value.code == 1                                    # autre erreur : échec

    journal.write_text(json.dumps({utils.CLE_RELEVE_NAVIGATEUR: {"releve_le": il_y_a(utils.RELEVE_NAVIGATEUR_VALIDITE_JOURS + 1)}}), encoding="utf-8")
    with pytest.raises(SystemExit) as sortie:
        utils.sortie_erreur("scrape_courbes_taux", refus, releve_navigateur=True)
    assert sortie.value.code == 1                                    # relevé périmé : échec


# ------------------------------------------------- relevé partiel (robots.txt du 25/11/2026)
def _releve_courbes_seules(tmp_path, interdits=("passe", "avenir", "planifiee")):
    def retirer(releve):
        releve["version"] = 2
        for nom in ("passe", "avenir", "planifiee"):
            releve["flux"].pop(nom)
            releve["empreinte"].pop(nom)
        releve["robots"].update({"crawl_delay": 10, "interdits": list(interdits)})
    return _releve(tmp_path, retirer)


def test_import_releve_courbes_seules(import_isole, tmp_path):
    importer_releve.importer(_releve_courbes_seules(tmp_path), agregations=False)
    base = import_isole
    hist = pd.read_csv(base / "courbes_taux/historique/courbes_taux_historique.csv")
    assert hist["Date"].max()[:10] == "2026-11-20"
    assert not (base / "emissions_primaire").exists()            # scrapers d'émissions non lancés
    assert not (base / "calendrier_emissions").exists()
    entree = json.loads((tmp_path / "sources_conformite.json").read_text(encoding="utf-8"))[
        utils.CLE_RELEVE_NAVIGATEUR]
    assert entree["flux_releves"] == ["courbes"]
    assert entree["flux_interdits"] == ["passe", "avenir", "planifiee"]
    assert entree["crawl_delay"] == 10


def test_import_refuse_un_flux_manquant_non_interdit(import_isole, tmp_path):
    with pytest.raises(importer_releve.ReleveInvalide, match="flux absents"):
        importer_releve.importer(_releve_courbes_seules(tmp_path, interdits=("avenir", "planifiee")),
                                 agregations=False)


def test_import_refuse_un_releve_sans_courbes(tmp_path):
    def sans_courbes(releve):
        releve["version"] = 2
        releve["flux"].pop("courbes")
        releve["robots"]["interdits"] = ["courbes"]
    with pytest.raises(importer_releve.ReleveInvalide, match="courbes"):
        importer_releve.lire_releve(_releve(tmp_path, sans_courbes))


def test_collecte_de_nuit_avec_un_releve_partiel(tmp_path, monkeypatch):
    import datetime as dt
    monkeypatch.setattr(utils, "DATA", tmp_path)
    (tmp_path / "sources_conformite.json").write_text(json.dumps({utils.CLE_RELEVE_NAVIGATEUR: {
        "releve_le": (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=1)).isoformat(),
        "flux_releves": ["courbes"], "flux_interdits": ["passe", "avenir", "planifiee"]}}),
        encoding="utf-8")
    assert utils.releve_navigateur_recent(flux=("courbes",))[1] == "relevé"
    assert utils.releve_navigateur_recent(flux=("passe",))[1] == "interdit"
    refus = conformite.InterditParRobots("interdit par https://umoatitres.org/robots.txt")
    for script in ("scrape_courbes_taux", "scrape_emissions_primaire", "scrape_calendrier_emissions"):
        with pytest.raises(SystemExit) as sortie:
            utils.sortie_erreur(script, refus, releve_navigateur=True)
        assert sortie.value.code == 0, script


def test_robots_du_site_lu_pareil_par_le_favori_et_la_collecte():
    """Le favori (JavaScript) et conformite.Robots (Python) appliquent le même robots.txt."""
    import shutil
    import subprocess
    texte = (FIXTURES / "robots-2026-11-25.txt").read_text(encoding="utf-8")
    chemins = {"courbes": "/wp-content/uploads/umoa-titres/courbes-taux.json",
               "passe": "/wp-json/uemoa/v1/emissions?status=passe&post_id=374",
               "avenir": "/wp-json/uemoa/v1/emissions?status=avenir&post_id=374",
               "planifiee": "/wp-json/uemoa/v1/emissions?status=planifiee&post_id=374"}
    robots = conformite.Robots(texte)
    python = {nom: robots.autorise("https://umoatitres.org" + c) for nom, c in chemins.items()}
    assert python == {"courbes": True, "passe": False, "avenir": False, "planifiee": False}
    assert robots.crawl_delay == 10
    if not shutil.which("node"):
        return
    source = importer_releve.SCRIPT_NAVIGATEUR.read_text(encoding="utf-8")
    fonctions = source[source.index("function reglesRobots"):source.index("async function lireJson")]
    programme = fonctions + (
        "const t = require('fs').readFileSync(0, 'utf8');"
        "const r = reglesRobots(t);"
        f"const c = {json.dumps(chemins)};"
        "const o = {}; for (const k in c) o[k] = autorise(r.regles, c[k]);"
        "console.log(JSON.stringify({autorise: o, delai: r.delai}));")
    sortie = subprocess.run(["node", "-e", programme], input=texte.encode(), capture_output=True)
    assert sortie.returncode == 0, sortie.stderr.decode()
    javascript = json.loads(sortie.stdout)
    assert javascript["autorise"] == python and javascript["delai"] == 10


def test_courbe_republiee_seule_la_derniere_publication_compte():
    """Deux publications pour une même date (cas du 09/09/2024) : la plus récente fait foi."""
    def publication(ident, taux_9m):
        return {"id": ident, "titre": "COURBES DE TAUX - 09/09/2024", "date": "2024-09-09",
                "post_datas": [{"nom_pays": "Niger", "datas": [
                    {"maturite": "3 mois", "zero_coupon": "8.7252", "taux_apres_lissage": "8.7252"},
                    {"maturite": "9 mois", "zero_coupon": taux_9m, "taux_apres_lissage": "8.40"}]}]}
    autre = {"id": 56000, "titre": "COURBES DE TAUX - 06/09/2024", "date": "2024-09-06",
             "post_datas": [{"nom_pays": "Niger", "datas": [
                 {"maturite": "3 mois", "zero_coupon": "8.7", "taux_apres_lissage": "8.7"}]}]}
    df = umoa_api.lignes_courbes([publication(56454, "0"), autre, publication(56750, "11.2846")])
    assert not df.duplicated(["Date", "Pays", "Maturite"]).any()
    neuf_mois = df[(df["Date"] == "2024-09-09") & (df["Maturite"] == "9 mois")]
    assert neuf_mois["Taux_zero_coupon"].round(6).tolist() == [0.112846]
    assert len(df) == 3
