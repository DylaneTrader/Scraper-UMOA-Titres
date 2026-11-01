"""Traitements des données UMOA-Titres et obligations BRVM, sans interface.

Lecture et normalisation de ``data/_bi/`` (``chargement``), courbes de taux reconstruites
(``courbes``), référentiel des titres (``referentiel``), marchés primaire et secondaire
(``primaire``, ``secondaire``, ``qualite_prix``), benchmark obligataire (``benchmark``), risque de
taux (``risque``), calendrier des émissions (``calendrier``) et moteur obligataire (``simulateur``).

Copie de ``umoa-titres/app/lib/`` du dépôt Reporting, qui affiche ces calculs : une correction faite
dans l'un doit être reportée dans l'autre.
"""
