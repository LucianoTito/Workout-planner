"""
Tests del módulo de estadísticas (src/estadisticas.py).
Corré:  python tests/test_estadisticas.py

Lo que se cuida acá es que el reporte no MIENTA:
    · un RM de trabajo no se dibuja como si fuera una marca medida
    · un ejercicio que cambió de variante no se une con el anterior
    · una métrica sin ninguna medición no inventa una serie
    · una clave que no está en el catálogo igual aparece en la tabla
"""

import sys
import os
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import openpyxl

from src.estadisticas import (
    CATALOGO,
    EstadisticasExporter,
    cargar_historial,
    etiqueta_corta,
    historiales_disponibles,
    _claves_presentes,
    _tiene_alguna_medicion,
    _valor,
)

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Copia congelada del historial al cierre del ciclo 2026-08 (05/10/2026).
# Los tests de abajo dependen de ese estado puntual (back squat como RM de
# trabajo, pull-ups sin medir, cuatro períodos): con el historial vivo
# dejarían de valer cada vez que se carga un período nuevo.
HIST = os.path.join(RAIZ, "tests", "fixtures", "historial_novia_2026_10.yaml")


def _historial():
    return cargar_historial(HIST)


def _exportar(hist=None):
    hist = hist or _historial()
    carpeta = tempfile.mkdtemp()
    ruta = EstadisticasExporter(output_dir=carpeta).exportar(hist, "t")
    return openpyxl.load_workbook(ruta).active


# ─────────────────────────── carga y helpers ───────────────────────────

def test_hay_historial_de_brisa():
    assert "novia" in historiales_disponibles(os.path.join(RAIZ, "data", "historial"))


def test_etiqueta_corta_traduce_el_mes():
    assert etiqueta_corta({"clave": "2026-05"}) == "May 2026"
    assert etiqueta_corta({"clave": "2026-10"}) == "Oct 2026"


def test_etiqueta_corta_aguanta_una_clave_rara():
    assert etiqueta_corta({"clave": "raro", "etiqueta": "X"}) == "raro"
    assert etiqueta_corta({"etiqueta": "Solo etiqueta"}) == "Solo etiqueta"


def test_valor_busca_en_rm_y_en_gimnasticos():
    p = {"rm": {"front_squat": 90}, "gimnasticos": {"t2b_max_ub": 16},
         "crucero_rpm": 44}
    assert _valor(p, "front_squat") == 90
    assert _valor(p, "t2b_max_ub") == 16
    assert _valor(p, "crucero_rpm") == 44
    assert _valor(p, "no_existe") is None


def test_una_clave_fuera_del_catalogo_igual_aparece():
    periodos = [{"rm": {"ejercicio_inventado": 50}}]
    claves = [c for c, _, _ in _claves_presentes(periodos)]
    assert "ejercicio_inventado" in claves


def test_el_catalogo_no_tiene_claves_repetidas():
    claves = [c for c, _, _ in CATALOGO]
    assert len(claves) == len(set(claves))


# ─────────────────────── lo que el reporte no debe mentir ───────────────

def test_el_rm_de_trabajo_no_entra_en_ningun_grafico():
    """95 kg de back squat no se midió: no puede aparecer como dato."""
    hist = _historial()
    assert "back_squat" in hist["rm_trabajo"], "el fixture perdió el rm_trabajo"
    ws = _exportar(hist)
    for ch in ws._charts:
        for s in ch.series:
            ref = s.val.numRef.f if s.val and s.val.numRef else ""
            fila = ref.split("$")[-1] if "$" in ref else ""
            if fila.isdigit():
                etiqueta = str(ws.cell(int(fila), 1).value or "")
                assert "RM de trabajo" not in etiqueta, (
                    f"el RM de trabajo se coló en el gráfico: {etiqueta}")


def test_el_rm_de_trabajo_si_aparece_en_la_tabla_marcado():
    ws = _exportar()
    textos = [str(ws.cell(r, 1).value or "") for r in range(1, ws.max_row + 1)]
    assert any("RM de trabajo" in t and "sin medir" in t for t in textos)


def test_back_squat_viejo_y_nuevo_son_series_distintas():
    """Unirlos mostraría un retroceso que nunca existió: son otro patrón."""
    ws = _exportar()
    etiquetas = [str(ws.cell(r, 1).value or "") for r in range(1, ws.max_row + 1)]
    assert any(t.startswith("Back Squat (Cuádriceps)") for t in etiquetas)
    assert any(t.startswith("Back Squat  ·") or t == "Back Squat" for t in etiquetas)


def test_una_metrica_sin_mediciones_no_genera_serie():
    """pullups_max_ub existe pero está todo en null: tabla sí, gráfico no."""
    hist = _historial()
    assert not _tiene_alguna_medicion(hist["periodos"], "pullups_max_ub")
    ws = _exportar(hist)
    etiquetas = [str(ws.cell(r, 1).value or "") for r in range(1, ws.max_row + 1)]
    assert any("Pull-ups" in t for t in etiquetas), "falta en la tabla"
    for ch in ws._charts:
        for s in ch.series:
            titulo = s.tx.strRef.f if s.tx and s.tx.strRef else ""
            fila = titulo.split("$")[-1] if "$" in titulo else ""
            if fila.isdigit():
                assert "Pull-ups" not in str(ws.cell(int(fila), 1).value or "")


def test_los_graficos_unen_por_encima_de_un_hueco():
    """Hip Thrust 150 → (sin test) → 160 tiene que quedar unido."""
    ws = _exportar()
    assert ws._charts, "no se generó ningún gráfico"
    for ch in ws._charts:
        assert ch.display_blanks == "span", (
            f"display_blanks={ch.display_blanks!r}: con 'gap' el Hip Thrust "
            f"queda como un punto suelto")


def test_los_nulls_quedan_vacios_no_arrastrados():
    """Rumanian DL no se testeó en setiembre: la celda va vacía, no 90."""
    ws = _exportar()
    for r in range(1, ws.max_row + 1):
        if str(ws.cell(r, 1).value or "").startswith("Rumanian DL"):
            assert ws.cell(r, 4).value is None, "arrastró el valor anterior"
            assert ws.cell(r, 2).value == 80
            assert ws.cell(r, 3).value == 90
            return
    raise AssertionError("no encontré la fila de Rumanian DL")


# ───────────────────────────── estructura ──────────────────────────────

def test_genera_los_tres_grupos_de_grafico():
    ws = _exportar()
    assert len(ws._charts) == 3, f"esperaba 3 gráficos, hay {len(ws._charts)}"


def test_el_eje_x_usa_la_etiqueta_corta():
    """La etiqueta larga no entra en el eje sin cortarse."""
    ws = _exportar()
    assert ws.cell(4, 2).value == "May 2026"
    assert ws.cell(5, 2).value == "Mayo 2026 (S3)"


def test_un_historial_sin_periodos_falla_claro():
    try:
        EstadisticasExporter(output_dir=tempfile.mkdtemp()).exportar({"periodos": []})
    except ValueError as e:
        assert "períodos" in str(e)
    else:
        raise AssertionError("tendría que haber fallado")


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
