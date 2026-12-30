"""
Tests del Bloque 4 · Rehab glúteo + Recomposición (carril data-driven).
Corré:  python tests/test_bloque_recomposicion_b4.py

Mismo criterio que las suites de los Bloques 1, 2 y 3: además de verificar
que el YAML parsee, blindan las decisiones del 30/11/2026 para que editar el
YAML no pueda generar una planilla peligrosa.

  · Glúteo medio izq → reposo de piernas hasta el 2/12 (indicación del
                       profesional), rehab por niveles que se suben por test,
                       dolor máximo 2/10, y kipping / saltos / trote / fútbol
                       que vuelven por nivel.
  · Rodilla izq      → TKE, wall sit, dead bug, abducción y monster walk no
                       se pierden: los dos últimos pasan al bloque del glúteo.
  · Hombro derecho   → press sentado y floor press con tope de 22,5 kg,
                       gestos vedados fuera, ejercicios nuevos confirmados.
  · Tren superior    → dos días; el curl W vuelve a 10 kg y va fresco, lejos
                       de las dominadas; la tracción manda el tempo.
  · Zona 2           → al final de cada día de pierna, bici primero.
"""

import io
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.bloque_builder import BloqueBuilder
from src.bloque_exporter import BloqueExporter

NOMBRE = "recomposicion_b4"
VARIANTES = (3, 4)
SEMANAS = range(1, 5)
DELOAD = 4
SA, PA, SB, PB = "SUPERIOR A", "PIERNA A", "SUPERIOR B", "PIERNA B"


# ─────────────────────────── helpers ───────────────────────────

def _builder():
    return BloqueBuilder(nombre_bloque=NOMBRE)


def _todas_las_lineas(semana):
    lineas = []
    for dia in semana.dias:
        for _, ls in dia.bloques:
            lineas += ls
    return lineas


def _dia(semana, titulo):
    return [d for d in semana.dias if d.titulo == titulo][0]


def _lineas_dia(semana, titulo):
    return [l for _, ls in _dia(semana, titulo).bloques for l in ls]


def _headers(semana, titulo):
    return [h for h, _ in _dia(semana, titulo).bloques]


def _seccion(semana, titulo, prefijo_header):
    """Líneas de la sección cuyo header empieza con el prefijo."""
    for h, ls in _dia(semana, titulo).bloques:
        if h.startswith(prefijo_header):
            return ls
    raise AssertionError(f"{titulo}: no encontré la sección '{prefijo_header}'")


def _linea(b, semana, titulo, prefijo, dias=4):
    """La línea de un ejercicio (por su nombre) en la semana y el día pedidos."""
    lineas = [l for l in _lineas_dia(b.construir_semana(semana, dias=dias), titulo)
              if l.startswith(prefijo)]
    assert lineas, f"S{semana} · {titulo}: no encontré '{prefijo}'"
    return lineas[0]


def _prescripcion(linea):
    """Lo que va después del nombre: 'Hip thrust — 55 kg · 3×10' → '55 kg · 3×10'."""
    return linea.split(" — ", 1)[1]


def _kg(linea):
    """Primera carga en kg de la prescripción ('2×17,5 kg' → 17.5)."""
    m = re.search(r"(\d+(?:,\d+)?) kg", _prescripcion(linea))
    assert m, f"sin carga en kg: {linea}"
    return float(m.group(1).replace(",", "."))


def _series_reps(linea):
    """
    Primer 'series×reps' de la prescripción, salteando las cargas por
    mancuerna: '2×22,5 kg · 3×10' → (3, 10), no (2, 22).
    """
    m = re.search(r"(\d+)×(\d+)(?![\d,]| kg)", _prescripcion(linea))
    assert m, f"sin series×reps: {linea}"
    return int(m.group(1)), int(m.group(2))


def _volumen(linea):
    series, reps = _series_reps(linea)
    return series * reps


def _minutos(linea):
    """'Duración — 15-20 min de bici' → 20 · 'Duración — 30 min' → 30."""
    m = re.search(r"— (\d+)(?:-(\d+))? min", linea)
    assert m, f"sin minutos: {linea}"
    return int(m.group(2) or m.group(1))


