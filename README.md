# Scraper UMOA Titres & BRVM

Dépôt de données du Marché des Titres Publics de la zone UEMOA (UMOA-Titres) et
des cours obligataires de la BRVM : collecte automatisée, traitements (fichiers
prêts pour la BI, synthèse des marchés, benchmark obligataire, module
`traitements/`), tests et skills Claude Code. Le rapport Power BI qui lit ces
données est dans `DylaneTrader/Reporting` (dossier `umoa-titres/`).

## Plateforme d'analyse

`plateforme/` est le centre d'analyse construit sur ces données : courbes, marché
primaire et secondaire, valeur relative, émetteurs, titres, calendrier, indice,
portefeuille (valorisation, risque, limites, simulation d'ordres, attribution) et
rapports téléchargeables (note quotidienne, revue hebdomadaire, rapport de risque,
classeur Excel). Mode d'emploi et méthodes : [plateforme/README.md](plateforme/README.md).

```bash
pip install -r plateforme/requirements.txt
streamlit run plateforme/app.py
python -m plateforme.rapports --tout --sortie rapports/   # rapports sans l'interface
```

## Sources

| Source | Page | Contenu | Fréquence de publication |
|---|---|---|---|
| UMOA-Titres | [Données du marché secondaire](https://www.umoatitres.org/fr/donnees-du-marche-secondaire/) | Transactions du marché secondaire des titres publics depuis 2014 | Hebdomadaire |
| UMOA-Titres | [API des émissions](https://umoatitres.org/wp-json/uemoa/v1/emissions?status=avenir&post_id=374) (`status=avenir` et `planifiee`) | Calendrier des émissions annoncées et planifiées (BAT, OAT, émissions simultanées), historique des événements passés depuis 2017 | Continue |
| UMOA-Titres | [API des émissions](https://umoatitres.org/wp-json/uemoa/v1/emissions?status=passe&post_id=374) (`status=passe`) | Résultats détaillés des adjudications du marché primaire depuis 2014 (montants soumis/retenus, taux, ISIN) | Après chaque adjudication |
| UMOA-Titres | [Courbes de taux (JSON)](https://umoatitres.org/wp-content/uploads/umoa-titres/courbes-taux.json) | Courbes des taux zéro coupon et lissés par pays émetteur, depuis le 31/12/2018 | Hebdomadaire (vendredi) |
| BRVM | [Cours des obligations](https://www.brvm.org/fr/cours-obligations/0) | Journée de cotation des obligations (cours différés de 15 min) | Quotidienne (jours ouvrés) |
| BCEAO | [Réunions du Comité de Politique Monétaire](https://www.bceao.int/fr/reunions) et [communiqués de presse](https://www.bceao.int/fr/communique-presse) | Décisions du Comité depuis sa première réunion (septembre 2010) : taux directeur, guichet de prêt marginal, réserves obligatoires, date d'effet | Trimestrielle |
| BCEAO | [Bulletin mensuel des statistiques](https://www.bceao.int/fr/publications/bulletins) | Partie II : dates d'effet officielles des taux directeurs, taux moyen pondéré des adjudications de refinancement, réserves obligatoires par pays, inflation par pays (depuis 2018) | Mensuelle (environ six semaines après le mois couvert) |

## Structure du dépôt

```
├── .github/workflows/
│   └── actualisation-donnees.yml    # Actualisation automatique (GitHub Actions)
├── scripts/
│   ├── run_all.py                   # Lance les 7 scrapers
│   ├── scrape_marche_secondaire.py
│   ├── scrape_calendrier_emissions.py
│   ├── scrape_emissions_primaire.py
│   ├── scrape_courbes_taux.py
│   ├── scrape_brvm_obligations.py
│   ├── scrape_politique_monetaire.py # Décisions du Comité de Politique Monétaire (BCEAO)
│   ├── scrape_bulletin_statistiques.py # Bulletin mensuel BCEAO (taux, refinancement, inflation)
│   ├── nettoyer_historique_brvm.py  # Archive BRVM 2018-2025 (import manuel)
│   ├── resume_technique_marches.py  # Synthèse xlsx des deux marchés
│   ├── construire_benchmark.py      # Indice obligataire base 100 (31/12/2019)
│   ├── preparer_donnees_bi.py       # CSV « prêts pour la BI » (data/_bi/)
│   ├── finance.py                   # Conventions obligataires (prix, rendement, duration)
│   ├── conformite.py                # Respect du robots.txt, journal des collectes
│   └── utils.py                     # Fonctions partagées
├── traitements/                     # Lecture de data/_bi et calculs : courbes, référentiel,
│                                    # primaire, secondaire, benchmark, risque, calendrier,
│                                    # moteur obligataire (copie de Reporting/umoa-titres/app/lib)
├── plateforme/                      # Centre d'analyse (Streamlit), moteur, rapports PDF et Excel
├── app/                             # Simulateur BAT et OAT d'origine (repris dans la plateforme)
├── tests/                           # pytest : benchmark, moteur obligataire, robots.txt, plateforme
├── .claude/                         # Skills et agent Claude Code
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
│   ├── brvm/
│   │   └── obligations/
│   │       ├── obligations_brvm_latest.xlsx|csv   # Dernière cotation
│   │       ├── archives/                          # 1 fichier par jour de cotation
│   │       └── historique/                        # Bulletins mensuels 2018-2025 nettoyés
│   ├── bceao/
│   │   ├── politique_monetaire/
│   │   │   └── communiques_cpm.csv                # Texte des communiqués du Comité
│   │   └── bulletin_statistiques/                 # Registre des bulletins lus, taux directeurs
│   │                                              # et réserves obligatoires du bulletin
│   ├── _bi/                         # CSV « prêts pour la BI », lus par Reporting ;
│   │                                # politique_monetaire.csv : une ligne par réunion du Comité ;
│   │                                # inflation_uemoa.csv, refinancement_bceao.csv : bulletin BCEAO ;
│   │                                # emissions_primaire_retenues.csv : adjudications classiques
│   ├── sources_conformite.json      # Journal des collectes (robots.txt, délais, requêtes)
│   ├── synthese/
│   │   └── resume_technique_marches.xlsx          # Synthèse des deux marchés (9 feuilles)
│   └── benchmark/
│       └── benchmark_obligataire.xlsx|csv         # Indice base 100 au 01/01/2020
└── docs/
    ├── documents_officiels/         # Réglementation et guides (PDF)
    ├── listes_acteurs/              # SVT, SGI, établissements de crédit (xlsx)
    └── archives_manuelles/          # Fichiers téléchargés manuellement avant automatisation
```

## Actualisation automatique

Le workflow GitHub Actions [`actualisation-donnees.yml`](.github/workflows/actualisation-donnees.yml)
s'exécute **tous les jours ouvrés à 18h00 UTC** (et manuellement via *Run workflow*).
Il lance les scrapers des sources encore ouvertes aux programmes (marché secondaire, obligations BRVM, BCEAO) et les traitements (`scripts/run_all.py`), puis committe les fichiers de `data/` qui ont changé ; l’échec d’une source est signalé en fin de workflow. Les données d’umoatitres.org (courbes, adjudications, calendrier) n’y sont plus depuis le 25/11/2026 : elles arrivent par les relevés faits dans un navigateur ([docs/releve_navigateur.md](docs/releve_navigateur.md)).

Les scrapers UMOA-Titres lisent les flux JSON du site refondu en novembre 2026
(`scripts/umoa_api.py`) et **fusionnent** chaque collecte avec l'historique
consolidé : la source l'emporte sur une même clé (ISIN + date de l'opération pour
les émissions, date + pays + maturité pour les courbes) et rien de l'historique
n'est perdu.

**Blocage d'umoatitres.org (depuis novembre 2026).** Le site refuse les requêtes
automatiques, et depuis le 25/11/2026 son `robots.txt` interdit `/wp-json/`, où se trouvent
les flux d'émissions. Les courbes de taux sont relevées chaque semaine dans un navigateur
(favori `scripts/releve_navigateur.js`) ; adjudications et calendrier restent figés à leur
dernière collecte. Le relevé est importé par
`scripts/importer_releve.py` ou en déposant le fichier dans `data/releves/` (workflow
[`import-releve.yml`](.github/workflows/import-releve.yml)). Mode d'emploi :
[`docs/releve_navigateur.md`](docs/releve_navigateur.md).

## Respect des sites

Toutes les requêtes passent par `scripts/conformite.py`, repris de Scraper-BRVM :
le robots.txt de chaque domaine est lu avant la première requête et une adresse
interdite n'est jamais demandée ; deux requêtes vers un même domaine sont
espacées du Crawl-delay du site, avec au moins 0,5 s ; chaque exécution écrit
son bilan par domaine dans `data/sources_conformite.json`.

## Consommateurs

- `DylaneTrader/Reporting`, dossier `umoa-titres/` : application Streamlit
  (référentiel, courbes, marchés, benchmark, risque de taux, simulateur), qui lit
  `data/` dans un clone voisin de ce dépôt, et rapport Power BI, qui
  lit `data/_bi/` par l'API GitHub. Leur documentation y est.

## Exécution locale

```bash
pip install -r requirements.txt
python scripts/run_all.py          # tout actualiser
python scripts/scrape_courbes_taux.py   # ou une source en particulier
python -m pytest tests -q          # contrôles (sans réseau)
```

## Livrables analytiques

Deux fichiers Excel sont régénérés à chaque exécution du pipeline (donc à chaque
actualisation automatique) :

- **`data/synthese/resume_technique_marches.xlsx`** — résumé technique des deux
  marchés en 9 feuilles : indicateurs clés, séries annuelles du primaire et du
  secondaire, ventilations par pays et par émetteur sur 12 mois glissants,
  courbe d'adjudication par classe de maturité, dernières courbes de taux,
  cotations BRVM et contrôle de fraîcheur des sources.
- **`data/benchmark/benchmark_obligataire.xlsx`** — indice obligataire mensuel
  base 100 au 31/12/2019 (l'indice vaut donc 100 à l'ouverture de 2020),
  composé d'un sous-indice non coté (70 %, titres publics UMOA,
  29 classes de maturité, rééquilibrage mensuel) et sous-indice coté (30 %,
  obligations BRVM, rendement total avec capital remboursé et coupon couru).

| Année | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 |
|---|---|---|---|---|---|---|
| Indice coté | +7,22 % | +8,00 % | +5,97 % | +4,28 % | +6,21 % | +6,81 % |
| Indice non coté | +6,20 % | +5,58 % | +4,70 % | +6,01 % | +7,80 % | +7,85 % |
| **Obligataire 30/70** | **+6,51 %** | **+6,75 %** | **+5,08 %** | **+5,49 %** | **+7,32 %** | **+7,54 %** |

> **Couverture** : 71 des 80 mois publiés disposent des deux sous-indices. Neuf
> mois sont sans bulletin de cours BRVM (quelques mois de 2021, et janvier à
> juin 2026) ; le composite s'y replie sur le seul indice non coté plutôt que
> d'interrompre la série, et la colonne « Couverture » les signale. La feuille
> « Méthodologie » détaille les choix de construction.

Le sous-indice coté s'appuie sur deux sources : l'archive manuelle des bulletins
BRVM 2018-2025 (`docs/archives_manuelles/`, nettoyée par
[`scripts/nettoyer_historique_brvm.py`](scripts/nettoyer_historique_brvm.py) vers
`data/brvm/obligations/historique/`) puis les archives quotidiennes constituées
par ce dépôt. [`tests/controles_benchmark.py`](tests/controles_benchmark.py) contrôle
les calculs (32 vérifications, dont des rendements calculés à la main).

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
- Marché secondaire : `data/_bi/marche_secondaire.csv` garde toutes les lignes et
  marque doublons, rendements non positifs et score de fiabilité (A, B, C) ; les
  filtres se règlent dans l'application et dans Power BI (DOCUMENTATION.md, 5.3).
- Benchmark : le non coté est construit sur les adjudications retenues ; la part
  du coté se choisit à l'usage (`traitements.benchmark.composite`), le classeur
  publiant le composite 30/70.
- Adjudications retenues : `data/_bi/emissions_primaire_retenues.csv` ne garde
  que les adjudications classiques passées (rendement moyen pondéré et montant
  retenu renseignés et positifs, colonne « Précisions » vide), agrégats par
  opération recalculés ; le fichier complet reste la référence des autres
  traitements. Détail dans [DOCUMENTATION.md](DOCUMENTATION.md), section 5.2.
