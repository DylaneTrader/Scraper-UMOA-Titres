---
name: umoa-donnees
description: >
  Socle des analyses sur les titres publics de l'UMOA (UMOA-Titres) et les
  obligations cotées à la BRVM : ce que contient data/ de Scraper-UMOA-Titres
  (marché secondaire, adjudications du marché primaire, calendrier des
  émissions, courbes de taux par pays, cotations obligataires BRVM, benchmark
  obligataire), comment le lire par traitements/ et scripts/finance.py sans
  rien recopier, et les conventions à respecter (taux en décimal, montant
  annoncé d'une émission simultanée, Exact/Exact pour les OAT, coupons annuels, pays
  normalisés, date de référence). À CHARGER EN PREMIER dès qu'une analyse,
  un calcul ou une question porte sur ces données : courbe de taux, rendement,
  duration, spread, adjudication, volume échangé, benchmark, risque de taux.
---

# Socle des données UMOA-Titres et BRVM obligataire

> **Une seule source : le dossier `data/` de ce dépôt, lu par `traitements/`.
> Aucune écriture dans `data/` : seuls les scrapers et `scripts/run_all.py`
> l'écrivent.**

## 1. Accès

Depuis la racine du dépôt :

```python
import sys
sys.path.insert(0, ".claude/skills/umoa-donnees/scripts")
import donnees as d

d.fraicheur()                       # dernière date et ancienneté par source
d.chargement.courbes_taux()         # DataFrame aux types convertis
d.courbes.construire_courbe(pays, date)
d.finance.metriques(T, coupon, y, mode)
```

Inventaire rapide : `python .claude/skills/umoa-donnees/scripts/apercu.py`.

| Lecteur (`traitements/chargement.py`) | Fichier | Contenu |
|---|---|---|
| `marche_secondaire()` | `data/_bi/marche_secondaire.csv` | une ligne par titre et par jour de transaction depuis 2014 : prix moyen, rendement moyen, volumes, et métriques calculées (YTM, durations, convexité, DV01, sensibilité) |
| `emissions_primaire()` | `data/_bi/emissions_primaire.csv` | une ligne par titre adjugé (passé, à venir, planifié) : montants mis en adjudication, soumis, retenus ; taux marginal, moyen pondéré ; agrégats par opération |
| `emissions_primaire_retenues()` | `data/_bi/emissions_primaire_retenues.csv` | adjudications classiques passées : rendement moyen pondéré et montant retenu renseignés et positifs, sans précision (ni échange, ni obligation de relance, ni adjudication ciblée, ni rachat) ; agrégats par opération recalculés. Fichier par défaut pour analyser le coût de financement et la demande |
| `courbes_taux()` | `data/_bi/courbes_taux.csv` | courbes zéro coupon et lissées publiées chaque vendredi par pays depuis 2018, spreads face à la moyenne UEMOA et à la Côte d'Ivoire |
| `brvm_obligations()` | `data/_bi/brvm_obligations.csv` | cotations quotidiennes des obligations BRVM : cours, coupon couru, taux facial, catégorie (souverain ou privé) |
| `calendrier()` | `data/_bi/calendrier_emissions.csv` | émissions passées et à venir par pays et instrument |
| `benchmark()` | `data/benchmark/benchmark_obligataire.csv` | indice obligataire mensuel 30/70 (coté BRVM 30 %, non coté UMOA 70 %), base 100 au 31/12/2019 |

Autres modules de `traitements/` : `courbes` (reconstruction PCHIP ou
Nelson-Siegel-Svensson, ancrage sur les BAT, diagnostic), `referentiel`
(univers des titres et leur dernier prix), `primaire`, `secondaire`,
`qualite_prix` (prix exploitables ou non), `risque` (déformations de courbe,
contributions), `calendrier`, `benchmark`, `simulateur` (moteur obligataire :
échéancier, prix et rendement, sensibilité, horizon).

## 2. Conventions (non négociables)

- **Taux en décimal** : 0,065 = 6,5 %. Les colonnes « (%) » du primaire sont
  en pourcentage ; leurs jumelles « (déc.) » en décimal : utiliser celles-ci.
- **Montant annoncé d'une émission simultanée** : il vaut pour l'opération
  entière et se répète sur chaque titre. Ne jamais le sommer ligne à ligne :
  prendre les colonnes « … opération (Mds FCFA) » sur les lignes où
  « Premier titre de l'opération » est vrai.
- **Conventions obligataires** (`scripts/finance.py`) : rendement actuariel
  annuel composé, coupons annuels, base Exact/Exact pour les OAT (Exact/365
  pour les BAT, via `finance.annees_exact_exact`), BAT en zéro coupon, in fine
  en remboursement unique, amortissables en amortissement constant
  (approximation signalée par la colonne « Méthode »).
- **Pays** : libellés normalisés de `chargement.PAYS_UEMOA` ; comparer par
  `chargement.cle_pays()`, jamais sur le texte brut.
- **Date de référence** : `chargement.date_reference()`, la donnée observée la
  plus récente, jamais l'horloge système ; le primaire et le calendrier
  annoncent des dates futures.
- **Fraîcheur** : courbes et marché secondaire sont hebdomadaires ; une
  ancienneté de 7 à 10 jours est normale. Toujours dire de quand datent les
  données d'un résultat.

## 3. Pièges connus

- Le marché secondaire est peu profond : un titre peut n'avoir qu'une
  transaction par mois. `qualite_prix` dit quels prix sont exploitables.
- Les cotations BRVM sont des cours en FCFA pour un nominal de 10 000 ; le
  coupon couru est à part.
- Le benchmark se replie sur le seul indice non coté les mois sans bulletin
  BRVM (colonne « Couverture ») : ne pas lire ces mois comme un indice complet.
- Avant toute conclusion, lancer `umoa-qualite-donnees` sur les tables utilisées.

## 4. Ce que la skill ne fait pas

- Elle n'écrit pas dans `data/` et ne lance pas les scrapers.
- Elle ne recopie aucune règle : une règle qui manque va dans `traitements/`
  (et dans sa copie de `Reporting/umoa-titres/app/lib/`), avec un test.
