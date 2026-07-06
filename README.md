# Scraper UMOA Titres & BRVM

Collecte automatisée des données du Marché des Titres Publics de la zone UEMOA
(UMOA-Titres) et des cours obligataires de la BRVM.

## Sources

| Source | Page | Contenu | Fréquence de publication |
|---|---|---|---|
| UMOA-Titres | [Données du marché secondaire](https://www.umoatitres.org/fr/donnees-du-marche-secondaire/) | Transactions du marché secondaire des titres publics depuis 2014 | Hebdomadaire |
| UMOA-Titres | [Calendrier des émissions](https://www.umoatitres.org/fr/calendrier-des-emissions-2/) | Émissions passées et à venir (BAT, OAT, émissions simultanées) | Continue |
| UMOA-Titres | [Courbe des taux](https://www.umoatitres.org/fr/ressources-2/courbe-des-taux/) | Courbes des taux zéro coupon et lissés par pays émetteur, depuis 2018 | Hebdomadaire (vendredi) |
| BRVM | [Cours des obligations](https://www.brvm.org/fr/cours-obligations/0) | Journée de cotation des obligations (cours différés de 15 min) | Quotidienne (jours ouvrés) |

## Structure du dépôt

```
├── .github/workflows/
│   └── actualisation-donnees.yml    # Actualisation automatique (GitHub Actions)
├── scripts/
│   ├── run_all.py                   # Lance les 4 scrapers
│   ├── scrape_marche_secondaire.py
│   ├── scrape_calendrier_emissions.py
│   ├── scrape_courbes_taux.py
│   ├── scrape_brvm_obligations.py
│   └── utils.py                     # Fonctions partagées
├── data/
│   ├── umoa_titres/
│   │   ├── marche_secondaire/       # Transactions (xlsx + csv)
│   │   ├── calendrier_emissions/    # Calendrier (xlsx + csv + ics)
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
