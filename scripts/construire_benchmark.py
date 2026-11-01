# -*- coding: utf-8 -*-
"""
Benchmark obligataire : indice base 100 au 01/01/2020.

Implémente le mode opératoire « Construction des indices de références »
(S. KABORE, 10/05/2024), section II.2 « Indice de référence Obligation » :

  * **Sous-indice non coté** (poids 70 %) — titres publics UMOA. Univers découpé
    en 29 classes de maturité résiduelle ; chaque classe reçoit le rendement
    moyen pondéré des adjudications du marché primaire sur une **année
    glissante**. Rééquilibrage au 1er jour ouvré du mois, taux figé pour le
    reste du mois. Indice équipondéré (1/29), rendement d'intérêt uniquement.
  * **Sous-indice coté** (poids 30 %) — obligations cotées à la BRVM. Indice
    équipondéré à rééquilibrage journalier, rendement total
    (variation de clean price + incrément de coupon couru) rapporté au dirty
    price de la veille.
  * **Indice obligataire** — composite 30 % coté / 70 % non coté.

Le benchmark est publié sur une **grille mensuelle** (fin de mois), base 100 au
31/12/2019 — l'indice vaut donc 100 à l'ouverture de 2020, et le § II.1 du mode
opératoire retient lui-même le 31 décembre N-1 comme référence annuelle. La
grille est mensuelle parce que c'est le pas des cours obligataires BRVM
disponibles (bulletins de fin de mois) et celui du rééquilibrage de l'indice non
coté ; le détail quotidien de l'indice non coté reste publié à part.

Écarts au mode opératoire, imposés par les données disponibles ou par la
cohérence financière — tous documentés dans la feuille « Méthodologie » :

  1. La note ne dit pas quoi faire d'une classe de maturité sans adjudication
     sur l'année glissante. Or seules ~14 des 29 classes sont réellement
     alimentées (les émissions se concentrent sur les ténors standards : 3 mois,
     6 mois, 1 an, 3 ans, 5 ans, 7 ans). Les classes vides sont **interpolées
     linéairement** sur la maturité équivalente à partir des classes alimentées.
  2. Le composite est calculé en **pondérant les rendements** de chaque période
     (30/70) plutôt que les niveaux d'indice. C'est la traduction exacte du
     rééquilibrage périodique annoncé au § I.3, et cela reste défini quand les
     deux sous-indices n'ont pas la même date de base.
  3. La note écrit le rendement d'intérêt comme un incrément de coupon couru.
     Il est donc accru en **jours calendaires** (base 365), et non par jour
     ouvré : sur une année complète, la performance de l'indice non coté égale
     bien le taux moyen des classes.
  4. Le rendement du coté intègre le **capital remboursé** des titres
     amortissables. Sans cela, la baisse de nominal d'un titre ACD/AC serait
     comptée comme une perte de cours alors qu'il s'agit d'un remboursement au
     pair.

Sortie : data/benchmark/benchmark_obligataire.xlsx
"""
import datetime as dt
import glob

import numpy as np
import pandas as pd

from utils import DATA, log, sortie_erreur

DOSSIER = DATA / "benchmark"
# Base au dernier jour de 2019 : l'indice vaut 100 à l'ouverture de 2020, et le
# § II.1 du mode opératoire ancre lui-même ses rendements au 31 décembre N-1.
DATE_BASE = pd.Timestamp("2019-12-31")
DEBUT_PUBLICATION = pd.Timestamp("2020-01-01")
VALEUR_BASE = 100.0
# Au-delà, une variation de cours d'un titre quasi au pair traduit un événement
# de capital non capté (amortissement d'un titre absent de l'historique) plutôt
# qu'un mouvement de marché : la ligne est écartée du calcul de la période.
SEUIL_ABERRANT = 0.10
POIDS_COTE = 0.30
POIDS_NON_COTE = 0.70
FENETRE_GLISSANTE = pd.DateOffset(years=1)

# Découpage en 29 classes de maturité résiduelle (annexe technique II.2).
# « Maturité équivalente » = borne haute de la classe ; la dernière classe
# (« > à 7 ans ») est représentée par 10 ans, ténor long usuel de l'UMOA.
BORNES = [0.0] + [0.25 * k for k in range(1, 29)] + [15.0]
EQUIVALENTES = [0.25 * k for k in range(1, 29)] + [10.0]


