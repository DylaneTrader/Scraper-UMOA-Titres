# -*- coding: utf-8 -*-
"""Moteur de la plateforme : valorisation, courbes, portefeuille, risque, attribution.

Les contrôles de calcul portent sur des jeux construits à la main, pour que le résultat
attendu se vérifie sans les données du dépôt. Le dernier bloc vérifie des propriétés stables
sur les données réelles.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from plateforme import config  # noqa: E402
from plateforme.moteur import (attribution, commentaires, courbes_avancees as ca,  # noqa: E402
                               formats as fmt, marche, portefeuille as pf, risque,
                               signaux as sg,
                               synthese, valorisation as val)
from traitements import simulateur as sim  # noqa: E402

DATE = pd.Timestamp("2026-06-15")


# ---------------------------------------------------------------- formats
def test_formats_francais():
    assert fmt.nombre(1234567.891) == "1 234 567,89"
    assert fmt.nombre(-0.004) == "0,00"  # pas de « moins zéro »
    assert fmt.pourcent(0.0625) == "6,25 %"
    assert fmt.points_base(-12.4) == "−12 pb"
    assert fmt.points_base(7) == "+7 pb"
    assert fmt.montant(38.1e9) == "38,1 Mds FCFA"
    assert fmt.duree(0.25) == "3 mois" and fmt.duree(1) == "1 an"
    assert fmt.nombre(float("nan")) == "n.d." and fmt.date_courte(None) == "n.d."
    assert fmt.date_longue("2026-11-01") == "dimanche 1er novembre 2026"
    assert fmt.pluriel(1, "adjudication", lettres=True, feminin=True) == "une adjudication"
    assert fmt.liste(["a", "b", "c"]) == "a, b et c"
    assert " " not in fmt.pour_pdf(fmt.nombre(1e6))


# ----------------------------------------------- valorisation : équivalence
TITRES = [
    dict(echeance="2031-03-20", coupon=0.062, jouissance="2024-03-20"),
    dict(echeance="2029-09-05", coupon=0.0585, jouissance="2022-09-05",
         amortissement="ACD", differe=2),
    dict(echeance="2030-11-12", coupon=0.06, jouissance="2023-11-12",
         amortissement="AnC", differe=1),
    dict(echeance="2027-01-18", coupon=0.0, jouissance="2026-01-19"),
]


@pytest.mark.parametrize("definition", TITRES)
def test_prix_identique_au_moteur_obligataire(definition):
    """Le calcul en masse redonne, titre par titre, le prix et le couru de traitements/."""
    titre = val.caracteristiques(**definition)
    reference = sim.Titre(echeance=definition["echeance"], coupon=definition["coupon"],
                          date_jouissance=definition["jouissance"],
                          amortissement=definition.get("amortissement"),
                          differe_annees=definition.get("differe", 0))
    grille = val.construire_grille([titre], DATE)
    for taux in (0.03, 0.065, 0.11):
        attendu = sim.prix_depuis_taux(reference, taux, DATE)
        assert val.prix_au_taux(grille, taux)[0] == pytest.approx(attendu["Prix total"], abs=1e-12)
        assert grille.couru[0] == pytest.approx(attendu["Coupon couru"], abs=1e-12)
        assert grille.residuel[0] == pytest.approx(attendu["Encours résiduel"], abs=1e-12)


def test_rendement_et_ecart_inversent_le_prix():
    grille = val.construire_grille([val.caracteristiques(**t) for t in TITRES], DATE)
    taux = np.array([0.071, 0.064, 0.058, 0.049])
    prix = val.prix_au_taux(grille, taux)
    assert val.rendement_actuariel(grille, prix) == pytest.approx(taux, abs=1e-10)
    # Courbe croissante : l'écart Z retrouvé doit être celui qui a servi à valoriser.
    zero = 0.05 + 0.004 * grille.temps
    ecart = np.array([0.0030, -0.0045, 0.0, 0.0120])
    prix = val.prix_sur_courbe(grille, zero, ecart)
    assert val.ecart_z(grille, prix, zero) == pytest.approx(ecart, abs=1e-10)


def test_duration_et_taux_cles():
    titres = [val.caracteristiques(**t) for t in TITRES]
    grille = val.construire_grille(titres, DATE)
    plate = np.full(grille.temps.shape, 0.065)
    mesures = val.sensibilites(grille, plate)
    # Sur une courbe plate, la duration est la duration modifiée du moteur obligataire.
    reference = sim.metriques(sim.Titre(echeance="2031-03-20", coupon=0.062,
                                        date_jouissance="2024-03-20"), 0.065, DATE)
    assert mesures["Duration"][0] == pytest.approx(reference["Duration modifiée"], rel=1e-10)
    assert mesures["Convexité"][0] == pytest.approx(reference["Convexité"], rel=1e-10)
    # Les sensibilités par taux clé somment à la duration.
    assert mesures["Taux clés"].sum(axis=1) == pytest.approx(mesures["Duration"], rel=1e-12)
    # Un zéro-coupon de 7 mois ne dépend que des taux à 6 mois et 1 an.
    cles = dict(zip(mesures["Maturités clés"], mesures["Taux clés"][3]))
    assert cles[0.5] > 0 and cles[1.0] > 0 and cles[3.0] == 0 and cles[0.25] == 0


def test_titre_echu_et_jouissance_inconnue():
    echu = val.caracteristiques("2026-01-01", 0.06)
    in_fine = val.caracteristiques("2029-04-10", 0.06)  # jouissance inconnue
    grille = val.construire_grille([echu, in_fine], DATE)
    assert not grille.valide[0] and grille.valide[1]
    assert np.isnan(val.prix_au_taux(grille, 0.06)[0])
    # Couru depuis le dernier anniversaire de l'échéance : 10 avril 2026 -> 15 juin 2026.
    assert grille.couru[1] == pytest.approx(0.06 * 66 / 365)
    amortissable = val.caracteristiques("2029-04-10", 0.06, amortissement="ACD")
    assert not amortissable.echeancier_exact and in_fine.echeancier_exact


# ------------------------------------------------------------------ courbes
def _courbes(decalages: dict | None = None) -> ca.Courbes:
    """Deux pays, trois dates. `decalages` ajoute des points de base à une date."""
    decalages = decalages or {}
    lignes = []
    for date in ("2026-05-01", "2026-06-05", "2026-06-12"):
        for pays, niveau in (("Sénégal", 0.070), ("Togo", 0.060)):
            for maturite in (0.25, 1.0, 2.0, 3.0, 5.0, 7.0, 10.0):
                taux = niveau + 0.002 * maturite + decalages.get((pays, date), 0.0) / 10_000
                lignes.append({"Pays": pays, "Date": pd.Timestamp(date),
                               "Maturité (années)": maturite, "Taux après lissage": taux})
    return ca.Courbes(pd.DataFrame(lignes))


def test_courbes_lecture_et_variations():
    source = _courbes({("Sénégal", "2026-06-12"): 30.0})
    assert source.date_applicable("Sénégal", "2026-06-10") == pd.Timestamp("2026-06-05")
    assert source.date_applicable("Sénégal", "2026-04-01") is None
    assert source.date_anterieure("2026-06-12", 30) == pd.Timestamp("2026-05-01")
    assert source.taux("Togo", DATE, [4.0])[0] == pytest.approx(0.068)
    # Hors de la grille publiée : vide à l'affichage, prolongé à plat pour valoriser.
    assert np.isnan(source.taux("Togo", DATE, [15.0], extrapoler=False)[0])
    assert source.taux("Togo", DATE, [15.0])[0] == pytest.approx(0.080)
    variation = source.variation("Sénégal", "2026-06-05", "2026-06-12", (1.0, 5.0))
    assert variation == pytest.approx([0.0030, 0.0030])
    # La zone bouge de la moyenne des pays : 30 pb pour l'un, rien pour l'autre.
    zone = ca.variation_zone(source, "2026-06-05", "2026-06-12", (3.0,))
    assert zone[0] == pytest.approx(0.0015)
    tableau = ca.tableau_variations(source, "2026-06-12", tenors=(3.0,))
    senegal = tableau[tableau["Pays"] == "Sénégal"].iloc[0]
    assert senegal["1 semaine"] == pytest.approx(30.0) and senegal["1 mois"] == pytest.approx(30.0)


def test_matrice_des_taux_par_ligne():
    source = _courbes({("Sénégal", "2026-06-12"): 30.0})
    temps = np.array([[1.0, 2.0], [1.0, 2.0], [3.0, 0.0]])
    matrice = source.matrice(["Sénégal", "Togo", "Niger"],
                             pd.to_datetime(["2026-06-08", "2026-06-12", "2026-06-12"]), temps)
    assert matrice[0] == pytest.approx([0.072, 0.074])   # courbe du 5 juin, avant le choc
    assert matrice[1] == pytest.approx([0.062, 0.064])
    assert np.isnan(matrice[2]).all()                    # pays sans courbe


def test_terme_et_portage():
    maturites, plate = np.array([0.25, 1, 2, 5, 10]), np.full(5, 0.06)
    assert ca.taux_a_terme(maturites, plate, 1.0, 3.0) == pytest.approx(0.06)
    portage = ca.portage_roulement(maturites, plate, 1.0)
    assert portage["Roulement"].abs().max() < 1e-12       # pas de roulement sur courbe plate
    assert portage["Rendement annualisé"].iloc[0] == pytest.approx(0.06)
    pentue = 0.05 + 0.004 * maturites
    terme = ca.taux_a_terme(maturites, pentue, 1.0, 1.0)
    assert (1 + pentue[2]) ** 2 == pytest.approx((1 + pentue[1]) * (1 + terme))
    croissante = ca.portage_roulement(maturites, pentue, 1.0, tenors=(2.0, 5.0))
    assert (croissante["Roulement"] > 0).all() and (croissante["Coussin (pb)"] > 0).all()


def test_acp_retrouve_un_facteur_de_niveau():
    generateur = np.random.default_rng(7)
    chocs = generateur.normal(0, 0.001, 120)
    variations = pd.DataFrame({t: chocs + generateur.normal(0, 1e-5, 120)
                               for t in (1.0, 2.0, 5.0, 10.0)})
    resultat = ca.acp(variations)
    assert resultat["Variance expliquée"].iloc[0] > 0.99
    assert (resultat["Charges"]["Niveau"] > 0).all()
    assert ca.acp(variations.head(5)) == {}


# --------------------------------------------------------------- portefeuille
def test_import_de_portefeuille():
    brut = pd.DataFrame({"Code ISIN": [" ci0000001 ", "SN0000002", "SN0000002", "", "TG0000003"],
                         "Montant": ["1 500 000 000", "2000000000", "1000000000", "5", "-3"],
                         "Prix d'achat": ["98,75", "0,9925", "100,25", "", "99"],
                         "Date": ["15/06/2026", "", "02/03/2026", "", ""]})
    positions, anomalies = pf.normaliser(brut)
    assert list(positions["ISIN"]) == ["CI0000001", "SN0000002"]
    assert positions["Nominal (FCFA)"].tolist() == [1.5e9, 3e9]
    # Prix saisi en fraction converti en pourcentage, puis moyenne pondérée des deux lignes.
    assert positions["Prix de revient (%)"].iloc[1] == pytest.approx((99.25 * 2 + 100.25) / 3)
    assert positions["Date d'achat"].iloc[0] == pd.Timestamp("2026-06-15")
    assert len(anomalies) == 2
    vide, erreurs = pf.normaliser(pd.DataFrame({"x": [1]}))
    assert vide.empty and erreurs
    relu, _ = pf.lire_fichier(pf.modele_csv(), "modele.csv")
    assert len(relu) == 2 and relu["Prix de revient (%)"].iloc[0] == pytest.approx(99.70)


def test_ordres():
    positions = pd.DataFrame({"ISIN": ["A"], "Nominal (FCFA)": [1e9],
                              "Prix de revient (%)": [100.0], "Date d'achat": [pd.NaT]})
    achat = pf.appliquer_ordre(positions, "A", "Achat", 1e9, 98.0)
    assert achat["Nominal (FCFA)"].iloc[0] == 2e9
    assert achat["Prix de revient (%)"].iloc[0] == pytest.approx(99.0)
    nouvelle = pf.appliquer_ordre(positions, "B", "Achat", 5e8, 97.5, "2026-06-15")
    assert list(nouvelle["ISIN"]) == ["A", "B"]
    assert pf.appliquer_ordre(positions, "A", "Vente", 4e8)["Nominal (FCFA)"].iloc[0] == 6e8
    assert pf.appliquer_ordre(positions, "A", "Vente", 5e9).empty  # vente plafonnée à la position


def test_statuts_des_limites():
    assert pf._statut(0.36, 0.35) == pf.DEPASSEMENT
    assert pf._statut(0.33, 0.35) == pf.PROCHE
    assert pf._statut(0.20, 0.35) == pf.CONFORME
    assert pf._statut(0.9, 1.0, plafond=False) == pf.DEPASSEMENT
    assert pf._statut(1.05, 1.0, plafond=False) == pf.PROCHE
    assert pf.herfindahl(pd.Series([0.5, 0.5])) == pytest.approx(0.5)


# ------------------------------------------------- livre, risque, attribution
def _table(source: ca.Courbes, date="2026-06-12") -> pd.DataFrame:
    """Trois titres valorisés sur les courbes d'essai."""
    titres = pd.DataFrame({
        "Segment": "Souverain UMOA", "ISIN": ["SN01", "SN02", "TG01"],
        "Pays": ["Sénégal", "Sénégal", "Togo"],
        "Échéance": pd.to_datetime(["2031-03-20", "2027-01-18", "2029-09-05"]),
        "Coupon": [0.062, np.nan, 0.0585],
        "Jouissance": pd.to_datetime(["2024-03-20", "2026-01-19", "2022-09-05"]),
        "Mode": ["IF", "IF", "CA"], "Différé": [0, 0, 2],
        "Instrument": ["OAT", "BAT", "OAT"],
        "Encours (Mds FCFA)": [50.0, 20.0, 30.0]})
    transactions = pd.DataFrame(columns=["Date de transaction", "Écart Z (pb)", "Score", "ISIN",
                                         "Pays", "Prix moyen", "Rendement retenu"])
    transactions["Date de transaction"] = pd.to_datetime(transactions["Date de transaction"])
    return marche.valoriser_titres(titres, transactions, date, source)


