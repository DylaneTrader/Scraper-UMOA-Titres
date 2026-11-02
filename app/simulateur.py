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

from traitements import aide_prix, chargement, simulateur as sim  # noqa: E402

# Streamlit Cloud ne recharge que les modules du dossier de l'application (app/) après une mise à
# jour du dépôt : sans rechargement explicite, une version périmée de traitements/ resterait en
# mémoire jusqu'au redémarrage (AttributeError sur une fonction ajoutée).
import importlib  # noqa: E402

aide_prix = importlib.reload(aide_prix)
sim = importlib.reload(sim)

st.set_page_config(page_title="Simulateur UMOA-Titres", page_icon="🧮", layout="wide")


@st.cache_data(show_spinner="Lecture du marché secondaire…", ttl=3600)
def _secondaire() -> pd.DataFrame:
    return chargement.marche_secondaire()


ECH = "Date d'échéance"


def _pct(x, d=3):
    return "n.d." if pd.isna(x) else f"{x * 100:.{d}f} %"


def _fcfa(x):
    return "n.d." if pd.isna(x) else f"{x:,.0f} FCFA".replace(",", " ")


df = _secondaire()
date_donnees = df["Date de transaction"].max()

st.title("🧮 Simulateur d'intérêts et de rentabilité")
anciennete = (pd.Timestamp.today().normalize() - date_donnees).days
st.info(f"📅 **Dernière séance du marché secondaire : {date_donnees:%d/%m/%Y}** "
        f"(il y a {anciennete} jours ; {len(df):,} transactions depuis "
        f"{df['Date de transaction'].min():%Y}).".replace(",", "\u202f"))
st.caption("Source : marché secondaire UMOA-Titres. Les résultats sont des calculs, "
           "pas des conseils.")

onglet_bat, onglet_oat = st.tabs(["BAT", "OAT"])


def _choisir_titre(instrument: str, cle: str) -> tuple[pd.Series, date]:
    """Sélection d'un titre vivant et date de valeur ; les caractéristiques se remplissent seules."""
    date_valeur = st.date_input("Date de valeur", value=date.today(), format="DD/MM/YYYY",
                                key=f"dv_{cle}")
    titres = (df[df["Instrument"] == instrument].sort_values("Date de transaction")
              .groupby("ISIN").tail(1))
    titres = titres[titres["Date d'échéance"] > pd.Timestamp(date_valeur)]
    titres = titres.sort_values(["Émetteur", "Date d'échéance"])
    libelles = {r["ISIN"]: (f"{r['ISIN']} · {r['Émetteur']} · échéance "
                            f"{r[ECH]:%d/%m/%Y}"
                            + (f" · coupon {r['Coupon'] * 100:.2f} %" if instrument == "OAT"
                               else ""))
                for _, r in titres.iterrows()}
    isin = st.selectbox("Titre (code ISIN)", list(libelles), format_func=libelles.get,
                        key=f"isin_{cle}")
    return titres.set_index("ISIN").loc[isin], date_valeur


