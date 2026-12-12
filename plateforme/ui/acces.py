# -*- coding: utf-8 -*-
"""Accès à Cauris : connexion Google intégrée à Streamlit (``st.login``) et liste d'adresses.

Rien de sensible n'est dans le code : le client OAuth Google et la liste des adresses
autorisées sont lus dans les secrets de l'application (Streamlit Community Cloud :
« Settings » > « Secrets » ; en local : ``.streamlit/secrets.toml``, non versionné) :

    [auth]
    redirect_uri = "https://<adresse de l'app>/oauth2callback"
    cookie_secret = "<longue chaîne aléatoire>"

    [auth.google]
    client_id = "<identifiant du client OAuth Google>"
    client_secret = "<secret du client OAuth Google>"
    server_metadata_url = "https://accounts.google.com/.well-known/openid-configuration"

    [acces]
    adresses = ["prenom.nom@exemple.com"]

Sans section ``[auth]`` (développement local), l'application s'ouvre sans connexion. Avec
``[auth]`` mais sans liste ``[acces]``, toute adresse Google connectée est refusée : l'accès
n'est jamais ouvert à tous par oubli.
"""
from __future__ import annotations

import streamlit as st

FOURNISSEUR = "google"


def _secrets(section: str) -> dict:
    try:
        valeur = st.secrets.get(section)
    except Exception:  # noqa: BLE001  (pas de fichier de secrets : cas du développement local)
        return {}
    return dict(valeur) if valeur else {}


def connexion_configuree() -> bool:
    return bool(_secrets("auth"))


def adresses_autorisees() -> set[str]:
    adresses = _secrets("acces").get("adresses") or []
    if isinstance(adresses, str):
        adresses = [adresses]
    return {str(a).strip().lower() for a in adresses if str(a).strip()}


def est_autorisee(adresse: str | None) -> bool:
    return bool(adresse) and adresse.strip().lower() in adresses_autorisees()


def controler() -> None:
    """Arrête la page tant que la personne n'est pas connectée avec une adresse autorisée."""
    if not connexion_configuree():
        return
    if not getattr(st.user, "is_logged_in", False):
        _, centre, _ = st.columns([1, 2, 1])
        with centre:
            st.title("Cauris")
            st.write("Centre d'analyse du marché des titres publics de l'UMOA. "
                     "L'accès est réservé : connecte-toi avec ton compte Google.")
            if st.button("Se connecter avec Google", type="primary", icon=":material/login:"):
                st.login(FOURNISSEUR)
        st.stop()
    adresse = getattr(st.user, "email", None)
    if not est_autorisee(adresse):
        _, centre, _ = st.columns([1, 2, 1])
        with centre:
            st.title("Accès refusé")
            st.error(f"L'adresse {adresse or 'de ce compte'} n'a pas accès à Cauris. "
                     "Demande l'accès à l'administrateur de la plateforme, ou connecte-toi avec "
                     "un autre compte Google.")
            if st.button("Se déconnecter", icon=":material/logout:"):
                st.logout()
        st.stop()


def bouton_deconnexion() -> None:
    """Dans la barre latérale, pour la personne connectée."""
    if connexion_configuree() and getattr(st.user, "is_logged_in", False):
        with st.sidebar:
            st.caption(f"Connecté : {getattr(st.user, 'email', '')}")
            if st.button("Se déconnecter", icon=":material/logout:", key="deconnexion"):
                st.logout()
