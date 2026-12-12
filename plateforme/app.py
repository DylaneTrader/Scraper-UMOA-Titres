# -*- coding: utf-8 -*-
"""Cauris : centre d'analyse du marché des titres publics de l'UMOA.

Lancer depuis la racine du dépôt :

    streamlit run plateforme/app.py

Ce fichier ne fait que le cadre : la navigation, la barre latérale et le thème. Chaque page
est un fichier de ``plateforme/vues/``, qui affiche ce que ``plateforme/moteur/`` calcule.
"""
from __future__ import annotations

import sys
from html import escape
from pathlib import Path

import streamlit as st

RACINE = Path(__file__).resolve().parents[1]
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))

from plateforme import config  # noqa: E402
from plateforme.moteur import formats as fmt  # noqa: E402
from plateforme.ui import acces, etat, theme  # noqa: E402

VUES = Path(__file__).resolve().parent / "vues"

st.set_page_config(page_title=f"{config.NOM} · {config.BASELINE}", page_icon="🐚",
                   layout="wide", initial_sidebar_state="auto")
acces.controler()   # connexion Google et liste d'adresses, si configurées dans les secrets


def _logo(large: bool) -> str:
    """Logotype : un cauri stylisé, et le nom de la plateforme dans la police des titres."""
    coquille = ('<ellipse cx="20" cy="22" rx="12.5" ry="16.5" fill="#4284EB"/>'
                '<path d="M20 9.5C15.5 16 15.5 28 20 34.5C24.5 28 24.5 16 20 9.5Z" '
                'fill="#001A26"/>')
    if not large:
        return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 44" width="40" '
                f'height="44">{coquille}</svg>')
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 150 44" width="150" '
            f'height="44">{coquille}'
            '<text x="42" y="31" font-family="Cambria, Caladea, Georgia, serif" font-size="27" '
            f'font-weight="700" fill="#F2F5FF">{escape(config.NOM)}</text></svg>')


def _page(fichier: str, titre: str, icone: str, defaut: bool = False) -> st.Page:
    return st.Page(VUES / fichier, title=titre, icon=f":material/{icone}:",
                   url_path=fichier.removesuffix(".py"), default=defaut)


PLAN = {
    "Pilotage": [
        _page("vue_ensemble.py", "Vue d'ensemble", "dashboard", defaut=True),
    ],
    "Marchés": [
        _page("courbes.py", "Courbes de taux", "show_chart"),
        _page("primaire.py", "Marché primaire", "gavel"),
        _page("secondaire.py", "Marché secondaire", "swap_horiz"),
        _page("valeur_relative.py", "Valeur relative", "balance"),
        _page("emetteurs.py", "Émetteurs", "account_balance"),
        _page("titres.py", "Titres", "receipt_long"),
        _page("calendrier.py", "Calendrier", "event"),
        _page("indice.py", "Indice obligataire", "monitoring"),
        _page("politique_monetaire.py", "Politique monétaire", "account_balance_wallet"),
    ],
    "Portefeuille et risque": [
        _page("portefeuille.py", "Portefeuille", "work"),
        _page("risque.py", "Risque", "shield"),
        _page("ordres.py", "Simulation d'ordres", "rule"),
        _page("attribution.py", "Attribution", "stacked_bar_chart"),
    ],
    "Outils": [
        _page("simulateur.py", "Analyse d'horizon", "timeline"),
        # Le simulateur d'origine du dépôt, repris tel quel : calcul d'intérêts et de prix des
        # BAT et OAT, comparables et simulations enregistrées.
        st.Page(config.RACINE / "app" / "simulateur.py", title="Calculateur BAT et OAT",
                icon=":material/calculate:", url_path="calculateur"),
        _page("rapports.py", "Rapports", "description"),
    ],
    "Référence": [
        _page("methodes.py", "Données et méthodes", "menu_book"),
    ],
}
etat.PAGES.update({page.url_path: page for pages in PLAN.values() for page in pages})


def _barre_laterale() -> None:
    """Sous la navigation : de quand datent les données, et quel portefeuille est actif."""
    fraicheur = etat.contexte()["fraicheur"].set_index("Source")
    lignes = []
    for source, libelle in (("Courbes de taux", "Courbes"), ("Marché secondaire", "Secondaire"),
                            ("Cotations BRVM", "Cotations BRVM")):
        if source in fraicheur.index:
            date = fraicheur.loc[source, "Dernière donnée"]
            lignes.append(f'<div class="ligne"><span>{libelle}</span>'
                          f'<span>{fmt.date_courte(date)}</span></div>')
    primaire = etat.contexte()["primaire"]["derniere_date"]
    lignes.insert(1, f'<div class="ligne"><span>Adjudications</span>'
                     f'<span>{fmt.date_courte(primaire)}</span></div>')
    valorise = etat.valorise()
    valeur = valorise["Valeur (FCFA)"].sum() if not valorise.empty else 0.0
    with st.sidebar:
        st.markdown(
            '<div class="bloc-lateral"><div class="surtitre">Données au</div>'
            f'{"".join(lignes)}</div>'
            '<div class="bloc-lateral" style="margin-top:.5rem">'
            '<div class="surtitre">Portefeuille actif</div>'
            f'<b>{escape(etat.nom_portefeuille())}</b>'
            f'<div class="ligne"><span>{fmt.pluriel(len(valorise), "ligne")}</span>'
            f'<span>{fmt.montant(valeur)}</span></div></div>', unsafe_allow_html=True)


navigation = st.navigation(PLAN, position="sidebar", expanded=True)
theme.installer()
st.logo(_logo(True), size="large", icon_image=_logo(False))
etat.initialiser(donnees_rechargees=etat.verifier_donnees())
_barre_laterale()
acces.bouton_deconnexion()
navigation.run()