def libelle_classe(borne: float) -> str:
    annees, mois = int(borne), round((borne - int(borne)) * 12)
    if borne >= 10:
        return "> à 7 ans"
    if annees == 0:
        return f"{mois} mois"
    texte = "1 an" if annees == 1 else f"{annees} ans"
    return texte if mois == 0 else f"{texte} {mois} mois"


LIBELLES = [libelle_classe(b) for b in EQUIVALENTES]
N_CLASSES = len(LIBELLES)


# --------------------------------------------------------------------------
# Sous-indice non coté — titres publics UMOA (marché primaire)
# --------------------------------------------------------------------------

def adjudications() -> pd.DataFrame:
    """Adjudications réalisées, avec maturité et taux exploitables.

    Source : les adjudications retenues (``data/_bi/emissions_primaire_retenues.csv``, filtre de
    ``preparer_donnees_bi.filtrer_emissions_retenues``) : rendement moyen pondéré et montant retenu
    renseignés et positifs, sans précision (ni échange, ni obligation de relance, ni adjudication
    ciblée, ni rachat).
    """
    df = pd.read_csv(DATA / "_bi" / "emissions_primaire_retenues.csv")
    df = df[(df["Catégorie"] == "Passée")
            & (df["État"] == "réalisée")
            & (~df["Opération de rachat"])].copy()

    df["Date"] = pd.to_datetime(df["Date de l'opération"], errors="coerce")
    valeur = pd.to_datetime(df["Date de valeur"], errors="coerce").fillna(df["Date"])
    echeance = pd.to_datetime(df["Échéance"], errors="coerce")

    # La colonne « Maturité (mois) » de la source contient des saisies erronées
    # (364 « mois » pour 364 jours, valeurs négatives) : on la garde en repli
    # seulement, la durée calculée depuis l'échéance est bien plus fiable.
    maturite = (echeance - valeur).dt.days / 365.25
    df["Maturité"] = maturite.fillna(df["Maturité (mois)"] / 12)

    df["Taux"] = df["Taux de sortie (%)"] / 100
    df["Poids"] = df["Montant retenu (millions FCFA)"]

    df = df[df["Date"].notna() & df["Taux"].between(0, 0.30, inclusive="neither")
            & df["Maturité"].between(0, 15, inclusive="right")
            & df["Poids"].gt(0)]
    return df[["Date", "Maturité", "Taux", "Poids"]].reset_index(drop=True)


def taux_par_classe(operations: pd.DataFrame, fin: pd.Timestamp) -> tuple:
    """Taux moyen pondéré de chaque classe sur l'année glissant jusqu'à `fin`.

    Retourne (taux des 29 classes, masque des classes réellement alimentées).
    Les classes sans adjudication sont interpolées linéairement sur la maturité
    équivalente (extrapolation plate au-delà des classes alimentées).
    """
    fenetre = operations[operations["Date"].between(fin - FENETRE_GLISSANTE, fin,
                                                    inclusive="left")]
    taux = np.full(N_CLASSES, np.nan)
    if not fenetre.empty:
        classe = pd.cut(fenetre["Maturité"], bins=BORNES, labels=False, right=True)
        for indice, groupe in fenetre.groupby(classe):
            taux[int(indice)] = np.average(groupe["Taux"], weights=groupe["Poids"])

    alimentees = ~np.isnan(taux)
    if alimentees.sum() < 2:
        return taux, alimentees
    equivalentes = np.array(EQUIVALENTES)
    taux = np.interp(equivalentes, equivalentes[alimentees], taux[alimentees])
    return taux, alimentees


