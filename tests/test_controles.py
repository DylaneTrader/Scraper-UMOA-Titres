"""Lance les contrôles historiques du dépôt (identités du moteur obligataire, propriétés du benchmark
et de l'archive BRVM nettoyée) : chacun doit passer sans échec."""

import controles_benchmark
import controles_simulateur


def test_benchmark_et_archive_brvm():
    controles_benchmark.ECHECS.clear()
    assert controles_benchmark.main() == 0, controles_benchmark.ECHECS


def test_moteur_obligataire():
    controles_simulateur.ECHECS.clear()
    assert controles_simulateur.main() == 0, controles_simulateur.ECHECS
