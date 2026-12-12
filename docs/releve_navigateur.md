# Relevé navigateur d'umoatitres.org

Depuis le 20-24 novembre 2026, umoatitres.org refuse les requêtes automatiques : Cloudflare
bloque la collecte de nuit, jusqu'à la lecture du `robots.txt`. Trois sources ne se mettent
plus à jour seules : les courbes de taux, les émissions du marché primaire et le calendrier.

Le site reste consultable dans un navigateur. Le relevé navigateur s'appuie sur cette
consultation ordinaire : un favori lit, dans l'onglet ouvert, les mêmes flux JSON que les
pages du site, et télécharge un fichier que le dépôt importe ensuite.

**Depuis le 25/11/2026, seules les courbes de taux sont relevées.** Le `robots.txt` du site
interdit désormais tout le dossier `/wp-json/` (`Disallow: /wp-json/`), où se trouvent les
trois flux d'émissions (passées, à venir, planifiées), et demande 10 secondes entre deux
requêtes (`Crawl-delay: 10`). Le favori respecte ces règles : il ne lit plus que les
courbes, et note dans le fichier les flux interdits. Les adjudications et le calendrier
restent figés à leur dernière collecte (adjudications au 24/11/2026, calendrier jusqu'au
29/12/2026) tant que le site ne les autorise pas ou ne donne pas d'accès officiel.

