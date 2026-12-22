# -*- coding: utf-8 -*-
"""
Prépare des CSV « prêts pour la Business Intelligence » à partir des données
scrapées. Objectif : fournir à Power BI des fichiers aux colonnes propres,
valeurs numériques normalisées (séparateur décimal « . », sans espaces de
milliers) et dates au format ISO — pour que le modèle Power Query reste trivial
et robuste.

Sortie : data/_bi/*.csv (UTF-8, encodage sans BOM pour Web.Contents).
Ce script est appelé par run_all.py après les scrapers.
"""
import re

import numpy as np
import pandas as pd

import finance
from utils import DATA, log, sortie_erreur

BI = DATA / "_bi"

SRC = {
    "marche_secondaire": DATA / "umoa_titres" / "marche_secondaire" / "transactions_marche_secondaire.csv",
    "calendrier": DATA / "umoa_titres" / "calendrier_emissions" / "calendrier_emissions.csv",
    "courbes": DATA / "umoa_titres" / "courbes_taux" / "historique" / "courbes_taux_historique.csv",
    "brvm": DATA / "brvm" / "obligations" / "obligations_brvm_latest.csv",
    "emissions_passees": DATA / "umoa_titres" / "emissions_primaire" / "emissions_primaire.csv",
    "emissions_avenir": DATA / "umoa_titres" / "emissions_primaire" / "emissions_a_venir.csv",
    "emissions_planifiees": DATA / "umoa_titres" / "emissions_primaire" / "emissions_planifiees.csv",
}


def nombre(serie: pd.Series) -> pd.Series:
    """'241 767 670 014' ou '122,59' -> float. Gère espaces (dont insécables) et virgule décimale."""
    texte = (serie.astype(str)
             .str.replace(" ", "", regex=False)
             .str.replace(" ", "", regex=False)
             .str.replace(" ", "", regex=False))
    # Si la valeur utilise la virgule comme séparateur décimal (pas de point présent)
    a_virgule = texte.str.contains(",", regex=False) & ~texte.str.contains(".", regex=False)
    texte = texte.mask(a_virgule, texte.str.replace(",", ".", regex=False))
    texte = texte.str.replace(",", "", regex=False)  # virgules de milliers résiduelles
    return pd.to_numeric(texte, errors="coerce")