def test_valorisation_des_titres_et_livre():
    source = _courbes()
    table = _table(source)
    assert len(table) == 3 and (table["Source de l'écart"] == "Courbe seule").all()
    cles = [c for c in table.columns if c.startswith("Clé ")]
    assert table[cles].sum(axis=1).to_numpy() == pytest.approx(table["Duration"].to_numpy())
    livre = pf.construire_livre(table, "Encours (Mds FCFA)", source)
    assert livre.valeur == pytest.approx(table["Valeur (Mds FCFA)"].sum())
    # Le tableau des sensibilités somme au DV01 du livre.
    assert pf.sensibilites_cles(livre).to_numpy().sum() == pytest.approx(
        (table["Duration"] * table["Valeur (Mds FCFA)"]).sum() * 1e-4)


def test_obligation_sans_coupon_non_valorisee():
    """Une OAT dont la source ne donne pas le coupon n'est pas valorisée en zéro-coupon."""
    source = _courbes()
    titres = pd.DataFrame({
        "Segment": "Souverain UMOA", "ISIN": ["SN03", "SN04"], "Pays": "Sénégal",
        "Échéance": pd.to_datetime(["2034-05-02", "2027-01-18"]), "Coupon": [np.nan, np.nan],
        "Jouissance": pd.NaT, "Mode": "IF", "Différé": 0, "Instrument": ["OAT", "BAT"],
        "Encours (Mds FCFA)": [5.0, 5.0]})
    ecartes = marche.non_valorises(titres, "2026-06-12", source)
    assert list(ecartes["ISIN"]) == ["SN03"]
    assert ecartes["Motif"].iloc[0] == "Coupon absent de la source"


