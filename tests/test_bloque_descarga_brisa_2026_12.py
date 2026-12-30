"""
Tests de la Descarga post-ciclo de Brisa · diciembre 2026 (carril de bloques).
Corré:  python tests/test_bloque_descarga_brisa_2026_12.py
"""

import sys
import os
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.bloque_builder import BloqueBuilder
from src.bloque_exporter import BloqueExporter

NOMBRE = "descarga_brisa_2026_12"
TITULOS = ["DÍA 1", "DÍA 2", "DÍA 3", "DÍA 4"]


def _semana():
    return BloqueBuilder(nombre_bloque=NOMBRE).construir_semana(1)


def _headers(dia):
    return [h for h, _ in dia.bloques]


def _lineas(dia):
    return [l for _, ls in dia.bloques for l in ls]


def test_metadatos():
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    assert b.total_semanas == 1
    assert b.program.semana_deload == 1
    assert b.program.atleta == "Brisa"
    assert b.program.tema == "rosa"
    assert b.resumen()[0]["deload"] is True


def test_cuatro_dias_en_orden_y_ninguno_vacio():
    s = _semana()
    assert [d.titulo for d in s.dias] == TITULOS
    for d in s.dias:
        assert d.bloques, f"{d.titulo} vacío"


def test_dia_1_es_el_test_de_hip_thrust():
    lineas = _lineas(_semana().dias[0])
    assert any("Hip Thrust" in l and "1 RM" in l and "160 kg" in l for l in lineas)


def test_tests_solo_en_el_dia_1():
    for d in _semana().dias[1:]:
        for l in _lineas(d):
            assert "TEST" not in l and "Testeo" not in l, f"{d.titulo}: {l}"


def test_maximo_dos_wods_y_nunca_en_dia_de_test_ni_de_pacing():
    s = _semana()
    con_wod = [d.titulo for d in s.dias if "WOD" in _headers(d)]
    assert len(con_wod) <= 2, con_wod
    assert "DÍA 1" not in con_wod
    assert "DÍA 3" not in con_wod


def test_cargas_al_60_de_los_rm_nuevos():
    lineas = [l for d in _semana().dias for l in _lineas(d)]
    esperado = {
        "Front Squat": "(55 kg)",       # 91 × 60%
        "Sumo Deadlift": "(62,5 kg)",   # 105 × 60%
        "Back Squat": "(60 kg)",        # 100 × 60%
    }
    for ejercicio, carga in esperado.items():
        linea = [l for l in lineas if l.startswith(ejercicio)]
        assert linea, f"falta {ejercicio}"
        assert "60% RM" in linea[0] and carga in linea[0], linea[0]


def test_pacing_al_90_del_crucero_nuevo():
    assert any("47 RPM" in l for l in _lineas(_semana().dias[2]))


def test_medicion_de_inicio_de_ciclo_en_el_dia_4():
    d4 = _semana().dias[3]
    assert any(h.startswith("MEDICIÓN") for h in _headers(d4))
    assert any("Bioimpedancia" in l for l in _lineas(d4))


def test_exporta_excel():
    with tempfile.TemporaryDirectory() as tmp:
        ruta = BloqueExporter(output_dir=tmp, tema="rosa").exportar_semana(_semana(), "x")
        assert os.path.exists(ruta)


if __name__ == "__main__":
    tests = [(k, v) for k, v in sorted(globals().items()) if k.startswith("test_")]
    fallos = 0
    for nombre, fn in tests:
        try:
            fn()
            print(f"  ✅ {nombre}")
        except Exception as e:  # noqa: BLE001
            fallos += 1
            print(f"  ❌ {nombre}: {e!r}")
    print(f"\n{len(tests) - fallos}/{len(tests)} tests OK")
    sys.exit(1 if fallos else 0)
