# -*- coding: utf-8 -*-
"""Émetteurs : le profil de chaque Trésor, de son encours à sa prochaine séance."""
from __future__ import annotations

import numpy as np
import pandas as pd
import streamlit as st

from plateforme import config
from plateforme.moteur import commentaires as com, courbes_avancees as ca, formats as fmt, marche
from plateforme.ui import composants as ui, etat, graphiques as gr, theme

ctx = etat.contexte()
univers = etat.univers()
titres = etat.titres()
source = etat.courbes()
operations = etat.operations()
detail = etat.adjudications()
transactions = marche.filtrer_transactions(etat.transactions())
date = etat.date_reference()
aujourdhui = pd.Timestamp.today().normalize()
un_an = date - pd.Timedelta(days=365)

ui.entete("Marchés", "Émetteurs",
          "Les huit Trésors côte à côte, puis le profil de l'un d'eux : encours, échéances à "
          "refinancer, coût de financement, demande et liquidité.",
          ui.pastilles_fraicheur(ctx["fraicheur"], ["Courbes de taux", "Marché secondaire",
                                                    "Marché primaire"],
                                 {"Marché primaire": ctx["primaire"]["derniere_date"]}))

# --------------------------------------------------------------- comparatif
tombees = marche.tombees(titres, aujourdhui)
variations = ctx["courbes"]["variations"]
trois_ans = variations[variations["Maturité"] == 3.0].set_index("Pays")
pentes = ctx["courbes"]["pentes"]
ops_an = operations[operations["Date de l'opération"] > un_an]
tx_an = transactions[transactions["Date de transaction"] > un_an]
encours_total = univers["Encours (Mds FCFA)"].sum()


def profil(pays: str) -> dict:
    bloc = univers[univers["Pays"] == pays]
    encours = bloc["Encours (Mds FCFA)"].sum()
    poids = bloc["Encours (Mds FCFA)"].fillna(0)
    a_un_an = tombees[(tombees["Pays"] == pays)
                      & (tombees["Échéance"] <= aujourdhui + pd.Timedelta(days=365))]
    levees = marche.synthese_primaire(ops_an[ops_an["Pays"] == pays])
    volume = tx_an.loc[tx_an["Pays"] == pays, "Volume global (Mds FCFA)"].sum()
    return {
        "Pays": pays, "Encours": encours, "Part": encours / encours_total,
        "Titres": len(bloc),
        "Vie moyenne": float(np.average(bloc["Vie moyenne (années)"], weights=poids))
        if poids.sum() > 0 else np.nan,
        "Rendement": float(np.average(bloc["Rendement"], weights=poids))
        if poids.sum() > 0 else np.nan,
        "Taux 3 ans": trois_ans["Taux"].get(pays, np.nan),
        "Variation 1 mois": trois_ans["1 mois"].get(pays, np.nan),
        "Pente": pentes["Pente 2-10 ans"].get(pays, np.nan) if len(pentes) else np.nan,
        "Levées": levees["Retenu"], "Couverture": levees["Couverture médiane"],
        "Prime": levees["Prime médiane (pb)"], "Adjudications": levees["Opérations"],
        "Tombées": a_un_an["Encours (Mds FCFA)"].sum(),
        "Part des tombées": a_un_an["Encours (Mds FCFA)"].sum() / encours if encours else np.nan,
        "Rotation": volume / encours if encours else np.nan,
    }


profils = pd.DataFrame([profil(p) for p in config.PAYS if p in set(univers["Pays"])])