def test_scenarios():
    source = _courbes()
    livre = pf.construire_livre(_table(source), "Encours (Mds FCFA)", source)
    hausse = risque.tableau_scenarios(livre, [risque.parallele(100), risque.parallele(-100),
                                             risque.choc_emetteur("Togo", 200, 0)])
    assert hausse["Résultat"].iloc[0] < 0 < hausse["Résultat"].iloc[1]
    # Convexité : la baisse des taux rapporte plus que la hausse ne coûte.
    assert hausse["Résultat"].iloc[1] > -hausse["Résultat"].iloc[0]
    # Un choc sur le seul Togo laisse les lignes sénégalaises intactes.
    assert hausse["Sénégal"].iloc[2] == pytest.approx(0.0) and hausse["Togo"].iloc[2] < 0
    # Zéro-coupon : le prix choqué est exact, (1 + z + 1 %)^(-t).
    detail = risque.appliquer(livre, risque.parallele(100)).set_index("ISIN")
    t = (pd.Timestamp("2027-01-18") - pd.Timestamp("2026-06-12")).days / 365
    z = source.taux("Sénégal", "2026-06-12", [t])[0]
    assert detail.loc["SN02", "Variation"] == pytest.approx(((1 + z) / (1 + z + 0.01)) ** t - 1)
    assert risque.rotation(-50, 50).choc_pb("Togo", 0.25) == pytest.approx(-50)
    assert risque.rotation(-50, 50).choc_pb("Togo", 15) == pytest.approx(50)


