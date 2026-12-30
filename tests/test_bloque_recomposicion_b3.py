"""
Tests del Bloque 3 · Recomposición (carril data-driven).
Corré:  python tests/test_bloque_recomposicion_b3.py

Mismo criterio que las suites del Bloque 1 y del Bloque 2: además de verificar
que el YAML parsee, blindan las decisiones del cierre del Bloque 2 (09/11/2026)
para que editar el YAML no pueda generar una planilla peligrosa.

  · Muñeca derecha  → sin front rack en S1-S2, back squat todo el bloque.
  · Rodilla izq     → curl femoral fresco, nada se traba, pliometría sin subir.
  · Hombro derecho  → press sentado con tope de 22,5 kg, gestos vedados fuera.
  · Tracción        → manda el tempo, menos volumen que en el Bloque 2.
  · C2B             → calibrado con el máximo de 14 seguidas.
  · Plan B          → si duele la rodilla, Zona 2 en máquina en vez de fútbol.
  · Fútbol          → sin WODs ni finishers: la intensidad la pone el partido.
"""

import io
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.bloque_builder import BloqueBuilder
from src.bloque_exporter import BloqueExporter
from src.z2_selector import Z2Selector, DERIVA_ALTA, DERIVA_SUAVE

NOMBRE = "recomposicion_b3"
VARIANTES = (2, 3, 4)
SEMANAS = range(1, 5)
DELOAD = 4


# ─────────────────────────── helpers ───────────────────────────

def _todas_las_lineas(semana):
    lineas = []
    for dia in semana.dias:
        for _, ls in dia.bloques:
            lineas += ls
    return lineas


def _lineas_dia(semana, titulo):
    dia = [d for d in semana.dias if d.titulo == titulo][0]
    return [l for _, ls in dia.bloques for l in ls]


def _headers(semana, titulo):
    dia = [d for d in semana.dias if d.titulo == titulo][0]
    return [h for h, _ in dia.bloques]


def _linea(b, semana, titulo, prefijo, dias=3):
    """La línea de un ejercicio (por su nombre) en la semana y el día pedidos."""
    lineas = [l for l in _lineas_dia(b.construir_semana(semana, dias=dias), titulo)
              if l.startswith(prefijo)]
    assert lineas, f"S{semana} · {titulo}: no encontré '{prefijo}'"
    return lineas[0]


def _prescripcion(linea):
    """Lo que va después del nombre: 'Hip thrust — 80 kg · 3×8' → '80 kg · 3×8'."""
    return linea.split(" — ", 1)[1]


def _kg(linea):
    """Primera carga en kg de la prescripción ('2×17,5 kg' → 17.5)."""
    m = re.search(r"(\d+(?:,\d+)?) kg", _prescripcion(linea))
    assert m, f"sin carga en kg: {linea}"
    return float(m.group(1).replace(",", "."))


def _series_reps(linea):
    """Primer 'series×reps' de la prescripción ('5×5 · …' → (5, 5))."""
    m = re.search(r"(\d+)×(\d+)", _prescripcion(linea))
    assert m, f"sin series×reps: {linea}"
    return int(m.group(1)), int(m.group(2))


def _dia_por_titulo(b, titulo):
    """Definición del día (no la semana resuelta), buscada por título."""
    return [d for d in b.program.dias.values() if d.titulo == titulo][0]


# ═══════════════════════════════════════════════════════════════
# ESTRUCTURA DEL BLOQUE
# ═══════════════════════════════════════════════════════════════

def test_carga_metadatos():
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    assert b.program.nombre == "Bloque 3 · Recomposición"
    assert b.total_semanas == 4
    assert b.program.semana_deload == DELOAD
    assert b.dias_disponibles == [2, 3, 4]
    assert b.program.variante_default == 3


def test_variantes_de_dias():
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    esperado = {
        2: ["FUERZA A", "FUERZA B"],
        3: ["FUERZA A", "ZONA 2 MIXTA", "FUERZA B"],
        4: ["FUERZA A", "ZONA 2 MIXTA", "FUERZA B", "ZONA 2 SUAVE"],
    }
    for n, titulos in esperado.items():
        for s in SEMANAS:
            assert [d.titulo for d in b.construir_semana(s, dias=n).dias] == titulos


