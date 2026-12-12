"""Contrôle de qualité des données de Scraper-UMOA-Titres, sans réseau.

    python .claude/skills/umoa-qualite-donnees/scripts/controler_donnees.py
    python .claude/skills/umoa-qualite-donnees/scripts/controler_donnees.py --section fraicheur taux --detail

Sections : fraicheur, structure, doublons, taux, primaire, brvm, benchmark, collecte.
Chaque constat a un niveau : erreur (donnée fausse ou inutilisable), alerte (à vérifier), info.
Code de sortie 1 s'il y a au moins une erreur.
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "umoa-donnees" / "scripts"))
import donnees as d  # noqa: E402

C = d.chargement


@dataclass
class Constat:
    section: str
    niveau: str
    libelle: str
    exemples: list = field(default_factory=list)


def _c(section, niveau, libelle, exemples=None) -> Constat:
    return Constat(section, niveau, libelle, [] if exemples is None else list(exemples))


def _lignes(df: pd.DataFrame) -> list[str]:
    """Lignes d'exemple lisibles (valeurs manquantes comprises)."""
    return [" | ".join(map(str, r)) for r in df.itertuples(index=False)]


# Ancienneté maximale attendue, en jours calendaires, avant alerte. Les données d'umoatitres.org
# arrivent par un relevé navigateur chaque vendredi soir : la courbe du vendredi précédent
# (7 jours) et les adjudications de la semaine ; le calendrier, par trimestre.
SEUILS_FRAICHEUR = {"Marché secondaire": 14, "Courbes de taux": 17, "Cotations BRVM": 5,
                    "Marché primaire": 21, "Calendrier": 35}
#: Même valeur que utils.RELEVE_NAVIGATEUR_VALIDITE_JOURS.
VALIDITE_RELEVE_JOURS = 10

COLONNES = {
    "marche_secondaire": ["Date de transaction", "ISIN", "Prix moyen", "Rendement moyen", "Pays",
                          "Doublon", "Rendement nul ou négatif", "Score qualité"],
    "emissions_primaire": ["Catégorie", "Pays", "Date de l'opération", "Montant retenu (Mds FCFA)",
                           "Premier titre de l'opération", "Montant annoncé opération (Mds FCFA)",
                           "Taux marginal (déc.)"],
    "emissions_primaire_retenues": ["Date de l'opération", "Rendement moyen pondéré (%)",
                                    "Montant retenu (millions FCFA)", "Premier titre de l'opération"],
    "courbes_taux": ["Date", "Pays", "Maturité (années)", "Taux zéro coupon"],
    "brvm_obligations": ["Date de cotation", "Code obligation", "Cours du jour", "Taux facial"],
    "calendrier": ["Date", "Statut", "Pays", "Instrument"],
    "benchmark": ["Date", "Indice obligataire (30/70)", "Indice coté", "Indice non coté", "Couverture"],
}


def fraicheur() -> list[Constat]:
    out = []
    ref = pd.Timestamp.today().normalize()
    for _, r in C.fraicheur().iterrows():
        src, der = r["Source"], r["Dernière donnée"]
        if pd.isna(der):
            out.append(_c("fraicheur", "erreur", f"{src} : aucune date lisible"))
            continue
        if src in ("Marché primaire", "Calendrier"):
            passees = (C.emissions_primaire().query("Catégorie == 'Passée'")["Date de l'opération"]
                       if src == "Marché primaire" else C.calendrier().query("Date <= @ref")["Date"])
            der = passees.max()
        age = (ref - der).days
        niveau = "alerte" if age > SEUILS_FRAICHEUR[src] else "info"
        out.append(_c("fraicheur", niveau, f"{src} : dernière donnée passée le {der:%d/%m/%Y} ({age} j)"))
    return out


def structure() -> list[Constat]:
    out = []
    for nom, cols in COLONNES.items():
        df = getattr(C, nom)()
        if df.empty:
            out.append(_c("structure", "erreur", f"{nom} : fichier vide ou absent"))
            continue
        manquantes = [c for c in cols if c not in df.columns]
        if manquantes:
            out.append(_c("structure", "erreur", f"{nom} : colonnes absentes", manquantes))
    return out


def doublons() -> list[Constat]:
    out = []
    for nom, cle in (("courbes_taux", ["Date", "Pays", "Maturité (années)"]),
                     ("brvm_obligations", ["Date de cotation", "Code obligation"]),
                     ("marche_secondaire", None)):
        df = getattr(C, nom)()
        dup = df[df.duplicated(subset=cle, keep=False)]
        if len(dup):
            out.append(_c("doublons", "alerte", f"{nom} : {len(dup)} lignes en double"
                          + (f" sur {', '.join(cle)}" if cle else " (toutes colonnes)"),
                          _lignes(dup.head(5))))
    return out


def _hors_bornes(serie: pd.Series, bas: float, haut: float) -> pd.Series:
    s = pd.to_numeric(serie, errors="coerce")
    return s[(s < bas) | (s > haut)]


