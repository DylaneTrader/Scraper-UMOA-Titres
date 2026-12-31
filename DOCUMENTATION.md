# Documentation complète : Scraper UMOA-Titres / BRVM

Ce document explique **de bout en bout** comment le dépôt a été conçu : de la
collecte des données jusqu'au rapport Power BI, en passant par l'automatisation
GitHub Actions. Il est écrit pour que vous puissiez **tout comprendre, modifier
et reproduire sans aide extérieure**.

Il se termine par le guide de **publication et de partage en toute sécurité**.

---

## 1. Vue d'ensemble

### 1.1 Objectif

Collecter automatiquement les données publiques du marché des titres publics de
l'UEMOA (UMOA-Titres) et des obligations de la BRVM, les structurer, et les
restituer dans un rapport Power BI destiné aux **gestionnaires de portefeuilles**.

### 1.2 Le flux de données (schéma mental)

```
   Sites web sources                Scrapers Python              Fichiers versionnés
 ┌────────────────────┐          ┌────────────────────┐        ┌────────────────────┐
 │ umoatitres.org     │  ──────► │ scrape_*.py        │ ─────► │ data/…  (xlsx/csv/  │
 │ brvm.org           │          │ (requests + pandas)│        │         png/ics)    │
 └────────────────────┘          └─────────┬──────────┘        └─────────┬──────────┘
                                           │                             │
                                           ▼                             ▼
                                 ┌────────────────────┐        ┌────────────────────┐
                                 │ preparer_donnees_  │ ─────► │ data/_bi/*.csv      │
                                 │ bi.py (nettoyage)  │        │ (prêts pour la BI)  │
                                 └────────────────────┘        └─────────┬──────────┘
                                                                         │  git push
   GitHub Actions (cron)  ──────────────────────────────────────────────┤
   actualise + committe                                                  ▼
                                                              ┌────────────────────┐
                                                              │ Dépôt GitHub privé │
                                                              └─────────┬──────────┘
                                                                        │  API Git (token)
                                                                        ▼
                                                              ┌────────────────────┐
                                                              │ Rapport Power BI   │
                                                              │ (PBIP : modèle +   │
                                                              │  5 pages + thème)  │
                                                              └────────────────────┘
```

**Idée directrice** : les scrapers produisent des fichiers « riches » (xlsx,
images, ics) pour l'archivage **et** des CSV « épurés » (`data/_bi/`) optimisés
pour Power BI. GitHub Actions relance tout chaque jour ouvré et pousse les
données mises à jour. Power BI lit ces CSV directement depuis GitHub.

### 1.3 Prérequis pour reproduire

- **Python 3.11+** avec : `requests`, `beautifulsoup4`, `pandas`, `openpyxl`, `matplotlib`
  (fichier [`requirements.txt`](requirements.txt) → `pip install -r requirements.txt`).
- **Power BI Desktop** (version récente supportant le format **PBIP/PBIR**, à
  activer dans *Options → Préversions*).
- Un **compte GitHub** avec un dépôt (ici privé) et les **GitHub Actions** activées.
- Git installé localement.

---

## 2. Structure du dépôt

```
Scraper UMOA Titres/
├── .github/workflows/
│   └── actualisation-donnees.yml     # Automatisation (cron jours ouvrés 18h UTC)
├── scripts/
│   ├── utils.py                      # Fonctions partagées (HTTP, helpers)
│   ├── scrape_marche_secondaire.py   # 1) Transactions marché secondaire
│   ├── scrape_calendrier_emissions.py# 2) Calendrier des émissions
│   ├── scrape_courbes_taux.py        # 3) Courbes de taux (+ graphiques)
│   ├── scrape_brvm_obligations.py    # 4) Cotations obligataires BRVM
│   ├── scrape_emissions_primaire.py  # 5) Résultats des adjudications (marché primaire)
│   ├── nettoyer_historique_brvm.py   # 6) Archive BRVM 2018-2025 (import manuel)
│   ├── preparer_donnees_bi.py        # 7) CSV « prêts pour la BI » → data/_bi/
│   ├── resume_technique_marches.py   # 8) Synthèse xlsx des deux marchés
│   ├── construire_benchmark.py       # 9) Indice obligataire base 100 (31/12/2019)
│   ├── conformite.py                 # Respect du robots.txt, journal des collectes
│   └── run_all.py                    # Orchestrateur (lance 1→9)
├── traitements/                      # Lecture de data/_bi et calculs (courbes, référentiel, risque…)
├── tests/                            # pytest : contrôles du benchmark, du moteur obligataire, robots.txt
├── data/
│   ├── _bi/                          # CSV épurés lus par Power BI
│   │   ├── marche_secondaire.csv
│   │   ├── calendrier_emissions.csv
│   │   ├── courbes_taux.csv
│   │   └── brvm_obligations.csv
│   ├── umoa_titres/
│   │   ├── marche_secondaire/        # xlsx + csv
│   │   ├── calendrier_emissions/     # xlsx + csv + ics
│   │   └── courbes_taux/
│   │       ├── historique/           # historique consolidé (csv + xlsx)
│   │       ├── fichiers_bruts/       # dernier fichier hebdo publié
│   │       └── graphiques/           # png : courbes, comparaison, évolution
│   └── brvm/obligations/             # latest + archives datées
├── docs/                             # documents officiels, listes d'acteurs (PDF/xlsx)
├── .claude/                          # Skills et agent Claude Code
├── requirements.txt
├── README.md
└── DOCUMENTATION.md                  # (ce fichier)
```

Principe de rangement : **aucun fichier « en l'air »**. Tout est classé par
source et par nature (données vives sous `data/`, références sous `docs/`, code
sous `scripts/`).

