"""
Tests del ciclo 2026-12 (Definición Dic 2026-Feb 2027, Brisa).
Corré:  python tests/test_ciclo_2026_12.py

Cubre lo que este ciclo agrega respecto al 2026-10:
    · ciclo vigente y metadata (14/12/2026 → 07/02/2027)
    · RM nuevos: FS 91 · Sumo 105 · BS 100 (marca real) · C&J 65
    · fiestas: S2 y S3 con 3 días y sin pliometría; S4 sin descarga
    · singles al 92% en la semana pico
    · tests en déficit: single a RPE 9 (texto_test), el de Back Squat en S8
    · TREN SUPERIOR: ring dips y dominadas estrictas con texto por semana
    · accesorios sin landmine press y sin finishers
    · push jerk para cargas altas, split jerk técnico por debajo del 65%
    · pliometría sin saltos reactivos (planta del pie)
"""

import sys
import os
import re
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import openpyxl

from src.models import Atleta
from src.progression_loader import ProgressionLoader, CICLO_ACTUAL
from src.week_builder import WeekBuilder
from src.excel_exporter import ExcelExporter

CICLO = "ciclo_2026_12"

# Marcas del cierre del ciclo 2026-10. Hip Thrust queda en 160 hasta el test
# del 07/12: los tests usan valores fijos para no depender del perfil vivo.
BRISA = Atleta(
    nombre="Brisa",
    rm={
        "front_squat": 91,
        "sumo_deadlift": 105,
        "back_squat": 100,
        "hip_thrust": 160,
        "rumanian_deadlift": 90,
        "clean": 65,
        "clean_and_jerk": 65,
    },
    crucero_rpm=52,
)


def _loader():
    return ProgressionLoader("data/progresiones", ciclo=CICLO)


def _semana(num, dias=5, atleta=BRISA):
    return WeekBuilder(ciclo=CICLO).construir_semana(atleta, num, dias_disponibles=dias, seed=42)


def _muscu(dia):
    return [ej.display for ej in dia.musculacion]


def _headers(dia):
    exporter = ExcelExporter(output_dir=tempfile.gettempdir())
    return [h for h, _ in exporter._bloques_de_dia(dia)]


# ─── Ciclo vigente y metadata ──────────────────────────────────────

def test_ciclo_actual_es_el_2026_12():
    assert CICLO_ACTUAL == CICLO
    assert WeekBuilder().ciclo == CICLO


def test_ciclos_anteriores_siguen_disponibles():
    ciclos = ProgressionLoader.ciclos_disponibles("data/progresiones")
    for c in ("ciclo_2026_08", "ciclo_2026_10", CICLO):
        assert c in ciclos, f"falta {c}"
    viejo = ProgressionLoader("data/progresiones", ciclo="ciclo_2026_10")
    assert all(viejo.validar_semana(i) for i in range(1, 9))


def test_metadata_del_ciclo():
    meta = _loader().meta
    assert meta["inicio"] == "2026-12-14"
    assert meta["fin"] == "2027-02-07"
    assert meta["semana_descarga"] is None      # la hacen las fiestas
    assert meta["semana_tests"] == 7
    assert meta["dias_por_semana"]["S2"] == 3
    assert meta["dias_por_semana"]["S3"] == 3
    assert meta["dias_por_semana"]["S4"] == 5


# ─── Fuerza base ───────────────────────────────────────────────────

def test_porcentajes_del_ciclo():
    """El % no baja en ningún momento antes de los tests: no hay descarga en S4."""
    loader = _loader()
    esperados = {1: 75, 2: 78, 3: 82, 4: 84, 5: 87, 6: 92, 7: 100, 8: 62}
    for sem, pct in esperados.items():
        obtenido = loader.get_strength(sem)["fuerza_base"]["porcentaje_rm"]
        assert obtenido == pct, f"S{sem}: esperaba {pct}%, obtuve {obtenido}%"


def test_cargas_s1_con_los_rm_nuevos():
    s = _semana(1)
    assert "Front Squat 4x5 al 75% RM (67.5 kg)" in _muscu(s.dias[0])
    dia_c = _muscu(s.dias[2])
    assert "Sumo Deadlift 4x5 al 75% RM (80.0 kg)" in dia_c
    assert "Back Squat 4x5 al 75% RM (75.0 kg)" in dia_c


def test_s4_es_intensificacion_no_descarga():
    s = _semana(4)
    assert "Front Squat 4x3 al 84% RM (77.5 kg)" in _muscu(s.dias[0])
    dia_b = s.dias[1]
    assert dia_b.accesorios_lista and dia_b.brazos, "S4 tiene que tener día B completo"


def test_s5_al_87_con_cargas_ya_conocidas():
    s = _semana(5)
    assert "Front Squat 3x3 al 87% RM (80.0 kg)" in _muscu(s.dias[0])
    assert "Sumo Deadlift 3x3 al 87% RM (92.5 kg)" in _muscu(s.dias[2])


