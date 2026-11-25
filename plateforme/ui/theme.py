# -*- coding: utf-8 -*-
"""Thème : couleurs par rôle, en clair et en sombre, et feuille de style de l'application.

Trois familles de couleurs, qui ne se mélangent jamais :

  * **identité** : huit teintes pour les huit émetteurs, dans un ordre fixe. Un pays garde sa
    couleur sur toutes les pages, quel que soit le filtre. L'ordre des teintes n'est pas
    décoratif : c'est lui qui garantit que deux séries voisines restent distinctes pour un
    lecteur daltonien (palette contrôlée dans les deux modes, sur les fonds de carte ci-dessous) ;
  * **polarité** : bleu pour une baisse de taux, rouge pour une hausse, gris neutre au milieu.
    Une hausse de taux n'est ni bonne ni mauvaise en soi, la couleur dit seulement le sens ;
  * **état** : bon, attention, sérieux, critique, réservés aux gains et pertes, aux limites et
    aux signaux, toujours accompagnés d'une icône et d'un mot.

Streamlit n'expose pas ses couleurs en variables CSS : le mode actif est lu côté Python et la
feuille de style est émise avec les bonnes valeurs à chaque exécution.
"""
from __future__ import annotations

import streamlit as st

from .. import charte, config

POLICE = ("Inter, 'Segoe UI', system-ui, -apple-system, 'Helvetica Neue', Arial, sans-serif")
POLICE_TITRES = "Cambria, Caladea, 'Times New Roman', Georgia, serif"

JETONS, _TEINTES = charte.JETONS, charte.TEINTES
melanger, encre_sur, _rvb = charte.melanger, charte.encre_sur, charte._rvb


def mode() -> str:
    """« light » ou « dark », selon le thème affiché par le navigateur."""
    try:
        actif = st.context.theme.type
    except Exception:
        actif = None
    return actif if actif in JETONS else "light"


def jetons() -> dict:
    return JETONS[mode()]


def couleurs_pays() -> dict[str, str]:
    return dict(zip(config.PAYS, _TEINTES[mode()]))


def couleur_pays(pays: str) -> str:
    return couleurs_pays().get(pays, jetons()["attenue"])


def teintes() -> list[str]:
    """Palette catégorielle dans l'ordre : à n'attribuer qu'en séquence, sans jamais cycler."""
    return list(_TEINTES[mode()])


def couleur_polarite(valeur: float, amplitude: float) -> str:
    """Couleur d'une variation : bleu si négative, rouge si positive, d'autant plus soutenue
    qu'elle approche `amplitude`."""
    j = jetons()
    if valeur != valeur or not amplitude:  # NaN
        return j["surface"]
    part = min(abs(valeur) / amplitude, 1.0)
    return melanger(j["neutre"], j["hausse"] if valeur > 0 else j["baisse"], part)


def couleur_sequentielle(valeur: float, minimum: float, maximum: float) -> str:
    """Couleur d'une grandeur : une seule teinte, d'autant plus soutenue que la valeur est haute."""
    j = jetons()
    if valeur != valeur or maximum <= minimum:
        return j["surface"]
    rampe = j["sequentiel"]
    position = min(max((valeur - minimum) / (maximum - minimum), 0.0), 1.0) * (len(rampe) - 1)
    bas = int(position)
    haut = min(bas + 1, len(rampe) - 1)
    return melanger(rampe[bas], rampe[haut], position - bas)


