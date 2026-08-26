# -*- coding: utf-8 -*-
"""
Résumé technique des deux marchés obligataires suivis par le dépôt :

  * le **marché des titres publics UMOA** — primaire (adjudications) et
    secondaire (transactions de gré à gré), plus les courbes de taux ;
  * le **marché obligataire coté de la BRVM**.

Le fichier agrège les CSV « prêts pour la BI » (`data/_bi/`) en tableaux de
synthèse destinés à la lecture directe : indicateurs clés, séries annuelles,
ventilations par pays / émetteur, courbe d'adjudication par classe de maturité
et contrôle de fraîcheur des sources.

Il est régénéré à chaque exécution du pipeline, donc s'actualise avec les
données. À lancer après `preparer_donnees_bi.py`.

Sortie : data/synthese/resume_technique_marches.xlsx
"""
import datetime as dt

import numpy as np
import pandas as pd

from utils import DATA, log, sortie_erreur

DOSSIER = DATA / "synthese"
BI = DATA / "_bi"
FENETRE_MOIS = 12

# Classes de maturité du mode opératoire benchmark (§ II.2), reprises ici pour
# publier la courbe d'adjudication sous la forme exacte qu'attend l'indice.
BORNES = [0.0] + [0.25 * k for k in range(1, 29)] + [15.0]
EQUIVALENTES = [0.25 * k for k in range(1, 29)] + [10.0]


def charger(nom: str) -> pd.DataFrame:
    return pd.read_csv(BI / f"{nom}.csv")


def moyenne_ponderee(valeurs: pd.Series, poids: pd.Series) -> float:
    masque = valeurs.notna() & poids.notna() & poids.gt(0)
    if not masque.any():
        return np.nan
    return float(np.average(valeurs[masque], weights=poids[masque]))


# --------------------------------------------------------------------------
# Marché primaire — adjudications UMOA-Titres
# --------------------------------------------------------------------------

def primaire() -> pd.DataFrame:
    df = charger("emissions_primaire")
    df = df[(df["Catégorie"] == "Passée") & (df["État"] == "réalisée")].copy()
    df["Date"] = pd.to_datetime(df["Date de l'opération"], errors="coerce")
    valeur = pd.to_datetime(df["Date de valeur"], errors="coerce").fillna(df["Date"])
    echeance = pd.to_datetime(df["Échéance"], errors="coerce")
    # Idem benchmark : la maturité de la source est peu fiable, on la recalcule.
    df["Maturité"] = ((echeance - valeur).dt.days / 365.25
                      ).fillna(df["Maturité (mois)"] / 12)
    return df[df["Date"].notna()]


def primaire_annuel(df: pd.DataFrame) -> pd.DataFrame:
    emissions = df[~df["Opération de rachat"]]
    operations = emissions[emissions["Premier titre de l'opération"]]
    annee = emissions["Date"].dt.year

    lignes = []
    for an, bloc in emissions.groupby(annee):
        ops = operations[operations["Date"].dt.year == an]
        lignes.append({
            "Année": int(an),
            "Opérations": len(ops),
            "Titres émis": len(bloc),
            "Montant annoncé (Mds FCFA)": ops["Montant annoncé opération (Mds FCFA)"].sum(),
            "Montant soumis (Mds FCFA)": bloc["Montant soumis (Mds FCFA)"].sum(),
            "Montant retenu (Mds FCFA)": bloc["Montant retenu (Mds FCFA)"].sum(),
            "Taux de couverture moyen": ops["Taux de couverture"].mean(),
            "Taux de service moyen": bloc["Taux de service"].mean(),
            "Taux de sortie moyen pondéré": moyenne_ponderee(
                bloc["Taux de sortie (%)"], bloc["Montant retenu (millions FCFA)"]) / 100,
            "Maturité moyenne pondérée (ans)": moyenne_ponderee(
                bloc["Maturité"], bloc["Montant retenu (millions FCFA)"]),
            "Part BAT (montant)": (
                bloc.loc[bloc["Instrument"] == "BAT", "Montant retenu (Mds FCFA)"].sum()
                / bloc["Montant retenu (Mds FCFA)"].sum()),
        })
    return pd.DataFrame(lignes)


