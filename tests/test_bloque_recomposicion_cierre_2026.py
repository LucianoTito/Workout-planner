"""
Tests de la semana de cierre de 2026 (28 al 30/12) · carril data-driven.
Corré:  python tests/test_bloque_recomposicion_cierre_2026.py

Blindan lo que se decidió con el atleta el 28/12/2026:

  · Glúteo medio izq → test de nivel 4 aprobado el 22/12: vuelven saltos,
                       trote y kipping. Dolor máximo 2/10.
  · Rodilla izq      → TKE en las dos piernas; la izquierda va primero y hace
                       una serie más.
  · Días             → 3: torso completo, pierna A y pierna B.
  · Hombro derecho   → los dos press siguen con 2×20 kg y suman reps (hombro
                       3×10, banco 3×12); manguito completo en el torso; los
                       WODs sin muscle-ups, snatch, HSPU ni handstand walk.
  · Intensidad       → un WOD por día, más largo que los finishers de 6-8 min
                       del Bloque 4 (10, 14 y 15 min), sin pasar la 1:15.
  · Notas cortas     → pidió que la planilla no se llene de texto.
"""

import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.bloque_builder import BloqueBuilder
from src.bloque_exporter import BloqueExporter

NOMBRE = "recomposicion_cierre_2026"
TC, PA, PB = "TORSO COMPLETO", "PIERNA A", "PIERNA B"
VEDADOS = (r"muscle", r"snatch", r"arranque", r"hspu", r"handstand",
           r"\bdips?\b", r"fondos", r"prensa", r"elevaciones? laterales?")


# ─────────────────────────── helpers ───────────────────────────

def _builder():
    return BloqueBuilder(nombre_bloque=NOMBRE)


def _semana():
    return _builder().construir_semana(1, dias=3)


def _dia(titulo):
    for d in _semana().dias:
        if d.titulo == titulo:
            return d
    raise AssertionError(f"No está el día {titulo}")


def _lineas(dia):
    return [linea for _, ls in dia.bloques for linea in ls]


def _todas():
    return [linea for d in _semana().dias for linea in _lineas(d)]


def _linea(titulo, empieza):
    for linea in _lineas(_dia(titulo)):
        if linea.startswith(empieza):
            return linea
    raise AssertionError(f"No está «{empieza}» en {titulo}")


def _texto_de_la_semana(semana):
    partes = [semana.nota_global]
    for d in semana.dias:
        partes.append(d.subtitulo)
        for header, ls in d.bloques:
            partes.append(header)
            partes += ls
    return sum(len(p) for p in partes)


# ═══════════════════════════════════════════════════════════════
# ESTRUCTURA
# ═══════════════════════════════════════════════════════════════

def test_una_semana_de_3_dias():
    b = _builder()
    assert b.program.nombre == "Cierre de 2026"
    assert b.total_semanas == 1
    assert b.program.dias_disponibles == [3]
    assert b.program.variante_default == 3
    assert [d.titulo for d in _semana().dias] == [TC, PA, PB]


def test_cada_dia_entra_en_la_1_15():
    for d in _builder().program.dias.values():
        minutos = int(re.search(r"(\d+)", d.duracion).group(1))
        assert minutos <= 75, (d.titulo, d.duracion)


def test_exporta_el_excel():
    b = _builder()
    with tempfile.TemporaryDirectory() as tmp:
        exp = BloqueExporter(output_dir=tmp, tema=b.program.tema)
        ruta = exp.exportar_semana(_semana(), "prueba_cierre_2026")
        assert os.path.exists(ruta) and os.path.getsize(ruta) > 0


# ═══════════════════════════════════════════════════════════════
# NOTAS CORTAS (pedido del 28/12)
# ═══════════════════════════════════════════════════════════════

def test_notas_cortas():
    """Cada nota de ejercicio y cada línea fija entra de un vistazo."""
    for dia in _builder().program.dias.values():
        for sec in dia.secciones:
            for item in sec.items:
                assert len(item) <= 85, item
            for e in sec.ejercicios:
                assert len(e.nota) <= 50, (e.nombre, e.nota)


