"""
Tests de la semana de re-test de Lucas (cierre del Bloque 1 · 28/12/2026).
Corré:  python tests/test_bloque_lucas_retest_2026_12.py
"""

import re
import sys
import os
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.bloque_builder import BloqueBuilder
from src.bloque_exporter import BloqueExporter

NOMBRE = "lucas_retest_2026_12"
TITULOS = ["RE-TEST A", "RE-TEST B", "FULL BODY B"]

# Re-test de fuerza: (día, ejercicio, carga del 1.er intento, mayor carga de trabajo del bloque, último salto de la aproximación)
FUERZA = [
    ("RE-TEST A", "Sentadilla con barra (back squat)", 105.0, 100.0, 95.0),
    ("RE-TEST B", "Peso muerto rumano", 80.0, 75.0, 65.0),
    ("RE-TEST B", "Jalón al pecho, agarre neutro", 75.0, 70.0, 65.0),
]


def _semana():
    return BloqueBuilder(nombre_bloque=NOMBRE).construir_semana(1)


def _dia(semana, titulo):
    return [d for d in semana.dias if d.titulo == titulo][0]


def _lineas(semana, titulo):
    return [l for _, ls in _dia(semana, titulo).bloques for l in ls]


def _todas(semana):
    return [l for d in semana.dias for _, ls in d.bloques for l in ls]


def _seccion(semana, titulo, prefijo_header):
    secs = [(h, ls) for h, ls in _dia(semana, titulo).bloques if h.startswith(prefijo_header)]
    assert len(secs) == 1, f"{titulo}: esperaba 1 sección '{prefijo_header}', hay {len(secs)}"
    return secs[0][1]


def _linea(semana, titulo, prefijo):
    ls = [l for l in _lineas(semana, titulo) if l.startswith(prefijo)]
    assert len(ls) == 1, f"{titulo}: esperaba 1 línea '{prefijo}', hay {len(ls)}"
    return ls[0]


def _kg(texto):
    return [float(x.replace(",", ".")) for x in re.findall(r"(\d+(?:,\d+)?) kg", texto)]


def test_metadatos():
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    assert b.total_semanas == 1
    assert b.program.semana_deload == 0
    assert b.program.atleta == "Lucas"
    assert b.program.tema == "arena"


def test_tres_dias_en_orden_y_ninguno_vacio():
    semana = _semana()
    assert [d.titulo for d in semana.dias] == TITULOS
    for d in semana.dias:
        assert d.bloques, f"{d.titulo} vacío"
        assert d.bloques[-1][0] == "REGISTRAR", f"{d.titulo} no termina en REGISTRAR"


def test_cada_dia_arranca_calentando_con_manguito():
    semana = _semana()
    for d in semana.dias:
        header, lineas = d.bloques[0]
        assert header.startswith("CALENTAMIENTO"), f"{d.titulo}: {header}"
        assert any(l.startswith("Rotación externa con banda") for l in lineas), f"{d.titulo} sin manguito"
    for titulo in ("RE-TEST A", "RE-TEST B"):
        lineas = _dia(semana, titulo).bloques[0][1]
        for p in ("Psoas en media rodilla", "Figura 4 acostado", "90/90 con rotaciones"):
            assert any(l.startswith(p) for l in lineas), f"{titulo}: falta {p} (lumbar)"


def test_re_test_de_fuerza_5_reps_con_rir_1_y_protocolo():
    semana = _semana()
    for titulo, nombre, primero, trabajo, ultima_aprox in FUERZA:
        linea = _linea(semana, titulo, nombre)
        assert "5 reps con RIR 1" in linea and "máx. 3 intentos" in linea, linea
        kg = _kg(linea)
        assert kg and kg[0] == primero, f"{nombre}: 1.er intento {kg}"
        assert primero > trabajo, f"{nombre}: el 1.er intento no supera la carga de trabajo del bloque"
        secs = [ls for _, ls in _dia(semana, titulo).bloques if any(x.startswith(nombre) for x in ls)]
        assert len(secs) == 1, f"{nombre}: {len(secs)} secciones"
        seccion = secs[0]
        aprox = [l for l in seccion if l.startswith("Aproximación:")]
        regla = [l for l in seccion if l.startswith("Después de cada intento:")]
        assert len(aprox) == 1 and len(regla) == 1, f"{nombre}: falta aproximación o regla"
        assert max(_kg(aprox[0])) == ultima_aprox < primero, f"{nombre}: {aprox[0]}"
        assert "esa es tu marca" in regla[0], regla[0]


