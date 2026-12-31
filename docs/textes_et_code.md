# Textes officiels et code : qui applique quoi

Ce fichier relie chaque texte du dossier [`docs/documents_officiels/`](documents_officiels/)
aux fonctions, scripts et traitements du dépôt qui l'appliquent ou s'y réfèrent. Les mêmes
renvois figurent dans les docstrings du code, sous la forme « Texte de référence : ... ».

Règles suivies :

- un renvoi ne cite que ce que le texte dit vraiment, avec l'article ou le paragraphe quand
  il existe ; aucun article n'est déduit ;
- un texte qui ne s'applique à aucun code reste non rattaché, et la raison est donnée ;
- quand le code s'écarte d'un texte, l'écart est signalé ici ; aucun calcul n'a été modifié
  pour s'y conformer.

Deux PDF sont des scans sans couche texte : `reglement_ndeg06-2013-cm-uemoa.pdf` et
`INSTRUCTION N° 02-09-2013 RELATIVE AUX REGLES GENERALES APPLICABLES AUX SVT.pdf`. Leurs
articles sont cités d'après le recueil `Dispositions-relatives-au-MTP.pdf` (Recueil des textes
légaux et réglementaires de l'UMOA, chapitre IV), qui reproduit les deux textes en entier.

## Bilan

| Texte (fichier) | Rattaché | Éléments du code concernés |
|---|---|---|
| Règlement n° 06/2013/CM/UEMOA sur les bons et obligations du Trésor (`reglement_ndeg06-2013-cm-uemoa.pdf`) | Oui | `traitements/aide_prix.py`, `traitements/simulateur.py`, `scripts/finance.py`, `scripts/umoa_api.py`, `scripts/preparer_donnees_bi.py`, `traitements/primaire.py`, `traitements/calendrier.py`, `scripts/scrape_calendrier_emissions.py`, `traitements/referentiel.py` |
| Recueil des textes, chapitre IV : dispositions relatives au MTP (`Dispositions-relatives-au-MTP.pdf`) | Oui, par les deux textes qu'il reproduit et que le code applique | Mêmes éléments que le Règlement 06/2013 et l'Instruction 011-09-2015 |
| Instruction n° 011-09-2015 relative aux procédures de vente aux enchères (`instruction_relative_aux_procedures_de_vente_aux_encheres.pdf`) | Oui | `scripts/umoa_api.py`, `scripts/preparer_donnees_bi.py`, `traitements/primaire.py`, `traitements/calendrier.py`, `scripts/scrape_calendrier_emissions.py`, `traitements/aide_prix.py` |
| Convention n° 001 MTP/09/2021 du marché secondaire, n° 01, janvier 2022 (`Convention-de-marché-secondaire-Numéro-01-MTP-01-2022.pdf`) | Oui, base Exact/Exact appliquée aux OAT ; écarts restants signalés | `traitements/aide_prix.py`, `traitements/simulateur.py`, `scripts/finance.py` |
| Manuel des modalités pratiques des avantages concédés aux SVT, décembre 2015 (`manuel_de_procedures_svt_28122015-1.pdf`) | Oui, partie « Adjudications ciblées » | `scripts/preparer_donnees_bi.py` (`filtrer_emissions_retenues`) |
| Charte régissant les relations entre les émetteurs et les SVT (`charte_des_svt-1.pdf`) | Oui, article 8 | `scripts/preparer_donnees_bi.py` (`filtrer_emissions_retenues`) |
| Le Guide du journaliste économique sur le MTP de la zone UEMOA, 2020 (`Ebook-Le-Guide-du-journaliste-...-2020.pdf`) | Oui, glossaire et page 19 | `traitements/simulateur.py`, `scripts/finance.py`, `traitements/referentiel.py` |
| Instruction n° 02-09-2013 relative aux règles générales applicables aux SVT (`INSTRUCTION N° 02-09-2013 ... SVT.pdf`) | Non | Aucun |
| Instruction n° 012-09-2015 aux intermédiaires teneurs de comptes (`instruction_aux_intermediaires_teneurs_de_comptes.pdf`) | Non | Aucun |
| Convention-cadre d'adhésion à la Convention du marché secondaire, janvier 2022 (`Convention-Cadre-Marché-des-Titres-Publics-Janvier-2022.pdf`) | Non | Aucun |
| Convention n° 002 MTP/03/2023 de cotation des titres publics émis par voie d'adjudication, mars 2023 (`Convention-de-cotation-des-Titres-Publics-N01-Mars-2023.pdf`) | Non | Aucun |

