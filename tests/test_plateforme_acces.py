# -*- coding: utf-8 -*-
"""Accès à Cauris : connexion Google et liste d'adresses lues dans les secrets (plateforme/ui/acces.py)."""
from streamlit.testing.v1 import AppTest

from plateforme.ui import acces


def _page():
    from plateforme.ui import acces
    acces.controler()
    import streamlit as st
    st.write("contenu de Cauris")


def _textes(app):
    return " ".join(m.value for m in app.markdown)


def test_sans_secrets_l_application_s_ouvre():
    app = AppTest.from_function(_page).run()
    assert not app.exception and "contenu de Cauris" in _textes(app)


def test_avec_connexion_configuree_la_page_attend_google():
    app = AppTest.from_function(_page)
    app.secrets["auth"] = {"redirect_uri": "http://localhost:8501/oauth2callback",
                           "cookie_secret": "x" * 32}
    app.run()
    assert not app.exception
    assert "contenu de Cauris" not in _textes(app)
    assert [b.label for b in app.button] == ["Se connecter avec Google"]


def test_liste_d_adresses(monkeypatch):
    secrets = {"auth": {"redirect_uri": "x"}, "acces": {"adresses": [" Prenom.Nom@Exemple.com "]}}
    monkeypatch.setattr(acces, "_secrets", lambda section: secrets.get(section, {}))
    assert acces.est_autorisee("prenom.nom@exemple.com")
    assert not acces.est_autorisee("autre@exemple.com") and not acces.est_autorisee(None)
    secrets.pop("acces")
    assert not acces.est_autorisee("prenom.nom@exemple.com")      # sans liste : personne