def test_simulation_et_valeur_en_risque():
    source = _courbes({("Sénégal", "2026-06-12"): 30.0, ("Togo", "2026-06-12"): -10.0})
    livre = pf.construire_livre(_table(source), "Encours (Mds FCFA)", source)
    simulation = risque.simulation_historique(livre, source, horizon_jours=7)
    assert list(simulation.index) == [pd.Timestamp("2026-06-12")]  # une seule fenêtre de 7 jours
    assert simulation["Sénégal"].iloc[0] < 0 < simulation["Togo"].iloc[0]
    assert simulation["Total"].iloc[0] == pytest.approx(
        simulation["Sénégal"].iloc[0] + simulation["Togo"].iloc[0])

    resultats = pd.DataFrame({"Total": np.arange(-50.0, 50.0), "Sénégal": np.arange(-50.0, 50.0),
                              "Début": pd.NaT},
                             index=pd.date_range("2024-01-05", periods=100, freq="W"))
    mesure = risque.valeur_en_risque(resultats, 1000.0)
    assert mesure["VaR 95 %"] == pytest.approx(45.05) and mesure["Pire résultat"] == -50
    assert mesure["Perte moyenne au-delà 95 %"] >= mesure["VaR 95 %"]
    contributions = risque.contributions_a_la_queue(resultats, 0.95)
    assert contributions["Contribution"].sum() == pytest.approx(
        mesure["Perte moyenne au-delà 95 %"])


