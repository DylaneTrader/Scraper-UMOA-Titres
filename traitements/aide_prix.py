# -*- coding: utf-8 -*-
"""Aide à la détermination du prix et du rendement exigé, d'après le seul marché secondaire.

Trois filtres sur les transactions récentes (fenêtre glissante, durée résiduelle proche du titre
évalué, nombre minimal de transactions), puis min, max, moyenne et mode des rendements et des prix.
Le mode porte sur le « Rendement moyen » publié, arrondi au point de base près : la source le publie
déjà arrondi, ce qui donne un mode lisible.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

#: Rendement au-delà duquel une saisie est tenue pour une erreur plutôt que pour un marché.
RENDEMENT_MAX_PLAUSIBLE = 0.30

#: Nombre d'observations sous lequel la référence de marché est signalée comme fragile.
OBSERVATIONS_FRAGILES = 5

SAISIE_BAT_RENDEMENT = "Le taux de rendement"
SAISIE_BAT_PRECOMPTE = "Le taux précompté"
SAISIE_BAT_PRIX = "Le prix"


def fr(x, d: int = 2) -> str:
    """Nombre au format français (espace fine, virgule) ; « n.d. » s'il manque."""
    if x is None or pd.isna(x):
        return "n.d."
    return f"{x:,.{d}f}".replace(",", " ").replace(".", ",")


def prix_bat(saisie: str, valeur: float, t: float) -> float:
    """Prix d'un BAT (fraction du nominal) depuis la valeur saisie, `t` en base Exact/360.

    Textes de référence (docs/textes_et_code.md) :
      * taux de rendement : Convention n° 001 MTP/09/2021 du marché secondaire,
        § 6 (bons cotés en taux post-compté), § 9 (Exact/360) et 2.6.1
        (P = 100 / (1 + Tx · Jje / 360)) ;
      * taux précompté : Règlement n° 06/2013/CM/UEMOA, art. 24 (intérêt payable
        d'avance, précompté sur le nominal, base 360 jours) et Instruction
        n° 011-09-2015, art. 13 (règlement net des intérêts précomptés sur 360 jours).
    """
    if saisie == SAISIE_BAT_RENDEMENT:
        return 1 / (1 + valeur * t)
    if saisie == SAISIE_BAT_PRECOMPTE:
        return 1 - valeur * t
    return valeur


def valeur_saisie_bat(saisie: str, prix: float, t: float) -> float:
    """Inverse de `prix_bat` : la même opération exprimée dans un autre mode de saisie."""
    if saisie == SAISIE_BAT_RENDEMENT:
        return (1 / prix - 1) / t
    if saisie == SAISIE_BAT_PRECOMPTE:
        return (1 - prix) / t
    return prix


def anomalie_saisie(rendement: float, prix: float | None = None) -> str | None:
    """Motif pour lequel une saisie ne doit pas produire de résultat, sinon None."""
    if prix is not None and (pd.isna(prix) or prix <= 0):
        return "Le prix doit être strictement positif."
    if rendement is None or pd.isna(rendement):
        return "Aucun rendement ne correspond à ce prix : vérifiez la valeur saisie."
    if rendement <= 0 or rendement > RENDEMENT_MAX_PLAUSIBLE:
        return (f"Cette saisie donne un rendement de {fr(rendement * 100, 2)} %, hors de la plage "
                f"plausible (0 à {fr(RENDEMENT_MAX_PLAUSIBLE * 100, 0)} %) : vérifiez la valeur "
                "saisie.")
    return None


def titre_par_defaut(secondaire: pd.DataFrame, isins: list[str], date_fin: pd.Timestamp,
                     jours: int = 90) -> int:
    """Position, dans `isins`, du titre le plus traité récemment : celui qui a des comparables."""
    if not isins:
        return 0
    debut = pd.Timestamp(date_fin).normalize() - pd.Timedelta(days=int(jours))
    recent = secondaire[(secondaire["Date de transaction"] > debut)
                        & secondaire["ISIN"].isin(isins)]
    if recent.empty:
        return 0
    return isins.index(recent.groupby("ISIN")["Nombre de transactions"].sum().idxmax())


def lecture_prudente(lecture: dict, observations: int, meme_emetteur: bool) -> tuple[str, str]:
    """Titre et note du verdict : il ne doit pas paraître plus sûr que ce qui le fonde."""
    perimetre = "même émetteur" if meme_emetteur else "tous émetteurs confondus"
    note = (f"{lecture['Écart (pb)']:+.0f} pb face à {observations} observation(s), {perimetre}."
            .replace("-", "−"))
    if observations < OBSERVATIONS_FRAGILES:
        note += f" Base fragile : moins de {OBSERVATIONS_FRAGILES} observations."
    if not meme_emetteur:
        note += " Le risque de crédit n'est pas comparé : cochez « Même émetteur » pour l'écarter."
    return f"Lecture indicative : {lecture['Verdict']}", note


