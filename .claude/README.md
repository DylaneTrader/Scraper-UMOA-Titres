# Skills et agent Claude Code

| Élément | Rôle |
|---|---|
| `skills/umoa-donnees/` | Socle : ce que contient `data/`, lecture par `traitements/` et `scripts/finance.py`, conventions (taux en décimal, montant annoncé d'une émission simultanée, Exact/Exact pour les OAT, coupons annuels, date de référence) |
| `skills/umoa-qualite-donnees/` | Contrôle de qualité sans réseau : fraîcheur, structure, doublons, taux, primaire, cotations BRVM, benchmark, journal des collectes |
| `agents/silent-failure-hunter.md` | Relecture du code à la recherche des erreurs avalées sans bruit |

Les skills lisent `data/` de ce dépôt et n'y écrivent jamais. Les skills quant de la BRVM
(actions) sont dans `DylaneTrader/Scraper-BRVM` ; celles de la recherche dans
`DylaneTrader/BRVM-Recherche`.
