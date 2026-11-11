# -*- coding: utf-8 -*-
"""Production des rapports en ligne de commande.

    python -m plateforme.rapports --tout --sortie rapports/
    python -m plateforme.rapports --risque --portefeuille positions.csv --nom "Fonds A"
    python -m plateforme.rapports --tout --date 2025-06-13

Avec ``--date``, les rapports sont reconstitués tels qu'ils se présentaient ce jour-là, à
partir des seules données connues à cette date.

Sans portefeuille, le rapport de risque et le classeur portent sur le portefeuille de
démonstration. Les fichiers vont dans ``rapports/`` à la racine du dépôt par défaut, jamais
dans ``data/``.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

from .. import config
from ..moteur import marche, portefeuille as pf, synthese
from . import classeur, pdf

DEMONSTRATION = "Portefeuille de démonstration"


def _arguments(argv: list[str] | None) -> argparse.Namespace:
    parseur = argparse.ArgumentParser(prog="python -m plateforme.rapports",
                                      description="Produit les rapports de la plateforme.")
    parseur.add_argument("--quotidien", action="store_true", help="note quotidienne (PDF)")
    parseur.add_argument("--hebdomadaire", action="store_true", help="revue hebdomadaire (PDF)")
    parseur.add_argument("--risque", action="store_true", help="rapport de risque (PDF)")
    parseur.add_argument("--classeur", action="store_true", help="classeur de données (Excel)")
    parseur.add_argument("--tout", action="store_true", help="les quatre rapports")
    parseur.add_argument("--sortie", type=Path, default=config.DOSSIER_RAPPORTS,
                         help="dossier de sortie (par défaut : rapports/ à la racine)")
    parseur.add_argument("--portefeuille", type=Path,
                         help="positions en CSV ou Excel (par défaut : démonstration)")
    parseur.add_argument("--nom", help="nom du portefeuille affiché dans les rapports")
    parseur.add_argument("--date", type=pd.Timestamp,
                         help="date d'un rapport passé, AAAA-MM-JJ (par défaut : aujourd'hui)")
    arguments = parseur.parse_args(argv)
    if not any((arguments.quotidien, arguments.hebdomadaire, arguments.risque,
                arguments.classeur, arguments.tout)):
        parseur.error("indiquer au moins un rapport, ou --tout")
    if arguments.tout:
        arguments.quotidien = arguments.hebdomadaire = arguments.risque = True
        arguments.classeur = True
    return arguments


def _positions(arguments: argparse.Namespace) -> tuple[pd.DataFrame, str]:
    if arguments.portefeuille is None:
        return pf.demonstration(marche.univers()), arguments.nom or DEMONSTRATION
    positions, messages = pf.lire_fichier(arguments.portefeuille.read_bytes(),
                                          arguments.portefeuille.name)
    for message in messages:
        print(f"  {message}", file=sys.stderr)
    return positions, arguments.nom or arguments.portefeuille.stem


def main(argv: list[str] | None = None) -> int:
    arguments = _arguments(argv)
    sortie: Path = arguments.sortie
    sortie.mkdir(parents=True, exist_ok=True)
    aujourdhui = pd.Timestamp.today().normalize()
    if arguments.date is not None and arguments.date.normalize() < aujourdhui:
        aujourdhui = arguments.date.normalize()
        print(f"Préparation du contexte de marché au {aujourdhui:%d/%m/%Y}…")
        ctx = synthese.contexte(min(aujourdhui, marche.date_de_reference()))
    else:
        print("Préparation du contexte de marché…")
        ctx = synthese.contexte()
    besoin_positions = arguments.risque or arguments.classeur
    positions, nom = _positions(arguments) if besoin_positions else (None, "")

    taches = []
    if arguments.quotidien:
        taches.append((f"Note_quotidienne_UMOA_{aujourdhui:%Y-%m-%d}.pdf",
                       lambda: pdf.note_quotidienne(ctx, aujourdhui)))
    if arguments.hebdomadaire:
        taches.append((f"Revue_hebdomadaire_UMOA_{ctx['semaine'][1]:%Y-%m-%d}.pdf",
                       lambda: pdf.revue_hebdomadaire(ctx)))
    if arguments.risque:
        valorisation = marche.date_de_valorisation(ctx["date"])
        taches.append((f"Rapport_de_risque_{valorisation:%Y-%m-%d}.pdf",
                       lambda: pdf.rapport_risque(positions, nom, None, ctx)))
    if arguments.classeur:
        taches.append((f"Donnees_marche_UMOA_{ctx['date']:%Y-%m-%d}.xlsx",
                       lambda: classeur.classeur(ctx, positions, nom)))

    for fichier, produire in taches:
        chemin = sortie / fichier
        chemin.write_bytes(produire())
        print(f"  {chemin}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