**Depuis le 12/12/2026, un second favori, « Capture UMOA », reprend les adjudications et le
calendrier** sans aucune requête : il lit seulement la page que la personne a ouverte
(tableaux, définitions, texte), une page par clic (section « Capture d'une page » plus bas).

## Une fois : installer le favori

1. Dans le dépôt, générer l'adresse du favori :

   ```bash
   python scripts/importer_releve.py bookmarklet
   ```

   La commande affiche une longue adresse qui commence par `javascript:`. La copier en
   entier.
2. Dans Chrome : clic droit sur la barre de favoris, « Ajouter une page… ». Nom :
   `Relevé UMOA` ; URL : coller l'adresse copiée. Enregistrer.

Le code du favori est `scripts/releve_navigateur.js`. Après une modification de ce fichier,
regénérer l'adresse et mettre le favori à jour.

## Chaque semaine : faire le relevé

Le rythme retenu est **un relevé chaque vendredi soir**. D'après l'historique du dépôt
(juillet à novembre 2026) : une courbe de taux par semaine, datée du vendredi et visible au
plus tard le lundi suivant ; environ trois adjudications par semaine (surtout mardi, mercredi
et vendredi), publiées le soir même ; le calendrier des émissions par blocs trimestriels
(14/07, 09/10 ; le bloc de janvier à mars 2027 est attendu début janvier). Le relevé du
vendredi prend donc la courbe de la semaine précédente et les adjudications de la semaine ;
le calendrier est à capturer à la sortie de chaque trimestre. Un relevé reste valable
10 jours (voir plus bas).

1. Ouvrir <https://umoatitres.org> dans Chrome.
2. Cliquer sur le favori « Relevé UMOA ». Un bandeau bleu suit la lecture (une quinzaine
   de secondes pour les seules courbes, délai du site compris ; 5 à 6 minutes si les flux
   d'émissions redevenaient permis). Le fichier `umoa_releve_AAAA-MM-JJ.json.gz` arrive dans
   les Téléchargements. Le bandeau final liste les flux non relevés parce qu'interdits. En
   cas d'échec, il passe au rouge et dit pourquoi.
3. Importer le fichier, au choix :
   - **depuis GitHub, sans rien installer** : sur la branche `main`, ouvrir le dossier
     `data/releves/`, puis « Add file » > « Upload files », déposer le fichier et valider
     (« Commit changes »). Le workflow « Import d'un relevé navigateur » importe le relevé,
     retire le fichier du dépôt et commite les données (quelques minutes, onglet Actions) ;
   - **depuis un poste avec le dépôt cloné** :

     ```bash
     python scripts/importer_releve.py ~/Downloads/umoa_releve_2026-11-27.json.gz
     git add data/ && git commit -m "Relevé navigateur du 27/11/2026" && git push
     ```

Cauris et les autres consommateurs lisent `data/` : ils voient les nouvelles données dès le
commit (le cache de Cauris change de signature avec les fichiers de `data/_bi/`).

## Ce que font les deux scripts

**Le favori** (`scripts/releve_navigateur.js`) :

- vérifie qu'il tourne bien sur umoatitres.org ;
- lit le `robots.txt` (mêmes règles que `scripts/conformite.py`) ; il s'arrête si le
  fichier est refusé ou si les courbes sont interdites, et laisse de côté les flux
  d'émissions interdits en les notant dans le fichier ;
- lit les flux permis, en respectant le `Crawl-delay` du site (une seconde au moins), avec
  reprise si le site répond 503 (« données en préparation ») ;
- calcule une empreinte (nombre de lignes, sommes des montants, dernières dates) ;
- compresse le tout et le télécharge. Rien n'est envoyé ailleurs que sur le disque.

**L'importeur** (`scripts/importer_releve.py`) :

1. lit le fichier et contrôle son format : les courbes sont obligatoires, un flux
   d'émissions ne peut manquer que s'il est noté interdit par le `robots.txt` ;
2. recalcule l'empreinte et la compare à celle du navigateur : un fichier tronqué ou
   modifié est refusé ;
3. refuse un relevé plus ancien que les données déjà en place (`--force` pour passer
   outre) ;
4. exécute sans réseau, sur le contenu du relevé, les scrapers dont les flux sont présents
   (aujourd'hui : celui des courbes) : conversion, fusion avec l'historique et garde-fous
   sont exactement ceux de la collecte de nuit ;
5. relance la préparation BI, le résumé technique et le benchmark ;
6. inscrit le relevé dans `data/sources_conformite.json`, sous l'entrée
   `umoatitres.org (relevé navigateur)`.

`python scripts/importer_releve.py FICHIER --verifier` fait les contrôles 1 à 3 sans rien
modifier.

## Capture d'une page : adjudications et calendrier

Le favori « Capture UMOA » (`scripts/capture_page.js`) ne fait aucune requête, ni vers
`/wp-json/` ni ailleurs : il garde ce que la page affichée contient déjà, et télécharge
`umoa_capture_AAAA-MM-JJ_HHMMSS_<page>.json.gz`.

Installation, une fois : `python scripts/importer_releve.py bookmarklet capture`, puis un
favori « Capture UMOA » avec cette adresse, comme pour le relevé.

Chaque vendredi soir, après le relevé des courbes :

1. Ouvrir dans Chrome la page des résultats d'émissions d'umoatitres.org, celle qui montre
   les adjudications de la semaine. Si le tableau est paginé, choisir d'abord l'affichage du
   plus grand nombre de lignes ; sinon, cliquer le favori sur chaque page du tableau.
2. Cliquer sur « Capture UMOA ». Le bandeau bleu donne le nombre de tableaux et de lignes lus
   et prévient si la page est paginée.
3. À la sortie du calendrier trimestriel (vers le 15 de janvier, avril, juillet et octobre),
   faire de même sur la page du calendrier ou des émissions à venir.
4. Déposer les fichiers dans `data/releves/` sur main (« Add file » > « Upload files »), avec
   le relevé s'il y en a un : le workflow importe le relevé le plus récent et toutes les
   captures.

À l'import (`scripts/importer_capture.py`) :

- les colonnes sont reconnues par leurs en-têtes (« ISIN », « Montant retenu », « Taux moyen
  pondéré », « Date de l'opération »...), en lignes ou en colonnes (fiche d'une émission) ;
  pays et date de la page servent de repli ;
- une adjudication déjà dans l'historique n'est jamais remplacée : la capture n'ajoute que
  les opérations nouvelles ;
- l'agenda n'est remplacé que pour les journées présentes dans la capture ;
- chaque capture est archivée dans `data/umoa_titres/captures_pages/`. Une page dont aucun
  tableau n'est reconnu n'échoue pas : l'import le signale (avertissement dans le workflow)
  et la capture archivée sert à ajuster la lecture.

La mise en page des pages d'émissions d'umoatitres.org n'est pas documentée et n'a pas pu
être vue depuis la collecte automatique : la lecture des en-têtes est à vérifier sur la
première capture réelle.

## La collecte de nuit pendant le blocage

Depuis le 12/12/2026, la collecte de nuit (`scripts/run_all.py`, workflow « Actualisation
des données ») ne lit plus umoatitres.org : ses trois sources (courbes, émissions,
calendrier) échouaient chaque soir sur le `robots.txt` du site. Elle ne lance plus que le
marché secondaire, les obligations BRVM et la BCEAO. Les données d'umoatitres.org ne viennent
plus que des relevés navigateur, importés par le workflow « Import d'un relevé navigateur ».
`python scripts/run_all.py --avec-umoatitres` relance les trois sources, le `robots.txt` étant
toujours lu avant toute requête, si le site les autorise de nouveau.

Le contrôle de qualité (section collecte) garde le refus du site en alerte et signale un
relevé de plus de 10 jours ; sa section fraîcheur passe en alerte après 17 jours sans courbe,
21 jours sans adjudication et 35 jours sans séance au calendrier.

Toute autre panne (réponse illisible, structure changée) reste une erreur, relevé ou non.

## Limites

- Le relevé dépend d'un geste humain chaque semaine : en son absence, les trois sources
  vieillissent, comme pendant le blocage.
- Le favori n'est pas automatisé (pas de navigateur piloté sur un serveur) : ce serait
  contourner un blocage voulu par le site. La consultation reste celle d'une personne.
- Les adjudications et le calendrier ne sont plus relevés : le site les interdit
  explicitement aux programmes depuis le 25/11/2026. Le favori ne contourne pas cette
  règle.
- Le `robots.txt` règle l'accès des robots, pas l'usage des données : les conditions
  d'utilisation du site s'appliquent. La solution durable est un accès officiel aux flux
  demandé à UMOA-Titres, ou l'autorisation de la collecte du dépôt.

## Fichiers téléchargés depuis le site (depuis le 12/12/2026)

Les pages « Courbes des taux » et « Marché primaire » du site refondu ne contiennent pas de
tableau : la courbe s'affiche en graphique et les données sont proposées en téléchargement. Le
favori « Capture UMOA » n'y lit donc rien (trois captures du 12/12/2026, zéro tableau). Le
relevé se fait en enregistrant les fichiers eux-mêmes, d'un clic, dans le navigateur :

1. page « Courbes des taux », liste « Historique des courbes » : un fichier
   `XLS COURBES DE TAUX au JJ/MM/AAAA` par semaine absente de l'historique ;
2. page « Marché primaire » : la « Synthèse du Marché primaire des Titres Publics » et la
   « Liste des titres publics émis par voie d'adjudication en vie » du dernier mois ;
3. dépôt des fichiers dans `data/releves/` sur GitHub (« Add file » > « Upload files »).

`scripts/importer_fichiers_site.py` lit les classeurs de courbes (une feuille par pays, tableau
sous la cellule « Maturité », date du titre de la feuille ou du nom du fichier) et les fusionne
avec l'historique. Il archive les rapports mensuels dans `data/umoa_titres/rapports_mensuels/`,
en attendant d'en ajouter la lecture d'après les premiers fichiers réels. Aucune requête n'est
faite au site.


## Marche à suivre hebdomadaire (depuis le 12/12/2026)

Chaque vendredi soir, et le dernier jour ouvré du mois :

1. page « Émissions » : cliquer le favori « Capture UMOA ». La page montre les vingt dernières
   opérations réalisées (environ deux semaines), les émissions à venir et le calendrier
   prévisionnel. Elle ne donne ni ISIN, ni taux, ni montant retenu ; une semaine sans capture
   laisse un trou que seule la fiche de chaque séance peut combler ;
2. pour chaque séance de la semaine : bouton « Plus d'infos », puis le favori sur la fiche de la
   séance (ISIN, montants retenus, taux et prix). Une fiche lue avec ISIN remplace la ligne
   partielle venue de la page Émissions ;
3. page « Courbes des taux » : « Télécharger Rapport Excel » sur la courbe du vendredi (ou le
   fichier « XLS COURBES DE TAUX au … » de la liste) ;
4. en début de mois, page « Marché primaire » : le PDF « Liste des titres publics émis par voie
   d'adjudication en vie » du mois écoulé ;
5. dépôt de tous les fichiers dans `data/releves/` (« Add file » > « Upload files »).

Les captures successives se chevauchent sans risque : une séance déjà dans l'historique n'est
pas ajoutée deux fois (ISIN et date, ou pays et date sans ISIN), et les fichiers à venir et le
calendrier sont fusionnés opération par opération. Les rachats, publiés en montants négatifs,
restent dans l'historique avec la précision « Rachat simultané », comme ceux de l'ancien site :
les tables BI les écartent des émissions retenues.
