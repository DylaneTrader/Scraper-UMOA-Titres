# -*- coding: utf-8 -*-
"""Lecture en clair des chiffres : une phrase par constat, tirée du calcul.

Chaque graphique de l'application et chaque section des rapports est accompagné d'une
« lecture ». Elle est écrite ici par règles, à partir des mêmes nombres que ceux affichés :
ce n'est pas un texte libre, c'est le chiffre remis dans une phrase, avec le repère qui
permet de le juger (une moyenne, un seuil, une comparaison).

Les seuils de vocabulaire (ce qu'on appelle une courbe « plate » ou une demande
« confortable ») sont des conventions de lecture, réunies en tête de module.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import formats as fmt

#: En dessous de cette pente 2-10 ans (pb), une courbe est dite plate.
PENTE_PLATE_PB = 25.0
#: Seuils de couverture d'une adjudication (soumis / annoncé).
COUVERTURE_FORTE, COUVERTURE_CONFORTABLE = 2.0, 1.3

ARTICLES = {"Côte d'Ivoire": "la Côte d'Ivoire", "Sénégal": "le Sénégal",
            "Burkina Faso": "le Burkina Faso", "Mali": "le Mali", "Bénin": "le Bénin",
            "Togo": "le Togo", "Niger": "le Niger", "Guinée-Bissau": "la Guinée-Bissau"}
DE = {"Côte d'Ivoire": "de la Côte d'Ivoire", "Sénégal": "du Sénégal",
      "Burkina Faso": "du Burkina Faso", "Mali": "du Mali", "Bénin": "du Bénin",
      "Togo": "du Togo", "Niger": "du Niger", "Guinée-Bissau": "de la Guinée-Bissau"}


def article(pays: str) -> str:
    return ARTICLES.get(pays, pays)


def de(pays: str) -> str:
    return DE.get(pays, f"de {pays}")


def majuscule(texte: str) -> str:
    return texte[:1].upper() + texte[1:] if texte else texte


def mouvement(pb, unite: str = "pb", feminin: bool = False) -> str:
    """« en hausse de 12 pb », « en baisse de 4 pb », « stable »."""
    if fmt.manquant(pb):
        return "sans comparaison disponible"
    if abs(pb) < 0.5:
        return "stable"
    sens = "en hausse" if pb > 0 else "en baisse"
    return f"{sens} de {fmt.nombre(abs(pb), 0)}{fmt.INSECABLE}{unite}"


def deux_mouvements(premier, second, sur_premier: str, sur_second: str) -> str:
    """Deux variations d'un même taux en une proposition, sans répéter le sens quand il est
    le même : « en baisse de 4 pb sur la semaine et de 72 pb depuis le début de l'année »."""
    if fmt.manquant(second):
        return f"{mouvement(premier)} {sur_premier}"
    stable_1, stable_2 = abs(premier) < 0.5, abs(second) < 0.5
    if stable_1 and stable_2:
        return f"stable {sur_premier} comme {sur_second}"
    if not stable_1 and not stable_2 and (premier > 0) == (second > 0):
        return (f"{mouvement(premier)} {sur_premier} et de "
                f"{fmt.nombre(abs(second), 0)}{fmt.INSECABLE}pb {sur_second}")
    return f"{mouvement(premier)} {sur_premier}, {mouvement(second)} {sur_second}"


def variation_relative(valeur, reference) -> str:
    """« 34 % de moins que », « 12 % de plus que », « au niveau de »."""
    if fmt.manquant(valeur) or fmt.manquant(reference) or reference == 0:
        return "sans comparaison avec"
    ecart = valeur / reference - 1
    if abs(ecart) < 0.03:
        return "au niveau de"
    return f"{fmt.pourcent(abs(ecart), 0)} de {'plus' if ecart > 0 else 'moins'} que"


# --------------------------------------------------------------------------
# Courbes
# --------------------------------------------------------------------------
def qualifier_pente(pente_pb) -> str:
    if fmt.manquant(pente_pb):
        return "non mesurable"
    if pente_pb < -10:
        return "inversée"
    if pente_pb < PENTE_PLATE_PB:
        return "plate"
    if pente_pb < 100:
        return "modérément pentue"
    return "nettement pentue"


def lire_zone(bloc: dict) -> str:
    """Niveau et mouvement du taux médian des pays à 3 ans, et l'écart entre pays."""
    taux = bloc.get("taux_3_ans") or {}
    if not taux:
        return "Aucune courbe publiée à la date demandée."
    variations = taux["Variations"]
    mouvements = deux_mouvements(variations.get("1 semaine"), variations.get("Début d'année"),
                                 "sur la semaine", "depuis le début de l'année")
    return (f"Au {fmt.jour_mois(bloc['date'])}, le taux souverain médian des pays à 3 ans "
            f"est de {fmt.pourcent(taux['Médiane'] / 10_000)}, {mouvements}. Les taux vont "
            f"de {fmt.pourcent(taux['Minimum'] / 10_000)} pour {article(taux['Pays minimum'])} "
            f"à {fmt.pourcent(taux['Maximum'] / 10_000)} pour {article(taux['Pays maximum'])}.")