def _aide(titre: pd.Series, maturite: float, cle: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Filtres d'aide au rendement exigé et statistiques des comparables."""
    st.subheader("Aide à la détermination du rendement exigé")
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
    st.caption(f"{len(comp)} transactions de {titre['Instrument']} entre le "
               f"{date_donnees - pd.Timedelta(days=int(jours)) + pd.Timedelta(days=1):%d/%m/%Y} et "
               f"le {date_donnees:%d/%m/%Y}, durée résiduelle de {bas:.2f} à {haut:.2f} ans, "
               f"au moins {tmin} transaction(s).")
    stats = aide_prix.statistiques(comp) if len(comp) else pd.DataFrame()
    if stats.empty:
        st.warning("Aucune transaction ne passe les filtres : élargissez la période ou la durée.")
    else:
        affiche = stats.copy()
        for col in ["Min", "Max", "Moyenne", "Moyenne pondérée (volume)", "Mode"]:
            affiche[col] = [(_pct(v, 2) if i != "Prix moyen" else f"{v * 100:.2f} %")
                            for i, v in zip(affiche.index, affiche[col])]
        affiche["Observations"] = stats["Observations"].astype(int)
        affiche.index = ["Rendement moyen publié", "Rendement actuariel recalculé (YTM)",
                         "Prix moyen des comparables (pied de coupon)"]
        st.dataframe(affiche, width="stretch")
        with st.expander("Transactions retenues"):
            st.dataframe(comp[["Date de transaction", "Émetteur", "ISIN", "Coupon",
                               "Date d'échéance", "Maturité résiduelle (années)", "Prix moyen",
                               "Rendement moyen", "Nombre de transactions",
                               "Volume nominal échangé"]].sort_values("Date de transaction",
                                                                       ascending=False),
                         width="stretch", hide_index=True)
    return comp, stats


def _reference(stats: pd.DataFrame, cle: str) -> tuple[float, str]:
    if stats.empty:
        return float("nan"), ""
    choix = st.radio("Rendement de marché de référence", ["Moyenne", "Mode",
                     "Moyenne pondérée (volume)", "Min", "Max"], horizontal=True, key=f"r_{cle}")
    return float(stats.loc["Rendement moyen", choix]), choix


def _interpretation(rendement, prix, rendement_ref, prix_ref, montant):
    lecture = aide_prix.interpreter(rendement, prix, rendement_ref, prix_ref, montant)
    if not lecture:
        st.info("Pas de rendement de marché de référence : interprétation indisponible.")
        return {}
    st.subheader(f"Interprétation : {lecture['Verdict']}")
    st.caption(f"Écart au rendement de référence ({_pct(rendement_ref, 2)}) : "
               f"{lecture['Écart (pb)']:+.0f} pb. Prix de **ce titre** au rendement de "
               f"référence : {prix_ref * 100:.4f} %. Le « prix moyen des comparables » du tableau "
               "est la moyenne des prix d'autres titres (coupons et échéances différents) : "
               "il ne se compare pas au prix de ce titre.")
    a, v = st.columns(2)
    a.success(f"**Position acheteuse.** {lecture['Acheteur']}")
    v.warning(f"**Position vendeuse.** {lecture['Vendeur']}")
    return lecture


def _risque(titre_mesures: dict, comp: pd.DataFrame) -> None:
    """Paramètres de risque du titre face à ses comparables, avec interprétation."""
    st.subheader("Risque de taux : le titre face à ses comparables")
    if comp.empty:
        st.info("Pas de comparables avec les filtres actuels : comparaison indisponible.")
        return
    tableau, phrases = aide_prix.risque_relatif(titre_mesures, comp)
    st.dataframe(tableau.style.format("{:,.2f}", na_rep="n.d."), width="stretch")
    for phrase in phrases:
        st.markdown(f"- {phrase}")


def _enregistrer(cle: str, ligne: dict, r_ref: float, base_ref: str, lecture: dict) -> None:
    """Bouton d'ajout de la simulation courante à la liste de la session."""
    if st.button("💾 Enregistrer cette simulation", key=f"save_{cle}", type="primary"):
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
        st.toast("Simulation enregistrée.")


# ---------------------------------------------------------------------------- BAT
with onglet_bat:
    st.markdown("**Caractéristiques du placement (BAT), base Exact/360, taux précompté**")
    g, d = st.columns([3, 2])
    with g:
        titre, dv = _choisir_titre("BAT", "bat")
        jours_res = (titre["Date d'échéance"] - pd.Timestamp(dv)).days
        st.text_input("Émetteur", titre["Émetteur"], disabled=True, key=f"em_bat_{titre.name}")
        st.text_input("Date d'échéance", f"{titre[ECH]:%d/%m/%Y}", disabled=True,
                      key=f"ech_bat_{titre.name}")
        nominal_u = st.number_input("Valeur nominale unitaire (FCFA)", value=1_000_000,
                                    step=100_000, key="nu_bat")
        quantite = st.number_input("Nombre de titres", 1, 1_000_000, 10, key="q_bat")
        saisie = st.radio("Je saisis", ["Le taux de rendement", "Le taux précompté", "Le prix"],
                          horizontal=True, key="s_bat")
        valeur = st.number_input("Valeur (en %)", value=6.0, step=0.05, format="%.4f",
                                 key="v_bat") / 100
    t = jours_res / 360
    if saisie == "Le taux de rendement":
        prix = 1 / (1 + valeur * t)
    elif saisie == "Le taux précompté":
        prix = 1 - valeur * t
    else:
        prix = valeur
    rendement, precompte = (1 / prix - 1) / t, (1 - prix) / t
    nominal = nominal_u * quantite
    net, interets = prix * nominal, nominal * (1 - prix)
    with d:
        st.markdown("#### Résultats du placement")
        st.metric("Durée de vie résiduelle", f"{jours_res} jours")
        st.metric("Taux de rendement du placement", _pct(rendement))
        st.metric("Taux précompté", _pct(precompte))
        st.metric("Prix", f"{prix * 100:.4f} %")
        st.metric("Montant net (à payer)", _fcfa(net))
        st.metric("Intérêts", _fcfa(interets))
    comp, stats = _aide(titre, jours_res / 365, "bat")
    r_ref, base_ref = _reference(stats, "bat")
    p_ref = 1 / (1 + r_ref * t)
    lecture = _interpretation(rendement, prix, r_ref, p_ref, nominal)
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
with onglet_oat:
    st.markdown("**Caractéristiques du placement (OAT), base Exact/365, rendement actuariel**")
    g, d = st.columns([3, 2])
    with g:
        titre, dv = _choisir_titre("OAT", "oat")
        dv = pd.Timestamp(dv)
        echeance = titre["Date d'échéance"]
        c1, c2 = st.columns(2)
        c1.text_input("Émetteur", titre["Émetteur"], disabled=True, key=f"em_oat_{titre.name}")
        c2.text_input("Date d'échéance", f"{echeance:%d/%m/%Y}", disabled=True, key=f"ech_oat_{titre.name}")
        coupon = c1.number_input("Taux d'intérêt (coupon, %)", value=float(titre["Coupon"]) * 100,
                                 step=0.05, format="%.4f", key=f"c_oat_{titre.name}") / 100
        mode = sim.normaliser_amortissement(titre["Mode amortissement"])
        c2.text_input("Remboursement", sim.LIBELLES_AMORTISSEMENT[mode], disabled=True,
                      key=f"am_oat_{titre.name}")
        # Dernier anniversaire de l'échéance avant la date de valeur : coupons réguliers.
        annees = max(int((echeance - dv).days // 365.25) + 1, 1)
        jouissance_def = echeance - pd.DateOffset(years=annees)
        while jouissance_def + pd.DateOffset(years=1) <= dv:
            jouissance_def += pd.DateOffset(years=1)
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
        saisie = st.radio("Je saisis", ["Le rendement exigé", "Le prix pied de coupon"],
                          horizontal=True, key="s_oat")
        valeur = st.number_input("Valeur (en %)", value=6.5 if saisie.startswith("Le rend")
                                 else 100.0, step=0.05, format="%.4f", key=f"v_oat_{saisie}") / 100
    t_oat = sim.Titre(echeance=echeance, coupon=coupon, date_jouissance=pd.Timestamp(jouissance),
                      amortissement=mode, differe_annees=int(differe))
    rendement = valeur if saisie.startswith("Le rend") else sim.taux_depuis_prix(t_oat, valeur, dv)
    m = sim.metriques(t_oat, rendement, dv)
    nominal = nominal_u * quantite
    encours = m["Encours résiduel"]
    flux = sim.flux_a_venir(t_oat, dv)
    flux_fcfa = flux.assign(**{c: flux[c] * nominal / encours
                               for c in ["Intérêt", "Amortissement", "Flux"]})
    net = m["Prix total"] * nominal
    interets = flux_fcfa["Intérêt"].sum()
    with d:
        st.markdown("#### Résultats du placement")
        st.metric("Durée de vie résiduelle", f"{m['Maturité résiduelle (années)']:.2f} ans")
        st.metric("Taux de rendement actuariel", _pct(rendement))
        st.metric("Prix pied de coupon", f"{m['Prix pied de coupon'] * 100:.4f} %")
        st.metric("Coupon couru", f"{m['Coupon couru'] * 100:.4f} %")
        st.metric("Montant net (à payer, coupon couru inclus)", _fcfa(net))
        st.metric("Intérêts à percevoir jusqu'à l'échéance", _fcfa(interets))
        st.metric("Gain total à l'échéance", _fcfa(flux_fcfa["Flux"].sum() - net))
        st.caption(f"Duration modifiée {m['Duration modifiée']:.2f} · convexité "
                   f"{m['Convexité']:.2f} · rendement courant "
                   f"{_pct(coupon / m['Prix pied de coupon'], 2)}")
    with st.expander("Échéancier des flux à venir (FCFA)"):
        st.dataframe(flux_fcfa[["Date", "Intérêt", "Amortissement", "Flux"]].style.format(
            {"Date": "{:%d/%m/%Y}", "Intérêt": "{:,.0f}", "Amortissement": "{:,.0f}",
             "Flux": "{:,.0f}"}), width="stretch", hide_index=True)
    comp, stats = _aide(titre, m["Maturité résiduelle (années)"], "oat")
    r_ref, base_ref = _reference(stats, "oat")
    p_ref = sim.prix_depuis_taux(t_oat, r_ref, dv)["Prix pied de coupon"]
    lecture = _interpretation(rendement, m["Prix pied de coupon"], r_ref, p_ref, nominal)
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
st.divider()
st.header("📋 Simulations enregistrées (session en cours)")
simulations = st.session_state.get("simulations", [])
if not simulations:
    st.caption("Aucune simulation enregistrée : utilisez le bouton « Enregistrer cette "
               "simulation » sous chaque résultat. La liste se vide à la fermeture de la page.")
else:
    tableau = pd.DataFrame(simulations)
    st.dataframe(tableau, width="stretch", hide_index=True)
    c1, c2 = st.columns([1, 1])
    c1.download_button(
        "⬇️ Télécharger en CSV", tableau.to_csv(index=False, sep=";", decimal=",")
        .encode("utf-8-sig"), file_name=f"simulations_umoa_{pd.Timestamp.now():%Y%m%d_%H%M}.csv",
        mime="text/csv", type="primary")
    if c2.button("🗑️ Vider la liste"):
        st.session_state["simulations"] = []
        st.rerun()
