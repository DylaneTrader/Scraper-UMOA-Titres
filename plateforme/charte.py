# -*- coding: utf-8 -*-
"""Charte graphique : couleurs par rôle, en clair et en sombre, sans dépendance à l'interface.

Partagée par l'application (``ui/theme.py``) et les rapports imprimés (``rapports/``), qui
doivent pouvoir tourner sans Streamlit, en ligne de commande ou dans GitHub Actions.
"""
from __future__ import annotations

JETONS = {
    "light": {
        "fond": "#FAFAFC", "surface": "#FFFFFF", "surface2": "#F2F5FF",
        "encre": "#001A26", "encre2": "#44525C", "discret": "#7B878F",
        "trait": "#E3E6EC", "axe": "#C5CAD3", "primaire": "#0C64CF",
        "primaire_fond": "rgba(12, 100, 207, .07)", "attenue": "#B8BEC8",
        "bon": "#0ca30c", "attention": "#fab219", "serieux": "#ec835a", "critique": "#d03b3b",
        "texte_bon": "#006300", "texte_critique": "#B02A2A",
        "baisse": "#1c5cab", "hausse": "#c4342f", "neutre": "#EEF0F3",
        "sequentiel": ["#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5", "#256abf", "#184f95",
                       "#0d366b"],
    },
    "dark": {
        "fond": "#001A26", "surface": "#06283A", "surface2": "#003250",
        "encre": "#F2F5FF", "encre2": "#B9C6D2", "discret": "#8496A3",
        "trait": "#153A4E", "axe": "#2B5067", "primaire": "#4284EB",
        "primaire_fond": "rgba(66, 132, 235, .14)", "attenue": "#4A6577",
        "bon": "#0ca30c", "attention": "#fab219", "serieux": "#ec835a", "critique": "#d03b3b",
        "texte_bon": "#3FCB55", "texte_critique": "#F08A8A",
        "baisse": "#5598e7", "hausse": "#e66767", "neutre": "#12384C",
        "sequentiel": ["#0d366b", "#184f95", "#256abf", "#3987e5", "#6da7ec", "#9ec5f4",
                       "#cde2fb"],
    },
}

#: Teintes des émetteurs, dans l'ordre de ``config.PAYS``.
TEINTES = {
    "light": ["#0C64CF", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6",
              "#e34948"],
    "dark": ["#4284EB", "#d95926", "#199e70", "#c98500", "#d55181", "#008300", "#9085e9",
             "#e66767"],
}


def _rvb(hexa: str) -> tuple[int, int, int]:
    hexa = hexa.lstrip("#")
    return int(hexa[0:2], 16), int(hexa[2:4], 16), int(hexa[4:6], 16)


def melanger(depart: str, arrivee: str, part: float) -> str:
    """Couleur intermédiaire entre deux couleurs hexadécimales (`part` de 0 à 1)."""
    part = min(max(float(part), 0.0), 1.0)
    a, b = _rvb(depart), _rvb(arrivee)
    return "#" + "".join(f"{round(x + (y - x) * part):02x}" for x, y in zip(a, b))


def encre_sur(fond: str) -> str:
    """Blanc ou encre sombre, selon la luminance du fond : pour un texte posé sur une couleur."""
    r, v, b = (c / 255 for c in _rvb(fond))
    lineaire = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in (r, v, b)]
    luminance = 0.2126 * lineaire[0] + 0.7152 * lineaire[1] + 0.0722 * lineaire[2]
    return "#001A26" if luminance > 0.36 else "#FFFFFF"
