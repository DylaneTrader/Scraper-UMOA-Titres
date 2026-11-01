"""Inventaire des données : fraîcheur de chaque source, lignes, pays, dernière courbe par pays.

    python .claude/skills/umoa-donnees/scripts/apercu.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import donnees as d  # noqa: E402

print("Fraîcheur des sources")
print(d.fraicheur().to_string(index=False))
c = d.chargement.courbes_taux()
print("\nDernière courbe publiée par pays")
print(c.groupby("Pays")["Date"].max().sort_index().to_string())
b = d.chargement.benchmark()
if not b.empty:
    der = b.iloc[-1]
    print(f"\nBenchmark : {der['Mois']}, indice 30/70 {der['Indice obligataire (30/70)']:.2f} "
          f"(base 100 au {b['Date'].iloc[0]:%d/%m/%Y})")