def _dia_por_titulo(b, titulo):
    """Definición del día (no la semana resuelta), buscada por título."""
    return [d for d in b.program.dias.values() if d.titulo == titulo][0]


# ═══════════════════════════════════════════════════════════════
# ESTRUCTURA DEL BLOQUE
# ═══════════════════════════════════════════════════════════════

def test_carga_metadatos():
    b = _builder()
    assert b.program.nombre == "Bloque 4 · Rehab glúteo + Recomposición"
    assert b.program.atleta == "Luciano"
    assert b.total_semanas == 4
    assert b.program.semana_deload == DELOAD
    assert b.dias_disponibles == [3, 4]
    assert b.program.variante_default == 4


def test_variantes_de_dias():
    b = _builder()
    esperado = {4: [SA, PA, SB, PB], 3: [SA, PA, PB]}
    for n, titulos in esperado.items():
        for s in SEMANAS:
            assert [d.titulo for d in b.construir_semana(s, dias=n).dias] == titulos


def test_variante_invalida():
    b = _builder()
    for malo in (2, 5):
        try:
            b.construir_semana(1, dias=malo)
            assert False, f"dias={malo} debería fallar"
        except ValueError:
            pass


def test_ningun_dia_vacio():
    b = _builder()
    for n in VARIANTES:
        for s in SEMANAS:
            for d in b.construir_semana(s, dias=n).dias:
                assert d.bloques, f"{d.titulo} vacío (dias={n}, S{s})"


def test_con_tres_dias_se_cae_superior_b_y_no_la_rehab():
    """
    Si la semana aprieta, la rehab del glúteo y la Zona 2 van primero: con 3
    días salen las dos de pierna enteras y lo que se cae es Superior B.
    """
    b = _builder()
    for s in SEMANAS:
        tres, cuatro = b.construir_semana(s, dias=3), b.construir_semana(s, dias=4)
        assert SB not in [d.titulo for d in tres.dias]
        for titulo in (SA, PA, PB):
            assert _lineas_dia(tres, titulo) == _lineas_dia(cuatro, titulo), \
                f"S{s}: {titulo} cambia entre 3 y 4 días"


def test_ninguna_sesion_declara_mas_de_1_15():
    b = _builder()
    for clave, dia in b.program.dias.items():
        nums = [int(x) for x in re.findall(r"\d+", dia.duracion)]
        assert nums and max(nums) <= 75, f"{clave}: duración '{dia.duracion}'"


def test_resumen_para_el_cli_describe_cada_dia():
    for v in _builder().resumen_variantes():
        for d in v["dias"]:
            for campo in ("titulo", "subtitulo", "duracion"):
                assert d.get(campo), f"{v['n_dias']}d · {d.get('titulo')}: falta {campo}"


def test_la_leyenda_del_menu_4_describe_los_dias_del_bloque():
    """El bloque se ve bien en la pantalla de días del CLI, sin tocar main.py."""
    from rich.console import Console
    import main as cli

    variantes = _builder().resumen_variantes()
    original = cli.console
    buffer = io.StringIO()
    cli.console = Console(file=buffer, width=200, highlight=False, no_color=True)
    try:
        cli.leyenda_dias(variantes)
    finally:
        cli.console = original
    lineas = [l.strip() for l in buffer.getvalue().splitlines() if l.strip()]

    for v in variantes:
        for d in v["dias"]:
            assert any(d["subtitulo"] in l for l in lineas), \
                f"'{d['titulo']}' sin descripción en la leyenda"

    # Superior B es el único día que no está en las dos variantes.
    sup_b = [l for l in lineas if l.startswith(SB)][0]
    sup_a = [l for l in lineas if l.startswith(SA)][0]
    assert sup_b.endswith("días)") and "4" in sup_b, sup_b
    assert not sup_a.endswith("días)"), sup_a


def test_exporta_excel_para_cada_variante():
    b = _builder()
    with tempfile.TemporaryDirectory() as tmp:
        exp = BloqueExporter(output_dir=tmp, tema=b.program.tema)
        for n in VARIANTES:
            for s in SEMANAS:
                ruta = exp.exportar_semana(b.construir_semana(s, dias=n),
                                           f"prueba_S{s}_{n}dias")
                assert os.path.exists(ruta) and os.path.getsize(ruta) > 0


