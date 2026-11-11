# -*- coding: utf-8 -*-
"""Rapports PDF : note quotidienne, revue hebdomadaire et rapport de risque du portefeuille.

Mise en page ReportLab, graphiques Matplotlib rendus en image. Les textes viennent de
``moteur/commentaires.py`` et les chiffres de ``moteur/synthese.py`` : un rapport dit
exactement ce que montre l'écran. Police : Times (police standard des lecteurs PDF, rien à
installer). Les caractères absents de son encodage passent par ``formats.pour_pdf``.
"""
from __future__ import annotations

import io
from xml.sax.saxutils import escape

import numpy as np
import pandas as pd

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from reportlab.lib import colors  # noqa: E402
from reportlab.lib.enums import TA_LEFT  # noqa: E402
from reportlab.lib.pagesizes import A4  # noqa: E402
from reportlab.lib.styles import ParagraphStyle  # noqa: E402
from reportlab.lib.units import cm  # noqa: E402
from reportlab.pdfgen import canvas as rl_canvas  # noqa: E402
from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph,  # noqa: E402
                                SimpleDocTemplate, Spacer, Table, TableStyle)

from .. import charte, config  # noqa: E402
from ..moteur import (attribution as att, commentaires as com, courbes_avancees as ca,  # noqa: E402
                      formats as fmt, marche, politique_monetaire as pmo, portefeuille as pf,
                      risque)

J = charte.JETONS["light"]
TEINTES = dict(zip(config.PAYS, charte.TEINTES["light"]))
POLICE, POLICE_GRAS, POLICE_ITALIQUE = "Times-Roman", "Times-Bold", "Times-Italic"
LARGEUR_UTILE = A4[0] - 3.6 * cm
NIVEAUX_COULEUR = {"Alerte": J["critique"], "Attention": J["attention"], "Information": J["primaire"]}

# --------------------------------------------------------------------------
# Styles
# --------------------------------------------------------------------------
_BASE = ParagraphStyle("base", fontName=POLICE, fontSize=10, leading=13,
                       textColor=colors.HexColor(J["encre"]), alignment=TA_LEFT)
TEXTE = ParagraphStyle("texte", parent=_BASE, spaceBefore=4, spaceAfter=2)
STYLES = {
    "texte": TEXTE,
    "titre": ParagraphStyle("titre", parent=_BASE, fontName=POLICE_GRAS, fontSize=20, leading=24,
                            spaceAfter=2),
    "sous_titre": ParagraphStyle("sous_titre", parent=_BASE, fontName=POLICE_ITALIQUE,
                                 fontSize=11, leading=14, textColor=colors.HexColor(J["encre2"]),
                                 spaceAfter=10),
    "section": ParagraphStyle("section", parent=_BASE, fontName=POLICE_GRAS, fontSize=13.5,
                              leading=17, textColor=colors.HexColor(J["primaire"]),
                              spaceBefore=10, spaceAfter=4),
    "sous_section": ParagraphStyle("sous_section", parent=_BASE, fontName=POLICE_GRAS,
                                   fontSize=11, leading=14, spaceBefore=6, spaceAfter=3),
    "puce": ParagraphStyle("puce", parent=_BASE, leftIndent=12, bulletIndent=2, spaceAfter=2),
    "note": ParagraphStyle("note", parent=_BASE, fontName=POLICE_ITALIQUE, fontSize=8.5,
                           leading=11, textColor=colors.HexColor(J["discret"]), spaceBefore=2,
                           spaceAfter=4),
    "cellule": ParagraphStyle("cellule", parent=_BASE, fontSize=8.5, leading=10.5),
    "entete": ParagraphStyle("entete", parent=_BASE, fontName=POLICE_GRAS, fontSize=8.5,
                             leading=10.5),
}


def _texte(texte) -> str:
    return escape(fmt.pour_pdf("" if texte is None else texte))


def paragraphe(texte: str, style: str = "texte") -> Paragraph:
    return Paragraph(_texte(texte), STYLES[style])


def section(titre: str) -> Paragraph:
    return paragraphe(titre, "section")


def sous_section(titre: str) -> Paragraph:
    return paragraphe(titre, "sous_section")


def note(texte: str) -> Paragraph:
    return paragraphe(texte, "note")


def puces(phrases: list[str]) -> list[Paragraph]:
    return [Paragraph(_texte(p), STYLES["puce"], bulletText="•") for p in phrases if p]


def tableau(entetes: list[str], lignes: list[list], largeurs: list[float] | None = None,
            gauche: int = 1, couleurs_lignes: dict[int, str] | None = None) -> Table:
    """Tableau sobre : en-tête teinté, filets fins, lignes alternées. Les `gauche` premières
    colonnes sont alignées à gauche, les autres (des nombres) à droite."""
    donnees = [[Paragraph(_texte(e), STYLES["entete"]) for e in entetes]]
    for ligne in lignes:
        donnees.append([Paragraph(_texte(v), STYLES["cellule"]) if i < gauche
                        else _texte(v) for i, v in enumerate(ligne)])
    if largeurs is not None:
        total = sum(largeurs)
        largeurs = [LARGEUR_UTILE * l / total for l in largeurs]
    table = Table(donnees, colWidths=largeurs, repeatRows=1)
    style = [
        ("FONT", (0, 0), (-1, -1), POLICE, 8.5),
        ("FONT", (0, 0), (-1, 0), POLICE_GRAS, 8.5),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(J["surface2"])),
        ("LINEBELOW", (0, 0), (-1, 0), 0.8, colors.HexColor(J["primaire"])),
        ("LINEBELOW", (0, 1), (-1, -1), 0.3, colors.HexColor(J["trait"])),
        ("ALIGN", (gauche, 0), (-1, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 2.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
    ]
    for i in range(2, len(donnees), 2):
        style.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor(J["fond"])))
    for i, couleur in (couleurs_lignes or {}).items():
        style.append(("LINEBEFORE", (0, i + 1), (0, i + 1), 2.5, colors.HexColor(couleur)))
    table.setStyle(TableStyle(style))
    return table