def test_attribution_additive():
    source = _courbes({("Sénégal", "2026-06-12"): 30.0, ("Togo", "2026-06-12"): -20.0})
    table = _table(source)
    detail = attribution.attribuer(table, "Encours (Mds FCFA)", "2026-05-01", "2026-06-12",
                                   source)
    assert len(detail) == 3
    assert detail[attribution.EFFETS].sum(axis=1).to_numpy() == pytest.approx(
        detail["Résultat"].to_numpy(), abs=1e-9)
    par_pays = detail.groupby("Pays")[attribution.EFFETS].sum()
    # La zone monte de 5 pb en moyenne : effet de zone négatif partout ; l'écart propre est
    # négatif pour le Sénégal (+25 pb au-delà de la zone) et positif pour le Togo.
    assert (par_pays["Taux de zone"] < 0).all()
    assert par_pays.loc["Sénégal", "Écart pays"] < 0 < par_pays.loc["Togo", "Écart pays"]
    assert (detail["Portage"] > 0).all()
    resume = attribution.synthese(detail)
    assert sum(resume[f"{e} (part)"] for e in attribution.EFFETS) == pytest.approx(
        resume["Rendement"])
    compare = attribution.comparer(resume, resume)
    assert compare["Écart"].abs().max() == 0


def test_attribution_titre_absent_en_debut_de_periode():
    source = _courbes()
    table = _table(source)
    # SN02 est émis le 19 janvier 2026 : absent d'une période qui commence avant.
    detail = attribution.attribuer(table, "Encours (Mds FCFA)", "2025-12-01", "2026-06-12",
                                   source)
    assert "SN02" not in set(detail["ISIN"])


