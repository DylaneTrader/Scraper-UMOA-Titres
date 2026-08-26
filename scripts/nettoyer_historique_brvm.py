# -*- coding: utf-8 -*-
"""
Nettoyage de l'historique manuel des cours obligataires BRVM (2018-2025).

Le fichier source `cours_obligations_BRVM_2018_2025.xlsx` est une extraction des
bulletins officiels de la BRVM. Il est exploitable mais brut :

  * **Chaque date y figure deux fois.** Un premier bloc porte les neuf colonnes
    du bulletin ; un second ne remplit que le symbole, le titre et un nombre
    logé dans la dernière colonne — c'est le même cours de référence, réécrit
    sans le reste des colonnes. Le second bloc est écarté (il est redondant à
    95 % au centime près, et n'apporte aucune colonne).
  * Les dates de coupon sont au format français abrégé (`27-nov.-18`), que
    `pandas` ne sait pas lire hors locale FR.
  * `NC` (non coté) sert de valeur manquante dans les colonnes de cours.
  * Le taux facial, les années d'émission et d'échéance ne sont disponibles que
    dans le libellé du titre (« TPCI 6.55% 2014-2022 »).
  * Le coupon couru, indispensable au calcul d'un rendement total, est absent :
    il est reconstitué à partir du nominal, du taux facial et de la date du
    prochain coupon.

Le fichier produit est une archive propre, une ligne par (date, obligation),
directement exploitable — c'est la source du sous-indice coté du benchmark.

Sorties :
  data/brvm/obligations/historique/historique_cours_brvm.csv
  data/brvm/obligations/historique/historique_cours_brvm.xlsx
"""
import re

import numpy as np
import pandas as pd

from utils import DATA, ROOT, log, sortie_erreur

DOSSIER = DATA / "brvm" / "obligations" / "historique"
# Le fichier est un import manuel : accepté à la racine du dépôt comme dans le
# dossier d'archives manuelles, pour ne pas dépendre de son emplacement.
SOURCES = [
    ROOT / "docs" / "archives_manuelles" / "cours_obligations_BRVM_2018_2025.xlsx",
    ROOT / "cours_obligations_BRVM_2018_2025.xlsx",
]

MOIS_FR = {"janv": 1, "févr": 2, "fevr": 2, "mars": 3, "avr": 4, "mai": 5,
           "juin": 6, "juil": 7, "août": 8, "aout": 8, "sept": 9, "oct": 10,
           "nov": 11, "déc": 12, "dec": 12}

# Codes d'amortissement du bulletin : leur présence signale une ligne alignée.
AMORTISSEMENTS = {
    "ACD": "Amortissement constant différé",
    "AC": "Amortissement constant",
    "IF": "In fine",
}

PERIODES = [365, 182, 91]  # annuel, semestriel, trimestriel


def nombre(serie: pd.Series) -> pd.Series:
    """'10 033' -> 10033.0 ; 'NC' (non coté) -> NaN."""
    texte = (serie.astype(str).str.strip()
             .str.replace(r"[\s  ]", "", regex=True)
             .str.replace(",", ".", regex=False))
    return pd.to_numeric(texte.replace({"NC": "", "nan": "", "-": ""}), errors="coerce")


def date_francaise(valeur) -> pd.Timestamp:
    """'27-nov.-18' -> Timestamp('2018-11-27')."""
    texte = str(valeur).strip().replace(".", "")
    correspondance = re.match(r"^(\d{1,2})-([^-]+)-(\d{2,4})$", texte)
    if not correspondance:
        return pd.NaT
    mois = MOIS_FR.get(correspondance.group(2).lower())
    if mois is None:
        return pd.NaT
    annee = int(correspondance.group(3))
    annee += 2000 if annee < 100 else 0
    try:
        return pd.Timestamp(annee, mois, int(correspondance.group(1)))
    except ValueError:
        return pd.NaT


def periode_coupon(dates: pd.Series) -> float:
    """Périodicité du coupon déduite de la suite des dates de coupon du titre."""
    distinctes = dates.dropna().drop_duplicates().sort_values()
    if len(distinctes) < 2:
        return 365.0
    ecart = distinctes.diff().dt.days.median()
    if not np.isfinite(ecart) or ecart <= 0:
        return 365.0
    return float(min(PERIODES, key=lambda p: abs(p - ecart)))


