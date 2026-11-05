# -*- coding: utf-8 -*-
"""Simulateur d'intérêts et de rentabilité UMOA-Titres (BAT et OAT).

Seule source : `data/_bi/marche_secondaire.csv` (liste des titres, caractéristiques, transactions).
Lancer : `streamlit run app/simulateur.py` depuis la racine du dépôt.
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pandas as pd
import streamlit as st

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))
sys.path.insert(0, str(RACINE / "app"))

from traitements import aide_prix, calendrier, chargement, simulateur as sim  # noqa: E402

# Streamlit Cloud ne recharge que les modules du dossier de l'application (app/) après une mise à
# jour du dépôt : sans rechargement explicite, une version périmée de traitements/ resterait en
# mémoire jusqu'au redémarrage (AttributeError sur une fonction ajoutée). Cela se fait ici, à chaque
# exécution : un module importé une fois n'est plus réexécuté, et reload met à jour l'objet module
# que vue_calendrier partage.
import importlib  # noqa: E402

aide_prix = importlib.reload(aide_prix)
calendrier = importlib.reload(calendrier)
sim = importlib.reload(sim)

import vue_calendrier  # noqa: E402

st.set_page_config(page_title="Simulateur UMOA-Titres", page_icon="🧮", layout="wide")

# Ce que Streamlit ne sait pas faire seul : un résumé hiérarchisé, qui reste visible sur téléphone
# pendant la saisie, et des onglets assez larges pour le doigt.
st.markdown("""
<style>
/* Charte FinanceMatrix. Couleurs translucides ou valables sur les deux fonds : l'application suit
   le thème clair ou sombre du système. */
h1 { font-weight: 700 !important; line-height: 1.12 !important; letter-spacing: -.02em; }
h2, h3 { font-weight: 700 !important; line-height: 1.2 !important; letter-spacing: -.012em; }
.stTabs [role="tablist"] { gap: 4px; padding: 4px; border-radius: 10px; overflow-x: auto;
                           scrollbar-width: none; background: rgba(141, 146, 151, .18); }
.stTabs [role="tablist"]::-webkit-scrollbar { display: none; }
.stTabs [role="tab"] { padding: 8px 16px; border-radius: 7px; white-space: nowrap;
                       transition: background-color 120ms ease-out, color 120ms ease-out; }
