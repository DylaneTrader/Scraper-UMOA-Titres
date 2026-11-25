# -*- coding: utf-8 -*-
"""État partagé de l'application : données en mémoire et portefeuille actif.

Les pages ne lisent jamais un fichier ni n'appellent le moteur pour une table entière : elles
passent par ici, où chaque résultat est gardé en mémoire le temps de la session du serveur. Le
portefeuille vit dans la session de l'utilisateur ; il suit l'utilisateur d'une page à
l'autre, comme le portefeuille de travail d'un outil de gestion.
"""
from __future__ import annotations

import pandas as pd
import streamlit as st

from traitements import chargement, courbes as mod_courbes

from .. import config
from ..moteur import (attribution, cache, courbes_avancees as ca, marche, portefeuille as pf,
                      risque, synthese)

PAGES: dict = {}

DEMONSTRATION = "Portefeuille de démonstration"


# --------------------------------------------------------------------------
# Données de marché
# --------------------------------------------------------------------------
@st.cache_resource(show_spinner=False)
def courbes(niveau: str = "officielle") -> ca.Courbes:
    return ca.courbes(niveau)


@st.cache_data(show_spinner="Lecture du référentiel des titres…")
def titres() -> pd.DataFrame:
    return marche.titres()


@st.cache_data(show_spinner="Recalcul des rendements du marché secondaire…")
def transactions() -> pd.DataFrame:
    return marche.transactions()


@st.cache_data(show_spinner="Valorisation des titres vivants…")
def univers() -> pd.DataFrame:
    return marche.univers()


@st.cache_data(show_spinner="Lecture des adjudications…")
def adjudications() -> pd.DataFrame:
    return marche.adjudications()


@st.cache_data(show_spinner=False)
def operations() -> pd.DataFrame:
    return marche.operations(marche.adjudications())


@st.cache_data(show_spinner="Préparation de la synthèse de marché…")
def contexte() -> dict:
    return synthese.contexte()


@st.cache_data(show_spinner="Reconstitution du marché à la date choisie…", max_entries=6)
def contexte_a(date: pd.Timestamp) -> dict:
    """Contexte de marché à une date passée, pour les rapports historiques."""
    return synthese.contexte(date)


@st.cache_data(show_spinner=False)
def liquidite() -> pd.DataFrame:
    return marche.liquidite(marche.transactions(), marche.titres(), marche.date_de_reference())


def date_reference() -> pd.Timestamp:
    return marche.date_de_reference()


def recharger() -> None:
    """Oublie tout ce qui est en mémoire : à utiliser après une actualisation des données
    sans redémarrage du serveur."""
    cache.signature.cache_clear()
    for fonction in (marche.titres, marche.transactions, marche.univers, marche.adjudications,
                     synthese.cotations_brvm):
        fonction.vider()
    ca.courbes.cache_clear()
    for fonction in (mod_courbes._courbes_indexees, mod_courbes._adjudications_indexees,
                     mod_courbes._construire_courbe_memo, mod_courbes.points_publies):
        fonction.cache_clear()
    for nom in ("marche_secondaire", "emissions_primaire", "emissions_primaire_retenues",
                "courbes_taux", "brvm_obligations", "calendrier", "benchmark", "fraicheur"):
        lecteur = getattr(chargement, nom, None)
        if hasattr(lecteur, "cache_clear"):
            lecteur.cache_clear()
    st.cache_data.clear()
    st.cache_resource.clear()


@st.cache_resource(show_spinner=False)
def _donnees_en_memoire() -> dict:
    """Signature des données chargées par ce processus serveur, commune à toutes les sessions."""
    return {"signature": None}


def _signature_donnees() -> str:
    """Signature recalculée à chaque appel (taille et date des fichiers lus par les calculs) :
    quelques dizaines de ``stat``, sans lecture de fichier."""
    return cache.signature.__wrapped__()


def verifier_donnees() -> bool:
    """Recharge tout si les fichiers de données ont changé depuis leur lecture.

    Sur Streamlit Cloud, un commit (collecte de nuit, relevé navigateur) met à jour les
    fichiers sans redémarrer le serveur : sans ce contrôle, les caches en mémoire
    resserviraient indéfiniment les données lues au démarrage. Appelé à chaque exécution de
    l'application ; rend True quand un rechargement a eu lieu.
    """
    actuelle = _signature_donnees()
    memoire = _donnees_en_memoire()
    if memoire["signature"] in (None, actuelle):
        memoire["signature"] = actuelle
        return False
    recharger()                                   # vide aussi _donnees_en_memoire
    _donnees_en_memoire()["signature"] = actuelle
    return True


