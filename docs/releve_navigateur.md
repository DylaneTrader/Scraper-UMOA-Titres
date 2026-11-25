# Relevé navigateur d'umoatitres.org

Depuis le 20-24 novembre 2026, umoatitres.org refuse les requêtes automatiques : Cloudflare
bloque la collecte de nuit, jusqu'à la lecture du `robots.txt`. Trois sources ne se mettent
plus à jour seules : les courbes de taux, les émissions du marché primaire et le calendrier.

Le site reste consultable dans un navigateur. Le relevé navigateur s'appuie sur cette
consultation ordinaire : un favori lit, dans l'onglet ouvert, les mêmes flux JSON que les
pages du site, et télécharge un fichier que le dépôt importe ensuite.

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

Le bon moment est le vendredi soir ou le lundi matin, après la publication hebdomadaire des
courbes de taux. Le relevé doit avoir moins de 7 jours (voir plus bas).

1. Ouvrir <https://umoatitres.org> dans Chrome.
2. Cliquer sur le favori « Relevé UMOA ». Un bandeau bleu suit la lecture. Le site met
   environ deux minutes à servir chaque flux d'émissions : compter 5 à 6 minutes en tout,
   onglet ouvert. Le fichier `umoa_releve_AAAA-MM-JJ.json.gz` arrive dans les
   Téléchargements (1 Mo environ). En cas d'échec, le bandeau passe au rouge et dit
   pourquoi.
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
- lit le `robots.txt` et s'arrête si l'une des quatre adresses est interdite, ou si le
  `robots.txt` est refusé (mêmes règles que `scripts/conformite.py`) ;
- lit les quatre flux, une seconde au moins entre deux requêtes, avec reprise si le site
  répond 503 (« données en préparation ») :
  courbes de taux, émissions passées, à venir et planifiées ;
- calcule une empreinte (nombre de lignes, sommes des montants, dernières dates) ;
- compresse le tout et le télécharge. Rien n'est envoyé ailleurs que sur le disque.

**L'importeur** (`scripts/importer_releve.py`) :

1. lit le fichier et contrôle son format ;
2. recalcule l'empreinte et la compare à celle du navigateur : un fichier tronqué ou
   modifié est refusé ;
3. refuse un relevé plus ancien que les données déjà en place (`--force` pour passer
   outre) ;
4. exécute les trois scrapers du dépôt sans réseau, sur le contenu du relevé : conversion,
   fusion avec l'historique et garde-fous sont exactement ceux de la collecte de nuit ;
5. relance la préparation BI, le résumé technique et le benchmark ;
6. inscrit le relevé dans `data/sources_conformite.json`, sous l'entrée
   `umoatitres.org (relevé navigateur)`.

`python scripts/importer_releve.py FICHIER --verifier` fait les contrôles 1 à 3 sans rien
modifier.

## La collecte de nuit pendant le blocage

La collecte de nuit continue d'essayer umoatitres.org chaque soir. Tant qu'un relevé
navigateur de **moins de 7 jours** a été importé, un refus du site (robots.txt, HTTP 401 ou
403) n'est plus qu'un avertissement : le workflow reste vert et les données du relevé sont
conservées. Passé 7 jours, le refus redevient une erreur, et le contrôle de qualité
(`umoa-qualite-donnees`, section collecte) signale qu'un relevé est à refaire.

Toute autre panne (réponse illisible, structure changée) reste une erreur, relevé ou non.

## Limites

- Le relevé dépend d'un geste humain chaque semaine : en son absence, les trois sources
  vieillissent, comme pendant le blocage.
- Le favori n'est pas automatisé (pas de navigateur piloté sur un serveur) : ce serait
  contourner un blocage voulu par le site. La consultation reste celle d'une personne.
- Le `robots.txt` règle l'accès des robots, pas l'usage des données : les conditions
  d'utilisation du site s'appliquent. La solution durable est un accès officiel aux flux
  demandé à UMOA-Titres, ou l'autorisation de la collecte du dépôt.
