# -*- coding: utf-8 -*-
"""Composants d'interface partagés par toutes les pages.

Chaque page est faite des mêmes briques, dans le même ordre : un en-tête qui dit de quand
datent les données, une rangée d'indicateurs, des cartes portant un graphique, sa lecture en
une phrase et l'accès à ses données. Les textes venant des fichiers collectés sont échappés
avant d'entrer dans le HTML.
"""
from __future__ import annotations

from contextlib import contextmanager
from html import escape

import pandas as pd
import streamlit as st

from .. import config
from ..moteur import formats as fmt
from . import theme

_ICONES = {
    "bon": '<circle cx="12" cy="12" r="9"/><path d="M8 12.5l3 3 5-6"/>',
    "attention": '<path d="M12 4l9 16H3z"/><path d="M12 10v4.2"/><path d="M12 17.3v.1"/>',
    "critique": '<circle cx="12" cy="12" r="9"/><path d="M12 7.5v5.5"/><path d="M12 16.4v.1"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5.5"/><path d="M12 7.6v.1"/>',
}
#: Niveau d'un signal ou statut d'une limite -> classe d'état.
CLASSES_ETAT = {"Alerte": "critique", "Attention": "attention", "Information": "info",
                "Dépassement": "critique", "Proche du seuil": "attention", "Conforme": "bon"}


def icone(nom: str) -> str:
    return ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.3" '
            f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{_ICONES[nom]}'
            '</svg>')


def etat(libelle: str, classe: str | None = None) -> str:
    """Pastille d'état : icône et mot, la couleur ne porte jamais le sens seule."""
    classe = classe or CLASSES_ETAT.get(libelle, "info")
    return f'<span class="etat {classe}">{icone(classe)}{escape(libelle)}</span>'


# --------------------------------------------------------------------------
# En-tête
# --------------------------------------------------------------------------
def pastilles_fraicheur(fraicheur: pd.DataFrame, sources: list[str] | None = None,
                        dates: dict | None = None) -> str:
    """Une pastille par source : sa dernière date, et un point orange si elle est en retard.

    `dates` impose la date affichée d'une source : le primaire et le calendrier annoncent des
    séances futures, et c'est leur dernière séance passée qui dit de quand datent les chiffres.
    """
    morceaux = []
    for _, ligne in fraicheur.iterrows():
        nom = ligne["Source"]
        if sources is not None and nom not in sources:
            continue
        seuil = config.SEUIL_FRAICHEUR_JOURS.get(nom)
        retard = (seuil is not None and pd.notna(ligne["Ancienneté (jours)"])
                  and ligne["Ancienneté (jours)"] > seuil)
        date = (dates or {}).get(nom, ligne["Dernière donnée"])
        if retard and nom in (dates or {}):
            retard = (pd.Timestamp.today().normalize() - pd.Timestamp(date)).days > seuil
        infobulle = "Source en retard sur son rythme habituel" if retard else "Source à jour"
        morceaux.append(
            f'<span class="pastille{" retard" if retard else ""}" title="{infobulle}">'
            f'<span class="point"></span>{escape(nom)} <b>{fmt.date_courte(date)}</b></span>')
    return "".join(morceaux)


def entete(surtitre: str, titre: str, chapeau: str, pastilles: str = "") -> None:
    st.markdown(
        f'<div class="entete"><div><div class="surtitre">{escape(surtitre)}</div>'
        f'<h1>{escape(titre)}</h1><div class="chapeau">{escape(chapeau)}</div></div>'
        f'<div class="pastilles">{pastilles}</div></div>', unsafe_allow_html=True)