def test_semana_pico_son_singles_al_92():
    s = _semana(6)
    assert "Front Squat 4x1 al 92% RM (82.5 kg)" in _muscu(s.dias[0])
    dia_c = _muscu(s.dias[2])
    assert "Sumo Deadlift 4x1 al 92% RM (97.5 kg)" in dia_c
    assert "Back Squat 4x1 al 92% RM (92.5 kg)" in dia_c


def test_s7_testea_front_y_sumo_con_single_a_rpe_9():
    s = _semana(7)
    fs = [l for l in _muscu(s.dias[0]) if l.startswith("Front Squat")]
    assert fs and "RPE 9" in fs[0] and "RM actual: 91 kg" in fs[0], fs
    assert "1 RM Absoluto" not in fs[0]
    dia_c = _muscu(s.dias[2])
    assert any(l.startswith("Sumo Deadlift") and "RPE 9" in l for l in dia_c), dia_c
    assert not any(l.startswith("Back Squat") for l in dia_c), dia_c


def test_s8_testea_back_squat_sin_sumo():
    s = _semana(8)
    dia_c = _muscu(s.dias[2])
    assert any(l.startswith("Back Squat") and "RPE 9" in l and "100 kg" in l for l in dia_c), dia_c
    assert not any(l.startswith("Sumo") for l in dia_c), dia_c
    assert "Front Squat 3x3 al 62% RM (57.5 kg)" in _muscu(s.dias[0])


def test_otros_ciclos_conservan_el_test_de_1rm():
    s = WeekBuilder(ciclo="ciclo_2026_10").construir_semana(BRISA, 7, 5, seed=42)
    assert any("¡Testeo de 1 RM Absoluto!" in l for l in _muscu(s.dias[0]))


def test_por_ejercicio_solo_pisa_su_ejercicio_y_su_semana():
    loader = _loader()
    assert loader.get_fuerza_base(5, "back_squat")["porcentaje_rm"] == 87
    assert loader.get_fuerza_base(7, "back_squat")["porcentaje_rm"] == 0
    assert loader.get_fuerza_base(7, "front_squat")["porcentaje_rm"] == 100
    assert loader.get_fuerza_base(8, "back_squat")["porcentaje_rm"] == 100
    assert loader.get_fuerza_base(8, "sumo_deadlift")["porcentaje_rm"] == 0
    assert loader.get_fuerza_base(8, "front_squat")["porcentaje_rm"] == 62
    assert "por_ejercicio" not in loader.get_fuerza_base(7)


def test_hip_thrust_sigue_al_rm_del_perfil():
    """Con el test del 07/12 cambia el RM y la regeneración ajusta los kilos."""
    assert any("Hip Thrust 4x10 al 65% RM (105.0 kg)" in l for l in _muscu(_semana(1).dias[0]))
    otro = Atleta(nombre="Brisa", rm={**BRISA.rm, "hip_thrust": 170}, crucero_rpm=52)
    assert any("Hip Thrust 4x10 al 65% RM (110.0 kg)" in l for l in _muscu(_semana(1, atleta=otro).dias[0]))


# ─── Fiestas: S2 y S3 con 3 días ───────────────────────────────────

def test_fiestas_con_3_dias_mantienen_los_basicos():
    for n in (2, 3):
        s = _semana(n, dias=3)
        assert len(s.dias) == 3
        d1, d2, d3 = s.dias
        assert any(l.startswith("Front Squat") for l in _muscu(d1)), f"S{n}"
        assert any(l.startswith("Hip Thrust") for l in _muscu(d1)), f"S{n}"
        assert any(l.startswith("Sumo") for l in _muscu(d2)), f"S{n}"
        assert any(l.startswith("Back Squat") for l in _muscu(d2)), f"S{n}"
        h1 = _headers(d1)
        assert "SKILL CLEAN & JERK" in h1 and "SKILL HSW" in h1, h1
        assert "PLIOMETRÍA" not in h1, f"S{n}: la pliometría no va en fiestas"
        assert "PACING" in _headers(d3) and "C2B" in d3.skill_nombre


def test_fiestas_sin_pliometria_ni_dia_b():
    loader = _loader()
    assert loader.get_pliometria(2) == {} and loader.get_pliometria(3) == {}
    for d in _semana(2, dias=3).dias:
        h = _headers(d)
        assert "TREN SUPERIOR" not in h and "ACCESORIOS" not in h, h


# ─── Tren superior ─────────────────────────────────────────────────

def test_tren_superior_en_dia_b_con_header_propio():
    dia_b = _semana(1).dias[1]
    headers = _headers(dia_b)
    assert "TREN SUPERIOR" in headers and "BRAZOS" not in headers
    assert headers.index("TREN SUPERIOR") > headers.index("ACCESORIOS")
    textos = [e.display for e in dia_b.brazos]
    assert any(t.startswith("Ring Dips —") for t in textos)
    assert any(t.startswith("Pull-ups estrictos —") for t in textos)
    assert not any("Curl" in t for t in textos)


