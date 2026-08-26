# Scraper UMOA Titres & BRVM

Collecte automatisée des données du Marché des Titres Publics de la zone UEMOA
(UMOA-Titres) et des cours obligataires de la BRVM.

## Sources

| Source | Page | Contenu | Fréquence de publication |
|---|---|---|---|
| UMOA-Titres | [Données du marché secondaire](https://www.umoatitres.org/fr/donnees-du-marche-secondaire/) | Transactions du marché secondaire des titres publics depuis 2014 | Hebdomadaire |
| UMOA-Titres | [Calendrier des émissions](https://www.umoatitres.org/fr/calendrier-des-emissions-2/) | Émissions passées et à venir (BAT, OAT, émissions simultanées) | Continue |
| UMOA-Titres | [Avis, données et résultats](https://www.umoatitres.org/fr/notices-data-results/) | Résultats détaillés des adjudications du marché primaire depuis 2014 (montants soumis/retenus, taux, ISIN) | Après chaque adjudication |
| UMOA-Titres | [Courbe des taux](https://www.umoatitres.org/fr/ressources-2/courbe-des-taux/) | Courbes des taux zéro coupon et lissés par pays émetteur, depuis 2018 | Hebdomadaire (vendredi) |
| BRVM | [Cours des obligations](https://www.brvm.org/fr/cours-obligations/0) | Journée de cotation des obligations (cours différés de 15 min) | Quotidienne (jours ouvrés) |

## Structure du dépôt

```
├── .github/workflows/
│   └── actualisation-donnees.yml    # Actualisation automatique (GitHub Actions)
├── scripts/
│   ├── run_all.py                   # Lance les 5 scrapers
│   ├── scrape_marche_secondaire.py
│   ├── scrape_calendrier_emissions.py
│   ├── scrape_emissions_primaire.py
│   ├── scrape_courbes_taux.py
│   ├── scrape_brvm_obligations.py
│   └── utils.py                     # Fonctions partagées
├── data/
│   ├── umoa_titres/
│   │   ├── marche_secondaire/       # Transactions (xlsx + csv)
│   │   ├── calendrier_emissions/    # Calendrier (xlsx + csv + ics)
│   │   ├── emissions_primaire/      # Adjudications passées, à venir, planifiées (xlsx + 3 csv)
│   │   └── courbes_taux/
│   │       ├── historique/          # Historique consolidé toutes dates (xlsx + csv)
│   │       ├── fichiers_bruts/      # Dernier fichier hebdomadaire publié tel quel
│   │       └── graphiques/
│   │           ├── dernieres_courbes/   # 1 image par pays (dernière courbe)
│   │           ├── comparaison/         # Tous les pays sur un même graphique
│   │           └── evolution/           # Évolution des taux 1/5/10 ans par pays
│   └── brvm/
│       └── obligations/
│           ├── obligations_brvm_latest.xlsx|csv   # Dernière cotation
│           └── archives/                          # 1 fichier par jour de cotation
└── docs/
    ├── documents_officiels/         # Réglementation et guides (PDF)
    ├── listes_acteurs/              # SVT, SGI, établissements de crédit (xlsx)
    └── archives_manuelles/          # Fichiers téléchargés manuellement avant automatisation
```

## Actualisation automatique

Le workflow GitHub Actions [`actualisation-donnees.yml`](.github/workflows/actualisation-donnees.yml)
s'exécute **tous les jours ouvrés à 18h00 UTC** (et manuellement via *Run workflow*).
Il lance les 4 scrapers puis committe les fichiers de `data/` qui ont changé.

Le scraper des courbes de taux est **incrémental** : seuls les fichiers
hebdomadaires absents de l'historique consolidé sont téléchargés.

## Rapport Power BI (CGF Gestion)

Un rapport Power BI (`Reporting BI.pbip`, format PBIP/TMDL) destiné aux
**gestionnaires de portefeuilles** est inclus, aux couleurs du logo CGF Gestion.

- **Connexion aux données** : Power Query lit les CSV « prêts pour la BI »
  (`data/_bi/`) depuis GitHub via l'**API authentifiée** (le dépôt est privé).
  Les données proviennent donc toujours de GitHub (mises à jour par GitHub
  Actions) — aucune dépendance aux fichiers locaux, et le rapport est
  partageable à plusieurs personnes.
- **Configuration du jeton (à faire une fois)** :
  1. Créer un **fine-grained PAT** GitHub : *Settings → Developer settings →
     Personal access tokens → Fine-grained tokens*. Portée : ce dépôt
     uniquement ; permission **Repository → Contents : Read-only**.
  2. Dans Power BI Desktop : *Transformer les données → Gérer les paramètres →*
     `GitHubToken` → coller le jeton.
  3. À la première actualisation, si Power BI demande des identifiants pour
     `api.github.com`, choisir **Anonyme** (l'authentification passe par
     l'en-tête, pas par les identifiants Power BI).
  - Pour partager : **publier le rapport dans le service Power BI** et y définir
    le paramètre `GitHubToken` + une actualisation planifiée. Les gestionnaires
    consultent le rapport publié sans manipuler ni jeton ni fichiers locaux.
  - Le dépôt et la branche cibles sont fixés dans la fonction `GitHubFichier`
    (`Reporting BI.SemanticModel/definition/expressions.tmdl`).
- **Fichiers `data/_bi/`** : générés par [`scripts/preparer_donnees_bi.py`](scripts/preparer_donnees_bi.py)
  (colonnes propres, numériques normalisés, dates ISO). Ce script est exécuté
  automatiquement par `run_all.py`, donc le jeu de données BI se rafraîchit avec
  le pipeline.
- **Pages du rapport** :
  1. **Accueil** — synthèse KPI (volume échangé, transactions, rendement, émissions à venir, obligations cotées) + volume par année/émetteur
  2. **Marché secondaire** — évolution des volumes, rendement pondéré par émetteur, détail
  3. **Courbes de taux** — courbe par pays (dernière publication), évolution des taux
  4. **Calendrier des émissions** — émissions par pays/instrument, détail passé/à venir
  5. **Cotations BRVM** — indicateurs et table des obligations cotées
- **Thème** : `Reporting BI.Report/StaticResources/RegisteredResources/CGFGestion.json`
  (palette bleue du logo CGF Gestion).

> Ouvrir `Reporting BI.pbip` dans Power BI Desktop puis **Actualiser** pour
> charger les données. Le modèle sémantique et les pages sont versionnés en TMDL
> et JSON — modifiables directement ou dans l'éditeur.

## Exécution locale

```bash
pip install -r requirements.txt
python scripts/run_all.py          # tout actualiser
python scripts/scrape_courbes_taux.py   # ou une source en particulier
```

## Notes

- Les taux des courbes sont stockés en valeur décimale (0.065 = 6,5 %).
- Le récapitulatif du marché secondaire provient du Google Sheet public
  exposé par UMOA-Titres (export xlsx direct).
- Le calendrier des émissions est extrait du flux JSON du plugin calendrier
  du site UMOA-Titres ; le flux iCal complet est archivé en parallèle.
- Marché primaire : la page « Avis, données et résultats » rend ses trois
  tableaux côté serveur (~4,5 Mo de HTML), sans appel AJAX. Le montant annoncé
  est **celui de l'opération entière**, répété sur chaque titre d'une émission
  simultanée : ne jamais le sommer ligne à ligne. `data/_bi/emissions_primaire.csv`
  fournit pour cela les agrégats `… opération (Mds FCFA)` et l'indicateur
  `Premier titre de l'opération`.
