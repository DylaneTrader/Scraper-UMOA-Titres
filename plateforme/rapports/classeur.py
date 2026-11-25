# -*- coding: utf-8 -*-
"""Classeur de données : une feuille par sujet, nombres bruts et formats natifs d'Excel.

Les taux restent en décimal avec un format pourcentage, les montants en nombres, les dates
en dates : le classeur se retravaille sans conversion. Chaque feuille porte un titre en A1,
une note de lecture en A2, et son tableau à partir de la ligne 4.
"""
from __future__ import annotations

import io
import re
import zipfile

import numpy as np
import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.utils.indexed_list import IndexedList

from .. import charte, config
from . import pdf
from ..moteur import (commentaires as com, courbes_avancees as ca, formats as fmt, marche,
                      portefeuille as pf, risque)

POLICE = "Times New Roman"
J = charte.JETONS["light"]
LIGNE_ENTETE = 4

POURCENT, POURCENT_1 = "0.00%", "0.0%"
NOMBRE, NOMBRE_1, NOMBRE_0 = "#,##0.00", "#,##0.0", "#,##0"
DATE = "dd/mm/yyyy"

# Colonnes en taux décimal, à afficher en pourcentage.
_TAUX = {"Taux", "Rendement", "Coupon", "Rendement moyen", "Rendement retenu", "Taux courbe",
         "Taux de courbe", "Poids", "Poids de l'univers", "Écart de poids", "Variation",
         "Taux de réalisation", "Part", "Part cumulée", "Dernier rendement",
         "Rendement de l'univers", "Rendement publié", "Rendement recalculé"}


def _valeur(v):
    if v is None:
        return None
    if isinstance(v, (pd.Timestamp, np.datetime64)):
        return None if pd.isna(v) else pd.Timestamp(v).to_pydatetime()
    if isinstance(v, (float, np.floating)):
        return None if not np.isfinite(v) else float(v)
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (np.bool_,)):
        return bool(v)
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    return v


def _format(colonne: str, serie: pd.Series) -> str | None:
    if pd.api.types.is_datetime64_any_dtype(serie):
        return DATE
    if not pd.api.types.is_numeric_dtype(serie) or pd.api.types.is_bool_dtype(serie):
        return None
    if colonne in _TAUX or colonne.endswith("(part)"):
        return POURCENT
    if "(pb)" in colonne or colonne in {"Séances", "Lignes", "Opérations", "Jours restants"}:
        return NOMBRE_0
    if "(FCFA)" in colonne and "Mds" not in colonne:
        return NOMBRE_0
    if pd.api.types.is_integer_dtype(serie):
        return NOMBRE_0
    return NOMBRE