# --------------------------------------------------------------------------
# Portefeuille actif
# --------------------------------------------------------------------------
def initialiser(donnees_rechargees: bool = False) -> None:
    """Charge le portefeuille de démonstration à la première visite : toutes les pages
    montrent ainsi quelque chose avant tout import. Après un rechargement des données, le
    portefeuille de démonstration est reconstruit sur le nouvel univers ; un portefeuille
    importé est gardé tel quel."""
    if donnees_rechargees and "positions" in st.session_state and est_demonstration():
        del st.session_state["positions"]
    if "positions" not in st.session_state:
        st.session_state["positions"] = pf.demonstration(univers())
        st.session_state["portefeuille_nom"] = DEMONSTRATION
    st.session_state.setdefault("limites", dict(config.LIMITES_DEFAUT))


def positions() -> pd.DataFrame:
    initialiser()
    return st.session_state["positions"]


def nom_portefeuille() -> str:
    initialiser()
    return st.session_state["portefeuille_nom"]


def est_demonstration() -> bool:
    return nom_portefeuille() == DEMONSTRATION


def definir_positions(nouvelles: pd.DataFrame, nom: str) -> None:
    st.session_state["positions"] = nouvelles.reset_index(drop=True)
    st.session_state["portefeuille_nom"] = nom


def limites() -> dict:
    initialiser()
    return st.session_state["limites"]


def _signature(table: pd.DataFrame) -> tuple:
    """Empreinte des positions : deux portefeuilles identiques partagent leurs calculs."""
    return tuple(sorted(zip(table["ISIN"], table["Nominal (FCFA)"].round(0))))


def valorise(table: pd.DataFrame | None = None) -> pd.DataFrame:
    """Positions valorisées (celles de la session par défaut)."""
    return pf.valoriser(positions() if table is None else table, univers())


@st.cache_resource(show_spinner=False, max_entries=8)
def _livre(signature: tuple, _valorise: pd.DataFrame):
    return pf.construire_livre(_valorise, "Nominal (FCFA)", courbes())


def livre(table_valorisee: pd.DataFrame | None = None):
    table_valorisee = valorise() if table_valorisee is None else table_valorisee
    if table_valorisee.empty:
        return None
    return _livre(_signature(table_valorisee), table_valorisee)


@st.cache_resource(show_spinner="Préparation de l'univers de référence…")
def livre_univers():
    return pf.construire_livre(univers(), "Encours (Mds FCFA)", courbes())


@st.cache_data(show_spinner="Simulation historique…", max_entries=24)
def _simulation(signature: tuple, horizon_jours: int, _livre_) -> pd.DataFrame:
    return risque.simulation_historique(_livre_, courbes(), horizon_jours)


def simulation(horizon_jours: int = 28, table_valorisee: pd.DataFrame | None = None
               ) -> pd.DataFrame:
    """Simulation historique du portefeuille sur l'horizon demandé."""
    table_valorisee = valorise() if table_valorisee is None else table_valorisee
    objet = livre(table_valorisee)
    if objet is None:
        return pd.DataFrame()
    resultat = _simulation(_signature(table_valorisee), horizon_jours, objet)
    resultat.attrs["horizon_jours"] = horizon_jours
    return resultat


@st.cache_data(show_spinner="Simulation historique de l'univers…")
def simulation_univers(horizon_jours: int = 28) -> pd.DataFrame:
    return risque.simulation_historique(livre_univers(), courbes(), horizon_jours)


@st.cache_data(show_spinner=False, max_entries=24)
def _attribution_univers(debut: pd.Timestamp, fin: pd.Timestamp) -> pd.DataFrame:
    return attribution.attribuer(univers(), "Encours (Mds FCFA)", debut, fin, courbes())


def attribution_univers(debut, fin) -> pd.DataFrame:
    return _attribution_univers(pd.Timestamp(debut), pd.Timestamp(fin))


def var_portefeuille(horizon_jours: int = 28) -> dict:
    """Valeur en risque du portefeuille actif, pour les encadrés de synthèse."""
    table_valorisee = valorise()
    objet = livre(table_valorisee)
    if objet is None:
        return {}
    return risque.valeur_en_risque(simulation(horizon_jours, table_valorisee), objet.valeur)
