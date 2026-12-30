"""
Tests del Bloque 4 · Rearmado de diciembre (carril data-driven).
Corré:  python tests/test_bloque_recomposicion_b4_rearmado.py

Mismo criterio que las suites de los bloques anteriores: además de verificar
que el YAML parsee, blindan las decisiones del 7/12/2026 para que editar el
YAML no pueda generar una planilla peligrosa. El 14/12/2026 se sumaron las
decisiones de la S2: test 2 → 3 aprobado, split squat en lugar de la prensa (no
hay en ninguno de los dos gimnasios) y press plano en banco en lugar del floor
press.

  · Estructura       → tracción · pierna A · empuje · pierna B, de martes a
                       viernes; torso y pierna alternan; con 3 o 2 días el
                       torso se junta en un día y la rehab no se toca.
  · Glúteo medio izq → nivel 2 desde el test del 3/12, niveles por test,
                       dolor máximo 2/10; kipping, saltos, trote y fútbol
                       vuelven por nivel; test de nivel 4 en Navidad.
  · Rodilla izq      → TKE, wall sit, dead bug, abducción y monster walk no
                       se pierden; la izquierda hace una serie más.
  · Hombro derecho   → press sentado y press plano con tope de 22,5 kg (el
                       de pie, solo si el rack está ocupado), gestos vedados
                       fuera, manguito completo en el torso.
  · Brazos           → bíceps fresco el día de empuje (curl W primero) y
                       tríceps fresco el día de tracción.
  · Gasto            → sin Zona 2 al final de la pierna: caminatas y un
                       finisher corto, sin saltos ni trote, que es lo primero
                       que se cae si el reloj no da.
"""

import io
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.bloque_builder import BloqueBuilder
from src.bloque_exporter import BloqueExporter

NOMBRE = "recomposicion_b4_rearmado"
VARIANTES = (2, 3, 4)
SEMANAS = range(1, 4)
DELOAD = 3
TR, PA, EM, PB, TC = ("TRACCIÓN + TRÍCEPS", "PIERNA A", "EMPUJE + BÍCEPS",
                      "PIERNA B", "TORSO COMPLETO")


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


def _wod(b, semana, titulo):
    lineas = [l for l in _seccion(b.construir_semana(semana), titulo, "FINISHER")
              if l.startswith("WOD")]
    assert lineas, f"S{semana} · {titulo}: sin WOD"
    return lineas[0]


# ═══════════════════════════════════════════════════════════════
# ESTRUCTURA DEL BLOQUE
# ═══════════════════════════════════════════════════════════════

def test_carga_metadatos():
    b = _builder()
    assert b.program.nombre == "Bloque 4 · Rearmado de diciembre"
    assert b.program.atleta == "Luciano"
    assert b.program.tema == "arena"
    assert b.total_semanas == 3
    assert b.program.semana_deload == DELOAD
    assert b.dias_disponibles == [2, 3, 4]
    assert b.program.variante_default == 4


def test_las_fases_nombran_las_semanas_del_bloque():
    """El rearmado cubre la S2, la S3 y la S4 del Bloque 4: el título lo dice."""
    b = _builder()
    for numero, etiqueta in zip(SEMANAS, ("S2", "S3", "S4")):
        assert b.program.fase(numero).startswith(etiqueta), b.program.fase(numero)


def test_variantes_de_dias():
    b = _builder()
    esperado = {4: [TR, PA, EM, PB], 3: [TC, PA, PB], 2: [PA, TC]}
    for n, titulos in esperado.items():
        for s in SEMANAS:
            assert [d.titulo for d in b.construir_semana(s, dias=n).dias] == titulos


def test_variante_invalida():
    b = _builder()
    for malo in (1, 5):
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


def test_ninguna_sesion_declara_mas_de_1_15():
    b = _builder()
    for clave, dia in b.program.dias.items():
        nums = [int(x) for x in re.findall(r"\d+", dia.duracion)]
        assert nums and max(nums) <= 75, f"{clave}: duración '{dia.duracion}'"