# -------------------------------------------------------------- commentaires
def test_commentaires_sans_valeur_manquante():
    assert commentaires.mouvement(12.4) == "en hausse de 12 pb"
    assert commentaires.mouvement(0.2) == "stable"
    assert commentaires.deux_mouvements(-4, -72, "sur la semaine", "depuis janvier") == (
        "en baisse de 4 pb sur la semaine et de 72 pb depuis janvier")
    assert "en hausse" in commentaires.deux_mouvements(-4, 12, "a", "b")
    assert commentaires.qualifier_pente(-40) == "inversée"
    assert commentaires.qualifier_couverture(0.8) == "insuffisante"
    assert commentaires.qualifier_couverture(1.6) == "confortable"
    assert commentaires.de("Côte d'Ivoire") == "de la Côte d'Ivoire"
    assert commentaires.lire_primaire({"Opérations": 0}).startswith("Aucune adjudication")
    assert commentaires.lire_var({}, 28) == "Simulation indisponible."


def _variations_test() -> pd.DataFrame:
    """Trois pays, deux maturités, variations sur une semaine et sur un an."""
    lignes = []
    for pays, taux, semaine, an in (("Sénégal", 0.08, 10.0, -50.0), ("Mali", 0.07, -6.0, 20.0),
                                    ("Togo", 0.06, 0.0, 0.0)):
        for tenor in (1.0, 3.0):
            lignes.append({"Pays": pays, "Maturité": tenor, "Date de courbe": DATE,
                           "Taux": taux, "1 semaine": semaine, "1 an": an})
    return pd.DataFrame(lignes)


def test_commentaires_suivent_horizon_et_selection():
    """La lecture des variations change avec l'horizon et la liste d'émetteurs choisis :
    elle n'est pas figée sur la semaine et la zone entière."""
    def _clair(fonction):
        return lambda *a, **k: fonction(*a, **k).replace(fmt.INSECABLE, " ").replace(
            fmt.FINE, " ")

    commentaires_ = {nom: _clair(getattr(commentaires, nom)) for nom in (
        "lire_variations", "lire_classement", "lire_mouvement_zone", "lire_primes_medianes",
        "lire_volumes")}
    variations = _variations_test()
    semaine = commentaires_["lire_variations"](variations, "1 semaine", date=DATE)
    an = commentaires_["lire_variations"](variations, "1 an", date=DATE)
    assert "sur une semaine" in semaine and "sur un an" in an
    assert "plus forte hausse pour le Sénégal (+10 pb)" in semaine
    assert "plus forte baisse pour le Sénégal (−50 pb)" in an
    assert "La courbe du Togo est inchangée" in semaine
    assert "zone" in semaine
    deux = commentaires_["lire_variations"](variations, "1 an", ["Sénégal", "Mali"], date=DATE)
    assert "deux émetteurs choisis" in deux and "Togo" not in deux
    seul = commentaires_["lire_variations"](variations, "1 an", ["Mali"], date=DATE)
    assert "le taux du Mali" in seul and "en hausse de 20 pb sur un an" in seul

    classement = commentaires_["lire_classement"](pd.Series({"Sénégal": 10.0, "Mali": -6.0}), 3.0,
                                              "1 mois")
    assert "sur un mois" in classement and "−6 pb pour le Mali" in classement
    zone = commentaires_["lire_mouvement_zone"](pd.Series({0.5: 2.0, 1.0: 2.0, 5.0: 30.0,
                                                       10.0: 40.0}), "6 mois")
    assert zone.startswith("Sur six mois") and "pentifiées" in zone

    primes = commentaires_["lire_primes_medianes"](pd.Series({"Sénégal": 25.0, "Bénin": -15.0}),
                                               "sur les trois dernières années")
    assert primes.startswith("Sur les trois dernières années") and "Bénin" in primes
    volumes = commentaires_["lire_volumes"](
        pd.Series([10.0, 30.0], index=pd.to_datetime(["2026-05-01", "2026-06-01"])),
        pd.Series({"Mali": 30.0, "Togo": 10.0}), 0.065, "sur les trois derniers mois", "mois")
    assert "40,0" in volumes and "juin 2026" in volumes and "Mali (75 %" in volumes


