# Documentation complète — Scraper UMOA-Titres / BRVM + Rapport Power BI CGF Gestion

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
│   ├── test_benchmark.py             # Contrôles du benchmark (hors pipeline)
│   ├── test_simulateur.py            # Contrôles du moteur obligataire de l'app
│   ├── run_all.py                    # Orchestrateur (lance 1→9)
│   └── generer_pages_rapport.py      # Génère les pages/visuels PBIR du rapport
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
├── Reporting BI.pbip                 # Point d'entrée du projet Power BI
├── Reporting BI.Report/              # Définition du rapport (pages, visuels, thème)
├── Reporting BI.SemanticModel/       # Modèle de données (TMDL)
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
| Calendrier des émissions | Un calendrier interactif (plugin WordPress « Calendarize It ») | **Flux JSON caché** `?rhc_action=get_calendar_events` + flux **iCal** |
| Courbes de taux | Une liste de liens de téléchargement | Un **fichier xlsx par semaine**, motif `COURBES-DE-TAUX…DD.MM.YYYY.xlsx` |
| Obligations BRVM | Un tableau HTML | Le **tableau HTML** parsé directement (pas de pagination réelle) |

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

- Interroge le **flux JSON** du calendrier par **fenêtres de 6 mois** (de 2017 à
  +24 mois), en dédoublonnant les événements.
- Déduit le **pays** et le **type d'instrument** (BAT, OAT, émission simultanée)
  à partir du titre de chaque émission.
- Marque le **statut** (À venir / Passée) selon la date.
- Écrit `calendrier_emissions.xlsx` + `.csv`, et archive le **flux iCal** complet
  (`.ics`) — utile pour l'abonnement agenda.

### 4.3 Courbes de taux — [`scrape_courbes_taux.py`](scripts/scrape_courbes_taux.py)

- Lit la liste des fichiers hebdomadaires sur la page (regex sur les liens),
  déduplique par date.
- **Incrémental** : ne télécharge que les dates absentes de l'historique
  consolidé (`courbes_taux_historique.csv`). Sauvegarde intermédiaire tous les
  20 fichiers → un backfill interrompu **reprend** où il s'était arrêté.
- Parse chaque feuille pays (ancrage sur la cellule « Maturité »).
- Produit :
  - l'**historique consolidé** (csv + xlsx avec une feuille pivot « dernière courbe ») ;
  - le **dernier fichier brut** ;
  - **17 graphiques** (matplotlib) : une courbe par pays, une comparaison
    inter-pays, une évolution 1/5/10 ans par pays.
- Volume : ~33 000 points sur 300+ dates depuis 2019.

### 4.4 Obligations BRVM — [`scrape_brvm_obligations.py`](scripts/scrape_brvm_obligations.py)

- Parse le plus grand tableau HTML de la page (BeautifulSoup).
- Extrait la **date de cotation** depuis le texte de la page.
- Écrit un fichier `latest` (écrasé à chaque exécution) **et** une **archive
  datée** par jour de cotation, plus l'encart « Activités du marché ».

### 4.5 Émissions du marché primaire — [`scrape_emissions_primaire.py`](scripts/scrape_emissions_primaire.py)

