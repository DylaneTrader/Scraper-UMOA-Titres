# -*- coding: utf-8 -*-
"""Onglet « Calendrier » du simulateur : quand, qui et combien pour les prochaines adjudications.

Toute la logique vient de `traitements/calendrier.py` ; ce module ne fait que la mettre en page.
Le texte provient de fichiers collectés sur le web : il est échappé avant d'entrer dans le HTML.
"""
from __future__ import annotations

import importlib
from datetime import date
from html import escape

import pandas as pd
import streamlit as st

from traitements import aide_prix, calendrier, chargement

# Même raison que dans simulateur.py : Streamlit Cloud ne recharge pas seul traitements/.
aide_prix = importlib.reload(aide_prix)
calendrier = importlib.reload(calendrier)

fr = aide_prix.fr

VUE_AGENDA, VUE_MOIS, VUE_RESULTATS = "Agenda", "Mois", "Résultats récents"
HORIZONS = {"2 semaines": 14, "1 mois": 31, "Tout": None}
RESULTATS_AFFICHES = 20

# Pas d'animation d'entrée : on revient souvent sur cet onglet, elle ne ferait que le ralentir.
# Seuls répondent le survol, réservé aux vrais pointeurs, et la pression sur une pastille.
STYLE = """<style>
.st-key-carte_calendrier { padding: .875rem 1rem .75rem; border-radius: .5rem;
  border: 1px solid rgba(128, 128, 128, .28); background: rgba(128, 128, 128, .08); }
.cal-mois-titre { display: flex; justify-content: space-between; align-items: baseline; gap: 1rem;
  padding-bottom: .375rem; margin-top: 1.25rem; border-bottom: 1px solid rgba(128, 128, 128, .28); }
.cal-mois-titre:first-child { margin-top: 0; }
.cal-mois-titre b { font-size: 1.0625rem; font-weight: 600; }
.cal-mois-titre span { font-size: .8125rem; opacity: .7; font-variant-numeric: tabular-nums;
  white-space: nowrap; }
a.cal-ligne, a.cal-ligne:hover { color: inherit; text-decoration: none; }
.cal-ligne { display: grid; grid-template-columns: 3rem minmax(0, 1fr) auto; gap: .75rem;
  align-items: center; padding: .5rem .5rem; border-bottom: 1px solid rgba(128, 128, 128, .14);
  transition: background-color 120ms ease; }
.cal-ligne:focus-visible, .cal-pastille:focus-visible { outline: 2px solid #2E7DD7;
  outline-offset: -2px; border-radius: .25rem; }
.cal-ligne.aujourdhui { box-shadow: inset 3px 0 0 #2E7DD7; }
.cal-date { text-align: center; line-height: 1.1; }
.cal-date b { display: block; font-size: 1.25rem; font-weight: 600;
  font-variant-numeric: tabular-nums; }
.cal-date span { font-size: .75rem; opacity: .7; }
.cal-corps b { display: block; font-weight: 600; }
.cal-corps span { font-size: .8125rem; opacity: .7; }
.cal-montant { text-align: right; white-space: nowrap; line-height: 1.3; }
.cal-montant b { display: block; font-weight: 600; font-variant-numeric: tabular-nums; }
.cal-etat { display: inline-block; font-size: .6875rem; padding: 0 .375rem; border-radius: .25rem;
  border: 1px solid rgba(128, 128, 128, .4); }
.cal-etat.annoncee { background: rgba(46, 125, 215, .2); border-color: rgba(46, 125, 215, .7); }
.cal-grille { display: grid; gap: 2px; grid-template-columns: repeat(var(--colonnes), minmax(0, 1fr)); }
.cal-entete { font-size: .75rem; opacity: .7; text-align: center; padding: .375rem 0 .25rem; }
.cal-case { min-height: 4.25rem; padding: .25rem .3125rem; border-radius: .25rem;
  background: rgba(128, 128, 128, .07); font-size: .75rem; }
.cal-case.vide { background: transparent; }
.cal-case.aujourdhui { box-shadow: inset 0 0 0 2px #2E7DD7; }
.cal-case .jour { display: block; opacity: .7; font-variant-numeric: tabular-nums; }
a.cal-pastille, a.cal-pastille:hover { color: inherit; text-decoration: none; }
.cal-pastille { display: flex; justify-content: space-between; gap: .25rem; margin-top: 2px;
  padding: 0 .25rem; border-radius: .1875rem; border: 1px solid rgba(128, 128, 128, .4);
  white-space: nowrap; font-variant-numeric: tabular-nums;
  transition: background-color 120ms ease, transform 100ms ease-out; }
.cal-pastille.annoncee { background: rgba(46, 125, 215, .2); border-color: rgba(46, 125, 215, .7); }
.cal-pastille:active { transform: scale(.97); }
.cal-barre { padding: .375rem 0; }
.cal-barre:last-child { padding-bottom: 1rem; }
.cal-barre div:first-child { display: flex; justify-content: space-between; gap: .75rem;
  font-size: .875rem; }
.cal-barre b { font-weight: 600; font-variant-numeric: tabular-nums; white-space: nowrap; }
.cal-barre i { display: block; height: 8px; margin-top: .1875rem; background: #2E7DD7;
  border-radius: 0 4px 4px 0; }
.cal-cadre { overflow-x: auto; }
.cal-table { width: 100%; border-collapse: collapse; font-size: .875rem;
  font-variant-numeric: tabular-nums; }
.cal-table th, .cal-table td { padding: .4375rem .5rem; text-align: right; white-space: nowrap;
  border: 0; border-bottom: 1px solid rgba(128, 128, 128, .14); }
.cal-table th { font-size: .8125rem; font-weight: 500; opacity: .7;
  border-bottom-color: rgba(128, 128, 128, .4); }
.cal-table th:nth-child(-n+2), .cal-table td:nth-child(-n+2) { text-align: left; }
@media (hover: hover) and (pointer: fine) {
  .cal-ligne:hover, .cal-pastille:hover { background-color: rgba(128, 128, 128, .12); }
  .cal-pastille.annoncee:hover { background-color: rgba(46, 125, 215, .32); }
}
@media (max-width: 640px) {
  .cal-case { min-height: 3.5rem; padding: .1875rem; }
  .cal-pastille { justify-content: center; }
  .cal-pastille .montant { display: none; }
}
</style>"""