def test_variante_invalida():
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    for malo in (1, 5):
        try:
            b.construir_semana(1, dias=malo)
            assert False, f"dias={malo} debería fallar"
        except ValueError:
            pass


def test_ningun_dia_vacio():
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    for n in VARIANTES:
        for s in SEMANAS:
            for d in b.construir_semana(s, dias=n).dias:
                assert d.bloques, f"{d.titulo} vacío (dias={n}, S{s})"


def test_con_dos_dias_salen_las_dos_fuerzas_enteras():
    """
    Prioridad del atleta: si la semana aprieta, primero la fuerza. Con 2 días
    no hay día fusionado ni recorte: FUERZA A y FUERZA B salen idénticas a las
    de la semana de 3. Lo que se cae es la Zona 2 de gimnasio.
    """
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    for s in SEMANAS:
        dos, tres = b.construir_semana(s, dias=2), b.construir_semana(s, dias=3)
        for titulo in ("FUERZA A", "FUERZA B"):
            assert _lineas_dia(dos, titulo) == _lineas_dia(tres, titulo), \
                f"S{s}: {titulo} cambia entre 2 y 3 días"


def test_el_segundo_dia_es_la_zona_2_y_es_mas_corto_que_la_fuerza():
    """El martes (2ª sesión) va la Zona 2 mixta, más corta que los días de fuerza."""
    b = BloqueBuilder(nombre_bloque=NOMBRE)

    def techo(clave):
        nums = [int(x) for x in re.findall(r"\d+", b.program.dias[clave].duracion)]
        return max(nums) if nums else 0

    for n in (3, 4):
        claves = b.program.variantes[n].dias
        assert claves[1] == "Z2M", f"{n} días: el 2º día es {claves[1]}"
        assert techo("Z2M") < min(techo("FA"), techo("FB"))


def test_ninguna_sesion_declara_mas_de_1_15():
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    for clave, dia in b.program.dias.items():
        nums = [int(x) for x in re.findall(r"\d+", dia.duracion)]
        assert nums and max(nums) <= 75, f"{clave}: duración '{dia.duracion}'"


def test_zona_2_suave_solo_con_cuatro_dias():
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    assert b.program.dias["Z2S"].solo_en_variante == 4
    for n in (2, 3):
        assert "Z2S" not in b.program.variantes[n].dias


def test_resumen_para_el_cli_describe_cada_dia():
    for v in BloqueBuilder(nombre_bloque=NOMBRE).resumen_variantes():
        for d in v["dias"]:
            for campo in ("titulo", "subtitulo", "duracion"):
                assert d.get(campo), f"{v['n_dias']}d · {d.get('titulo')}: falta {campo}"


def test_la_leyenda_del_menu_4_describe_los_dias_del_bloque():
    """El bloque se ve bien en la pantalla de días del CLI, sin tocar main.py."""
    from rich.console import Console
    import main as cli

    variantes = BloqueBuilder(nombre_bloque=NOMBRE).resumen_variantes()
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

    # Los días que no están en todas las variantes avisan en cuáles aparecen.
    mixta = [l for l in lineas if l.startswith("ZONA 2 MIXTA")][0]
    suave = [l for l in lineas if l.startswith("ZONA 2 SUAVE")][0]
    fuerza = [l for l in lineas if l.startswith("FUERZA A")][0]
    assert mixta.endswith("días)") and "3 y 4" in mixta, mixta
    assert suave.endswith("días)") and "4" in suave, suave
    assert not fuerza.endswith("días)"), fuerza


def test_exporta_excel_para_cada_variante():
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    with tempfile.TemporaryDirectory() as tmp:
        exp = BloqueExporter(output_dir=tmp, tema=b.program.tema)
        for n in VARIANTES:
            for s in SEMANAS:
                ruta = exp.exportar_semana(b.construir_semana(s, dias=n),
                                           f"prueba_S{s}_{n}dias")
                assert os.path.exists(ruta) and os.path.getsize(ruta) > 0


def test_convive_con_los_bloques_anteriores():
    b1 = BloqueBuilder(nombre_bloque="recomposicion")
    b2 = BloqueBuilder(nombre_bloque="recomposicion_b2")
    assert b1.program.nombre == "Bloque 1 · Recomposición"
    assert b2.program.nombre == "Bloque 2 · Recomposición"
    assert b2.dias_disponibles == [2, 3, 4]