def indice_non_cote(jours: pd.DatetimeIndex) -> tuple:
    """Série quotidienne de l'indice non coté + détail mensuel des classes."""
    operations = adjudications()

    # Taux figé au 1er jour ouvré de chaque mois, appliqué tout le mois.
    mois = pd.Series(jours).dt.to_period("M")
    premiers = pd.Series(jours).groupby(mois).min()

    taux_mensuel, detail = {}, []
    for periode, premier_jour in premiers.items():
        taux, alimentees = taux_par_classe(operations, premier_jour)
        moyen = float(np.nanmean(taux)) if np.isfinite(taux).any() else np.nan
        taux_mensuel[periode] = moyen
        detail.append({"Mois": str(periode),
                       "Date de rééquilibrage": premier_jour.date(),
                       "Classes alimentées": int(alimentees.sum()),
                       "Taux moyen des 29 classes": moyen,
                       **{libelle: taux[i] for i, libelle in enumerate(LIBELLES)}})

    taux_jour = mois.map(taux_mensuel).to_numpy()
    # Incrément de coupon couru : accru en jours calendaires, base 365.
    ecart = np.diff(jours.to_numpy()).astype("timedelta64[D]").astype(float)
    rendement = np.concatenate([[0.0], taux_jour[1:] * ecart / 365.0])

    serie = pd.DataFrame({
        "Date": jours,
        "Taux annuel retenu": taux_jour,
        "Rendement quotidien": rendement,
        "Indice non coté": VALEUR_BASE * np.cumprod(1 + rendement),
    })
    return serie, pd.DataFrame(detail)


# --------------------------------------------------------------------------
# Sous-indice coté — obligations BRVM
# --------------------------------------------------------------------------

def nombre(serie: pd.Series) -> pd.Series:
    return pd.to_numeric(serie.astype(str)
                         .str.replace(r"[\s  ]", "", regex=True)
                         .str.replace(",", ".", regex=False), errors="coerce")


def panel_historique() -> pd.DataFrame:
    """Bulletins mensuels 2018-2025, nettoyés par nettoyer_historique_brvm.py."""
    chemin = DATA / "brvm" / "obligations" / "historique" / "historique_cours_brvm.csv"
    if not chemin.exists():
        log("::warning::[benchmark] Historique BRVM nettoyé absent : lancer "
            "d'abord nettoyer_historique_brvm.py.")
        return pd.DataFrame()
    df = pd.read_csv(chemin)
    df["Date"] = pd.to_datetime(df["Date"], errors="coerce")
    df = df.rename(columns={"Cours de référence": "Prix",
                            "Valeur nominale": "Nominal"})
    df["Segment"] = "Historique mensuel"
    return df[["Date", "Symbole", "Prix", "Coupon couru", "Nominal",
               "Taux facial", "Capital remboursé", "Segment"]]


def panel_archives() -> pd.DataFrame:
    """Archives quotidiennes constituées par le dépôt depuis juillet 2026."""
    fichiers = sorted(glob.glob(str(DATA / "brvm" / "obligations" / "archives" / "*.xlsx")))
    lignes = []
    for fichier in fichiers:
        jour = pd.read_excel(fichier)
        jour["Date"] = pd.to_datetime(jour["Date de cotation"], errors="coerce")
        jour["Symbole"] = jour["Code obligation"].astype(str).str.strip()
        jour["Prix"] = nombre(jour["Cours du jour en valeur"])
        jour["Coupon couru"] = nombre(jour["Coupon Couru"])
        jour["Taux facial"] = (
            jour["Nom"].astype(str).str.extract(r"(\d+(?:[.,]\d+)?)\s*%")[0]
            .str.replace(",", ".", regex=False).astype(float) / 100)
        # « BOA 6.25% 2012-2017 » : la BRVM laisse les lignes échues au tableau,
        # cours et coupon couru figés. Le rééquilibrage prévu au mode opératoire
        # les fait sortir de l'indice.
        annee_fin = pd.to_numeric(
            jour["Nom"].astype(str).str.extract(r"\d{4}\s*[-–]\s*(\d{4})")[0],
            errors="coerce")
        jour = jour[annee_fin >= jour["Date"].dt.year]
        lignes.append(jour[["Date", "Symbole", "Prix", "Coupon couru", "Taux facial"]])

    if not lignes:
        return pd.DataFrame()
    panel = pd.concat(lignes, ignore_index=True)
    # Le tableau quotidien ne publie pas le nominal résiduel : le prix en tient
    # lieu pour l'accrual (les titres cotent à quelques % du pair) et le capital
    # remboursé n'est pas identifiable — les amortissements sont écartés par le
    # filtre des variations aberrantes.
    panel["Nominal"] = panel["Prix"]
    panel["Capital remboursé"] = 0.0
    panel["Segment"] = "Archives quotidiennes"
    return panel.drop_duplicates(["Date", "Symbole"], keep="last")


