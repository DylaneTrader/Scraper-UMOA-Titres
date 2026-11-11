# Cauris, centre d'analyse obligataire UMOA

Plateforme d'analyse du marché des titres publics de l'UMOA et des obligations cotées à la
BRVM, construite sur les données collectées par ce dépôt. Elle couvre la lecture du marché
(courbes, adjudications, échanges, émetteurs, titres, agenda, indice), la gestion d'un
portefeuille (valorisation, expositions, risque, limites, simulation d'ordres, attribution) et
la production de rapports (note quotidienne, revue hebdomadaire, rapport de risque, classeur
Excel).

Chaque graphique est accompagné d'une **lecture** : une phrase, tirée du calcul, qui dit ce que
montre la figure et à quoi la comparer. Chaque tableau se télécharge.

## Lancer l'application

```bash
pip install -r plateforme/requirements.txt
streamlit run plateforme/app.py
```

Le premier lancement prépare le référentiel, recalcule les rendements du marché secondaire et
valorise les titres vivants (une vingtaine de secondes). Les résultats sont gardés dans
`.cache/plateforme/` sous un nom qui change avec les données : les lancements suivants prennent
une seconde, et une actualisation des données n'est jamais masquée par un ancien résultat.

L'application suit le thème clair ou sombre du système et s'adapte au téléphone.

## Les pages

| Section | Page | Ce qu'on y trouve |
|---|---|---|
| Pilotage | Vue d'ensemble | Indicateurs de la semaine, carte des taux, faits marquants, signaux, adjudications, agenda, volumes, indice, portefeuille actif |
| Marchés | Courbes de taux | Courbes par émetteur, variations (1 semaine à 1 an), historique, position dans la fourchette de deux ans, écarts entre pays, pentes et courbure, facteurs (niveau, pente, courbure), courbe à terme, portage et roulement |
| | Marché primaire | Levées, demande et couverture, cumul annuel, grille des rendements servis, adjudications face à la courbe, prime à l'émission, dispersion des offres, résultats détaillés |
| | Marché secondaire | Volumes, rotation de l'encours, rendements recalculés face à la courbe, écart par émetteur, liquidité des titres, fiabilité des prix, transactions |
| | Valeur relative | Titres décotés et surcotés par rapport à leur émetteur, portage attendu par titre |
| | Émetteurs | Les huit Trésors côte à côte, puis le profil de l'un d'eux : échéancier de remboursement, courbe, coût de financement, demande, activité, prochaines séances |
| | Titres | Univers des titres vivants valorisés et fiche de chaque titre (sensibilité par maturité, historique des rendements traités, flux, adjudications, comparables) |
| | Calendrier | Agenda des adjudications, offre nette (émissions moins remboursements), capital à rembourser |
| | Indice obligataire | Indice coté, non coté et composite (part du coté réglable), performances, contributions, limites de construction |
| | Politique monétaire | Taux directeurs de la BCEAO depuis 2010, taux directeur face aux courbes, réaction des courbes aux décisions du Comité, impact estimé d'une décision sur un portefeuille |
| Portefeuille et risque | Portefeuille | Import ou saisie des positions, valorisation, expositions face à l'univers, flux à venir, limites de gestion |
| | Risque | Sensibilités par maturité et par émetteur, valeur en risque historique (1 semaine, 1 mois, 3 mois), tests de résistance et scénario composé, délai de cession, écart au marché |
| | Simulation d'ordres | Le prix proposé est-il dans le marché, le portefeuille avant et après l'ordre, contrôle des limites avant opération |
| | Attribution | Rendement décomposé en portage, roulement, mouvement de la zone et mouvement propre aux émetteurs, face à l'univers |
| Outils | Analyse d'horizon | Rendement d'un titre selon la durée de détention et la variation des taux, coussin, convexité, conserver ou vendre |
| | Calculateur BAT et OAT | Le simulateur d'origine du dépôt (`app/simulateur.py`), repris tel quel |
| | Rapports | Téléchargement des quatre rapports |
| Référence | Données et méthodes | Sources, conventions, règles des signaux, limites connues, glossaire |

## Le portefeuille

Un **portefeuille de démonstration** (fictif, 38 Mds FCFA sur 24 lignes) est chargé à
l'ouverture pour parcourir l'outil. Pour travailler sur le sien, page Portefeuille :

- importer un fichier CSV ou Excel avec les colonnes `ISIN` et `Nominal (FCFA)`, et si
  possible `Prix de revient (%)` et `Date d'achat` (le modèle se télécharge depuis la page) ;
- ou saisir et corriger les lignes dans le tableau, puis valider.

Le nominal est le **nominal résiduel** détenu, en FCFA. Les positions restent dans la session
du navigateur : les enregistrer en CSV pour les retrouver. Les limites de gestion se règlent
page Portefeuille, onglet Limites (défauts dans `config.py`).

## Politique monétaire

La page **Politique monétaire** (rubrique Marchés) s'appuie sur les décisions du Comité de
Politique Monétaire de la BCEAO, collectées par `scripts/scrape_politique_monetaire.py`
depuis la première réunion du Comité (septembre 2010). Les taux sont lus dans le texte de
chaque communiqué (`traitements/politique_monetaire.py`) ; un guichet de prêt marginal que
le communiqué ne cite pas est déduit de l'écart en vigueur, et signalé comme tel.

- **Historique des taux** : taux directeur et guichet de prêt marginal en escalier, à
  partir de leur date d'effet, et la liste des réunions avec un lien vers chaque communiqué.
- **Taux directeur et courbes** : taux moyens de la zone face au taux directeur, écart en
  points de base, rendements servis en adjudication (bons et obligations).
- **Réaction des courbes** : étude d'événements autour de chaque réunion (une, quatre et
  treize semaines), réunions de maintien comme témoin, et transmission par maturité
  (variation des courbes pour 100 pb de variation du taux directeur).