with ui.carte("comparatif", "Les huit Trésors côte à côte",
              "Encours et rendement des titres vivants ; levées, couverture et prime sur douze "
              "mois ; tombées de capital des douze prochains mois."):
    lignes = [[ui.puce_pays(l["Pays"]), fmt.milliards(l["Encours"], 0, False),
               fmt.pourcent(l["Part"], 0), fmt.nombre(l["Vie moyenne"], 1) + " ans",
               fmt.pourcent(l["Taux 3 ans"]), fmt.points_base(l["Variation 1 mois"]),
               fmt.points_base(l["Pente"]), fmt.milliards(l["Levées"], 0, False),
               fmt.nombre(l["Couverture"]) + " fois", fmt.points_base(l["Prime"]),
               f"{fmt.milliards(l['Tombées'], 0, False)} · {fmt.pourcent(l['Part des tombées'], 0)}",
               fmt.pourcent(l["Rotation"], 0)] for _, l in profils.iterrows()]
    st.markdown(ui.liste_html(
        ["Émetteur", "Encours (Mds)", "Part", "Vie moy.", "3 ans", "1 mois", "Pente 2-10",
         "Levé 12 m. (Mds)", "Couverture", "Prime", "À rembourser 12 m.", "Rotation"],
        lignes, fort=1), unsafe_allow_html=True)
    ui.note("3 ans : taux de la courbe à 3 ans et sa variation sur un mois. Pente 2-10 : écart "
            "entre le 10 ans et le 2 ans. À rembourser 12 m. : capital arrivant à échéance dans "
            "les douze mois, en milliards et en part de l'encours.")
    lourd = profils.loc[profils["Part des tombées"].idxmax()]
    cher = profils.loc[profils["Taux 3 ans"].idxmax()]
    ui.lecture(f"{com.majuscule(com.article(lourd['Pays']))} a la plus forte part d'encours à "
               f"rembourser dans l'année ({fmt.pourcent(lourd['Part des tombées'], 0)}, soit "
               f"{fmt.milliards(lourd['Tombées'], 0)}) : c'est l'émetteur le plus dépendant de "
               f"ses prochaines adjudications. {com.majuscule(com.article(cher['Pays']))} paie le "
               f"taux à 3 ans le plus élevé ({fmt.pourcent(cher['Taux 3 ans'])}).")
    ui.donnees(profils, "comparatif_emetteurs", {
        "Encours": fmt.nombre, "Part": fmt.pourcent, "Vie moyenne": fmt.nombre,
        "Rendement": fmt.pourcent, "Taux 3 ans": fmt.pourcent,
        "Variation 1 mois": fmt.points_base, "Pente": fmt.points_base, "Levées": fmt.nombre,
        "Couverture": fmt.nombre, "Prime": fmt.points_base, "Tombées": fmt.nombre,
        "Part des tombées": fmt.pourcent, "Rotation": fmt.pourcent})

# ------------------------------------------------------------------ profil
pays = st.pills("Émetteur détaillé", list(profils["Pays"]), default=profils["Pays"].iloc[0],
                key="emetteur_pays") or profils["Pays"].iloc[0]
fiche = profils.set_index("Pays").loc[pays]
couleur = theme.couleur_pays(pays)
st.subheader(pays)
ui.kpis([
    ui.indicateur("Encours vivant", fmt.milliards(fiche["Encours"], 0, False), unite="Mds FCFA",
                  note=f"{fmt.pluriel(fiche['Titres'], 'titre')}, "
                       f"{fmt.pourcent(fiche['Part'], 0)} de la zone"),
    ui.indicateur("Rendement de l'encours", fmt.pourcent(fiche["Rendement"]),
                  note=f"Vie moyenne {fmt.nombre(fiche['Vie moyenne'], 1)} ans"),
    ui.indicateur("Taux à 3 ans", fmt.pourcent(fiche["Taux 3 ans"]),
                  ui.delta_pb(fiche["Variation 1 mois"], "en un mois")),
    ui.indicateur("Levé sur douze mois", fmt.milliards(fiche["Levées"], 0, False),
                  unite="Mds FCFA",
                  note=f"{fmt.pluriel(fiche['Adjudications'], 'adjudication')}, couverture "
                       f"{fmt.nombre(fiche['Couverture'])} fois"),
    ui.indicateur("À rembourser sous douze mois", fmt.milliards(fiche["Tombées"], 0, False),
                  unite="Mds FCFA",
                  note=f"{fmt.pourcent(fiche['Part des tombées'], 0)} de l'encours"),
    ui.indicateur("Rotation au secondaire", fmt.pourcent(fiche["Rotation"], 0),
                  note="Volume de douze mois sur encours"),
])