class _Classeur:
    def __init__(self) -> None:
        self.wb = Workbook()
        # Police par défaut du classeur : celle du style « Normal » (indice 0).
        self.wb._fonts = IndexedList([Font(name=POLICE, sz=11, family=1)])
        self.wb.remove(self.wb.active)
        self.gras = Font(name=POLICE, bold=True)
        self.titre = Font(name=POLICE, bold=True, size=14, color=J["primaire"].lstrip("#"))
        self.note = Font(name=POLICE, italic=True, size=10, color=J["encre2"].lstrip("#"))
        self.fond_entete = PatternFill("solid", fgColor=J["surface2"].lstrip("#"))
        self.filet = Border(bottom=Side(style="thin", color=J["primaire"].lstrip("#")))

    def feuille(self, nom: str, titre: str, note: str, cadre: pd.DataFrame,
                formats: dict[str, str] | None = None) -> None:
        ws = self.wb.create_sheet(nom[:31])
        ws["A1"], ws["A2"] = titre, note
        ws["A1"].font, ws["A2"].font = self.titre, self.note
        cadre = cadre.reset_index(drop=True)
        formats = formats or {}
        for j, colonne in enumerate(cadre.columns, start=1):
            cellule = ws.cell(LIGNE_ENTETE, j, str(colonne))
            cellule.font, cellule.fill, cellule.border = self.gras, self.fond_entete, self.filet
            cellule.alignment = Alignment(wrap_text=True, vertical="center")
        colonnes_formats = [formats.get(str(c), _format(str(c), cadre[c])) for c in cadre.columns]
        for i, ligne in enumerate(cadre.itertuples(index=False), start=LIGNE_ENTETE + 1):
            for j, (v, format_) in enumerate(zip(ligne, colonnes_formats), start=1):
                cellule = ws.cell(i, j, _valeur(v))
                if format_:
                    cellule.number_format = format_
        for j, colonne in enumerate(cadre.columns, start=1):
            echantillon = cadre[colonne].head(200).astype(str).str.len()
            largeur = max(len(str(colonne)) * 0.9, float(echantillon.max()) if len(echantillon)
                          else 0)
            ws.column_dimensions[get_column_letter(j)].width = min(max(largeur + 2, 9), 48)
        ws.row_dimensions[LIGNE_ENTETE].height = 30
        ws.freeze_panes = ws.cell(LIGNE_ENTETE + 1, 2 if len(cadre.columns) > 3 else 1)
        if len(cadre):
            ws.auto_filter.ref = (f"A{LIGNE_ENTETE}:{get_column_letter(len(cadre.columns))}"
                                  f"{LIGNE_ENTETE + len(cadre)}")

    def octets(self, titre: str) -> bytes:
        proprietes = self.wb.properties
        proprietes.creator = config.AUTEUR
        proprietes.lastModifiedBy = config.AUTEUR
        proprietes.title = titre
        proprietes.language = "fr-FR"
        tampon = io.BytesIO()
        self.wb.save(tampon)
        return _nettoyer_proprietes(tampon.getvalue())


def _nettoyer_proprietes(contenu: bytes) -> bytes:
    """Retire de docProps/app.xml le nom et la version du logiciel producteur."""
    source = zipfile.ZipFile(io.BytesIO(contenu))
    sortie = io.BytesIO()
    with zipfile.ZipFile(sortie, "w", zipfile.ZIP_DEFLATED) as cible:
        for element in source.infolist():
            donnees = source.read(element.filename)
            if element.filename == "docProps/app.xml":
                texte = donnees.decode("utf-8")
                texte = re.sub(r"<Application>.*?</Application>|<AppVersion>.*?</AppVersion>",
                               "", texte, flags=re.S)
                donnees = texte.encode("utf-8")
            cible.writestr(element, donnees)
    return sortie.getvalue()


# --------------------------------------------------------------------------
# Contenu
# --------------------------------------------------------------------------
def _synthese(ctx: dict) -> pd.DataFrame:
    trois_ans = ctx["courbes"].get("taux_3_ans") or {}
    primaire, secondaire = ctx["primaire"]["synthese"], ctx["secondaire"]
    benchmark = ctx.get("benchmark") or {}
    lignes = [("Date de référence (dernière courbe)", ctx["date"], DATE),
              ("Début de la semaine", ctx["semaine"][0], DATE),
              ("Fin de la semaine", ctx["semaine"][1], DATE)]
    if trois_ans:
        lignes += [("Taux médian des pays à 3 ans", trois_ans["Médiane"] / 10_000, POURCENT),
                   ("Variation sur une semaine (pb)",
                    trois_ans["Variations"].get("1 semaine"), NOMBRE_1),
                   ("Variation sur un mois (pb)", trois_ans["Variations"].get("1 mois"),
                    NOMBRE_1)]
    lignes += [("Adjudications de la semaine", primaire.get("Opérations"), NOMBRE_0),
               ("Montant annoncé (Mds FCFA)", primaire.get("Annoncé"), NOMBRE_1),
               ("Montant retenu (Mds FCFA)", primaire.get("Retenu"), NOMBRE_1),
               ("Couverture médiane", primaire.get("Couverture médiane"), NOMBRE),
               ("Rendement moyen servi", primaire.get("Rendement moyen"), POURCENT),
               ("Volume échangé au secondaire (Mds FCFA)", secondaire["volume"], NOMBRE_1),
               ("Médiane des 12 semaines précédentes (Mds FCFA)", secondaire["mediane_12"],
                NOMBRE_1),
               ("Rendement moyen des échanges", secondaire["rendement"], POURCENT),
               ("Adjudications dans les 14 jours", ctx["agenda"]["nombre"], NOMBRE_0),
               ("Enveloppe des 14 jours (Mds FCFA)", ctx["agenda"]["enveloppe"], NOMBRE_1)]
    if benchmark:
        lignes += [("Indice obligataire 30/70", benchmark["niveau"], NOMBRE),
                   ("Indice : performance depuis janvier", benchmark["annee"], POURCENT),
                   ("Indice : performance sur douze mois", benchmark["douze_mois"], POURCENT)]
    cadre = pd.DataFrame(lignes, columns=["Indicateur", "Valeur", "_format"])
    return cadre