def rendements_cote(panel: pd.DataFrame) -> pd.DataFrame:
    """Rendement total équipondéré, calculé segment par segment.

    Pour chaque titre et chaque couple d'observations consécutives :

        r = [ΔPrix + capital remboursé + intérêt] / (Prix + couru) de la veille

    L'intérêt est l'incrément de coupon couru ; le mois où le coupon est
    détaché, cet incrément devient négatif et est remplacé par l'accrual
    analytique (nominal × taux × jours / 365), qui est la vraie rémunération de
    la période — le détachement lui-même est neutre en rendement total.
    """
    if panel.empty:
        return pd.DataFrame(columns=["Date", "Rendement coté", "Nombre de lignes",
                                     "Segment", "Jours"])

    panel = panel.dropna(subset=["Date", "Prix"]).sort_values(["Symbole", "Date"])
    groupe = panel.groupby(["Segment", "Symbole"], sort=False)

    precedent = groupe.shift(1)
    jours = (panel["Date"] - precedent["Date"]).dt.days

    accrual = (precedent["Nominal"] * precedent["Taux facial"] * jours / 365.0)
    increment = panel["Coupon couru"] - precedent["Coupon couru"]
    interet = increment.where(increment >= 0, accrual).fillna(accrual)

    dirty = precedent["Prix"] + precedent["Coupon couru"].fillna(0)
    variation = (panel["Prix"] - precedent["Prix"]
                 + panel["Capital remboursé"].fillna(0) + interet.fillna(0))
    rendement = (variation / dirty).replace([np.inf, -np.inf], np.nan)

    valide = rendement.notna() & rendement.abs().le(SEUIL_ABERRANT) & jours.gt(0)
    ecartes = int((rendement.notna() & ~valide).sum())
    if ecartes:
        log(f"  {ecartes} variations aberrantes écartées "
            f"(> {SEUIL_ABERRANT:.0%} sur la période, amortissements non captés)")

    detail = panel.loc[valide, ["Date", "Segment"]].copy()
    detail["Rendement"] = rendement[valide]
    detail["Jours"] = jours[valide]

    serie = (detail.groupby(["Date", "Segment"], as_index=False)
             .agg(**{"Rendement coté": ("Rendement", "mean"),
                     "Nombre de lignes": ("Rendement", "size"),
                     "Jours": ("Jours", "median")}))
    return serie.sort_values("Date").reset_index(drop=True)


def indice_cote() -> pd.DataFrame:
    """Série du sous-indice coté, historique mensuel puis archives quotidiennes."""
    sources = [p for p in (panel_historique(), panel_archives()) if not p.empty]
    if not sources:
        return pd.DataFrame()
    serie = rendements_cote(pd.concat(sources, ignore_index=True))
    if serie.empty:
        return serie
    serie["Indice coté"] = VALEUR_BASE * (1 + serie["Rendement coté"]).cumprod()
    return serie


# --------------------------------------------------------------------------
# Composite et statistiques
# --------------------------------------------------------------------------

def cumuler_par_mois(serie: pd.DataFrame, colonne: str) -> pd.Series:
    """Compose les rendements d'une période en un rendement mensuel."""
    mois = serie["Date"].dt.to_period("M")
    return serie.groupby(mois)[colonne].apply(lambda r: (1 + r).prod() - 1)