def primaire_pays(df: pd.DataFrame, depuis: pd.Timestamp) -> pd.DataFrame:
    emissions = df[(~df["Opération de rachat"]) & (df["Date"] >= depuis)]
    lignes = []
    for pays, bloc in emissions.groupby("Pays"):
        ops = bloc[bloc["Premier titre de l'opération"]]
        lignes.append({
            "Pays": pays,
            "Opérations": len(ops),
            "Montant annoncé (Mds FCFA)": ops["Montant annoncé opération (Mds FCFA)"].sum(),
            "Montant retenu (Mds FCFA)": bloc["Montant retenu (Mds FCFA)"].sum(),
            "Taux de couverture moyen": ops["Taux de couverture"].mean(),
            "Taux de sortie moyen pondéré": moyenne_ponderee(
                bloc["Taux de sortie (%)"], bloc["Montant retenu (millions FCFA)"]) / 100,
            "Maturité moyenne pondérée (ans)": moyenne_ponderee(
                bloc["Maturité"], bloc["Montant retenu (millions FCFA)"]),
        })
    resultat = pd.DataFrame(lignes).sort_values("Montant retenu (Mds FCFA)", ascending=False)
    return resultat.reset_index(drop=True)


def courbe_adjudication(df: pd.DataFrame, depuis: pd.Timestamp) -> pd.DataFrame:
    """Taux moyen pondéré par classe de maturité sur l'année glissante.

    C'est l'entrée du sous-indice non coté du benchmark : publier la courbe
    permet de contrôler d'où vient la performance de l'indice.
    """
    bloc = df[(~df["Opération de rachat"]) & (df["Date"] >= depuis)
              & df["Maturité"].between(0, 15, inclusive="right")].copy()
    bloc["Classe"] = pd.cut(bloc["Maturité"], bins=BORNES, labels=False, right=True)

    lignes = []
    for indice, equivalente in enumerate(EQUIVALENTES):
        groupe = bloc[bloc["Classe"] == indice]
        lignes.append({
            "Classe": indice + 1,
            "Maturité min (ans)": BORNES[indice],
            "Maturité max (ans)": BORNES[indice + 1],
            "Maturité équivalente (ans)": equivalente,
            "Adjudications": len(groupe),
            "Montant retenu (Mds FCFA)": groupe["Montant retenu (Mds FCFA)"].sum(),
            "Taux moyen pondéré": moyenne_ponderee(
                groupe["Taux de sortie (%)"],
                groupe["Montant retenu (millions FCFA)"]) / 100,
        })
    return pd.DataFrame(lignes)


# --------------------------------------------------------------------------
# Marché secondaire — titres publics UMOA
# --------------------------------------------------------------------------

def secondaire() -> pd.DataFrame:
    df = charger("marche_secondaire")
    df["Date"] = pd.to_datetime(df["Date de transaction"], errors="coerce")
    return df[df["Date"].notna()]


def secondaire_annuel(df: pd.DataFrame) -> pd.DataFrame:
    lignes = []
    for an, bloc in df.groupby(df["Date"].dt.year):
        lignes.append({
            "Année": int(an),
            "Jours de transaction": bloc["Date"].nunique(),
            "Lignes échangées": bloc["ISIN"].nunique(),
            "Transactions": bloc["Nombre de transactions"].sum(),
            "Volume global (Mds FCFA)": bloc["Volume global (Mds FCFA)"].sum(),
            "Rendement moyen pondéré": moyenne_ponderee(
                bloc["Rendement moyen"], bloc["Volume global échangé"]),
            "Maturité résiduelle moyenne (ans)": moyenne_ponderee(
                bloc["Maturité résiduelle (années)"], bloc["Volume global échangé"]),
            "Duration modifiée moyenne": moyenne_ponderee(
                bloc["Duration modifiée"], bloc["Volume global échangé"]),
            "Prix moyen pondéré": moyenne_ponderee(
                bloc["Prix moyen"], bloc["Volume global échangé"]),
        })
    return pd.DataFrame(lignes)


def secondaire_emetteur(df: pd.DataFrame, depuis: pd.Timestamp) -> pd.DataFrame:
    bloc = df[df["Date"] >= depuis]
    lignes = []
    for emetteur, groupe in bloc.groupby("Émetteur"):
        lignes.append({
            "Émetteur": emetteur,
            "Lignes échangées": groupe["ISIN"].nunique(),
            "Transactions": groupe["Nombre de transactions"].sum(),
            "Volume global (Mds FCFA)": groupe["Volume global (Mds FCFA)"].sum(),
            "Rendement moyen pondéré": moyenne_ponderee(
                groupe["Rendement moyen"], groupe["Volume global échangé"]),
            "Duration modifiée moyenne": moyenne_ponderee(
                groupe["Duration modifiée"], groupe["Volume global échangé"]),
        })
    resultat = pd.DataFrame(lignes).sort_values("Volume global (Mds FCFA)", ascending=False)
    return resultat.reset_index(drop=True)


# --------------------------------------------------------------------------
# Courbes de taux et marché coté BRVM
# --------------------------------------------------------------------------