# ----------------------------------------------- propriétés sur données réelles
def test_donnees_reelles_rendements_recalcules():
    """Sur 2019-2023, quand le rendement publié était précis, le recalcul depuis le prix le
    retrouve : c'est ce qui autorise à s'y fier depuis que la source arrondit."""
    donnees = marche.transactions()
    anciennes = donnees[donnees["Année"].between(2019, 2023) & (donnees["Instrument"] == "OAT")
                        & (donnees["Mode amortissement"] == "IF")]
    ecart = ((anciennes["Rendement recalculé"] - anciennes["Rendement publié"]) * 10_000).dropna()
    assert len(ecart) > 2000 and (ecart.abs() < 5).mean() > 0.97
    assert {"Écart Z (pb)", "Score", "Rendement retenu", "Prix total"} <= set(donnees.columns)


def test_donnees_reelles_univers_et_contexte():
    univers = marche.univers()
    assert len(univers) > 500 and univers["Prix total"].between(0.7, 1.4).all()
    assert set(univers["Liquidité"].dropna()) <= set(config.CLASSES_LIQUIDITE)
    assert set(univers["Source de l'écart"]) <= {"Transaction récente", "Matrice émetteur",
                                                 "Courbe seule"}
    cles = [c for c in univers.columns if c.startswith("Clé ")]
    assert (univers[cles].sum(axis=1) - univers["Duration"]).abs().max() < 1e-9
    positions = pf.demonstration(univers)
    valorise = pf.valoriser(positions, univers)
    assert len(valorise) == len(positions) and not valorise.attrs["rejets"]
    assert valorise["Poids"].sum() == pytest.approx(1.0)
    resume = pf.synthese(valorise)
    assert 0 < resume["Duration"] < 10 and "nan" not in commentaires.lire_portefeuille(resume)
    assert len(pf.controler(valorise)) == 7
    flux = pf.flux_a_venir(valorise)
    assert flux["Capital (FCFA)"].sum() == pytest.approx(valorise["Nominal (FCFA)"].sum())


def test_mediane_des_pays_et_sa_variation():
    """La médiane des pays, sa fourchette, et une variation calculée sur les seuls pays
    présents aux deux dates."""
    niveaux = pd.Series({"Sénégal": 800.0, "Mali": 700.0, "Togo": 600.0, "Niger": 900.0})
    variations = pd.DataFrame({"1 semaine": {"Sénégal": 20.0, "Mali": 0.0, "Togo": -10.0,
                                             "Niger": np.nan}})
    resultat = synthese.mediane_des_pays(niveaux, variations)
    assert resultat["Médiane"] == pytest.approx(750.0)
    assert (resultat["Pays minimum"], resultat["Pays maximum"]) == ("Togo", "Niger")
    # Sans le Niger : médiane de 800, 700, 600 contre 780, 700, 610, soit 0.
    assert resultat["Variations"]["1 semaine"] == pytest.approx(0.0)
    assert resultat["Pays"] == 4


def _carte_test() -> pd.DataFrame:
    """Quatre pays sur trois maturités : baisse du court terme, long terme stable, un pays
    à contre-courant et une courbe figée."""
    mouvements = {"Sénégal": (30.0, 25.0, 20.0), "Mali": (-40.0, -20.0, 0.0),
                  "Côte d'Ivoire": (-30.0, -15.0, 2.0), "Burkina Faso": (-50.0, -25.0, -2.0),
                  "Togo": (0.0, 0.0, 0.0)}
    lignes = []
    for pays, valeurs in mouvements.items():
        for tenor, valeur in zip((0.5, 3.0, 10.0), valeurs):
            lignes.append({"Pays": pays, "Maturité": tenor, "Date de courbe": DATE,
                           "Taux": 0.07, "1 mois": valeur})
    return pd.DataFrame(lignes)