# ═══════════════════════════════════════════════════════════════
# REHAB: lo que no se puede perder al rediseñar
# ═══════════════════════════════════════════════════════════════

def test_rehab_de_rodilla_y_manguito_no_se_pierden():
    """En TODAS las variantes y semanas, incluida la de 2 días."""
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    for n in VARIANTES:
        for s in SEMANAS:
            semana = b.construir_semana(s, dias=n)
            a = " ".join(_lineas_dia(semana, "FUERZA A"))
            bb = " ".join(_lineas_dia(semana, "FUERZA B"))
            for clave in ("Abducción de cadera", "monster walk", "TKE",
                          "Dead bug", "Wall sit"):
                assert clave in a, f"{n}d · S{s}: falta {clave} en FUERZA A"
            for clave in ("Reverse fly", "Rotación externa", "Face pull",
                          "Serrato punch", "Prone IYT", "Band pull-apart",
                          "Colgado activo", "Rotación externa en polea"):
                assert clave in bb, f"{n}d · S{s}: falta {clave} en FUERZA B"


def test_zona_2_mixta_hereda_el_prehab_del_pacing():
    """El PACING salió, pero su prehab de rodilla y hombro sigue en ZONA 2 MIXTA."""
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    for s in SEMANAS:
        z = " ".join(_lineas_dia(b.construir_semana(s, dias=3), "ZONA 2 MIXTA"))
        for clave in ("Abducción de cadera", "Rotación externa", "Band pull-apart",
                      "Face pull", "Serrato punch", "TKE"):
            assert clave in z, f"S{s}: falta {clave} en ZONA 2 MIXTA"


def test_face_pull_siempre_con_tension_muy_baja():
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    for l in _todas_las_lineas(b.construir_semana(1, dias=4)):
        if l.startswith("Face pull"):
            assert "TENSIÓN MUY BAJA" in l, l


# ═══════════════════════════════════════════════════════════════
# MUÑECA DERECHA: sin front rack mientras se calma
# ═══════════════════════════════════════════════════════════════

def test_no_hay_front_squat_en_todo_el_bloque():
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    for n in VARIANTES:
        for s in SEMANAS:
            texto = " ".join(_todas_las_lineas(b.construir_semana(s, dias=n))).lower()
            assert "front squat" not in texto, f"{n}d · S{s}: aparece front squat"


def test_s1_y_s2_sin_recibir_la_barra():
    """Las dos primeras semanas la potencia es clean pull: no hay recepción."""
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    for s in (1, 2):
        presc = _prescripcion(_linea(b, s, "FUERZA A", "Tirón de clean")).split(" · desc")[0]
        assert presc.startswith("CLEAN PULL"), presc
        assert "power clean" not in presc.lower(), presc


def test_hang_power_clean_vuelve_en_s3_con_munequera_y_con_salida():
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    for s in (3, 4):
        linea = _linea(b, s, "FUERZA A", "Tirón de clean")
        assert "HANG POWER CLEAN" in linea and "muñequera" in linea, linea
        assert "clean pull" in linea, f"S{s}: sin salida si la muñeca no está -> {linea}"
    # Vuelve por debajo de los 75 kg del Bloque 2 ("rápida pero exigente").
    assert _kg(_linea(b, 3, "FUERZA A", "Tirón de clean")) <= 72.5


def test_push_ups_con_agarre_neutro():
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    for s in SEMANAS:
        linea = _linea(b, s, "FUERZA A", "Push-ups")
        assert "agarre neutro" in linea, linea
        assert "si pincha el hombro, se sacan" in linea, linea


# ═══════════════════════════════════════════════════════════════
# RODILLA IZQUIERDA
# ═══════════════════════════════════════════════════════════════