def test_convive_con_los_bloques_anteriores():
    b3 = BloqueBuilder(nombre_bloque="recomposicion_b3")
    assert b3.program.nombre == "Bloque 3 · Recomposición"
    assert b3.dias_disponibles == [2, 3, 4]


# ═══════════════════════════════════════════════════════════════
# GLÚTEO MEDIO IZQUIERDO: reposo, niveles y test
# ═══════════════════════════════════════════════════════════════

def test_el_martes_de_la_s1_no_hay_nada_de_piernas():
    """
    Indicación del profesional: 14 días sin actividad de tren inferior desde
    el 19/11. El martes 1/12 (Superior A de la S1) todavía cae adentro.
    """
    b = _builder()
    for n in VARIANTES:
        lineas = _lineas_dia(b.construir_semana(1, dias=n), SA)
        texto = " ".join(lineas).lower()
        for fuera in ("sentadilla", "hip thrust", "rdl", "step-up", "puente",
                      "monster walk", "abducción", "plancha lateral",
                      "bici suave", "remo suave", "con kipping"):
            assert fuera not in texto, f"{n}d · S1 · Superior A: aparece '{fuera}'"

    entrada = _linea(b, 1, SA, "Entrada en calor")
    assert "caminata" in entrada and "ni bici ni remo" in entrada, entrada
    gluteo = _linea(b, 1, SA, "Isométricos de glúteo")
    assert _prescripcion(gluteo).startswith("NO") and "reposo de piernas" in gluteo, gluteo
    assert "SIN kipping" in _linea(b, 1, SA, "C2B o dominada con pausa")
    assert "SENTADO" in _linea(b, 1, SA, "Pallof press")


def test_la_rehab_arranca_el_jueves_con_el_test_de_entrada():
    b = _builder()
    test = _linea(b, 1, PA, "Test —")
    for clave in ("TEST DE ENTRADA", "jueves 3/12", "2/10", "cadera derecha no se cae",
                  "No pasa → seguís en nivel 1"):
        assert clave in test, f"el test de entrada no dice '{clave}'"
    # El sábado se repite si el jueves no pasó.
    assert "repetí el test de entrada" in _linea(b, 1, PB, "Test —")
    nota = b.program.nota_global
    assert "reposo de piernas hasta el miércoles 2/12 inclusive" in nota
    assert "la rehab arranca el jueves 3/12" in nota


def test_isometricos_de_gluteo_los_cuatro_dias_desde_el_jueves():
    """Decisión del 30/11: rehab del glúteo en el calentamiento de las 4 sesiones."""
    b = _builder()
    # El viernes de la S1 ya entra (la rehab arrancó el jueves).
    assert "contra la pared" in _linea(b, 1, SB, "Isométricos de glúteo")
    for s in (2, 3, 4):
        for dia in (SA, SB):
            assert "contra la pared" in _linea(b, s, dia, "Isométricos de glúteo"), \
                f"S{s} · {dia}: sin isométricos de glúteo"
    for n in VARIANTES:
        for s in SEMANAS:
            semana = b.construir_semana(s, dias=n)
            for dia in (PA, PB):
                assert any(h.startswith("GLÚTEO MEDIO") for h in _headers(semana, dia)), \
                    f"{n}d · S{s} · {dia}: sin bloque del glúteo"


def test_regla_del_dolor_en_la_nota_y_en_los_bloques():
    b = _builder()
    assert ("hasta 2/10 durante el ejercicio y nada peor a la mañana siguiente"
            in b.program.nota_global)
    for s in SEMANAS:
        semana = b.construir_semana(s, dias=4)
        for dia in (PA, PB):
            bloque = " ".join(_seccion(semana, dia, "GLÚTEO MEDIO"))
            assert "hasta 2/10" in bloque and "nada peor a la mañana siguiente" in bloque
            assert "vuelve al nivel anterior" in bloque
            zona = " ".join(_seccion(semana, dia, "ZONA 2"))
            assert "Si el glúteo pasa de 2/10" in zona, f"S{s} · {dia}"