.stTabs [aria-selected="true"], .stTabs [aria-selected="true"]:hover { background: #0C64CF !important;
                                                                       color: #FFFFFF !important; }
.stTabs [aria-selected="true"] p { color: #FFFFFF !important; }
.stTabs [role="tab"] .react-aria-SelectionIndicator, .stTabs [data-baseweb="tab-highlight"], .stTabs [data-baseweb="tab-border"] { display: none; }
.stButton > button, .stDownloadButton > button { font-weight: 600;
  transition: transform 100ms ease-out, background-color 120ms ease-out; }
.stButton > button:active, .stDownloadButton > button:active { transform: scale(.97); }
@media (hover: hover) and (pointer: fine) {
  .stTabs [role="tab"]:not([aria-selected="true"]):hover { background: rgba(141, 146, 151, .18); }
}
.resume { display: flex; flex-wrap: wrap; gap: .25rem 2.5rem; }
.resume .libelle { display: block; font-size: .875rem; opacity: .75; }
.resume .valeur { display: block; font-size: 2rem; font-weight: 600; line-height: 1.2;
                  white-space: nowrap; font-variant-numeric: tabular-nums;
                  letter-spacing: -.01em; }
.resume-detail { margin: .25rem 0 1rem; font-size: .875rem; opacity: .75;
                 font-variant-numeric: tabular-nums; }
.lignes { display: grid; grid-template-columns: 1fr auto; gap: .5rem 1rem; margin: 0; }
.lignes dt { font-size: .875rem; opacity: .75; font-weight: 400; padding: 0; }
.lignes dd { margin: 0; text-align: right; font-weight: 600; white-space: nowrap;
             font-variant-numeric: tabular-nums; }
[class*="st-key-resume_"] { padding: .875rem 1rem .75rem; border-radius: .5rem;
                            border: 1px solid rgba(141, 146, 151, .28);
                            background: rgba(141, 146, 151, .08); }
[data-testid="stTable"] td, [data-testid="stTable"] thead th:not(:first-child) {
  text-align: right !important; font-variant-numeric: tabular-nums; }
@media (max-width: 640px) {
  h1 { font-size: 1.75rem !important; }
  .stTabs [role="tablist"] { height: auto; }
  .stTabs [role="tab"] { flex: 1; height: auto; min-height: 44px; padding: 8px; justify-content: center; }
  [data-testid="stTable"] { overflow-x: auto; }
  [data-testid="stTable"] th, [data-testid="stTable"] td { white-space: nowrap; }
  [data-testid="stTable"] tbody th { white-space: normal; min-width: 9rem; }
  /* Collant sur l'enveloppe : le conteneur seul est prisonnier d'un parent de sa propre hauteur. */
  [data-testid="stLayoutWrapper"]:has(> [class*="st-key-resume_"]) { position: sticky; top: 3.75rem;
                                                                     z-index: 5; }
  /* Le fond suit le thème sans le connaître : matière floutée plutôt que couleur fixe. */
  [class*="st-key-resume_"] { padding: .625rem .75rem .5rem;
                              background: rgba(141, 146, 151, .2);
                              -webkit-backdrop-filter: blur(24px) saturate(160%);
                              backdrop-filter: blur(24px) saturate(160%);
                              box-shadow: 0 6px 12px -8px rgba(0, 0, 0, .5); }
  .resume { flex-wrap: nowrap; justify-content: space-between; gap: .75rem; }
  .resume .libelle, .resume-detail { font-size: .75rem; }
  .resume .valeur { font-size: 1.125rem; }
}
</style>
""", unsafe_allow_html=True)


@st.cache_data(show_spinner="Lecture du marché secondaire…", ttl=3600)
def _secondaire() -> pd.DataFrame:
    return chargement.marche_secondaire()


ECH = "Date d'échéance"
fr = aide_prix.fr


def _pct(x, d=3):
    return "n.d." if pd.isna(x) else f"{fr(x * 100, d)} %"


def _fcfa(x):
    return "n.d." if pd.isna(x) else f"{fr(x, 0)} FCFA"


def _table_chiffres(table: pd.DataFrame, sans_index: bool = False) -> None:
    """Petit tableau de nombres mis en forme en texte : st.table, seul à les aligner à droite."""
    st.table(table.style.hide(axis="index") if sans_index else table)


df = _secondaire()
date_donnees = df["Date de transaction"].max()

if st.session_state.pop("simulation_ajoutee", False):
    st.toast("Simulation enregistrée.")

st.title("Simulateur UMOA-Titres")
anciennete = (pd.Timestamp.today().normalize() - date_donnees).days
st.caption(f"Intérêts et rentabilité d'un placement. Données du marché secondaire au "
           f"**{date_donnees:%d/%m/%Y}** (il y a {anciennete} jours ; {fr(len(df), 0)} transactions "
           f"depuis {df['Date de transaction'].min():%Y}). Ces résultats sont des calculs, "
           "pas des conseils.")

onglet_bat, onglet_oat, onglet_calendrier = st.tabs(["Bons (BAT)", "Obligations (OAT)", "Calendrier"])


def _afficher_resume(zone, principaux: list[tuple[str, str]], detail: str) -> None:
    """Les deux chiffres qui répondent à la question, puis le reste sur une ligne."""
    blocs = "".join(f'<div><span class="libelle">{l}</span><span class="valeur">{v}</span></div>'
                    for l, v in principaux)
    zone.markdown(f'<div class="resume">{blocs}</div><div class="resume-detail">{detail}</div>',
                  unsafe_allow_html=True)


def _afficher_lignes(lignes: list[tuple[str, str]]) -> None:
    corps = "".join(f"<dt>{l}</dt><dd>{v}</dd>" for l, v in lignes)
    st.markdown(f'<dl class="lignes">{corps}</dl>', unsafe_allow_html=True)


def _choisir_titre(instrument: str, cle: str) -> tuple[pd.Series, date] | None:
    """Sélection d'un titre vivant et date de valeur ; les caractéristiques se remplissent seules."""
    date_valeur = st.date_input("Date de valeur", value=date.today(), format="DD/MM/YYYY",
                                key=f"dv_{cle}")
    transactions = df[df["Instrument"] == instrument]
    titres = transactions.sort_values("Date de transaction").groupby("ISIN").tail(1)
    titres = titres[titres["Date d'échéance"] > pd.Timestamp(date_valeur)]
    titres = titres.sort_values(["Émetteur", "Date d'échéance"])
    if titres.empty:
        st.warning("Aucun titre vivant à cette date de valeur : choisissez une date plus proche.")
        return None
    libelles = {r["ISIN"]: (f"{r['ISIN']} · {r['Émetteur']} · {r[ECH]:%d/%m/%Y}"
                            + (f" · {fr(r['Coupon'] * 100)} %" if instrument == "OAT" else ""))
                for _, r in titres.iterrows()}
    isins = list(libelles)
    isin = st.selectbox("Titre (ISIN · émetteur · échéance)", isins, format_func=libelles.get,
                        index=aide_prix.titre_par_defaut(transactions, isins, date_donnees),
                        key=f"isin_{cle}")
    return titres.set_index("ISIN").loc[isin], date_valeur


def _elargir_filtres(cle: str) -> None:
    st.session_state[f"j_{cle}"] = max(st.session_state[f"j_{cle}"], 365)
    st.session_state[f"e_{cle}"] = max(st.session_state[f"e_{cle}"], 2.0)
    st.session_state[f"t_{cle}"] = 1
    st.session_state[f"p_{cle}"] = False


def _aide(titre: pd.Series, maturite: float, cle: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Filtres d'aide au rendement exigé et statistiques des comparables."""
    st.subheader("Rendement de marché des titres comparables")
    c1, c2, c3, c4 = st.columns(4)
    jours = c1.number_input("Période glissante (jours)", 1, 3650, 30, key=f"j_{cle}")
    ecart = c2.number_input("Durée résiduelle ± (années)", 0.0, 20.0,
                            0.25 if maturite < 1 else 1.0, 0.25, key=f"e_{cle}")
    tmin = c3.number_input("Transactions minimum", 1, 50, 2, key=f"t_{cle}")
    meme_pays = c4.checkbox(f"Même émetteur ({titre['Émetteur']})", False, key=f"p_{cle}")
    bas, haut = max(maturite - ecart, 0.0), maturite + ecart
    comp = aide_prix.filtrer_comparables(df, date_donnees, jours, bas, haut, tmin,
                                         titre["Pays"] if meme_pays else None)
    comp = comp[comp["Instrument"] == titre["Instrument"]]
    st.caption(f"{len(comp)} observation(s) de {titre['Instrument']} entre le "
               f"{date_donnees - pd.Timedelta(days=int(jours)) + pd.Timedelta(days=1):%d/%m/%Y} et "
               f"le {date_donnees:%d/%m/%Y}, durée résiduelle de {fr(bas)} à {fr(haut)} ans, "
               f"au moins {tmin} transaction(s) par observation.")
    stats = aide_prix.statistiques(comp) if len(comp) else pd.DataFrame()
    if stats.empty:
        st.warning("Aucune observation ne passe ces filtres : interprétation et comparaison de "
                   "risque indisponibles.")
        st.button("Élargir les filtres", key=f"elargir_{cle}", on_click=_elargir_filtres,
                  args=(cle,))
    else:
        colonnes = ["Min", "Max", "Moyenne", "Moyenne pondérée (volume)", "Mode"]
        affiche = stats[colonnes].map(lambda v: _pct(v, 2))
        affiche["Observations"] = stats["Observations"].map(lambda v: fr(v, 0))
        affiche.index = ["Rendement moyen publié", "Rendement actuariel recalculé (YTM)",
                         "Prix moyen des comparables (pied de coupon)"]
        _table_chiffres(affiche)
        with st.expander("Transactions retenues"):
            detail = comp.sort_values("Date de transaction", ascending=False)
            table = pd.DataFrame({
                "Date de transaction": detail["Date de transaction"].dt.strftime("%d/%m/%Y"),
                "Émetteur": detail["Émetteur"], "ISIN": detail["ISIN"],
                "Coupon": detail["Coupon"].map(lambda v: _pct(v, 2)),
                "Échéance": detail[ECH].dt.strftime("%d/%m/%Y"),
                "Durée résiduelle (ans)": detail["Maturité résiduelle (années)"].map(fr),
                "Prix moyen": detail["Prix moyen"].map(lambda v: _pct(v, 2)),
                "Rendement moyen": detail["Rendement moyen"].map(lambda v: _pct(v, 2)),
                "Transactions": detail["Nombre de transactions"].map(lambda v: fr(v, 0)),
                "Volume nominal (FCFA)": detail["Volume nominal échangé"].map(lambda v: fr(v, 0)),
            })
            st.dataframe(table, width="stretch", hide_index=True)
    return comp, stats


def _reference(stats: pd.DataFrame, cle: str) -> tuple[float, str]:
    if stats.empty:
        return float("nan"), ""
    choix = st.radio("Rendement de marché de référence", ["Moyenne", "Mode",
                     "Moyenne pondérée (volume)", "Min", "Max"], horizontal=True, key=f"r_{cle}")
    return float(stats.loc["Rendement moyen", choix]), choix


def _interpretation(rendement, prix, rendement_ref, prix_ref, montant, comp, cle):
    lecture = aide_prix.interpreter(rendement, prix, rendement_ref, prix_ref, montant)
    if not lecture:  # l'absence de comparables est déjà signalée au-dessus
        return {}
    titre, note = aide_prix.lecture_prudente(lecture, len(comp),
                                             bool(st.session_state.get(f"p_{cle}")))
    st.subheader(titre)
    st.markdown(note)
    a, v = st.columns(2)
    # Cartes neutres : une couleur désignerait un bon et un mauvais côté de la même opération.
    with a.container(border=True):
        st.markdown(f"**Position acheteuse.** {lecture['Acheteur']}")
    with v.container(border=True):
        st.markdown(f"**Position vendeuse.** {lecture['Vendeur']}")
    st.caption(f"Rendement de référence : {_pct(rendement_ref, 2)}. Prix de ce titre à ce rendement : "
               f"{fr(prix_ref * 100, 4)} %. Ne le comparez pas au prix moyen du tableau, "
               "qui porte sur d'autres coupons et échéances.")
    return lecture


def _risque(titre_mesures: dict, comp: pd.DataFrame) -> None:
    """Paramètres de risque du titre face à ses comparables, avec interprétation."""
    if comp.empty:  # l'absence de comparables est déjà signalée au-dessus
        return
    st.subheader("Risque de taux face aux comparables")
    tableau, phrases = aide_prix.risque_relatif(titre_mesures, comp)
    affiche = tableau.map(fr)
    affiche["Rang centile du titre"] = tableau["Rang centile du titre"].map(lambda v: fr(v, 0))
    _table_chiffres(affiche)
    if tableau.isna().to_numpy().any():
        st.caption(f"n.d. : mesure non calculée. Le rendement par unité de duration n'a pas de sens "
                   f"sous une duration de {fr(aide_prix.DURATION_MIN)}.")
    for phrase in phrases:
        st.markdown(f"- {phrase}")


def _enregistrer(cle: str, ligne: dict, r_ref: float, base_ref: str, lecture: dict) -> None:
    """Bouton d'ajout de la simulation courante à la liste de la session."""
    if st.button("Enregistrer cette simulation", key=f"save_{cle}", type="primary"):
        st.session_state.setdefault("simulations", []).append({
            "Enregistrée le": pd.Timestamp.now().strftime("%d/%m/%Y %H:%M:%S"), **ligne,
            "Période glissante (j)": st.session_state.get(f"j_{cle}"),
            "Durée résiduelle ± (ans)": st.session_state.get(f"e_{cle}"),
            "Transactions minimum": st.session_state.get(f"t_{cle}"),
            "Même émetteur": st.session_state.get(f"p_{cle}"),
            "Référence de marché": base_ref, "Rendement de référence (%)": r_ref * 100,
            "Écart (pb)": lecture.get("Écart (pb)"), "Verdict": lecture.get("Verdict"),
            "Lecture acheteur": lecture.get("Acheteur"), "Lecture vendeur": lecture.get("Vendeur"),
            "Dernière séance des données": f"{date_donnees:%d/%m/%Y}",
        })
        st.session_state.pop("simulations_videes", None)
        st.session_state["simulation_ajoutee"] = True
        st.rerun()  # l'onglet est un fragment : la liste, hors fragment, doit se réafficher


# ---------------------------------------------------------------------------- BAT
LIBELLES_SAISIE_BAT = {aide_prix.SAISIE_BAT_RENDEMENT: "Taux de rendement (%)",
                       aide_prix.SAISIE_BAT_PRECOMPTE: "Taux précompté (%)",
                       aide_prix.SAISIE_BAT_PRIX: "Prix (% du nominal)"}


def _convertir_saisie_bat() -> None:
    """Changer de mode de saisie décrit la même opération : on convertit, on ne réinterprète pas."""
    dernier = st.session_state.get("dernier_bat")
    if dernier:
        st.session_state["v_bat"] = aide_prix.valeur_saisie_bat(
            st.session_state["s_bat"], dernier["prix"], dernier["t"]) * 100


@st.fragment
def _onglet_bat() -> None:
    resume = st.container(key="resume_bat")
    st.caption("Base Exact/360, taux précompté.")
    g, d = st.columns([3, 2], gap="large")
    with g:
        choix = _choisir_titre("BAT", "bat")
        if choix is None:
            return
        titre, dv = choix
        jours_res = (titre[ECH] - pd.Timestamp(dv)).days
        st.caption(f"Émetteur : {titre['Émetteur']} · échéance : {titre[ECH]:%d/%m/%Y}")
        c1, c2 = st.columns(2)
        nominal_u = c1.number_input("Valeur nominale unitaire (FCFA)", value=1_000_000,
                                    step=100_000, key="nu_bat")
        quantite = c2.number_input("Nombre de titres", 1, 1_000_000, 10, key="q_bat")
        saisie = st.radio("Je saisis", list(LIBELLES_SAISIE_BAT), horizontal=True, key="s_bat",
                          on_change=_convertir_saisie_bat)
        st.session_state.setdefault("v_bat", 6.0)
        valeur = st.number_input(LIBELLES_SAISIE_BAT[saisie], min_value=0.0, step=0.05,
                                 format="%.4f", key="v_bat") / 100
    t = jours_res / 360
    prix = aide_prix.prix_bat(saisie, valeur, t)
    rendement = (1 / prix - 1) / t if prix > 0 else float("nan")
    anomalie = aide_prix.anomalie_saisie(rendement, prix)
    if anomalie:
        resume.error(anomalie)
        return
    st.session_state["dernier_bat"] = {"prix": prix, "t": t}
    precompte = (1 - prix) / t
    nominal = nominal_u * quantite
    net, interets = prix * nominal, nominal * (1 - prix)
    _afficher_resume(resume, [("Montant net à payer", _fcfa(net)), ("Intérêts", _fcfa(interets))],
                     f"Rendement {_pct(rendement)} · prix {fr(prix * 100, 4)} %")
    with d:
        st.markdown("##### Détail du placement")
        _afficher_lignes([("Durée de vie résiduelle", f"{fr(jours_res, 0)} jours"),
                          ("Taux de rendement", _pct(rendement)),
                          ("Taux précompté", _pct(precompte)),
                          ("Prix", f"{fr(prix * 100, 4)} %"),
                          ("Montant nominal", _fcfa(nominal))])
    comp, stats = _aide(titre, jours_res / 365, "bat")
    r_ref, base_ref = _reference(stats, "bat")
    p_ref = 1 / (1 + r_ref * t)
    lecture = _interpretation(rendement, prix, r_ref, p_ref, nominal, comp, "bat")
    t_bat = sim.Titre(echeance=titre[ECH], coupon=0.0)
    ytm_bat = sim.taux_depuis_prix(t_bat, prix, pd.Timestamp(dv))
    m_bat = sim.metriques(t_bat, ytm_bat, pd.Timestamp(dv))
    _risque({"Maturité résiduelle (années)": m_bat["Maturité résiduelle (années)"],
             "Duration modifiée": m_bat["Duration modifiée"], "Convexité": m_bat["Convexité"],
             "DV01 (FCFA / M nominal)": m_bat["DV01 (pour 10 000 FCFA)"] * 100,
             "YTM": ytm_bat}, comp)
    _enregistrer("bat", {
        "Instrument": "BAT", "ISIN": titre.name, "Émetteur": titre["Émetteur"],
        "Échéance": f"{titre[ECH]:%d/%m/%Y}", "Date de valeur": f"{pd.Timestamp(dv):%d/%m/%Y}",
        "Durée résiduelle": f"{jours_res} jours", "Coupon (%)": 0.0, "Saisie": saisie,
        "Rendement (%)": rendement * 100, "Taux précompté (%)": precompte * 100,
        "Prix pied de coupon (%)": prix * 100, "Coupon couru (%)": 0.0,
        "Valeur nominale unitaire": nominal_u, "Nombre de titres": quantite,
        "Montant nominal (FCFA)": nominal, "Montant net (FCFA)": net,
        "Intérêts (FCFA)": interets, "Prix au rendement de référence (%)": p_ref * 100,
    }, r_ref, base_ref, lecture)


# ---------------------------------------------------------------------------- OAT
SAISIE_OAT_RENDEMENT = "Le rendement exigé"
SAISIE_OAT_PRIX = "Le prix pied de coupon"
LIBELLES_SAISIE_OAT = {SAISIE_OAT_RENDEMENT: "Rendement exigé (%)",
                       SAISIE_OAT_PRIX: "Prix pied de coupon (% du nominal résiduel)"}


def _convertir_saisie_oat() -> None:
    dernier = st.session_state.get("dernier_oat")
    if dernier:
        cle = "rendement" if st.session_state["s_oat"] == SAISIE_OAT_RENDEMENT else "prix"
        st.session_state["v_oat"] = dernier[cle] * 100


@st.fragment
def _onglet_oat() -> None:
    resume = st.container(key="resume_oat")
    st.caption("Base Exact/365, rendement actuariel.")
    g, d = st.columns([3, 2], gap="large")
    with g:
        choix = _choisir_titre("OAT", "oat")
        if choix is None:
            return
        titre, dv = choix
        dv = pd.Timestamp(dv)
        echeance = titre[ECH]
        mode = sim.normaliser_amortissement(titre["Mode amortissement"])
        st.caption(f"Émetteur : {titre['Émetteur']} · échéance : {echeance:%d/%m/%Y} · "
                   f"{sim.LIBELLES_AMORTISSEMENT[mode]}")
        coupon = st.number_input("Taux d'intérêt (coupon, %)", value=float(titre["Coupon"]) * 100,
                                 step=0.05, format="%.4f", key=f"c_oat_{titre.name}") / 100
        # Dernier anniversaire de l'échéance avant la date de valeur : coupons réguliers.
        annees = max(int((echeance - dv).days // 365.25) + 1, 1)
        jouissance_def = echeance - pd.DateOffset(years=annees)
        while jouissance_def + pd.DateOffset(years=1) <= dv:
            jouissance_def += pd.DateOffset(years=1)
        c1, c2 = st.columns(2)
        if mode != sim.AMORTISSEMENT_IN_FINE:
            st.info("Titre amortissable : renseignez sa date de jouissance (émission) et son "
                    "différé pour un échéancier exact.")
            jouissance = c1.date_input("Date de jouissance", value=jouissance_def,
                                       format="DD/MM/YYYY", key=f"dj_{titre.name}")
            differe = c2.number_input("Différé (années)", 0, 10, 0, key=f"df_{titre.name}")
        else:
            jouissance, differe = jouissance_def, 0
        nominal_u = c1.number_input("Valeur nominale unitaire (FCFA)", value=10_000, step=1_000,
                                    key="nu_oat")
        quantite = c2.number_input("Nombre de titres", 1, 10_000_000, 1_000, key="q_oat")
        saisie = st.radio("Je saisis", list(LIBELLES_SAISIE_OAT), horizontal=True, key="s_oat",
                          on_change=_convertir_saisie_oat)
        st.session_state.setdefault("v_oat", 6.5)
        valeur = st.number_input(LIBELLES_SAISIE_OAT[saisie], min_value=0.0, step=0.05,
                                 format="%.4f", key="v_oat") / 100
    t_oat = sim.Titre(echeance=echeance, coupon=coupon, date_jouissance=pd.Timestamp(jouissance),
                      amortissement=mode, differe_annees=int(differe))
    par_le_prix = saisie == SAISIE_OAT_PRIX
    rendement = sim.taux_depuis_prix(t_oat, valeur, dv) if par_le_prix else valeur
    anomalie = aide_prix.anomalie_saisie(rendement, valeur if par_le_prix else None)
    if anomalie:
        resume.error(anomalie)
        return
    m = sim.metriques(t_oat, rendement, dv)
    st.session_state["dernier_oat"] = {"rendement": rendement, "prix": m["Prix pied de coupon"]}
    nominal = nominal_u * quantite
    encours = m["Encours résiduel"]
    flux = sim.flux_a_venir(t_oat, dv)
    flux_fcfa = flux.assign(**{c: flux[c] * nominal / encours
                               for c in ["Intérêt", "Amortissement", "Flux"]})
    net = m["Prix total"] * nominal
    interets = flux_fcfa["Intérêt"].sum()
    gain = flux_fcfa["Flux"].sum() - net
    _afficher_resume(resume, [("Montant net à payer", _fcfa(net)), ("Gain à l'échéance", _fcfa(gain))],
                     f"Rendement {_pct(rendement)} · prix {fr(m['Prix pied de coupon'] * 100, 4)} %")
    with d:
        st.markdown("##### Détail du placement")
        _afficher_lignes([
            ("Durée de vie résiduelle", f"{fr(m['Maturité résiduelle (années)'])} ans"),
            ("Rendement actuariel", _pct(rendement)),
            ("Prix pied de coupon", f"{fr(m['Prix pied de coupon'] * 100, 4)} %"),
            ("Coupon couru (inclus au montant net)", f"{fr(m['Coupon couru'] * 100, 4)} %"),
            ("Intérêts à percevoir", _fcfa(interets)),
            ("Montant nominal", _fcfa(nominal)),
            ("Duration modifiée", fr(m["Duration modifiée"])),
            ("Convexité", fr(m["Convexité"])),
            ("Rendement courant", _pct(coupon / m["Prix pied de coupon"], 2)),
        ])
    with st.expander("Échéancier des flux à venir (FCFA)"):
        echeancier = pd.DataFrame({"Date": flux_fcfa["Date"].dt.strftime("%d/%m/%Y"),
                                   **{c: flux_fcfa[c].map(lambda v: fr(v, 0))
                                      for c in ["Intérêt", "Amortissement", "Flux"]}})
        _table_chiffres(echeancier, sans_index=True)
    comp, stats = _aide(titre, m["Maturité résiduelle (années)"], "oat")
    r_ref, base_ref = _reference(stats, "oat")
    p_ref = sim.prix_depuis_taux(t_oat, r_ref, dv)["Prix pied de coupon"]
    lecture = _interpretation(rendement, m["Prix pied de coupon"], r_ref, p_ref, nominal, comp, "oat")
    _risque({"Maturité résiduelle (années)": m["Maturité résiduelle (années)"],
             "Duration modifiée": m["Duration modifiée"], "Convexité": m["Convexité"],
             "DV01 (FCFA / M nominal)": m["DV01 (pour 10 000 FCFA)"] * 100,
             "YTM": rendement}, comp)
    _enregistrer("oat", {
        "Instrument": "OAT", "ISIN": titre.name, "Émetteur": titre["Émetteur"],
        "Échéance": f"{echeance:%d/%m/%Y}", "Date de valeur": f"{dv:%d/%m/%Y}",
        "Durée résiduelle": f"{m['Maturité résiduelle (années)']:.2f} ans",
        "Coupon (%)": coupon * 100, "Saisie": saisie, "Rendement (%)": rendement * 100,
        "Taux précompté (%)": None, "Prix pied de coupon (%)": m["Prix pied de coupon"] * 100,
        "Coupon couru (%)": m["Coupon couru"] * 100, "Valeur nominale unitaire": nominal_u,
        "Nombre de titres": quantite, "Montant nominal (FCFA)": nominal,
        "Montant net (FCFA)": net, "Intérêts (FCFA)": interets,
        "Prix au rendement de référence (%)": p_ref * 100,
    }, r_ref, base_ref, lecture)


# ---------------------------------------------------------------------------- Simulations
def _section_simulations(cle: str) -> None:
    """La liste commune aux deux onglets de simulation : elle n'a pas sa place sous le calendrier."""
    st.divider()
    st.subheader("Simulations enregistrées")
    simulations = st.session_state.get("simulations", [])
    if not simulations:
        videes = st.session_state.get("simulations_videes")
        if videes:
            st.caption(f"Liste vidée ({len(videes)} simulation(s)).")
            if st.button("Annuler", key=f"annuler_{cle}"):
                st.session_state["simulations"] = st.session_state.pop("simulations_videes")
                st.rerun()
        else:
            st.caption("Aucune simulation pour l'instant. La liste se vide à la fermeture de la "
                       "page : téléchargez-la pour la conserver.")
        return
    tableau = pd.DataFrame(simulations)
    affichage = tableau.copy()
    for colonne in affichage.select_dtypes("number").columns:
        decimales = 4 if "%" in colonne else 1 if "(pb)" in colonne else 2 if "±" in colonne else 0
        affichage[colonne] = affichage[colonne].map(lambda v, n=decimales: fr(v, n))
    st.dataframe(affichage, width="stretch", hide_index=True)
    c1, c2 = st.columns(2)
    c1.download_button(
        "Télécharger en CSV", tableau.to_csv(index=False, sep=";", decimal=",")
        .encode("utf-8-sig"), file_name=f"simulations_umoa_{pd.Timestamp.now():%Y%m%d_%H%M}.csv",
        mime="text/csv", type="primary", key=f"csv_{cle}")
    if c2.button("Vider la liste", key=f"vider_{cle}"):
        st.session_state["simulations_videes"] = simulations
        st.session_state["simulations"] = []
        st.rerun()


# Fragments : une saisie ne recalcule que son onglet, pas les autres.
with onglet_bat:
    _onglet_bat()
    _section_simulations("bat")
with onglet_oat:
    _onglet_oat()
    _section_simulations("oat")
with onglet_calendrier:
    vue_calendrier.afficher()