@st.cache_data(show_spinner="Lecture du calendrier…", ttl=3600)
def _donnees(jour: str) -> tuple[pd.DataFrame, pd.Timestamp]:
    """Agenda du jour et dernière retouche de la source ; `jour` périme le cache à minuit."""
    evenements = calendrier.evenements()
    return calendrier.agenda(evenements), evenements["Dernière modification"].max()


@st.cache_data(show_spinner="Rapprochement avec les adjudications…", ttl=3600)
def _resultats(jour: str, pays: tuple[str, ...]) -> pd.DataFrame:
    """Les dernières séances passées (du plus récent au plus ancien) et leur résultat publié."""
    evenements = calendrier.evenements()
    passees = evenements[(evenements["Statut"] == "Passée") & evenements["Pays"].notna()]
    if pays:
        passees = passees[passees["Pays"].isin(pays)]
    return calendrier.rapprocher(passees.head(RESULTATS_AFFICHES))


def mds(x) -> str:
    """Montant en milliards, sans décimale superflue : 30, 7,5 ou 50,13."""
    if pd.isna(x):
        return "n.c."
    arrondi = round(float(x), 2)
    return fr(arrondi, 0 if arrondi == int(arrondi) else 1 if round(arrondi, 1) == arrondi else 2)


def _lien(evenement: pd.Series) -> str:
    """Adresse de la fiche, seulement si c'en est une : le fichier source n'est pas de confiance."""
    lien = evenement.get("Lien")
    return escape(lien, quote=True) if isinstance(lien, str) and lien.startswith("http") else ""


def _ouvrir(balise_classes: str, lien: str, titre: str = "") -> tuple[str, str]:
    """Balise ouvrante et fermante : un lien vers la fiche, ou un simple bloc faute d'adresse."""
    attribut = f' title="{escape(titre, quote=True)}"' if titre else ""
    if lien:
        return (f'<a class="{balise_classes}" href="{lien}" target="_blank" rel="noopener"{attribut}>',
                "</a>")
    return f'<div class="{balise_classes}"{attribut}>', "</div>"


def ligne_agenda(evenement: pd.Series) -> str:
    """Une séance : la date, qui émet et dans combien de temps, combien et à quel stade."""
    jour = evenement["Date"]
    annoncee = evenement["État attendu"] == calendrier.ETAT_ANNONCEE
    details = [calendrier.instrument_court(evenement["Instrument"]),
               calendrier.libelle_echeance(evenement["Jours restants"])]
    valeur = evenement.get("Date de valeur")
    if pd.notna(valeur):
        details.append(f"valeur le {valeur:%d/%m}")
    classes = "cal-ligne aujourdhui" if evenement["Jours restants"] <= 0 else "cal-ligne"
    debut, fin = _ouvrir(classes, _lien(evenement))
    pays = evenement["Pays"] if isinstance(evenement["Pays"], str) else "Émetteur non précisé"
    return (f'{debut}<div class="cal-date"><b>{jour.day}</b>'
            f'<span>{calendrier.JOURS_SEMAINE[jour.dayofweek][:3]}.</span></div>'
            f'<div class="cal-corps"><b>{escape(pays)}</b>'
            f'<span>{escape(" · ".join(details))}</span></div>'
            f'<div class="cal-montant"><b>{mds(evenement["Enveloppe (Mds FCFA)"])} Mds</b>'
            f'<span class="cal-etat{" annoncee" if annoncee else ""}">'
            f'{escape(evenement["État attendu"])}</span></div>{fin}')