def derniere_courbe() -> pd.DataFrame:
    df = charger("courbes_taux")
    df = df[df["Dernière courbe"]]
    piv = df.pivot_table(index="Pays", columns="Maturité (années)",
                         values="Taux après lissage")
    garder = [m for m in [0.25, 0.5, 1.0, 2.0, 3.0, 5.0, 7.0, 10.0] if m in piv.columns]
    piv = piv[garder]
    piv.columns = [f"{m:g} an{'s' if m > 1 else ''}" for m in garder]
    if 2.0 in df["Maturité (années)"].values and 10.0 in df["Maturité (années)"].values:
        piv["Pente 2-10 ans (pb)"] = ((piv.get("10 ans") - piv.get("2 ans")) * 10000).round(1)
    piv.insert(0, "Date de la courbe", df["Date"].max())
    return piv.reset_index()


def brvm_cote() -> tuple:
    df = charger("brvm_obligations")
    annee_fin = pd.to_numeric(
        df["Nom"].astype(str).str.extract(r"\d{4}\s*[-–]\s*(\d{4})")[0], errors="coerce")
    date = pd.to_datetime(df["Date de cotation"], errors="coerce")
    df["Échue"] = annee_fin < date.dt.year
    df["Dirty price"] = df["Cours du jour"] + df["Coupon couru"].fillna(0)

    vivantes = df[~df["Échue"]]
    lignes = []
    for categorie, bloc in vivantes.groupby("Catégorie"):
        lignes.append({
            "Catégorie": categorie,
            "Lignes cotées": len(bloc),
            "Taux facial moyen": bloc["Taux facial"].mean(),
            "Cours moyen": bloc["Cours du jour"].mean(),
            "Coupon couru moyen": bloc["Coupon couru"].mean(),
            "Dirty price moyen": bloc["Dirty price"].mean(),
            "Lignes au pair": int((bloc["Cours du jour"] == 10000).sum()),
        })
    return pd.DataFrame(lignes), df


# --------------------------------------------------------------------------
# Synthèse et qualité des données
# --------------------------------------------------------------------------

def synthese(prim, sec, brvm_detail, courbes, depuis) -> pd.DataFrame:
    emissions = prim[(~prim["Opération de rachat"]) & (prim["Date"] >= depuis)]
    ops = emissions[emissions["Premier titre de l'opération"]]
    transactions = sec[sec["Date"] >= depuis]
    vivantes = brvm_detail[~brvm_detail["Échue"]]

    def bloc(marche, indicateurs):
        return [{"Marché": marche, "Indicateur": nom, "Valeur": valeur}
                for nom, valeur in indicateurs]

    lignes = bloc(f"Primaire UMOA ({FENETRE_MOIS} derniers mois)", [
        ("Opérations d'adjudication", len(ops)),
        ("Titres émis", len(emissions)),
        ("Montant annoncé (Mds FCFA)", ops["Montant annoncé opération (Mds FCFA)"].sum()),
        ("Montant retenu (Mds FCFA)", emissions["Montant retenu (Mds FCFA)"].sum()),
        ("Taux de couverture moyen", ops["Taux de couverture"].mean()),
        ("Taux de sortie moyen pondéré", moyenne_ponderee(
            emissions["Taux de sortie (%)"],
            emissions["Montant retenu (millions FCFA)"]) / 100),
        ("Maturité moyenne pondérée (ans)", moyenne_ponderee(
            emissions["Maturité"], emissions["Montant retenu (millions FCFA)"])),
        ("Dernière adjudication", emissions["Date"].max().date()),
    ])
    lignes += bloc(f"Secondaire UMOA ({FENETRE_MOIS} derniers mois)", [
        ("Jours de transaction", transactions["Date"].nunique()),
        ("Lignes échangées", transactions["ISIN"].nunique()),
        ("Transactions", transactions["Nombre de transactions"].sum()),
        ("Volume global (Mds FCFA)", transactions["Volume global (Mds FCFA)"].sum()),
        ("Rendement moyen pondéré", moyenne_ponderee(
            transactions["Rendement moyen"], transactions["Volume global échangé"])),
        ("Duration modifiée moyenne", moyenne_ponderee(
            transactions["Duration modifiée"], transactions["Volume global échangé"])),
        ("Dernière transaction", transactions["Date"].max().date()),
    ])
    lignes += bloc("Coté BRVM (dernière cotation)", [
        ("Lignes cotées vivantes", len(vivantes)),
        ("Lignes échues encore affichées", int(brvm_detail["Échue"].sum())),
        ("Taux facial moyen", vivantes["Taux facial"].mean()),
        ("Cours moyen", vivantes["Cours du jour"].mean()),
        ("Part de lignes au pair", (vivantes["Cours du jour"] == 10000).mean()),
        ("Date de cotation", brvm_detail["Date de cotation"].iloc[0]),
    ])
    taux_10 = courbes["10 ans"].mean() if "10 ans" in courbes else np.nan
    lignes += bloc("Courbes de taux UMOA", [
        ("Date de la courbe", courbes["Date de la courbe"].iloc[0]),
        ("Pays couverts", len(courbes)),
        ("Taux 10 ans moyen UEMOA", taux_10),
        ("Pente 2-10 ans moyenne (pb)",
         courbes["Pente 2-10 ans (pb)"].mean() if "Pente 2-10 ans (pb)" in courbes else np.nan),
    ])
    return pd.DataFrame(lignes)