def test_los_niveles_se_suben_por_test_no_por_fecha():
    b = _builder()
    assert "Se sube de nivel por test, no por fecha" in b.program.nota_global
    for s in (2, 3):
        for dia in (PA, PB):
            nivel = _linea(b, s, dia, "Nivel de la semana")
            assert "solo si aprobaste" in nivel and "si no, repetís" in nivel, nivel
    assert "si el jueves pasaste el test" in _linea(b, 1, PB, "Nivel de la semana")
    # Hay un test que habilita cada salto de nivel.
    assert "TEST DE NIVEL 2 → 3" in _linea(b, 2, PB, "Test —")
    assert "TEST DE NIVEL 4" in _linea(b, 4, PA, "Test —")


def test_cada_semana_trae_la_version_del_nivel_anterior():
    """
    Si un test no pasa, se repite el nivel. Para no tener que buscar la
    planilla vieja, cada ejercicio que depende del nivel trae su versión anterior.
    """
    b = _builder()
    por_dia = {
        PA: ("Abducción de cadera", "Puente de glúteo", "Isométrico contra la pared",
             "Monster walk con banda", "Sentadilla (según el nivel)",
             "Unilateral (según el nivel)"),
        PB: ("Abducción de cadera", "Puente de glúteo", "Isométrico contra la pared",
             "Monster walk con banda", "Hip thrust", "Plancha lateral",
             "Bisagra (según el nivel)"),
    }
    for s in (2, 3):
        for dia, nombres in por_dia.items():
            for nombre in nombres:
                linea = _linea(b, s, dia, nombre)
                assert re.search(r"\(nivel \d|si seguís en nivel|si no,", linea), \
                    f"S{s} · {dia} · {nombre} sin versión anterior -> {linea}"


def test_sin_plancha_lateral_completa_sobre_la_izquierda_hasta_el_nivel_3():
    """La plancha lateral activa mucho el glúteo medio: entra por etapas."""
    b = _builder()
    s1 = _linea(b, 1, PB, "Plancha lateral")
    assert "SOLO sobre la DER" in s1 and "sobre la IZQ todavía no" in s1, s1
    assert "sobre la IZQ DE RODILLAS" in _linea(b, 2, PB, "Plancha lateral")
    for s in (3, 4):
        assert "completa" in _linea(b, s, PB, "Plancha lateral")
    assert "sin plancha lateral completa sobre la izquierda" in b.program.nota_global


def test_kipping_vuelve_por_nivel():
    """
    El kipping balancea la cadera con fuerza. C2B vuelve en el nivel 3 (S3);
    T2B, que la mueve más, recién en el nivel 4 (S4, con el test aprobado).
    """
    b = _builder()
    for s in (1, 2):
        c2b = _linea(b, s, SA, "C2B o dominada con pausa")
        assert "SIN kipping" in c2b and "con kipping" not in c2b, c2b
    s3 = _linea(b, 3, SA, "C2B o dominada con pausa")
    assert "C2B con kipping" in s3 and "SOLO si aprobaste" in s3, s3

    for s in (1, 2, 3):
        elev = _linea(b, s, SB, "Elevación de piernas")
        assert "T2B con kipping" not in elev, elev
    s4 = _linea(b, 4, SB, "Elevación de piernas")
    assert "T2B con kipping" in s4 and "SOLO si" in s4 and "test de nivel 4" in s4, s4

    for s in (1, 2, 3):
        texto = " ".join(_todas_las_lineas(b.construir_semana(s, dias=4)))
        assert "T2B con kipping" not in texto, f"S{s}: T2B con kipping"
        if s < 3:
            assert "C2B con kipping" not in texto, f"S{s}: C2B con kipping"


def test_saltos_trote_y_futbol_recien_con_el_test_de_nivel_4():
    b = _builder()
    for n in VARIANTES:
        for s in (1, 2, 3):
            texto = " ".join(_todas_las_lineas(b.construir_semana(s, dias=n))).lower()
            for fuera in ("trote", "salto", "sprint", "fútbol", "partido",
                          "box jump", "burpee", "cambios de dirección"):
                assert fuera not in texto, f"{n}d · S{s}: aparece '{fuera}'"
    test = _linea(b, 4, PA, "Test —")
    for clave in ("saltos laterales", "trote", "cambios de dirección", "fútbol",
                  "No pasa → seguís en nivel 3"):
        assert clave in test, f"el test de nivel 4 no dice '{clave}'"
    assert "fútbol, recién con el test de nivel 4 aprobado" in b.program.nota_global