def preparer_marche_secondaire() -> pd.DataFrame:
    df = pd.read_csv(SRC["marche_secondaire"])
    df.columns = [re.sub(r"\s+", " ", str(c)).strip() for c in df.columns]
    renommage = {
        "Date de Transaction": "Date de transaction",
        "Emetteur": "Émetteur",
        "Isin": "ISIN",
        "Mode Amort.": "Mode amortissement",
        "Durée Résiduelle": "Durée résiduelle",
        "Ratio d'échange": "Ratio d'échange",
        "Date d'échéance": "Date d'échéance",
        "Prix Moyen": "Prix moyen",
        "Spread [prix Max-Prix Min]": "Spread",
        "Rendement Moyen": "Rendement moyen",
        "Nombre de Transaction": "Nombre de transactions",
        "Coupon Couru": "Coupon couru",
        "Volume Nominal Echangé": "Volume nominal échangé",
        "Intérêt Couru": "Intérêt couru",
        "Volume Global Echangé": "Volume global échangé",
    }
    df = df.rename(columns=renommage)
    for col in ["Encours", "Quantité", "Volume nominal échangé",
                "Intérêt couru", "Volume global échangé", "Nombre de transactions"]:
        df[col] = nombre(df[col])
    for col in ["Ratio d'échange", "Coupon", "Prix moyen", "Spread",
                "Rendement moyen", "Coupon couru"]:
        df[col] = nombre(df[col])
    df["Date de transaction"] = pd.to_datetime(df["Date de transaction"], errors="coerce")
    df["Date d'échéance"] = pd.to_datetime(df["Date d'échéance"], errors="coerce")

    # Le fichier amont encode certaines échéances sur deux chiffres d'année :
    # elles ressortent un siècle trop tôt (1930-03-06 pour 2030-03-06, alors que
    # la colonne « Durée résiduelle » de la source indique bien 9 ans). Sans
    # correction, ces lignes donnent des maturités résiduelles de -90 ans qui
    # faussent duration, convexité et toutes les moyennes pondérées.
    decalees = df["Date d'échéance"].notna() & (
        df["Date d'échéance"] < df["Date de transaction"])
    if decalees.any():
        df.loc[decalees, "Date d'échéance"] += pd.DateOffset(years=100)
        log(f"[marché secondaire] {int(decalees.sum())} échéances antérieures à "
            f"la transaction corrigées de +100 ans (année sur 2 chiffres).")

    df["Année"] = df["Date de transaction"].dt.year
    df["Volume global (Mds FCFA)"] = df["Volume global échangé"] / 1e9
    df = df.dropna(subset=["Date de transaction"]).reset_index(drop=True)

    # --- Analytics obligataires (conventions de marché, cf. finance.py) ---
    T = (df["Date d'échéance"] - df["Date de transaction"]).dt.days / 365.0
    df["Maturité résiduelle (années)"] = T.round(4)
    df["YTM"] = df["Rendement moyen"]  # rendement actuariel traité = YTM
    # Temps actuariel : Exact/Exact pour une OAT (Convention du marché secondaire,
    # § 10), Exact/365 pour un BAT. La colonne affichée ci-dessus reste calendaire.
    coupon = pd.to_numeric(df["Coupon"], errors="coerce")
    T_actuariel = [
        finance.annees_exact_exact(reglement, echeance) if c > 0 else t
        for t, c, reglement, echeance in zip(T, coupon, df["Date de transaction"],
                                             df["Date d'échéance"])
    ]
    met = pd.DataFrame([
        finance.metriques(t, c, y, m)
        for t, c, y, m in zip(T_actuariel, df["Coupon"], df["Rendement moyen"],
                              df["Mode amortissement"])
    ])
    df["Duration Macaulay"] = met["macaulay"].round(4)
    df["Duration modifiée"] = met["modifiee"].round(4)
    df["Convexité"] = met["convexite"].round(4)
    df["DV01 (FCFA / M nominal)"] = (met["dv01"] * 1e6).round(2)
    df["Sensibilité +100pb"] = (-met["modifiee"] * 0.01).round(6)
    df["Méthode"] = [finance.methode(c, m)
                     for c, m in zip(df["Coupon"], df["Mode amortissement"])]

    # --- Marqueurs de traitement (aucune ligne supprimée : les filtres se règlent à l'usage) ---
    # Transaction publiée deux fois à l'identique : la seconde occurrence est marquée.
    df["Doublon"] = df.duplicated(keep="first")
    # Rendement nul ou négatif : prix hors marché (ou saisie erronée) pour un titre public.
    df["Rendement nul ou négatif"] = df["Rendement moyen"].le(0).fillna(False)

    df["Date de transaction"] = df["Date de transaction"].dt.strftime("%Y-%m-%d")
    df["Date d'échéance"] = df["Date d'échéance"].dt.strftime("%Y-%m-%d")
    return df


def ajouter_score_qualite() -> None:
    """Ajoute à data/_bi/marche_secondaire.csv le score de fiabilité des prix (A cohérent, B à
    surveiller, C atypique, réglages par défaut de ``traitements.qualite_prix``) et les écarts à la
    courbe et à l'adjudication, pour les filtrer dans les outils de visualisation. Lancé après
    l'écriture des autres fichiers BI, que le calcul relit (courbes, primaire)."""
    import sys
    sys.path.insert(0, str(DATA.parent))
    from traitements import qualite_prix, chargement

    brutes = chargement.marche_secondaire()
    evaluees = qualite_prix.evaluer(brutes)
    chemin = BI / "marche_secondaire.csv"
    df = pd.read_csv(chemin, encoding="utf-8")
    if len(df) != len(evaluees):
        raise ValueError(f"score qualité : {len(evaluees)} lignes évaluées pour {len(df)} lignes")
    lettre = evaluees["Score"].astype(str).str[0].where(
        evaluees["Score"].isin(qualite_prix.ORDRE_SCORES), "N")
    df["Score qualité"] = lettre.map({"A": "A cohérent", "B": "B à surveiller",
                                      "C": "C atypique", "N": "Non évaluable"}).to_numpy()
    df["Écart courbe (pb)"] = evaluees["Écart courbe (pb)"].round(1).to_numpy()
    df["Écart adjudication (pb)"] = evaluees["Écart adjudication (pb)"].round(1).to_numpy()
    df.to_csv(chemin, index=False, encoding="utf-8")
    log(f"OK BI : score qualité du marché secondaire ({df['Score qualité'].value_counts().to_dict()})")