def lire_mouvements(bloc: dict) -> str:
    """Qui a le plus bougé à 3 ans sur la semaine, et qui n'a pas bougé du tout."""
    morceaux = []
    hausse, baisse = bloc.get("plus_forte_hausse"), bloc.get("plus_forte_baisse")
    if baisse:
        morceaux.append(f"plus forte baisse pour {article(baisse[0])} "
                        f"({fmt.points_base(baisse[1])})")
    if hausse:
        morceaux.append(f"plus forte hausse pour {article(hausse[0])} "
                        f"({fmt.points_base(hausse[1])})")
    phrase = ""
    if morceaux:
        phrase = "À 3 ans, " + " ; ".join(morceaux) + "."
    inchangees = bloc.get("inchangees") or []
    if inchangees:
        sujet = (f"La courbe {de(inchangees[0])} est inchangée" if len(inchangees) == 1
                 else f"{majuscule(fmt.en_lettres(len(inchangees)))} courbes sont inchangées "
                      f"({fmt.liste(inchangees)})")
        phrase += (" " if phrase else "") + sujet + " par rapport à la publication précédente."
    return phrase or "Les courbes à 3 ans sont pratiquement inchangées sur la semaine."


LIBELLES_HORIZON = {"1 semaine": "sur une semaine", "1 mois": "sur un mois",
                    "3 mois": "sur trois mois", "6 mois": "sur six mois", "1 an": "sur un an",
                    "Début d'année": "depuis le début de l'année"}


def libelle_horizon(horizon: str) -> str:
    """« 1 mois » devient « sur un mois », « Début d'année » « depuis le début de l'année »."""
    return LIBELLES_HORIZON.get(horizon, f"sur {horizon}")


def sujet_emetteurs(pays: list[str] | None, tous: list[str] | None = None,
                    nom: str = "le taux") -> str:
    """« le taux de la Côte d'Ivoire », « le taux moyen des trois émetteurs choisis » ou
    « le taux souverain moyen de la zone », selon la sélection."""
    if pays and len(pays) == 1:
        return f"{nom} {de(pays[0])}"
    if pays is None or (tous is not None and set(tous) <= set(pays)):
        return f"{nom} souverain moyen de la zone"
    return f"{nom} moyen des {fmt.en_lettres(len(pays))} émetteurs choisis"


def lire_variations(variations: pd.DataFrame, horizon: str, pays: list[str] | None = None,
                    tenor: float = 3.0, date=None) -> str:
    """Niveau et mouvement à une maturité sur l'horizon choisi, pour les émetteurs choisis :
    niveau moyen, plus forte hausse et plus forte baisse, courbes inchangées."""
    tous = sorted(variations["Pays"].unique())
    table = variations if pays is None else variations[variations["Pays"].isin(pays)]
    periode = libelle_horizon(horizon)
    a_tenor = table[table["Maturité"] == tenor].set_index("Pays")
    niveaux = a_tenor["Taux"].dropna() if "Taux" in a_tenor else pd.Series(dtype=float)
    if niveaux.empty or horizon not in a_tenor:
        return f"Aucune courbe publiée à {fmt.duree(tenor)} pour les émetteurs choisis."
    choisis = list(niveaux.index)
    moyenne = a_tenor.loc[choisis, horizon].mean()
    debut = f"Au {fmt.jour_mois(date)}, " if date is not None else ""
    phrase = majuscule(f"{debut}{sujet_emetteurs(choisis, tous)} à {fmt.duree(tenor)} est de "
                       f"{fmt.pourcent(niveaux.mean())}, {mouvement(moyenne)} {periode}.")
    if len(choisis) > 1:
        mouvements = a_tenor.loc[choisis, horizon].dropna()
        morceaux = []
        if len(mouvements) and mouvements.min() < -0.5:
            morceaux.append(f"plus forte baisse pour {article(mouvements.idxmin())} "
                            f"({fmt.points_base(mouvements.min())})")
        if len(mouvements) and mouvements.max() > 0.5:
            morceaux.append(f"plus forte hausse pour {article(mouvements.idxmax())} "
                            f"({fmt.points_base(mouvements.max())})")
        if morceaux:
            phrase += f" À {fmt.duree(tenor)}, " + " ; ".join(morceaux) + "."
        elif len(mouvements):
            phrase += (f" Les courbes à {fmt.duree(tenor)} sont pratiquement inchangées "
                       f"{periode}.")
    inchangees = [p for p, bloc in table.groupby("Pays")
                  if bloc[horizon].notna().any() and (bloc[horizon].dropna().abs() < 0.05).all()]
    inchangees = [p for p in tous if p in inchangees]
    if inchangees:
        sujet = (f"La courbe {de(inchangees[0])} est inchangée" if len(inchangees) == 1
                 else f"{majuscule(fmt.en_lettres(len(inchangees)))} courbes sont inchangées "
                      f"({fmt.liste(inchangees)})")
        phrase += f" {sujet} {periode}"
        phrase += (", ce qui peut tenir à une absence de mise à jour."
                   if horizon != "1 semaine" else
                   " par rapport à la publication précédente.")
    return phrase


#: En deçà de ce mouvement moyen (pb), la courbe d'un pays est dite stable sur l'horizon.
MOUVEMENT_NOTABLE_PB = 2.0
#: Écart (pb) entre le mouvement du long terme et celui du court terme au-delà duquel la
#: forme des courbes change (pentification ou aplatissement).
DEFORMATION_PB = 10.0