---

## 3. Étape 1 — Analyser les sources (le travail de reverse-engineering)

Avant de coder, il a fallu comprendre **comment chaque site sert ses données**.
Les 4 sources n'exposent pas de fichiers évidents ; voici ce qui a été trouvé en
inspectant le HTML et le trafic réseau :

| Source | Ce qu'on voit | Ce qu'on utilise réellement |
|---|---|---|
| Marché secondaire | Un aperçu Google Sheets intégré | **Export xlsx direct** du Google Sheet public (`/export?format=xlsx`) |
| Calendrier des émissions | Agenda des émissions annoncées et planifiées | **API JSON** `umoatitres.org/wp-json/uemoa/v1/emissions?status=avenir|planifiee&post_id=374` |
| Émissions du marché primaire | Tableau des émissions réalisées | **Même API**, `status=passe` (21 647 lignes depuis 2014 au 24/11/2026) |
| Courbes de taux | Courbes par pays | **Fichier JSON** `umoatitres.org/wp-content/uploads/umoa-titres/courbes-taux.json` (secours : `/wp-json/courbe-de-taux/v1/data`) |
| Obligations BRVM | Un tableau HTML | Le **tableau HTML** parsé directement (pas de pagination réelle) |

> **Refonte d'umoatitres.org (novembre 2026).** `www.umoatitres.org` redirige vers
> `umoatitres.org` et les adresses n'ont plus de préfixe `/fr/`. Les anciennes
> pages (`/fr/notices-data-results/`, `/fr/ressources-2/courbe-des-taux/`, flux
> « Calendarize It ») renvoient 404. Le robots.txt d'`umoatitres.org` est vide
> (rien n'est interdit) ; le site est servi derrière Cloudflare et Kinsta. Les
> trois scrapers lisent désormais les flux JSON ci-dessus, via
> [`scripts/umoa_api.py`](scripts/umoa_api.py), toujours à travers `conformite.py`
> (robots.txt lu, aucun contournement d'un refus).

> Méthode reproductible : ouvrir la page, `F12` → onglet **Réseau**, filtrer sur
> `XHR`/`Fetch` et recharger. Les données arrivent souvent via un appel JSON ou
> un fichier distinct de la page elle-même. Pour les fichiers versionnés du site
> (courbes), on lit la liste des liens dans le HTML.

Ces points d'entrée sont documentés dans les en-têtes de chaque script.

---

## 4. Étape 2 — Les scrapers

Tous les scrapers partagent [`scripts/utils.py`](scripts/utils.py) :

- `session_http()` : une session `requests` avec **ré-essais automatiques**
  (back-off sur les erreurs 429/5xx) et un `User-Agent` de navigateur.
- `sans_accents()`, `detecter_pays()` : normalisation de texte (retrouver un pays
  UEMOA dans un titre libre).
- `maturite_en_annees()` : convertit « 3 mois », « 1 an », « 10 ans » en nombre.
- `log()` / `sortie_erreur()` : affichage tolérant aux consoles Windows et sortie
  en erreur propre (code de retour non nul → détecté par GitHub Actions).

Chaque script est **autonome** (`python scripts/scrape_xxx.py`) et écrit ses
sorties sous `data/`.

### 4.1 Marché secondaire — [`scrape_marche_secondaire.py`](scripts/scrape_marche_secondaire.py)

- Télécharge le Google Sheet public en xlsx, feuille `Donnees`.
- **Détecte automatiquement la ligne d'en-tête** (celle qui contient « Date de
  Transaction ») car les premières lignes du Sheet sont décoratives.
- Nettoie, trie par date, écrit `transactions_marche_secondaire.xlsx` + `.csv`.
- Volume : ~6 700 transactions depuis 2014.

### 4.2 Calendrier des émissions — [`scrape_calendrier_emissions.py`](scripts/scrape_calendrier_emissions.py)

- Interroge l'API des émissions pour `status=avenir` (avis publié) et
  `status=planifiee` (calendrier prévisionnel du Trésor).
- Regroupe les lignes (une par titre) en **un événement par opération** : pays +
  date de l'opération + fiche d'émission. L'instrument vient des champs `ins` et
  `tl` (émission simultanée si `ES`), le slug de la fiche servant de repli. Le
  titre est composé à partir de ces champs (ex. « Émission de Bons du Trésor :
  Sénégal, 16/11/2026 »), la source n'en publiant pas.
- Pour un même pays et un même jour, l'émission annoncée l'emporte sur la planifiée.
- **Fusion avec l'historique** : les événements passés (1 727 lignes de l'ancien
  flux, depuis 2017) sont conservés ; les événements futurs sont remplacés par
  l'état actuel de la source (une séance reportée ou annulée sort de l'agenda).
