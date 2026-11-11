# -*- coding: utf-8 -*-
"""Cauris : centre d'analyse du marché des titres publics de l'UMOA.

Trois étages, du calcul vers l'écran :

    moteur/    analyses sans interface (courbes, valorisation, portefeuille, risque,
               attribution, signaux), importables depuis un script ou un test ;
    rapports/  notes PDF et classeurs Excel construits sur le moteur ;
    ui/, vues/ application Streamlit, qui ne fait qu'afficher ce que le moteur calcule.

Le moteur s'appuie sur ``traitements/`` (lecture de ``data/_bi``, référentiel, moteur
obligataire) et ne le modifie pas.
"""
