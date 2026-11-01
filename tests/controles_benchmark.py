# -*- coding: utf-8 -*-
"""
Contrôles du benchmark obligataire et de l'archive BRVM nettoyée.

Vérifie les propriétés qu'un indice doit satisfaire par construction, plus
quelques cas calculés à la main. À lancer après `construire_benchmark.py` :

    python tests/controles_benchmark.py
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import construire_benchmark as bench  # noqa: E402
import nettoyer_historique_brvm as nettoyage  # noqa: E402
from utils import DATA, log  # noqa: E402

ECHECS = []


def verifier(condition: bool, libelle: str, detail: str = "") -> None:
    if condition:
        log(f"  OK   {libelle}")
    else:
        ECHECS.append(libelle)
        log(f"  ÉCHEC {libelle}" + (f" — {detail}" if detail else ""))


# --------------------------------------------------------------------------
# Briques de calcul
# --------------------------------------------------------------------------

def test_date_francaise() -> None:
    log("Dates françaises abrégées")
    verifier(nettoyage.date_francaise("27-nov.-18") == pd.Timestamp("2018-11-27"),
             "« 27-nov.-18 » -> 2018-11-27")
    verifier(nettoyage.date_francaise("3-déc.-24") == pd.Timestamp("2024-12-03"),
             "« 3-déc.-24 » -> 2024-12-03")
    verifier(nettoyage.date_francaise("29-juil.-18") == pd.Timestamp("2018-07-29"),
             "« 29-juil.-18 » -> 2018-07-29")
    verifier(pd.isna(nettoyage.date_francaise("n/a")), "valeur illisible -> NaT")


def test_coupon_couru() -> None:
    log("Coupon couru reconstitué")
    # Nominal 10 000, taux 6 %, coupon annuel dans 100 jours : 265 jours courus.
    couru = nettoyage.coupon_couru(
        pd.Series([pd.Timestamp("2020-01-01")]),
        pd.Series([pd.Timestamp("2020-04-10")]),
        pd.Series([365.0]), pd.Series([10000.0]), pd.Series([0.06]))
    attendu = 10000 * 0.06 * (365 - 100) / 365
    verifier(abs(float(couru.iloc[0]) - attendu) < 1e-6,
             f"265 jours courus -> {attendu:.2f} FCFA", f"obtenu {float(couru.iloc[0]):.2f}")

    # Date de coupon périmée (dans le passé) : ramenée dans la période en cours.
    perime = nettoyage.coupon_couru(
        pd.Series([pd.Timestamp("2020-06-01")]),
        pd.Series([pd.Timestamp("2020-03-01")]),
        pd.Series([365.0]), pd.Series([10000.0]), pd.Series([0.06]))
    verifier(0 <= float(perime.iloc[0]) <= 10000 * 0.06,
             "date de coupon périmée -> couru borné par le coupon annuel",
             f"obtenu {float(perime.iloc[0]):.2f}")

    # Semestriel : le couru ne dépasse jamais un demi-coupon annuel.
    semestriel = nettoyage.coupon_couru(
        pd.Series([pd.Timestamp("2020-01-01")]),
        pd.Series([pd.Timestamp("2020-01-02")]),
        pd.Series([182.0]), pd.Series([10000.0]), pd.Series([0.06]))
    verifier(float(semestriel.iloc[0]) <= 10000 * 0.06 * 182 / 365 + 1e-9,
             "coupon semestriel -> couru <= un demi-coupon")


def test_rendement_cote() -> None:
    """Cas calculés à la main sur un panel minimal."""
    log("Rendement du sous-indice coté")

    def panel(lignes):
        df = pd.DataFrame(lignes)
        df["Date"] = pd.to_datetime(df["Date"])
        df["Segment"] = "test"
        return df

    # 1) Titre au pair, coupon couru qui s'accroît de 50 : rendement = 50 / 10100.
    simple = panel([
        {"Date": "2020-01-31", "Symbole": "A", "Prix": 10000, "Coupon couru": 100,
         "Nominal": 10000, "Taux facial": 0.06, "Capital remboursé": 0},
        {"Date": "2020-02-29", "Symbole": "A", "Prix": 10000, "Coupon couru": 150,
         "Nominal": 10000, "Taux facial": 0.06, "Capital remboursé": 0},
    ])
    obtenu = float(bench.rendements_cote(simple)["Rendement coté"].iloc[0])
    verifier(abs(obtenu - 50 / 10100) < 1e-12,
             "carry pur -> ΔCouru / dirty price", f"obtenu {obtenu:.8f}")

    # 2) Amortissement : nominal 10 000 -> 9 000, prix suit. Le capital remboursé
    #    doit neutraliser la baisse de cours ; seul l'intérêt subsiste.
    amorti = panel([
        {"Date": "2020-01-31", "Symbole": "B", "Prix": 10000, "Coupon couru": 100,
         "Nominal": 10000, "Taux facial": 0.06, "Capital remboursé": 0},
        {"Date": "2020-02-29", "Symbole": "B", "Prix": 9000, "Coupon couru": 150,
         "Nominal": 9000, "Taux facial": 0.06, "Capital remboursé": 1000},
    ])
    obtenu = float(bench.rendements_cote(amorti)["Rendement coté"].iloc[0])
    verifier(abs(obtenu - 50 / 10100) < 1e-12,
             "amortissement au pair -> rendement inchangé", f"obtenu {obtenu:.8f}")

    # 3) Détachement de coupon : le couru retombe. L'accrual analytique prend le
    #    relais — 29 jours à 6 % sur 10 000, soit 47,67 FCFA.
    detache = panel([
        {"Date": "2020-01-31", "Symbole": "C", "Prix": 10000, "Coupon couru": 590,
         "Nominal": 10000, "Taux facial": 0.06, "Capital remboursé": 0},
        {"Date": "2020-02-29", "Symbole": "C", "Prix": 10000, "Coupon couru": 10,
         "Nominal": 10000, "Taux facial": 0.06, "Capital remboursé": 0},
    ])
    attendu = 10000 * 0.06 * 29 / 365 / 10590
    obtenu = float(bench.rendements_cote(detache)["Rendement coté"].iloc[0])
    verifier(abs(obtenu - attendu) < 1e-12,
             "détachement -> accrual analytique, pas de chute",
             f"obtenu {obtenu:.8f}, attendu {attendu:.8f}")

    # 4) Une ligne qui entre en cours de route ne crée pas de rendement le jour
    #    de son entrée (limite 5 de la note : pas de saut au changement de N).
    entrant = panel([
        {"Date": "2020-01-31", "Symbole": "D", "Prix": 10000, "Coupon couru": 100,
         "Nominal": 10000, "Taux facial": 0.06, "Capital remboursé": 0},
        {"Date": "2020-02-29", "Symbole": "D", "Prix": 10000, "Coupon couru": 150,
         "Nominal": 10000, "Taux facial": 0.06, "Capital remboursé": 0},
        {"Date": "2020-02-29", "Symbole": "E", "Prix": 9500, "Coupon couru": 0,
         "Nominal": 10000, "Taux facial": 0.06, "Capital remboursé": 0},
    ])
    serie = bench.rendements_cote(entrant)
    verifier(len(serie) == 1 and int(serie["Nombre de lignes"].iloc[0]) == 1,
             "entrée de ligne -> exclue de la période, pas de saut")


def test_classes_maturite() -> None:
    log("Classes de maturité")
    verifier(len(bench.BORNES) == bench.N_CLASSES + 1,
             f"{bench.N_CLASSES} classes délimitées par {len(bench.BORNES)} bornes")
    verifier(bench.LIBELLES[0] == "3 mois" and bench.LIBELLES[-1] == "> à 7 ans",
             "libellés extrêmes conformes à l'annexe II.2",
             f"{bench.LIBELLES[0]} / {bench.LIBELLES[-1]}")
    verifier(bench.LIBELLES[4] == "1 an 3 mois",
             "5e classe = « 1 an 3 mois »", bench.LIBELLES[4])


# --------------------------------------------------------------------------
# Cohérence des fichiers produits
# --------------------------------------------------------------------------

def test_archive_nettoyee() -> None:
    log("Archive BRVM nettoyée")
    chemin = DATA / "brvm" / "obligations" / "historique" / "historique_cours_brvm.csv"
    if not chemin.exists():
        verifier(False, "fichier présent", str(chemin))
        return
    df = pd.read_csv(chemin, parse_dates=["Date"])
    verifier(not df.duplicated(["Date", "Symbole"]).any(),
             "une seule ligne par (date, obligation)")
    verifier(df["Type d'amortissement"].isin(nettoyage.AMORTISSEMENTS.values()).all(),
             "bloc redondant écarté (amortissements tous reconnus)")
    couru = df["Coupon couru"] / (df["Valeur nominale"] * df["Taux facial"])
    verifier(couru.dropna().between(0, 1.001).all(),
             "coupon couru compris entre 0 et un coupon annuel",
             f"max {couru.max():.3f}")
    verifier(df["Capital remboursé"].dropna().ge(0).all(),
             "capital remboursé jamais négatif")
    verifier(df["Date"].dt.year.between(2018, 2025).all(),
             "période 2018-2025 respectée")


def test_serie_benchmark() -> None:
    log("Série du benchmark")
    chemin = bench.DOSSIER / "benchmark_obligataire.csv"
    if not chemin.exists():
        verifier(False, "fichier présent", str(chemin))
        return
    df = pd.read_csv(chemin, parse_dates=["Date"])

    verifier(df["Date"].is_monotonic_increasing and not df["Date"].duplicated().any(),
             "dates strictement croissantes, sans doublon")
    verifier(df["Date"].max() <= pd.Timestamp.today().normalize(),
             "aucune date future", f"max {df['Date'].max():%d/%m/%Y}")

    base = df.iloc[0]
    verifier(base["Date"] == bench.DATE_BASE,
             f"première ligne au {bench.DATE_BASE:%d/%m/%Y}")
    for colonne in ["Indice obligataire (30/70)", "Indice coté", "Indice non coté"]:
        verifier(abs(base[colonne] - 100) < 1e-9, f"{colonne} = 100 à la base")

    # Le composite doit être la recomposition exacte de ses deux jambes.
    couvert = df["Rendement coté"].notna() & (df["Couverture"] == "Coté + non coté")
    attendu = (bench.POIDS_COTE * df.loc[couvert, "Rendement coté"]
               + bench.POIDS_NON_COTE * df.loc[couvert, "Rendement non coté"])
    ecart = (df.loc[couvert, "Rendement obligataire"] - attendu).abs().max()
    verifier(ecart < 1e-12, "composite = 30 % coté + 70 % non coté",
             f"écart max {ecart:.2e}")

    # Chaînage : niveau(t) = niveau(t-1) x (1 + rendement(t)).
    for niveau, rendement in [("Indice obligataire (30/70)", "Rendement obligataire"),
                              ("Indice non coté", "Rendement non coté")]:
        recalcule = 100 * (1 + df[rendement].fillna(0)).cumprod()
        ecart = (recalcule - df[niveau]).abs().max()
        verifier(ecart < 1e-6, f"chaînage cohérent — {niveau}", f"écart max {ecart:.2e}")

    # Un indice de carry ne peut pas reculer sur un mois.
    verifier(df["Rendement non coté"].min() >= 0,
             "indice non coté jamais négatif (carry pur)",
             f"min {df['Rendement non coté'].min():.6f}")

    # Ordres de grandeur : rendement annuel obligataire plausible en UEMOA.
    annuel = (1 + df["Rendement obligataire"].fillna(0)).prod() ** (
        365.25 / max((df["Date"].max() - df["Date"].min()).days, 1)) - 1
    verifier(0.02 <= annuel <= 0.12,
             f"rendement annualisé plausible ({annuel:.2%})")


def test_coherence_non_cote() -> None:
    """Sur une année pleine, l'indice non coté doit rendre le taux moyen retenu."""
    log("Cohérence de l'indice non coté")
    jours = pd.bdate_range("2023-01-01", "2023-12-31")
    serie, classes = bench.indice_non_cote(jours)
    performance = serie["Indice non coté"].iloc[-1] / serie["Indice non coté"].iloc[0] - 1
    taux_moyen = serie["Taux annuel retenu"].mean()
    verifier(abs(performance - taux_moyen) < 0.005,
             "performance annuelle ≈ taux moyen des classes",
             f"perf {performance:.4f} vs taux {taux_moyen:.4f}")
    verifier(classes["Classes alimentées"].min() >= 2,
             "au moins 2 classes alimentées chaque mois (interpolation possible)")
    taux = classes[bench.LIBELLES].to_numpy(dtype=float)
    verifier(np.isfinite(taux).all(), "aucune classe sans taux après interpolation")


def main() -> int:
    for test in [test_date_francaise, test_coupon_couru, test_rendement_cote,
                 test_classes_maturite, test_archive_nettoyee,
                 test_serie_benchmark, test_coherence_non_cote]:
        test()
    log("")
    if ECHECS:
        log(f"{len(ECHECS)} contrôle(s) en échec : {', '.join(ECHECS)}")
        return 1
    log("Tous les contrôles passent.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
