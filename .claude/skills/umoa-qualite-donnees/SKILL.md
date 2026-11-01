---
name: umoa-qualite-donnees
description: >
  Charger umoa-donnees d'abord. Contrôler la qualité des données de
  Scraper-UMOA-Titres sans réseau : fraîcheur de chaque source (secondaire et
  courbes hebdomadaires, cotations BRVM quotidiennes, primaire et calendrier),
  colonnes attendues des fichiers data/_bi, doublons, taux en décimal et dans
  des bornes plausibles, cohérence des montants du marché primaire (rachats,
  agrégats par opération), cours obligataires BRVM (cours à 0, obligations
  amorties), benchmark (mois manquants, dates futures, couverture) et journal
  de conformité des collectes (robots.txt). À UTILISER après une collecte,
  avant une analyse ou un rapport, quand un chiffre paraît faux, et avant de
  fusionner un changement de scraper ou de traitement.
---

# Qualité des données UMOA-Titres et BRVM obligataire

```bash
python .claude/skills/umoa-qualite-donnees/scripts/controler_donnees.py
python .claude/skills/umoa-qualite-donnees/scripts/controler_donnees.py --section brvm doublons --detail
```

Sections : `fraicheur`, `structure`, `doublons`, `taux`, `primaire`, `brvm`,
`benchmark`, `collecte`. Niveaux : **erreur** (donnée fausse ou inutilisable,
code de sortie 1), **alerte** (à vérifier ou à exclure d'un calcul), **info**.
Une section qui plante devient une erreur « contrôle impossible », jamais un
silence.

## Ce que chaque section vérifie

| Section | Contrôle |
|---|---|
| `fraicheur` | dernière donnée passée de chaque source ; alerte au-delà de 14 jours (secondaire, courbes), 5 jours (cotations BRVM), 21 jours (primaire, calendrier) |
| `structure` | fichiers présents et colonnes utilisées par `traitements/` |
| `doublons` | courbes (date, pays, maturité), cotations (date, code), transactions identiques |
| `taux` | taux des courbes dans [0 ; 25 %] (sinon pourcentage au lieu de décimal) ; points vides sur la dernière courbe ; rendements et prix du secondaire plausibles |
| `primaire` | une ligne « premier titre » par opération passée ; montant retenu au plus égal au soumis ; taux marginaux plausibles ; rachats signalés |
| `brvm` | cours à 0, cours au-dessus de 120 % du nominal, obligations amorties ; taux faciaux dans [0 ; 15 %] |
| `benchmark` | aucune date future, aucun mois sans valeur, rendements mensuels de plus de 5 %, mois à couverture partielle |
| `collecte` | `data/sources_conformite.json` : robots.txt injoignable, adresses refusées |

## Cas connus (au 01/11/2026)

- **Rachats du primaire** : 583 lignes en montants négatifs (Côte d'Ivoire,
  Mali…), à exclure des sommes d'émissions.
- **Cours BRVM à 0** : 5 obligations le 29/10/2026 (FEPTC.O3, FEPTC.O5,
  FEPTC.O6, TPCI.O32, TPNE.O9), sans cours de référence publié. Les exclure
  de tout calcul de prix ou de rendement.
- **Obligations amorties** : une quarantaine de cours sous 5 000 FCFA
  (BIDC.O4 à 1 250…), cotées sur le capital restant dû, pas une anomalie.
- **Transactions en double** : 10 paires identiques dans le marché secondaire
  (Togo TG0000001577 le 19/07/2024, Côte d'Ivoire CI0000007332 le 30/12/2024…),
  telles que publiées par UMOA-Titres. Elles doublent les volumes de ces
  jours-là si on les somme.
- **Benchmark** : 9 mois sans bulletin BRVM (mai, juin, août 2021 ; janvier à
  juin 2026), où l'indice se replie sur le non coté seul.

## Ce que la skill ne fait pas

- Elle ne corrige rien dans `data/` : une correction va dans le scraper ou
  dans `scripts/preparer_donnees_bi.py`, avec un test.
- Elle ne consulte pas les sites : la confrontation aux sources (umoatitres.org,
  brvm.org) se fait à la main, sur les cas qu'elle signale.
