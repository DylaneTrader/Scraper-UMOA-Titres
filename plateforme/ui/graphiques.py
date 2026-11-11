# -*- coding: utf-8 -*-
"""Fabrique de graphiques : une seule mise en forme pour toute la plateforme.

Règles tenues par construction, pour qu'aucune page n'ait à y repenser :

  * un seul axe vertical par graphique, jamais deux échelles superposées ;
  * traits fins, quadrillage plein et discret, pas de bordure autour des marques ;
  * la couleur suit l'entité (un pays garde sa teinte), jamais son rang ;
  * quand une série est le sujet, les autres passent en gris (mise en avant) ;
  * une légende dès qu'il y a deux séries, une infobulle qui donne toutes les séries à la
    date survolée, des nombres écrits à la française.

Les taux sont tracés en pourcentage (valeur décimale × 100), les montants en milliards.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from .. import config
from ..moteur import formats as fmt
from . import theme

CONFIG = {"displaylogo": False, "displayModeBar": "hover", "locale": "fr",
          "modeBarButtonsToRemove": ["select2d", "lasso2d", "autoScale2d", "toggleSpikelines"],
          "toImageButtonOptions": {"format": "png", "scale": 2}}

#: Graduations de dates sans nom de mois : lisibles quelle que soit la langue du navigateur.
_DATES = [dict(dtickrange=[None, "M1"], value="%d/%m/%y"),
          dict(dtickrange=["M1", "M12"], value="%m/%Y"),
          dict(dtickrange=["M12", None], value="%Y")]


def disposition(hauteur: int = 340, legende: bool = True, temps: bool = False,
                marge_gauche: int = 8, **autres) -> dict:
    """Mise en page commune ; `autres` remplace ou complète les réglages par défaut."""
    j = theme.jetons()
    axe = dict(gridcolor=j["trait"], linecolor=j["axe"], zerolinecolor=j["axe"], tickcolor=j["axe"],
               ticks="outside", ticklen=4, automargin=True, title_standoff=8,
               tickfont=dict(size=11.5, color=j["discret"]),
               title_font=dict(size=12, color=j["encre2"]))
    mise_en_page = dict(
        height=hauteur, paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family=theme.POLICE, size=12.5, color=j["encre2"]),
        margin=dict(l=marge_gauche, r=12, t=34 if legende else 12, b=8),
        colorway=theme.teintes(), separators=", ", showlegend=legende,
        legend=dict(orientation="h", yanchor="bottom", y=1.0, xanchor="left", x=0,
                    font=dict(size=12, color=j["encre2"]), bgcolor="rgba(0,0,0,0)",
                    itemsizing="constant", traceorder="normal"),
        hoverlabel=dict(bgcolor=j["surface"], bordercolor=j["axe"],
                        font=dict(family=theme.POLICE, size=12.5, color=j["encre"])),
        xaxis=dict(axe, showgrid=False), yaxis=dict(axe, zeroline=False),
        bargap=0.35, barcornerradius=3,
    )
    if temps:
        mise_en_page["hovermode"] = "x unified"
        mise_en_page["xaxis"].update(tickformatstops=_DATES, hoverformat="%d/%m/%Y")
    mise_en_page.update(autres)
    return mise_en_page


def afficher(figure: go.Figure, cle: str, nom_export: str | None = None) -> None:
    """Affiche une figure dans la carte courante."""
    reglages = dict(CONFIG)
    reglages["toImageButtonOptions"] = {**CONFIG["toImageButtonOptions"],
                                        "filename": nom_export or cle}
    st.plotly_chart(figure, theme=None, config=reglages, key=f"fig_{cle}")


def _trait(couleur: str, largeur: float = 2.0, pointille: bool = False) -> dict:
    return dict(color=couleur, width=largeur, shape="linear",
                dash="dot" if pointille else "solid")


# --------------------------------------------------------------------------
# Séries dans le temps
# --------------------------------------------------------------------------
def lignes_temps(series: dict[str, pd.Series], unite: str = "%", decimales: int = 2,
                 couleurs: dict | None = None, accent: str | None = None, hauteur: int = 340,
                 titre_y: str | None = None, zero: bool = False, aire: bool = False,
                 etiquettes_fin: bool = False) -> go.Figure:
    """Plusieurs séries datées sur un même axe.

    `accent` désigne la série mise en avant : elle garde sa couleur et un trait plus épais,
    les autres passent en gris. `unite` est écrite dans les graduations et l'infobulle.
    """
    j = theme.jetons()
    couleurs = couleurs or {}
    figure = go.Figure()
    noms = list(series)
    ordre = [n for n in noms if n != accent] + ([accent] if accent in noms else [])
    for i, nom in enumerate(ordre):
        serie = series[nom].dropna()
        if serie.empty:
            continue
        en_avant = accent is None or nom == accent
        couleur = couleurs.get(nom) or (theme.couleur_pays(nom) if nom in config.PAYS
                                        else theme.teintes()[noms.index(nom) % 8])
        figure.add_trace(go.Scatter(
            x=serie.index, y=serie.to_numpy(), name=nom, mode="lines",
            line=_trait(couleur if en_avant else j["attenue"], 2.4 if nom == accent else 2.0
                        if en_avant else 1.3),
            fill="tozeroy" if aire and len(noms) == 1 else None,
            fillcolor=theme.melanger(j["surface"], couleur, 0.12) if aire else None,
            hovertemplate=f"%{{y:.{decimales}f}} {unite}<extra>{nom}</extra>"))
        if etiquettes_fin and en_avant:
            figure.add_trace(go.Scatter(
                x=[serie.index[-1]], y=[serie.iloc[-1]], mode="markers", showlegend=False,
                marker=dict(size=8, color=couleur, line=dict(width=2, color=j["surface"])),
                hoverinfo="skip"))
    figure.update_layout(**disposition(hauteur, legende=len(noms) > 1, temps=True))
    figure.update_yaxes(ticksuffix=f" {unite}" if unite else "", title_text=titre_y,
                        zeroline=zero)
    return figure


def barres_temps(series: dict[str, pd.Series], unite: str = "Mds", decimales: int = 1,
                 couleurs: dict | None = None, hauteur: int = 320, empile: bool = True,
                 titre_y: str | None = None, largeur_jours: float | None = None) -> go.Figure:
    """Barres datées, empilées par série (un espace de 2 px sépare les segments)."""
    j = theme.jetons()
    couleurs = couleurs or {}
    figure = go.Figure()
    for i, (nom, serie) in enumerate(series.items()):
        couleur = couleurs.get(nom) or (theme.couleur_pays(nom) if nom in config.PAYS
                                        else theme.teintes()[i % 8])
        figure.add_trace(go.Bar(
            x=serie.index, y=serie.to_numpy(), name=nom,
            marker=dict(color=couleur, line=dict(width=1, color=j["surface"])),
            width=largeur_jours * 86_400_000 if largeur_jours else None,
            hovertemplate=f"%{{y:.{decimales}f}} {unite}<extra>{nom}</extra>"))
    figure.update_layout(**disposition(hauteur, legende=len(series) > 1, temps=True),
                         barmode="stack" if empile else "group")
    figure.update_yaxes(ticksuffix=f" {unite}" if unite else "", title_text=titre_y)
    return figure


# --------------------------------------------------------------------------
# Courbes de taux
# --------------------------------------------------------------------------
def courbes(traces: list[dict], hauteur: int = 380, maturite_max: float | None = None,
            accent: str | None = None) -> go.Figure:
    """Courbes de taux : maturité en abscisse, taux en ordonnée.

    Chaque élément de `traces` : ``nom``, ``maturites``, ``taux`` (décimal), et au choix
    ``couleur``, ``pointille``, ``marques`` (points publiés visibles), ``attenue``.
    """
    j = theme.jetons()
    figure = go.Figure()
    for trace in traces:
        attenue = trace.get("attenue") or (accent is not None and trace["nom"] != accent)
        couleur = j["attenue"] if attenue else trace.get("couleur") or theme.couleur_pays(
            trace["nom"])
        figure.add_trace(go.Scatter(
            x=trace["maturites"], y=np.asarray(trace["taux"], dtype=float) * 100,
            name=trace["nom"], mode="lines+markers" if trace.get("marques") else "lines",
            line=_trait(couleur, 1.3 if attenue else 2.2, trace.get("pointille", False)),
            marker=dict(size=7, color=couleur, line=dict(width=1.5, color=j["surface"])),
            hovertemplate="%{y:.2f} %<extra>" + trace["nom"] + "</extra>"))
    figure.update_layout(**disposition(hauteur, legende=len(traces) > 1), hovermode="x unified")
    # Au-delà de 15 ans seule la Côte d'Ivoire publie : la plage par défaut s'y arrête.
    plus_longue = max((float(np.max(t["maturites"])) for t in traces if len(t["maturites"])),
                      default=10.0)
    limite = maturite_max or min(plus_longue, 15.0)
    figure.update_xaxes(title_text="Maturité (années)", ticksuffix=" a",
                        dtick=1 if limite <= 10 else 2.5, range=[0, limite + 0.2])
    figure.update_yaxes(ticksuffix=" %")
    return figure


def petits_multiples(panneaux: dict[str, list[dict]], colonnes: int = 4, hauteur: int = 430,
                     maturite_max: float = 10.0) -> go.Figure:
    """Une petite courbe par émetteur, toutes à la même échelle.

    Huit courbes sur un seul graphique s'emmêlent ; côte à côte elles se comparent. Chaque
    panneau reçoit une liste de traces (voir ``courbes``) : en général la courbe du jour en
    couleur et la courbe de comparaison en gris. Pas de légende : le sous-titre de la carte
    dit ce que montrent la couleur et le gris.
    """
    j = theme.jetons()
    noms = list(panneaux)
    lignes = int(np.ceil(len(noms) / colonnes))
    figure = make_subplots(rows=lignes, cols=colonnes, subplot_titles=noms, shared_yaxes=True,
                           shared_xaxes=True, horizontal_spacing=0.035, vertical_spacing=0.16)
    visibles = []
    for i, nom in enumerate(noms):
        for trace in panneaux[nom]:
            maturites = np.asarray(trace["maturites"], dtype=float)
            taux = np.asarray(trace["taux"], dtype=float) * 100
            visibles.append(taux[maturites <= maturite_max])
            couleur = j["attenue"] if trace.get("attenue") else trace.get(
                "couleur") or theme.couleur_pays(nom)
            figure.add_trace(go.Scatter(
                x=maturites, y=taux, name=trace["nom"], mode="lines",
                line=_trait(couleur, 1.3 if trace.get("attenue") else 2.2),
                hovertemplate="%{x:g} a : %{y:.2f} %<extra>" + trace["nom"] + "</extra>"),
                row=i // colonnes + 1, col=i % colonnes + 1)
    mise_en_page = disposition(hauteur, legende=False, marge_gauche=44)
    mise_en_page.pop("xaxis"), mise_en_page.pop("yaxis")
    mise_en_page["margin"]["t"] = 28
    figure.update_layout(**mise_en_page)
    figure.update_xaxes(range=[0, maturite_max], showgrid=False, linecolor=j["axe"],
                        tickfont=dict(size=10.5, color=j["discret"]), dtick=2.5,
                        ticksuffix=" a", automargin=True)
    # L'échelle commune est fixée à la main : avec des axes liés et une plage imposée en
    # abscisse, le cadrage automatique de la bibliothèque ignore une partie des courbes.
    valeurs = np.concatenate(visibles) if visibles else np.array([0.0, 10.0])
    valeurs = valeurs[np.isfinite(valeurs)]
    bas, haut = (np.floor(valeurs.min() * 2) / 2 - 0.25, np.ceil(valeurs.max() * 2) / 2 + 0.25) \
        if len(valeurs) else (0.0, 10.0)
    figure.update_yaxes(range=[bas, haut], gridcolor=j["trait"], ticksuffix=" %",
                        zeroline=False, tickfont=dict(size=10.5, color=j["discret"]),
                        automargin=True)
    figure.update_annotations(font=dict(size=12.5, color=j["encre"]))
    return figure


# --------------------------------------------------------------------------
# Barres par catégorie
# --------------------------------------------------------------------------
def barres_horizontales(noms: list[str], valeurs, unite: str = "", decimales: int = 1,
                        couleurs: list[str] | str | None = None, polarite: bool = False,
                        hauteur: int | None = None, texte: list[str] | None = None,
                        repere: float | None = None) -> go.Figure:
    """Classement : une barre par nom, la valeur écrite au bout.

    Par défaut une seule couleur (les barres se comparent par leur longueur, pas par leur
    teinte). `polarite` colore selon le signe : bleu sous zéro, rouge au-dessus.
    """
    j = theme.jetons()
    valeurs = np.asarray(valeurs, dtype=float)
    if polarite:
        couleurs = [j["hausse"] if v > 0 else j["baisse"] for v in valeurs]
    elif couleurs is None:
        couleurs = j["primaire"]
    etiquettes = texte or [fmt.nombre(v, decimales, signe=polarite)
                           + (f" {unite}" if unite else "") for v in valeurs]
    figure = go.Figure(go.Bar(
        x=valeurs, y=noms, orientation="h", marker=dict(color=couleurs), text=etiquettes,
        textposition="outside", cliponaxis=False,
        textfont=dict(size=12, color=j["encre"]),
        hovertemplate="%{y} : %{text}<extra></extra>"))
    figure.update_layout(**disposition(hauteur or 44 + 30 * len(noms), legende=False,
                                       bargap=0.42))
    figure.update_yaxes(autorange="reversed", showgrid=False, ticks="",
                        tickfont=dict(size=12.5, color=j["encre"]))
    figure.update_xaxes(showgrid=True, gridcolor=j["trait"], zeroline=True,
                        ticksuffix=f" {unite}" if unite else "", showticklabels=False)
    finies = valeurs[np.isfinite(valeurs)] if len(valeurs) else valeurs
    bas = min(float(finies.min()), 0.0) if len(finies) else 0.0
    haut = max(float(finies.max()), 0.0) if len(finies) else 1.0
    etendue = (haut - bas) or 1.0
    # Place réservée aux étiquettes écrites au bout des barres : elle dépend de leur longueur
    # (environ 7 px par caractère, pour une zone de tracé d'au moins 430 px).
    longueur = max((len(t) for t in etiquettes), default=0)
    part = min(longueur * 7.0 / 430, 0.55)
    marge = etendue * part / (1 - part)
    figure.update_xaxes(range=[bas - (marge if bas < 0 else 0), haut + (marge if haut > 0 else 0)])
    if repere is not None:
        figure.add_vline(x=repere, line=dict(color=j["encre2"], width=1, dash="dash"))
    return figure


def barres_comparees(noms: list[str], series: dict[str, list[float]], unite: str = "%",
                     decimales: int = 1, hauteur: int | None = None,
                     couleurs: list[str] | None = None) -> go.Figure:
    """Deux séries côte à côte par catégorie : le portefeuille face à son univers."""
    j = theme.jetons()
    couleurs = couleurs or [j["primaire"], j["attenue"]]
    figure = go.Figure()
    for (nom, valeurs), couleur in zip(series.items(), couleurs):
        figure.add_trace(go.Bar(
            y=noms, x=valeurs, name=nom, orientation="h", marker=dict(color=couleur),
            hovertemplate=f"%{{y}} : %{{x:.{decimales}f}} {unite}<extra>{nom}</extra>"))
    figure.update_layout(**disposition(hauteur or 70 + 44 * len(noms), legende=True,
                                       barmode="group", bargap=0.3, bargroupgap=0.12))
    figure.update_yaxes(autorange="reversed", showgrid=False, ticks="",
                        tickfont=dict(size=12.5, color=j["encre"]))
    figure.update_xaxes(showgrid=True, gridcolor=j["trait"], ticksuffix=f" {unite}")
    return figure


def barres_empilees(categories: list, series: dict[str, list[float]], unite: str = "Mds",
                    decimales: int = 1, couleurs: dict | None = None, hauteur: int = 320,
                    horizontal: bool = False) -> go.Figure:
    """Barres empilées par catégorie (années, mois, classes)."""
    j = theme.jetons()
    couleurs = couleurs or {}
    figure = go.Figure()
    for i, (nom, valeurs) in enumerate(series.items()):
        couleur = couleurs.get(nom) or (theme.couleur_pays(nom) if nom in config.PAYS
                                        else theme.teintes()[i % 8])
        axes = dict(y=categories, x=valeurs, orientation="h") if horizontal else dict(
            x=categories, y=valeurs)
        valeur = "%{x" if horizontal else "%{y"
        figure.add_trace(go.Bar(
            name=nom, marker=dict(color=couleur, line=dict(width=1, color=j["surface"])),
            hovertemplate=f"{valeur}:.{decimales}f}} {unite}<extra>{nom}</extra>", **axes))
    figure.update_layout(**disposition(hauteur, legende=len(series) > 1), barmode="stack",
                         hovermode="y unified" if horizontal else "x unified")
    if horizontal:
        figure.update_xaxes(ticksuffix=f" {unite}", showgrid=True, gridcolor=j["trait"])
        figure.update_yaxes(showgrid=False, autorange="reversed")
    else:
        figure.update_yaxes(ticksuffix=f" {unite}")
        figure.update_xaxes(type="category")
    return figure


def cascade(etapes: list[str], valeurs: list[float], total: str = "Total", unite: str = "%",
            decimales: int = 2, hauteur: int = 340) -> go.Figure:
    """Décomposition additive : chaque effet part de la fin du précédent, le total à droite."""
    j = theme.jetons()
    textes = [fmt.nombre(v, decimales, signe=True) + f" {unite}" for v in valeurs]
    somme = float(np.nansum(valeurs))
    figure = go.Figure(go.Waterfall(
        x=etapes + [total], y=list(valeurs) + [somme],
        measure=["relative"] * len(etapes) + ["total"],
        text=textes + [fmt.nombre(somme, decimales, signe=True) + f" {unite}"],
        textposition="outside", cliponaxis=False, textfont=dict(size=12, color=j["encre"]),
        connector=dict(line=dict(color=j["axe"], width=1)),
        increasing=dict(marker=dict(color=j["bon"])),
        decreasing=dict(marker=dict(color=j["critique"])),
        totals=dict(marker=dict(color=j["primaire"])),
        hovertemplate="%{x} : %{text}<extra></extra>"))
    figure.update_layout(**disposition(hauteur, legende=False))
    figure.update_yaxes(ticksuffix=f" {unite}", zeroline=True)
    figure.update_xaxes(type="category")
    return figure


# --------------------------------------------------------------------------
# Nuages et distributions
# --------------------------------------------------------------------------
def nuage(groupes: list[dict], titre_x: str, titre_y: str, unite_x: str = "", unite_y: str = "%",
          hauteur: int = 380, lignes: list[dict] | None = None) -> go.Figure:
    """Nuage de points par groupe, avec des courbes de référence facultatives.

    Chaque groupe : ``nom``, ``x``, ``y``, ``texte`` (infobulle par point), et au choix
    ``couleur``, ``taille`` (une valeur ou une par point), ``attenue``. Trois groupes colorés
    au plus : au-delà, tout point peut voisiner avec tout autre et les teintes se confondent.
    """
    j = theme.jetons()
    figure = go.Figure()
    for ligne in lignes or []:
        figure.add_trace(go.Scatter(
            x=ligne["x"], y=ligne["y"], name=ligne["nom"], mode="lines",
            line=_trait(ligne.get("couleur", j["encre2"]), 1.8, ligne.get("pointille", False)),
            hoverinfo="skip"))
    for i, groupe in enumerate(groupes):
        couleur = j["attenue"] if groupe.get("attenue") else groupe.get(
            "couleur", theme.teintes()[i % 3])
        figure.add_trace(go.Scatter(
            x=groupe["x"], y=groupe["y"], name=groupe["nom"], mode="markers",
            text=groupe.get("texte"),
            marker=dict(size=groupe.get("taille", 9), color=couleur, sizemode="area",
                        sizemin=5, opacity=0.55 if groupe.get("attenue") else 0.9,
                        line=dict(width=1.5, color=j["surface"])),
            hovertemplate="%{text}<extra>" + groupe["nom"] + "</extra>"
            if groupe.get("texte") is not None else None))
    figure.update_layout(**disposition(hauteur, legende=True), hovermode="closest")
    figure.update_xaxes(title_text=titre_x, ticksuffix=f" {unite_x}" if unite_x else "",
                        showgrid=True, gridcolor=j["trait"])
    figure.update_yaxes(title_text=titre_y, ticksuffix=f" {unite_y}" if unite_y else "")
    return figure


def histogramme(valeurs, reperes: dict[str, float] | None = None, unite: str = "M FCFA",
                hauteur: int = 320, classes: int = 40) -> go.Figure:
    """Distribution d'une série, avec des repères verticaux nommés (valeur en risque…)."""
    j = theme.jetons()
    valeurs = np.asarray(valeurs, dtype=float)
    figure = go.Figure(go.Histogram(
        x=valeurs, nbinsx=classes, marker=dict(color=j["primaire"],
                                               line=dict(width=1, color=j["surface"])),
        hovertemplate=f"%{{x}} {unite} : %{{y}} fenêtres<extra></extra>"))
    figure.update_layout(**disposition(hauteur, legende=False, bargap=0.04))
    figure.update_xaxes(ticksuffix=f" {unite}", zeroline=True)
    figure.update_yaxes(title_text="Nombre de fenêtres")
    for position, (nom, valeur) in enumerate((reperes or {}).items()):
        figure.add_vline(x=valeur, line=dict(color=j["critique"], width=1.6, dash="dash"))
        figure.add_annotation(x=valeur, y=1.0 - 0.1 * position, yref="paper", text=nom,
                              showarrow=False, xanchor="right", xshift=-6,
                              font=dict(size=11.5, color=j["encre"]))
    return figure