# ═══════════════════════════════════════════════════════════════
# RODILLA IZQUIERDA: lo que no se puede perder
# ═══════════════════════════════════════════════════════════════

def test_rehab_de_rodilla_no_se_pierde():
    """
    En TODAS las variantes y semanas. La abducción y el monster walk dejan el
    calentamiento de rodilla, pero no desaparecen: pasan al bloque del glúteo
    (en la S1 de Pierna A aparece igual, avisando que vuelve en el nivel 2).
    """
    b = _builder()
    for n in VARIANTES:
        for s in SEMANAS:
            semana = b.construir_semana(s, dias=n)
            for dia in (PA, PB):
                texto = " ".join(_lineas_dia(semana, dia))
                for clave in ("TKE", "Wall sit", "Dead bug", "Abducción de cadera",
                              "Monster walk", "sin forzar el bloqueo"):
                    assert clave in texto, f"{n}d · S{s}: falta {clave} en {dia}"
    assert "vuelve en el nivel 2" in _linea(_builder(), 1, PA, "Monster walk")


def test_unilaterales_empiezan_por_izquierda():
    b = _builder()
    for s in SEMANAS:
        for prefijo, dia in (("Curl femoral unilateral", PA), ("Pallof press", SA)):
            assert "IZQ primero" in _linea(b, s, dia, prefijo), f"S{s}: {prefijo}"
    # La S1 es solo derecha; desde la S2 la izquierda va primero.
    assert "SOLO DER" in _linea(b, 1, PA, "Unilateral (según el nivel)")
    for s in (2, 3, 4):
        for prefijo, dia in (("Unilateral (según el nivel)", PA),
                             ("Monster walk con banda", PA),
                             ("Monster walk con banda", PB)):
            assert "IZQ primero" in _linea(b, s, dia, prefijo), f"S{s}: {prefijo}"
    for s in (3, 4):
        for prefijo, dia in (("Bisagra (según el nivel)", PB), ("Puente de glúteo", PA)):
            assert "IZQ primero" in _linea(b, s, dia, prefijo), f"S{s}: {prefijo}"


def test_nada_se_traba_en_extension():
    """Duele al bloquear la rodilla del todo: los cues lo dicen donde importa."""
    b = _builder()
    for s in SEMANAS:
        assert "no trabes" in _linea(b, s, PA, "Sentadilla (según el nivel)")
        assert "no trabes" in _linea(b, s, PA, "Unilateral (según el nivel)")
        assert "sin trabar" in _linea(b, s, PB, "Bisagra (según el nivel)")
    assert "no trabes la extensión" in _builder().program.nota_global


def test_plan_b_en_pierna_a_en_todas_las_variantes_y_semanas():
    b = _builder()
    for n in VARIANTES:
        for s in SEMANAS:
            plan = " ".join(_seccion(b.construir_semana(s, dias=n), PA, "PLAN B"))
            for clave in ("más de 2/10", "bici sin resistencia",
                          "cortás y ese día es descanso", "ecografía"):
                assert clave in plan, f"{n}d · S{s}: el PLAN B no dice '{clave}'"


def test_ecografia_si_el_dolor_no_baja():
    nota = _builder().program.nota_global
    assert "ecografía" in nota and "la cadera derecha se cae" in nota


# ═══════════════════════════════════════════════════════════════
# HOMBRO DERECHO
# ═══════════════════════════════════════════════════════════════

def test_gestos_prohibidos_en_todas_las_variantes_y_semanas():
    b = _builder()
    vedados = ["push press", "jerk", "thruster", "press militar", "vuelo lateral",
               "vuelos laterales", "elevaciones laterales", "press banca",
               "press de banca", "fondos", "ring dip", "muscle-up", "pistol"]
    for n in VARIANTES:
        for s in SEMANAS:
            texto = " ".join(_todas_las_lineas(b.construir_semana(s, dias=n))).lower()
            for v in vedados:
                assert v not in texto, f"{n}d · S{s}: aparece '{v}'"