def _titre_mois(mois: pd.Timestamp, seances: pd.DataFrame) -> str:
    n = len(seances)
    total = fr(seances["Enveloppe (Mds FCFA)"].sum(), 0)
    return (f'<div class="cal-mois-titre"><b>{calendrier.MOIS[mois.month - 1].capitalize()} '
            f'{mois.year}</b><span>{n} séance{"s" if n > 1 else ""} · {total} Mds FCFA</span></div>')


def html_agenda(a_venir: pd.DataFrame) -> str:
    blocs = []
    for mois, seances in a_venir.groupby("Mois", sort=True):
        blocs.append(_titre_mois(mois, seances))
        blocs.extend(ligne_agenda(e) for _, e in seances.iterrows())
    return "".join(blocs)


def html_mois(a_venir: pd.DataFrame, aujourdhui: pd.Timestamp) -> str:
    """Une grille par mois, en semaine seule tant qu'aucune séance ne tombe un week-end."""
    weekend = bool((a_venir["Date"].dt.dayofweek >= 5).any())
    noms = [j[:3].capitalize() for j in calendrier.JOURS_SEMAINE[:7 if weekend else 5]]
    blocs = []
    for mois, seances in a_venir.groupby("Mois", sort=True):
        blocs.append(_titre_mois(mois, seances))
        cases = "".join(f'<div class="cal-entete">{n}.</div>' for n in noms)
        for semaine in calendrier.semaines_du_mois(mois, weekend):
            for jour in semaine:
                if jour is None:
                    cases += '<div class="cal-case vide"></div>'
                    continue
                pastilles = ""
                for _, e in seances[seances["Date"] == jour].iterrows():
                    pays = e["Pays"] if isinstance(e["Pays"], str) else "?"
                    code = calendrier.CODES_PAYS.get(pays, "?")
                    annoncee = e["État attendu"] == calendrier.ETAT_ANNONCEE
                    debut, fin = _ouvrir(
                        f'cal-pastille{" annoncee" if annoncee else ""}', _lien(e),
                        f"{pays} : {mds(e['Enveloppe (Mds FCFA)'])} Mds FCFA, {e['État attendu']}")
                    pastilles += (f'{debut}<span>{escape(code)}</span><span class="montant">'
                                  f'{mds(e["Enveloppe (Mds FCFA)"])}</span>{fin}')
                classe = " aujourdhui" if jour == aujourdhui else ""
                cases += (f'<div class="cal-case{classe}"><span class="jour">{jour.day}</span>'
                          f'{pastilles}</div>')
        blocs.append(f'<div class="cal-grille" style="--colonnes:{len(noms)}">{cases}</div>')
    return "".join(blocs)


def html_barres(par_pays: pd.DataFrame) -> str:
    """Une seule série, une seule teinte : le pays et le montant sont écrits, la barre compare."""
    maximum = par_pays["Enveloppe"].max()
    lignes = []
    for _, ligne in par_pays.iterrows():
        n = int(ligne["Séances"])
        largeur = 100 * ligne["Enveloppe"] / maximum if maximum > 0 else 0
        titre = f'{ligne["Pays"]} : {n} séance{"s" if n > 1 else ""}, {mds(ligne["Enveloppe"])} Mds FCFA'
        lignes.append(f'<div class="cal-barre" title="{escape(titre, quote=True)}"><div>'
                      f'<span>{escape(ligne["Pays"])}</span><b>{fr(ligne["Enveloppe"], 0)}</b></div>'
                      f'<i style="width:{largeur:.1f}%"></i></div>')
    return "".join(lignes)


def _afficher_prochaine(carte, a_venir: pd.DataFrame) -> None:
    prochaine = a_venir.iloc[0]
    synthese = calendrier.synthese_agenda(a_venir)
    n = synthese["Séances"]
    annoncee = prochaine["État attendu"] == calendrier.ETAT_ANNONCEE
    delai = calendrier.libelle_echeance(prochaine["Jours restants"]).lower()
    pays = prochaine["Pays"] if isinstance(prochaine["Pays"], str) else "Émetteur non précisé"
    detail = (f'{calendrier.date_longue(prochaine["Date"]).capitalize()} · '
              f'{prochaine["État attendu"]} · {n} séance{"s" if n > 1 else ""} sur la période, '
              f'{fr(synthese["Enveloppe"], 0)} Mds FCFA cumulés, dont '
              f'{fr(synthese["Enveloppe annoncée"], 0)} annoncés')
    carte.markdown(
        f'<div class="resume"><div><span class="libelle">Prochaine séance, {escape(delai)}</span>'
        f'<span class="valeur">{escape(pays)}</span></div>'
        f'<div><span class="libelle">Enveloppe{"" if annoncee else " indicative"}</span>'
        f'<span class="valeur">{mds(prochaine["Enveloppe (Mds FCFA)"])} Mds FCFA</span></div></div>'
        f'<div class="resume-detail">{escape(detail)}</div>', unsafe_allow_html=True)