#: Ce que dit d'ordinaire chaque déformation des courbes. Ce sont des lectures usuelles du
#: marché de taux, pas des certitudes : la lecture les présente comme telles.
SENS_DEFORMATION = {
    "pentification par le bas": "les Trésors se refinancent moins cher à court terme sans "
    "que les investisseurs réduisent leurs exigences sur les maturités longues ; c'est en "
    "général le signe d'une liquidité abondante ou de l'attente d'une détente monétaire",
    "pentification par le haut": "les investisseurs demandent davantage pour prêter "
    "longtemps ; les prochaines émissions longues risquent de coûter plus cher",
    "aplatissement par le haut": "la tension porte sur le court terme, ce qui renvoie "
    "d'ordinaire à une liquidité plus rare ou à des besoins de trésorerie pressants",
    "aplatissement par le bas": "la demande se porte sur les titres longs, les "
    "investisseurs cherchant à figer les rendements actuels, ce qui suggère qu'ils "
    "anticipent des taux plus bas",
}


def _segments(table: pd.DataFrame) -> pd.DataFrame:
    """Mouvement moyen par pays sur le court terme (jusqu'à un an), le milieu de courbe
    (2 et 3 ans) et le long terme (cinq ans et au-delà)."""
    colonnes = pd.Series(table.columns, index=table.columns, dtype=float)
    return pd.DataFrame({
        "court": table.loc[:, colonnes <= 1.0].mean(axis=1),
        "milieu": table.loc[:, (colonnes >= 2.0) & (colonnes <= 3.0)].mean(axis=1),
        "long": table.loc[:, colonnes >= 5.0].mean(axis=1),
        "ensemble": table.mean(axis=1),
    })


def lire_carte_taux(variations: pd.DataFrame, horizon: str, date=None,
                    figees: dict | None = None, agenda: pd.DataFrame | None = None) -> str:
    """Ce que dit la carte des taux sur l'horizon choisi : dans quel sens bougent les
    courbes, sur quel segment, ce que cette déformation traduit d'ordinaire, qui va à
    contre-courant, ce qu'il faudra regarder aux prochaines séances, et quelles courbes ne
    sont pas lisibles faute de mise à jour.

    Les courbes inchangées sur tout l'horizon sont tenues à l'écart des médianes : leurs
    0 pb traduisent une absence de publication, pas un marché immobile.
    """
    figees = figees or {}
    periode = libelle_horizon(horizon)
    if horizon not in variations:
        return ""
    table = variations.pivot(index="Pays", columns="Maturité", values=horizon)
    table = table.dropna(how="all")
    if table.empty:
        return f"Aucune comparaison disponible {periode}."
    immobiles = [p for p in table.index if (table.loc[p].dropna().abs() < 0.05).all()]
    actifs = table.drop(index=immobiles)
    if actifs.empty:
        return f"Aucune courbe n'a bougé {periode}."
    segments = _segments(actifs)
    ensemble = segments["ensemble"]
    baisses = ensemble[ensemble <= -MOUVEMENT_NOTABLE_PB]
    hausses = ensemble[ensemble >= MOUVEMENT_NOTABLE_PB]
    n = len(actifs)
    debut = f"Au {fmt.jour_mois(date)}, " if date is not None else ""

    # 1. Sens dominant, parmi les courbes qui ont bougé.
    stables = n - len(baisses) - len(hausses)
    reste = f", {stables} quasi stable{'s' if stables > 1 else ''}" if stables else ""
    if len(baisses) > len(hausses):
        sens, majorite = -1, baisses
        autres = f", hausse pour {len(hausses)}" if len(hausses) else ""
        phrase = (f"{debut}{periode}, les taux baissent pour {len(baisses)} des {n} "
                  f"émetteurs dont la courbe a bougé{autres}{reste}")
    elif len(hausses) > len(baisses):
        sens, majorite = 1, hausses
        autres = f", baisse pour {len(baisses)}" if len(baisses) else ""
        phrase = (f"{debut}{periode}, les taux montent pour {len(hausses)} des {n} "
                  f"émetteurs dont la courbe a bougé{autres}{reste}")
    elif not len(hausses):
        sens, majorite = 0, pd.Series(dtype=float)
        phrase = f"{debut}{periode}, les courbes qui ont bougé restent quasi stables"
    else:
        sens, majorite = 0, pd.Series(dtype=float)
        phrase = (f"{debut}{periode}, les mouvements sont partagés : "
                  f"{fmt.pluriel(len(hausses), 'hausse')}, {fmt.pluriel(len(baisses), 'baisse')}"
                  f"{reste}")
    phrase = majuscule(phrase)

    # 2. Forme du mouvement : médianes des pays par segment.
    court, milieu, long_ = (segments[c].median() for c in ("court", "milieu", "long"))
    if not fmt.manquant(court) and not fmt.manquant(long_):
        phrase += (f" : {fmt.points_base(court)} en médiane jusqu'à un an, "
                   f"{fmt.points_base(milieu)} à 2-3 ans et {fmt.points_base(long_)} à cinq "
                   "ans et au-delà.")
        ecart = long_ - court
        signes = {np.sign(v) for v in (court, milieu, long_)
                  if not fmt.manquant(v) and abs(v) >= MOUVEMENT_NOTABLE_PB}
        if abs(ecart) < DEFORMATION_PB and len(signes) > 1:
            phrase += (" Les maturités ne bougent pas dans le même sens : la zone ne connaît "
                       "pas de mouvement d'ensemble, ce sont des ajustements par segment.")
        elif abs(ecart) < DEFORMATION_PB:
            if max(abs(court), abs(long_)) >= DEFORMATION_PB:
                phrase += (" Toute la courbe se déplace d'un bloc : c'est le niveau général "
                           "des taux qui change, pas leur hiérarchie entre maturités.")
            else:
                phrase += (f" Ni le niveau ni la forme des courbes ne changent de plus de "
                           f"{fmt.nombre(DEFORMATION_PB, 0)} pb : pas de mouvement de fond à "
                           "l'échelle de la zone.")
        else:
            if ecart > 0:
                forme = ("pentification par le bas" if court < 0 and abs(court) >= abs(long_)
                         else "pentification par le haut")
            else:
                forme = ("aplatissement par le haut" if court > 0 and abs(court) >= abs(long_)
                         else "aplatissement par le bas")
            verbe = "se pentifient" if ecart > 0 else "s'aplatissent"
            phrase += (f" Les courbes {verbe} {forme.split(' ', 1)[1]} : "
                       f"{SENS_DEFORMATION[forme]}.")
    else:
        phrase += "."

    # 3. Meneur et pays à contre-courant.
    a_3_ans = actifs[3.0] if 3.0 in actifs else pd.Series(dtype=float)
    if sens and len(majorite) > 1:
        meneur = (majorite.idxmin() if sens < 0 else majorite.idxmax())
        phrase += (f" Plus forte {'détente' if sens < 0 else 'tension'} : "
                   f"{article(meneur)} ({fmt.points_base(ensemble[meneur])} en moyenne sur "
                   "sa courbe).")
    contraires = (hausses if sens < 0 else baisses if sens > 0 else pd.Series(dtype=float))
    contraires = contraires[contraires.abs() >= DEFORMATION_PB]
    if len(contraires):
        noms = list(contraires.abs().sort_values(ascending=False).index)
        details = fmt.liste([f"{article(p)} ({fmt.points_base(ensemble[p])} en moyenne)"
                             for p in noms])
        verbe = "va" if len(noms) == 1 else "vont"
        cible = "à l'émetteur" if len(noms) == 1 else "aux émetteurs"
        phrase += (f" {majuscule(details)} {verbe} à contre-courant : un mouvement propre "
                   f"{cible}, à relier aux dernières adjudications.")

    # 4. À suivre : les prochaines séances des émetteurs qui ont le plus bougé.
    if agenda is not None and not agenda.empty and len(a_3_ans.dropna()):
        reperes = []
        vus = set()
        for _, seance in agenda.sort_values("Date").iterrows():
            pays = seance.get("Pays")
            if not isinstance(pays, str) or pays in vus or pays not in a_3_ans.index:
                continue
            mouvement_3 = a_3_ans[pays]
            if fmt.manquant(mouvement_3) or abs(mouvement_3) < 10:
                continue
            vus.add(pays)
            reperes.append(
                f"la séance {de(pays)} du {fmt.jour_mois(seance['Date'])} dira si "
                f"{'la baisse' if mouvement_3 < 0 else 'la hausse'} de son 3 ans "
                f"({fmt.points_base(mouvement_3)}) se confirme au primaire")
            if len(reperes) == 2:
                break
        if reperes:
            phrase += " À suivre : " + " ; ".join(reperes) + "."

    # 5. Courbes non lisibles.
    if immobiles:
        anciennes = [p for p in immobiles if figees.get(p, 0) >= 4]
        recentes = [p for p in immobiles if p not in anciennes]
        if anciennes:
            details = fmt.liste([f"{p} ({figees[p]} publications sans changement)"
                                 for p in anciennes])
            phrase += (f" Courbes figées, laissées de côté : {details} ; leurs 0 pb "
                       "traduisent une absence de mise à jour, pas un marché immobile.")
        if recentes:
            pluriel = "s" if len(recentes) > 1 else ""
            phrase += (f" Courbe{pluriel} inchangée{pluriel} {periode} : "
                       f"{fmt.liste(recentes)}.")
    return phrase