def test_curl_femoral_va_fresco_antes_del_hip_thrust():
    """
    El hallazgo del Bloque 2: pegado al hip thrust, la izquierda hacía 5-6 reps
    de 8-10. Ahora va antes y en otro bloque, sin bisagra en la misma superserie.
    """
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    fa = _dia_por_titulo(b, "FUERZA A")

    def seccion_de(nombre):
        return [i for i, sec in enumerate(fa.secciones)
                if any(e.nombre == nombre for e in sec.ejercicios)][0]

    i_curl, i_hip = seccion_de("Curl femoral unilateral"), seccion_de("Hip thrust")
    assert i_curl < i_hip, "el curl femoral tiene que ir ANTES del hip thrust"
    companeros = [e.nombre.lower() for e in fa.secciones[i_curl].ejercicios]
    for bisagra in ("hip thrust", "rdl", "peso muerto"):
        assert not any(bisagra in c for c in companeros), \
            f"el curl femoral comparte bloque con '{bisagra}'"


def test_curl_femoral_tiene_serie_extra_izquierda_en_todas_las_semanas():
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    for s in SEMANAS:
        linea = _linea(b, s, "FUERZA A", "Curl femoral unilateral")
        m = re.search(r"IZQ (\d)×\d+(?:-\d+)? / DER (\d)×", linea)
        assert m and int(m.group(1)) == int(m.group(2)) + 1, linea


def test_curl_femoral_apunta_a_8_reps_limpias():
    """La carga se recalibra: el piso de reps es 8 y no sube en la S1."""
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    assert "recalibrar" in _linea(b, 1, "FUERZA A", "Curl femoral unilateral")
    for s in SEMANAS:
        linea = _linea(b, s, "FUERZA A", "Curl femoral unilateral")
        assert "8 reps LIMPIAS" in linea, linea
        assert re.search(r"IZQ \d×8", linea), linea


def test_unilaterales_empiezan_por_izquierda():
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    for s in SEMANAS:
        lineas = _todas_las_lineas(b.construir_semana(s, dias=3))
        for nombre in ("Curl femoral unilateral", "Step-up lateral",
                       "RDL unilateral con mancuernas", "Pallof press"):
            match = [l for l in lineas if l.startswith(nombre)]
            assert match, f"S{s}: no encontré '{nombre}'"
            assert "IZQ primero" in match[0], f"'{nombre}' sin cue de lado -> {match[0]}"


def test_nada_se_traba_en_extension():
    """Duele al bloquear la rodilla del todo: los cues lo dicen donde importa."""
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    for s in SEMANAS:
        assert "no trabes" in _linea(b, s, "FUERZA A", "Back squat")
        assert "no trabes" in _linea(b, s, "FUERZA A", "Step-up lateral")
        assert "sin trabar" in _linea(b, s, "FUERZA B", "RDL unilateral")
        assert "sin forzar el bloqueo" in _linea(b, s, "FUERZA A", "TKE con banda")
    assert "no trabes la extensión" in b.program.nota_global


def test_pliometria_no_sube_altura_ni_volumen():
    """El impacto de la semana lo pone el fútbol: el box jump queda como estaba."""
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    for s in SEMANAS:
        linea = _linea(b, s, "FUERZA B", "Seated box jump")
        assert "subir" not in linea.lower(), linea
        series, reps = _series_reps(linea)
        assert series * reps <= 9, linea
        assert "bajá CAMINANDO" in linea, linea
    # Y no entra ningún otro salto en el bloque.
    texto = " ".join(_todas_las_lineas(b.construir_semana(1, dias=4))).lower()
    for salto in ("box jump over", "broad jump", "salto al cajón de pie", "burpee"):
        assert salto not in texto, f"aparece '{salto}'"


def test_back_squat_mantiene_3s_de_bajada_y_progresa():
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    cargas = []
    for s in SEMANAS:
        linea = _linea(b, s, "FUERZA A", "Back squat")
        assert "3s bajando" in linea and "RPE 7" in linea, linea
        cargas.append(_kg(linea))
    # Arranca en los pesos del front squat del Bloque 2 (pedido del atleta).
    assert cargas == [67.5, 70.0, 72.5, 60.0], cargas


def test_las_cargas_pesadas_suben_de_a_2_5_kg():
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    for dia, nombre in (("FUERZA A", "Back squat"), ("FUERZA A", "Hip thrust")):
        kg = [_kg(_linea(b, s, dia, nombre)) for s in SEMANAS]
        for antes, despues in zip(kg[:2], kg[1:3]):
            assert 0 <= despues - antes <= 2.5, f"{nombre}: salto {antes} → {despues}"
        assert kg[3] < kg[0], f"{nombre}: la descarga no baja de la S1 ({kg})"