- Source : [Avis, données et résultats](https://www.umoatitres.org/fr/notices-data-results/).
  La page rend **côté serveur** ses trois tableaux (DataTables ne fait que la
  pagination côté client) : un seul GET suffit, mais le HTML pèse ~4,5 Mo.
- Trois tableaux repérés par leur `id` : `emission-hub-passees` (~4 000
  adjudications depuis 2014), `emission-hub-avenir` (avis publiés) et
  `emission-hub-planifie` (calendrier prévisionnel).
- Les colonnes sont repérées par leur **classe CSS** (`tb-isin`, `tb-montant`…)
  plutôt que par leur position, pour résister à un réordonnancement de la source.
- Plusieurs colonnes utiles sont en `display:none` mais bien présentes dans le
  HTML : taux d'intérêt facial, précisions (rachat, échange, OdR, BSR…), état de
  l'opération et clé de regroupement des émissions simultanées.
- Le HTML contient un commentaire mal fermé (`--!>`) qui fait dérailler
  `html.parser` : **lxml est indispensable** (d'où son ajout à `requirements.txt`).
- Pièges de lecture : `--` signale une valeur absente ; un rachat ou un échange
  est saisi en **montant négatif** ; une ligne fantôme (sans aucune donnée) est
  écartée. Surtout, le **montant annoncé est celui de l'opération entière**,
  répété à l'identique sur chaque titre d'une émission simultanée — cf. § 5.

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
base 100 au 31/12/2019 — l'indice vaut donc 100 à l'ouverture de 2020, et le
§ II.1 du mode opératoire ancre lui-même ses rendements au 31 décembre N-1. Le
pas est mensuel parce que c'est celui des bulletins de cours BRVM disponibles et
celui du rééquilibrage de l'indice non coté ; le détail quotidien de l'indice non
coté reste publié dans une feuille à part.

Implémente le § II.2 du *Mode opératoire de construction des indices*
(S. KABORE, 10/05/2024) :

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

[`scripts/test_benchmark.py`](scripts/test_benchmark.py) exécute 32 vérifications :
rendements calculés à la main (carry pur, amortissement au pair, détachement de
coupon, entrée de ligne en cours de route), parsing des dates françaises, bornes
du coupon couru, cohérence de chaînage de chaque indice, recomposition exacte du
30/70, absence de date future, et égalité entre la performance annuelle de
l'indice non coté et le taux moyen de ses classes.

[`scripts/test_simulateur.py`](scripts/test_simulateur.py) exécute 42
vérifications du moteur obligataire de l'app (`app/lib/simulateur.py`) : prix au
pair quand coupon et rendement coïncident, aller-retour prix ↔ rendement,
échéanciers des trois régimes d'amortissement et de leur différé, coupon couru
Exact/365, prédiction de prix par la duration modifiée, additivité de la
décomposition d'un gain d'horizon, nullité du rendement total au choc
d'indifférence, et égalité des branches « conserver » et « vendre » au taux de
replacement d'indifférence.

#### Autres écarts au mode opératoire (feuille « Méthodologie »)

| Écart | Raison |
|---|---|
| Classes de maturité vides interpolées linéairement | Seules ~14 des 29 classes sont alimentées sur une année glissante (les émissions se concentrent sur les ténors standards : 3 mois, 6 mois, 1 an, 3 ans, 5 ans, 7 ans). La note ne dit pas quoi en faire. |
| Composite pondérant les **rendements** et non les niveaux | Traduction exacte du rééquilibrage périodique du § I.3 ; reste défini quand les deux sous-indices n'ont pas la même date de base. |
| Coupon couru accru en **jours calendaires** (base 365) | La note définit le rendement d'intérêt comme un incrément de coupon couru. Sur une année complète, la performance de l'indice égale ainsi le taux moyen des classes. |
| **Capital remboursé** intégré au rendement du coté | Sans lui, la baisse de nominal d'un titre amortissable (ACD, AC) serait comptée comme une perte de cours alors qu'il s'agit d'un remboursement au pair. |
| Maturité des adjudications **recalculée** (échéance − date de valeur) | La colonne « Maturité (mois) » de la source contient des saisies erronées (364 « mois » pour 364 jours, valeurs négatives). |
| Lignes BRVM échues exclues | La BRVM laisse au tableau des obligations remboursées, cours et coupon couru figés. Le § II.2 prévoit leur sortie au rééquilibrage. |
| Variations de plus de 10 % sur une période écartées | Pour des titres cotant au pair, une telle variation traduit un événement de capital non capté (amortissement absent des archives quotidiennes, qui ne publient pas le nominal) plutôt qu'un mouvement de marché. L'indice étant équipondéré, l'exclusion est sans biais. |

> **Correction amont au passage** : le fichier source du marché secondaire encode
> certaines échéances sur deux chiffres d'année, qui ressortaient un siècle trop
> tôt (1930 pour 2030). Ces 74 lignes donnaient des maturités résiduelles de
> −90 ans et faussaient duration, convexité et moyennes pondérées. Elles sont
> désormais corrigées dans `preparer_donnees_bi.py`.

Les indices de référence **par fonds** (§ I.3 de la note, 21 FCP) ne sont pas
calculés ici : ils combinent l'indice obligataire avec l'indice action BRVM
Composite, que ce dépôt ne collecte pas encore.

---

## 6. Étape 4 — Orchestrer

[`scripts/run_all.py`](scripts/run_all.py) lance les 9 scripts dans l'ordre — les
5 scrapers, le nettoyage de l'archive BRVM, puis la préparation BI, le résumé
technique et le benchmark, qui consomment `data/_bi/` et doivent donc passer
après elle. Un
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

---

## 8. Étape 6 — Le modèle de données Power BI (PBIP / TMDL)

Le projet Power BI est au format **PBIP** (dossiers texte versionnables), et non
un `.pbix` binaire. Deux dossiers :

- `Reporting BI.SemanticModel/` : le **modèle de données** (format **TMDL**).
- `Reporting BI.Report/` : le **rapport** (pages, visuels, thème — format **PBIR** JSON).

> Pour éditer ce format : Power BI Desktop → *Fichier → Options → Préversions* →
> activer **« Power BI Project (.pbip) »** et **« Store reports using enhanced
> metadata format (PBIR) »**. On peut ensuite ouvrir `Reporting BI.pbip`.

### 8.1 Connexion aux données : le paramètre + la fonction

Fichier : [`Reporting BI.SemanticModel/definition/expressions.tmdl`](Reporting%20BI.SemanticModel/definition/expressions.tmdl)

- **`GitHubToken`** : un paramètre texte (vide dans le dépôt) où l'on colle un
  jeton GitHub. **Aucun secret n'est stocké dans le dépôt.**
- **`GitHubFichier`** : une fonction M qui télécharge un fichier de `data/_bi`
  **via l'API Git de GitHub** (dépôt privé). Elle procède en deux temps :
  1. appelle l'endpoint **`trees`** pour obtenir le **SHA** du fichier,
  2. appelle l'endpoint **`blobs`** qui renvoie le contenu en **base64 dans le
     JSON**, puis le décode.

  Pourquoi ce détour ? L'API « Contents » plus simple est **limitée à 1 Mo** et
  bascule sur une redirection au-delà (ce qui faisait **expirer** Power BI sur
  `courbes_taux.csv` de 2,4 Mo). L'API Blobs gère **jusqu'à 100 Mo** sans
  redirection. La base d'URL est **statique** (`api.github.com`), ce qui reste
  compatible avec l'actualisation planifiée du service Power BI.

### 8.2 Les tables

Dossier : `Reporting BI.SemanticModel/definition/tables/`

| Table | Source | Rôle |
|---|---|---|
| `Marché secondaire` | `marche_secondaire.csv` | Transactions (volumes, rendements, encours…) |
| `Calendrier` | `calendrier_emissions.csv` | Émissions passées / à venir |
| `Courbes de taux` | `courbes_taux.csv` | Taux zéro coupon et après lissage par maturité |
| `BRVM Obligations` | `brvm_obligations.csv` | Cotations obligataires |
| `Dates` | *calculée en M* | Table de dates (Année, Mois, Trimestre, Année-Mois) reliant tout |
| `Mesures` | *table technique* | Ne contient **que des mesures** (aucune donnée) |

Chaque table de données a une **partition M** qui fait :
`Csv.Document(GitHubFichier("…​.csv"), …)` → `PromoteHeaders` → `TransformColumnTypes`
(avec la culture `en-US` pour lire les décimales à point). Les types sont
déclarés explicitement (dates, nombres, texte, booléen).

La table **`Dates`** est générée en M (`List.Dates` de 2014 à l'année en cours +2)
et marquée « table de dates ». Elle est reliée à chaque table de faits par sa
colonne date → un seul axe temporel commun.

### 8.3 Les mesures

Fichier : `…/tables/Mesures.tmdl`. Exemples clés :

- `Volume global échangé`, `Volume global (Mds FCFA)`, `Volume nominal échangé`
- `Nb transactions`, `Nb lignes cotées`
- `Rendement moyen` (moyenne simple) et **`Rendement moyen pondéré`**
  (pondéré par le volume — plus juste pour un gestionnaire)
- `Encours total`
- `Nb émissions à venir`, `Nb émissions total`
- `Nb obligations cotées`, `Taux facial moyen (BRVM)`
- `Taux dernière courbe` / `Taux après lissage moyen` (courbes)
- `Texte mise à jour` (mesure texte affichée sur la page d'accueil)

Les **relations** sont dans `definition/relationships.tmdl` (chaque table de
faits → `Dates[Date]`).

> Détail technique TMDL : l'indentation se fait **avec des tabulations** (pas des
> espaces), et le corps M d'une expression est indenté plus profondément que ses
> propriétés (`lineageTag`, `annotation`).

---

## 9. Étape 7 — Le thème CGF Gestion

Fichier : [`Reporting BI.Report/StaticResources/RegisteredResources/CGFGestion.json`](Reporting%20BI.Report/StaticResources/RegisteredResources/CGFGestion.json)

Reprend la **palette bleue du logo CGF Gestion** :

| Rôle | Couleur |
|---|---|
| Bleu foncé (titres, KPI) | `#08306B` |
| Bleu principal | `#0B5CAB` |
| Bleu clair | `#1C86D1` |
| Gris texte secondaire | `#5B6B8C` |
| Fond de page (pâle) | `#EAF2FB` |

Le thème définit aussi la **palette de séries** (8 couleurs pour les 8 pays), le
style par défaut des visuels (fond blanc, bord arrondi, titres bleu foncé) et le
fond de page.

**Enregistrement du thème** (dans `Reporting BI.Report/definition/report.json`) :
il faut à la fois une entrée dans `resourcePackages` (type `RegisteredResources`)
**et** un bloc `themeCollection.customTheme` — ce dernier **doit contenir**
`reportVersionAtImport` (sinon Power BI refuse d'ouvrir le rapport : c'est
l'erreur « propriété requise reportVersionAtImport »).

---

## 10. Étape 8 — Les pages du rapport (PBIR)

Le format PBIR décrit **un fichier JSON par visuel**, sous
`Reporting BI.Report/definition/pages/<id_page>/visuals/<id_visuel>/visual.json`,
plus un `page.json` par page et un `pages.json` (ordre des pages).

Comme ce JSON est verbeux et répétitif, il est **généré par un script Python** :
[`scripts/generer_pages_rapport.py`](scripts/generer_pages_rapport.py). Ce script
contient des « briques » (`card`, `chart`, `slicer`, `table`, `textbox`,
`header`) et décrit chaque page de façon lisible.

Anatomie d'un visuel (exemple simplifié d'un graphique) :

```json
{
  "$schema": ".../visualContainer/1.4.0/schema.json",
  "name": "…_line",
  "position": { "x": 16, "y": 244, "z": 0, "width": 616, "height": 220, "tabOrder": 0 },
  "visual": {
    "visualType": "lineChart",
    "query": { "queryState": {
      "Category": { "projections": [ { "field": { "Column": {
        "Expression": { "SourceRef": { "Entity": "Dates" } }, "Property": "Année" } },
        "queryRef": "Dates.Année", "nativeQueryRef": "Année" } ] },
      "Y": { "projections": [ { "field": { "Measure": {
        "Expression": { "SourceRef": { "Entity": "Mesures" } }, "Property": "Volume global (Mds FCFA)" } },
        "queryRef": "Mesures.Volume global (Mds FCFA)", "nativeQueryRef": "Volume global (Mds FCFA)" } ] }
    } },
    "objects": { "title": [ … ], "dataPoint": [ … ] }
  }
}
```

Les 5 pages (destinées aux gestionnaires) :

1. **Accueil** — bandeau + date de mise à jour + 5 KPI (volume, transactions,
   rendement pondéré, émissions à venir, obligations cotées) + volume par
   année / par émetteur + répartition par instrument.
2. **Marché secondaire** — évolution du volume, rendement pondéré par émetteur,
   table détaillée, slicers (année, émetteur, instrument).
3. **Courbes de taux** — courbe par pays (dernière publication), évolution des
   taux moyens, table ; slicers pays / date.
4. **Calendrier des émissions** — émissions par pays / par instrument, table
   passé + à venir ; slicers statut / pays / année.
5. **Cotations BRVM** — indicateurs + répartition par catégorie + table des
   obligations cotées.

**Régénérer les pages** :

```bash
# Fermer d'abord le rapport dans Power BI Desktop (verrou de fichiers).
python scripts/generer_pages_rapport.py
```

Le script **écrase les fichiers en place** (les identifiants de visuels sont
fixes). Pour supprimer un visuel du design, effacer son dossier à la main puis
relancer.

---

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
- **Base temps** : Exact/365 (`t = jours / 365`).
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

---

## 12. Publier et partager en toute sécurité

Objectif : que **plusieurs gestionnaires** consultent le rapport, toujours à jour
(grâce à GitHub Actions), **sans jamais manipuler de jeton ni de fichier local**,
et **sans exposer le dépôt privé**.

### 12.1 Préparer le jeton d'accès (une fois)

1. GitHub → **Settings → Developer settings → Personal access tokens →
   Fine-grained tokens → Generate new token**.
2. **Repository access** : *Only select repositories* → ce dépôt uniquement.
3. **Permissions → Repository → Contents : Read-only** (rien d'autre).
4. Choisir une **expiration** (ex. 90 jours) et générer. Copier le jeton.

> Sécurité : un *fine-grained token* limité à **lecture du contenu d'un seul
> dépôt** ne peut rien faire d'autre. En cas de fuite, il ne donne accès qu'à ces
> CSV, et vous pouvez le **révoquer** à tout moment (le régénérer côté Power BI).

### 12.2 Renseigner le jeton dans Power BI Desktop

1. Ouvrir `Reporting BI.pbip`.
2. **Accueil → Transformer les données → Gérer les paramètres** → coller le jeton
   dans `GitHubToken`.
3. **Actualiser**. Si Power BI demande des identifiants pour `api.github.com`,
   choisir **Anonyme** (l'authentification passe par l'en-tête, pas par Power BI).
4. Régler le **pare-feu de confidentialité** : *Fichier → Options et paramètres →
   Options → FICHIER ACTUEL → Confidentialité →* cocher **« Ignorer les niveaux
   de confidentialité… »**. (Sans risque : une seule source, `api.github.com`.)

### 12.3 Publier dans le service Power BI et partager

C'est **la bonne façon de partager** (les gestionnaires ne voient jamais le jeton
ni les fichiers) :

1. Dans Power BI Desktop : **Publier** → choisir un **espace de travail**
   (idéalement un workspace d'équipe).
2. Dans le service (app.powerbi.com), ouvrir le **jeu de données** →
   **Paramètres** :
   - **Informations d'identification de la source** (`api.github.com`) :
     méthode **Anonyme**, niveau de confidentialité **Public** (ou *Organisation*).
   - **Paramètres** : renseigner `GitHubToken` (le jeton y est stocké de façon
     sécurisée, côté service).
   - **Actualisation planifiée** : activer et choisir la fréquence (ex. tous les
     jours ouvrés en fin d'après-midi, après le passage de GitHub Actions).
3. **Partager** : publier une **App Power BI** depuis le workspace, ou donner
   accès en **lecture** au rapport / workspace aux gestionnaires. Ils consultent
   le rapport publié — aucune installation, aucun jeton, données toujours fraîches.

### 12.4 Règles de sécurité à respecter

- **Ne jamais** écrire le jeton en clair dans un fichier versionné. Il reste
  **vide** dans le dépôt (`GitHubToken = ""`) et se saisit dans Power BI / le
  service. *(À chaque `git pull` de `expressions.tmdl`, le paramètre revient à
  vide : c'est voulu. En pratique, une fois publié dans le service, on n'y touche
  plus.)*
- Utiliser un **fine-grained token** en **lecture seule** sur **ce seul dépôt**,
  avec **expiration**. Le renouveler avant échéance (le mettre à jour dans le
  service).
- Garder le **dépôt privé** : les scripts, données et jeton potentiel ne sont pas
  exposés. Le partage passe par le **service Power BI**, pas par le dépôt.
- En cas de doute (jeton compromis) : **révoquer** le token sur GitHub → en créer
  un nouveau → le mettre à jour dans le service. Rien d'autre à changer.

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
7. Thème : `CGFGestion.json` + enregistrement dans `report.json`
   (`resourcePackages` + `customTheme` avec `reportVersionAtImport`).
8. Pages : `python scripts/generer_pages_rapport.py`.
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