def lire_classement(mouvements: pd.Series, tenor: float, horizon: str) -> str:
    """Le classement des variations à une maturité : extrêmes et moyenne."""
    mouvements = mouvements.dropna()
    if mouvements.empty:
        return ""
    periode = libelle_horizon(horizon)
    if len(mouvements) == 1:
        return (f"À {fmt.duree(tenor)}, le taux {de(mouvements.index[0])} est "
                f"{mouvement(mouvements.iloc[0])} {periode}.")
    haut, bas = mouvements.idxmax(), mouvements.idxmin()
    return (f"À {fmt.duree(tenor)} et {periode}, les mouvements vont de "
            f"{fmt.points_base(mouvements[bas])} pour {article(bas)} à "
            f"{fmt.points_base(mouvements[haut])} pour {article(haut)} ; "
            f"{fmt.pluriel(int((mouvements > 0.5).sum()), 'hausse')}, "
            f"{fmt.pluriel(int((mouvements < -0.5).sum()), 'baisse')}, mouvement moyen "
            f"de {fmt.points_base(mouvements.mean())}.")


def lire_mouvement_zone(moyenne: pd.Series, horizon: str) -> str:
    """Forme du mouvement moyen : translation, pentification ou aplatissement."""
    moyenne = moyenne.dropna()
    if moyenne.empty:
        return ""
    periode = libelle_horizon(horizon)
    court = moyenne[moyenne.index <= 1.0].mean()
    long_ = moyenne[moyenne.index >= 5.0].mean()
    plus_fort = moyenne.abs().idxmax()
    phrase = (f"{majuscule(periode)}, le plus fort mouvement moyen porte sur le "
              f"{fmt.duree(plus_fort)} ({fmt.points_base(moyenne[plus_fort])}).")
    if fmt.manquant(court) or fmt.manquant(long_):
        return phrase
    ecart = long_ - court
    if abs(ecart) < 5:
        forme = ("les maturités courtes et longues ont bougé d'autant, le mouvement est une "
                 "translation")
    elif ecart > 0:
        forme = ("le long terme a monté plus (ou baissé moins) que le court terme : les courbes "
                 "se sont pentifiées")
    else:
        forme = ("le court terme a monté plus (ou baissé moins) que le long terme : les courbes "
                 "se sont aplaties")
    return (phrase + f" En moyenne, {fmt.points_base(court)} jusqu'à un an et "
            f"{fmt.points_base(long_)} à cinq ans et au-delà : {forme}.")