# ═══════════════════════════════════════════════════════════════
# HOMBRO DERECHO
# ═══════════════════════════════════════════════════════════════

def test_gestos_prohibidos_en_todas_las_variantes_y_semanas():
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    vedados = ["push press", "jerk", "thruster", "press militar", "vuelo lateral",
               "vuelos laterales", "elevaciones laterales", "press banca",
               "press de banca", "fondos", "ring dip", "muscle-up", "pistol"]
    for n in VARIANTES:
        for s in SEMANAS:
            texto = " ".join(_todas_las_lineas(b.construir_semana(s, dias=n))).lower()
            for v in vedados:
                assert v not in texto, f"{n}d · S{s}: aparece '{v}'"


def test_press_de_hombro_solo_en_su_version_permitida():
    """
    La única excepción sigue siendo la misma: mancuernas, sentado en el piso,
    espalda en el rack. Cualquier otra línea con 'press de hombro' es un error.
    """
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    for n in VARIANTES:
        for s in SEMANAS:
            for l in _todas_las_lineas(b.construir_semana(s, dias=n)):
                if "press de hombro" in l.lower():
                    assert l.startswith("Press de hombro sentado en el piso"), l
                    assert "rack" in l and "db" in l, l


def test_press_sentado_sube_de_a_poco_y_con_tope():
    """
    Dejó de estar en prueba, pero con límite (decisión del 09/11/2026): sube
    de a un escalón de mancuerna por vez y nunca pasa de 22,5 kg.
    """
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    kg = []
    for s in SEMANAS:
        linea = _linea(b, s, "FUERZA B", "Press de hombro sentado")
        assert "TOPE 22,5 kg" in linea, linea
        assert "EN PRUEBA" not in linea, linea
        kg.append(_kg(linea))
    assert kg[0] == 17.5, f"arranca en la carga ya probada: {kg}"
    assert max(kg) <= 22.5, f"el press pasa el tope: {kg}"
    for antes, despues in zip(kg, kg[1:]):
        assert despues - antes <= 2.5, f"salto de carga grande: {antes} → {despues}"


# ═══════════════════════════════════════════════════════════════
# TRACCIÓN: manda el tempo
# ═══════════════════════════════════════════════════════════════

def test_dominada_estricta_el_tempo_es_condicion():
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    for s in SEMANAS:
        linea = _linea(b, s, "FUERZA B", "Dominada estricta")
        assert "2s bajando en TODAS las reps" in linea, linea
        _, reps = _series_reps(linea)
        assert reps <= 6, f"S{s}: series largas rompen el tempo -> {linea}"
    assert _series_reps(_linea(b, 1, "FUERZA B", "Dominada estricta")) == (5, 5)
    # La S3 sube reps por serie solo si el tempo se sostuvo; si no, baja volumen.
    s3 = _linea(b, 3, "FUERZA B", "Dominada estricta")
    assert "solo si" in s3 and "si no, 4×5" in s3, s3


def test_c2b_calibrado_con_el_maximo_de_14():
    """
    Máximo declarado el 09/11/2026: 14 C2B seguidas. Las series van al 35-50 %
    (5 a 7 reps), pocas y enteras. Ya no hay test: el dato existe.
    """
    maximo = 14
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    reps_por_semana = []
    for s in SEMANAS:
        linea = _linea(b, s, "FUERZA B", "Chest to bar")
        assert "TEST" not in linea, linea
        assert f"{maximo} seguidas" in linea and "NUNCA al fallo" in linea, linea
        series, reps = _series_reps(linea)
        assert series <= 3, f"S{s}: demasiadas series de C2B -> {linea}"
        assert 0.35 <= reps / maximo <= 0.50, f"S{s}: {reps} reps = {reps / maximo:.0%} del máximo"
        reps_por_semana.append(reps)
    assert reps_por_semana[:3] == sorted(set(reps_por_semana[:3])), reps_por_semana
    # La descarga baja series y vuelve a las reps de la S1.
    assert _series_reps(_linea(b, DELOAD, "FUERZA B", "Chest to bar")) == (2, reps_por_semana[0])