def indicateurs(paires: list[tuple[str, str, str]]) -> Table:
    """Rangée de chiffres clés : libellé, valeur, précision."""
    cellules = []
    for libelle, valeur, precision in paires:
        cellules.append([
            Paragraph(_texte(libelle), ParagraphStyle("k1", parent=_BASE, fontSize=8.5,
                                                      leading=10.5,
                                                      textColor=colors.HexColor(J["encre2"]))),
            Paragraph(_texte(valeur), ParagraphStyle("k2", parent=_BASE, fontName=POLICE_GRAS,
                                                     fontSize=12, leading=15)),
            Paragraph(_texte(precision), ParagraphStyle("k3", parent=_BASE, fontSize=8,
                                                        leading=10,
                                                        textColor=colors.HexColor(J["discret"]))),
        ])
    table = Table([cellules], colWidths=[LARGEUR_UTILE / len(paires)] * len(paires))
    table.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.4, colors.HexColor(J["trait"])),
        ("LINEAFTER", (0, 0), (-2, -1), 0.4, colors.HexColor(J["trait"])),
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(J["surface2"])),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    return table


# --------------------------------------------------------------------------
# Graphiques
# --------------------------------------------------------------------------
plt.rcParams.update({
    "font.family": "serif",
    "font.serif": ["Times New Roman", "Liberation Serif", "Nimbus Roman", "DejaVu Serif"],
    "font.size": 8.5, "axes.edgecolor": J["axe"], "axes.labelcolor": J["encre2"],
    "xtick.color": J["encre2"], "ytick.color": J["encre2"], "axes.spines.top": False,
    "axes.spines.right": False, "axes.grid": True, "grid.color": J["trait"],
    "grid.linewidth": 0.6, "legend.frameon": False, "axes.axisbelow": True,
    "axes.formatter.use_locale": False,
})


def _virgule(valeur, decimales: int = 1) -> str:
    return f"{valeur:.{decimales}f}".replace(".", ",").replace("-", "−")


def image(figure, hauteur_cm: float = 6.5) -> Image:
    tampon = io.BytesIO()
    figure.set_size_inches(LARGEUR_UTILE / cm / 2.54, hauteur_cm / 2.54)
    figure.tight_layout()
    figure.savefig(tampon, format="png", dpi=200)
    plt.close(figure)
    tampon.seek(0)
    return Image(tampon, width=LARGEUR_UTILE, height=hauteur_cm * cm)


def _format_axe(axe, decimales: int = 1, suffixe: str = "") -> None:
    from matplotlib.ticker import FuncFormatter
    axe.yaxis.set_major_formatter(FuncFormatter(lambda v, _: _virgule(v, decimales) + suffixe))


def graphique_courbes(variations: pd.DataFrame) -> Image:
    """Courbe du jour de chaque émetteur, en pour cent."""
    figure, axe = plt.subplots()
    for pays in config.PAYS:
        bloc = variations[variations["Pays"] == pays].dropna(subset=["Taux"])
        if bloc.empty:
            continue
        axe.plot(bloc["Maturité"], bloc["Taux"] * 100, marker="o", markersize=2.5,
                 linewidth=1.4, color=TEINTES[pays], label=pays)
    axe.set_xlabel("Maturité (années)")
    _format_axe(axe, 1, " %")
    axe.legend(ncol=4, fontsize=7.5, loc="upper center", bbox_to_anchor=(0.5, -0.2))
    return image(figure, 7.5)


def graphique_zone(zone: pd.DataFrame) -> Image:
    """Taux moyen de la zone par maturité : aujourd'hui, il y a une semaine et un mois."""
    figure, axe = plt.subplots()
    x = zone.index.to_numpy(float)
    for colonne, libelle, couleur, epaisseur in (("1 mois", "Il y a un mois", J["attenue"], 1.2),
                                                 ("1 semaine", "Il y a une semaine",
                                                  J["discret"], 1.2),
                                                 (None, "Dernière courbe", J["primaire"], 2.2)):
        valeurs = zone["Taux"] if colonne is None else zone["Taux"] - zone[colonne] / 10_000
        axe.plot(x, valeurs * 100, color=couleur, linewidth=epaisseur, marker="o",
                 markersize=2.5, label=libelle)
    axe.set_xlabel("Maturité (années)")
    _format_axe(axe, 1, " %")
    axe.legend(ncol=3, fontsize=7.5)
    return image(figure, 5.5)


def graphique_barres_temps(serie: pd.Series, unite: str, mise_en_avant=None,
                           largeur_jours: float = 5, hauteur_cm: float = 5.5) -> Image:
    figure, axe = plt.subplots()
    couleurs_barres = [J["primaire"] if mise_en_avant is not None and d == mise_en_avant
                       else J["attenue"] for d in serie.index]
    axe.bar(serie.index, serie.to_numpy(float), width=largeur_jours, color=couleurs_barres)
    _format_axe(axe, 0, f" {unite}")
    figure.autofmt_xdate()
    return image(figure, hauteur_cm)


def graphique_ligne(serie: pd.Series, decimales: int = 0, hauteur_cm: float = 5.5) -> Image:
    figure, axe = plt.subplots()
    axe.plot(serie.index, serie.to_numpy(float), color=J["primaire"], linewidth=1.6)
    _format_axe(axe, decimales)
    figure.autofmt_xdate()
    return image(figure, hauteur_cm)


def graphique_histogramme(resultats: np.ndarray, seuil: float, unite: str) -> Image:
    figure, axe = plt.subplots()
    axe.hist(resultats, bins=40, color=J["attenue"])
    axe.axvline(-seuil, color=J["critique"], linewidth=1.5,
                label=f"Valeur en risque 99 % : {_virgule(-seuil, 1)} {unite}")
    axe.set_xlabel(f"Résultat de la fenêtre ({unite})")
    axe.legend(fontsize=7.5)
    return image(figure, 5.5)


