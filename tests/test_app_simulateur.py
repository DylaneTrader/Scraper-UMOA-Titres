# -*- coding: utf-8 -*-
"""Parcours de l'application : ignoré là où Streamlit n'est pas installé (CI des données)."""
import sys
from pathlib import Path

import pandas as pd
import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402
from streamlit.testing.v1.element_tree import ButtonGroup  # noqa: E402

APP = str(Path(__file__).resolve().parents[1] / "app" / "simulateur.py")


@pytest.fixture(autouse=True)
def _choix_unique_dans_apptest(monkeypatch):
    """AppTest parcourt lettre à lettre la valeur d'un segmented_control à choix unique."""
    def indices(self):
        valeur = self.value
        valeurs = [valeur] if isinstance(valeur, str) else list(valeur or [])
        return [self.options.index(self.format_func(v)) for v in valeurs]

    monkeypatch.setattr(ButtonGroup, "indices", property(indices))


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


def test_onglet_calendrier_s_affiche_et_filtre():
    app = _app()
    html = " ".join(m.value for m in app.markdown)
    assert "Prochaine séance" in html and "cal-ligne" in html
    # Un pays seul : l'agenda ne montre plus que lui, sans planter.
    app.session_state["cal_pays"] = ["Mali"]
    app.run()
    assert not app.exception
    lignes = " ".join(m.value for m in app.markdown if "cal-ligne" in m.value)
    assert "Mali" in lignes and "Sénégal" not in lignes


def test_module_calendrier_perime_recharge_a_chaque_execution():
    """Après un déploiement, le serveur garde les modules en mémoire : l'ancien calendrier reste."""
    _app()  # vue_calendrier est maintenant en cache, il ne sera plus réimporté.
    from traitements import calendrier

    del calendrier.synthese_agenda
    app = _app()
    html = " ".join(m.value for m in app.markdown)
    assert "Prochaine séance" in html


def test_vue_calendrier_echappe_les_donnees_collectees():
    sys.path.insert(0, str(Path(APP).parent.parent))
    sys.path.insert(0, str(Path(APP).parent))
    import vue_calendrier

    ligne = vue_calendrier.ligne_agenda(pd.Series({
        "Date": pd.Timestamp("2026-11-04"), "Pays": "<script>x</script>",
        "Instrument": "Autre", "Jours restants": 3, "Enveloppe (Mds FCFA)": 7.5,
        "État attendu": "Planifiée", "Lien": "javascript:alert(1)",
    }))
    assert "<script>" not in ligne and "&lt;script&gt;" in ligne
    assert "javascript:" not in ligne
    assert "7,5 Mds" in ligne
    assert vue_calendrier.mds(50.13) == "50,13" and vue_calendrier.mds(30.0) == "30"


def test_prix_nul_affiche_une_erreur_sans_planter():
    app = _app()
    app.radio(key="s_bat").set_value("Le prix").run()
    app.number_input(key="v_bat").set_value(0.0).run()
    assert not app.exception
    assert any("positif" in e.value for e in app.error)