def test_la_lumbar_tiene_saltos_mas_chicos_en_el_rumano():
    semana = _semana()
    regla = [l for l in _seccion(semana, "RE-TEST B", "1 · RE-TEST · RUMANO") if l.startswith("Después")][0]
    assert "+5 kg" in regla and "+2,5 kg" in regla and "+10 kg" not in regla, regla


def test_press_de_piso_a_reps_maximas_con_corte_por_hombro():
    linea = _linea(_semana(), "RE-TEST B", "Press de piso con mancuernas")
    assert "20 kg por mancuerna" in linea and "reps máximas con RIR 1" in linea, linea
    assert "si el hombro pasa de 3/10, cortá ahí" in linea, linea


def test_remo_1000_m_despues_de_la_sentadilla():
    semana = _semana()
    headers = [h for h, _ in _dia(semana, "RE-TEST A").bloques]
    i_sq = headers.index("1 · RE-TEST · SENTADILLA")
    i_remo = headers.index("2 · RE-TEST · REMO 1.000 m")
    assert i_remo == i_sq + 1, headers
    remo = _linea(semana, "RE-TEST A", "Remo (máquina)")
    assert "1.000 m por tiempo" in remo and "damper" in remo, remo
    assert any("Descansá 10 min" in l for l in _seccion(semana, "RE-TEST A", "2 · RE-TEST · REMO")), "sin descanso"


def test_nada_al_fallo():
    for l in _todas(_semana()):
        assert "RIR 0" not in l, l
        assert "al fallo" not in l.lower(), l


def test_no_hay_gestos_prohibidos_por_hombro():
    prohibidos = ("press banca", "banca plana", "press militar", "fondos", "flexiones",
                  "curl inclinado", "clean", "snatch", "jerk", "push press", "thruster",
                  "wall ball", "burpee", "kipping", "landmine", "press plano", "face pull")
    texto = " ".join(_todas(_semana())).lower()
    for p in prohibidos:
        assert p not in texto, f"aparece '{p}'"


def test_full_body_es_el_de_la_s4_con_las_mismas_cargas():
    """Mismos ejercicios, en el mismo orden, y mismas cargas de arranque que el Full body de la S4."""
    s4 = BloqueBuilder(nombre_bloque="lucas_b1").construir_semana(4, dias=3)
    nombres = lambda ls: [l.split(" — ")[0] for l in ls if " — " in l]
    full_s4 = nombres(_lineas(s4, "FULL BODY B"))
    full = nombres(_lineas(_semana(), "FULL BODY B"))
    assert full == full_s4, f"{full} != {full_s4}"
    semana = _semana()
    for prefijo, kg in (("Peso muerto rumano", 75.0), ("Hip thrust en máquina", 20.0),
                        ("Goblet squat", 22.5), ("Remo con mancuerna a una mano", 20.0)):
        assert _kg(_linea(semana, "FULL BODY B", prefijo))[0] == kg, prefijo
    assert "repetí la carga de la semana pasada" in _linea(semana, "FULL BODY B", "Remo sentado en máquina")


def test_registrar_pide_lo_que_se_mide():
    semana = _semana()
    a = _seccion(semana, "RE-TEST A", "REGISTRAR")[0]
    b = _seccion(semana, "RE-TEST B", "REGISTRAR")[0]
    c = _seccion(semana, "FULL BODY B", "REGISTRAR")[0]
    assert "cada intento de la sentadilla" in a and "tiempo y damper del remo" in a and "dolor lumbar (0-10)" in a
    assert "cada intento del rumano y del jalón" in b and "reps del press de piso" in b and "dolor de hombro (0-10)" in b
    assert "dolor lumbar (0-10)" in b
    assert "dolor de hombro (0-10)" in c and "metcon" in c and "dolor lumbar (0-10)" in c


def test_lineas_cortas():
    """Como dejó Luciano la planilla de la S4: las líneas de ejercicio no pasan de 130 caracteres."""
    for l in _todas(_semana()):
        if l.startswith(("Carga", "Superserie")):
            continue
        assert len(l) <= 130, f"{len(l)} caracteres -> {l}"


def test_exporta_excel():
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    with tempfile.TemporaryDirectory() as tmp:
        ruta = BloqueExporter(output_dir=tmp, tema=b.program.tema).exportar_semana(b.construir_semana(1), "prueba")
        assert os.path.exists(ruta), ruta


def test_convive_con_el_bloque_1():
    assert BloqueBuilder(nombre_bloque="lucas_b1").total_semanas == 4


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
