# -*- coding: utf-8 -*-
"""Calendrier des émissions : libellés, synthèse de l'agenda et grille du mois."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from traitements import calendrier  # noqa: E402


def test_libelle_echeance():
    assert calendrier.libelle_echeance(0) == "Aujourd'hui"
    assert calendrier.libelle_echeance(1) == "Demain"
    assert calendrier.libelle_echeance(7) == "Dans 7 j"


def test_instrument_court():
    assert calendrier.instrument_court("Émission simultanée (BAT + OAT)") == "BAT + OAT"
    assert calendrier.instrument_court("OAT (Obligations Assimilables du Trésor)") == "OAT"
    assert calendrier.instrument_court("Autre") == "Autre"


def test_date_longue_en_francais():
    assert calendrier.date_longue(pd.Timestamp("2026-11-04")) == "mercredi 4 novembre"


def test_synthese_agenda_separe_annonce_et_planifie():
    agenda = pd.DataFrame({
        "Date": pd.to_datetime(["2026-11-04", "2026-11-05", "2026-11-06", "2026-11-07"]),
        "Pays": ["Mali", "Mali", "Togo", None],
        "État attendu": [calendrier.ETAT_ANNONCEE, calendrier.ETAT_PLANIFIEE,
                         calendrier.ETAT_ANNONCEE, calendrier.ETAT_CALENDRIER],
        "Enveloppe (Mds FCFA)": [30.0, 40.0, 25.0, np.nan],
    })
    synthese = calendrier.synthese_agenda(agenda)
    assert synthese["Séances"] == 4
    assert synthese["Enveloppe"] == 95
    assert synthese["Séances annoncées"] == 2
    assert synthese["Enveloppe annoncée"] == 55
    assert synthese["Par pays"]["Pays"].tolist() == ["Mali", "Togo"]
    assert synthese["Par pays"]["Enveloppe"].tolist() == [70, 25]


def test_rapprocher_quelques_lignes_et_cle_inconnue():
    passees = calendrier.evenements().query("Statut == 'Passée'").head(5)
    joint = calendrier.rapprocher(passees)
    assert len(joint) == 5
    assert set(calendrier.COLONNES_RESULTAT) <= set(joint.columns)

    inconnue = passees.head(1).assign(**{"Clé lien": "aucun-lien", "Clé pays-date": "aucun|2099"})
    joint = calendrier.rapprocher(inconnue)
    assert joint["Rapprochement"].tolist() == ["Aucun"]
    assert joint["Montant retenu (Mds FCFA)"].isna().all()


def test_semaines_du_mois_sans_ligne_vide():
    # Novembre 2026 commence un dimanche : la première semaine civile est écartée.
    semaines = calendrier.semaines_du_mois(pd.Timestamp("2026-11-01"))
    assert all(len(s) == 5 for s in semaines)
    assert semaines[0][0] == pd.Timestamp("2026-11-02")
    assert pd.Timestamp("2026-11-30") in semaines[-1]
    # Avec le week-end, le dimanche 1er novembre réapparaît.
    complet = calendrier.semaines_du_mois(pd.Timestamp("2026-11-01"), avec_weekend=True)
    assert complet[0][6] == pd.Timestamp("2026-11-01")


def test_enveloppe_d_une_emission_simultanee_non_sommee():
    """Trois titres annoncés à 50 Mds chacun : l'enveloppe de la séance est 50, pas 150."""
    lignes = pd.DataFrame({"Clé lien": ["mali-25-11"] * 3 + ["ci-01-12"],
                           "Montant mis en adjudication (Mds FCFA)": [50.0, 50.0, 50.0, 80.0],
                           "Montant annoncé opération (Mds FCFA)": [50.0, 50.0, 50.0, 80.0]})
    env = lignes.groupby("Clé lien").agg(**{"Env": calendrier.enveloppe_operation(lignes)})["Env"]
    assert env.to_dict() == {"ci-01-12": 80.0, "mali-25-11": 50.0}
    sans_colonne = lignes.drop(columns="Montant annoncé opération (Mds FCFA)")
    assert calendrier.enveloppe_operation(sans_colonne)[1] == "max"