def test_lecture_carte_des_taux():
    """La lecture dit le sens, la déformation et son sens usuel, le pays à contre-courant,
    la prochaine séance à surveiller, et écarte les courbes figées."""
    agenda = pd.DataFrame({"Date": [DATE + pd.Timedelta(days=3)], "Pays": ["Mali"],
                           "Enveloppe (Mds FCFA)": [50.0]})
    texte = commentaires.lire_carte_taux(_carte_test(), "1 mois", date=DATE,
                                         figees={"Togo": 9}, agenda=agenda)
    texte = texte.replace(fmt.INSECABLE, " ").replace(fmt.FINE, " ")
    assert "les taux baissent pour 3 des 4 émetteurs" in texte
    assert "se pentifient par le bas" in texte and "liquidité" in texte
    assert "Le Sénégal (+25 pb en moyenne) va à contre-courant" in texte
    assert "la séance du Mali du 18 juin" in texte
    assert "Togo (9 publications sans changement)" in texte


def _courbes_volatilite(amplitudes: dict[str, float], semaines: int = 60) -> ca.Courbes:
    """Une courbe plate par pays qui monte et descend chaque semaine de ±amplitude (pb),
    avec une semaine figée sur trois (variation nulle) pour vérifier qu'elle est ignorée."""
    lignes = []
    debut = DATE - pd.Timedelta(weeks=semaines)
    for pays, amplitude in amplitudes.items():
        niveau = 0.07
        for k in range(semaines + 1):
            if k % 3 != 2:
                niveau += (amplitude if k % 2 else -amplitude) / 10_000
            for tenor in (1.0, 3.0, 5.0):
                lignes.append({"Pays": pays, "Date": debut + pd.Timedelta(weeks=k),
                               "Maturité (années)": tenor, "Taux après lissage": niveau})
    return ca.Courbes(pd.DataFrame(lignes))


def test_seuils_de_variation_propres_au_pays():
    """Un même mouvement de 30 pb alerte sur une courbe calme et passe inaperçu sur une
    courbe agitée ; les semaines figées ne font pas baisser l'amplitude habituelle."""
    source = _courbes_volatilite({"Togo": 2.0, "Niger": 40.0})
    calme = sg.seuils_variation(source, "Togo", 3.0, DATE + pd.Timedelta(days=1))
    agite = sg.seuils_variation(source, "Niger", 3.0, DATE + pd.Timedelta(days=1))
    assert calme["Propres"] and agite["Propres"]
    assert (calme["Attention"], calme["Alerte"]) == (10.0, 20.0)  # planchers
    assert agite["Amplitude"] == pytest.approx(1.4826 * 40.0)  # variations de ±40 pb
    variations = pd.DataFrame([
        {"Pays": p, "Maturité": 3.0, "Taux": 0.07, "Date de courbe": DATE + pd.Timedelta(days=1),
         "1 semaine": 30.0} for p in ("Togo", "Niger")])
    signaux_ = sg.signaux_courbes(source, variations, DATE + pd.Timedelta(days=1))
    mouvements = [s for s in signaux_ if "sur la semaine" in s.titre]
    assert [s.titre.split(" :")[0] for s in mouvements] == ["Togo"]
    assert mouvements[0].niveau == sg.ALERTE


def test_courbes_figees_passent_en_attention(monkeypatch):
    """Information de 4 à 7 publications sans changement, attention à partir de 8."""
    fraicheur = pd.DataFrame({"Pays": ["Bénin", "Niger", "Mali"],
                              "Publications figées": [14, 7, 2]})
    monkeypatch.setattr(sg.mod_courbes, "fraicheur_courbes", lambda: fraicheur)
    niveaux = {s.titre.split(" :")[0]: s.niveau for s in sg.signaux_courbes_figees()}
    assert niveaux == {"Bénin": sg.ATTENTION, "Niger": sg.INFORMATION}
