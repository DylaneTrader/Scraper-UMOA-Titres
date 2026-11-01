"""La skill umoa-qualite-donnees tourne sur les données du dépôt : chaque section s'exécute sans
plantage et aucune ne trouve d'erreur."""
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / ".claude" / "skills" / "umoa-qualite-donnees" / "scripts"))

import controler_donnees as Q  # noqa: E402


def test_chaque_section_tourne_sans_erreur():
    for nom, section in Q.SECTIONS.items():
        constats = section()
        erreurs = [c.libelle for c in constats if c.niveau == "erreur"]
        assert not erreurs, (nom, erreurs)


def test_un_taux_en_pourcentage_est_une_erreur(monkeypatch):
    import pandas as pd
    faux = pd.DataFrame({"Date": [pd.Timestamp("2026-10-23")], "Pays": ["Mali"], "Maturité": ["5 ans"],
                         "Maturité (années)": [5.0], "Taux zéro coupon": [6.5], "Taux après lissage": [6.5]})
    monkeypatch.setattr(Q.C, "courbes_taux", lambda: faux)
    assert any(c.niveau == "erreur" for c in Q.taux())