def lire_courbe_pays(pays: str, niveaux: dict, pente_pb, variation_3_ans_pb,
                     periode: str = "sur la période comparée") -> str:
    """Portrait d'une courbe : son niveau court, moyen et long, sa forme, son mouvement."""
    parties = [f"{fmt.duree(t)} à {fmt.pourcent(v)}" for t, v in niveaux.items()
               if not fmt.manquant(v)]
    if not parties:
        return f"Aucune courbe publiée pour {article(pays)} à cette date."
    phrase = f"{majuscule(article(pays))} : {fmt.liste(parties)}."
    if not fmt.manquant(pente_pb):
        phrase += (f" La courbe est {qualifier_pente(pente_pb)} entre 2 et 10 ans "
                   f"({fmt.points_base(pente_pb)}).")
    if not fmt.manquant(variation_3_ans_pb):
        phrase += f" Le 3 ans est {mouvement(variation_3_ans_pb)} {periode}."
    return phrase


def lire_position(pays: str, tenor: float, position: dict) -> str:
    """Situe un taux dans sa fourchette de deux ans."""
    if not position:
        return ""
    rang = position["Rang centile"]
    if rang >= 90:
        zone = "dans le haut de sa fourchette"
    elif rang <= 10:
        zone = "dans le bas de sa fourchette"
    else:
        zone = "au milieu de sa fourchette"
    return (f"Le {fmt.duree(tenor)} {de(pays)} est à {fmt.pourcent(position['Niveau'])}, "
            f"{zone} de deux ans ({fmt.pourcent(position['Minimum'])} à "
            f"{fmt.pourcent(position['Maximum'])}) : {fmt.nombre(rang, 0)} % des publications "
            "de la période étaient à ce niveau ou plus bas.")


def lire_ecarts(ecarts: pd.Series, tenor: float, reference: str) -> str:
    """Qui paie le plus et le moins cher par rapport à la référence."""
    ecarts = ecarts.dropna()
    if ecarts.empty:
        return ""
    haut, bas = ecarts.idxmax(), ecarts.idxmin()
    cible = "la moyenne de la zone" if reference == "UEMOA" else article(reference)

    def _ecart(valeur) -> str:
        return (f"{fmt.nombre(abs(valeur), 0)} pb de {'moins' if valeur < 0 else 'plus'}")

    if haut == bas:
        return f"À {fmt.duree(tenor)}, {article(haut)} paie {_ecart(ecarts[haut])} que {cible}."
    return (f"À {fmt.duree(tenor)}, {article(haut)} paie {_ecart(ecarts[haut])} que {cible} et "
            f"{article(bas)} {_ecart(ecarts[bas])} : "
            f"{fmt.nombre(ecarts[haut] - ecarts[bas], 0)} pb séparent les deux extrêmes.")


def lire_acp(resultat: dict, pays: str) -> str:
    if not resultat:
        return "Historique insuffisant pour décomposer les variations de cette courbe."
    parts = resultat["Variance expliquée"]
    amplitude = resultat["Amplitude (pb)"]
    constat = (f"Sur {resultat['Observations']} variations hebdomadaires de la courbe "
               f"{de(pays)}, le facteur de niveau explique {fmt.pourcent(parts.iloc[0], 0)} "
               f"des mouvements, la pente {fmt.pourcent(parts.iloc[1], 0)} et la courbure "
               f"{fmt.pourcent(parts.iloc[2], 0)}. Un mouvement de niveau typique vaut "
               f"{fmt.nombre(amplitude.iloc[0], 0)} pb par semaine.")
    if parts.iloc[1] >= 0.15:
        return (constat + " La pente pèse assez pour qu'une couverture en duration seule "
                "laisse un risque : le suivi par maturité clé est justifié.")
    return constat + " La courbe se déplace surtout en bloc : la duration résume bien le risque."


def lire_portage(table: pd.DataFrame, horizon: float) -> str:
    if table.empty:
        return "Courbe trop courte pour calculer un portage à cet horizon."
    meilleur = table.loc[table["Rendement annualisé"].idxmax()]
    return (f"À courbe inchangée sur {fmt.duree(horizon)}, la maturité la mieux rémunérée "
            f"est le {fmt.duree(meilleur['Maturité'])} : "
            f"{fmt.pourcent(meilleur['Rendement annualisé'])} annualisés, dont "
            f"{fmt.pourcent(meilleur['Roulement'])} de roulement. Son coussin est de "
            f"{fmt.nombre(meilleur['Coussin (pb)'], 0)} pb : il faudrait que son taux monte "
            "d'autant pour annuler le gain de la période.")


# --------------------------------------------------------------------------
# Marché primaire
# --------------------------------------------------------------------------
def qualifier_couverture(ratio) -> str:
    if fmt.manquant(ratio):
        return "non renseignée"
    if ratio < 1:
        return "insuffisante"
    if ratio < COUVERTURE_CONFORTABLE:
        return "juste suffisante"
    if ratio < COUVERTURE_FORTE:
        return "confortable"
    return "forte"