def graphique_barres_comparees(libelles: list[str], series: dict[str, np.ndarray],
                               hauteur_cm: float = 5.5) -> Image:
    figure, axe = plt.subplots()
    x = np.arange(len(libelles))
    largeur = 0.8 / max(len(series), 1)
    teintes = [J["primaire"], J["attenue"], J["serieux"]]
    for i, (nom, valeurs) in enumerate(series.items()):
        axe.bar(x + (i - (len(series) - 1) / 2) * largeur, valeurs, width=largeur,
                color=teintes[i % len(teintes)], label=nom)
    axe.set_xticks(x, libelles)
    _format_axe(axe, 2)
    if len(series) > 1:
        axe.legend(fontsize=7.5)
    return image(figure, hauteur_cm)


# --------------------------------------------------------------------------
# Document
# --------------------------------------------------------------------------
class _Toile(rl_canvas.Canvas):
    """Toile qui connaît le nombre total de pages pour écrire « page n sur N »."""

    titre_rapport = ""
    date_rapport = ""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._pages: list[dict] = []

    def showPage(self):  # noqa: N802 (nom imposé par ReportLab)
        self._pages.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._pages)
        for etat in self._pages:
            self.__dict__.update(etat)
            self._decor(total)
            super().showPage()
        super().save()

    def _decor(self, total: int) -> None:
        largeur, hauteur = A4
        self.saveState()
        self.setStrokeColor(colors.HexColor(J["primaire"]))
        self.setLineWidth(0.8)
        self.line(1.8 * cm, hauteur - 1.35 * cm, largeur - 1.8 * cm, hauteur - 1.35 * cm)
        self.setFillColor(colors.HexColor(J["encre2"]))
        self.setFont(POLICE_GRAS, 8.5)
        self.drawString(1.8 * cm, hauteur - 1.15 * cm, fmt.pour_pdf(
            f"{config.NOM} · {config.BASELINE}"))
        self.setFont(POLICE, 8.5)
        self.drawRightString(largeur - 1.8 * cm, hauteur - 1.15 * cm,
                             fmt.pour_pdf(f"{self.titre_rapport}, {self.date_rapport}"))
        self.setStrokeColor(colors.HexColor(J["trait"]))
        self.setLineWidth(0.4)
        self.line(1.8 * cm, 1.45 * cm, largeur - 1.8 * cm, 1.45 * cm)
        self.setFillColor(colors.HexColor(J["discret"]))
        self.setFont(POLICE, 7.5)
        self.drawString(1.8 * cm, 1.05 * cm, fmt.pour_pdf(config.MENTION_SOURCES))
        self.drawRightString(largeur - 1.8 * cm, 1.05 * cm,
                             f"page {self._pageNumber} sur {total}")
        self.restoreState()


def _produire(titre: str, date_texte: str, sujet: str, elements: list) -> bytes:
    tampon = io.BytesIO()
    document = SimpleDocTemplate(
        tampon, pagesize=A4, leftMargin=1.8 * cm, rightMargin=1.8 * cm, topMargin=1.8 * cm,
        bottomMargin=1.9 * cm, title=fmt.pour_pdf(f"{titre}, {date_texte}"),
        author=config.AUTEUR, subject=fmt.pour_pdf(sujet), creator="", producer="",
        keywords="", lang="fr-FR")
    toile = type("Toile", (_Toile,), {"titre_rapport": titre, "date_rapport": date_texte})
    document.build(elements, canvasmaker=toile)
    return tampon.getvalue()


def _entete(titre: str, sous_titre: str, historique: bool = False) -> list:
    elements = [paragraphe(titre, "titre"), paragraphe(sous_titre, "sous_titre")]
    if historique:
        elements.append(note(HISTORIQUE))
    return elements


HISTORIQUE = ("Rapport reconstitué : seules les données connues à la date du rapport sont "
              "utilisées. Les encours des titres sont ceux d'aujourd'hui, faute d'historique "
              "dans la source.")


# --------------------------------------------------------------------------
# Blocs communs aux notes de marché
# --------------------------------------------------------------------------
def _chiffres_cles(ctx: dict) -> Table:
    zone = ctx["courbes"]["zone"]
    trois_ans = zone.loc[3.0] if 3.0 in zone.index else None
    primaire = ctx["primaire"]["synthese"]
    secondaire = ctx["secondaire"]
    benchmark = ctx.get("benchmark") or {}
    politique = ctx.get("politique") or {}
    reel = politique.get("Taux réel")
    return indicateurs([
        ("Taux directeur BCEAO", fmt.pourcent(politique.get("Taux directeur"))
         if politique else fmt.ABSENT,
         (f"Guichet {fmt.pourcent(politique.get('Guichet de prêt marginal'))}"
          + (f" ; réel {fmt.pourcent(reel, 1, signe=True)}" if reel is not None else ""))
         if politique else ""),
        ("Zone à 3 ans", fmt.pourcent(trois_ans["Taux"]) if trois_ans is not None else fmt.ABSENT,
         (f"{fmt.points_base(trois_ans['1 semaine'])} sur une semaine"
          if trois_ans is not None else "")),
        ("Levé au primaire (Mds FCFA)", fmt.milliards(primaire.get("Retenu"), 1, False),
         f"{fmt.pluriel(primaire.get('Opérations', 0), 'adjudication')} dans la semaine"),
        ("Couverture médiane", fmt.fois(primaire.get("Couverture médiane")),
         "Soumissions sur enveloppe"),
        ("Échangé au secondaire (Mds FCFA)", fmt.milliards(secondaire["volume"], 1, False),
         f"Moyenne sur 12 semaines : {fmt.milliards(secondaire['moyenne_12'], 1)}"),
        ("Indice obligataire", fmt.nombre(benchmark.get("niveau")) if benchmark else fmt.ABSENT,
         (f"{fmt.pourcent(benchmark.get('annee'), 2, signe=True)} depuis janvier"
          if benchmark else "")),
    ])