- Écrit `calendrier_emissions.xlsx` + `.csv` + `.ics` (généré localement par
  `traitements.calendrier.ics`, l'ancien flux iCal ayant disparu), ainsi que
  `emissions_a_venir.csv` et `emissions_planifiees.csv` (une ligne par titre, au
  format de `emissions_primaire.csv`).
- Colonnes inchangées. Pour les événements issus de l'API, `Identifiant` est le
  slug de la fiche (et non plus `48411-emission`) et `Derniere_modification` est
  vide : l'API ne publie pas d'horodatage, donc le « préavis » n'est mesurable que
  sur l'historique.

### 4.3 Courbes de taux — [`scrape_courbes_taux.py`](scripts/scrape_courbes_taux.py)

- Lit le fichier JSON des courbes (point d'API de secours en cas d'échec) : 406
  publications du 31/12/2018 au 20/11/2026 au 24/11/2026. Chaque publication porte,
  pour les 8 pays, des points `{maturite, zero_coupon, taux_apres_lissage}` en
  **pourcentage, sous forme de chaînes** : ils sont convertis en nombres et
  **divisés par 100** (l'historique est stocké en décimal).
- `Maturite` garde le libellé (« 3 mois », « 1 an », « 10 ans ») ;
  `Maturite_annees` en est la conversion numérique (3 mois -> 0,25).
- Le fichier contient tout l'historique : il est relu en entier, puis **fusionné**
  avec `courbes_taux_historique.csv` (clé date + pays + maturité, la source
  l'emportant ; les points absents de la source sont conservés).
- Produit :
  - l'**historique consolidé** (csv + xlsx avec une feuille pivot « dernière courbe ») ;
  - le **dernier fichier brut** (`fichiers_bruts/courbes-taux.json`, qui remplace
    les xlsx hebdomadaires) ;
  - **17 graphiques** (matplotlib) : une courbe par pays, une comparaison
    inter-pays, une évolution 1/5/10 ans par pays.
    Fonction `generer_graphiques` ; fichiers
    `graphiques/dernieres_courbes/courbe_taux_<pays>.png`,
    `graphiques/comparaison/comparaison_courbes_pays.png` et
    `graphiques/evolution/evolution_taux_<pays>.png`, régénérés à chaque exécution.
- Volume : ~35 000 points sur 400+ dates depuis fin 2018.

### 4.4 Obligations BRVM — [`scrape_brvm_obligations.py`](scripts/scrape_brvm_obligations.py)

- Parse le plus grand tableau HTML de la page (BeautifulSoup).
- Extrait la **date de cotation** depuis le texte de la page.
- Écrit un fichier `latest` (écrasé à chaque exécution) **et** une **archive
  datée** par jour de cotation, plus l'encart « Activités du marché ».

### 4.5 Émissions du marché primaire — [`scrape_emissions_primaire.py`](scripts/scrape_emissions_primaire.py)

- Source : `https://umoatitres.org/wp-json/uemoa/v1/emissions?status=passe&post_id=374`,
  réponse `{rows, pays_list, flags}`. L'API peut répondre **503** pendant la
  préparation des données : `umoa_api.telecharger_json` réessaie (relances de la
  session, puis deux pauses de 20 et 60 s). Un refus (robots.txt, 401, 403) n'est
  jamais réessayé.
- Les champs courts de l'API sont convertis vers les **colonnes historiques**, pour
  que la préparation BI, `traitements/` et Power BI restent inchangés :

| Champ API | Libellé officiel | Colonne du CSV | Conversion |
|---|---|---|---|
| `pays` | Émetteur | `Pays`, `Émetteur` | slug -> nom normalisé ; `Émetteur` = libellé de `pays_list` |
| `tl` | Titre | `Type d'émission`, `Titre n°` | « ES (Titre 2) » -> ES, 2 ; vide -> Simple |
| `ins` | Instrument | `Instrument` | BAT / OAT |
| `pre` | Précisions | `Précisions` | null -> vide |
| `ref` | Date de l'opération | `Date de l'opération` | AAAAMMJJ -> AAAA-MM-JJ |
| `dat` | Date de valeur | `Date de valeur` | idem |
| `ech` | Échéance | `Échéance` | idem |
| `mat` | Maturité | `Maturité (mois)` | nombre (mois) |
| `dif` | Différé | `Différé (années)` | nombre |
| `mt`, `ms`, `mr` | Montant, soumis, retenu | `Montant …`, `Montant soumis …`, `Montant retenu … (millions FCFA)` | nombre |
| `isin` | ISIN | `ISIN` | |
| `tx` | Taux d'intérêt | `Taux d'intérêt (%)` + `Taux d'intérêt multiple` | « multiple » -> vide et indicateur à vrai |
| `pm`, `ppm` | Prix marginal, moyen pondéré | `Prix marginal`, `Prix moyen pondéré` | nombre |
| `tm`, `tmp`, `rmp` | Taux marginal, moyen pondéré, rendement moyen pondéré | `… (%)` | nombre, **en %** comme avant |
| `am` | Type d'amortissement | `Type d'amortissement` | |
| `pd` | Pondération | `Pondération (%)` | nombre |
| `eta` | État | `État` | « à venir » -> « annoncée » (libellé historique) |
| `url` | (fiche) | `Lien` | URL de la fiche ; son slug rapproche ancien et nouveau site |
| (calculé) | | `Opération` | « ES - Sénégal 20/11/2026 » ou « Sénégal 20/11/2026 » |

- **Fusion avec l'historique** : un couple **ISIN + date de l'opération** présent
  dans la source remplace en bloc toutes les lignes historiques de ce couple ; les
  couples absents de la source sont conservés. Le remplacement se fait par groupe
  et non ligne à ligne, car le couple n'est pas unique : un même ISIN est parfois
  adjugé deux fois le même jour (émission et échange, ou rachat et émission sur
  deux fiches), 94 lignes de l'historique au 24/11/2026. Sans ISIN (émissions
  annulées, reportées), le groupe est pays + date de l'opération. Un groupe qui
  compte moins de lignes dans la source que dans l'historique est signalé par un
  avertissement ; un groupe perdu fait échouer le script.
- Pièges de lecture inchangés : un rachat ou un échange est saisi en **montant
  négatif** ; surtout, le **montant annoncé est celui de l'opération entière**,
  répété à l'identique sur chaque titre d'une émission simultanée (voir § 5).
- **Colonne ajoutée** : `Taux d'intérêt multiple` (vrai quand l'API publie
  « multiple » au lieu d'un taux). Elle se retrouve dans `data/_bi/emissions_primaire.csv`
  et `emissions_primaire_retenues.csv`. Aucune colonne ne disparaît.

---

## 5. Étape 3 — Préparer les données pour Power BI

[`scripts/preparer_donnees_bi.py`](scripts/preparer_donnees_bi.py) transforme les
CSV bruts en CSV **« prêts pour la BI »** dans `data/_bi/`.

Pourquoi une couche dédiée ? Les données sources sont « sales » pour un outil BI :
séparateurs de milliers par espaces (« 241 767 670 014 »), décimales tantôt
« . » tantôt « , » (« 122,59 »), en-têtes avec retours à la ligne, dates mixtes.
En nettoyant **en Python** plutôt que dans Power Query, le modèle Power BI reste
**trivial et robuste** (il n'a plus qu'à typer des colonnes déjà propres).

Ce que fait le script :

- `nombre()` : convertit toute écriture française/anglaise en nombre.
- Renomme les colonnes en libellés propres et cohérents.
- Force les **dates au format ISO** `YYYY-MM-DD`.
- Ajoute des colonnes utiles : `Année`, `Volume global (Mds FCFA)`, un drapeau
  `Dernière courbe` (pour n'afficher que la dernière courbe publiée), un
  `Taux facial` et une `Catégorie` (État / Privé) extraits du nom des obligations.
- Écrit en **UTF-8 sans BOM** (important pour la lecture via l'API GitHub).

Résultat : 6 fichiers dans `data/_bi/` (marché secondaire, calendrier, courbes,
pente des courbes, BRVM, émissions primaire), régénérés à chaque exécution du
pipeline.

### 5.1 Le piège du montant annoncé (émissions primaire)

Dans une **émission simultanée** (ES), un même appel d'offres porte plusieurs
titres. La source répète le *montant annoncé de l'opération* sur chaque ligne,
alors que les montants *soumis* et *retenus* sont propres à chaque titre :

| Titre | Montant annoncé | Montant soumis | Montant retenu |
|---|---|---|---|
| 1 (BAT) | 55 000 | 15 500,00 | 4 500,00 |
| 2 (OAT) | 55 000 | 53 720,73 | 44 598,63 |
| 3 (OAT) | 55 000 | 6 257,29 | 4 257,29 |

Sommer le montant annoncé ligne à ligne le **triplerait** ici, et un taux de
couverture calculé par ligne n'a aucun sens. `preparer_emissions_primaire()`
règle le problème en agrégeant par opération (clé `Opération` + date) :

- `Montant annoncé / soumis / retenu opération (Mds FCFA)` — valeurs de
  l'opération entière, recopiées sur chaque titre ;
- `Taux de couverture` = soumis de l'opération ÷ montant annoncé ;
- `Taux de service` = retenu ÷ soumis, celui-ci **par titre** (les deux montants
  sont propres au titre) ;
- `Premier titre de l'opération` (booléen) et `Nombre de titres` — filtrer sur le
  premier titre permet de sommer les montants d'opération sans double compte ;
- `Opération de rachat` (booléen) — les rachats et échanges sont saisis en
  montant négatif et faussent les moyennes s'ils ne sont pas exclus ;
- `Taux de sortie (%)` — les BAT sortent en rendement, les OAT en taux moyen
  pondéré : une colonne unique évite un DAX conditionnel côté rapport.

---

### 5.2 Adjudications retenues (`emissions_primaire_retenues.csv`)

`filtrer_emissions_retenues` (dans `preparer_donnees_bi.py`) tire du fichier complet un
second fichier, `data/_bi/emissions_primaire_retenues.csv`, réservé à l'analyse des
adjudications classiques. Quatre filtres, dans cet ordre (entre parenthèses, le
champ de l'API d'origine) :

1. retirer les lignes dont le « Rendement moyen pondéré (%) » (`rmp`) est vide ou
   négatif (cela retire aussi les émissions à venir et planifiées) ;
2. retirer les lignes dont le « Montant retenu (millions FCFA) » (`mr`) est vide ou
   négatif (rachats, échanges, titres non servis) ;
3. retirer les lignes dont la colonne « Précisions » (`pre`) est renseignée (échanges,
   obligations de relance, adjudications ciblées, bons COVID et BSR, rachats) ;
4. retirer les lignes dont l'« État » (`eta`) n'est pas « réalisée » : garde-fou, sans
   effet sur l'historique au 24/11/2026 (0 ligne), une émission annulée ou reportée
   n'ayant pas de rendement.

Au 29/10/2026 : 4 196 lignes, puis 310, 593 et 548 retirées, soit 2 745 gardées. Les
agrégats par opération (premier titre, montants soumis et retenus, nombre de titres)
sont recalculés sur les lignes gardées ; le montant annoncé reste celui publié. Le
fichier complet `emissions_primaire.csv` ne change pas : référentiel, courbes,
benchmark, synthèse et calendrier continuent de le lire. Lecteur :
`traitements.chargement.emissions_primaire_retenues()`.

### 5.3 Traitement du marché secondaire

`marche_secondaire.csv` garde toutes les lignes et porte cinq colonnes de traitement :
`Doublon` (transaction publiée deux fois à l'identique, 10 lignes), `Rendement nul ou négatif`
(22 lignes), `Score qualité` (A cohérent, B à surveiller, C atypique, Non évaluable : réglages
par défaut de `traitements/qualite_prix.py`), `Écart courbe (pb)` et `Écart adjudication (pb)`.
Les filtres se règlent à l'usage : `traitements.secondaire.FiltreSecondaire` (nombre minimal de
transactions, doublons, rendements non positifs, prix atypiques, volume minimal) dans
l'application, et les segments de la page Marché secondaire dans Power BI. Défauts : doublons et
rendements non positifs écartés. Ordres de grandeur : 53 % des lignes n'ont qu'une transaction ;
exiger au moins 3 transactions retire 82 % des lignes et 60 % du volume.

## 5 bis. Livrables analytiques (synthèse et benchmark)

Deux scripts d'agrégation tournent après `preparer_donnees_bi.py` et produisent
des classeurs Excel autonomes, régénérés à chaque exécution du pipeline.

### 5 bis.1 Résumé technique des marchés — [`resume_technique_marches.py`](scripts/resume_technique_marches.py)

Sortie : `data/synthese/resume_technique_marches.xlsx` (9 feuilles).

| Feuille | Contenu |
|---|---|
| Synthèse | Indicateurs clés des deux marchés sur 12 mois glissants |
| Primaire — annuel | Opérations, montants, couverture, taux de sortie, maturité moyenne |
| Primaire — pays | Ventilation par émetteur souverain sur 12 mois |
| Primaire — courbe adjudication | Taux moyen pondéré par classe de maturité (entrée du benchmark) |
| Secondaire — annuel | Volumes, transactions, rendement et duration moyens |
| Secondaire — émetteur | Ventilation par émetteur sur 12 mois |
| Courbes de taux | Dernière courbe publiée par pays + pente 2-10 ans |
| Coté BRVM | Statistiques de la dernière cotation par catégorie d'émetteur |
| Qualité des données | Profondeur d'historique et fraîcheur de chaque source |

Toutes les moyennes de taux, maturités et durations sont **pondérées par les
montants** (retenus au primaire, échangés au secondaire) : une moyenne simple
donnerait le même poids à une adjudication de 5 Mds et à une de 200 Mds.

### 5 bis.2 Benchmark obligataire — [`construire_benchmark.py`](scripts/construire_benchmark.py)

Sortie : `data/benchmark/benchmark_obligataire.xlsx` (+ CSV), série **mensuelle**
base 100 au 31/12/2019 — l'indice vaut donc 100 à l'ouverture de 2020, et les
performances annuelles s'ancrent au 31 décembre N-1. Le
pas est mensuel parce que c'est celui des bulletins de cours BRVM disponibles et
celui du rééquilibrage de l'indice non coté ; le détail quotidien de l'indice non
coté reste publié dans une feuille à part.

Méthode :

- **Sous-indice non coté (70 %)** — univers des titres publics UMOA découpé en
  29 classes de maturité résiduelle. Chaque classe reçoit le rendement moyen
  pondéré des adjudications du marché primaire sur une **année glissante**,
  figé au 1er jour ouvré du mois. Indice équipondéré (1/29), rendement
  d'intérêt uniquement.
- **Sous-indice coté (30 %)** — obligations cotées à la BRVM, indice
  équipondéré, rendement total :

  ```
  r = [ΔCours + capital remboursé + intérêt] / (cours + coupon couru) de la veille
  ```

  L'intérêt est l'incrément de coupon couru ; la période où le coupon est
  détaché, cet incrément devient négatif et cède la place à l'accrual analytique
  (nominal × taux × jours / 365), qui est la vraie rémunération de la période —
  le détachement lui-même est neutre en rendement total.
- **Composite** — 30 % coté / 70 % non coté.

#### Les deux sources du sous-indice coté

**La BRVM ne publie pas d'historique de cours obligataires** : le site n'expose
que le tableau du jour (ni filtre de date, ni export, ni vue AJAX sur
`/fr/cours-obligations/0`). Le sous-indice coté s'appuie donc sur deux sources
chaînées :

| Période | Source | Pas |
|---|---|---|
| 2018-01 → 2025-12 | Import manuel des bulletins BRVM (`docs/archives_manuelles/cours_obligations_BRVM_2018_2025.xlsx`), nettoyé par [`nettoyer_historique_brvm.py`](scripts/nettoyer_historique_brvm.py) | Mensuel (fin de mois) |
| 2026-07 → | Archives quotidiennes constituées par ce dépôt | Quotidien |

Il en résulte **9 mois sans bulletin** sur la période publiée : quelques mois de
2021 absents de l'import manuel, et janvier à juin 2026 (l'import s'arrête fin
2025, le dépôt n'archivait pas encore). Sur ces mois, le composite se replie sur
le seul indice non coté plutôt que d'interrompre la série ; la colonne
« Couverture » les signale. Les 71 autres mois disposent des deux sous-indices.

#### Nettoyage de l'archive manuelle

Le fichier importé est exploitable mais brut, et
[`nettoyer_historique_brvm.py`](scripts/nettoyer_historique_brvm.py) traite cinq
difficultés :

1. **Chaque date y figure deux fois.** Un premier bloc porte les neuf colonnes
   du bulletin ; un second ne remplit que le symbole, le titre et un nombre logé
   dans la dernière colonne — le même cours de référence, réécrit sans le reste.
   Le second bloc est écarté (redondant à 95 % au centime près). Les lignes
   alignées se reconnaissent à leur code d'amortissement (`ACD`, `AC`, `IF`) en
   dernière colonne, là où le bloc redondant y loge un nombre.
2. Les dates de coupon sont au format français abrégé (`27-nov.-18`), illisible
   pour `pandas` hors locale FR.
3. `NC` (non coté) sert de valeur manquante : **87 % des lignes** n'ont fait
   l'objet d'aucune transaction dans la séance. C'est le `cours_reference`, qui
   reporte le dernier cours traité, qui alimente l'indice.
4. Le taux facial et les années d'émission / échéance ne figurent que dans le
   libellé du titre (« TPCI 6.55% 2014-2022 »). Seul un titre à taux variable
   (« TAUX DE BASE + SPREAD ») reste sans taux.
5. **Le coupon couru est absent du bulletin.** Il est reconstitué —
   nominal × taux facial × jours écoulés depuis le dernier coupon / 365 — avec
   une périodicité déduite de la suite des dates de coupon de chaque titre
   (annuelle, semestrielle ou trimestrielle). La date de coupon publiée étant
   parfois périmée, elle est ramenée dans la période en cours.

#### Contrôles

[`tests/controles_benchmark.py`](tests/controles_benchmark.py) exécute 32 vérifications :
rendements calculés à la main (carry pur, amortissement au pair, détachement de
coupon, entrée de ligne en cours de route), parsing des dates françaises, bornes
du coupon couru, cohérence de chaînage de chaque indice, recomposition exacte du
30/70, absence de date future, et égalité entre la performance annuelle de
l'indice non coté et le taux moyen de ses classes.

[`tests/controles_simulateur.py`](tests/controles_simulateur.py) exécute 42
vérifications du moteur obligataire (`traitements/simulateur.py`) : prix au
pair quand coupon et rendement coïncident, aller-retour prix ↔ rendement,
échéanciers des trois régimes d'amortissement et de leur différé, coupon couru
Exact/365, prédiction de prix par la duration modifiée, additivité de la
décomposition d'un gain d'horizon, nullité du rendement total au choc
d'indifférence, et égalité des branches « conserver » et « vendre » au taux de
replacement d'indifférence.

#### Source du non coté et pondération libre

Le sous-indice non coté lit les adjudications retenues
(`data/_bi/emissions_primaire_retenues.csv`, section 5.2) : rendement moyen pondéré et montant
retenu renseignés et positifs, sans précision. Les deux sous-indices sont construits à chaque
actualisation ; le classeur publie le composite 30/70, et
`traitements.benchmark.composite(serie, poids_cote)` le recompose avec n'importe quelle part du
coté (0 : non coté seul, 1 : coté seul), en pondérant les rendements mensuels. Un mois sans
bulletin BRVM, un composite mixte se replie sur le non coté ; le coté seul reste à son niveau.

#### Autres choix de construction (feuille « Méthodologie »)

| Écart | Raison |
|---|---|
| Classes de maturité vides interpolées linéairement | Seules ~14 des 29 classes sont alimentées sur une année glissante (les émissions se concentrent sur les ténors standards : 3 mois, 6 mois, 1 an, 3 ans, 5 ans, 7 ans). Aucune règle ne fixe ce cas a priori. |
| Composite pondérant les **rendements** et non les niveaux | Traduction exacte d'un rééquilibrage périodique ; reste défini quand les deux sous-indices n'ont pas la même date de base. |
| Coupon couru accru en **jours calendaires** (base 365) | Le rendement d'intérêt se définit comme un incrément de coupon couru. Sur une année complète, la performance de l'indice égale ainsi le taux moyen des classes. |
| **Capital remboursé** intégré au rendement du coté | Sans lui, la baisse de nominal d'un titre amortissable (ACD, AC) serait comptée comme une perte de cours alors qu'il s'agit d'un remboursement au pair. |
| Maturité des adjudications **recalculée** (échéance − date de valeur) | La colonne « Maturité (mois) » de la source contient des saisies erronées (364 « mois » pour 364 jours, valeurs négatives). |
| Lignes BRVM échues exclues | La BRVM laisse au tableau des obligations remboursées, cours et coupon couru figés. Elles sortent de l'indice au rééquilibrage. |
| Variations de plus de 10 % sur une période écartées | Pour des titres cotant au pair, une telle variation traduit un événement de capital non capté (amortissement absent des archives quotidiennes, qui ne publient pas le nominal) plutôt qu'un mouvement de marché. L'indice étant équipondéré, l'exclusion est sans biais. |

> **Correction amont au passage** : le fichier source du marché secondaire encode
> certaines échéances sur deux chiffres d'année, qui ressortaient un siècle trop
> tôt (1930 pour 2030). Ces 74 lignes donnaient des maturités résiduelles de
> −90 ans et faussaient duration, convexité et moyennes pondérées. Elles sont
> désormais corrigées dans `preparer_donnees_bi.py`.

Des indices de référence **par fonds** ne sont pas
calculés ici : ils combinent l'indice obligataire avec l'indice action BRVM
Composite, que ce dépôt ne collecte pas encore.

---

## 6. Étape 4 — Orchestrer

[`scripts/run_all.py`](scripts/run_all.py) lance les 9 scripts dans l'ordre — les
5 scrapers, le nettoyage de l'archive BRVM, puis la préparation BI, le résumé
technique et le benchmark, qui consomment `data/_bi/` et doivent donc passer
après elle. Depuis le
25/11/2026, les trois sources d'umoatitres.org (calendrier, émissions, courbes) sont hors
de cette liste, leurs adresses étant interdites aux programmes par le robots.txt du site :
`python scripts/run_all.py --avec-umoatitres` les relance si le site les autorise de
nouveau ; leurs données viennent sinon des relevés navigateur. Un
échec sur une source **n'empêche pas** les autres de tourner ; le code de sortie
global est non nul si au moins une source a échoué (pour que GitHub Actions le
signale).

```bash
pip install -r requirements.txt
python scripts/run_all.py                 # tout actualiser
python scripts/scrape_courbes_taux.py     # ou une seule source
```

---

## 7. Étape 5 — Automatiser avec GitHub Actions

Fichier : [`.github/workflows/actualisation-donnees.yml`](.github/workflows/actualisation-donnees.yml)

Ce qu'il fait, étape par étape :

1. **Déclenchement** : `cron: "0 18 * * 1-5"` → tous les **jours ouvrés à 18h UTC**
   (après la clôture BRVM, couvre la publication hebdomadaire des courbes du
   vendredi). Aussi lançable à la main (`workflow_dispatch`).
2. **Permissions** : `contents: write` → le workflow a le droit de committer.
3. Installe Python, les dépendances, puis exécute `python scripts/run_all.py`
   (`continue-on-error` pour toujours committer ce qui a réussi).
4. **Commit + push** des fichiers de `data/` qui ont changé, avec un message daté.
5. Signale un échec si un scraper est tombé.

> Points clés à retenir pour reproduire : le bloc `permissions: contents: write`
> est **indispensable** pour que le bot puisse pousser, et `concurrency` évite
> deux exécutions simultanées.

Un second workflow, [`.github/workflows/tests.yml`](.github/workflows/tests.yml),
lance la suite `pytest` du dossier [`tests/`](tests/) (contrôles du benchmark, du
simulateur, de l'aide au prix, de l'API UMOA-Titres, du calendrier, de la
conformité robots.txt...) sur chaque pull request et sur chaque push de code sur
`main`. Les commits de données (`data/**`) et de documentation (`**.md`) ne le
déclenchent pas.

---

## 10. Textes officiels et code

Les PDF de [`docs/documents_officiels/`](docs/documents_officiels/) sont rattachés au
code dans [`docs/textes_et_code.md`](docs/textes_et_code.md) : pour chaque texte,
les articles appliqués, la fonction qui les applique et les écarts éventuels. En
résumé :

| Texte | Code qui l'applique |
|---|---|
| Règlement n° 06/2013/CM/UEMOA (art. 5, 6, 13, 15, 18, 20, 24, 26 ; coupons annuels) | `aide_prix.prix_bat`, `simulateur`, `finance`, `umoa_api.lignes_emissions` et `cle_emission`, `preparer_donnees_bi` (taux de couverture, rachats), `primaire.tension`, `calendrier`, `scrape_calendrier_emissions`, `referentiel.apparier_brvm` |
| Recueil des textes, chapitre IV (`Dispositions-relatives-au-MTP.pdf`) | Par le Règlement 06/2013 et l'Instruction 011-09-2015 qu'il reproduit |
| Instruction n° 011-09-2015 sur les ventes aux enchères (art. 4, 11, 13, annexe 2) | Taux de couverture et taux de service de `preparer_donnees_bi`, statistiques lues par `umoa_api`, `calendrier`, `aide_prix.prix_bat` |
| Convention n° 001 MTP/09/2021 du marché secondaire (§ 6 à 10, 2.6) | `aide_prix.prix_bat` (bons, Exact/360) ; `simulateur` et `finance` (OAT en Exact/Exact) |
| Manuel des avantages concédés aux SVT (2015) et Charte des SVT (art. 8) | Exclusion des adjudications ciblées dans `filtrer_emissions_retenues` |
| Guide du journaliste économique sur le MTP (2020) | Régimes d'amortissement du `simulateur`, duration de `finance`, `referentiel.apparier_brvm` |
| Instruction n° 02-09-2013 (SVT), Instruction n° 012-09-2015 (teneurs de comptes), Convention-cadre d'adhésion (2022), Convention n° 002 MTP/03/2023 de cotation des titres publics (2023) | Aucun : le dépôt ne traite ni les données des SVT, ni les comptes titres, ni l'adhésion, ni les cotations indicatives des titres benchmark |

Les OAT sont calculées en Exact/Exact, comme le prévoit la Convention du marché
secondaire (§ 10). Écarts restants : le dernier coupon n'est pas actualisé en
intérêt simple sur 360 jours, et les BAT de `finance.py` et du simulateur restent
des zéro-coupons actuariels en Exact/365.

## 10 bis. Analyses obligataires (duration, convexité, YTM, spreads)

Ces analyses « métier » sont calculées **en Python** (module
[`scripts/finance.py`](scripts/finance.py)), pas en DAX, pour respecter
rigoureusement les conventions de marché. Les résultats sont ajoutés au jeu de
données par `preparer_donnees_bi.py`, puis visualisés dans le rapport.

### Conventions retenues (vérifiables dans `finance.py`)

- **Rendement (YTM)** = taux actuariel annuel traité (`Rendement moyen`), en base
  annuelle composée : `Prix = Σ flux / (1 + y)^t`.
- **Coupons annuels** (m = 1) pour les OAT — convention UMOA du taux de rendement
  actuariel. **BAT** = zéro-coupon (flux unique à l'échéance).
- **Base temps** : Exact/Exact pour les OAT (Convention du marché secondaire, § 10) :
  `annees_exact_exact` donne les périodes entières restantes plus la fraction
  Jjc / Jpc de la période en cours (366 jours si elle contient un 29 février).
  Exact/365 pour les BAT (`t = jours / 365`). La colonne « Maturité résiduelle
  (années) » reste en jours / 365.
- **In Fine (IF)** : remboursement du principal in fine (bullet) → calcul **exact**.
- **Amortissables (ACD, AnC, AC)** : approximation par amortissement constant,
  **étiquetée** « Approx. (amortissable) » dans la colonne `Méthode` (~9 % des lignes).

### Formules (standard marché)

| Indicateur | Formule |
|---|---|
| Duration de Macaulay `D` | `(1/P) · Σ t·CFt·(1+y)^(-t)` |
| Duration modifiée `D*` | `D / (1 + y)` |
| Convexité `C` | `(1/P) · Σ t·(t+1)·CFt·(1+y)^(-t-2)` |
| DV01 (PVBP) | `D* · P · 1e-4` (par unité de nominal) |
| Sensibilité +100 pb | `≈ -D* · 0,01` (variation relative de prix) |

Contrôles de cohérence passés à 100 % : duration < maturité pour les coupons,
duration = maturité pour les zéro-coupons, convexité > 0.

### Agrégats de portefeuille

Les mesures d'agrégation (table `Mesures`) sont **pondérées par le volume nominal
échangé** — la bonne convention pour une sensibilité de portefeuille :
`YTM moyen pondéré`, `Duration modifiée moyenne`, `Duration Macaulay moyenne`,
`Convexité moyenne`, `Maturité résiduelle moyenne`.

### Spreads de courbe

Dans `Courbes de taux` : `Spread vs moyenne (pb)` (écart de chaque pays à la
moyenne UEMOA, à maturité et date données) et `Spread vs Côte d'Ivoire (pb)`
(vs l'émetteur de référence le plus liquide). La table `Courbes pente` fournit la
**pente 2-10 ans** et **2-5 ans** (en points de base) par date et par pays.

### Pages du rapport ajoutées

- **6. Structure par terme & spreads** — taux de rendement moyen par maturité
  (avec **slicer de période début/fin**), spread moyen vs UEMOA par pays, pente
  2-10 ans dans le temps, table des spreads.
- **7. Duration, convexité & YTM** — KPI pondérés, nuage duration × YTM (taille =
  volume), duration par émetteur, table par ligne obligataire ; slicers période /
  émetteur / instrument / méthode.

## 11. Problèmes rencontrés et solutions (mémo)

Ces obstacles reviendront si vous refaites un projet similaire :

| Symptôme | Cause | Solution appliquée |
|---|---|---|
| `git push` ouvre une fenêtre d'identifiants / échoue | Jeton entouré de chevrons `<…>` dans l'URL du remote | Retirer les chevrons de l'URL du remote |
| Ouverture rapport : « propriété requise reportVersionAtImport » | `customTheme` incomplet | Ajouter `reportVersionAtImport` au `customTheme` |
| Web.Contents 404 sur les CSV | Dépôt **privé** : `raw.githubusercontent` renvoie 404 sans auth | Passer par l'**API GitHub authentifiée** (token) |
| Web.Contents **expire** (timeout) | Fichiers > 1 Mo → l'API Contents redirige | Utiliser l'**API Git Blobs** (base64, jusqu'à 100 Mo) |
| « niveaux de confidentialité ne peuvent pas être utilisés ensemble » | Pare-feu de Power BI (2 appels chaînés trees→blobs) | **Ignorer les niveaux de confidentialité** (voir §12) |
| Générateur de pages : `PermissionError` | Rapport ouvert (verrou OneDrive/PBI) | **Fermer le rapport** avant de régénérer |
| UMOA-Titres : « robots.txt (HTTP 403) interdit … » (24/11/2026) | Refonte du site : `www` redirige, anciennes pages en 404 | Scrapers réécrits sur l'API JSON d'`umoatitres.org` (§ 3, 4.2, 4.3, 4.5). Si le 403 persiste depuis GitHub Actions, c'est le pare-feu qui filtre ses serveurs : le refus est gardé, sans contournement |

---

## 13. Reproduire le projet depuis zéro (récapitulatif)

1. Créer le dépôt GitHub (privé), `git init`, structure des dossiers.
2. Écrire `utils.py` puis les 4 scrapers (analyser d'abord les sources, §3).
3. Écrire `preparer_donnees_bi.py` et `run_all.py` ; lancer `python scripts/run_all.py`.
4. Ajouter le workflow `.github/workflows/actualisation-donnees.yml` (cron +
   `contents: write`), committer, pousser.
5. Créer le projet Power BI (PBIP) : activer les préversions, nouveau rapport.
6. Modèle : `expressions.tmdl` (paramètre + fonction API GitHub), les tables
   (partitions M), la table `Dates`, les `Mesures`, les relations.
7. Thème : `Simple-Header---Blue.json` + enregistrement dans `report.json`
   (`resourcePackages` + `customTheme` avec `reportVersionAtImport`).
8. Pages : `python umoa-titres/powerbi/generer_pages_rapport.py` (dépôt Reporting).
9. Ouvrir dans Power BI, renseigner le jeton, actualiser, ajuster.
10. Publier dans le service, configurer identifiants + actualisation planifiée,
    partager (§12).

---

## 14. Maintenance et dépannage rapide

- **Les données ne se mettent pas à jour** : vérifier l'onglet **Actions** du
  dépôt (le workflow a-t-il tourné / réussi ?), puis l'actualisation planifiée du
  service Power BI.
- **Une source scrape à vide** : le site source a probablement changé de
  structure → adapter le script concerné (les endpoints sont en tête de fichier).
- **Erreur d'ouverture du rapport** : lire le message — le format PBIR indique la
  propriété fautive ; corriger le JSON/TMDL correspondant.
- **Erreur d'actualisation Power BI** : voir le tableau §11.
- **Changer de dépôt / branche** : modifier l'URL dans la fonction
  `GitHubFichier` (`expressions.tmdl`).

## Rapport Power BI et application

Le rapport Power BI (modèle, thème, pages, publication, jeton) et l'application Streamlit
sont dans le dépôt `DylaneTrader/Reporting`, dossier `umoa-titres/` ; leur documentation y est
(`umoa-titres/powerbi/DOCUMENTATION_POWERBI.md`). Ils lisent les fichiers `data/_bi/` et
`data/benchmark/` produits ici.

## Plateforme d'analyse

Cauris, qui affiche et prolonge ces données (lecture du marché, gestion d'un portefeuille et
rapports), est dans un dépôt privé séparé depuis le 12/12/2026. Il lit `data/` et
`traitements/` de ce dépôt sans rien y écrire, et produit ses rapports de son côté.