def lire_primaire(synthese: dict, periode: str = "sur la semaine",
                  precedente: dict | None = None) -> str:
    n = synthese.get("Opérations", 0)
    if not n:
        return f"Aucune adjudication classique {periode}."
    phrase = (f"{majuscule(fmt.pluriel(n, 'adjudication', lettres=True, feminin=True))} "
              f"{periode} : "
              f"{fmt.milliards(synthese['Retenu'])} levés pour "
              f"{fmt.milliards(synthese['Annoncé'])} annoncés "
              f"({fmt.pourcent(synthese['Taux de réalisation'], 0)} des enveloppes). ")
    phrase += (f"La demande a couvert {fmt.fois(synthese['Couverture globale'])} les montants "
               f"annoncés, une couverture {qualifier_couverture(synthese['Couverture globale'])}"
               )
    if n > 1:
        phrase += f" (médiane des opérations : {fmt.fois(synthese['Couverture médiane'])})"
    # Pas de rendement ni de maturité moyens des titres émis : une moyenne qui mêle bons à
    # un an et obligations à sept ans ne correspond à aucun titre et se lit mal.
    phrase += "."
    if precedente and precedente.get("Opérations"):
        phrase += (f" La semaine précédente, {fmt.milliards(precedente['Retenu'])} avaient été "
                   f"levés avec une couverture de {fmt.fois(precedente['Couverture globale'])}.")
    return phrase


def lire_annee_primaire(annee: dict, precedente: dict, millesime: int,
                        sujet: str = "les Trésors") -> str:
    if not annee.get("Opérations"):
        return ""
    adjudications = fmt.pluriel(annee["Opérations"], "adjudication")
    verbe = "a levé" if sujet.split(" ")[0] in ("le", "la") else "ont levé"
    phrase = (f"Depuis le début de {millesime}, {sujet} {verbe} "
              f"{fmt.milliards(annee['Retenu'], 0)} en {adjudications}")
    reference = precedente.get("Retenu")
    if reference:
        ecart = annee["Retenu"] / reference - 1
        if abs(ecart) < 0.03:
            phrase += f", un montant comparable à celui de la même date de {millesime - 1}"
        else:
            phrase += (f", soit {fmt.pourcent(abs(ecart), 0)} de "
                       f"{'plus' if ecart > 0 else 'moins'} qu'à la même date de "
                       f"{millesime - 1}")
    return phrase + "."


def lire_prime(prime_pb, pays: str | None = None) -> str:
    if fmt.manquant(prime_pb):
        return ""
    qui = majuscule(article(pays)) if pays else "L'émetteur"
    if abs(prime_pb) < 10:
        return f"{qui} a été servi au niveau de sa courbe ({fmt.points_base(prime_pb)})."
    if prime_pb > 0:
        return (f"{qui} a payé {fmt.nombre(prime_pb, 0)} pb de plus que sa courbe de la veille "
                "pour placer ses titres.")
    return (f"{qui} a été servi {fmt.nombre(-prime_pb, 0)} pb sous sa courbe de la veille : "
            "la demande a tiré le rendement vers le bas.")


def lire_primes_medianes(medianes: pd.Series, periode: str) -> str:
    """Primes médianes par émetteur sur la période : qui paie le plus, qui le moins."""
    medianes = medianes.dropna()
    if medianes.empty:
        return ""

    def _une(pays: str, prime: float) -> str:
        if abs(prime) < 10:
            return (f"{article(pays)} emprunte en médiane au niveau de sa courbe "
                    f"({fmt.points_base(prime)})")
        if prime > 0:
            return (f"{article(pays)} paie en médiane {fmt.nombre(prime, 0)} pb de plus que sa "
                    "courbe")
        return (f"{article(pays)} emprunte en médiane {fmt.nombre(-prime, 0)} pb sous sa "
                "courbe")

    haut, bas = medianes.idxmax(), medianes.idxmin()
    if haut == bas:
        return majuscule(f"{periode}, {_une(haut, medianes[haut])}.")
    return majuscule(f"{periode}, {_une(haut, medianes[haut])} ; à l'autre extrémité, "
                     f"{_une(bas, medianes[bas])}.")


# --------------------------------------------------------------------------
# Marché secondaire
# --------------------------------------------------------------------------
def lire_volumes(serie: pd.Series, par_pays: pd.Series, rendement: float, periode: str,
                 unite: str = "semaine") -> str:
    """Activité de la période choisie, pour les émetteurs choisis : total, moyenne par
    semaine ou par mois, période la plus active, premier émetteur, rendement."""
    serie = serie.dropna()
    total = float(serie.sum())
    if serie.empty or total <= 0:
        return f"Aucune transaction {periode} pour les émetteurs choisis."
    pic = serie.idxmax()
    plus_actif = (f"La semaine la plus active est celle du {fmt.date_courte(pic)}"
                  if unite == "semaine" else f"Le mois le plus actif est {fmt.mois_annee(pic)}")
    phrase = (f"{majuscule(periode)}, {fmt.milliards(total)} ont été échangés, soit "
              f"{fmt.milliards(serie.mean())} en moyenne par {unite}. {plus_actif}, avec "
              f"{fmt.milliards(serie.max())}.")
    par_pays = par_pays.dropna()
    if len(par_pays) > 1:
        phrase += (f" Premier émetteur échangé : {par_pays.index[0]} "
                   f"({fmt.pourcent(par_pays.iloc[0] / total, 0)} du volume).")
    if not fmt.manquant(rendement):
        phrase += f" Rendement moyen pondéré des échanges : {fmt.pourcent(rendement)}."
    return phrase

