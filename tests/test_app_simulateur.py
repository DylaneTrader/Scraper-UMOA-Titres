# -*- coding: utf-8 -*-
"""Parcours de l'application : ignoré là où Streamlit n'est pas installé (CI des données)."""
from pathlib import Path

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

APP = str(Path(__file__).resolve().parents[1] / "app" / "simulateur.py")


def _app():
    app = AppTest.from_file(APP, default_timeout=120).run()
    assert not app.exception
    return app


def _resume_bat(app):
    return next(m.value for m in app.markdown if 'class="resume"' in m.value)


def test_changer_de_mode_bat_ne_change_pas_le_montant():
    app = _app()
    avant = _resume_bat(app)
    app.radio(key="s_bat").set_value("Le prix").run()
    assert not app.exception
    assert 90 < app.number_input(key="v_bat").value <= 100
    assert not app.error
    assert _resume_bat(app) == avant


def test_filtres_vides_un_seul_message_et_bouton_elargir():
    app = _app()
    app.number_input(key="j_bat").set_value(1)
    app.number_input(key="t_bat").set_value(50).run()
    assert not app.exception
    assert sum("Aucune observation" in w.value for w in app.warning) == 1
    app.button(key="elargir_bat").click().run()
    assert not app.exception
    assert app.number_input(key="j_bat").value == 365
    assert not any("Aucune observation" in w.value for w in app.warning)


def test_prix_nul_affiche_une_erreur_sans_planter():
    app = _app()
    app.radio(key="s_bat").set_value("Le prix").run()
    app.number_input(key="v_bat").set_value(0.0).run()
    assert not app.exception
    assert any("positif" in e.value for e in app.error)