def test_tren_superior_retoma_despues_de_las_fiestas():
    def dips(n):
        return next(e.display for e in _semana(n).dias[1].brazos if e.nombre == "Ring Dips")
    assert "negativos" in dips(1)
    assert "4 estrictos + 2 negativos" in dips(4)   # vuelve al nivel de S2
    assert "5 estrictos" in dips(5)
    assert "máximo menos 1" in dips(6)


def test_s7_solo_el_test_de_dips():
    textos = [e.display for e in _semana(7).dias[1].brazos]
    assert len(textos) == 1 and "TEST: Max Unbroken Ring Dips" in textos[0], textos


def test_otros_ciclos_conservan_el_header_brazos():
    dia_b = WeekBuilder(ciclo="ciclo_2026_10").construir_semana(BRISA, 1, 5, seed=42).dias[1]
    assert "BRAZOS" in _headers(dia_b)


# ─── Accesorios, finishers, olímpico, pliometría, pacing ───────────

def test_accesorios_sin_landmine():
    nombres = [e.nombre for e in _semana(1).dias[1].accesorios_lista]
    assert nombres and not any("Landmine" in n for n in nombres), nombres


def test_sin_finishers():
    for n in range(1, 9):
        for dia in _semana(n).dias:
            assert dia.finisher is None, f"S{n} {dia.titulo} tiene finisher"


def test_push_jerk_pesado_y_split_tecnico():
    loader = _loader()
    for n in range(1, 9):
        assert "push jerk" in loader.get_strength(n)["skill_cj"].lower(), f"S{n}"
    for n in (1, 2, 3, 4, 5, 6, 8):
        ligero = loader.get_strength(n)["skill_cj_ligero"].lower()
        assert "split" in ligero or "jerk balance" in ligero, f"S{n}: {ligero}"


def test_split_siempre_por_debajo_del_65():
    tope = 65 * 0.65
    for n in range(1, 9):
        texto = _loader().get_strength(n).get("skill_cj_ligero", "")
        for a, b in re.findall(r"(\d+(?:,\d+)?)(?:-(\d+(?:,\d+)?))? kg", texto):
            for v in (a, b):
                if v:
                    assert float(v.replace(",", ".")) <= tope, f"S{n}: {texto}"


def test_pliometria_sin_reactiva_y_pocos_saltos():
    loader = _loader()
    for n in range(1, 9):
        p = loader.get_pliometria(n)
        if not p:
            continue
        assert p["series"] * p["reps"] <= 12, f"S{n}: demasiados saltos"
        assert "reactiv" not in p["ejercicio"].lower(), f"S{n}"
        assert "broad" not in p["altura"].lower(), f"S{n}"


def test_pacing_sobre_el_crucero_52():
    loader = _loader()
    assert "54 RPM" in loader.get_pacing(1)["metrica"]
    assert "52 RPM" in loader.get_pacing(3)["metrica"]
    assert "53 RPM" in loader.get_pacing(4)["metrica"]
    assert loader.get_pacing(7)["formato"] == "RE-TEST"
    assert loader.get_pacing(8)["formato"] == "Zona 2 continua"


def test_c2b_trabaja_la_cadera_antes_que_el_volumen():
    loader = _loader()
    assert "Hip-to-Bar" in loader.get_gimnasticos(1)["c2b"]
    assert "Hip-to-Bar" in loader.get_gimnasticos(2)["c2b"]
    assert "TEST" in loader.get_gimnasticos(7)["c2b"]


# ─── Días y exportación ────────────────────────────────────────────

def test_titulos_de_dia_del_ciclo():
    dias = _semana(1).dias
    assert dias[0].subtitulo == "TREN INFERIOR + HSW"
    assert dias[1].subtitulo == "GIMNASIA + C2B + TREN SUPERIOR"
    assert dias[4].subtitulo == "SKILLS + POTENCIA (HSW + C&J)"


def test_cuatro_dias_el_dia_b_absorbe_cj_y_hsw():
    """Por si alguna semana se regenera con 4 días."""
    dia_b = _semana(4, dias=4).dias[3]
    assert "Push Jerk" in dia_b.skill_cj
    assert dia_b.skill_nombre_2 == "SKILL HSW"


def test_exporta_las_8_semanas_con_sus_dias():
    dias = _loader().meta["dias_por_semana"]
    with tempfile.TemporaryDirectory() as tmp:
        exporter = ExcelExporter(output_dir=tmp, tema="rosa")
        for n in range(1, 9):
            ruta = exporter.exportar_semana(_semana(n, dias=dias[f"S{n}"]), f"S{n}")
            assert os.path.exists(ruta)
        ws = openpyxl.load_workbook(os.path.join(tmp, "S1.xlsx")).active
        valores = {str(c.value) for row in ws.iter_rows() for c in row if c.value}
        assert "TREN SUPERIOR" in valores
        assert openpyxl.load_workbook(os.path.join(tmp, "S2.xlsx")).active.max_column == 3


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