gauche, droite = st.columns([1.3, 1], gap="medium")
with gauche, ui.carte("mur", "Échéancier de remboursement",
                      "Encours arrivant à échéance chaque année, bons et obligations. C'est ce "
                      "que le Trésor devra rembourser ou refinancer."):
    echeances = tombees[tombees["Pays"] == pays]
    par_an = echeances.groupby(["Année", "Instrument"])["Encours (Mds FCFA)"].sum().unstack(
        "Instrument").fillna(0.0)
    j = theme.jetons()
    gr.afficher(gr.barres_empilees(
        [str(a) for a in par_an.index],
        {nom: par_an[nom].tolist() for nom in ("BAT", "OAT") if nom in par_an},
        couleurs={"BAT": theme.melanger(j["surface"], couleur, 0.5), "OAT": couleur},
        hauteur=320), "emetteur_mur")
    prochain = echeances.groupby("Année")["Encours (Mds FCFA)"].sum()
    pic = prochain.idxmax()
    ui.lecture(f"Année la plus chargée : {pic}, avec {fmt.milliards(prochain.max(), 0)} à "
               f"rembourser ({fmt.pourcent(prochain.max() / fiche['Encours'], 0)} de l'encours). "
               f"Dans les douze prochains mois : {fmt.milliards(fiche['Tombées'], 0)}.")
with droite, ui.carte("courbe", "Courbe de taux",
                      "Aujourd'hui, il y a trois mois et il y a un an."):
    traces = []
    for libelle, jours in (("Il y a 1 an", 365), ("Il y a 3 mois", 91)):
        avant = source.date_anterieure(date, jours, pays)
        if avant is not None:
            m, t = source.points(pays, avant)
            traces.append({"nom": libelle, "maturites": m, "taux": t,
                           "couleur": theme.melanger(j["surface"], j["encre2"],
                                                     0.45 if jours == 365 else 0.8),
                           "pointille": jours == 365})
    jour = source.points(pays, date)
    if jour is not None:
        traces.append({"nom": fmt.date_courte(date), "maturites": jour[0], "taux": jour[1],
                       "couleur": couleur, "marques": True})
    gr.afficher(gr.courbes(traces, hauteur=320), "emetteur_courbe")
    valeurs = source.aux_tenors(pays, date, (1.0, 3.0, 5.0, 10.0))
    ui.lecture(com.lire_courbe_pays(pays, dict(zip((1.0, 3.0, 5.0, 10.0), valeurs)),
                                    fiche["Pente"], fiche["Variation 1 mois"], "sur un mois"))

gauche, droite = st.columns(2, gap="medium")
with gauche, ui.carte("cout", "Rendement servi aux adjudications",
                      "Moyenne trimestrielle pondérée par les montants retenus, par maturité "
                      "standard."):
    bloc = detail[(detail["Pays"] == pays)
                  & (detail["Date de l'opération"] > date - pd.DateOffset(years=4))
                  & detail["Maturité standard"].isin([1.0, 3.0, 5.0])].copy()
    bloc["Trimestre"] = bloc["Date de l'opération"].dt.to_period("Q").dt.to_timestamp()
    bloc["_p"] = bloc["Montant retenu (Mds FCFA)"].clip(lower=0)
    bloc["_r"] = bloc["Rendement actuariel"] * bloc["_p"]
    agrege = bloc.groupby(["Trimestre", "Maturité standard"])[["_r", "_p"]].sum()
    serie = (agrege["_r"] / agrege["_p"].where(agrege["_p"] > 0)).unstack() * 100
    nuances = {1.0: theme.melanger(j["surface"], couleur, 0.45),
               3.0: theme.melanger(j["surface"], couleur, 0.75), 5.0: couleur}
    gr.afficher(gr.lignes_temps({fmt.duree(t): serie[t].dropna() for t in serie.columns},
                                couleurs={fmt.duree(t): nuances[t] for t in serie.columns},
                                hauteur=300), "emetteur_cout")
    ui.note("Une seule teinte, du plus clair (1 an) au plus soutenu (5 ans) : les maturités "
            "sont ordonnées, la couleur suit cet ordre.")