def preparer_calendrier() -> pd.DataFrame:
    df = pd.read_csv(SRC["calendrier"])
    # Historique de l'ancien flux (avec heure) et événements de l'API (date seule) cohabitent.
    df["Date"] = pd.to_datetime(df["Date"], errors="coerce", format="mixed")
    # Vide pour les événements de l'API refondue, qui ne publie pas d'horodatage.
    df["Derniere_modification"] = pd.to_datetime(df["Derniere_modification"], errors="coerce",
                                                 format="mixed")
    df = df.rename(columns={"Derniere_modification": "Dernière modification"})
    df["Année"] = df["Date"].dt.year
    df = df.dropna(subset=["Date"])
    df["Date"] = df["Date"].dt.strftime("%Y-%m-%d")
    df["Dernière modification"] = df["Dernière modification"].dt.strftime("%Y-%m-%d %H:%M")
    return df


def preparer_courbes() -> pd.DataFrame:
    df = pd.read_csv(SRC["courbes"])
    df = df.rename(columns={
        "Maturite": "Maturité",
        "Maturite_annees": "Maturité (années)",
        "Taux_zero_coupon": "Taux zéro coupon",
        "Taux_apres_lissage": "Taux après lissage",
    })
    df["Date"] = pd.to_datetime(df["Date"], errors="coerce")
    df = df.dropna(subset=["Date"])
    date_max = df["Date"].max()
    df["Dernière courbe"] = df["Date"].eq(date_max)

    # --- Spreads inter-pays par (Date, Maturité) ---
    grp = df.groupby(["Date", "Maturité (années)"])["Taux après lissage"]
    df["Taux moyen UEMOA"] = grp.transform("mean")
    df["Spread vs moyenne (pb)"] = ((df["Taux après lissage"] - df["Taux moyen UEMOA"]) * 10000).round(1)
    ci = (df[df["Pays"] == "Côte d'Ivoire"][["Date", "Maturité (années)", "Taux après lissage"]]
          .rename(columns={"Taux après lissage": "_ci"}))
    df = df.merge(ci, on=["Date", "Maturité (années)"], how="left")
    df["Spread vs Côte d'Ivoire (pb)"] = ((df["Taux après lissage"] - df["_ci"]) * 10000).round(1)
    df = df.drop(columns=["_ci"])

    df["Date"] = df["Date"].dt.strftime("%Y-%m-%d")
    return df


def preparer_courbes_pente(courbes: pd.DataFrame) -> pd.DataFrame:
    """Pente de la courbe (spreads de maturité) par (Date, Pays)."""
    piv = courbes.pivot_table(index=["Date", "Pays"], columns="Maturité (années)",
                              values="Taux après lissage")

    def taux(mat):
        return piv[mat] if mat in piv.columns else np.nan

    out = pd.DataFrame(index=piv.index)
    out["Taux 2 ans"] = taux(2.0)
    out["Taux 5 ans"] = taux(5.0)
    out["Taux 10 ans"] = taux(10.0)
    out["Pente 2-10 ans (pb)"] = ((out["Taux 10 ans"] - out["Taux 2 ans"]) * 10000).round(1)
    out["Pente 2-5 ans (pb)"] = ((out["Taux 5 ans"] - out["Taux 2 ans"]) * 10000).round(1)
    return out.reset_index()


def preparer_brvm() -> pd.DataFrame:
    df = pd.read_csv(SRC["brvm"])
    df = df.rename(columns={
        "Date émission": "Date d'émission",
        "Date maturité": "Date de maturité",
        "Cours du jour en valeur": "Cours du jour",
        "Dernier paiement (Date/Valeur du coupon)": "Dernier paiement",
    })
    df["Cours du jour"] = nombre(df["Cours du jour"])
    df["Coupon Couru"] = nombre(df.get("Coupon Couru", df.get("Coupon couru")))
    df = df.rename(columns={"Coupon Couru": "Coupon couru"})
    # Taux facial extrait du nom (ex. « ... 6,80% 2024-2029 »)
    df["Taux facial"] = (df["Nom"].astype(str)
                         .str.extract(r"(\d+[.,]\d+)\s*%")[0]
                         .str.replace(",", ".", regex=False)
                         .astype(float) / 100)
    # Catégorie d'émetteur (heuristique)
    nom = df["Nom"].astype(str).str.upper()
    df["Catégorie"] = "Privé / Institutionnel"
    df.loc[nom.str.contains(r"\bTPCI\b|\bETAT\b|\bTRESOR\b|\bSUKUK\b|\bOAT\b|\bTP[A-Z]{2}\b"),
           "Catégorie"] = "État / Souverain"
    return df