def test_volumen_de_traccion_por_debajo_del_bloque_2():
    """
    En la S3 del Bloque 2 eran 18 C2B + 32 estrictas = 50 y el tempo se rompía.
    Acá ninguna semana pasa de 45 entre las dos.
    """
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    for s in SEMANAS:
        total = 0
        for nombre in ("Chest to bar", "Dominada estricta"):
            series, reps = _series_reps(_linea(b, s, "FUERZA B", nombre))
            total += series * reps
        assert total <= 45, f"S{s}: {total} tracciones"


# ═══════════════════════════════════════════════════════════════
# ZONA 2 Y FÚTBOL
# ═══════════════════════════════════════════════════════════════

def test_no_hay_finisher_ni_wod_en_ningun_dia():
    """
    La única sesión intensa de la semana es el partido del viernes. Además,
    sacar el finisher es lo que mete las sesiones de fuerza en 1:15.
    """
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    for n in VARIANTES:
        for s in SEMANAS:
            semana = b.construir_semana(s, dias=n)
            for dia in semana.dias:
                headers = " ".join(_headers(semana, dia.titulo)).upper()
                assert "WOD" not in headers and "FINISHER" not in headers, \
                    f"{n}d · S{s} · {dia.titulo}: {headers}"


def test_zona_2_mixta_cita_sesiones_reales_del_catalogo():
    """
    Las sesiones van escritas en el YAML, pero salen de data/z2_catalog.yaml y
    respetan sus reglas: no repetir dos semanas seguidas, nada de deriva alta,
    y en la descarga solo recuperación o monoestructural de deriva suave.
    """
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    catalogo = Z2Selector("data/z2_catalog.yaml")
    ids = []
    for s in SEMANAS:
        linea = _linea(b, s, "ZONA 2 MIXTA", "Sesión de la semana")
        m = re.search(r"\((z2_[a-z]+_\d+)\)", linea)
        assert m, f"S{s}: la sesión no cita su id del catálogo -> {linea}"
        sesion = catalogo.por_id(m.group(1))
        assert sesion is not None, f"S{s}: '{m.group(1)}' no existe en el catálogo"
        assert f"«{sesion.nombre}»" in linea, f"S{s}: el nombre no coincide -> {linea}"
        assert sesion.deriva not in DERIVA_ALTA, f"S{s}: deriva {sesion.deriva}"
        if s == DELOAD:
            assert sesion.categoria != "mixtas", f"descarga con sesión mixta: {sesion.id}"
            assert sesion.deriva in DERIVA_SUAVE, f"descarga con deriva {sesion.deriva}"
        ids.append(sesion.id)
    for antes, despues in zip(ids, ids[1:]):
        assert antes != despues, f"se repite {antes} dos semanas seguidas"


def test_zona_2_mixta_sin_gestos_fuera_de_catalogo():
    """Los filtros del catálogo, más el de la muñeca: nada de apoyo de manos."""
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    for s in SEMANAS:
        sesion = _linea(b, s, "ZONA 2 MIXTA", "Sesión de la semana").lower()
        for fuera in ("push-up", "box jump", "dobles", "correr", "trote",
                      "farmer", "bear crawl", "estocada"):
            assert fuera not in sesion, f"S{s}: aparece '{fuera}'"


def test_plan_b_de_rodilla_sale_en_todas_las_semanas_y_variantes():
    """
    Pedido del atleta: si duele la rodilla, Zona 2 en máquina en lugar del
    fútbol del jueves (o de FUERZA A). Tiene que verse siempre, también con
    2 días, por eso vive en FUERZA A.
    """
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    for n in VARIANTES:
        for s in SEMANAS:
            semana = b.construir_semana(s, dias=n)
            dia = [d for d in semana.dias if d.titulo == "FUERZA A"][0]
            plan = [ls for h, ls in dia.bloques if h.startswith("PLAN B")]
            assert plan, f"{n}d · S{s}: FUERZA A sin PLAN B"
            texto = " ".join(plan[0])
            for clave in ("en lugar del fútbol", "pasá FUERZA A a otro día",
                          "ski o assault primero", "115-125 ppm", "techo duro 130",
                          "cortás y ese día es descanso",
                          "si sigue doliendo antes de jugar, no hay partido"):
                assert clave in texto, f"{n}d · S{s}: el PLAN B no dice '{clave}'"
    assert "PLAN B al final de FUERZA A" in b.program.nota_global