def test_press_de_hombro_solo_en_su_version_permitida():
    b = _builder()
    for n in VARIANTES:
        for s in SEMANAS:
            for l in _todas_las_lineas(b.construir_semana(s, dias=n)):
                if "press de hombro" in l.lower():
                    assert l.startswith("Press de hombro sentado en el piso"), l
                    assert "rack" in l and "db" in l, l


def test_press_sentado_sube_de_a_poco_y_con_tope():
    """Arranca en los 20 kg que salieron 3×8 en la S2 del Bloque 3; tope 22,5."""
    b = _builder()
    kg = []
    for s in SEMANAS:
        linea = _linea(b, s, SA, "Press de hombro sentado")
        assert "TOPE 22,5 kg" in linea, linea
        kg.append(_kg(linea))
    assert kg[0] == 20.0, kg
    assert max(kg) <= 22.5, f"el press pasa el tope: {kg}"
    for antes, despues in zip(kg, kg[1:]):
        assert despues - antes <= 2.5, f"salto de carga grande: {antes} → {despues}"
    # La S1 sube reps, no carga: 3×8 en el Bloque 3 → 3×10 ahora.
    assert _series_reps(_linea(b, 1, SA, "Press de hombro sentado")) == (3, 10)


def test_floor_press_con_tope_de_22_5():
    """Dato del atleta (30/11): entre 25 y 30 kg por mancuerna le quedaban molestias."""
    b = _builder()
    kg = []
    for s in SEMANAS:
        linea = _linea(b, s, SB, "Floor press")
        for clave in ("TOPE 22,5 kg", "agarre neutro", "si el hombro amanece molesto, sale"):
            assert clave in linea, f"S{s}: el floor press no dice '{clave}'"
        kg.append(_kg(linea))
    assert max(kg) <= 22.5, f"el floor press pasa el tope: {kg}"
    for antes, despues in zip(kg, kg[1:]):
        assert despues - antes <= 2.5, f"salto de carga grande: {antes} → {despues}"


def test_ejercicios_nuevos_confirmados_para_el_hombro():
    """Confirmados el 30/11: remo con pecho apoyado, remo en polea, extensión arriba."""
    b = _builder()
    for s in SEMANAS:
        _linea(b, s, SA, "Remo con pecho apoyado")
        _linea(b, s, SB, "Remo sentado en polea")
        assert "si molesta el hombro, sale" in _linea(
            b, s, SA, "Extensión de tríceps sobre la cabeza")


def test_manguito_completo_en_los_dos_dias_de_tren_superior():
    b = _builder()
    claves = ("Reverse fly", "Rotación externa con banda", "Face pull", "Serrato punch",
              "Prone IYT", "Band pull-apart", "Colgado activo", "Rotación externa en polea")
    for s in SEMANAS:
        for n, dias in ((4, (SA, SB)), (3, (SA,))):
            semana = b.construir_semana(s, dias=n)
            for dia in dias:
                texto = " ".join(_lineas_dia(semana, dia))
                for clave in claves:
                    assert clave in texto, f"{n}d · S{s}: falta {clave} en {dia}"


def test_face_pull_siempre_con_tension_muy_baja():
    b = _builder()
    for l in _todas_las_lineas(b.construir_semana(1, dias=4)):
        if l.startswith("Face pull"):
            assert "TENSIÓN MUY BAJA" in l, l


def test_push_ups_con_agarre_neutro():
    b = _builder()
    for s in SEMANAS:
        linea = _linea(b, s, SB, "Push-ups")
        assert "agarre neutro" in linea, linea
        assert "si pincha el hombro, se sacan" in linea, linea


# ═══════════════════════════════════════════════════════════════
# TREN SUPERIOR: tracción con tempo y brazos frescos
# ═══════════════════════════════════════════════════════════════