def classeur(ctx: dict, positions: pd.DataFrame | None = None, nom: str = "Portefeuille") -> bytes:
    """Classeur Excel des données de marché du moment et du portefeuille `positions`."""
    c = _Classeur()
    date = ctx["date"]

    # Synthèse : formats ligne par ligne, d'où une écriture à part.
    synthese = _synthese(ctx)
    c.feuille("Synthèse", f"{config.NOM} : données de marché au {fmt.date_courte(date)}",
              config.MENTION_SOURCES, synthese[["Indicateur", "Valeur"]])
    ws = c.wb["Synthèse"]
    for i, format_ in enumerate(synthese["_format"], start=LIGNE_ENTETE + 1):
        ws.cell(i, 2).number_format = format_
    debut_faits = LIGNE_ENTETE + len(synthese) + 3
    ws.cell(debut_faits - 1, 1, "Faits marquants").font = c.gras
    for i, phrase in enumerate(com.faits_marquants(ctx)):
        ws.cell(debut_faits + i, 1, phrase)

    signaux = pd.DataFrame([s.en_dict() for s in ctx["signaux"]],
                           columns=["Niveau", "Domaine", "Signal", "Détail"])
    c.feuille("Signaux", "Signaux", "Règles simples et affichées : des constats, pas des "
              "recommandations.", signaux)

    # Courbes
    variations = ctx["courbes"]["variations"].copy()
    c.feuille("Courbes du jour", "Courbes de taux du jour",
              "Taux en décimal ; variations en points de base sur chaque horizon.", variations,
              {h: NOMBRE_1 for h in variations.columns
               if h not in ("Pays", "Maturité", "Date de courbe", "Taux")})
    source = ca.courbes()
    panel = source.panel()
    panel = panel[panel.index >= pd.Timestamp(date) - pd.DateOffset(years=3)]
    panel = panel[panel.index <= pd.Timestamp(date)]
    if not panel.empty:
        historique = panel.copy()
        historique.columns = [f"{config.CODES_PAYS.get(p, p)} {fmt.tenor(t)}"
                              for p, t in historique.columns]
        historique = historique.reset_index()
        c.feuille("Courbes historique", "Historique hebdomadaire des courbes sur trois ans",
                  "Une ligne par date de publication ; une colonne par émetteur (code pays) et "
                  "maturité. Taux en décimal.", historique,
                  {col: POURCENT for col in historique.columns if col != "Date"})

    # Marché primaire
    detail = ctx["primaire"]["detail"]
    limite = pd.Timestamp(date) - pd.DateOffset(months=12)
    ops = ctx["primaire"]["operations"]
    ops = ops[(ops["Date de l'opération"] >= limite)
              & (ops["Date de l'opération"] <= ctx["semaine"][1])].drop(
        columns=["Lien", "Semaine", "Mois de l'opération"], errors="ignore")
    c.feuille("Adjudications 12 mois", "Adjudications des douze derniers mois",
              "Une ligne par opération, montants de l'opération entière en milliards de FCFA.",
              ops.sort_values("Date de l'opération", ascending=False),
              {"Taux de couverture": NOMBRE, "Maturité moyenne (années)": NOMBRE})
    grille = marche.grille_des_taux(detail, date)
    if not grille.empty:
        grille = grille.copy()
        grille.columns = [fmt.duree(t) for t in grille.columns]
        grille = grille.reset_index().rename(columns={grille.index.name or "index": "Pays"})
        c.feuille("Grille des rendements", "Rendements servis sur trois mois",
                  "Dernier rendement actuariel servi par émetteur et maturité standard.", grille,
                  {col: POURCENT for col in grille.columns if col != "Pays"})

    # Marché secondaire
    donnees = ctx["secondaire"]["donnees"]
    recentes = donnees[(donnees["Date de transaction"] >= pd.Timestamp(date)
                        - pd.Timedelta(days=91))
                       & (donnees["Date de transaction"] <= ctx["semaine"][1])]
    colonnes = ["Date de transaction", "ISIN", "Pays", "Instrument", "Maturité résiduelle (années)",
                "Coupon", "Prix moyen", "Volume global (Mds FCFA)", "Rendement publié",
                "Rendement recalculé", "Rendement retenu", "Origine du rendement", "Taux courbe",
                "Écart Z (pb)", "Score"]
    colonnes = [col for col in colonnes if col in recentes.columns]
    c.feuille("Transactions 3 mois", "Transactions des trois derniers mois",
              "Rendements recalculés à partir du prix et du coupon couru ; écart Z à la courbe "
              "de l'émetteur.",
              recentes.sort_values("Date de transaction", ascending=False)[colonnes],
              {"Maturité résiduelle (années)": NOMBRE, "Prix moyen": NOMBRE,
               "Volume global (Mds FCFA)": "#,##0.000"})

    univers = marche.univers_a_date(date)
    date_valorisation = marche.date_de_valorisation(date)
    colonnes = ["ISIN", "Pays", "Instrument", "Coupon", "Échéance", "Maturité (années)",
                "Classe de maturité", "Encours (Mds FCFA)", "Prix pied de coupon", "Coupon couru",
                "Prix total", "Rendement", "Taux de courbe", "Écart retenu (pb)",
                "Source de l'écart", "Duration", "Convexité", "Vie moyenne (années)",
                "Valeur (Mds FCFA)", "Séances", "Volume 12 mois (Mds FCFA)", "Liquidité"]
    colonnes = [col for col in colonnes if col in univers.columns]
    c.feuille("Univers valorisé", f"Titres souverains vivants valorisés au "
              f"{fmt.date_courte(date_valorisation)}",
              "Prix en pour un du nominal ; rendement et taux en décimal.",
              univers[colonnes].sort_values(["Pays", "Maturité (années)"]),
              {"Prix pied de coupon": "0.0000%", "Coupon couru": "0.0000%",
               "Prix total": "0.0000%"})

    agenda = ctx["agenda"]["tout"]
    colonnes = [col for col in ["Date", "Pays", "Instrument", "Statut", "État attendu",
                                "Enveloppe (Mds FCFA)", "Date de valeur", "Jours restants",
                                "Lien"] if col in agenda.columns]
    c.feuille("Agenda", "Séances d'adjudication à venir",
              "Les enveloppes des séances seulement planifiées sont indicatives.",
              agenda[colonnes])
    tombees = ctx["tombees"]
    c.feuille("Tombées", "Encours arrivant à échéance",
              "Lecture au capital final, titre par titre.", tombees.drop(
                  columns=["Mois"], errors="ignore"))

    # Politique monétaire
    politique = ctx.get("politique") or {}
    if politique:
        decisions = politique["Décisions"].sort_values("Date de réunion", ascending=False)
        colonnes = [c for c in ["Date de réunion", "Décision", "Taux directeur",
                                "Guichet de prêt marginal", "Réserves obligatoires",
                                "Variation (pb)", "Date d'effet", "Source de la date d'effet",
                                "Lien"] if c in decisions.columns]
        c.feuille("Politique monétaire", "Décisions du Comité de Politique Monétaire",
                  "Taux lus dans les communiqués de la BCEAO ; dates d'effet du bulletin "
                  "mensuel des statistiques quand il les donne.", decisions[colonnes],
                  {"Réserves obligatoires": POURCENT_1, "Variation (pb)": NOMBRE_0})
    from traitements import bulletin_bceao
    inflation = bulletin_bceao.inflation_uemoa()
    if not inflation.empty:
        mensuel = inflation[(inflation["Période"] == "Mois") & (inflation["Date"] <= date)]
        tableau = mensuel.pivot_table(index="Date", columns="Pays", values="Inflation")
        tableau = tableau[[p for p in [*config.PAYS, "UEMOA"] if p in tableau.columns]]
        c.feuille("Inflation", "Inflation sur un an, par pays",
                  "Glissement annuel de l'indice des prix, en décimal. Source : bulletin "
                  "mensuel des statistiques de la BCEAO.",
                  tableau.sort_index(ascending=False).reset_index(),
                  {p: POURCENT_1 for p in tableau.columns})

    # Portefeuille
    if positions is not None and not positions.empty:
        _feuilles_portefeuille(c, positions, nom, univers, source)
    if ctx.get("historique"):
        ws.cell(debut_faits + len(com.faits_marquants(ctx)) + 1, 1, pdf.HISTORIQUE).font = c.note
    titre = f"Données de marché UMOA au {fmt.date_courte(date)}"
    return c.octets(titre)