def filtrer_comparables(secondaire: pd.DataFrame, date_fin: pd.Timestamp, jours: int,
                        maturite_min: float, maturite_max: float,
                        transactions_min: int, pays: str | None = None) -> pd.DataFrame:
    """Transactions des `jours` derniers jours (jusqu'à `date_fin` inclus) dont la maturité
    résiduelle est dans [maturite_min, maturite_max] et le nombre de transactions ≥ minimum."""
    df = secondaire
    date_fin = pd.Timestamp(date_fin).normalize()
    debut = date_fin - pd.Timedelta(days=int(jours))
    garde = ((df["Date de transaction"] > debut) & (df["Date de transaction"] <= date_fin)
             & df["Maturité résiduelle (années)"].between(maturite_min, maturite_max)
             & (df["Nombre de transactions"] >= transactions_min)
             & (df["Rendement moyen"] > 0))
    if pays:
        garde &= df["Pays"] == pays
    return df[garde].copy()


def _mode(valeurs: pd.Series, arrondi: int) -> float:
    v = valeurs.dropna().round(arrondi)
    if v.empty:
        return np.nan
    modes = v.mode()
    # Plusieurs modes : on retient le plus proche de la médiane, choix stable et neutre.
    return float(modes.iloc[(modes - v.median()).abs().argmin()])


def statistiques(comparables: pd.DataFrame) -> pd.DataFrame:
    """Min, max, moyenne, moyenne pondérée par le volume et mode, pour le rendement et le prix."""
    lignes = {}
    poids = comparables.get("Volume nominal échangé")
    for colonne, arrondi in (("Rendement moyen", 4), ("YTM", 4), ("Prix moyen", 4)):
        s = comparables[colonne].astype(float)
        pondere = (float(np.average(s, weights=poids)) if poids is not None and len(s)
                   and poids.fillna(0).sum() > 0 else np.nan)
        lignes[colonne] = {"Min": s.min(), "Max": s.max(), "Moyenne": s.mean(),
                           "Moyenne pondérée (volume)": pondere,
                           "Mode": _mode(s, arrondi), "Observations": int(s.count())}
    return pd.DataFrame(lignes).T


def interpreter(rendement_saisi: float, prix_saisi: float, rendement_marche: float,
                prix_marche: float, nominal: float) -> dict:
    """Lecture acheteur et vendeur d'un couple (prix, rendement) face au rendement de marché.

    `prix_*` en fraction du nominal résiduel (pied de coupon). L'écart en FCFA est calculé sur
    le nominal saisi : positif, il profite à l'acheteur (il paie moins que la valeur de marché).
    """
    if any(pd.isna(x) for x in (rendement_saisi, rendement_marche, prix_saisi, prix_marche)):
        return {}
    ecart_pb = (rendement_saisi - rendement_marche) * 10_000
    gain_acheteur = (prix_marche - prix_saisi) * nominal
    if abs(ecart_pb) < 5:
        verdict = "aligné sur le marché"
        acheteur = ("Le prix correspond au marché récent : l'acheteur obtient un rendement "
                    "conforme à ce qui se traite sur des titres comparables.")
        vendeur = ("Le vendeur cède au prix du marché : ni décote ni prime notable.")
    elif ecart_pb > 0:
        verdict = "favorable à l'acheteur"
        acheteur = (f"Rendement supérieur de {ecart_pb:.0f} pb au marché : l'acheteur paie "
                    f"{gain_acheteur:,.0f} FCFA de moins que la valeur de marché. "
                    "Position intéressante si le risque de l'émetteur est comparable.")
        vendeur = (f"Le vendeur cède avec une décote de {gain_acheteur:,.0f} FCFA face au marché : "
                   "à n'accepter que s'il a besoin de liquidité rapidement ou si le titre "
                   "s'échange peu.")
    else:
        verdict = "favorable au vendeur"
        acheteur = (f"Rendement inférieur de {-ecart_pb:.0f} pb au marché : l'acheteur paie "
                    f"{-gain_acheteur:,.0f} FCFA de plus que la valeur de marché. "
                    "À négocier, sauf rareté du titre ou besoin précis de cette échéance.")
        vendeur = (f"Le vendeur obtient une prime de {-gain_acheteur:,.0f} FCFA sur le marché : "
                   "prix de sortie attractif.")
    return {"Écart (pb)": ecart_pb, "Gain acheteur (FCFA)": gain_acheteur,
            "Verdict": verdict, "Acheteur": acheteur.replace(",", " "),
            "Vendeur": vendeur.replace(",", " ")}


#: Mesures de risque comparées : (colonne du marché secondaire, libellé, unité d'affichage).
MESURES_RISQUE = [
    ("Maturité résiduelle (années)", "Maturité résiduelle", "ans"),
    ("Duration modifiée", "Duration modifiée", ""),
    ("Convexité", "Convexité", ""),
    ("DV01 (FCFA / M nominal)", "DV01 (FCFA pour 1 M de nominal)", "FCFA"),
    ("Rendement par unité de duration", "Rendement par unité de duration", "pb"),
]