def test_torso_y_pierna_alternan_de_martes_a_viernes():
    """Cuatro días seguidos: nunca dos de torso ni dos de pierna pegados."""
    b = _builder()
    for s in SEMANAS:
        titulos = [d.titulo for d in b.construir_semana(s, dias=4).dias]
        tipos = ["pierna" if t.startswith("PIERNA") else "torso" for t in titulos]
        for hoy, manana in zip(tipos, tipos[1:]):
            assert hoy != manana, titulos


def test_con_tres_dias_se_junta_el_torso_y_no_se_pierde_la_rehab():
    """Si la semana aprieta, las dos de pierna (rehab y tests) salen enteras."""
    b = _builder()
    for s in SEMANAS:
        tres, cuatro = b.construir_semana(s, dias=3), b.construir_semana(s, dias=4)
        for titulo in (PA, PB):
            assert _lineas_dia(tres, titulo) == _lineas_dia(cuatro, titulo), \
                f"S{s}: {titulo} cambia entre 3 y 4 días"


def test_torso_completo_se_arma_por_referencia():
    """TC no repite prescripciones: cada ejercicio sale igual que en TR o EM."""
    b = _builder()
    nombres = ("Curl bíceps barra W", "Press de hombro sentado", "Dominada estricta",
               "Isométrico de glúteo", "Remo bajo convergente", "Press plano",
               "Extensión de tríceps sobre la cabeza", "Pallof press")
    for s in SEMANAS:
        cuatro, dos = b.construir_semana(s, dias=4), b.construir_semana(s, dias=2)
        fuente = set(_lineas_dia(cuatro, TR)) | set(_lineas_dia(cuatro, EM))
        for nombre in nombres:
            linea = [l for l in _lineas_dia(dos, TC) if l.startswith(nombre)][0]
            assert linea in fuente, f"S{s}: '{nombre}' en TC no coincide con TR/EM"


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
    cli.console = Console(file=buffer, width=240, highlight=False, no_color=True)
    try:
        cli.leyenda_dias(variantes)
    finally:
        cli.console = original
    lineas = [l.strip() for l in buffer.getvalue().splitlines() if l.strip()]

    for v in variantes:
        for d in v["dias"]:
            assert any(d["subtitulo"] in l for l in lineas), \
                f"'{d['titulo']}' sin descripción en la leyenda"

    def entrada(titulo):
        return [l for l in lineas if l.startswith(titulo)][0]

    assert not entrada(PA).endswith("días)"), entrada(PA)          # en las 3 variantes
    assert entrada(TC).endswith("(con 2 y 3 días)"), entrada(TC)
    assert entrada(TR).endswith("(solo con 4 días)"), entrada(TR)


def test_exporta_excel_para_cada_variante():
    b = _builder()
    with tempfile.TemporaryDirectory() as tmp:
        exp = BloqueExporter(output_dir=tmp, tema=b.program.tema)
        for n in VARIANTES:
            for s in SEMANAS:
                ruta = exp.exportar_semana(b.construir_semana(s, dias=n),
                                           f"prueba_S{s}_{n}dias")
                assert os.path.exists(ruta) and os.path.getsize(ruta) > 0


def test_convive_con_el_bloque_4_original():
    """La S1 se hizo con recomposicion_b4: ese archivo sigue cargando igual."""
    b4 = BloqueBuilder(nombre_bloque="recomposicion_b4")
    assert b4.program.nombre == "Bloque 4 · Rehab glúteo + Recomposición"
    assert b4.total_semanas == 4


# ═══════════════════════════════════════════════════════════════
# GLÚTEO MEDIO IZQUIERDO: niveles y tests
# ═══════════════════════════════════════════════════════════════

def test_rehab_de_gluteo_en_todas_las_sesiones():
    """Isométricos en los días de torso y el bloque completo en los de pierna."""
    b = _builder()
    for n in VARIANTES:
        for s in SEMANAS:
            semana = b.construir_semana(s, dias=n)
            for d in semana.dias:
                lineas = _lineas_dia(semana, d.titulo)
                if d.titulo.startswith("PIERNA"):
                    assert any(h.startswith("GLÚTEO MEDIO") for h in _headers(semana, d.titulo))
                else:
                    assert any(l.startswith("Isométrico de glúteo") for l in lineas), \
                        f"{n}d · S{s}: {d.titulo} sin isométricos"