with droite, ui.carte("demande", "Demande aux adjudications",
                      "Couverture de chaque opération des douze derniers mois (montant soumis "
                      "sur montant annoncé)."):
    recentes = ops_an[ops_an["Pays"] == pays].sort_values("Date de l'opération")
    if recentes.empty:
        ui.note("Aucune adjudication classique sur douze mois.")
    else:
        figure = gr.barres_temps({"Couverture": recentes.set_index("Date de l'opération")
                                  ["Taux de couverture"].clip(upper=6)}, unite="fois",
                                 hauteur=300, couleurs={"Couverture": couleur}, largeur_jours=4)
        figure.add_hline(y=1.0, line=dict(color=j["critique"], width=1.4, dash="dash"))
        gr.afficher(figure, "emetteur_demande")
        sous = int((recentes["Taux de couverture"] < 1).sum())
        ui.lecture(f"{fmt.pluriel(len(recentes), 'adjudication', lettres=True, feminin=True).capitalize()} "
                   f"sur douze mois, dont {sous} sous-souscrite{'s' if sous > 1 else ''}. "
                   f"Couverture médiane : {fmt.fois(fiche['Couverture'])} ; prime médiane à "
                   f"l'émission : {fmt.points_base(fiche['Prime'])}.")

gauche, droite = st.columns([1.3, 1], gap="medium")
with gauche, ui.carte("secondaire", "Activité au marché secondaire",
                      "Volume mensuel échangé sur les titres de l'émetteur, trois ans."):
    mensuel = (transactions[(transactions["Pays"] == pays)
                            & (transactions["Date de transaction"]
                               > date - pd.DateOffset(years=3))]
               .groupby("Mois")["Volume global (Mds FCFA)"].sum())
    gr.afficher(gr.barres_temps({"Volume échangé": mensuel}, hauteur=280,
                                couleurs={"Volume échangé": couleur}, largeur_jours=22),
                "emetteur_secondaire")
with droite, ui.carte("agenda", "Prochaines séances",
                      "Adjudications annoncées ou planifiées pour cet émetteur."):
    seances = ctx["agenda"]["tout"]
    seances = seances[seances["Pays"] == pays].head(6)
    if seances.empty:
        ui.note("Aucune séance inscrite au calendrier.")
    else:
        lignes = [[fmt.date_longue(s["Date"], False).capitalize(),
                   fmt.milliards(s["Enveloppe (Mds FCFA)"], 0, False),
                   str(s["État attendu"])] for _, s in seances.iterrows()]
        st.markdown(ui.liste_html(["Séance", "Enveloppe (Mds)", "État"], lignes, fort=1),
                    unsafe_allow_html=True)
        a_trois_mois = tombees[(tombees["Pays"] == pays)
                               & (tombees["Échéance"] <= aujourdhui + pd.Timedelta(days=91))]
        ui.lecture(f"Enveloppes programmées : "
                   f"{fmt.milliards(seances['Enveloppe (Mds FCFA)'].sum(), 0)} sur "
                   f"{fmt.pluriel(len(seances), 'séance')} ; capital à rembourser dans les trois "
                   f"mois : {fmt.milliards(a_trois_mois['Encours (Mds FCFA)'].sum(), 0)}.")

ui.pied()