def qualite(prim, sec, brvm_detail, courbes) -> pd.DataFrame:
    aujourdhui = pd.Timestamp.today().normalize()

    def ligne(source, derniere, debut, seuil, lignes_source):
        derniere = pd.Timestamp(derniere)
        age = (aujourdhui - derniere).days
        return {
            "Source": source,
            "Profondeur depuis": pd.Timestamp(debut).date(),
            "Donnée la plus récente": derniere.date(),
            "Ancienneté (jours)": age,
            "Seuil d'alerte (jours)": seuil,
            "État": "À jour" if age <= seuil else "Retard amont",
            "Lignes": lignes_source,
        }

    date_brvm = pd.to_datetime(brvm_detail["Date de cotation"].iloc[0])
    # Profondeur réelle des courbes : `courbes` ne porte que la dernière publiée.
    historique = pd.to_datetime(charger("courbes_taux")["Date"], errors="coerce")
    return pd.DataFrame([
        ligne("Marché primaire UMOA", prim["Date"].max(), prim["Date"].min(), 21, len(prim)),
        ligne("Marché secondaire UMOA", sec["Date"].max(), sec["Date"].min(), 14, len(sec)),
        ligne("Courbes de taux UMOA", historique.max(), historique.min(), 14,
              int(historique.notna().sum())),
        # La BRVM ne publie que le tableau du jour : la profondeur de l'historique
        # est celle des archives constituées par ce dépôt, pas celle de la source.
        ligne("Cotations BRVM (jour)", date_brvm, date_brvm, 4, len(brvm_detail)),
    ])


def ajuster_colonnes(writer: pd.ExcelWriter) -> None:
    for feuille in writer.book.worksheets:
        for colonnes in feuille.columns:
            longueur = max((len(str(c.value)) for c in colonnes if c.value), default=0)
            feuille.column_dimensions[colonnes[0].column_letter].width = min(
                max(longueur + 2, 12), 46)
        feuille.freeze_panes = "A2"


def main() -> None:
    depuis = pd.Timestamp.today().normalize() - pd.DateOffset(months=FENETRE_MOIS)
    prim, sec = primaire(), secondaire()
    courbes = derniere_courbe()
    brvm_resume, brvm_detail = brvm_cote()

    feuilles = {
        "Synthèse": synthese(prim, sec, brvm_detail, courbes, depuis),
        "Primaire — annuel": primaire_annuel(prim),
        "Primaire — pays": primaire_pays(prim, depuis),
        "Primaire — courbe adjudication": courbe_adjudication(prim, depuis),
        "Secondaire — annuel": secondaire_annuel(sec),
        "Secondaire — émetteur": secondaire_emetteur(sec, depuis),
        "Courbes de taux": courbes,
        "Coté BRVM": brvm_resume,
        "Qualité des données": qualite(prim, sec, brvm_detail, courbes),
    }

    DOSSIER.mkdir(parents=True, exist_ok=True)
    fichier = DOSSIER / "resume_technique_marches.xlsx"
    with pd.ExcelWriter(fichier, engine="openpyxl", datetime_format="yyyy-mm-dd") as writer:
        for nom, df in feuilles.items():
            df.to_excel(writer, sheet_name=nom[:31], index=False)
        ajuster_colonnes(writer)

    log(f"OK résumé technique : {len(feuilles)} feuilles, {fichier.name} "
        f"(fenêtre glissante {FENETRE_MOIS} mois arrêtée au "
        f"{dt.date.today():%d/%m/%Y})")
    retards = qualite(prim, sec, brvm_detail, courbes)
    for _, r in retards[retards["État"] != "À jour"].iterrows():
        log(f"::warning::[résumé] {r['Source']} : donnée la plus récente au "
            f"{r['Donnée la plus récente']} ({r['Ancienneté (jours)']} j).")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sortie_erreur("resume_technique_marches", exc)