def composer(non_cote: pd.DataFrame, cote: pd.DataFrame) -> pd.DataFrame:
    """Benchmark mensuel : 30 % coté / 70 % non coté, base 100 au 31/12/2019."""
    grille = pd.period_range(DATE_BASE.to_period("M"),
                             pd.Timestamp.today().to_period("M"), freq="M")
    df = pd.DataFrame({"Mois": grille})
    # Le mois en cours est incomplet : on le date d'aujourd'hui plutôt que de
    # publier une ligne à une date future.
    df["Date"] = df["Mois"].dt.to_timestamp(how="end").dt.normalize().clip(
        upper=pd.Timestamp.today().normalize())

    df["Rendement non coté"] = df["Mois"].map(
        cumuler_par_mois(non_cote, "Rendement quotidien")).astype(float)
    if not cote.empty:
        df["Rendement coté"] = df["Mois"].map(
            cumuler_par_mois(cote, "Rendement coté")).astype(float)
        df["Lignes cotées"] = df["Mois"].map(
            cote.groupby(cote["Date"].dt.to_period("M"))["Nombre de lignes"].max())
    else:
        df["Rendement coté"] = np.nan
        df["Lignes cotées"] = np.nan

    # Le mois de base ne porte aucun rendement : l'indice y vaut 100.
    base = df["Mois"] == DATE_BASE.to_period("M")
    df.loc[base, ["Rendement non coté", "Rendement coté"]] = 0.0

    # Quand le coté manque (bulletins absents), le composite se replie sur le
    # seul sous-indice disponible plutôt que d'interrompre la série. La colonne
    # « Couverture » signale ces périodes.
    couvert = df["Rendement coté"].notna()
    df["Rendement obligataire"] = np.where(
        couvert,
        POIDS_COTE * df["Rendement coté"] + POIDS_NON_COTE * df["Rendement non coté"],
        df["Rendement non coté"])
    df["Couverture"] = np.where(couvert, "Coté + non coté",
                                "Non coté seul (bulletin BRVM manquant)")
    df.loc[base, "Couverture"] = "Base"

    for niveau, rendement in [("Indice non coté", "Rendement non coté"),
                              ("Indice coté", "Rendement coté"),
                              ("Indice obligataire (30/70)", "Rendement obligataire")]:
        df[niveau] = VALEUR_BASE * (1 + df[rendement].fillna(0)).cumprod()
    # Le niveau du coté n'a de sens que sur les mois réellement observés.
    df.loc[~couvert & ~base, "Indice coté"] = np.nan
    df["Indice coté"] = df["Indice coté"].ffill()

    df["Année"] = df["Date"].dt.year
    return df[df["Date"] >= DATE_BASE].reset_index(drop=True)


def performances(serie: pd.DataFrame) -> pd.DataFrame:
    """Performance annuelle et volatilité annualisée de chaque indice."""
    lignes = []
    colonnes = [("Indice obligataire (30/70)", "Rendement obligataire"),
                ("Indice non coté", "Rendement non coté"),
                ("Indice coté", "Rendement coté")]
    for niveau, rendement in colonnes:
        if serie[niveau].notna().sum() < 2:
            continue
        for annee, bloc in serie.groupby("Année"):
            mensuels = bloc[rendement].dropna()
            if mensuels.empty:
                continue
            lignes.append({
                "Indice": niveau,
                "Année": int(annee),
                "Performance": round((1 + mensuels).prod() - 1, 6),
                # 12 mois par an : la volatilité mensuelle s'annualise en √12.
                "Volatilité annualisée": round(mensuels.std() * np.sqrt(12), 6),
                "Valeur fin d'année": round(bloc[niveau].dropna().iloc[-1], 4)
                if bloc[niveau].notna().any() else np.nan,
                "Mois observés": len(mensuels),
            })
    return pd.DataFrame(lignes).sort_values(["Indice", "Année"]).reset_index(drop=True)


