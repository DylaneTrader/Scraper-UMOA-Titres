# Fichiers déposés pour umoatitres.org

Déposer ici, sur `main` (« Add file » > « Upload files » sur GitHub), l'un ou l'autre :

- les **fichiers que le site publie en téléchargement**, enregistrés tels quels depuis le
  navigateur :
  - courbes de taux : page « Courbes des taux », liste « Historique des courbes », un fichier
    `XLS COURBES DE TAUX au JJ/MM/AAAA` par semaine manquante ;
  - rapports mensuels : page « Marché primaire », « Synthèse du Marché primaire des Titres
    Publics » et « Liste des titres publics émis par voie d'adjudication en vie » ;
- le fichier `umoa_releve_….json.gz` ou `umoa_capture_….json.gz` produit par un favori
  (mode d'emploi : `docs/releve_navigateur.md`).

Le workflow « Import d'un relevé navigateur » importe le tout (scripts/importer_releve.py), retire
les fichiers déposés du dossier et commite les données. Les courbes rejoignent l'historique
consolidé ; les rapports mensuels sont archivés dans `data/umoa_titres/rapports_mensuels/`.