def test_dominada_estricta_el_tempo_es_condicion():
    b = _builder()
    for s in SEMANAS:
        linea = _linea(b, s, SA, "Dominada estricta")
        assert "2s bajando en TODAS las reps" in linea, linea
        _, reps = _series_reps(linea)
        assert reps <= 6, f"S{s}: series largas rompen el tempo -> {linea}"
    assert _series_reps(_linea(b, 1, SA, "Dominada estricta")) == (5, 5)
    s2 = _linea(b, 2, SA, "Dominada estricta")
    assert "solo si" in s2 and "si no, 5×5" in s2, s2


def test_volumen_de_traccion_vertical_tope_45():
    """Mismo techo que el Bloque 3: con más de 45 tracciones se rompía el tempo."""
    b = _builder()
    for s in SEMANAS:
        total = sum(_volumen(_linea(b, s, SA, nombre))
                    for nombre in ("C2B o dominada con pausa", "Dominada estricta"))
        assert total <= 45, f"S{s}: {total} tracciones"


def test_c2b_calibrado_con_el_maximo_de_14():
    maximo = 14
    b = _builder()
    for s in (3, 4):
        linea = _linea(b, s, SA, "C2B o dominada con pausa")
        assert f"{maximo} seguidas" in linea and "NUNCA al fallo" in linea, linea
        _, reps = _series_reps(linea)
        assert 0.35 <= reps / maximo <= 0.50, f"S{s}: {reps} reps = {reps / maximo:.0%}"


def test_curl_w_vuelve_a_10_kg_y_va_fresco():
    """
    Cierre del Bloque 3: con 12,5 kg/lado no salían las reps porque llegaba
    fundido de dominadas y C2B. Vuelve a 10 kg/lado × 12 (la regla de la
    planilla) y va en el primer bloque de Superior B, el día sin dominadas.
    """
    b = _builder()
    assert _prescripcion(_linea(b, 1, SB, "Curl bíceps barra W")).startswith("10 kg/lado · 3×12")

    sb = _dia_por_titulo(b, SB)
    primero = [sec for sec in sb.secciones if sec.header.startswith("1 ·")][0]
    assert any(e.nombre == "Curl bíceps barra W" for e in primero.ejercicios)

    sa = _dia_por_titulo(b, SA)
    nombres_sa = [e.nombre.lower() for sec in sa.secciones for e in sec.ejercicios]
    assert not any("curl" in nombre for nombre in nombres_sa), \
        "Superior A (el de las dominadas) no lleva curls"


def test_brazos_progresan_reps_antes_que_carga():
    b = _builder()
    w = [(_kg(l), _series_reps(l)[1])
         for l in (_linea(b, s, SB, "Curl bíceps barra W") for s in (1, 2, 3))]
    assert w[0][0] == w[1][0] and w[1][1] > w[0][1], f"curl W: {w}"
    assert w[2][0] > w[1][0], f"curl W sube carga recién en la S3: {w}"

    martillo = [(_kg(l), _series_reps(l)[1])
                for l in (_linea(b, s, SB, "Curl martillo") for s in (1, 2, 3))]
    assert martillo[1][0] == martillo[2][0] and martillo[2][1] > martillo[1][1], martillo


# ═══════════════════════════════════════════════════════════════
# ZONA 2 Y GASTO
# ═══════════════════════════════════════════════════════════════

def test_zona_2_al_final_de_cada_dia_de_pierna():
    b = _builder()
    for n in VARIANTES:
        for s in SEMANAS:
            semana = b.construir_semana(s, dias=n)
            for dia in (PA, PB):
                headers = _headers(semana, dia)
                i = [k for k, h in enumerate(headers) if h.startswith("ZONA 2")]
                assert i, f"{n}d · S{s} · {dia}: sin Zona 2"
                despues = headers[i[0] + 1:]
                assert all(h.startswith(("PLAN B", "REGISTRAR")) for h in despues), \
                    f"{n}d · S{s} · {dia}: hay trabajo después de la Zona 2 -> {despues}"
                zona = " ".join(_seccion(semana, dia, "ZONA 2"))
                for clave in ("115-125 ppm", "techo duro 130", "nivel 1 → bici"):
                    assert clave in zona, f"{n}d · S{s} · {dia}: '{clave}'"