Sept textes sur onze sont rattachés au code ; quatre n'ont aucun code qui les applique.

## Détail, texte par texte

### Règlement n° 06/2013/CM/UEMOA (articles cités d'après le recueil)

| Article | Ce que dit le texte | Code |
|---|---|---|
| Art. 5 : Calendrier des émissions | Calendrier annuel établi par l'Agence UMOA-Titres, mis à jour trimestriellement ; il précise dates, instruments, montants, maturités et procédure. | `scripts/scrape_calendrier_emissions.py` (collecte), `traitements/calendrier.py` (agenda, cadence, régularité) |
| Art. 6 : Lancement des émissions | Avis d'appel d'offres communiqué au moins 7 jours avant l'adjudication ; une ligne peut faire l'objet d'émissions successives conservant les mêmes caractéristiques ; plusieurs États peuvent émettre le même jour. | `traitements/calendrier.py` (opérations annoncées, c'est-à-dire avec avis publié) ; `scripts/umoa_api.py` `cle_emission` (clé ISIN + date de l'opération : une même ligne revient à plusieurs dates) |
| Art. 13 : Numérotation des bons et obligations | Chaque ligne est identifiée par un code ISIN. | `scripts/umoa_api.py` `cle_emission` (l'ISIN est la première partie de la clé) |
| Art. 15 : Informations relatives à la souscription primaire | Le procès-verbal comporte le montant servi, les ratios de couverture par les souscriptions et par les soumissions retenues, le taux moyen pondéré ou le prix moyen pondéré, le taux de rendement moyen, le taux marginal (le plus élevé des soumissions retenues) et/ou le prix marginal (le moins élevé). | `scripts/umoa_api.py` `lignes_emissions` (champs `tm`, `tmp`, `rmp`, `pm`, `ppm`), `scripts/preparer_donnees_bi.py` `_agreger_operations` (taux de couverture), `traitements/primaire.py` `tension` (écart taux marginal / taux moyen pondéré) |
| Art. 18 : Rachat des titres par leurs émetteurs | Rachat anticipé possible, de gré à gré ou par offre publique d'achat organisée par adjudication. | `scripts/preparer_donnees_bi.py` (colonne « Opération de rachat », montant négatif dans la source ; rachats exclus par `filtrer_emissions_retenues`) |
| Art. 20 : Liquidité des bons et obligations | Les obligations du Trésor peuvent, en outre, être échangées à la BRVM. | `traitements/referentiel.py` `apparier_brvm` |
| Art. 24 : Rendement (bons) | Rémunération payable d'avance, précomptée sur la valeur nominale, taux en % l'an, base 360 jours, quatre décimales. | `traitements/aide_prix.py` `prix_bat` et `valeur_saisie_bat` (saisie « taux précompté » : prix = 1 − taux × jours/360) |
| Art. 26 : Valeur nominale unitaire (obligations) | 10 000 FCFA ou un multiple. | `traitements/simulateur.py` `NOMINAL_UNITAIRE` |
| Titre IV, « Intérêts et paiement des coupons » (numéroté « 18 » dans le recueil, entre les articles 29 et 31) | Les obligations produisent annuellement une rémunération à taux fixe sur la valeur nominale ; un paiement tombant un jour non ouvrable est effectué le jour ouvrable suivant, sans intérêt additionnel. | `scripts/finance.py` (coupons annuels, m = 1), `traitements/simulateur.py` (fréquence 1 par défaut) |

Écart : l'article 11 (remboursement du capital le premier jour ouvré suivant l'échéance) et
l'article sur les coupons (report au jour ouvrable suivant) ne sont pas appliqués par
`traitements/simulateur.py`, qui place les flux aux dates anniversaires sans ajustement de
jour ouvré.

### Instruction n° 011-09-2015 relative aux procédures de vente aux enchères

| Article | Ce que dit le texte | Code |
|---|---|---|
| Art. 4 | Émissions réalisées suivant un calendrier annuel établi et mis à jour trimestriellement par l'AUT, publié sur les sites de l'Agence et de la BCEAO ; émissions hors calendrier possibles. | `scripts/scrape_calendrier_emissions.py`, `traitements/calendrier.py` |
| Art. 11 et annexe 2 | Le procès-verbal donne les taux de souscription et d'absorption, le taux moyen pondéré (bons) ou le prix moyen pondéré (obligations). Annexe 2 : taux de souscription = propositions de souscription / montant mis en adjudication ; taux d'absorption = souscriptions retenues / propositions ; taux de rendement moyen des bons = (M/m − 1) × 360/d ; taux de rendement moyen des obligations = T/PMP − (PMP − 100 %)/N. | `scripts/preparer_donnees_bi.py` : « Taux de couverture » (soumis / annoncé, au niveau de l'opération) suit la formule du taux de souscription ; « Taux de service » (retenu / soumis, au niveau du titre) suit celle du taux d'absorption. `scripts/umoa_api.py` `lignes_emissions` lit les taux et prix moyens pondérés tels que publiés, sans les recalculer. |
| Art. 13 | Le règlement des bons porte sur le montant nominal net des intérêts précomptés, calculés sur 360 jours. | `traitements/aide_prix.py` `prix_bat` (saisie « taux précompté ») |

### Convention n° 001 MTP/09/2021 du marché secondaire (paragraphes numérotés)

| Paragraphe | Ce que dit le texte | Code |
|---|---|---|
| § 6 (2.4) | Les bons sont cotés en taux de rendement post-compté. | `traitements/aide_prix.py` `prix_bat` (saisie « taux de rendement ») |
| § 7 (2.4) | Les OAT sont cotées en prix pied de coupon, en % du nominal ; elles peuvent aussi l'être en taux de rendement annuel à l'échéance. | `traitements/simulateur.py` `prix_depuis_taux` et `taux_depuis_prix` (prix pied de coupon et prix total) |
| § 8 (2.5.1) et 2.6.2 | L'intérêt couru inclut la date de départ de la période du prochain coupon et exclut la date de règlement ; IC = CPN × Jdc / Jpc. | `traitements/simulateur.py` `coupon_couru` (coupon de la période × jours courus / jours de la période) |
| § 9 (2.5.2) et 2.6.1 | Bons : base Exact/360 ; P = 100 / (1 + Tx × Jje/360). | `traitements/aide_prix.py` `prix_bat` (prix = 1 / (1 + taux × t), t en Exact/360) |
| § 10 (2.5.3), 2.6.2 et 2.6.3 | OAT : base Exact/Exact ; actualisation à (1 + Tx/F)^(Jjc/Jpc + k − 1) pour les in fine et les amortissables. | `traitements/simulateur.py` `_temps_exact_exact`, `prix_depuis_taux`, `duree_actuarielle` ; `scripts/finance.py` `annees_exact_exact`, `metriques` ; `scripts/preparer_donnees_bi.py` (analytiques du secondaire) |

Base des OAT : depuis le 22 décembre 2026, `scripts/finance.py` et `traitements/simulateur.py`
suivent Exact/Exact (§ 10) : temps des flux en Jjc / Jpc période puis une période entière par
coupon, coupon couru divisé par Jpc. Une période de coupon qui contient un 29 février compte
366 jours. Les tests `tests/test_base_exact_exact.py` vérifient le prix contre la formule 2.6.2.

Écarts restants avec la Convention :

- **Un seul coupon restant** (2.6.4) : la Convention actualise en intérêt simple sur 360 jours ;
  le simulateur garde l'actualisation actuarielle sur 365 jours.
- **Bons dans le simulateur et dans `finance.py`** : un BAT y est traité comme un zéro-coupon
  actualisé en composition annuelle sur 365 jours, alors que la Convention (2.6.1) et
  `traitements/aide_prix.py` utilisent l'intérêt simple sur 360 jours.
- **Arrondis** (2.7, § 11 et 12 : quatre décimales, montants au franc près) : non appliqués aux
  calculs.

### Manuel des avantages concédés aux SVT (décembre 2015) et Charte des SVT

- Manuel, partie « Adjudications ciblées », points 1 à 3 : l'adjudication ciblée est une émission
  réservée aux SVT, « procédure d'adjudication restreinte par opposition à la procédure
  d'adjudication ouverte à tous les acteurs du marché ».
- Charte, article 8 : les SVT peuvent être choisis exclusivement pour participer aux
  adjudications ciblées.
- Code : `scripts/preparer_donnees_bi.py` `filtrer_emissions_retenues` retire les lignes dont la
  colonne « Précisions » est renseignée, dont les adjudications ciblées. Le fichier des
  adjudications retenues ne garde ainsi que des adjudications ouvertes.

Les autres parties de ces deux textes (offres non compétitives, évaluation et classement des
SVT, règlements décalés, reporting) n'ont pas de code : le dépôt ne collecte ni les ONC ni
les données d'activité des SVT.

### Guide du journaliste économique (2020)

| Passage | Ce que dit le texte | Code |
|---|---|---|
| Glossaire, p. 15 : « Amortissement in fine », « Remboursement in fine » (p. 16) | Capital remboursé en une seule fois, à la dernière échéance. | `traitements/simulateur.py` `LIBELLES_AMORTISSEMENT`, `normaliser_amortissement` ; `scripts/finance.py` `flux` (mode « IF ») |
| Glossaire, p. 16 : « Remboursement par amortissement constant » | Amortissement du capital constant à chaque période, intérêt calculé sur le capital restant dû. | `traitements/simulateur.py` (régime « CA ») ; `scripts/finance.py` `flux` (approximation des amortissables) |
| Glossaire, p. 16 : « Duration » | Échéance moyenne pondérée des flux actualisés, en années. | `scripts/finance.py` `metriques` (duration de Macaulay) |
| p. 19 | Les titres émis par adjudication ne sont pas inscrits à la cote de la BRVM ; définition de la syndication. | `traitements/referentiel.py` `apparier_brvm` (faible appariement BRVM / adjudications) |

## Textes non rattachés, et pourquoi

- **Instruction n° 02-09-2013 (SVT)** : statut, agrément, missions, évaluation, sanctions et
  obligations d'information des SVT (articles 17 et 18 : informations hebdomadaires et
  mensuelles transmises à la BCEAO). Le dépôt ne traite aucune donnée propre aux SVT.
- **Instruction n° 012-09-2015 (teneurs de comptes)** : tenue et comptabilisation des comptes
  titres, mentions obligatoires, mouvements de titres. Rien dans le dépôt ne tient de compte
  titres.
- **Convention-cadre d'adhésion (janvier 2022)** : procédure d'adhésion, engagements des
  adhérents, règlement des différends. Texte de gouvernance, sans calcul ni donnée.
- **Convention n° 002 MTP/03/2023 de cotation des titres publics (mars 2023)** : cotations
  indicatives hebdomadaires, acheteur et vendeur, des adhérents (établissements de crédit et
  SGI) sur une sélection de titres benchmark in fine (art. 1 et 2, annexe 2) ; UMOA-Titres
  élimine les 10 % de cotations les plus hautes et les 10 % les plus basses, publie chaque
  vendredi les prix et rendements moyens (2.5 et 2.7) et en tire des courbes de taux
  indicatives, en complément des courbes fondées sur le marché primaire (art. 1 et 2.8). Les
  méthodes de cotation renvoient à la Convention du marché secondaire (2.3). Le dépôt ne
  collecte ni ces cotations, ni ces prix et rendements moyens, ni la liste des titres
  benchmark ; rien ne vérifie non plus de quelles cotations sont tirées les courbes publiées
  dans `courbes-taux.json`. Les points benchmark de l'annexe 2 (1, 3, 6 et 12 mois ; 3, 5, 7,
  10 et 15 ans) ne sont pas ceux de l'indice de `scripts/construire_benchmark.py`, qui est un
  indice de référence pour fonds, sans lien avec cette convention.
- Dans le recueil, les autres textes reproduits (Instruction n° 004/03/2011 sur le marché
  secondaire des bons de la BCEAO, Règlement n° 07/2013 et Instruction n° 03-09-2013 sur la
  pension livrée, Décision n° 397/12/2010) ne sont pas non plus appliqués par le code.