def taux() -> list[Constat]:
    out = []
    ct = C.courbes_taux()
    for col in ("Taux zéro coupon", "Taux après lissage"):
        h = _hors_bornes(ct[col], 0, 0.25)
        if len(h):
            out.append(_c("taux", "erreur", f"courbes : {col} hors de [0 ; 25 %] (pourcentage au lieu de décimal ?)",
                          _lignes(ct.loc[h.index, ["Date", "Pays", "Maturité", col]].head(5))))
    der = ct[ct["Date"] == ct["Date"].max()]
    vides = der.groupby("Pays")["Taux zéro coupon"].apply(lambda s: s.isna().mean())
    for pays, part in vides[vides > 0.5].items():
        out.append(_c("taux", "alerte", f"courbes : {pays}, {part:.0%} des points vides sur la dernière date"))
    ms = C.marche_secondaire()
    h = _hors_bornes(ms["Rendement moyen"], 0, 0.30)
    if len(h):
        out.append(_c("taux", "alerte", f"secondaire : {len(h)} rendements hors de [0 ; 30 %]",
                      _lignes(ms.loc[h.index, ["Date de transaction", "ISIN", "Rendement moyen"]].head(5))))
    h = _hors_bornes(ms["Prix moyen"], 0.5, 1.5)
    if len(h):
        out.append(_c("taux", "alerte", f"secondaire : {len(h)} prix moyens hors de [50 % ; 150 %] du nominal",
                      _lignes(ms.loc[h.index, ["Date de transaction", "ISIN", "Prix moyen"]].head(5))))
    return out


def primaire() -> list[Constat]:
    out = []
    p = C.emissions_primaire()
    passees = p[p["Catégorie"] == "Passée"]
    premier = passees[passees["Premier titre de l'opération"] == True]  # noqa: E712
    ops = passees["Opération"].nunique() if "Opération" in passees else None
    if ops is not None and len(premier) != ops:
        out.append(_c("primaire", "erreur",
                      f"{ops} opérations passées mais {len(premier)} lignes « premier titre » : "
                      "les agrégats par opération seraient faux"))
    retenu = pd.to_numeric(passees["Montant retenu (Mds FCFA)"], errors="coerce")
    soumis = pd.to_numeric(passees["Montant soumis (Mds FCFA)"], errors="coerce")
    # Les rachats sont saisis en montants négatifs : seules les émissions (montants positifs) comptent.
    emissions = (retenu > 0) & (soumis > 0)
    exces = passees[emissions & (retenu - soumis > 0.001)]
    rachats = int(((retenu < 0) | (soumis < 0)).sum())
    if rachats:
        out.append(_c("primaire", "info", f"{rachats} lignes de rachat (montants négatifs), exclues des "
                      "contrôles de montants"))
    if len(exces):
        out.append(_c("primaire", "alerte", f"{len(exces)} titres avec un montant retenu supérieur au soumis",
                      _lignes(exces[["Date de l'opération", "Pays", "ISIN"]].head(5))))
    h = _hors_bornes(passees["Taux marginal (déc.)"], 0, 0.25)
    if len(h):
        out.append(_c("primaire", "alerte", f"{len(h)} taux marginaux hors de [0 ; 25 %]"))
    return out


def brvm() -> list[Constat]:
    out = []
    b = C.brvm_obligations()
    cours = pd.to_numeric(b["Cours du jour"], errors="coerce")
    cols = ["Date de cotation", "Code obligation", "Cours du jour"]
    # Nominal de 10 000 FCFA ; une obligation amortie cote sur son capital restant dû, donc bas.
    nuls = b[cours <= 0]
    if len(nuls):
        out.append(_c("brvm", "alerte", f"{len(nuls)} cours à 0 (titre sans cours de référence publié) : "
                      "à exclure de tout calcul de prix ou de rendement", _lignes(nuls[cols].head(5))))
    hauts = b[cours > 12_000]
    if len(hauts):
        out.append(_c("brvm", "alerte", f"{len(hauts)} cours au-dessus de 12 000 FCFA (120 % du nominal)",
                      _lignes(hauts[cols].head(5))))
    bas = b[(cours > 0) & (cours < 5_000)]
    if len(bas):
        out.append(_c("brvm", "info", f"{len(bas)} cours sous 5 000 FCFA : obligations amorties, cotées sur "
                      "le capital restant dû", _lignes(bas[cols].head(5))))
    h = _hors_bornes(b["Taux facial"], 0, 0.15)
    if len(h):
        out.append(_c("brvm", "erreur", f"{len(h)} taux faciaux hors de [0 ; 15 %]"))
    return out