def _politique(ctx: dict, detail: bool = False) -> list:
    """Section « Politique monétaire » : la lecture, et pour la revue les dernières
    réunions du Comité et l'inflation par pays."""
    bloc = ctx.get("politique") or {}
    if not bloc:
        return [paragraphe("Décisions de politique monétaire non disponibles.")]
    elements = [paragraphe(pmo.lire_politique(bloc))]
    if not detail:
        return elements
    reunions = bloc["Décisions"].sort_values("Date de réunion", ascending=False).head(6)
    lignes = [[fmt.date_courte(l["Date de réunion"]), l["Décision"] or fmt.ABSENT,
               fmt.pourcent(l["Taux directeur"]), fmt.pourcent(l["Guichet de prêt marginal"]),
               fmt.points_base(l["Variation (pb)"]) if l["Variation (pb)"] else "",
               fmt.date_courte(l["Date d'effet"]) if pd.notna(l["Date d'effet"]) else ""]
              for _, l in reunions.iterrows()]
    elements += [sous_section("Dernières réunions du Comité de Politique Monétaire"),
                 tableau(["Réunion", "Décision", "Taux directeur", "Guichet de prêt marginal",
                          "Variation", "Date d'effet"], lignes, [1.8, 1.6, 1.7, 2.3, 1.5, 1.8],
                         gauche=2)]
    par_pays = bloc.get("Inflation par pays")
    if par_pays is not None and len(par_pays):
        ordre = [p for p in [*config.PAYS, "UEMOA"] if p in par_pays.index]
        lignes = [[p, fmt.pourcent(par_pays[p], 1),
                   fmt.pourcent(bloc["Taux directeur"] - par_pays[p], 1, signe=True)]
                  for p in ordre]
        mois_inflation = bloc["Mois de l'inflation"]
        elements += [sous_section(f"Inflation sur un an, {fmt.mois_annee(mois_inflation)}"),
                     tableau(["Pays", "Inflation", "Taux directeur réel"], lignes, [3, 1.6, 2]),
                     note("Source : bulletin mensuel des statistiques de la BCEAO. Le taux "
                          "directeur réel est le taux directeur moins l'inflation du pays.")]
    return elements


def _signaux(ctx: dict, nombre: int = 8) -> list:
    signaux = ctx["signaux"][:nombre]
    if not signaux:
        return [paragraphe("Aucun signal : rien ne sort de l'ordinaire cette semaine.")]
    lignes = [[s.niveau, s.domaine, s.titre, s.detail] for s in signaux]
    couleurs_lignes = {i: NIVEAUX_COULEUR.get(s.niveau, J["discret"])
                       for i, s in enumerate(signaux)}
    elements = [tableau(["Niveau", "Domaine", "Signal", "Détail"], lignes, [2, 2.2, 5, 7.6],
                        gauche=4, couleurs_lignes=couleurs_lignes)]
    if len(ctx["signaux"]) > nombre:
        elements.append(note(f"{len(ctx['signaux']) - nombre} autres signaux de moindre "
                             "importance sont affichés dans l'application."))
    return elements


def _carte_des_taux(ctx: dict) -> Table:
    variations = ctx["courbes"]["variations"]
    tenors = sorted(variations["Maturité"].unique())
    lignes = []
    for pays in config.PAYS:
        bloc = variations[variations["Pays"] == pays].set_index("Maturité")
        if bloc.empty:
            continue
        ligne = [pays]
        for t in tenors:
            if t in bloc.index and pd.notna(bloc.at[t, "Taux"]):
                variation = bloc.at[t, "1 semaine"]
                ligne.append(f"{fmt.nombre(bloc.at[t, 'Taux'] * 100, 2)}"
                             + (f" ({fmt.points_base(variation)})"
                                if pd.notna(variation) and abs(variation) >= 0.5 else ""))
            else:
                ligne.append(fmt.ABSENT)
        lignes.append(ligne)
    return tableau(["Émetteur", *[fmt.tenor(t) for t in tenors]], lignes,
                   [2.6, *[1.55] * len(tenors)])


def _adjudications_semaine(ctx: dict) -> list:
    semaine = ctx["primaire"]["semaine"]
    if semaine.empty:
        return [paragraphe("Aucune adjudication cette semaine.")]
    lignes = [[fmt.date_courte(l["Date de l'opération"]), l["Pays"], l["Instruments"],
               fmt.milliards(l["Annoncé (Mds FCFA)"], 1, False),
               fmt.milliards(l["Retenu (Mds FCFA)"], 1, False),
               fmt.nombre(l["Taux de couverture"]), fmt.pourcent(l["Rendement moyen"]),
               fmt.points_base(l["Prime à l'émission (pb)"])]
              for _, l in semaine.sort_values("Date de l'opération").iterrows()]
    return [tableau(["Date", "Émetteur", "Titres", "Annoncé (Mds)", "Retenu (Mds)",
                     "Couverture", "Rendement", "Prime"], lignes,
                    [1.8, 2.4, 1.8, 1.7, 1.7, 1.5, 1.5, 1.3], gauche=3),
            paragraphe(com.lire_primaire(ctx["primaire"]["synthese"],
                                         precedente=ctx["primaire"]["precedente"]))]


def _agenda(ctx: dict) -> list:
    prochaines = ctx["agenda"]["prochaines"]
    elements = [paragraphe(com.lire_agenda(ctx["agenda"]))]
    if not prochaines.empty:
        lignes = [[fmt.date_courte(l["Date"]),
                   l["Pays"] if isinstance(l["Pays"], str) else fmt.ABSENT,
                   l["Instrument"], l["État attendu"],
                   fmt.milliards(l["Enveloppe (Mds FCFA)"], 1, False)]
                  for _, l in prochaines.iterrows()]
        elements.insert(0, tableau(["Date", "Émetteur", "Instrument", "État", "Enveloppe (Mds)"],
                                   lignes, [1.8, 2.4, 4.6, 1.8, 1.8], gauche=4))
    return elements


