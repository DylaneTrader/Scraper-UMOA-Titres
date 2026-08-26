# Limites de la méthodologie de construction du benchmark obligataire

**Document de référence :** Mode Opératoire de construction des indices (benchmark), CGF GESTION, 10/05/2024

**Objet :** Points critiques identifiés dans la construction de l'indice de référence « Obligations »

---

## 1. Pondération équipondérée (1/N) de l'indice obligataire coté

L'indice obligataire coté attribue le même poids (1/N) à chaque ligne obligataire, indépendamment de son encours en circulation ou de sa liquidité.

**Problème :** cette pondération contredit le critère d'investissabilité posé dans le préambule du document. Un portefeuille réel ne peut pas répliquer une structure équipondérée à coût nul, les lignes de faible encours étant plus coûteuses à négocier (spread bid-ask réduit, profondeur de marché limitée) que les lignes massivement détenues. Cette approche introduit également une incohérence méthodologique avec l'indice « Action » (BRVM Composite), lequel est pondéré par capitalisation.

**Piste d'amélioration :** pondérer l'indice coté par l'encours en circulation de chaque ligne plutôt que de manière équipondérée.

---

## 2. Absence de composante prix dans l'indice obligataire non coté

Le rendement de l'indice non coté est calculé uniquement au premier jour ouvré du mois ($R_{nc}(j^*)$), à partir du seul incrément de coupon couru. Pour tout autre jour du mois :

$$R_{nc}(j) = R_{nc}(j^*)$$

**Problème :** cette formulation ne comporte aucun effet prix ($r_p$), contrairement à l'indice coté qui combine rendement prix et rendement en intérêt. En conséquence :

- entre deux dates de rééquilibrage, l'indice se comporte comme un instrument à taux fixe sans risque de duration (carry pur) ;
- toute variation des taux d'intérêt sur le marché primaire pendant le mois n'est répercutée qu'au reset mensuel suivant, sous forme d'un saut discret plutôt que d'une dérive continue ;
- le profil de volatilité de l'indice devient un « escalier » : quasi nul en intra-mois, puis un saut le jour du reset.

**Conséquence pratique :** toute mesure de risque dérivée de cet indice (tracking error, duration implicite, DV01 de référence) est structurellement biaisée. Le risque de taux réel est sous-estimé la majeure partie du mois et surestimé artificiellement le jour du reset.

**Piste d'amélioration :** intégrer un effet prix approximatif dans l'indice non coté, par exemple via une estimation de variation de valeur actualisée liée à la variation du rendement moyen pondéré des adjudications entre deux resets.

---

## 3. Granularité insuffisante du dernier bucket de maturité

Le découpage en classes de maturité est fin jusqu'à 7 ans (par tranches de 3 mois), mais un seul bucket regroupe les maturités de 7 à 15 ans.

**Problème :** des obligations à 8 ans et à 15 ans, dont la sensibilité aux taux (duration modifiée) diffère significativement, se voient attribuer le même taux de référence. Cette approximation grossière peut biaiser fortement le rendement de référence pour les fonds détenant des lignes longues (par exemple FCP IFC-BOAD, exposé à 100% à l'indice obligataire).

**Piste d'amélioration :** affiner le découpage au-delà de 7 ans, par exemple par tranches d'un an jusqu'à 15 ans.

---

## 4. Pondération fixe coté/non coté (30%/70%) identique pour tous les fonds

La pondération $w_c = 30\%$ et $w_{nc} = 70\%$ est appliquée uniformément à l'ensemble des FCP, indépendamment de leur exposition réelle entre marché coté et marché de gré à gré.

**Problème :** cette approche viole le troisième critère de validité cité dans le préambule, la cohérence par rapport au style de gestion. Un fonds dont l'allocation réelle diffère significativement de 30%/70% sera comparé à un indice structurellement décorrélé de sa composition, générant une tracking error indépendante de la performance réelle du gérant.

**Piste d'amélioration :** définir $w_c$ et $w_{nc}$ par fonds, en fonction de son allocation stratégique cible entre titres cotés et non cotés, à l'image de ce qui est fait pour la pondération action/obligation ($\alpha_F$).

---

## 5. Absence de traitement explicite du roulement des lignes dans l'indice coté

Le document indique que le rééquilibrage journalier permet l'entrée de nouvelles lignes obligataires et la sortie des lignes arrivées à maturité ou remboursées par anticipation, sans préciser la méthode de chaînage utilisée lors d'un changement du nombre de lignes (N).

**Problème :** sans mécanisme d'ajustement explicite (diviseur d'indice, facteur de continuité), un changement de N modifie mécaniquement le poids 1/N de toutes les autres lignes le même jour, ce qui peut introduire un saut de rendement non économique à chaque entrée ou sortie de ligne.

**Piste d'amélioration :** formaliser une méthode de chaînage (diviseur d'indice ajusté) garantissant la continuité de la valeur de l'indice lors des changements de composition.

---

## Synthèse

| # | Limite | Impact principal |
|---|---|---|
| 1 | Équipondération de l'indice coté | Non-investissabilité, incohérence avec le BRVMC |
| 2 | Absence d'effet prix dans l'indice non coté | Biais des mesures de risque de taux |
| 3 | Granularité insuffisante au-delà de 7 ans | Sous-estimation du risque de duration longue |
| 4 | Pondération 30/70 fixe pour tous les fonds | Tracking error non liée à la performance du gérant |
| 5 | Absence de méthode de chaînage explicite | Sauts de rendement non économiques |

Les limites 2 et 4 apparaissent comme les plus significatives : la première fausse structurellement toute mesure de risque de taux dérivée du benchmark, la seconde introduit une tracking error indépendante de la qualité de gestion.