def test_zona_2_arranca_corta_y_despues_25_a_30_min():
    b = _builder()
    primera = _linea(b, 1, PA, "Duración")
    assert _minutos(primera) <= 20 and "prueba" in primera, primera
    for s in SEMANAS:
        for dia in (PA, PB):
            if (s, dia) == (1, PA):
                continue
            minutos = _minutos(_linea(b, s, dia, "Duración"))
            assert 25 <= minutos <= 30, f"S{s} · {dia}: {minutos} min"


def test_no_hay_finisher_ni_wod_en_ningun_dia():
    b = _builder()
    for n in VARIANTES:
        for s in SEMANAS:
            semana = b.construir_semana(s, dias=n)
            for dia in semana.dias:
                headers = " ".join(_headers(semana, dia.titulo)).upper()
                assert "WOD" not in headers and "FINISHER" not in headers, \
                    f"{n}d · S{s} · {dia.titulo}: {headers}"


def test_nota_global_lleva_las_reglas_del_bloque():
    nota = _builder().program.nota_global
    for regla in (
        "peso (promedio de 3 mañanas) y cintura",          # cómo se mide la prioridad 1
        "reposo de piernas hasta el miércoles 2/12 inclusive",
        "hasta 2/10 durante el ejercicio",
        "Se sube de nivel por test, no por fecha",
        "el fútbol, recién con el test de nivel 4 aprobado",
        "sin plancha lateral completa sobre la izquierda",
        "no trabes la extensión con carga",
        "siempre empezá por la IZQUIERDA",
        "Sesión ≤ 1:15",
        "S1 mar · jue · vie · sáb",
        "caminata opcional de 30-40 min",
        "ecografía",
    ):
        assert regla in nota, f"falta en la nota global: {regla}"


# ═══════════════════════════════════════════════════════════════
# PROGRESIÓN Y DESCARGA
# ═══════════════════════════════════════════════════════════════

def test_s1_reingreso_suave_de_piernas():
    b = _builder()
    assert "reingreso" in _linea(b, 1, PA, "Curl femoral unilateral")
    assert "SOLO DER" in _linea(b, 1, PA, "Sentadilla (según el nivel)")
    for nombre in ("Hip thrust", "Bisagra (según el nivel)"):
        assert "SOLO si pasaste el test" in _linea(b, 1, PB, nombre), nombre


def test_cargas_de_pierna_vuelven_por_debajo_del_bloque_3():
    """
    Después de 2 semanas sin piernas y con el glúteo en rehab, la sentadilla y
    el hip thrust vuelven por debajo de las cargas del Bloque 3 (67,5-72,5 kg y
    77,5-82,5 kg) y suben recién cuando el nivel lo permite.
    """
    b = _builder()
    squat = [_kg(_linea(b, s, PA, "Sentadilla (según el nivel)")) for s in (2, 3, 4)]
    assert max(squat) <= 60 and squat[1] > squat[0] and squat[2] < squat[1], squat
    hip = [_kg(_linea(b, s, PB, "Hip thrust")) for s in SEMANAS]
    assert max(hip) <= 65 and hip == sorted(hip[:3]) + [hip[3]] and hip[3] < hip[2], hip


def test_deload_baja_el_volumen():
    b = _builder()
    for dia, nombre in ((SA, "Dominada estricta"), (SA, "Press de hombro sentado"),
                        (SA, "Tríceps pushdown"), (SB, "Curl bíceps barra W"),
                        (SB, "Push-ups"), (SB, "Dragon flag"), (PB, "Hip thrust"),
                        (PA, "Curl femoral unilateral")):
        s3 = _volumen(_linea(b, 3, dia, nombre))
        s4 = _volumen(_linea(b, DELOAD, dia, nombre))
        assert s4 < s3, f"{nombre}: S3 {s3} → S4 {s4}"


def test_cargas_estimadas_marcadas_solo_en_s1():
    b = _builder()
    for dia, nombre in ((SA, "Remo con pecho apoyado"),
                        (SA, "Extensión de tríceps sobre la cabeza"),
                        (SB, "Remo sentado en polea")):
        assert "orientativa" in _linea(b, 1, dia, nombre), f"{nombre} S1 sin marca"
        assert "orientativa" not in _linea(b, 2, dia, nombre), f"{nombre} S2 con marca"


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