def html_resultats(passees: pd.DataFrame) -> str:
    """Tableau fait main : st.table impose son index et son alignement, pas adaptés au texte."""
    entetes = ["Date", "Émetteur", "Annoncé (Mds)", "Retenu (Mds)", "Couverture", "Rendement moyen"]
    lignes = []
    for _, s in passees.iterrows():
        couverture, rendement = s["Taux de couverture"], s["Rendement moyen pondéré"]
        cellules = [f'{s["Date"]:%d/%m/%Y}', s["Pays"], mds(s["Montant annoncé (Mds FCFA)"]),
                    mds(s["Montant retenu (Mds FCFA)"]),
                    "n.c." if pd.isna(couverture) else f"{fr(couverture)} x",
                    "n.c." if pd.isna(rendement) else f"{fr(rendement * 100)} %"]
        lignes.append("<tr>" + "".join(f"<td>{escape(str(c))}</td>" for c in cellules) + "</tr>")
    tete = "".join(f"<th>{e}</th>" for e in entetes)
    return (f'<div class="cal-cadre"><table class="cal-table"><thead><tr>{tete}</tr></thead>'
            f'<tbody>{"".join(lignes)}</tbody></table></div>')


def _afficher_resultats(pays: list[str], jour: str) -> None:
    passees = _resultats(jour, tuple(sorted(pays)))
    if passees.empty:
        st.info("Aucune séance récente pour ce pays.")
        return
    st.markdown(html_resultats(passees), unsafe_allow_html=True)
    st.caption(f"Les {len(passees)} dernières séances. n.c. : résultat non publié (séance reportée, "
               "annulée ou absente du fichier des adjudications).")


@st.fragment
def afficher() -> None:
    """L'onglet entier : un filtre ne recalcule que lui."""
    st.markdown(STYLE, unsafe_allow_html=True)
    aujourdhui = pd.Timestamp(date.today())
    jour = f"{aujourdhui:%Y-%m-%d}"
    tous, retouche = _donnees(jour)
    carte = st.container(key="carte_calendrier")

    c_vue, c_periode = st.columns(2)
    vue = c_vue.segmented_control("Affichage", [VUE_AGENDA, VUE_MOIS, VUE_RESULTATS],
                                  default=VUE_AGENDA, key="cal_vue") or VUE_AGENDA
    horizon = None
    if vue != VUE_RESULTATS:
        choix = c_periode.segmented_control("Période", list(HORIZONS), default="Tout",
                                            key="cal_horizon") or "Tout"
        horizon = HORIZONS[choix]
    pays = st.pills("Pays", list(chargement.PAYS_UEMOA), selection_mode="multi", key="cal_pays")

    a_venir = tous[tous["Pays"].isin(pays)] if pays else tous
    if horizon is not None:
        a_venir = a_venir[a_venir["Jours restants"] <= horizon]

    if a_venir.empty:
        carte.markdown('<div class="resume-detail">Aucune séance à venir pour cette sélection : '
                       'élargissez la période ou ajoutez un pays.</div>', unsafe_allow_html=True)
    else:
        _afficher_prochaine(carte, a_venir)

    if vue == VUE_RESULTATS:
        _afficher_resultats(pays, jour)
    elif not a_venir.empty:
        g, d = st.columns([5, 2], gap="large")
        with g:
            contenu = html_agenda(a_venir) if vue == VUE_AGENDA else html_mois(a_venir, aujourdhui)
            st.markdown(contenu, unsafe_allow_html=True)
        with d:
            st.markdown("##### Enveloppes par pays (Mds FCFA)")
            st.markdown(html_barres(calendrier.synthese_agenda(a_venir)["Par pays"]),
                        unsafe_allow_html=True)
            st.download_button(
                "Ajouter à mon agenda (.ics)", calendrier.ics(a_venir).encode("utf-8"),
                file_name=f"emissions_umoa_{aujourdhui:%Y%m%d}.ics", mime="text/calendar",
                on_click="ignore", key="cal_ics", width="stretch")

    st.caption(f"Source : calendrier UMOA-Titres et avis d'émission, fiche la plus récente modifiée "
               f"le {retouche:%d/%m/%Y}. Une séance « Annoncée » a son avis publié ; le montant d'une "
               "séance « Planifiée » vient du calendrier prévisionnel et peut changer.")