def test_el_isometrico_de_torso_va_en_los_descansos():
    b = _builder()
    for s in SEMANAS:
        semana = b.construir_semana(s)
        for titulo in (TR, EM):
            linea = _linea(b, s, titulo, "Isométrico de glúteo")
            assert linea.startswith("Isométrico de glúteo (en los descansos)"), linea
            items = " ".join(_lineas_dia(semana, titulo))
            assert "En cada descanso, el isométrico de glúteo" in items, titulo


def test_la_s2_arranca_en_nivel_2():
    """El test de entrada salió el jueves 3/12 (1-2/10, sin caída de cadera)."""
    b = _builder()
    for titulo in (PA, PB):
        assert "NIVEL 2" in _linea(b, 1, titulo, "Nivel de la semana")


def test_regla_del_dolor_en_la_nota_y_en_los_bloques():
    b = _builder()
    assert "dolor hasta 2/10" in b.program.nota_global
    for s in SEMANAS:
        semana = b.construir_semana(s)
        for titulo in (PA, PB):
            assert any("2/10" in l for l in _seccion(semana, titulo, "GLÚTEO MEDIO"))


def test_los_niveles_se_suben_por_test_no_por_fecha():
    b = _builder()
    assert "por test, no por fecha" in b.program.nota_global
    nivel_s3 = _linea(b, 2, PA, "Nivel de la semana")
    assert "NIVEL 3" in nivel_s3 and "aprobaste el test del viernes 11/12" in nivel_s3, nivel_s3


def test_test_2_a_3_el_11_12_aprobado():
    """El viernes 11/12 pasó al nivel 3: la S3 ya no repite el test."""
    b = _builder()
    s2 = _linea(b, 1, PB, "Test")
    assert "NIVEL 2 → 3" in s2 and "11/12" in s2 and "18/12" in s2, s2
    for titulo in (PA, PB):
        s3 = _linea(b, 2, titulo, "Test")
        assert "pasaste al nivel 3" in s3 and "22/12" in s3, s3


def test_cada_semana_trae_la_version_del_nivel_anterior():
    b = _builder()
    for titulo in (PA, PB):
        for nombre in ("Abducción", "Puente de glúteo", "Isométrico contra la pared",
                       "Monster walk"):
            assert "nivel 1" in _linea(b, 1, titulo, nombre), f"S2 · {nombre}"
            assert "(nivel 2:" in _linea(b, 2, titulo, nombre), f"S3 · {nombre}"
    for titulo, nombre in ((PA, "Sentadilla"), (PA, "Unilateral"), (PB, "Hip thrust"),
                           (PB, "Bisagra"), (PB, "Plancha lateral")):
        assert "nivel 1" in _linea(b, 1, titulo, nombre), f"S2 · {nombre}"
        assert "(nivel 2:" in _linea(b, 2, titulo, nombre), f"S3 · {nombre}"


def test_sin_plancha_lateral_completa_sobre_la_izquierda_hasta_el_nivel_3():
    b = _builder()
    s2 = _prescripcion(_linea(b, 1, PB, "Plancha lateral"))
    assert "IZQ DE RODILLAS" in s2 and "completa" not in s2, s2
    for s in (2, 3):
        assert "(nivel 2: la IZQ de rodillas)" in _linea(b, s, PB, "Plancha lateral")
    assert "sin plancha lateral completa sobre la izquierda" in b.program.nota_global


def test_kipping_vuelve_por_nivel():
    b = _builder()
    s2 = _prescripcion(_linea(b, 1, TR, "C2B o dominada con pausa"))
    assert s2.startswith("SIN kipping"), s2
    s3 = _prescripcion(_linea(b, 2, TR, "C2B o dominada con pausa"))
    assert s3.startswith("C2B con kipping") and "(nivel 2: dominada con pausa" in s3, s3
    # El T2B con kipping vuelve en el nivel 4: en este bloque no aparece.
    for n in VARIANTES:
        for s in SEMANAS:
            for l in _todas_las_lineas(b.construir_semana(s, dias=n)):
                assert "T2B" not in l, l


