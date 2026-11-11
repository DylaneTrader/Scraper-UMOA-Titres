# -*- coding: utf-8 -*-
"""Rapports de la plateforme : note quotidienne, revue hebdomadaire, rapport de risque (PDF)
et classeur de données (Excel).

Chaque fonction rend le fichier en octets, sans rien écrire sur disque : la page Rapports le
propose au téléchargement, la ligne de commande (``python -m plateforme.rapports``) l'écrit
dans le dossier demandé. Aucune dépendance à Streamlit : les rapports tournent aussi dans
GitHub Actions.
"""