def feuille_de_style() -> str:
    j = jetons()
    return f"""
<style>
:root {{
  --fond: {j['fond']}; --surface: {j['surface']}; --surface2: {j['surface2']};
  --encre: {j['encre']}; --encre2: {j['encre2']}; --discret: {j['discret']};
  --trait: {j['trait']}; --axe: {j['axe']}; --primaire: {j['primaire']};
  --primaire-fond: {j['primaire_fond']};
  --bon: {j['bon']}; --attention: {j['attention']}; --serieux: {j['serieux']};
  --critique: {j['critique']}; --texte-bon: {j['texte_bon']};
  --texte-critique: {j['texte_critique']};
  --police-titres: {POLICE_TITRES};
}}

/* Cadre général : contenu plus large et moins de blanc perdu en tête de page. */
[data-testid="stMainBlockContainer"] {{ padding: 2.4rem 2.5rem 3rem; max-width: 1560px; }}
h1, h2, h3 {{ letter-spacing: -.012em; }}
h3 {{ font-size: 1.2rem !important; }}

/* En-tête de page */
.entete {{ display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-end;
  gap: .75rem 1.5rem; margin: 0 0 1rem; padding-bottom: .9rem;
  border-bottom: 1px solid var(--trait); }}
.entete .surtitre {{ font-size: .72rem; font-weight: 600; letter-spacing: .09em;
  text-transform: uppercase; color: var(--primaire); }}
.entete h1 {{ font-family: var(--police-titres); font-size: 2.05rem; font-weight: 700;
  line-height: 1.12; margin: .1rem 0 .25rem; padding: 0; color: var(--encre); }}
.entete .chapeau {{ margin: 0; max-width: 62rem; color: var(--encre2); font-size: .95rem;
  line-height: 1.45; }}
.pastilles {{ display: flex; flex-wrap: wrap; gap: .375rem; }}
.pastille {{ display: inline-flex; align-items: center; gap: .35rem; padding: .2rem .6rem;
  border: 1px solid var(--trait); border-radius: 999px; background: var(--surface);
  font-size: .78rem; color: var(--encre2); white-space: nowrap;
  font-variant-numeric: tabular-nums; }}
.pastille b {{ font-weight: 600; color: var(--encre); }}
.pastille .point {{ width: .45rem; height: .45rem; border-radius: 50%; background: var(--bon); }}
.pastille.retard .point {{ background: var(--attention); }}

/* Indicateurs de tête */
.kpis {{ display: grid; grid-template-columns: repeat(var(--n, 6), minmax(0, 1fr));
  gap: .75rem; margin: 0 0 1rem; }}
@media (max-width: 1180px) {{ .kpis {{ grid-template-columns: repeat(3, minmax(0, 1fr)); }} }}
.kpi {{ display: flex; flex-direction: column; gap: .15rem; min-width: 0;
  padding: .8rem .95rem .75rem; border: 1px solid var(--trait); border-radius: .6rem;
  background: var(--surface); }}
.kpi-libelle {{ font-size: .8rem; color: var(--encre2); line-height: 1.25; }}
.kpi-valeur {{ font-size: 1.55rem; font-weight: 600; line-height: 1.2; color: var(--encre);
  white-space: nowrap; letter-spacing: -.01em; }}
.kpi-valeur small {{ font-size: .85rem; font-weight: 500; color: var(--encre2); }}
.kpi-delta {{ font-size: .8rem; color: var(--encre2); font-variant-numeric: tabular-nums; }}
.kpi-delta b {{ font-weight: 600; color: var(--encre); }}
.kpi-delta.bon b {{ color: var(--texte-bon); }}
.kpi-delta.mauvais b {{ color: var(--texte-critique); }}
.kpi-note {{ font-size: .74rem; color: var(--discret); line-height: 1.3; }}
.kpi svg {{ display: block; width: 100%; height: 30px; margin-top: .3rem; }}
.kpi-fourchette {{ margin-top: auto; padding-top: .45rem; }}
.kpi-fourchette .barre {{ position: relative; height: 4px; border-radius: 2px;
  background: var(--trait); margin: 0 4px; }}
.kpi-fourchette .barre i {{ position: absolute; top: 50%; width: 9px; height: 9px;
  margin: -4.5px 0 0 -4.5px; border-radius: 50%; background: var(--primaire);
  border: 2px solid var(--surface); box-sizing: content-box; }}
.kpi-fourchette .bornes {{ display: flex; justify-content: space-between; gap: .4rem;
  margin-top: .3rem; font-size: .7rem; color: var(--discret);
  font-variant-numeric: tabular-nums; white-space: nowrap; }}

/* Cartes : conteneurs bordés créés par composants.carte() */
[class*="st-key-carte_"] {{ background: var(--surface); border-color: var(--trait) !important;
  border-radius: .7rem !important; }}
.carte-titre {{ font-family: var(--police-titres); font-size: 1.12rem; font-weight: 700;
  line-height: 1.25; color: var(--encre); margin: 0; }}
.carte-sous-titre {{ font-size: .82rem; color: var(--encre2); margin: .1rem 0 0;
  line-height: 1.35; }}

/* Lecture : la phrase qui dit ce que montre le graphique */
.lecture {{ margin: .35rem 0 .2rem; padding: .6rem .8rem; border-left: 3px solid var(--primaire);
  border-radius: 0 .4rem .4rem 0; background: var(--primaire-fond); color: var(--encre);
  font-size: .9rem; line-height: 1.5; }}
.lecture b.etiquette {{ display: inline-block; margin-right: .4rem; font-size: .7rem;
  font-weight: 700; letter-spacing: .08em; text-transform: uppercase; color: var(--primaire); }}
.note {{ font-size: .8rem; color: var(--discret); line-height: 1.45; margin: .25rem 0; }}

/* États : icône, mot, jamais la couleur seule */
.etat {{ display: inline-flex; align-items: center; gap: .3rem; padding: .08rem .5rem .08rem .35rem;
  border-radius: 999px; font-size: .76rem; font-weight: 600; white-space: nowrap;
  color: var(--encre); border: 1px solid transparent; }}
.etat svg {{ width: .95rem; height: .95rem; flex: none; }}
.etat.bon {{ background: color-mix(in srgb, var(--bon) 16%, transparent);
  border-color: color-mix(in srgb, var(--bon) 45%, transparent); }}
.etat.bon svg {{ color: var(--bon); }}
.etat.attention {{ background: color-mix(in srgb, var(--attention) 22%, transparent);
  border-color: color-mix(in srgb, var(--attention) 60%, transparent); }}
.etat.attention svg {{ color: #B87900; }}
.etat.critique {{ background: color-mix(in srgb, var(--critique) 16%, transparent);
  border-color: color-mix(in srgb, var(--critique) 50%, transparent); }}
.etat.critique svg {{ color: var(--critique); }}
.etat.info {{ background: var(--primaire-fond);
  border-color: color-mix(in srgb, var(--primaire) 35%, transparent); }}
.etat.info svg {{ color: var(--primaire); }}

/* Signaux */
.signaux {{ display: flex; flex-direction: column; }}
.signal {{ display: grid; grid-template-columns: auto minmax(0, 1fr); gap: .15rem .7rem;
  padding: .6rem 0; border-bottom: 1px solid var(--trait); }}
.signal:last-child {{ border-bottom: 0; }}
.signal .tete {{ grid-column: 2; font-weight: 600; font-size: .9rem; line-height: 1.35;
  color: var(--encre); }}
.signal .corps {{ grid-column: 2; font-size: .82rem; line-height: 1.45; color: var(--encre2); }}
.signal .domaine {{ font-size: .7rem; font-weight: 600; letter-spacing: .06em;
  text-transform: uppercase; color: var(--discret); margin-left: .5rem; }}

/* Listes de faits */
.faits {{ margin: 0; padding: 0; list-style: none; }}
.faits li {{ position: relative; padding: .5rem 0 .5rem 1.05rem; font-size: .92rem;
  line-height: 1.5; color: var(--encre); border-bottom: 1px solid var(--trait); }}
.faits li:last-child {{ border-bottom: 0; }}
.faits li::before {{ content: ""; position: absolute; left: 0; top: 1.02rem; width: .4rem;
  height: .4rem; border-radius: 50%; background: var(--primaire); }}

/* Tableaux composés à la main : carte des taux, listes chiffrées */
.cadre-table {{ overflow-x: auto; }}
table.grille {{ width: 100%; border-collapse: separate; border-spacing: 2px; font-size: .86rem;
  font-variant-numeric: tabular-nums; }}
table.grille th {{ padding: .3rem .5rem; font-size: .76rem; font-weight: 600; color: var(--encre2);
  text-align: right; white-space: nowrap; border: 0; background: transparent; }}
table.grille th:first-child, table.grille td:first-child {{ text-align: left; }}
table.grille td {{ padding: .42rem .55rem; text-align: right; white-space: nowrap; border: 0;
  border-radius: .25rem; }}
table.grille td.nom {{ font-weight: 600; color: var(--encre); background: transparent;
  padding-left: 0; }}
table.grille td.vide {{ color: var(--discret); background: transparent; }}
table.grille td small {{ display: block; font-size: .7rem; opacity: .8; }}
table.liste {{ width: 100%; border-collapse: collapse; font-size: .86rem;
  font-variant-numeric: tabular-nums; }}
table.liste th {{ padding: .4rem .5rem; font-size: .76rem; font-weight: 600; color: var(--encre2);
  text-align: right; white-space: nowrap; border: 0; border-bottom: 1px solid var(--axe); }}
table.liste td {{ padding: .45rem .5rem; text-align: right; white-space: nowrap; border: 0;
  border-bottom: 1px solid var(--trait); color: var(--encre); }}
table.liste th.g, table.liste td.g {{ text-align: left; }}
table.liste td.fort {{ font-weight: 600; }}
table.liste tr:last-child td {{ border-bottom: 0; }}
table.liste td .puce {{ display: inline-block; width: .6rem; height: .6rem; border-radius: 2px;
  margin-right: .45rem; vertical-align: baseline; }}

/* Jauges : une part face à sa limite */
.jauge {{ display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: .1rem .75rem;
  padding: .45rem 0; }}
.jauge .nom {{ font-size: .86rem; color: var(--encre); }}
.jauge .chiffre {{ font-size: .86rem; font-weight: 600; font-variant-numeric: tabular-nums;
  color: var(--encre); }}
.jauge .piste {{ grid-column: 1 / -1; position: relative; height: 8px; border-radius: 4px;
  background: color-mix(in srgb, var(--primaire) 16%, transparent); }}
.jauge .rempli {{ position: absolute; inset: 0 auto 0 0; border-radius: 4px;
  background: var(--primaire); }}
.jauge .repere {{ position: absolute; top: -3px; bottom: -3px; width: 2px; background: var(--encre); }}

/* Onglets : pastilles, l'onglet actif en bleu de la charte */
.stTabs [role="tablist"] {{ gap: 4px; padding: 4px; border-radius: 10px; overflow-x: auto;
  scrollbar-width: none; background: color-mix(in srgb, var(--discret) 16%, transparent); }}
.stTabs [role="tablist"]::-webkit-scrollbar {{ display: none; }}
.stTabs [role="tab"] {{ padding: 7px 14px; border-radius: 7px; white-space: nowrap;
  transition: background-color 120ms ease-out, color 120ms ease-out; }}
.stTabs [aria-selected="true"], .stTabs [aria-selected="true"]:hover {{
  background: var(--primaire) !important; color: #FFFFFF !important; }}
.stTabs [aria-selected="true"] p {{ color: #FFFFFF !important; }}
.stTabs [role="tab"] .react-aria-SelectionIndicator, .stTabs [data-baseweb="tab-highlight"],
.stTabs [data-baseweb="tab-border"] {{ display: none; }}
@media (hover: hover) and (pointer: fine) {{
  .stTabs [role="tab"]:not([aria-selected="true"]):hover {{
    background: color-mix(in srgb, var(--discret) 18%, transparent); }}
}}

/* Barre latérale */
[data-testid="stSidebar"] .bloc-lateral {{ margin: .25rem 0 0; padding: .7rem .8rem;
  border: 1px solid rgba(185, 204, 254, .18); border-radius: .5rem;
  background: rgba(255, 255, 255, .04); font-size: .78rem; line-height: 1.5; color: #B9C6D2; }}
[data-testid="stSidebar"] .bloc-lateral b {{ display: block; color: #F2F5FF; font-weight: 600;
  font-size: .8rem; }}
[data-testid="stSidebar"] .bloc-lateral .ligne {{ display: flex; justify-content: space-between;
  gap: .5rem; font-variant-numeric: tabular-nums; }}
[data-testid="stSidebar"] .bloc-lateral .surtitre {{ font-size: .66rem; font-weight: 600;
  letter-spacing: .09em; text-transform: uppercase; color: #8496A3; margin-bottom: .25rem; }}
.pied {{ margin-top: 2.5rem; padding-top: .9rem; border-top: 1px solid var(--trait);
  font-size: .76rem; color: var(--discret); line-height: 1.5; }}

@media (max-width: 640px) {{
  [data-testid="stMainBlockContainer"] {{ padding: 3.2rem 1rem 2.5rem; }}
  .entete h1 {{ font-size: 1.6rem; }}
  .kpis {{ grid-template-columns: repeat(2, minmax(0, 1fr)); gap: .5rem; }}
  .kpi {{ padding: .6rem .7rem; }}
  .kpi-valeur {{ font-size: 1.2rem; }}
  .stTabs [role="tab"] {{ min-height: 44px; padding: 8px 12px; }}
}}
</style>
"""


def installer() -> None:
    """Émet la feuille de style du mode actif. À appeler une fois par exécution."""
    st.markdown(feuille_de_style(), unsafe_allow_html=True)