def _feuilles_portefeuille(c: _Classeur, positions: pd.DataFrame, nom: str,
                           univers: pd.DataFrame, source) -> None:
    valorise = pf.valoriser(positions, univers)
    if valorise.empty:
        c.feuille("Portefeuille", f"Portefeuille : {nom}",
                  "Aucune position valorisable.", positions)
        return
    colonnes = ["ISIN", "Pays", "Instrument", "Échéance", "Maturité (années)", "Nominal (FCFA)",
                "Prix de revient (%)", "Date d'achat", "Prix pied de coupon", "Prix total",
                "Valeur (FCFA)", "Couru (FCFA)", "Poids", "Rendement", "Duration",
                "DV01 (FCFA)", "Contribution à la duration", "Plus-value latente (FCFA)",
                "Source de l'écart", "Liquidité"]
    colonnes = [col for col in colonnes if col in valorise.columns]
    c.feuille("Portefeuille", f"Portefeuille : {nom}",
              "Positions valorisées ; prix en pour un du nominal, prix de revient en pour cent.",
              valorise[colonnes], {"Prix pied de coupon": "0.0000%", "Prix total": "0.0000%",
                                   "Prix de revient (%)": NOMBRE})
    expositions = []
    for cle, ordre in (("Pays", config.PAYS), ("Classe de maturité", config.CLASSES_MATURITE[1])):
        tableau = pf.expositions(valorise, cle, univers, ordre).rename(columns={cle: "Modalité"})
        tableau.insert(0, "Axe", cle)
        expositions.append(tableau)
    c.feuille("Expositions", "Expositions du portefeuille face à l'univers",
              "Poids en valeur ; écarts de poids et de contribution à la duration.",
              pd.concat(expositions, ignore_index=True),
              {"Duration": NOMBRE, "Contribution à la duration": NOMBRE,
               "Contribution de l'univers": NOMBRE, "Écart de duration": NOMBRE,
               "Lignes": NOMBRE_0})
    livre = pf.construire_livre(valorise, "Nominal (FCFA)", source)
    if livre is not None:
        resume = pf.synthese(valorise)
        scenarios = risque.tableau_scenarios(
            livre, risque.bibliotheque(source, resume["Premier émetteur"]))
        c.feuille("Scénarios", "Tests de résistance",
                  "Résultat en FCFA de la revalorisation complète sous chaque scénario.",
                  scenarios, {p: NOMBRE_0 for p in config.PAYS} | {"Résultat": NOMBRE_0})
    flux = pf.flux_a_venir(valorise)
    if not flux.empty:
        c.feuille("Flux à venir", "Échéancier des coupons et remboursements",
                  "Montants en FCFA, ligne par ligne.",
                  flux.drop(columns=["Mois"], errors="ignore"), {"Année": "0"})