def benchmark() -> list[Constat]:
    out = []
    bm = C.benchmark()
    if bm.empty:
        return [_c("benchmark", "erreur", "benchmark absent")]
    if bm["Date"].max() > pd.Timestamp.today():
        out.append(_c("benchmark", "erreur", f"date future dans le benchmark : {bm['Date'].max():%d/%m/%Y}"))
    trous = bm[bm["Indice obligataire (30/70)"].isna()]
    if len(trous):
        out.append(_c("benchmark", "erreur", f"{len(trous)} mois sans valeur d'indice", trous["Mois"].astype(str)))
    r = pd.to_numeric(bm["Rendement obligataire"], errors="coerce")
    forts = bm[r.abs() > 0.05]
    if len(forts):
        out.append(_c("benchmark", "alerte", f"{len(forts)} rendements mensuels de plus de 5 %",
                      forts["Mois"].astype(str)))
    partiels = bm[~bm["Couverture"].astype(str).isin(["Base", "Coté + non coté"])]
    if len(partiels):
        out.append(_c("benchmark", "info", f"{len(partiels)} mois sans les deux sous-indices (colonne Couverture)",
                      partiels["Mois"].astype(str).head(10)))
    return out


def collecte() -> list[Constat]:
    chemin = d.DATA / "sources_conformite.json"
    if not chemin.exists():
        return [_c("collecte", "info", "journal de conformité absent : écrit à la prochaine collecte")]
    out = []
    journal = json.loads(chemin.read_text(encoding="utf-8"))
    releve = _releve_navigateur(journal)
    for dom, j in journal.items():
        # umoatitres.org interdit ses données aux programmes depuis le 25/11/2026 : la collecte de
        # nuit ne le lit plus (run_all.py), ses données viennent des relevés navigateur. Le refus
        # reste signalé en alerte ; c'est l'ancienneté du relevé qui compte.
        niveau = "alerte" if dom == "umoatitres.org" else "erreur"
        suite = ""
        if dom == "umoatitres.org":
            suite = (f" ; données du relevé navigateur du {releve}" if releve
                     else " ; données des relevés navigateur, hors collecte de nuit")
        if j.get("robots_injoignable"):
            out.append(_c("collecte", niveau, f"{dom} : robots.txt injoignable, aucune page demandée{suite}"))
        if j.get("urls_refusees"):
            out.append(_c("collecte", niveau, f"{dom} : {len(j['urls_refusees'])} adresses interdites par le "
                          f"robots.txt, non collectées{suite}", j["urls_refusees"][:5]))
    interdits = (journal.get("umoatitres.org (relevé navigateur)") or {}).get("flux_interdits") or []
    if interdits:
        out.append(_c("collecte", "alerte", "umoatitres.org : flux interdits par le robots.txt du site, "
                      f"non relevés ({', '.join(interdits)}) ; données figées à leur dernière collecte"))
    if "umoatitres.org (relevé navigateur)" in journal and not releve:
        out.append(_c("collecte", "alerte", f"umoatitres.org : dernier relevé navigateur de plus de {VALIDITE_RELEVE_JOURS} jours, "
                      "à refaire (docs/releve_navigateur.md)"))
    return out


def _releve_navigateur(journal: dict, validite_jours: int = VALIDITE_RELEVE_JOURS) -> str | None:
    """Date du relevé navigateur d'umoatitres.org s'il a moins de ``validite_jours`` jours.

    Même règle que ``utils.releve_navigateur_recent``, qui décide si la collecte de nuit
    échoue ou avertit."""
    try:
        date = datetime.fromisoformat(str(journal["umoatitres.org (relevé navigateur)"]["releve_le"])
                                      .replace("Z", "+00:00"))
    except (KeyError, TypeError, ValueError):
        return None
    if date.tzinfo is None:
        date = date.replace(tzinfo=timezone.utc)
    if (datetime.now(timezone.utc) - date).days >= validite_jours:
        return None
    return f"{date:%d/%m/%Y}"


SECTIONS = {f.__name__: f for f in (fraicheur, structure, doublons, taux, primaire, brvm, benchmark, collecte)}


def main() -> int:
    ap = argparse.ArgumentParser(description="Contrôle de qualité des données UMOA-Titres et BRVM obligataire.")
    ap.add_argument("--section", nargs="*", choices=list(SECTIONS), default=list(SECTIONS))
    ap.add_argument("--detail", action="store_true", help="afficher des exemples pour chaque constat")
    args = ap.parse_args()
    constats: list[Constat] = []
    for nom in args.section:
        try:
            constats += SECTIONS[nom]()
        except Exception as exc:  # une section en panne est un constat, pas un arrêt silencieux
            constats.append(_c(nom, "erreur", f"contrôle impossible : {type(exc).__name__} : {exc}"))
    for nom in args.section:
        print(f"\n== {nom}")
        for c in (x for x in constats if x.section == nom):
            print(f"  [{c.niveau}] {c.libelle}")
            if args.detail:
                for e in c.exemples[:5]:
                    print(f"      {e}")
    n = {niv: sum(c.niveau == niv for c in constats) for niv in ("erreur", "alerte", "info")}
    print(f"\nDonnées : {d.DATA} ; constats : {n['erreur']} erreur, {n['alerte']} alertes, {n['info']} infos")
    return 1 if n["erreur"] else 0


if __name__ == "__main__":
    sys.exit(main())