def _brvm(ctx: dict, nombre: int = 10) -> list:
    bloc = ctx.get("brvm") or {}
    if not bloc:
        return [paragraphe("Aucune cotation BRVM archivée.")]
    mouvements = bloc.get("mouvements", pd.DataFrame())
    if mouvements is None or mouvements.empty:
        return [paragraphe(f"Séance du {fmt.date_courte(bloc['date'])} : "
                           f"{fmt.pluriel(bloc['lignes'], 'ligne cotée', 'lignes cotées')}, "
                           "aucun cours n'a bougé depuis la séance précédente.")]
    lignes = [[l["Code"], l["Nom"], fmt.nombre(l["Cours précédent"], 0), fmt.nombre(l["Cours"], 0),
               fmt.pourcent(l["Variation"], 2, signe=True)]
              for _, l in mouvements.head(nombre).iterrows()]
    return [paragraphe(f"Séance du {fmt.date_courte(bloc['date'])} comparée à celle du "
                       f"{fmt.date_courte(bloc['veille'])} : "
                       f"{fmt.pluriel(bloc['lignes_en_mouvement'], 'ligne a', 'lignes ont')} "
                       f"bougé sur {bloc['lignes']} cotées."),
            tableau(["Code", "Obligation", "Cours précédent", "Cours", "Variation"], lignes,
                    [1.8, 5.5, 2, 2, 1.7], gauche=2)]


# --------------------------------------------------------------------------
# Note quotidienne
# --------------------------------------------------------------------------
def note_quotidienne(ctx: dict, jour=None) -> bytes:
    """Note de deux à trois pages : ce qu'il faut savoir du marché ce jour-là."""
    jour = pd.Timestamp(jour if jour is not None else pd.Timestamp.today()).normalize()
    elements = _entete("Note quotidienne", f"Marché des titres publics de l'UMOA, "
                                           f"{fmt.date_longue(jour)}", ctx.get("historique", False))
    elements += [_chiffres_cles(ctx), Spacer(1, 6),
                 section("À retenir"), *puces(com.faits_marquants(ctx)),
                 section("Signaux du jour"), *_signaux(ctx, 6),
                 section("Politique monétaire"), *_politique(ctx),
                 section("Carte des taux souverains"),
                 note(f"Taux en pour cent de la dernière courbe publiée "
                      f"({fmt.date_courte(ctx['courbes']['date'])}) et, entre parenthèses, "
                      "variation sur une semaine."),
                 _carte_des_taux(ctx), Spacer(1, 4), graphique_zone(ctx["courbes"]["zone"]),
                 section("Adjudications de la semaine"), *_adjudications_semaine(ctx),
                 section(f"Séances des {ctx['agenda']['horizon_jours']} prochains jours"),
                 *_agenda(ctx),
                 section("Mouvements de cours à la BRVM"), *_brvm(ctx, 8)]
    return _produire("Note quotidienne", fmt.date_courte(jour),
                     "Note quotidienne du marché des titres publics de l'UMOA", elements)


