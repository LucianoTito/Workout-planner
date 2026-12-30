"""
Tests del ciclo 2026-10 (Recomposición Oct-Dic 2026, Brisa).

Cubre lo que este ciclo agrega respecto al 2026-08:
    · progresiones versionadas por carpeta de ciclo
    · back squat normal (RM de trabajo 95) en lugar de la variante cuádriceps
    · HSW con dos toques semanales (día A corto + día E principal)
    · T2B como mantenimiento, fuera de progresión dedicada
    · step-ups altos como acompañante del día A
    · sección de BRAZOS en el día B
    · FINISHERS metabólicos en días A y C, solo en S5-S6
    · tests en S7 y semana liviana en S8
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.models import Atleta, TipoDia
from src.progression_loader import ProgressionLoader, CICLO_ACTUAL
from src.week_builder import WeekBuilder

CICLO = "ciclo_2026_10"
CICLO_VIEJO = "ciclo_2026_08"

# RM reales del cierre del ciclo anterior (setiembre/octubre 2026).
# back_squat es el RM de TRABAJO recalibrado: la marca medida fue 102,5 kg
# pero con la variante de cuádriceps (talones elevados), que es otro patrón.
BRISA = Atleta(
    nombre="Brisa",
    rm={
        "front_squat": 93,
        "sumo_deadlift": 107.5,
        "back_squat": 95,
        "hip_thrust": 160,
        "rumanian_deadlift": 90,
        "clean": 65,
        "clean_and_jerk": 62.5,
    },
    crucero_rpm=48,
)


def _semana(num, dias=5):
    return WeekBuilder(ciclo=CICLO).construir_semana(BRISA, num, dias_disponibles=dias, seed=42)


# ─── Versionado de ciclos ──────────────────────────────────────────

def test_ciclo_2026_10_cerrado_pero_cargable():
    """Lo reemplazó el ciclo 2026-12 como vigente, pero se carga pidiéndolo."""
    assert CICLO_ACTUAL != CICLO
    assert WeekBuilder(ciclo=CICLO).ciclo == CICLO


def test_ciclos_disponibles_incluye_el_historico():
    """El ciclo que cerró sigue en disco y sigue siendo cargable."""
    ciclos = ProgressionLoader.ciclos_disponibles("data/progresiones")
    assert CICLO in ciclos
    assert CICLO_VIEJO in ciclos


def test_ciclo_viejo_sigue_valido():
    """Las 8 semanas del ciclo histórico siguen validando."""
    loader = ProgressionLoader("data/progresiones", ciclo=CICLO_VIEJO)
    for i in range(1, 9):
        assert loader.validar_semana(i), f"S{i} del ciclo viejo no valida"


def test_archivos_nuevos_son_opcionales():
    """El ciclo viejo no tiene brazos ni finishers: debe devolver {}, no romper."""
    loader = ProgressionLoader("data/progresiones", ciclo=CICLO_VIEJO)
    assert loader.get_brazos(1) == {}
    assert loader.get_brazos_ejercicios() == []
    assert loader.get_finisher(5, "A_TREN_INFERIOR_T2B") == {}
    assert loader.get_step_ups(1) == {}
    assert loader.get_titulo_dia("A_TREN_INFERIOR_T2B") == ""


def test_metadata_del_ciclo():
    """El ciclo nuevo trae metadata: nombre, fechas y semanas clave."""
    loader = ProgressionLoader("data/progresiones", ciclo=CICLO)
    assert loader.meta["inicio"] == "2026-10-12"
    assert loader.meta["fin"] == "2026-12-06"
    assert loader.meta["semana_descarga"] == 4
    assert loader.meta["semana_tests"] == 7


# ─── Fuerza base y fases ───────────────────────────────────────────

def test_porcentajes_del_ciclo():
    """S6 es el pico (90%) y S7 testea: los tests van antes de la semana liviana."""
    loader = ProgressionLoader("data/progresiones", ciclo=CICLO)
    esperados = {1: 75, 2: 78, 3: 82, 4: 60, 5: 85, 6: 90, 7: 100, 8: 62}
    for sem, pct in esperados.items():
        obtenido = loader.get_strength(sem)["fuerza_base"]["porcentaje_rm"]
        assert obtenido == pct, f"S{sem}: esperaba {pct}%, obtuve {obtenido}%"


def test_fases_del_ciclo():
    loader = ProgressionLoader("data/progresiones", ciclo=CICLO)
    fases = [loader.get_fase(i) for i in range(1, 9)]
    assert fases[3] == "Descarga Técnica"
    assert fases[5] == "Pico de Fuerza"
    assert fases[6] == "TOMA DE MARCAS"
    assert fases[7] == "Liviana · Estética"


def test_back_squat_sin_enfoque_cuadriceps():
    """El día C debe traer 'Back Squat' pelado, no la variante de cuádriceps."""
    dia_c = _semana(1).dias[2]
    nombres = [ej.nombre for ej in dia_c.musculacion]
    assert "Back Squat" in nombres
    assert not any("Cuádriceps" in n for n in nombres)


def test_back_squat_usa_rm_de_trabajo_95():
    """S1 al 75% de 95 kg = 71,25 → 70,0 kg (redondeo a 2,5)."""
    dia_c = _semana(1).dias[2]
    bs = [ej for ej in dia_c.musculacion if ej.nombre == "Back Squat"][0]
    assert bs.porcentaje_rm == 75
    assert bs.peso_kg == 70.0


def test_pico_s6_back_squat():
    """S6 al 90% de 95 kg = 85,5 → 85,0 kg."""
    dia_c = _semana(6).dias[2]
    bs = [ej for ej in dia_c.musculacion if ej.nombre == "Back Squat"][0]
    assert bs.peso_kg == 85.0


def test_s7_es_testeo():
    """En S7 los tres levantamientos de fuerza base van a testeo."""
    semana = _semana(7)
    displays = [ej.display for ej in semana.dias[0].musculacion + semana.dias[2].musculacion]
    assert any("Front Squat — ¡Testeo" in d for d in displays)
    assert any("Back Squat — ¡Testeo" in d for d in displays)
    assert any("Sumo Deadlift — ¡Testeo" in d for d in displays)


def test_enfoque_cuadriceps_se_muda_a_la_bulgara():
    """El estímulo de cuádriceps no se pierde: pasa a la búlgara del día C."""
    dia_c = _semana(1).dias[2]
    nombres = [ej.nombre for ej in dia_c.acompanantes]
    assert any("Búlgara" in n and "cuádriceps" in n.lower() for n in nombres)


def test_hip_thrust_no_se_testea_en_s7():
    """El RM de hip thrust es del 05/10: en S7 va liviano, no a testeo."""
    dia_a = _semana(7).dias[0]
    ht = [ej for ej in dia_a.musculacion if ej.nombre == "Hip Thrust"][0]
    assert ht.porcentaje_rm == 60
    assert ht.peso_kg == 95.0


# ─── Gimnásticos ───────────────────────────────────────────────────

def test_hsw_tiene_dos_toques():
    """Día A el toque corto, Día E la sesión principal."""
    semana = _semana(1)
    dia_a, dia_e = semana.dias[0], semana.dias[4]
    assert "HSW" in dia_a.skill_nombre
    assert "CORTO" in dia_a.skill_nombre
    assert dia_e.skill_nombre == "SKILL HSW"
    assert dia_a.skill_gimnastico != dia_e.skill_gimnastico


def test_t2b_queda_como_mantenimiento_en_dia_a():
    """T2B sale de progresión dedicada y pasa al 2º slot del día A."""
    dia_a = _semana(1).dias[0]
    assert dia_a.skill_nombre_2 == "T2B"
    assert "Mantenimiento" in dia_a.skill_gimnastico_2


def test_t2b_se_testea_igual_en_s7():
    """Aunque salga de progresión, el test se mantiene para no cortar la serie."""
    dia_a = _semana(7).dias[0]
    assert "TEST" in dia_a.skill_gimnastico_2


def test_c2b_progresa_de_kipping_a_unbroken():
    """S1 trabaja el kipping; S5-S6 buscan unbroken."""
    loader = ProgressionLoader("data/progresiones", ciclo=CICLO)
    assert "Kipping Swings" in loader.get_gimnasticos(1)["c2b"]
    assert "unbroken" in loader.get_gimnasticos(5)["c2b"]
    assert "unbroken" in loader.get_gimnasticos(6)["c2b"]
    assert "TEST" in loader.get_gimnasticos(7)["c2b"]


def test_cuatro_dias_absorbe_hsw_en_el_dia_b():
    """Con 4 días, el día B se queda con los skills de E (C&J + HSW)."""
    semana = _semana(1, dias=4)
    dia_b = [d for d in semana.dias if d.tipo == TipoDia.B_GIMNASIA_C2B][0]
    assert dia_b.skill_cj
    assert dia_b.skill_nombre_2 == "SKILL HSW"


def test_tres_dias_el_dia_a_toma_el_hsw_principal():
    """Con 3 días, el toque corto se reemplaza por la sesión principal."""
    semana = _semana(1, dias=3)
    dia_a = semana.dias[0]
    principal = ProgressionLoader("data/progresiones", ciclo=CICLO).get_gimnasticos(1)["hsw"]
    assert dia_a.skill_nombre == "SKILL HSW"
    assert dia_a.skill_gimnastico == principal


# ─── Acompañantes, brazos y finishers ──────────────────────────────

def test_step_ups_en_dia_a_no_en_dia_b():
    """Los step-ups van al día A para no estirar el día B."""
    semana = _semana(1)
    nombres_a = [ej.nombre for ej in semana.dias[0].acompanantes]
    nombres_b = [ej.nombre for ej in semana.dias[1].accesorios_lista]
    assert any("Step-ups" in n for n in nombres_a)
    assert not any("Step-ups" in n for n in nombres_b)


def test_brazos_en_dia_b():
    """Bíceps y hombro posterior, los dos que no aportan ancho."""
    dia_b = _semana(1).dias[1]
    nombres = [ej.nombre for ej in dia_b.brazos]
    assert len(nombres) == 2
    assert any("Curl" in n for n in nombres)
    assert any("Pull-apart" in n or "Face Pull" in n for n in nombres)


def test_brazos_solo_en_dia_b():
    """Ningún otro día lleva trabajo de brazos."""
    for dia in _semana(1).dias:
        if dia.tipo != TipoDia.B_GIMNASIA_C2B:
            assert dia.brazos == [], f"{dia.tipo.name} no debería tener brazos"


def test_brazos_fuera_en_descarga_y_en_tests():
    """S4 (descarga) y S7 (tests) no llevan brazos."""
    for sem in (4, 7):
        assert _semana(sem).dias[1].brazos == [], f"S{sem} no debería tener brazos"


def test_brazos_volumen_de_retencion():
    """3 series por ejercicio: 6 semanales por grupo, volumen de retención."""
    dia_b = _semana(1).dias[1]
    for ej in dia_b.brazos:
        assert ej.esquema.startswith("3x")
        assert ej.rpe == 7


def test_finisher_solo_en_s5_y_s6():
    """Los finishers son la fase de definición: solo esas dos semanas."""
    for sem in (1, 2, 3, 4, 7, 8):
        for dia in _semana(sem).dias:
            assert dia.finisher is None, f"S{sem} {dia.tipo.name} no debería tener finisher"
    for sem in (5, 6):
        con_finisher = [d.tipo for d in _semana(sem).dias if d.finisher]
        assert con_finisher, f"S{sem} debería tener finishers"


def test_finisher_solo_en_dias_a_y_c():
    """Van en los días de fuerza, no en gimnasia, pacing ni skills."""
    for dia in _semana(5).dias:
        esperado = dia.tipo in (TipoDia.A_TREN_INFERIOR_T2B, TipoDia.C_FUERZA_ABSOLUTA)
        assert (dia.finisher is not None) == esperado, f"{dia.tipo.name}"


def test_finisher_se_recorta_en_la_semana_pico():
    """S6 es pico de fuerza: el finisher baja de 8' a 6'."""
    assert "8'" in _semana(5).dias[0].finisher.formato
    assert "6'" in _semana(6).dias[0].finisher.formato


def test_finisher_sin_overhead_ni_traccion():
    """No debe chocar con los WODs ni con el trabajo de C2B/HSW."""
    prohibidos = ("hspu", "pull-up", "pull up", "snatch", "jerk", "thruster", "handstand")
    for sem in (5, 6):
        for dia in _semana(sem).dias:
            if not dia.finisher:
                continue
            texto = " ".join(dia.finisher.movimientos).lower()
            for palabra in prohibidos:
                assert palabra not in texto, f"S{sem}: {palabra} en el finisher"


def test_accesorios_vacios_en_s7():
    """Semana de tests: sin batería de accesorios."""
    assert _semana(7).dias[1].accesorios_lista == []


# ─── Títulos, movilidad y export ───────────────────────────────────

def test_titulos_de_dia_del_ciclo():
    """El ciclo redefine los títulos de los días cuyo contenido cambió."""
    semana = _semana(1)
    assert semana.dias[0].subtitulo == "TREN INFERIOR + HSW CORTO"
    assert semana.dias[1].subtitulo == "GIMNASIA + C2B + ESTÉTICA"
    assert semana.dias[4].subtitulo == "SKILLS + POTENCIA (HSW + CLEAN/C&J)"


def test_movilidad_en_dias_de_sentadilla_y_skills():
    """Movilidad de tobillo y cadera fija en A, C y E; no en B ni D."""
    con_movilidad = {
        TipoDia.A_TREN_INFERIOR_T2B,
        TipoDia.C_FUERZA_ABSOLUTA,
        TipoDia.E_RECUPERACION_SKILLS,
    }
    for dia in _semana(1).dias:
        if dia.tipo in con_movilidad:
            assert "tobillo" in dia.movilidad.lower(), f"{dia.tipo.name} sin movilidad"
        else:
            assert dia.movilidad == "", f"{dia.tipo.name} no debería llevar movilidad"


def test_bloque_olimpico_clean_primero_cj_despues():
    """S1-S4 bloque de clean, S5-S7 C&J completo."""
    loader = ProgressionLoader("data/progresiones", ciclo=CICLO)
    assert "Tall Clean" in loader.get_strength(1)["skill_cj"]
    assert "Power Clean" in loader.get_strength(2)["skill_cj"]
    assert "Split Jerk" in loader.get_strength(5)["skill_cj"]
    assert "C&J" in loader.get_strength(6)["skill_cj"]
    assert "Testeo 1RM C&J" in loader.get_strength(7)["skill_cj"]


def test_bloques_dia_a_con_finisher_y_movilidad():
    """El exportador debe sacar los bloques nuevos en orden."""
    from src.excel_exporter import ExcelExporter
    exporter = ExcelExporter(output_dir="/tmp/test_output")
    headers = [h for h, _ in exporter._bloques_de_dia(_semana(5).dias[0])]
    assert headers[0] == "ENTRADA EN CALOR · MOVILIDAD"
    assert "FINISHER METABÓLICO" in headers
    assert headers[-1] == "FINISHER METABÓLICO"   # va al final de la sesión
    assert "T2B" not in headers                    # el de mantenimiento va en el core y en el WOD
    test = [h for h, _ in exporter._bloques_de_dia(_semana(7).dias[0])]
    assert "T2B" in test                           # el test sí se imprime


def test_bloques_dia_b_con_brazos_despues_de_accesorios():
    from src.excel_exporter import ExcelExporter
    exporter = ExcelExporter(output_dir="/tmp/test_output")
    headers = [h for h, _ in exporter._bloques_de_dia(_semana(1).dias[1])]
    assert "ACCESORIOS" in headers
    assert "BRAZOS" in headers
    assert headers.index("BRAZOS") > headers.index("ACCESORIOS")
    assert "FINISHER METABÓLICO" not in headers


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
