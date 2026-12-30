"""
Las planillas van con poco texto: cada línea dice qué hacer, no cómo. La técnica
está en el video del ejercicio. La regla completa está en la sección 8 de
INSTRUCCIONES_PROYECTO.md.
Corré:  python tests/test_lineas_cortas.py
"""

import os
import sys
from pathlib import Path

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
os.chdir(BASE)

from src.bloque_builder import BloqueBuilder
from src.excel_exporter import CHARS_POR_LINEA, ExcelExporter, filas_necesarias
from src.models import Atleta
from src.week_builder import WeekBuilder

FILAS_POR_LINEA = 4         # más que esto en el Excel ya es una explicación
LETRAS_NOTA_GLOBAL = 450    # la nota de arriba de todo

# Bloques ya hechos, de antes de la regla (28/12/2026): quedan como se imprimieron.
ANTERIORES = {
    "reconstruccion", "recomposicion", "recomposicion_b2", "recomposicion_b3",
    "recomposicion_b4", "recomposicion_b4_rearmado", "lucas_retest_2026_12",
    "descarga_brisa_2026_10", "descarga_brisa_2026_12",
}

BRISA = Atleta(
    nombre="Brisa",
    rm={"front_squat": 91, "sumo_deadlift": 105, "back_squat": 100, "hip_thrust": 160,
        "rumanian_deadlift": 90, "clean": 65, "clean_and_jerk": 65},
    crucero_rpm=52,
)


def _bloques():
    nombres = sorted(ruta.stem for ruta in Path("data/bloques").glob("*.yaml"))
    return {n: BloqueBuilder(nombre_bloque=n) for n in nombres if n not in ANTERIORES}


def _largas(bloques_del_dia) -> list[str]:
    """Las líneas que se pasan. El WOD no cuenta: ahí el texto es el entrenamiento."""
    return [linea for header, lineas in bloques_del_dia if not header.startswith(("WOD", "METCON"))
            for linea in lineas if filas_necesarias(linea) > FILAS_POR_LINEA]


def test_lineas_de_los_bloques():
    for nombre, builder in _bloques().items():
        for dias in builder.dias_disponibles or [None]:
            for semana in range(1, builder.total_semanas + 1):
                for dia in builder.construir_semana(semana, dias=dias).dias:
                    largas = _largas(dia.bloques)
                    assert not largas, (
                        f"{nombre} S{semana}, {dia.titulo}: más de {FILAS_POR_LINEA * CHARS_POR_LINEA} "
                        f"letras. Sacá técnica, porqués y alternativas → {largas[0]}")


def test_nota_global_de_los_bloques():
    for nombre, builder in _bloques().items():
        largo = len(builder.program.nota_global)
        assert largo <= LETRAS_NOTA_GLOBAL, f"{nombre}: la nota_global tiene {largo} letras"


def test_lineas_del_ciclo_de_brisa():
    builder, exporter = WeekBuilder(), ExcelExporter()
    for dias in (3, 4, 5):
        for semana in range(1, 9):
            for dia in builder.construir_semana(BRISA, semana, dias_disponibles=dias, seed=42).dias:
                largas = _largas(exporter._bloques_de_dia(dia))
                assert not largas, f"S{semana} con {dias} días, {dia.titulo}: {largas[0]}"


def test_detecta_una_linea_con_explicacion():
    con_tecnica = ("Jalón al pecho — 4×8-10 · RIR 2 · arrancá con 65 kg · pecho alto, codos hacia los "
                   "bolsillos · si molesta el hombro, cortá cuando el codo llega al costado del cuerpo")
    corta = "Jalón al pecho — 4×8-10 · RIR 2 · arrancá con 65 kg · desc 1:30"
    assert _largas([("1 · TIRÓN", [corta, con_tecnica])]) == [con_tecnica]
    assert _largas([("WOD · 15 min", [con_tecnica])]) == []


if __name__ == "__main__":
    tests = [
        test_lineas_de_los_bloques,
        test_nota_global_de_los_bloques,
        test_lineas_del_ciclo_de_brisa,
        test_detecta_una_linea_con_explicacion,
    ]

    print("🧪 Corriendo tests de líneas cortas...\n")
    passed = failed = 0
    for test in tests:
        try:
            test()
            print(f"  ✅ {test.__name__}")
            passed += 1
        except AssertionError as e:
            print(f"  ❌ {test.__name__}: {e}")
            failed += 1
        except Exception as e:
            print(f"  ❌ {test.__name__}: {type(e).__name__}: {e}")
            failed += 1

    print(f"\n📊 Resultados: {passed} pasaron, {failed} fallaron")
    sys.exit(1 if failed else 0)