def coupon_couru(date: pd.Series, prochain: pd.Series,
                 periode: pd.Series, nominal: pd.Series,
                 taux: pd.Series) -> pd.Series:
    """Coupon couru reconstitué, en FCFA, base actual/365 sur le taux annuel.

    Le bulletin ne publie pas le couru. La date de coupon qu'il porte est parfois
    périmée (antérieure à la date de cotation) ou avancée de plus d'une période :
    elle est ramenée dans la période en cours avant d'en déduire le temps écoulé
    depuis le dernier détachement.
    """
    restant = (prochain - date).dt.days.astype("Float64")
    restant = restant % periode          # ramène dans [0, période[
    ecoule = periode - restant           # temps écoulé depuis le dernier coupon
    ecoule = ecoule.where(restant > 0, 0)  # jour de détachement : couru nul
    return (nominal * taux * ecoule / 365.0).astype("Float64")


def charger_source() -> pd.DataFrame:
    for chemin in SOURCES:
        if chemin.exists():
            log(f"Lecture : {chemin.relative_to(ROOT)}")
            return pd.read_excel(chemin, header=0)
    raise FileNotFoundError(
        "cours_obligations_BRVM_2018_2025.xlsx introuvable "
        f"(cherché dans {', '.join(str(c.parent) for c in SOURCES)})")


def nettoyer(brut: pd.DataFrame) -> pd.DataFrame:
    brut = brut.copy()
    brut["Date"] = pd.to_datetime(brut["date_bulletin"].astype(str),
                                  format="%Y%m%d", errors="coerce")

    # Seules les lignes du premier bloc portent un vrai code d'amortissement
    # en dernière colonne ; celles du bloc redondant y logent un nombre.
    aligne = brut["type_amortissement"].astype(str).str.strip().isin(AMORTISSEMENTS)
    ecartees = int((~aligne).sum())
    df = brut[aligne & brut["Date"].notna()].copy()

    df["Symbole"] = df["symbole"].astype(str).str.strip()
    df["Nom"] = df["titre"].astype(str).str.replace(r"\s+", " ", regex=True).str.strip()
    df["Valeur nominale"] = nombre(df["valeur_nominale"])
    df["Cours de référence"] = nombre(df["cours_reference"])
    df["Cours du jour"] = nombre(df["cours_du_jour"])
    df["Cours précédent"] = nombre(df["cours_precedent"])
    # « NC » = aucune transaction ce jour-là ; le cours de référence reporte
    # alors le dernier cours coté. Le marché est très peu liquide : ~9 lignes
    # sur 10 sont NC, d'où l'usage du cours de référence pour l'indice.
    df["Coté dans la séance"] = df["cours_du_jour"].astype(str).str.strip().ne("NC")
    df["Prochain coupon"] = df["echeance"].map(date_francaise)
    df["Type d'amortissement"] = df["type_amortissement"].astype(str).str.strip().map(
        AMORTISSEMENTS)

    # Le taux s'écrit « 6.55% », « 6,55 % » ou « 6% » selon les titres. Restent
    # sans taux les seules lignes à taux variable (« TAUX DE BASE + SPREAD »).
    df["Taux facial"] = (df["Nom"].str.extract(r"(\d+(?:[.,]\d+)?)\s*%")[0]
                         .str.replace(",", ".", regex=False).astype(float) / 100)
    annees = df["Nom"].str.extract(r"(\d{4})\s*-\s*(\d{4})")
    df["Année d'émission"] = pd.to_numeric(annees[0], errors="coerce").astype("Int64")
    df["Année d'échéance"] = pd.to_numeric(annees[1], errors="coerce").astype("Int64")

    majuscule = df["Nom"].str.upper()
    df["Catégorie"] = np.where(
        majuscule.str.contains(r"\bTPCI\b|\bETAT\b|\bTRESOR\b|\bSUKUK\b|\bOAT\b|\bTP[A-Z]{2}\b"),
        "État / Souverain", "Privé / Institutionnel")

    df = df.sort_values(["Symbole", "Date"]).reset_index(drop=True)
    df["Périodicité du coupon (jours)"] = df.groupby("Symbole")["Prochain coupon"].transform(
        periode_coupon)
    df["Coupon couru"] = coupon_couru(
        df["Date"], df["Prochain coupon"], df["Périodicité du coupon (jours)"],
        df["Valeur nominale"], df["Taux facial"])
    df["Dirty price"] = df["Cours de référence"] + df["Coupon couru"].fillna(0)
    # L'amortissement rembourse du capital au pair : la baisse de nominal n'est
    # pas une perte, le benchmark la traite comme un flux (cf. construire_benchmark).
    df["Capital remboursé"] = (-df.groupby("Symbole")["Valeur nominale"].diff()
                               ).clip(lower=0) + 0.0  # + 0.0 : évite les « -0.0 »

    colonnes = [
        "Date", "Symbole", "Nom", "Catégorie", "Type d'amortissement",
        "Année d'émission", "Année d'échéance", "Taux facial",
        "Valeur nominale", "Capital remboursé",
        "Cours de référence", "Cours du jour", "Cours précédent",
        "Coté dans la séance", "Prochain coupon",
        "Périodicité du coupon (jours)", "Coupon couru", "Dirty price",
    ]
    log(f"  {ecartees} lignes du bloc redondant écartées, "
        f"{len(df)} lignes conservées")
    return df[colonnes]