def test_saltos_trote_y_futbol_recien_con_el_test_de_nivel_4():
    b = _builder()
    for n in VARIANTES:
        for s in SEMANAS:
            for l in _todas_las_lineas(b.construir_semana(s, dias=n)):
                bajo = l.lower()
                if "saltitos" in bajo or "trote suave" in bajo:
                    assert "TEST DE NIVEL 4" in l, l
    assert "el fútbol, recién con el test de nivel 4 aprobado" in b.program.nota_global


def test_test_de_nivel_4_en_la_semana_de_navidad_con_dos_dias():
    b = _builder()
    semana = b.construir_semana(DELOAD, dias=2)
    assert [d.titulo for d in semana.dias] == [PA, TC]
    test = [l for l in _lineas_dia(semana, PA) if l.startswith("Test")][0]
    for clave in ("TEST DE NIVEL 4", "22/12", "rodilla vendada",
                  "SOLO si la S3 fue en nivel 3"):
        assert clave in test, f"falta '{clave}'"
    assert "Sin finisher" in _wod(b, DELOAD, PA)


# ═══════════════════════════════════════════════════════════════
# RODILLA IZQUIERDA Y PIERNA IZQUIERDA
# ═══════════════════════════════════════════════════════════════

def test_rehab_de_rodilla_no_se_pierde():
    b = _builder()
    for n in VARIANTES:
        for s in SEMANAS:
            semana = b.construir_semana(s, dias=n)
            for d in semana.dias:
                if not d.titulo.startswith("PIERNA"):
                    continue
                calentamiento = " ".join(_seccion(semana, d.titulo, "CALENTAMIENTO · rodilla"))
                for clave in ("TKE", "Wall sit", "Dead bug"):
                    assert clave in calentamiento, f"{n}d · S{s} · {d.titulo}: falta {clave}"
                gluteo = " ".join(_seccion(semana, d.titulo, "GLÚTEO MEDIO"))
                for clave in ("Abducción", "Monster walk"):
                    assert clave in gluteo, f"{n}d · S{s} · {d.titulo}: falta {clave}"


def test_la_izquierda_empieza_y_hace_una_serie_mas():
    """Prioridad 3: recuperar la pierna izquierda dentro de la 1:15."""
    b = _builder()
    casos = [(PA, "Curl femoral unilateral", SEMANAS), (PA, "Unilateral", SEMANAS),
             (PB, "Split squat con mancuernas", SEMANAS), (PB, "Bisagra", (2, 3))]
    for titulo, nombre, semanas in casos:
        for s in semanas:
            linea = _linea(b, s, titulo, nombre)
            m = re.search(r"IZQ (\d+)×.*?DER (\d+)×", _prescripcion(linea))
            assert m, linea
            assert int(m.group(1)) == int(m.group(2)) + 1, linea
            assert "IZQ primero" in linea, linea
    assert "siempre empezá por la IZQUIERDA, que hace una serie más" in b.program.nota_global


def test_split_squat_con_la_misma_carga_en_las_dos_piernas():
    b = _builder()
    for s in SEMANAS:
        assert "misma carga en las dos piernas" in _linea(b, s, PB, "Split squat con mancuernas")


def test_nada_se_traba_en_extension():
    """Dolía al bloquear la rodilla del todo: los cues lo dicen donde importa."""
    b = _builder()
    for s in SEMANAS:
        assert "no trabes" in _linea(b, s, PA, "Sentadilla (según el nivel)")
        assert "no trabes" in _linea(b, s, PA, "Unilateral (según el nivel)")
        assert "no trabes" in _linea(b, s, PB, "Split squat con mancuernas")
        assert "sin trabar" in _linea(b, s, PB, "Bisagra (según el nivel)")
    assert "no trabes la extensión" in b.program.nota_global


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
# HOMBRO DERECHO, MUÑECA Y EQUIPO
# ═══════════════════════════════════════════════════════════════