def lire_secondaire(bloc: dict) -> str:
    if not bloc.get("lignes"):
        return "Aucune transaction publiée sur le marché secondaire cette semaine."
    phrase = (f"Le marché secondaire a échangé {fmt.milliards(bloc['volume'])} sur "
              f"{fmt.pluriel(bloc['titres'], 'titre')} cette semaine")
    if not fmt.manquant(bloc.get("mediane_12")):
        phrase += (f", {variation_relative(bloc['volume'], bloc['mediane_12'])} la médiane des "
                   f"douze semaines précédentes ({fmt.milliards(bloc['mediane_12'])})")
    if not fmt.manquant(bloc.get("precedente")):
        phrase += (f" et {variation_relative(bloc['volume'], bloc['precedente'])} la semaine "
                   f"précédente ({fmt.milliards(bloc['precedente'])})")
    phrase += "."
    par_pays = bloc.get("par_pays")
    if par_pays is not None and len(par_pays):
        phrase += (f" Premier émetteur échangé : {par_pays.index[0]} "
                   f"({fmt.pourcent(par_pays.iloc[0] / bloc['volume'], 0)} du volume).")
    if not fmt.manquant(bloc.get("rendement")):
        phrase += (f" Rendement moyen pondéré des échanges : "
                   f"{fmt.pourcent(bloc['rendement'])}.")
    return phrase


def lire_precision_rendements(part_arrondie: float, depuis: int) -> str:
    return (f"Depuis {depuis}, la source publie le rendement arrondi au point entier "
            f"({fmt.pourcent(part_arrondie, 0)} des lignes de l'année en cours). Les "
            "rendements affichés ici sont recalculés à partir du prix, publié avec quatre "
            "décimales.")


# --------------------------------------------------------------------------
# Agenda et indice
# --------------------------------------------------------------------------
def lire_agenda(bloc: dict) -> str:
    n = bloc.get("nombre", 0)
    if not n:
        return f"Aucune adjudication inscrite dans les {bloc.get('horizon_jours', 14)} jours."
    phrase = (f"{majuscule(fmt.pluriel(n, 'adjudication', lettres=True, feminin=True))} "
              f"{'sont programmées' if n > 1 else 'est programmée'} dans les "
              f"{bloc['horizon_jours']} jours pour {fmt.milliards(bloc['enveloppe'], 0)}")
    if bloc.get("enveloppe_annoncee"):
        phrase += f", dont {fmt.milliards(bloc['enveloppe_annoncee'], 0)} déjà annoncés"
    prochaine = bloc["prochaines"].iloc[0]
    pays = prochaine["Pays"] if isinstance(prochaine["Pays"], str) else "émetteur non précisé"
    return (phrase + f". Prochaine séance : {pays}, {fmt.date_longue(prochaine['Date'], False)}"
            f" ({fmt.milliards(prochaine['Enveloppe (Mds FCFA)'], 0)}).")


def lire_benchmark(bloc: dict) -> str:
    if not bloc:
        return ""
    return (f"L'indice obligataire 30/70 est à {fmt.nombre(bloc['niveau'])} au "
            f"{fmt.jour_mois(bloc['date'])} : {fmt.pourcent(bloc['annee'], 2, signe=True)} "
            f"depuis le début de l'année, {fmt.pourcent(bloc['douze_mois'], 2, signe=True)} "
            "sur douze mois.")


def faits_marquants(contexte: dict) -> list[str]:
    """Les cinq ou six phrases qui ouvrent la vue d'ensemble et les rapports."""
    phrases = [lire_zone(contexte["courbes"]), lire_mouvements(contexte["courbes"]),
               lire_primaire(contexte["primaire"]["synthese"],
                             precedente=contexte["primaire"]["precedente"]),
               lire_secondaire(contexte["secondaire"]), lire_agenda(contexte["agenda"]),
               lire_benchmark(contexte["benchmark"])]
    return [p for p in phrases if p]


# --------------------------------------------------------------------------
# Portefeuille et risque
# --------------------------------------------------------------------------
def lire_portefeuille(resume: dict) -> str:
    if not resume:
        return ""
    return (f"Le portefeuille vaut {fmt.montant(resume['Valeur'])} sur "
            f"{fmt.pluriel(resume['Lignes'], 'ligne')} et "
            f"{fmt.pluriel(resume['Émetteurs'], 'émetteur')}. Il rapporte "
            f"{fmt.pourcent(resume['Rendement'])} pour une duration de "
            f"{fmt.nombre(resume['Duration'])} : une hausse générale des taux de 100 pb lui "
            f"coûterait environ {fmt.pourcent(resume['Duration'] / 100, 1)} de sa valeur, soit "
            f"{fmt.montant(resume['DV01'] * 100)}.")


def lire_concentration(resume: dict) -> str:
    if not resume:
        return ""
    equivalents = 1 / resume["Concentration émetteurs"] if resume["Concentration émetteurs"] else np.nan
    return (f"Premier émetteur : {resume['Premier émetteur']} "
            f"({fmt.pourcent(resume['Poids du premier émetteur'], 0)} de la valeur). La "
            f"répartition équivaut à {fmt.nombre(equivalents, 1)} émetteurs de poids égal ; "
            f"la plus grosse ligne pèse {fmt.pourcent(resume['Poids de la première ligne'], 1)}.")


