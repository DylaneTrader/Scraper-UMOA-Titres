"""Cauris recharge ses données quand les fichiers changent, sans redémarrage du serveur.

Sur Streamlit Cloud, un commit de données met à jour les fichiers mais garde le processus :
les caches en mémoire doivent être vidés dès que la signature des données change.
"""
import pytest

pytest.importorskip("streamlit")
from plateforme.ui import etat  # noqa: E402


def test_rechargement_quand_les_donnees_changent(monkeypatch):
    etat._donnees_en_memoire.clear()
    signatures = iter(["a", "a", "b", "b"])
    appels = []
    monkeypatch.setattr(etat, "_signature_donnees", lambda: next(signatures))
    monkeypatch.setattr(etat, "recharger", lambda: (appels.append(1), etat._donnees_en_memoire.clear()))
    assert etat.verifier_donnees() is False          # premier passage : rien à recharger
    assert etat.verifier_donnees() is False          # données inchangées
    assert etat.verifier_donnees() is True           # commit de données : rechargement
    assert etat.verifier_donnees() is False          # une seule fois
    assert appels == [1]


def test_signature_suit_les_fichiers_de_donnees(tmp_path, monkeypatch):
    from plateforme import config
    (tmp_path / "data" / "_bi").mkdir(parents=True)
    fichier = tmp_path / "data" / "_bi" / "courbes_taux.csv"
    fichier.write_text("Date\n2026-11-06\n", encoding="utf-8")
    monkeypatch.setattr(config, "RACINE", tmp_path)
    avant = etat._signature_donnees()
    fichier.write_text("Date\n2026-11-06\n2026-11-20\n", encoding="utf-8")
    assert etat._signature_donnees() != avant