def methodologie(serie: pd.DataFrame, classes: pd.DataFrame) -> pd.DataFrame:
    cote = serie["Rendement coté"].notna()
    debut_cote = serie.loc[cote, "Date"].min() if cote.any() else None
    couverture = classes["Classes alimentées"].mean() if not classes.empty else np.nan
    return pd.DataFrame([
        ("Référence", "Mode opératoire de construction des indices — "
                      "S. KABORE, 10/05/2024, § II.2"),
        ("Date de base", DATE_BASE.date().isoformat()),
        ("Valeur de base", VALEUR_BASE),
        ("Pondérations", f"{POIDS_COTE:.0%} coté / {POIDS_NON_COTE:.0%} non coté"),
        ("Période couverte", f"{serie['Date'].min():%d/%m/%Y} au "
                             f"{serie['Date'].max():%d/%m/%Y}"),
        ("Pas de temps", "Mensuel (fin de mois). C'est le pas des bulletins de "
                         "cours BRVM disponibles et celui du rééquilibrage de "
                         "l'indice non coté. Le détail quotidien de l'indice "
                         "non coté figure dans la feuille « Détail quotidien »."),
        ("Sous-indice non coté", "Disponible sur toute la période."),
        ("Sous-indice coté", f"Disponible à partir du {debut_cote:%d/%m/%Y}."
                             if debut_cote is not None
                             else "Indisponible : aucune donnée BRVM."),
        ("Sources du sous-indice coté",
         "Bulletins mensuels BRVM 2018-2025 (import manuel nettoyé par "
         "nettoyer_historique_brvm.py), puis archives quotidiennes constituées "
         "par ce dépôt depuis juillet 2026."),
        ("LIMITE — mois BRVM manquants",
         f"{int((~cote).sum())} mois de la période sont sans bulletin de cours "
         "(quelques mois de 2021, et janvier à juin 2026 : la BRVM ne publie "
         "pas d'historique et le dépôt n'archivait pas encore). Sur ces mois, "
         "le composite se replie sur le seul indice non coté au lieu "
         "d'interrompre la série ; la colonne « Couverture » les signale."),
        ("ÉCART — classes vides",
         f"Seules {couverture:.1f} des {N_CLASSES} classes de maturité sont "
         "alimentées en moyenne par les adjudications sur une année glissante "
         "(les émissions se concentrent sur les ténors standards). Les classes "
         "vides sont interpolées linéairement sur la maturité équivalente ; "
         "le mode opératoire est muet sur ce point."),
        ("ÉCART — composite",
         "Le composite pondère les rendements mensuels (30/70) et non les "
         "niveaux d'indice : c'est la traduction du rééquilibrage périodique "
         "du § I.3, et cela reste défini quand les deux sous-indices n'ont pas "
         "la même date de base."),
        ("ÉCART — base de calcul du couru",
         "Le rendement d'intérêt est accru en jours calendaires (base 365), "
         "conformément à la définition du coupon couru retenue au § II.2."),
        ("ÉCART — capital remboursé",
         "Le rendement du coté intègre le capital remboursé des titres "
         "amortissables (ACD, AC). Sans cela, la baisse du nominal serait "
         "comptée comme une perte de cours alors qu'il s'agit d'un "
         "remboursement au pair."),
        ("ÉCART — détachement de coupon",
         "Le mois du détachement, l'incrément de coupon couru devient négatif : "
         "il est remplacé par l'accrual analytique (nominal × taux × jours / "
         "365), qui est la vraie rémunération de la période. Le détachement "
         "lui-même est neutre en rendement total."),
        ("Filtre des variations aberrantes",
         f"Une variation de plus de {SEUIL_ABERRANT:.0%} sur une période "
         "traduit, pour des titres cotant au pair, un événement de capital non "
         "capté plutôt qu'un mouvement de marché : la ligne est écartée du "
         "calcul de cette période (l'indice restant équipondéré, l'exclusion "
         "est sans biais)."),
        ("ÉCART — maturité des adjudications",
         "La colonne « Maturité (mois) » de la source UMOA-Titres contient des "
         "saisies erronées ; la maturité est recalculée par différence entre "
         "l'échéance et la date de valeur."),
        ("Filtre BRVM",
         "Les lignes échues, laissées au tableau des cours avec un cours et un "
         "coupon couru figés, sont exclues (année de maturité lue dans le nom "
         "de l'obligation)."),

        # Le dépôt documente 5 limites de la méthodologie elle-même
        # (Limites_Methodologie_Benchmark_Obligataire.md). L'indice ci-dessous
        # applique le mode opératoire tel qu'il est écrit : ces limites sont
        # rappelées ici pour que le lecteur sache ce que l'indice ne mesure pas.
        ("LIMITES DE LA MÉTHODOLOGIE",
         "Cinq limites sont documentées dans "
         "Limites_Methodologie_Benchmark_Obligataire.md. Cet indice applique le "
         "mode opératoire tel qu'il est écrit ; les limites 1 à 4 ci-dessous "
         "sont donc reproduites, elles ne sont pas corrigées."),
        ("Limite 1 — équipondération du coté",
         "Le 1/N ignore l'encours et la liquidité de chaque ligne : l'indice "
         "n'est pas répliquable à coût nul."),
        ("Limite 2 — pas d'effet prix au non coté",
         "L'indice non coté est un carry pur, sans composante prix : toute "
         "mesure de risque de taux qui en dérive (tracking error, duration "
         "implicite) est structurellement biaisée. La feuille « Performances » "
         "le montre — sa volatilité annualisée est plusieurs fois inférieure à "
         "celle du sous-indice coté, qui intègre lui les variations de cours."),
        ("Limite 3 — dernière classe trop large",
         "Une seule classe couvre 7 à 15 ans, alors que les sensibilités y "
         "diffèrent fortement. Le taux de cette classe est ici représenté par "
         "la maturité équivalente 10 ans."),
        ("Limite 4 — pondération 30/70 uniforme",
         "La même pondération est appliquée à tous les fonds, quelle que soit "
         "leur exposition réelle coté / gré à gré."),
        ("Limite 5 — chaînage du coté : neutralisée",
         "Le rendement quotidien du sous-indice coté est calculé sur le seul "
         "univers présent en j et en j-1. Une entrée ou une sortie de ligne ne "
         "crée donc aucun saut de rendement non économique, contrairement au "
         "risque signalé par la note de limites."),
        ("Généré le", dt.datetime.now().strftime("%d/%m/%Y %H:%M")),
    ], columns=["Rubrique", "Détail"])