def lire_ecart_univers(expositions: pd.DataFrame, cle: str) -> str:
    """Le pari le plus marqué du portefeuille face à son univers."""
    if expositions.empty or "Écart de poids" not in expositions:
        return ""
    sur = expositions.loc[expositions["Écart de poids"].idxmax()]
    sous = expositions.loc[expositions["Écart de poids"].idxmin()]
    return (f"Face à l'univers des titres souverains vivants, le portefeuille surpondère "
            f"« {sur[cle]} » de {fmt.nombre(sur['Écart de poids'] * 100, 1)} points et "
            f"sous-pondère « {sous[cle]} » de "
            f"{fmt.nombre(abs(sous['Écart de poids']) * 100, 1)} points.")


def lire_var(resultat: dict, horizon_jours: int, niveau: str = "99 %") -> str:
    if not resultat:
        return "Simulation indisponible."
    horizon = {7: "une semaine", 28: "un mois", 91: "trois mois"}.get(horizon_jours,
                                                                       f"{horizon_jours} jours")
    var, queue = resultat[f"VaR {niveau}"], resultat[f"Perte moyenne au-delà {niveau}"]
    phrase = (f"Sur {horizon}, la perte ne dépasse {fmt.montant(var)} "
              f"({fmt.pourcent(resultat[f'VaR {niveau} (part)'], 2)} de la valeur) que dans "
              f"{fmt.nombre(100 - float(niveau.split()[0]), 0)} % des "
              f"{resultat['Observations']} fenêtres historiques rejouées. Quand ce seuil est "
              f"franchi, la perte moyenne est de {fmt.montant(queue)}. Pire fenêtre : celle "
              f"qui s'achève le {fmt.date_courte(resultat['Date du pire résultat'])} "
              f"({fmt.montant(-resultat['Pire résultat'])} de perte).")
    sans = resultat.get("Part de fenêtres sans mouvement", 0)
    if sans >= 0.05:
        phrase += (f" Attention : {fmt.pourcent(sans, 0)} des fenêtres ne montrent aucun "
                   "mouvement parce que les courbes n'avaient pas été mises à jour ; la mesure "
                   "à cet horizon est sous-estimée.")
    return phrase


def lire_scenarios(tableau: pd.DataFrame) -> str:
    if tableau.empty:
        return ""
    pire = tableau.loc[tableau["Résultat"].idxmin()]
    meilleur = tableau.loc[tableau["Résultat"].idxmax()]
    return (f"Scénario le plus coûteux : « {pire['Scénario']} », "
            f"{fmt.pourcent(pire['Variation'], 2, signe=True)} soit "
            f"{fmt.montant(pire['Résultat'], signe=True)}. Le plus favorable : "
            f"« {meilleur['Scénario']} », {fmt.pourcent(meilleur['Variation'], 2, signe=True)}.")


def lire_liquidite(profil: pd.DataFrame, resume: dict) -> str:
    if profil.empty:
        return ""
    un_mois = float(profil.loc[profil["Tranche"].isin(profil["Tranche"].iloc[:2]), "Part"].sum())
    indetermine = float(profil["Part"].iloc[-1])
    return (f"{fmt.pourcent(un_mois, 0)} du portefeuille pourrait être cédé en moins d'un mois "
            "sans dépasser un quart du volume habituel de chaque titre ; "
            f"{fmt.pourcent(indetermine, 0)} n'a pas traité depuis un an ou demanderait plus "
            f"d'un an. Part classée liquide ou intermédiaire : "
            f"{fmt.pourcent(resume['Part liquide'], 0)}.")


def lire_limites(controle: pd.DataFrame) -> str:
    if controle.empty:
        return ""
    depassements = controle[controle["Statut"] == "Dépassement"]
    proches = controle[controle["Statut"] == "Proche du seuil"]
    if depassements.empty and proches.empty:
        return f"Les {len(controle)} limites sont respectées, sans mesure proche de son seuil."
    morceaux = []
    if len(depassements):
        morceaux.append(f"{fmt.pluriel(len(depassements), 'dépassement', lettres=True)} : "
                        + fmt.liste([r.lower() for r in depassements["Règle"]]))
    if len(proches):
        morceaux.append(f"{fmt.pluriel(len(proches), 'mesure', lettres=True, feminin=True)} "
                        "à moins de 10 % de "
                        f"{'leur' if len(proches) > 1 else 'sa'} limite")
    return majuscule(" ; ".join(morceaux)) + "."


def lire_attribution(resume: dict, debut, fin) -> str:
    if not resume:
        return "Aucune ligne du portefeuille n'était vivante sur toute la période."
    effets = {e: resume[f"{e} (part)"] for e in ("Portage", "Roulement", "Taux de zone",
                                                  "Écart pays")}
    principal = max(effets, key=lambda e: abs(effets[e]))
    return (f"Du {fmt.date_courte(debut)} au {fmt.date_courte(fin)}, le portefeuille tenu sans "
            f"mouvement aurait rendu {fmt.pourcent(resume['Rendement'], 2, signe=True)}, soit "
            f"{fmt.montant(resume['Résultat'], signe=True)}. Premier contributeur : "
            f"{principal.lower()} ({fmt.pourcent(effets[principal], 2, signe=True)}). Les "
            f"mouvements de taux ont compté pour "
            f"{fmt.pourcent(effets['Taux de zone'] + effets['Écart pays'], 2, signe=True)}, dont "
            f"{fmt.pourcent(effets['Écart pays'], 2, signe=True)} propres aux émetteurs détenus.")