def test_gestos_prohibidos_en_todas_las_variantes_y_semanas():
    """
    El press de banca con barra sigue vedado. El press plano con mancuernas en
    banco entra el 14/12 (con 2×22,5 kg el hombro amaneció bien), con tope de
    22,5 kg.
    """
    b = _builder()
    vedados = ["push press", "jerk", "thruster", "press militar", "vuelo lateral",
               "vuelos laterales", "elevaciones laterales", "press banca",
               "press de banca", "fondos", "ring dip", "muscle-up", "pistol",
               "burpee", "wall ball", "box jump", "double under"]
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
                    assert "sentado en el piso" in l and "TOPE 22,5 kg" in l, l


def test_press_sentado_y_press_plano_con_tope_de_22_5():
    b = _builder()
    for s in SEMANAS:
        assert _kg(_linea(b, s, EM, "Press de hombro sentado")) <= 22.5
        assert _kg(_linea(b, s, EM, "Press plano")) <= 22.5


def test_press_y_press_plano_suben_lo_que_sobro_en_la_s1():
    """S1: press 20 kg 3×10 y floor press 17,5 kg 3×10 sobrados, hombro en 0."""
    b = _builder()
    assert _kg(_linea(b, 1, EM, "Press de hombro sentado")) == 22.5
    assert _kg(_linea(b, 1, EM, "Press plano")) == 20


def test_manguito_completo_en_los_dias_de_torso():
    b = _builder()
    claves = ("Reverse fly", "Rotación externa con banda", "Face pull", "Serrato punch",
              "Prone IYT", "Band pull-apart", "Colgado activo", "Rotación externa en polea")
    for s in SEMANAS:
        for n in VARIANTES:
            semana = b.construir_semana(s, dias=n)
            for d in semana.dias:
                if d.titulo.startswith("PIERNA"):
                    continue
                texto = " ".join(_lineas_dia(semana, d.titulo))
                for clave in claves:
                    assert clave in texto, f"{n}d · S{s}: falta {clave} en {d.titulo}"


def test_face_pull_siempre_con_tension_muy_baja():
    b = _builder()
    for l in _todas_las_lineas(b.construir_semana(1, dias=4)):
        if l.startswith("Face pull"):
            assert "TENSIÓN MUY BAJA" in l, l


def test_push_ups_con_agarre_neutro_y_muñequeras():
    b = _builder()
    for s in SEMANAS:
        linea = _linea(b, s, EM, "Push-ups")
        for clave in ("agarre neutro", "muñequeras", "si pincha el hombro, se sacan"):
            assert clave in linea, linea
    for s in (1, 2):
        wod = _wod(b, s, PB)
        if "push-ups" in wod:
            assert "push-ups sobre mancuernas" in wod, wod


def test_muñequeras_en_lo_que_carga_la_muñeca():
    b = _builder()
    for nombre in ("Press de hombro sentado", "Press plano", "Push-ups", "Curl bíceps barra W"):
        assert "muñequera" in _linea(b, 1, EM, nombre), nombre
    assert "Muñequeras en todo lo que cargue la muñeca derecha" in b.program.nota_global


def test_alternativa_si_el_equipo_esta_ocupado():
    """En la S1 cambió ejercicios porque la polea y el banco estaban ocupados."""
    b = _builder()
    casos = [(TR, "Remo bajo convergente", "si está ocupada"),
             (TR, "Extensión de tríceps sobre la cabeza", "si la polea está ocupada"),
             (TR, "Remo con pecho apoyado", "si el banco está ocupado"),
             (EM, "Press de hombro sentado", "si el rack está ocupado"),
             (TR, "Rotación externa en polea", "si la polea está ocupada")]
    for s in SEMANAS:
        for titulo, nombre, clave in casos:
            assert clave in _linea(b, s, titulo, nombre), f"S{s} · {nombre}"


# ═══════════════════════════════════════════════════════════════
# TORSO Y BRAZOS
# ═══════════════════════════════════════════════════════════════