def lisez_moi(df: pd.DataFrame) -> pd.DataFrame:
    cotes = df["Coté dans la séance"].mean()
    return pd.DataFrame([
        ("Source", "Bulletins officiels BRVM — extraction manuelle "
                   "cours_obligations_BRVM_2018_2025.xlsx"),
        ("Période", f"{df['Date'].min():%d/%m/%Y} au {df['Date'].max():%d/%m/%Y}"),
        ("Fréquence", f"{df['Date'].nunique()} dates, une par fin de mois "
                      "(quelques mois manquants en 2021)"),
        ("Obligations suivies", df["Symbole"].nunique()),
        ("Lignes", len(df)),
        ("Bloc redondant", "Chaque date figurait deux fois dans le fichier "
                           "source ; le second bloc, qui ne réécrivait que le "
                           "cours de référence sans les autres colonnes, a été "
                           "écarté."),
        ("Cours de référence", "Prix pied de coupon (clean price) en FCFA, à "
                               "comparer à la valeur nominale de la même ligne. "
                               "C'est le prix retenu pour l'indice."),
        ("Cours du jour / « NC »",
         f"Seules {cotes:.1%} des lignes ont fait l'objet d'une transaction "
         "dans la séance ; les autres sont « NC » (non coté) et le cours de "
         "référence y reporte le dernier cours traité."),
        ("Valeur nominale", "Nominal résiduel : il décroît pour les titres "
                            "amortissables (ACD, AC). « Capital remboursé » "
                            "isole la baisse d'un mois sur l'autre."),
        ("Coupon couru", "Absent du bulletin, reconstitué : nominal × taux "
                         "facial × jours écoulés depuis le dernier coupon / 365. "
                         "La périodicité est déduite de la suite des dates de "
                         "coupon de chaque titre (annuelle, semestrielle ou "
                         "trimestrielle)."),
        ("Prochain coupon", "Date lue dans le bulletin (format français "
                            "abrégé). Parfois périmée : elle est ramenée dans "
                            "la période en cours pour le calcul du couru."),
        ("Taux facial et années", "Extraits du libellé du titre "
                                  "(« TPCI 6.55% 2014-2022 »)."),
    ], columns=["Rubrique", "Détail"])


def ajuster_colonnes(writer: pd.ExcelWriter) -> None:
    for feuille in writer.book.worksheets:
        for colonnes in feuille.columns:
            longueur = max((len(str(c.value)) for c in colonnes if c.value), default=0)
            feuille.column_dimensions[colonnes[0].column_letter].width = min(
                max(longueur + 2, 12), 60)
        feuille.freeze_panes = "A2"


def main() -> None:
    df = nettoyer(charger_source())
    if df["Date"].nunique() < 80:
        raise ValueError(f"Historique BRVM suspect ({df['Date'].nunique()} dates)")

    DOSSIER.mkdir(parents=True, exist_ok=True)
    df.to_csv(DOSSIER / "historique_cours_brvm.csv", index=False, encoding="utf-8-sig")
    with pd.ExcelWriter(DOSSIER / "historique_cours_brvm.xlsx", engine="openpyxl",
                        datetime_format="yyyy-mm-dd") as writer:
        lisez_moi(df).to_excel(writer, sheet_name="Lisez-moi", index=False)
        df.to_excel(writer, sheet_name="Cours", index=False)
        ajuster_colonnes(writer)

    log(f"OK historique BRVM : {len(df)} lignes, {df['Symbole'].nunique()} obligations, "
        f"{df['Date'].nunique()} dates du {df['Date'].min():%d/%m/%Y} "
        f"au {df['Date'].max():%d/%m/%Y}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sortie_erreur("nettoyer_historique_brvm", exc)