# --------------------------------------------------------------------------
# Revue hebdomadaire
# --------------------------------------------------------------------------
def revue_hebdomadaire(ctx: dict) -> bytes:
    """Revue d'environ cinq pages : la semaine écoulée, marché par marché."""
    debut, fin = ctx["semaine"]
    periode = f"semaine du {fmt.date_courte(debut)} au {fmt.date_courte(fin)}"
    source = ca.courbes()
    courbes_ = ctx["courbes"]
    elements = _entete("Revue hebdomadaire",
                       f"Marché des titres publics de l'UMOA, {periode}",
                       ctx.get("historique", False))
    elements += [_chiffres_cles(ctx), Spacer(1, 6), section("Synthèse"),
                 *puces(com.faits_marquants(ctx)), section("Signaux de la semaine"),
                 *_signaux(ctx, 10), PageBreak()]

    # Courbes
    elements += [section("Courbes de taux"),
                 paragraphe(com.lire_zone(courbes_)), paragraphe(com.lire_mouvements(courbes_)),
                 sous_section(f"Courbes par émetteur au {fmt.date_courte(courbes_['date'])}"),
                 graphique_courbes(courbes_["variations"]),
                 sous_section("Variations sur un mois (pb)")]
    variations = courbes_["variations"]
    tenors = sorted(variations["Maturité"].unique())
    lignes = []
    for pays in config.PAYS:
        bloc = variations[variations["Pays"] == pays].set_index("Maturité")
        if not bloc.empty:
            lignes.append([pays, *[fmt.points_base(bloc.at[t, "1 mois"]) if t in bloc.index
                                   else fmt.ABSENT for t in tenors]])
    elements.append(tableau(["Émetteur", *[fmt.tenor(t) for t in tenors]], lignes,
                            [2.6, *[1.5] * len(tenors)]))
    pentes = courbes_["pentes"]
    positions = ca.tableau_positions(source, 3.0, courbes_["date"]).set_index("Pays")
    lignes = []
    for pays in pentes.index:
        position = positions.loc[pays] if pays in positions.index else None
        lignes.append([pays, fmt.points_base(pentes.at[pays, "Pente 2-10 ans"]),
                       com.qualifier_pente(pentes.at[pays, "Pente 2-10 ans"]),
                       fmt.pourcent(position["Niveau"]) if position is not None else fmt.ABSENT,
                       (f"{fmt.pourcent(position['Minimum'])} à {fmt.pourcent(position['Maximum'])}"
                        if position is not None else fmt.ABSENT),
                       fmt.nombre(position["Rang centile"], 0) if position is not None
                       else fmt.ABSENT])
    elements += [sous_section("Forme des courbes et position historique du 3 ans"),
                 tableau(["Émetteur", "Pente 2-10 ans", "Forme", "3 ans", "Fourchette sur 2 ans",
                          "Rang centile"], lignes, [2.6, 1.7, 3.2, 1.4, 3, 1.5], gauche=3),
                 note("Rang centile : part des observations des deux dernières années inférieures "
                      "ou égales au taux actuel (100 : plus haut de la période)."),
                 PageBreak()]

    # Marché primaire
    primaire = ctx["primaire"]
    ops = primaire["operations"]
    elements += [section("Marché primaire"), *_adjudications_semaine(ctx),
                 paragraphe(com.lire_annee_primaire(primaire["annee"],
                                                    primaire["annee_precedente"],
                                                    ctx["date"].year))]
    if not ops.empty:
        limite = (pd.Timestamp(fin) - pd.DateOffset(months=12)).to_period("M").to_timestamp()
        mensuel = (ops[ops["Mois de l'opération"] >= limite]
                   .groupby("Mois de l'opération")["Retenu (Mds FCFA)"].sum())
        if not mensuel.empty:
            elements += [sous_section("Levées mensuelles sur douze mois (Mds FCFA)"),
                         graphique_barres_temps(mensuel, "Mds", mensuel.index.max(), 20)]
    grille = marche.grille_des_taux(primaire["detail"], ctx["date"])
    if not grille.empty:
        lignes = [[pays, *[fmt.nombre(grille.at[pays, t] * 100, 2)
                           if pd.notna(grille.at[pays, t]) else "" for t in grille.columns]]
                  for pays in grille.index]
        elements += [sous_section("Grille des rendements servis sur trois mois (%)"),
                     tableau(["Émetteur", *[fmt.tenor(t) for t in grille.columns]], lignes,
                             [2.6, *[1.5] * len(grille.columns)]),
                     note("Dernier rendement actuariel servi par émetteur et maturité standard ; "
                          "les bons sont convertis en rendement actuariel.")]
    elements.append(PageBreak())

    # Marché secondaire
    secondaire = ctx["secondaire"]
    elements += [section("Marché secondaire"), paragraphe(com.lire_secondaire(secondaire))]
    if len(secondaire["serie_hebdo"]):
        elements += [sous_section("Volume échangé par semaine (Mds FCFA)"),
                     graphique_barres_temps(secondaire["serie_hebdo"], "Mds",
                                            secondaire["serie_hebdo"].index.max(), 5)]
    gros = secondaire["plus_echanges"]
    if not gros.empty:
        lignes = [[fmt.date_courte(l["Date de transaction"]), l["ISIN"], l["Pays"],
                   fmt.duree(l["Maturité résiduelle (années)"]),
                   fmt.milliards(l["Volume global (Mds FCFA)"], 2, False),
                   fmt.pourcent(l["Rendement retenu"]), fmt.points_base(l["Écart Z (pb)"])]
                  for _, l in gros.head(8).iterrows()]
        elements += [sous_section("Plus gros échanges de la semaine"),
                     tableau(["Date", "ISIN", "Émetteur", "Maturité", "Volume (Mds)", "Rendement",
                              "Écart à la courbe"], lignes, [1.7, 2.6, 2.3, 1.5, 1.6, 1.5, 1.8],
                             gauche=3)]
    semaine = secondaire["semaine"].dropna(subset=["Écart Z (pb)"])
    if not semaine.empty:
        ecarts = semaine.reindex(semaine["Écart Z (pb)"].abs().sort_values(ascending=False)
                                 .index).head(8)
        lignes = [[l["ISIN"], l["Pays"], fmt.duree(l["Maturité résiduelle (années)"]),
                   fmt.pourcent(l["Rendement retenu"]), fmt.pourcent(l["Taux courbe"]),
                   fmt.points_base(l["Écart Z (pb)"])] for _, l in ecarts.iterrows()]
        elements += [sous_section("Écarts à la courbe les plus marqués"),
                     tableau(["ISIN", "Émetteur", "Maturité", "Rendement", "Courbe", "Écart"],
                             lignes, [2.6, 2.3, 1.5, 1.5, 1.5, 1.5], gauche=2),
                     note("Écart Z : écart constant qui, ajouté à la courbe zéro-coupon de "
                          "l'émetteur, retrouve le prix de la transaction.")]
    elements.append(PageBreak())

    # Agenda et indice
    elements += [section("Politique monétaire"), *_politique(ctx, detail=True),
                 section("Agenda et offre nette"), *_agenda(ctx)]
    offre = marche.offre_nette(marche.titres(), ctx.get("jour", pd.Timestamp.today().normalize()),
                               4, agenda=ctx["agenda"]["tout"] if ctx.get("historique") else None)
    if not offre.empty:
        par_pays = offre.groupby("Pays")[["Émissions (Mds FCFA)", "Tombées (Mds FCFA)",
                                          "Offre nette (Mds FCFA)"]].sum()
        par_pays = par_pays.reindex([p for p in config.PAYS if p in par_pays.index])
        lignes = [[pays, fmt.milliards(l["Émissions (Mds FCFA)"], 1, False),
                   fmt.milliards(l["Tombées (Mds FCFA)"], 1, False),
                   fmt.milliards(l["Offre nette (Mds FCFA)"], 1, False, signe=True)]
                  for pays, l in par_pays.iterrows()]
        elements += [sous_section("Offre nette des quatre semaines à venir (Mds FCFA)"),
                     tableau(["Émetteur", "Émissions programmées", "Tombées", "Offre nette"],
                             lignes, [3, 2.2, 2, 2]),
                     note("Les enveloppes des séances seulement planifiées sont indicatives.")]
    benchmark = ctx.get("benchmark") or {}
    elements.append(section("Indice obligataire"))
    if benchmark:
        serie = benchmark["serie"].set_index("Date")["Indice obligataire (30/70)"]
        elements += [paragraphe(com.lire_benchmark(benchmark)),
                     graphique_ligne(serie.tail(60), 0),
                     note("Indice composite : 30 % d'obligations cotées à la BRVM, 70 % de titres "
                          "non cotés.")]
    else:
        elements.append(paragraphe("Indice indisponible."))
    return _produire("Revue hebdomadaire", fmt.date_courte(fin),
                     f"Revue hebdomadaire du marché des titres publics de l'UMOA, {periode}",
                     elements)


# --------------------------------------------------------------------------
# Rapport de risque
# --------------------------------------------------------------------------
HORIZONS_RISQUE = {"Une semaine": 7, "Un mois": 28, "Trois mois": 91}