def test_curl_w_primero_y_el_dia_sin_traccion():
    """En el Bloque 3 el curl W no salía porque llegaba fundido de las dominadas."""
    b = _builder()
    for s in SEMANAS:
        semana = b.construir_semana(s)
        trabajo = [(h, ls) for h, ls in _dia(semana, EM).bloques
                   if not h.startswith("CALENTAMIENTO")]
        ejercicios = [l for l in trabajo[0][1] if " — " in l]
        assert ejercicios[0].startswith("Curl bíceps barra W"), ejercicios[0]
        assert not any("Dominada" in l or "C2B" in l for l in _lineas_dia(semana, EM))

        torso = _lineas_dia(b.construir_semana(s, dias=2), TC)
        i_curl = [i for i, l in enumerate(torso) if l.startswith("Curl bíceps barra W")][0]
        i_dom = [i for i, l in enumerate(torso) if l.startswith("Dominada estricta")][0]
        assert i_curl < i_dom, "en TC el curl W tiene que ir antes de las dominadas"


def test_triceps_el_dia_de_traccion_y_biceps_el_de_empuje():
    b = _builder()
    for s in SEMANAS:
        semana = b.construir_semana(s)
        traccion, empuje = _lineas_dia(semana, TR), _lineas_dia(semana, EM)
        assert not any(l.startswith("Curl") for l in traccion)
        assert any(l.startswith("Extensión de tríceps") for l in traccion)
        assert any(l.startswith("Patada de tríceps") for l in traccion)
        assert not any("tríceps" in l.lower() for l in empuje if " — " in l)
        assert any(l.startswith("Curl martillo") for l in empuje)


def test_remo_convergente_es_el_remo_principal():
    """Es el remo preferido del atleta: va primero y con más series."""
    b = _builder()
    for s in SEMANAS:
        lineas = _lineas_dia(b.construir_semana(s), TR)
        i_conv = [i for i, l in enumerate(lineas) if l.startswith("Remo bajo convergente")][0]
        i_pecho = [i for i, l in enumerate(lineas) if l.startswith("Remo con pecho apoyado")][0]
        assert i_conv < i_pecho
        conv = _series_reps(_linea(b, s, TR, "Remo bajo convergente"))[0]
        pecho = _series_reps(_linea(b, s, TR, "Remo con pecho apoyado"))[0]
        assert conv >= pecho, f"S{s}: convergente {conv} vs pecho apoyado {pecho}"


def test_dominada_estricta_el_tempo_es_condicion():
    b = _builder()
    for s in SEMANAS:
        linea = _linea(b, s, TR, "Dominada estricta")
        assert "2s bajando en TODAS" in linea and "la serie termina ahí" in linea, linea


def test_c2b_calibrado_con_el_maximo_de_14():
    b = _builder()
    for s in SEMANAS:
        linea = _linea(b, s, TR, "C2B o dominada con pausa")
        assert "14" in linea and "35-50 %" in linea and "NUNCA al fallo" in linea
        series, reps = _series_reps(linea)
        assert reps <= 7, f"S{s}: {reps} reps es más del 50 % de 14"


def test_volumen_de_traccion_vertical_tope_45():
    b = _builder()
    for s in SEMANAS:
        total = (_volumen(_linea(b, s, TR, "C2B o dominada con pausa"))
                 + _volumen(_linea(b, s, TR, "Dominada estricta")))
        assert total <= 45, f"S{s}: {total} reps de tracción vertical"


