# -*- coding: utf-8 -*-
"""Mémoire des calculs longs, en mémoire puis sur disque.

Le référentiel des titres demande une dizaine de secondes, l'évaluation des transactions
quelques-unes de plus : trop pour les refaire à chaque démarrage de l'application ou à chaque
rapport. Chaque résultat est gardé dans le processus et écrit en Parquet sous
``.cache/plateforme/``, sous un nom qui porte la signature des données et du code. Une
actualisation des données ou une modification d'un traitement change la signature : le
résultat périmé n'est jamais relu.

Parquet plutôt que pickle : relire un pickle exécute du code, ce qu'on ne veut pas d'un
fichier posé dans un dossier de cache.
"""
from __future__ import annotations

import functools
import hashlib
from pathlib import Path

import pandas as pd

from .. import config

DOSSIER = config.RACINE / ".cache" / "plateforme"
_SOURCES = ("data/_bi/*.csv", "data/benchmark/*.csv", "traitements/*.py",
            "plateforme/moteur/*.py", "plateforme/config.py")


@functools.lru_cache(maxsize=1)
def signature() -> str:
    """Empreinte des fichiers dont dépendent les calculs (nom, taille, date de modification)."""
    empreinte = hashlib.blake2b(digest_size=8)
    for motif in _SOURCES:
        for chemin in sorted(config.RACINE.glob(motif)):
            etat = chemin.stat()
            empreinte.update(f"{chemin.name}|{etat.st_size}|{etat.st_mtime_ns}".encode())
    return empreinte.hexdigest()


def _chemin(nom: str) -> Path:
    return DOSSIER / f"{nom}-{signature()}.parquet"


def _nettoyer(nom: str) -> None:
    """Supprime les versions périmées d'un résultat."""
    for ancien in DOSSIER.glob(f"{nom}-*.parquet"):
        if ancien != _chemin(nom):
            try:
                ancien.unlink()
            except OSError:
                pass


def memoriser(nom: str):
    """Décore une fonction sans argument qui rend un DataFrame.

    Lecture seule, disque plein ou colonne que Parquet ne sait pas écrire : le calcul
    aboutit quand même, il n'est simplement pas gardé sur disque.
    """
    def decorateur(fonction):
        @functools.lru_cache(maxsize=1)
        def calculer() -> pd.DataFrame:
            chemin = _chemin(nom)
            if chemin.exists():
                try:
                    return pd.read_parquet(chemin)
                except Exception:
                    pass
            resultat = fonction()
            try:
                DOSSIER.mkdir(parents=True, exist_ok=True)
                provisoire = chemin.with_suffix(".tmp")
                resultat.to_parquet(provisoire, index=True)
                provisoire.replace(chemin)
                _nettoyer(nom)
            except Exception:
                pass
            return resultat

        @functools.wraps(fonction)
        def enveloppe() -> pd.DataFrame:
            # Copie : un appelant qui ajoute une colonne ne doit pas la laisser aux suivants.
            return calculer().copy()

        enveloppe.vider = calculer.cache_clear
        return enveloppe
    return decorateur