#: Duration en dessous de laquelle le rendement par unité de duration n'est pas calculé.
DURATION_MIN = 0.25


def risque_relatif(titre: dict, comparables: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """Situe les paramètres de risque du titre simulé dans la distribution de ses comparables.

    `titre` : clés des colonnes de `MESURES_RISQUE` (DV01 pour 1 M de nominal) et « YTM »
    (rendement du titre, en décimal). Renvoie le tableau (titre, médiane, min, max, rang
    centile) et des phrases d'interprétation.
    """
    comp = comparables.copy()
    # Sous 0,25 de duration, le ratio explose et ne veut plus rien dire : non calculé.
    comp["Rendement par unité de duration"] = (comp["YTM"] / comp["Duration modifiée"] * 1e4
                                               ).where(comp["Duration modifiée"] >= DURATION_MIN)
    titre = dict(titre)
    md_titre = titre.get("Duration modifiée")
    titre["Rendement par unité de duration"] = (titre["YTM"] / md_titre * 1e4
                                                if md_titre and md_titre >= DURATION_MIN
                                                else np.nan)
    lignes = []
    for colonne, libelle, _ in MESURES_RISQUE:
        s = comp[colonne].replace([np.inf, -np.inf], np.nan).dropna()
        v = titre.get(colonne, np.nan)
        rang = float((s < v).mean() * 100) if len(s) and pd.notna(v) else np.nan
        lignes.append({"Mesure": libelle, "Titre simulé": v, "Médiane comparables": s.median(),
                       "Min": s.min(), "Max": s.max(), "Rang centile du titre": rang})
    tableau = pd.DataFrame(lignes).set_index("Mesure")
    if comp.empty:
        return tableau, []

    def ligne(libelle):
        return tableau.loc[libelle]

    md, conv, dv01, rpd = (ligne("Duration modifiée"), ligne("Convexité"),
                           ligne("DV01 (FCFA pour 1 M de nominal)"),
                           ligne("Rendement par unité de duration"))
    phrases = []
    if pd.notna(md["Titre simulé"]) and pd.notna(md["Médiane comparables"]):
        ecart = md["Titre simulé"] / md["Médiane comparables"] - 1
        sens = ("plus sensible" if ecart > 0.1 else "moins sensible" if ecart < -0.1
                else "aussi sensible")
        phrases.append(
            f"**Sensibilité aux taux** : une hausse de 100 pb ferait perdre environ "
            f"{fr(md['Titre simulé'])} % au titre, contre {fr(md['Médiane comparables'])} % pour "
            f"la médiane des comparables : il est {sens} que ses comparables "
            f"(rang centile {md['Rang centile du titre']:.0f}). "
            + ("L'acheteur porte plus de risque de taux ; le vendeur s'en défait."
               if ecart > 0.1 else
               "L'acheteur porte moins de risque de taux ; le vendeur cède un titre plus défensif."
               if ecart < -0.1 else "Pas de différence notable de risque de taux."))
    if pd.notna(dv01["Titre simulé"]):
        fcfa = lambda x: f"{x:,.0f}".replace(",", "\u202f")
        phrases.append(
            f"**DV01** : chaque point de base de hausse des taux coûte "
            f"{fcfa(dv01['Titre simulé'])} FCFA par million de nominal, contre "
            f"{fcfa(dv01['Médiane comparables'])} FCFA pour la médiane des comparables.")
    if pd.notna(conv["Titre simulé"]):
        rapport = conv["Titre simulé"] / conv["Médiane comparables"] - 1
        plus = rapport >= 0
        phrases.append(
            f"**Convexité** : {fr(conv['Titre simulé'])} contre {fr(conv['Médiane comparables'])}. "
            + ("Proche de la médiane : pas d'avantage notable face aux grands mouvements de taux."
               if abs(rapport) < 0.1 else "Plus forte que la médiane : le titre gagne davantage quand les taux baissent qu'il "
               "ne perd quand ils montent, à duration égale (avantage pour l'acheteur)."
               if plus else
               "Plus faible que la médiane : la protection contre les grands mouvements de taux "
               "est moindre."))
    if pd.notna(rpd["Titre simulé"]) and pd.notna(rpd["Médiane comparables"]):
        mieux = rpd["Titre simulé"] > rpd["Médiane comparables"]
        phrases.append(
            f"**Rémunération du risque** : {rpd['Titre simulé']:.0f} pb de rendement par unité de "
            f"duration, contre {rpd['Médiane comparables']:.0f} pb pour la médiane. "
            + ("Le titre rémunère mieux son risque de taux que ses comparables : favorable à "
               "l'acheteur, le vendeur cède un rapport rendement/risque supérieur au marché."
               if mieux else
               "Le titre rémunère moins bien son risque de taux que ses comparables : l'acheteur "
               "peut exiger un rendement plus élevé, le vendeur obtient un bon prix."))
    phrases.append("Ces mesures ne couvrent que le risque de taux : le risque de crédit de "
                   "l'émetteur et la liquidité du titre (peu de transactions) s'y ajoutent.")
    return tableau, phrases