def preparer_emissions_primaire() -> pd.DataFrame:
    """Réunit les trois tableaux du marché primaire en une table unique.

    Les scrapers convertissent déjà les champs de l'API (``ref``/``dat``/``ech`` en
    dates ISO, ``mt``/``ms``/``mr`` en montants, ``tx``/``tm``/``tmp``/``rmp`` en %)
    vers les colonnes historiques ; on n'ajoute ici que les colonnes calculées
    attendues par les visuels Power BI. Correspondance complète : DOCUMENTATION.md.
    """
    sources = {
        "Passée": SRC["emissions_passees"],
        "À venir": SRC["emissions_avenir"],
        "Planifiée": SRC["emissions_planifiees"],
    }
    morceaux = []
    for categorie, chemin in sources.items():
        part = pd.read_csv(chemin)
        part.insert(0, "Catégorie", categorie)
        morceaux.append(part)
    df = pd.concat(morceaux, ignore_index=True)

    date = pd.to_datetime(df["Date de l'opération"], errors="coerce")
    df["Année"] = date.dt.year
    df["Mois"] = date.dt.to_period("M").astype(str).replace("NaT", "")
    df["Maturité (années)"] = (df["Maturité (mois)"] / 12).round(4)

    montant = df["Montant (millions FCFA)"]
    soumis = df["Montant soumis (millions FCFA)"]
    retenu = df["Montant retenu (millions FCFA)"]
    # Un rachat / échange est saisi en montant négatif dans la source.
    # Rachat anticipé : Règlement n° 06/2013/CM/UEMOA, art. 18.
    df["Opération de rachat"] = montant.lt(0).fillna(False)
    for libelle, serie in (("mis en adjudication", montant),
                           ("soumis", soumis), ("retenu", retenu)):
        df[f"Montant {libelle} (Mds FCFA)"] = (serie / 1e3).round(3)
    # Ratio par titre : montants soumis et retenus sont tous deux par titre.
    # Même formule que le « taux d'absorption » de l'Instruction n° 011-09-2015,
    # annexe 2 (souscriptions retenues / propositions de souscription).
    df["Taux de service"] = (retenu.abs() / soumis.abs().replace(0, np.nan)).round(4)

    df = _agreger_operations(df)

    # Les BAT sortent en rendement, les OAT en taux moyen pondéré : une seule
    # colonne de « taux de sortie » évite un DAX conditionnel côté rapport.
    df["Taux de sortie (%)"] = df["Taux moyen pondéré (%)"].fillna(
        df["Rendement moyen pondéré (%)"])
    return df


def _agreger_operations(df: pd.DataFrame) -> pd.DataFrame:
    """Agrégats au niveau de l'opération, sur les lignes présentes dans ``df``.

    ATTENTION : « Montant » est le montant annoncé de l'OPÉRATION, répété à
    l'identique sur chaque titre d'une émission simultanée (ES). Le sommer
    ligne à ligne le multiplierait par le nombre de titres, d'où ces agrégats
    et l'indicateur « Premier titre ».

    Le « Taux de couverture » (soumis / annoncé) suit la formule du « taux de
    souscription » de l'Instruction n° 011-09-2015, annexe 2 (propositions de
    souscription / montant mis en adjudication) ; le Règlement n° 06/2013/CM/UEMOA,
    art. 15, le range parmi les ratios de couverture du procès-verbal.
    """
    df = df.copy()
    cle = ["Opération", "Date de l'opération"]
    groupe = df.groupby(cle, dropna=False)
    annonce = groupe["Montant (millions FCFA)"].transform("max")
    soumis_op = groupe["Montant soumis (millions FCFA)"].transform("sum")
    retenu_op = groupe["Montant retenu (millions FCFA)"].transform("sum")
    df["Nombre de titres"] = groupe["Émetteur"].transform("size")
    df["Premier titre de l'opération"] = ~df.duplicated(subset=cle)
    df["Montant annoncé opération (Mds FCFA)"] = (annonce / 1e3).round(3)
    df["Montant soumis opération (Mds FCFA)"] = (soumis_op / 1e3).round(3)
    df["Montant retenu opération (Mds FCFA)"] = (retenu_op / 1e3).round(3)
    # Valeurs absolues : garde les ratios lisibles sur les rachats (montants < 0).
    df["Taux de couverture"] = (soumis_op.abs()
                                / annonce.abs().replace(0, np.nan)).round(4)
    return df