# --------------------------------------------------------------------------
# Indicateurs
# --------------------------------------------------------------------------
def etincelle(valeurs, largeur: int = 160, hauteur: int = 30) -> str:
    """Courbe miniature : la tendance en gris, le dernier point dans la couleur d'accent."""
    points = [float(v) for v in valeurs if v is not None and v == v]
    if len(points) < 2:
        return ""
    bas, haut = min(points), max(points)
    etendue = (haut - bas) or 1.0
    pas = (largeur - 8) / (len(points) - 1)
    coordonnees = [(4 + i * pas, 4 + (hauteur - 8) * (1 - (v - bas) / etendue))
                   for i, v in enumerate(points)]
    trace = " ".join(f"{x:.1f},{y:.1f}" for x, y in coordonnees)
    x, y = coordonnees[-1]
    j = theme.jetons()
    return (f'<svg viewBox="0 0 {largeur} {hauteur}" preserveAspectRatio="none" aria-hidden="true">'
            f'<polyline points="{trace}" fill="none" stroke="{j["attenue"]}" stroke-width="1.6" '
            'stroke-linejoin="round" stroke-linecap="round" vector-effect="non-scaling-stroke"/>'
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.6" fill="{j["primaire"]}"/></svg>')


def fourchette_kpi(minimum: float, centre: float, maximum: float, bas: str, haut: str) -> str:
    """Fourchette miniature : un trait du minimum au maximum, un point sur la valeur
    centrale, et les deux bornes écrites dessous (« 6,15 % BF », « 8,41 % NE »)."""
    if any(fmt.manquant(v) for v in (minimum, centre, maximum)):
        return ""
    position = 50.0 if maximum == minimum else (centre - minimum) / (maximum - minimum) * 100
    return (f'<div class="kpi-fourchette" title="{escape(bas)} à {escape(haut)}">'
            f'<div class="barre"><i style="left:{position:.1f}%"></i></div>'
            f'<div class="bornes"><span>{escape(bas)}</span><span>{escape(haut)}</span></div>'
            '</div>')


def indicateur(libelle: str, valeur: str, delta: str = "", sens: str = "neutre", note: str = "",
               serie=None, unite: str = "", bas: str = "") -> dict:
    """Décrit un indicateur de tête. `sens` : « neutre », « bon » ou « mauvais » (couleur du
    delta). Une variation de taux est neutre : elle n'est ni bonne ni mauvaise en soi.
    `bas` est un fragment HTML déjà échappé (une `fourchette_kpi`) placé en pied de carte, à la
    place de la courbe miniature."""
    return {"libelle": libelle, "valeur": valeur, "delta": delta, "sens": sens, "note": note,
            "serie": serie, "unite": unite, "bas": bas}


def kpis(indicateurs: list[dict]) -> None:
    blocs = []
    for i in indicateurs:
        unite = f' <small>{escape(i["unite"])}</small>' if i.get("unite") else ""
        delta = ""
        if i.get("delta"):
            tete, _, reste = i["delta"].partition("|")
            delta = (f'<div class="kpi-delta {escape(i.get("sens", "neutre"))}">'
                     f'<b>{escape(tete.strip())}</b> {escape(reste.strip())}</div>')
        note = f'<div class="kpi-note">{escape(i["note"])}</div>' if i.get("note") else ""
        graphique = (i["bas"] if i.get("bas")
                     else etincelle(i["serie"]) if i.get("serie") is not None else "")
        blocs.append(f'<div class="kpi"><div class="kpi-libelle">{escape(i["libelle"])}</div>'
                     f'<div class="kpi-valeur">{escape(i["valeur"])}{unite}</div>'
                     f'{delta}{note}{graphique}</div>')
    st.markdown(f'<div class="kpis" style="--n:{len(blocs)}">{"".join(blocs)}</div>',
                unsafe_allow_html=True)


def fleche(valeur) -> str:
    """Flèche de sens d'une variation."""
    if fmt.manquant(valeur) or abs(valeur) < 1e-12:
        return "→"
    return "↑" if valeur > 0 else "↓"


def delta_pb(valeur, periode: str) -> str:
    """Texte de delta pour un taux : « ↓ 4 pb | sur la semaine ». Un écart nul à l'arrondi
    prend la flèche horizontale."""
    if fmt.manquant(valeur):
        return ""
    arrondi = round(float(valeur))
    return f"{fleche(arrondi)} {fmt.nombre(abs(arrondi), 0)} pb | {periode}"


def delta_pct(valeur, periode: str, decimales: int = 0) -> str:
    """Texte de delta pour une variation relative : « ↑ 12 % | contre la moyenne »."""
    if fmt.manquant(valeur):
        return ""
    arrondi = round(float(valeur) * 100, decimales)
    return f"{fleche(arrondi)} {fmt.nombre(abs(arrondi), decimales)} % | {periode}"


# --------------------------------------------------------------------------
# Cartes, lectures, notes
# --------------------------------------------------------------------------
@contextmanager
def carte(cle: str, titre: str | None = None, sous_titre: str | None = None):
    """Conteneur bordé portant un titre et, dessous, ce que la page y place."""
    conteneur = st.container(border=True, key=f"carte_{cle}")
    with conteneur:
        if titre:
            sous = (f'<div class="carte-sous-titre">{escape(sous_titre)}</div>'
                    if sous_titre else "")
            st.markdown(f'<div class="carte-titre">{escape(titre)}</div>{sous}',
                        unsafe_allow_html=True)
        yield conteneur


def lecture(texte: str, etiquette: str = "Lecture") -> None:
    """La phrase qui dit ce que le graphique montre. Rien n'est affiché si le texte est vide."""
    if texte:
        st.markdown(f'<div class="lecture"><b class="etiquette">{escape(etiquette)}</b>'
                    f'{escape(texte)}</div>', unsafe_allow_html=True)


def note(texte: str) -> None:
    if texte:
        st.markdown(f'<div class="note">{escape(texte)}</div>', unsafe_allow_html=True)


def methode(texte: str, libelle: str = "Méthode") -> None:
    """Petit volet dépliable : comment le chiffre est calculé et ce qu'il ne dit pas."""
    with st.popover(libelle, icon=":material/functions:"):
        st.markdown(texte)


def faits(phrases: list[str]) -> None:
    lignes = "".join(f"<li>{escape(p)}</li>" for p in phrases if p)
    st.markdown(f'<ul class="faits">{lignes}</ul>', unsafe_allow_html=True)


def signaux(liste: list, maximum: int | None = None) -> None:
    """Liste de signaux, les plus importants d'abord."""
    if not liste:
        st.markdown('<div class="note">Aucun signal : rien ne sort de l\'ordinaire dans les '
                    'données de la semaine.</div>', unsafe_allow_html=True)
        return
    blocs = []
    for signal in liste[:maximum] if maximum else liste:
        blocs.append(
            f'<div class="signal"><div>{etat(signal.niveau)}</div>'
            f'<div class="tete">{escape(signal.titre)}'
            f'<span class="domaine">{escape(signal.domaine)}</span></div>'
            f'<div class="corps">{escape(signal.detail)}</div></div>')
    st.markdown(f'<div class="signaux">{"".join(blocs)}</div>', unsafe_allow_html=True)


def pied() -> None:
    st.markdown(f'<div class="pied">{escape(config.NOM)} · {escape(config.BASELINE)}. '
                f'{escape(config.MENTION_SOURCES)}</div>', unsafe_allow_html=True)


# --------------------------------------------------------------------------
# Tableaux
# --------------------------------------------------------------------------
def tableau(donnees: pd.DataFrame, formats: dict | None = None, hauteur: int | str = "auto",
            cle: str | None = None, selection: bool = False, colonnes: dict | None = None):
    """Tableau triable, nombres écrits à la française.

    `formats` associe une colonne à une fonction d'écriture (``fmt.pourcent``, …). Le tri
    reste numérique : seule l'écriture change. Avec `selection`, renvoie l'indice de la
    ligne choisie (ou None).
    """
    formats = {c: f for c, f in (formats or {}).items() if c in donnees.columns}
    for colonne in donnees.columns:
        if colonne not in formats and pd.api.types.is_datetime64_any_dtype(donnees[colonne]):
            formats[colonne] = fmt.date_courte
    style = donnees.style.format(formats, na_rep=fmt.ABSENT)
    options = dict(hide_index=True, width="stretch", height=hauteur, key=cle,
                   column_config=colonnes)
    if selection:
        choix = st.dataframe(style, on_select="rerun", selection_mode="single-row", **options)
        lignes = choix.selection.rows if choix and choix.selection else []
        return lignes[0] if lignes else None
    st.dataframe(style, **options)
    return None


def csv(donnees: pd.DataFrame) -> bytes:
    """CSV lisible par Excel en version française : point-virgule, virgule décimale, BOM."""
    return donnees.to_csv(index=False, sep=";", decimal=",",
                          date_format="%d/%m/%Y").encode("utf-8-sig")


def donnees(table: pd.DataFrame, nom: str, formats: dict | None = None,
            libelle: str = "Données") -> None:
    """Volet « Données » d'un graphique : le tableau derrière la figure, et son export.

    Tout ce qu'un graphique montre doit pouvoir se lire sans lui.
    """
    with st.popover(libelle, icon=":material/table_view:"):
        tableau(table, formats, hauteur=320)
        st.download_button("Télécharger en CSV", csv(table), file_name=f"{nom}.csv",
                           mime="text/csv", icon=":material/download:", key=f"csv_{nom}",
                           on_click="ignore")


def liste_html(entetes: list[str], lignes: list[list[str]], gauche: int = 1,
               fort: int | None = None) -> str:
    """Tableau HTML simple. Les `gauche` premières colonnes sont alignées à gauche ; le
    contenu des cellules est supposé déjà échappé (il peut contenir une pastille d'état)."""
    tete = "".join(f'<th class="{"g" if i < gauche else ""}">{escape(e)}</th>'
                   for i, e in enumerate(entetes))
    corps = []
    for ligne in lignes:
        cellules = "".join(
            f'<td class="{"g" if i < gauche else ""}{" fort" if i == fort else ""}">{c}</td>'
            for i, c in enumerate(ligne))
        corps.append(f"<tr>{cellules}</tr>")
    return (f'<div class="cadre-table"><table class="liste"><thead><tr>{tete}</tr></thead>'
            f'<tbody>{"".join(corps)}</tbody></table></div>')


def puce_pays(pays: str) -> str:
    """Nom d'un émetteur précédé de sa pastille de couleur."""
    return (f'<span class="puce" style="background:{theme.couleur_pays(pays)}"></span>'
            f'{escape(str(pays))}')


def grille_thermique(table: pd.DataFrame, ecriture, couleurs: pd.DataFrame | None = None,
                     amplitude: float | None = None, polarite: bool = True,
                     sous_texte: pd.DataFrame | None = None, entetes=None,
                     premiere_colonne: str = "") -> str:
    """Tableau à cases colorées : une ligne par émetteur, une colonne par maturité.

    `table` porte les valeurs écrites dans les cases, `couleurs` celles qui les colorent
    (par défaut les mêmes). En polarité, la couleur va du bleu (négatif) au rouge (positif) ;
    sinon une seule teinte, plus soutenue quand la valeur monte. `sous_texte` ajoute une
    seconde ligne dans chaque case.
    """
    couleurs = table if couleurs is None else couleurs
    valeurs = couleurs.to_numpy(dtype=float)
    finies = valeurs[valeurs == valeurs]
    if polarite:
        echelle = amplitude or (float(abs(finies).max()) if len(finies) else 1.0) or 1.0
    else:
        bas, haut = (float(finies.min()), float(finies.max())) if len(finies) else (0.0, 1.0)
    entetes = entetes or [str(c) for c in table.columns]
    tete = f"<th>{escape(premiere_colonne)}</th>" + "".join(
        f"<th>{escape(str(e))}</th>" for e in entetes)
    lignes = []
    for nom, ligne in table.iterrows():
        cellules = [f'<td class="nom">{puce_pays(nom) if nom in config.PAYS else escape(str(nom))}</td>']
        for colonne in table.columns:
            valeur, teinte = ligne[colonne], couleurs.loc[nom, colonne]
            if fmt.manquant(valeur):
                cellules.append('<td class="vide">·</td>')
                continue
            fond = (theme.couleur_polarite(teinte, echelle) if polarite
                    else theme.couleur_sequentielle(teinte, bas, haut))
            if fmt.manquant(teinte):
                fond = theme.jetons()["neutre"]
            second = ""
            if sous_texte is not None and not fmt.manquant(sous_texte.loc[nom, colonne]):
                second = f"<small>{escape(str(sous_texte.loc[nom, colonne]))}</small>"
            cellules.append(f'<td style="background:{fond};color:{theme.encre_sur(fond)}">'
                            f'{escape(ecriture(valeur))}{second}</td>')
        lignes.append(f"<tr>{''.join(cellules)}</tr>")
    return (f'<div class="cadre-table"><table class="grille"><thead><tr>{tete}</tr></thead>'
            f'<tbody>{"".join(lignes)}</tbody></table></div>')


def legende_polarite(gauche: str = "baisse des taux", droite: str = "hausse des taux") -> str:
    j = theme.jetons()
    return (f'<div class="note"><span style="display:inline-block;width:5rem;height:.5rem;'
            f'vertical-align:middle;border-radius:2px;background:linear-gradient(90deg,'
            f'{j["baisse"]},{j["neutre"]},{j["hausse"]})"></span> '
            f'bleu : {escape(gauche)} · rouge : {escape(droite)}</div>')


def jauge(nom: str, valeur: float, limite: float, ecriture=fmt.pourcent,
          maximum: float | None = None) -> str:
    """Une mesure face à sa limite : barre remplie jusqu'à la mesure, repère à la limite."""
    maximum = maximum or max(valeur, limite) * 1.25 or 1.0
    rempli = min(max(valeur / maximum, 0), 1) * 100
    repere = min(max(limite / maximum, 0), 1) * 100
    return (f'<div class="jauge"><span class="nom">{escape(nom)}</span>'
            f'<span class="chiffre">{escape(ecriture(valeur))} '
            f'<span style="font-weight:400;color:var(--discret)">/ {escape(ecriture(limite))}'
            f'</span></span><div class="piste"><div class="rempli" style="width:{rempli:.1f}%">'
            f'</div><div class="repere" style="left:{repere:.1f}%"></div></div></div>')


def fourchette(minimum: float, maximum: float, valeur: float, moyenne: float | None = None) -> str:
    """Position d'une valeur dans sa fourchette : une piste du minimum au maximum, un point
    à la valeur, un trait fin à la moyenne."""
    etendue = (maximum - minimum) or 1.0
    position = min(max((valeur - minimum) / etendue, 0), 1) * 100
    trait = ""
    if moyenne is not None and not fmt.manquant(moyenne):
        repere = min(max((moyenne - minimum) / etendue, 0), 1) * 100
        trait = (f'<span style="position:absolute;left:{repere:.1f}%;top:-2px;bottom:-2px;'
                 'width:1px;background:var(--discret)"></span>')
    return ('<span style="display:inline-block;position:relative;width:7.5rem;height:6px;'
            'border-radius:3px;vertical-align:middle;'
            'background:color-mix(in srgb, var(--primaire) 18%, transparent)">'
            f'{trait}<span style="position:absolute;left:calc({position:.1f}% - 5px);top:-2px;'
            'width:10px;height:10px;border-radius:50%;background:var(--primaire);'
            'box-shadow:0 0 0 2px var(--surface)"></span></span>')


def onglets(noms: list[str], cle: str):
    """Onglets dont le choix survit aux réexécutions de la page."""
    return st.tabs(noms, key=f"onglets_{cle}")
