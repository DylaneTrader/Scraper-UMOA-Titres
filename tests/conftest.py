"""Tests de Scraper-UMOA-Titres : contrôles des traitements et de la collecte, sans réseau.

    python -m pytest tests -q
"""
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RACINE), str(RACINE / "scripts"), str(RACINE / "tests")]