def test_plan_b_dura_lo_que_el_futbol_del_jueves_y_no_tiene_impacto():
    """El fútbol dejaba 30-40 min en Zona 2: el reemplazo no puede pedir más."""
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    minutos = []
    for s in SEMANAS:
        linea = _linea(b, s, "FUERZA A", "Zona 2 de reemplazo")
        m = re.search(r"— (\d+) min", linea)
        assert m, linea
        minutos.append(int(m.group(1)))
        assert 20 <= minutos[-1] <= 40, f"S{s}: {minutos[-1]} min"
    assert minutos[DELOAD - 1] < minutos[0], f"la descarga no baja: {minutos}"

    dia = [d for d in b.construir_semana(1, dias=2).dias if d.titulo == "FUERZA A"][0]
    plan = " ".join([ls for h, ls in dia.bloques if h.startswith("PLAN B")][0]).lower()
    for fuera in ("correr", "trote", "cinta", "salto", "soga", "escalera"):
        assert fuera not in plan, f"el PLAN B menciona '{fuera}'"
    # El remo flexiona mucho la rodilla: nunca es la primera opción.
    assert "remo solo si la rodilla no molesta" in plan


def test_los_dias_de_zona_2_declaran_su_pulso():
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    semana = b.construir_semana(1, dias=4)
    assert any("120-130 ppm" in l for l in _lineas_dia(semana, "ZONA 2 MIXTA"))
    suave = _lineas_dia(semana, "ZONA 2 SUAVE")
    assert any("115-125 ppm" in l for l in suave)
    assert any("regla de 24 h" in l for l in suave)


def test_nota_global_lleva_las_reglas_del_bloque():
    nota = BloqueBuilder(nombre_bloque=NOMBRE).program.nota_global
    for regla in (
        "peso (promedio de 3 mañanas) y cintura",       # cómo se mide la prioridad 1
        "sin front rack en S1-S2",                       # muñeca
        "Sesión ≤ 1:15, sin finisher",
        "jueves = Zona 2",                               # fútbol
        "la ÚNICA sesión intensa de la semana",
        "siempre vendado",
        "Semana sin partido: WOD de 10-15 min",
        "Regla de 24 h",                                 # rodilla
        "primero FUERZA A y B; el fútbol se suspende",   # prioridad del atleta
        "S4 = descarga real, sin WODs agregados",
        "caminata opcional de 30-40 min",
    ):
        assert regla in nota, f"falta en la nota global: {regla}"


# ═══════════════════════════════════════════════════════════════
# PROGRESIÓN Y DESCARGA
# ═══════════════════════════════════════════════════════════════

def test_deload_baja_el_volumen():
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    for dia, nombre in (("FUERZA A", "Tirón de clean"), ("FUERZA A", "Back squat"),
                        ("FUERZA B", "Dominada estricta"), ("FUERZA B", "Toes to bar"),
                        ("FUERZA B", "Dragon flag")):
        s3 = _series_reps(_linea(b, 3, dia, nombre))
        s4 = _series_reps(_linea(b, DELOAD, dia, nombre))
        assert s4[0] * s4[1] < s3[0] * s3[1], f"{nombre}: S3 {s3} → S4 {s4}"


def test_cargas_estimadas_marcadas_solo_en_s1():
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    for dia, nombre in (("FUERZA A", "Tirón de clean"),
                        ("FUERZA B", "Curl bíceps barra W"),
                        ("FUERZA B", "Curl martillo")):
        assert "orientativa" in _linea(b, 1, dia, nombre), f"{nombre} S1 sin marca"
        assert "orientativa" not in _linea(b, 2, dia, nombre), f"{nombre} S2 con marca"


def test_brazos_progresan_reps_antes_que_carga():
    """Curl W y martillo suben un escalón de carga y vuelven a construir reps."""
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    for nombre in ("Curl bíceps barra W", "Curl martillo"):
        kg = [_kg(_linea(b, s, "FUERZA B", nombre)) for s in (1, 2, 3)]
        reps = [_series_reps(_linea(b, s, "FUERZA B", nombre))[1] for s in (1, 2, 3)]
        assert kg == [12.5, 12.5, 12.5], f"{nombre}: {kg}"
        assert reps == sorted(reps) and reps[-1] > reps[0], f"{nombre}: {reps}"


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