- **Impact sur un portefeuille** : une décision supposée du Comité est traduite en
  déformation de courbe par la transmission estimée, puis le portefeuille actif ou
  l'univers est revalorisé ligne à ligne, à comparer à une translation complète.

Le **bulletin mensuel des statistiques** de la BCEAO (`scripts/scrape_bulletin_statistiques.py`,
lu depuis 2018) complète ces décisions : dates d'effet officielles des modifications de taux
(elles priment sur celles des communiqués, l'écart est gardé), coefficients de réserves
obligatoires, taux moyen pondéré des adjudications de refinancement et inflation par pays.
La page en tire le taux directeur réel (taux directeur moins inflation de l'Union) ; la note
quotidienne, la revue hebdomadaire et le classeur reprennent le taux directeur, le taux réel
et, pour la revue, les dernières réunions et l'inflation par pays.

Limite : les courbes ne sont publiées que depuis 2019, ce qui laisse peu de décisions de
taux pour estimer la transmission ; elle donne un ordre de grandeur, et la page affiche
son écart-type.

## Les rapports

Depuis la page Rapports, ou en ligne de commande :

```bash
python -m plateforme.rapports --tout --sortie rapports/
python -m plateforme.rapports --risque --portefeuille positions.csv --nom "Fonds A"
python -m plateforme.rapports --tout --date 2025-06-13
```

**Rapports passés.** La page Rapports (choix « Rapports d'une date passée ») et l'option
`--date` reconstituent les rapports tels qu'ils se présentaient à une date antérieure : seules
les données connues ce jour-là sont lues (courbes publiées, adjudications et transactions
jusqu'à la date, agenda des séances suivantes, tombées, cotations BRVM et indice), l'univers
est revalorisé sur la dernière courbe publiée à cette date, et la valeur en risque ne rejoue
que les fenêtres déjà achevées. Deux limites, rappelées en tête des documents : les encours
des titres sont ceux d'aujourd'hui (la source n'en garde pas l'historique), et le rapport de
risque porte sur le portefeuille actif, sans les titres non encore émis à la date.

| Rapport | Contenu |
|---|---|
| Note quotidienne (PDF, 2 à 3 pages) | Chiffres clés, faits marquants, signaux, carte des taux, adjudications de la semaine, séances des 14 jours, mouvements de cours à la BRVM |
| Revue hebdomadaire (PDF, 5 pages environ) | Synthèse et signaux, courbes par émetteur, variations sur un mois, forme des courbes, marché primaire, marché secondaire, agenda et offre nette, indice |
| Rapport de risque (PDF, 5 pages environ) | Synthèse, limites, expositions, sensibilités, valeur en risque, tests de résistance, liquidité, attribution sur trois mois, positions |
| Classeur de données (Excel) | Une feuille par sujet, nombres bruts et formats natifs, portefeuille compris |

Le workflow GitHub Actions **Rapports** (`.github/workflows/rapports.yml`) les produit après
chaque actualisation réussie des données et les garde 90 jours dans l'onglet Actions
(rubrique Artifacts). Rien n'est commité : les rapports se régénèrent à volonté.

## Méthodes en bref

Le détail est page « Données et méthodes » de l'application.

- **Rendements recalculés.** Depuis 2024 la source publie le rendement des transactions
  arrondi au point entier ; il est recalculé à partir du prix et du coupon couru. Sur les OAT
  in fine de 2019 à 2023, quand le rendement publié était encore précis, le recalcul le
  retrouve à moins de 5 pb dans 97 % des cas.
- **Valorisation par modèle.** Chaque titre vivant est actualisé sur la courbe zéro-coupon de
  son émetteur, plus un écart : celui de sa dernière transaction fiable de moins de six mois,
  sinon l'écart médian de l'émetteur, sinon aucun. La source de l'écart est affichée.
- **Risque.** Sensibilités analytiques par taux clé ; valeur en risque par simulation
  historique (chaque variation de courbe observée depuis 2019 est appliquée au portefeuille
  d'aujourd'hui, revalorisé ligne à ligne) ; tests de résistance par revalorisation complète.
- **Attribution.** Le résultat du portefeuille tenu sans mouvement se décompose exactement en
  quatre effets obtenus par revalorisations successives.
- **Signaux.** Règles simples et affichées (variation de taux, couverture, prime à
  l'émission, volume, fraîcheur des sources). Ce sont des constats, pas des recommandations.

Limites principales : les courbes publiées restent inchangées d'une semaine à l'autre dans
36 % à 77 % des cas selon l'émetteur (risque sous-estimé aux horizons courts), les écarts des
titres à leur courbe sont tenus constants dans les scénarios, le risque de défaut n'est pas
mesuré, et les obligations cotées à la BRVM restent hors de l'univers valorisé.

## Réglages

`plateforme/config.py` réunit ce qui se discute : nom affiché, seuils des signaux, classes de
liquidité, fenêtres de valorisation, limites de gestion par défaut. Le nom se change aussi par
la variable d'environnement `PLATEFORME_NOM`.

## Architecture

```
plateforme/
├── app.py            # navigation, barre latérale, thème
├── config.py         # réglages
├── charte.py         # couleurs par rôle (clair, sombre), partagées avec les rapports
├── moteur/           # calculs, sans interface
│   ├── courbes_avancees.py  # historique indexé, variations, positions, écarts, ACP, terme, portage
│   ├── valorisation.py      # échéanciers en masse, prix, rendement, écart Z, sensibilités
│   ├── marche.py            # titres, transactions recalculées, liquidité, univers valorisé, adjudications
│   ├── portefeuille.py      # import, valorisation, expositions, flux, livre de risque, limites, ordres
│   ├── risque.py            # scénarios, simulation historique, valeur en risque, écart de suivi
│   ├── attribution.py       # portage, roulement, zone, émetteur
│   ├── signaux.py           # règles des signaux
│   ├── synthese.py          # contexte de marché commun à l'écran et aux rapports
│   ├── commentaires.py      # lectures en clair
│   ├── formats.py           # écriture française des nombres et des dates
│   └── cache.py             # mémoire disque des calculs longs
├── ui/               # thème, composants, graphiques, état de session
├── vues/             # une page par fichier
└── rapports/         # PDF (ReportLab, Matplotlib) et classeur Excel
```

Le moteur s'appuie sur `traitements/` (lecture de `data/_bi/`, référentiel, moteur obligataire)
sans le modifier, et n'écrit jamais dans `data/`.

## Tests

```bash
python -m pytest tests -q
```

`tests/test_plateforme_moteur.py` vérifie les calculs sur des jeux construits à la main
(équivalence avec le moteur obligataire, inversion prix et rendement, écart Z, sensibilités qui
somment à la duration, scénarios, valeur en risque, additivité de l'attribution) et des
propriétés sur les données du dépôt. `tests/test_plateforme_rapports.py` produit chaque
rapport et en contrôle le contenu et les propriétés.