def test_la_planilla_tiene_menos_de_la_mitad_de_texto_que_la_de_navidad():
    navidad = BloqueBuilder(nombre_bloque="recomposicion_b4_rearmado")
    antes = _texto_de_la_semana(navidad.construir_semana(3, dias=3))
    ahora = _texto_de_la_semana(_semana())
    assert ahora < antes / 2, (ahora, antes)


# ═══════════════════════════════════════════════════════════════
# HOMBRO DERECHO
# ═══════════════════════════════════════════════════════════════

def test_los_press_siguen_en_20_kg_y_suman_reps():
    hombro = _linea(TC, "Press de hombro sentado")
    banco = _linea(TC, "Press plano con mancuernas")
    assert "2×20 kg · 3×10" in hombro, hombro
    assert "2×20 kg · 3×12" in banco, banco
    for linea in (hombro, banco):
        assert "22,5" not in linea, linea


def test_manguito_completo_en_el_torso():
    texto = " | ".join(_lineas(_dia(TC)))
    for pieza in ("Reverse fly inclinado", "Rotación externa con banda a 0°",
                  "Face pull con banda — 20 reps · tensión MUY baja",
                  "Serrato punch", "Prone IYT", "Band pull-apart",
                  "Colgado activo en barra", "Rotación externa en polea"):
        assert pieza in texto, pieza


def test_sin_gestos_vedados():
    for linea in _todas():
        for patron in VEDADOS:
            assert not re.search(patron, linea, re.IGNORECASE), (patron, linea)


# ═══════════════════════════════════════════════════════════════
# WODs: más largos y más duros (pedido del 28/12)
# ═══════════════════════════════════════════════════════════════

def test_un_wod_por_dia_mas_largo_que_los_finishers_del_bloque_4():
    minutos = []
    for d in _semana().dias:
        headers = [h for h, _ in d.bloques if h.startswith("WOD")]
        assert len(headers) == 1, (d.titulo, headers)
        minutos.append(int(re.search(r"(\d+) min", headers[0]).group(1)))
    assert minutos == [10, 14, 15], minutos
    assert min(minutos) > 8


def test_nivel_4_trae_saltos_trote_y_kipping():
    texto = " | ".join(_todas())
    for pieza in ("trote", "T2B", "C2B", "Saltitos", "Saltos laterales",
                  "saltos de soga"):
        assert pieza in texto, pieza
    assert "250 m de remo" in _linea(PA, "AMRAP 14'")


# ═══════════════════════════════════════════════════════════════
# RODILLA Y PIERNA IZQUIERDA
# ═══════════════════════════════════════════════════════════════

def test_tke_en_los_dos_dias_de_pierna():
    for dia in (PA, PB):
        assert _linea(dia, "TKE con banda")


def test_la_izquierda_va_primero_y_hace_una_serie_mas():
    unilaterales = [_linea(PA, "Curl femoral unilateral"),
                    _linea(PA, "Step-up lateral"),
                    _linea(PB, "RDL a una pierna"),
                    _linea(PB, "Split squat con mancuernas")]
    for linea in unilaterales:
        izq = re.search(r"IZQ (\d)×", linea)
        der = re.search(r"DER (\d)×", linea)
        assert izq and der and izq.start() < der.start(), linea
        assert int(izq.group(1)) == int(der.group(1)) + 1, linea


def test_la_planilla_de_la_semana_es_la_del_registro():
    """Lo que pide anotar cada día entra en una línea corta."""
    for d in _semana().dias:
        registrar = [ls for h, ls in d.bloques if h == "REGISTRAR"]
        assert registrar and len(registrar[0]) == 1, d.titulo


def test_cargas_de_la_semana():
    assert "62,5 kg · 4×6" in _linea(PA, "Back squat")
    assert "60 kg · 3×10" in _linea(PB, "Hip thrust")
    assert "2×17,5 kg" in _linea(PB, "Split squat con mancuernas")
    assert "4×5" in _linea(TC, "Dominada estricta")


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