def filtrer_emissions_retenues(df: pd.DataFrame) -> pd.DataFrame:
    """Adjudications retenues pour l'analyse du marché primaire, dans cet ordre :

    1. lignes dont le « Rendement moyen pondéré (%) » (champ ``rmp`` de l'API) est vide
       ou négatif : retirées ;
    2. lignes dont le « Montant retenu (millions FCFA) » (``mr``) est vide ou négatif :
       retirées (rachats et échanges, saisis en montants négatifs, titres non servis) ;
    3. lignes dont la colonne « Précisions » (``pre``) est renseignée : retirées (échanges,
       obligations de relance, adjudications ciblées, bons COVID et BSR, rachats) ;
    4. lignes dont l'« État » (``eta``) n'est pas « réalisée » : retirées (garde-fou : une
       émission annulée, reportée ou à venir n'a normalement pas de rendement).

    Seules les lignes de catégorie « Passée » sont examinées : le flux des émissions
    planifiées du site refondu reprend aussi des opérations déjà réalisées, avec leur
    rendement, qui figurent déjà parmi les passées (elles seraient comptées deux fois).
    Les agrégats par opération (« Premier titre », montants soumis et retenus, nombre de
    titres) sont recalculés sur les seules lignes gardées ; le montant annoncé reste celui
    publié. Le fichier complet ``emissions_primaire.csv`` n'est pas modifié.

    Textes de référence (docs/textes_et_code.md) : le rachat anticipé relève du
    Règlement n° 06/2013/CM/UEMOA, art. 18 ; l'adjudication ciblée est une émission
    réservée aux SVT, « procédure d'adjudication restreinte » (Manuel des avantages
    concédés aux SVT, décembre 2015, partie « Adjudications ciblées », point 1 ;
    Charte des SVT, art. 8). Les retirer laisse les seules adjudications ouvertes.
    """
    etapes = (
        ("rendement moyen pondéré vide ou négatif", "Rendement moyen pondéré (%)"),
        ("montant retenu vide ou négatif", "Montant retenu (millions FCFA)"),
    )
    garde = df
    if "Catégorie" in garde.columns:
        passee = garde["Catégorie"] == "Passée"
        log(f"   primaire retenu : {int((~passee).sum())} lignes retirées (à venir ou planifiées)")
        garde = garde[passee]
    for libelle, colonne in etapes:
        valeur = pd.to_numeric(garde[colonne], errors="coerce")
        retirees = int((valeur.isna() | (valeur < 0)).sum())
        garde = garde[valeur.notna() & (valeur >= 0)]
        log(f"   primaire retenu : {retirees} lignes retirées ({libelle})")
    # L'API renvoie null pour une précision absente : lue comme NaN, donc vide ici.
    precision = garde["Précisions"].fillna("").astype(str).str.strip()
    log(f"   primaire retenu : {int((precision != '').sum())} lignes retirées (précision renseignée)")
    garde = garde[precision == ""]
    if "État" in garde.columns:
        etat = garde["État"].fillna("").astype(str).str.strip().str.lower()
        log(f"   primaire retenu : {int((etat != 'réalisée').sum())} lignes retirées "
            f"(état autre que réalisée)")
        garde = garde[etat == "réalisée"]
    return _agreger_operations(garde.reset_index(drop=True))


def main() -> None:
    BI.mkdir(parents=True, exist_ok=True)
    courbes = preparer_courbes()
    primaire = preparer_emissions_primaire()
    sorties = {
        "marche_secondaire.csv": preparer_marche_secondaire(),
        "calendrier_emissions.csv": preparer_calendrier(),
        "courbes_taux.csv": courbes,
        "courbes_pente.csv": preparer_courbes_pente(courbes),
        "brvm_obligations.csv": preparer_brvm(),
        "emissions_primaire.csv": primaire,
        "emissions_primaire_retenues.csv": filtrer_emissions_retenues(primaire),
    }
    for nom_fichier, df in sorties.items():
        df.to_csv(BI / nom_fichier, index=False, encoding="utf-8")
        log(f"OK BI : {nom_fichier} ({len(df)} lignes, {len(df.columns)} colonnes)")
    ajouter_score_qualite()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sortie_erreur("preparer_donnees_bi", exc)