def test_brazos_progresan_reps_antes_que_carga():
    """
    Curl W y patada: misma carga y más reps en la S3. El curl martillo lo subió
    él a 12,5 kg en la S2, sin dolor (14/12): desde ahí la carga no se toca.
    """
    b = _builder()
    for titulo, nombre in ((EM, "Curl bíceps barra W"), (TR, "Patada de tríceps")):
        s2, s3, s4 = (_linea(b, s, titulo, nombre) for s in SEMANAS)
        assert _kg(s2) == _kg(s3) == _kg(s4), f"{nombre}: la carga no se toca"
        assert _series_reps(s3)[1] > _series_reps(s2)[1], f"{nombre}: S3 sin más reps"
        assert _volumen(s4) < _volumen(s3), f"{nombre}: la descarga no baja"
    s3, s4 = (_linea(b, s, EM, "Curl martillo") for s in (2, 3))
    assert _kg(s3) == _kg(s4) == 12.5, (s3, s4)
    assert "subí REPS antes que carga" in s3, s3
    assert _volumen(s4) < _volumen(s3), "curl martillo: la descarga no baja"


# ═══════════════════════════════════════════════════════════════
# GASTO: CAMINATAS, FINISHER Y COMIDA
# ═══════════════════════════════════════════════════════════════

def test_sin_zona_2_al_final_de_la_pierna_y_con_caminatas():
    b = _builder()
    for n in VARIANTES:
        for s in SEMANAS:
            semana = b.construir_semana(s, dias=n)
            for d in semana.dias:
                assert not any(h.startswith("ZONA 2") for h in _headers(semana, d.titulo))
    assert "caminata de 45-60 min lunes y sábado" in b.program.nota_global


def test_finisher_solo_en_los_dias_de_pierna_y_primero_que_se_cae():
    b = _builder()
    for s in SEMANAS:
        semana = b.construir_semana(s)
        for titulo in (TR, EM):
            assert not any(h.startswith("FINISHER") for h in _headers(semana, titulo))
        for titulo in (PA, PB):
            assert any(h.startswith("FINISHER") for h in _headers(semana, titulo))
            fuerza = " ".join(_seccion(semana, titulo, "FUERZA"))
            assert "se cae el finisher" in fuerza, titulo
    assert "lo primero que se cae es el finisher" in b.program.nota_global


def test_finisher_corto_y_sin_saltos_ni_trote():
    b = _builder()
    for s in SEMANAS:
        for titulo in (PA, PB):
            wod = _wod(b, s, titulo)
            if "Sin finisher" in wod:
                continue
            minutos = int(re.search(r"(\d+)'", wod).group(1))
            assert 6 <= minutos <= 9, f"S{s} · {titulo}: {minutos} min"
            bajo = wod.lower()
            for vedado in ("salto", "trote", "corr", "kipping", "burpee", "swing"):
                assert vedado not in bajo, f"S{s} · {titulo}: '{vedado}' en {wod}"


def test_finisher_rota_emom_amrap_y_for_time():
    b = _builder()
    wods = " ".join(_wod(b, s, t) for s in SEMANAS for t in (PA, PB))
    for formato in ("EMOM", "AMRAP", "For time"):
        assert formato in wods, f"falta un {formato}"


def test_nota_global_lleva_las_reglas_del_rearmado():
    nota = _builder().program.nota_global
    for clave in ("de martes a viernes",
                  "en la cena de lunes, sábado y domingo, la mitad de los hidratos",
                  "lunes 14/12 y lunes 28/12", "15 cm del borde superior de la rótula",
                  "levantate cada 45-60 min", "Sesión ≤ 1:15",
                  "cada ejercicio trae su alternativa"):
        assert clave in nota, f"la nota global no dice '{clave}'"


# ═══════════════════════════════════════════════════════════════
# CARGAS
# ═══════════════════════════════════════════════════════════════

def test_la_pierna_arranca_liviana_en_la_s2():
    """En la S1 no hubo fuerza de pierna: la S2 es el reingreso real."""
    b = _builder()
    assert _kg(_linea(b, 1, PB, "Hip thrust")) <= 40
    assert _kg(_linea(b, 1, PA, "Sentadilla")) <= 50
    assert "2×12,5 kg" in _linea(b, 1, PB, "Bisagra")
    for titulo, nombre in ((PB, "Hip thrust"), (PB, "Bisagra"), (PA, "Curl femoral")):
        assert "es el primero" in _linea(b, 1, titulo, nombre), nombre