def rapport_risque(positions: pd.DataFrame, nom: str, limites: dict | None = None,
                   ctx: dict | None = None) -> bytes:
    """Rapport d'environ cinq pages sur le risque du portefeuille `positions`."""
    date = marche.date_de_valorisation(ctx["date"] if ctx else None)
    historique = date < marche.date_de_reference()
    titre = "Rapport de risque"
    univers = marche.univers_a_date(date)
    valorise = pf.valoriser(positions, univers)
    elements = _entete(titre, f"{nom}, valorisé au {fmt.date_longue(date)}", historique)
    if historique:
        elements.append(note("Les positions sont celles du portefeuille actuel ; les titres "
                             "non encore émis à cette date sont écartés."))
    source = ca.courbes()
    livre = pf.construire_livre(valorise, "Nominal (FCFA)", source) if not valorise.empty else None
    if livre is None:
        elements += [section("Synthèse"),
                     paragraphe("Aucune position valorisable : le portefeuille est vide, ou ses "
                                "titres sont échus ou hors du périmètre des titres souverains "
                                "issus des adjudications.")]
        rejets = valorise.attrs.get("rejets", [])
        if rejets:
            elements.append(note("Codes non valorisés : " + ", ".join(map(str, rejets))))
        return _produire(titre, fmt.date_courte(date), f"Rapport de risque, {nom}", elements)

    resume = pf.synthese(valorise)
    # Seules les fenêtres achevées à la date du rapport : rien de ce qui a suivi.
    simulations = {}
    for h, j in HORIZONS_RISQUE.items():
        simulation = risque.simulation_historique(livre, source, j)
        simulations[h] = simulation[simulation.index <= date]
    vars_ = {h: risque.valeur_en_risque(s, livre.valeur) for h, s in simulations.items()}
    var_mois = vars_["Un mois"]
    controle = pf.controler(valorise, limites, var_mois.get("VaR 99 % (part)"))

    # Synthèse
    elements += [indicateurs([
        ("Valeur", fmt.montant(resume["Valeur"]), fmt.pluriel(resume["Lignes"], "ligne")),
        ("Rendement", fmt.pourcent(resume["Rendement"]), "Moyenne pondérée par la valeur"),
        ("Duration", fmt.nombre(resume["Duration"]), f"Vie moyenne : "
                                                     f"{fmt.duree(resume['Vie moyenne'])}"),
        ("Perte pour +100 pb", fmt.montant(resume["DV01"] * 100),
         fmt.pourcent(resume["Duration"] / 100, 2) + " de la valeur"),
        ("Valeur en risque 99 %, un mois", fmt.pourcent(var_mois.get("VaR 99 % (part)"), 2),
         fmt.montant(var_mois.get("VaR 99 %"))),
    ]), Spacer(1, 6), section("Synthèse"), paragraphe(com.lire_portefeuille(resume)),
        paragraphe(com.lire_concentration(resume))]
    rejets = valorise.attrs.get("rejets", [])
    if rejets:
        elements.append(note(f"{fmt.pluriel(len(rejets), 'ligne')} non valorisée(s) et exclue(s) "
                             f"du rapport : {', '.join(map(str, rejets))}."))

    # Limites
    lignes, couleurs_lignes = [], {}
    statuts = {pf.CONFORME: J["bon"], pf.PROCHE: J["attention"], pf.DEPASSEMENT: J["critique"]}
    for i, (_, l) in enumerate(controle.iterrows()):
        mise_en_forme = ((lambda v: fmt.pourcent(v, 1)) if l["Nature"] == "ratio"
                         else (lambda v: fmt.nombre(v, 2)))
        lignes.append([l["Règle"], l["Détail"], l["Statut"], mise_en_forme(l["Seuil"]),
                       mise_en_forme(l["Mesure"])])
        couleurs_lignes[i] = statuts.get(l["Statut"], J["discret"])
    elements += [section("Limites de gestion"), paragraphe(com.lire_limites(controle)),
                 tableau(["Règle", "Détail", "Statut", "Seuil", "Mesure"], lignes,
                         [5, 4, 2, 1.3, 1.3], gauche=3, couleurs_lignes=couleurs_lignes)]

    # Expositions
    elements += [section("Expositions face à l'univers")]
    for cle, ordre, libelle in (("Pays", config.PAYS, "Par émetteur"),
                                ("Classe de maturité", config.CLASSES_MATURITE[1],
                                 "Par maturité résiduelle")):
        expositions = pf.expositions(valorise, cle, univers, ordre)
        lignes = [[l[cle], fmt.entier(l["Lignes"]), fmt.pourcent(l["Poids"], 1),
                   fmt.pourcent(l["Poids de l'univers"], 1),
                   fmt.nombre(l["Écart de poids"] * 100, 1, signe=True),
                   fmt.nombre(l["Contribution à la duration"], 2),
                   fmt.nombre(l["Écart de duration"], 2, signe=True)]
                  for _, l in expositions.iterrows()]
        elements += [sous_section(libelle),
                     tableau([cle if cle != "Pays" else "Émetteur", "Lignes", "Poids",
                              "Univers", "Écart (points)", "Contribution à la duration",
                              "Écart de duration"], lignes, [3, 1.1, 1.3, 1.3, 1.6, 2.2, 1.8]),
                     paragraphe(com.lire_ecart_univers(expositions, cle))]

    # Sensibilités
    mesures = pf.sensibilites_cles(livre)
    par_tenor = mesures.sum(axis=0) / (livre.valeur * 1e-4)
    livre_univers = pf.construire_livre(univers, "Encours (Mds FCFA)", source)
    series = {"Portefeuille": par_tenor.to_numpy()}
    if livre_univers is not None:
        reference = pf.sensibilites_cles(livre_univers)
        series["Univers"] = (reference.sum(axis=0) / (livre_univers.valeur * 1e-4)
                             ).reindex(par_tenor.index).to_numpy()
    duration = float(par_tenor.sum())
    principal = par_tenor.idxmax()
    elements += [section("Sensibilités par maturité"),
                 paragraphe(f"Le risque est concentré sur le taux à {fmt.duree(principal)} "
                            f"({fmt.pourcent(par_tenor.max() / duration, 0)} de la duration). "
                            f"Une hausse de 100 pb de toutes les courbes coûterait environ "
                            f"{fmt.montant(resume['DV01'] * 100)}."),
                 graphique_barres_comparees([fmt.tenor(t) for t in par_tenor.index], series),
                 note("Duration portée par chaque taux clé : la perte, en pour cent de la valeur, "
                      "si ce seul taux monte de 100 pb chez tous les émetteurs.")]
    par_pays = mesures.sum(axis=1)
    lignes = [[pays, fmt.montant(v), fmt.pourcent(v / resume["DV01"], 0)]
              for pays, v in par_pays.sort_values(ascending=False).items()]
    elements.append(KeepTogether([sous_section("Perte pour +1 pb par émetteur"),
                                  tableau(["Émetteur", "Perte pour +1 pb", "Part"], lignes,
                                          [3, 2, 1.2])]))

    # Valeur en risque
    lignes = []
    for horizon, resultat in vars_.items():
        if not resultat:
            lignes.append([horizon, *[fmt.ABSENT] * 5])
            continue
        lignes.append([horizon, fmt.pourcent(resultat["VaR 95 % (part)"], 2),
                       fmt.pourcent(resultat["VaR 99 % (part)"], 2),
                       fmt.montant(resultat["VaR 99 %"]),
                       fmt.pourcent(resultat["Perte moyenne au-delà 99 % (part)"], 2),
                       fmt.entier(resultat["Observations"])])
    elements += [section("Valeur en risque historique"),
                 tableau(["Horizon", "95 %", "99 %", "99 % en montant", "Perte moyenne au-delà",
                          "Fenêtres"], lignes, [2.2, 1.4, 1.4, 2.2, 2.4, 1.4]),
                 paragraphe(com.lire_var(var_mois, 28))]
    if var_mois:
        elements.append(graphique_histogramme(simulations["Un mois"]["Total"].to_numpy() / 1e6,
                                              var_mois["VaR 99 %"] / 1e6, "M FCFA"))
        queue = risque.contributions_a_la_queue(simulations["Un mois"], 0.99)
        lignes = [[l["Pays"], fmt.montant(l["Contribution"]), fmt.pourcent(l["Part"], 0)]
                  for _, l in queue.sort_values("Contribution", ascending=False).iterrows()]
        elements.append(KeepTogether([
            sous_section("Qui porte les pertes extrêmes (un mois, 99 %)"),
            tableau(["Émetteur", "Perte moyenne dans la queue", "Part"], lignes, [3, 2.4, 1.2])]))
    elements.append(note("Simulation historique : chaque variation de courbe observée depuis 2019 "
                         "sur l'horizon est appliquée aux courbes d'aujourd'hui et le portefeuille "
                         "est revalorisé ligne à ligne. Les courbes publiées restent souvent "
                         "inchangées d'une semaine à l'autre, ce qui sous-estime le risque aux "
                         "horizons courts ; le risque de défaut n'est pas mesuré."))

    # Tests de résistance
    scenarios = risque.bibliotheque(source, resume["Premier émetteur"])
    resultats = risque.tableau_scenarios(livre, scenarios)
    lignes = [[l["Scénario"], l["Famille"], fmt.pourcent(l["Variation"], 2, signe=True),
               fmt.montant(l["Résultat"], signe=True)]
              for _, l in resultats.sort_values("Résultat").iterrows()]
    elements += [section("Tests de résistance"),
                 paragraphe(com.lire_scenarios(resultats)),
                 tableau(["Scénario", "Famille", "Variation", "Résultat"], lignes,
                         [7.5, 2.2, 1.6, 2.2], gauche=2),
                 note("Revalorisation complète du portefeuille sous chaque déformation de courbe ; "
                      "les écarts des titres à leur courbe sont tenus constants.")]

    # Liquidité
    delais = pf.delais_de_cession(valorise)
    profil = pf.profil_de_cession(delais)
    lignes = [[l["Tranche"], fmt.pourcent(l["Part"], 0), fmt.pourcent(l["Part cumulée"], 0)]
              for _, l in profil.iterrows()]
    elements += [KeepTogether([section("Liquidité"),
                               paragraphe(com.lire_liquidite(profil, resume)),
                               tableau(["Délai de cession", "Part", "Part cumulée"], lignes,
                                       [4, 1.5, 1.5])]),
                 note("Hypothèse : on ne traite pas plus de 25 % du volume mensuel moyen de "
                      "chaque titre sur douze mois.")]

    # Attribution
    debut = source.date_anterieure(date, 91)
    elements.append(section("Attribution sur trois mois"))
    if debut is not None and pd.notna(debut):
        detail = att.attribuer(valorise, "Nominal (FCFA)", debut, date, source)
        synthese_att = att.synthese(detail)
        elements.append(paragraphe(com.lire_attribution(synthese_att, debut, date)))
        if synthese_att:
            lignes = [[effet, fmt.pourcent(synthese_att[f"{effet} (part)"], 2, signe=True),
                       fmt.montant(synthese_att[effet], signe=True)] for effet in att.EFFETS]
            lignes.append(["Total", fmt.pourcent(synthese_att["Rendement"], 2, signe=True),
                           fmt.montant(synthese_att["Résultat"], signe=True)])
            elements.append(tableau(["Effet", "En part de la valeur", "En montant"], lignes,
                                    [3, 2, 2]))
    else:
        elements.append(paragraphe("Pas de courbe publiée assez ancienne pour cette période."))

    # Annexe
    lignes = [[l["ISIN"], l["Pays"], fmt.duree(l["Maturité (années)"]),
               fmt.montant(l["Nominal (FCFA)"]), fmt.montant(l["Valeur (FCFA)"]),
               fmt.pourcent(l["Poids"], 1), fmt.pourcent(l["Rendement"]),
               fmt.nombre(l["Duration"]), l["Liquidité"]]
              for _, l in valorise.iterrows()]
    elements += [PageBreak(), section("Annexe : positions"),
                 tableau(["ISIN", "Émetteur", "Maturité", "Nominal", "Valeur", "Poids",
                          "Rendement", "Duration", "Liquidité"], lignes,
                         [2.4, 2.1, 1.3, 1.7, 1.7, 1.1, 1.3, 1.1, 1.8], gauche=2)]
    return _produire(titre, fmt.date_courte(date), f"Rapport de risque, {nom}", elements)