def ajuster_colonnes(writer: pd.ExcelWriter) -> None:
    for feuille in writer.book.worksheets:
        for colonnes in feuille.columns:
            longueur = max((len(str(c.value)) for c in colonnes if c.value), default=0)
            feuille.column_dimensions[colonnes[0].column_letter].width = min(
                max(longueur + 2, 10), 60)
        feuille.freeze_panes = "A2"


def main() -> None:
    jours = pd.bdate_range(DATE_BASE, pd.Timestamp.today().normalize())
    non_cote, classes = indice_non_cote(jours)
    cote = indice_cote()
    if cote.empty:
        log("::warning::[benchmark] Aucune donnée BRVM : sous-indice coté et "
            "composite 30/70 non calculés.")
    else:
        log(f"Sous-indice coté : {len(cote)} observations du "
            f"{cote['Date'].min():%d/%m/%Y} au {cote['Date'].max():%d/%m/%Y} "
            f"({', '.join(sorted(cote['Segment'].unique()))})")

    serie = composer(non_cote, cote)
    stats = performances(serie)
    derniere = serie.iloc[-1]
    log(f"Benchmark au {derniere['Date']:%d/%m/%Y} (base 100 au "
        f"{DATE_BASE:%d/%m/%Y}) : obligataire {derniere['Indice obligataire (30/70)']:.2f}"
        f" | non coté {derniere['Indice non coté']:.2f}"
        f" | coté {derniere['Indice coté']:.2f}")

    colonnes = ["Date", "Mois", "Indice obligataire (30/70)", "Indice coté",
                "Indice non coté", "Rendement obligataire", "Rendement coté",
                "Rendement non coté", "Lignes cotées", "Couverture"]
    principal = serie[[c for c in colonnes if c in serie.columns]].copy()
    principal["Mois"] = principal["Mois"].astype(str)

    quotidien = non_cote.rename(columns={"Rendement quotidien": "Rendement non coté"})
    quotidien = quotidien[quotidien["Date"] >= DEBUT_PUBLICATION]

    DOSSIER.mkdir(parents=True, exist_ok=True)
    fichier = DOSSIER / "benchmark_obligataire.xlsx"
    with pd.ExcelWriter(fichier, engine="openpyxl", datetime_format="yyyy-mm-dd") as writer:
        methodologie(serie, classes).to_excel(writer, sheet_name="Méthodologie", index=False)
        principal.to_excel(writer, sheet_name="Indice obligataire", index=False)
        stats.to_excel(writer, sheet_name="Performances", index=False)
        classes.to_excel(writer, sheet_name="Taux par classe", index=False)
        quotidien.to_excel(writer, sheet_name="Détail quotidien", index=False)
        ajuster_colonnes(writer)

    principal.to_csv(DOSSIER / "benchmark_obligataire.csv", index=False, encoding="utf-8")
    log(f"OK benchmark : {len(principal)} mois, {fichier.name}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sortie_erreur("construire_benchmark", exc)