def test_las_cargas_de_pierna_suben_solo_por_nivel():
    b = _builder()
    assert _kg(_linea(b, 2, PB, "Hip thrust")) > _kg(_linea(b, 1, PB, "Hip thrust"))
    assert _kg(_linea(b, 3, PB, "Hip thrust")) < _kg(_linea(b, 2, PB, "Hip thrust"))
    assert "(nivel 2:" in _linea(b, 2, PA, "Sentadilla")


def test_deload_baja_el_volumen():
    b = _builder()
    casos = ((TR, "Dominada estricta"), (TR, "Remo bajo convergente"),
             (TR, "Remo con pecho apoyado"), (TR, "Patada de tríceps"),
             (EM, "Press de hombro sentado"), (EM, "Press plano"),
             (EM, "Curl bíceps barra W"), (EM, "Curl martillo"), (EM, "Push-ups"),
             (PB, "Hip thrust"), (PA, "Curl femoral unilateral"))
    for titulo, nombre in casos:
        s3 = _volumen(_linea(b, 2, titulo, nombre))
        s4 = _volumen(_linea(b, DELOAD, titulo, nombre))
        assert s4 < s3, f"{nombre}: S3 {s3} → S4 {s4}"


def test_cargas_estimadas_marcadas_solo_en_la_s2():
    b = _builder()
    linea = "Extensión de tríceps sobre la cabeza"
    assert "orientativa" in _linea(b, 1, TR, linea)
    assert "orientativa" not in _linea(b, 2, TR, linea)


# ═══════════════════════════════════════════════════════════════
# DECISIONES DEL 14/12 (después de la S2)
# ═══════════════════════════════════════════════════════════════

def test_sin_prensa_desde_la_s3():
    """No hay prensa en ninguno de los dos gimnasios (Kanpu y Openbox)."""
    b = _builder()
    assert "prensa" not in b.program.dias["PB"].subtitulo.lower()
    for n in VARIANTES:
        for s in (2, 3):
            semana = b.construir_semana(s, dias=n)
            textos = _todas_las_lineas(semana) + [h for d in semana.dias for h, _ in d.bloques]
            for t in textos:
                assert "prensa" not in t.lower(), f"{n}d · S{s}: {t}"


def test_split_squat_sube_en_la_s3_y_baja_en_la_descarga():
    b = _builder()
    s2, s3, s4 = (_linea(b, s, PB, "Split squat con mancuernas") for s in SEMANAS)
    assert _kg(s2) == 15 and _kg(s3) == 17.5 and _kg(s4) == 15, (s2, s3, s4)
    assert "IZQ 2×10 / DER 1×10" in s4, s4


def test_press_plano_en_banco_desde_la_s3():
    """Lo eligió el 14/12: con 2×22,5 kg en banco, el hombro amaneció bien."""
    b = _builder()
    s2 = _prescripcion(_linea(b, 1, EM, "Press plano"))
    assert s2.startswith("en el piso (floor press)"), s2
    for s in (2, 3):
        linea = _linea(b, s, EM, "Press plano")
        assert _prescripcion(linea).startswith("en banco"), linea
        assert "altura del banco" in linea and "volvés al floor press" in linea, linea
        assert _kg(linea) <= 22.5, linea


def test_press_de_pie_solo_si_el_rack_esta_ocupado():
    b = _builder()
    for s in SEMANAS:
        linea = _linea(b, s, EM, "Press de hombro sentado")
        assert "si el rack está ocupado: de pie, con 2×20 kg" in linea, linea


def test_ajustes_de_carga_por_la_s2():
    """Curl W, extensión con mancuerna y remo con pecho apoyado, según la S2."""
    b = _builder()
    curl = _linea(b, 2, EM, "Curl bíceps barra W")
    assert "si en la 1ª serie no salen 14 limpias, 3×12" in curl, curl
    for s in SEMANAS:
        ext = _linea(b, s, TR, "Extensión de tríceps sobre la cabeza")
        assert "con una mancuerna de 20 kg" in ext, ext
    remo = _linea(b, 2, TR, "Remo con pecho apoyado")
    assert _kg(remo) == 22.5 and _series_reps(remo) == (3, 12), remo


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
