"""
Tests de la biblioteca de videos (data/videos.yaml y src/videos.py) y de los
links en el Excel de los bloques.
Corré:  python tests/test_videos.py
"""

import os
import sys
import tempfile
from pathlib import Path

import openpyxl
import yaml

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
os.chdir(BASE)

from src.bloque_builder import BloqueBuilder
from src.bloque_exporter import BloqueExporter, _con_link
from src.excel_exporter import TEMAS, _Estilos
from src.videos import BibliotecaVideos

BIBLIOTECA = BibliotecaVideos()


def _id(linea: str) -> str | None:
    video = BIBLIOTECA.de_linea(linea)
    return video.id if video else None


# ═══════════════════════════════════════════════════════════════
# Datos
# ═══════════════════════════════════════════════════════════════

def test_estan_todos_los_ejercicios_del_wod():
    """Con el mismo id y el mismo nombre que en wod_movimientos.yaml."""
    with open("data/wod_movimientos.yaml", encoding="utf-8") as f:
        movimientos = yaml.safe_load(f)["movimientos"]
    for m in movimientos:
        video = BIBLIOTECA.por_id(m["id"])
        assert video, f"{m['id']}: sin video"
        # El remo es el único distinto: en la planilla "Remo" solo ya es el de espalda.
        assert video.nombre == m["nombre"] or m["id"] == "row", f"{m['id']}: {video.nombre} / {m['nombre']}"


def test_cada_linea_del_wod_encuentra_su_video():
    """Un WOD escrito a mano se reconoce igual que uno generado."""
    with open("data/wod_movimientos.yaml", encoding="utf-8") as f:
        movimientos = yaml.safe_load(f)["movimientos"]
    with open("data/wod_reglas.yaml", encoding="utf-8") as f:
        texto = yaml.safe_load(f)["texto"]
    for m in movimientos:
        molde = texto["unidades"][m["dosis"].get("unidad", "reps")]
        linea = molde.format(n=m["dosis"]["series"][0], nombre=m["nombre"])
        for escrita in (linea, texto["estacion_emom"].format(numero=1, linea=linea)):
            assert _id(escrita) == m["id"], f"{escrita!r} → {_id(escrita)}, era {m['id']}"


def test_los_errores_dicen_que_corregir():
    malo = {"videos": {"Pierna": [
        {"id": "a", "nombre": "Sentadilla", "url": "https://youtu.be/12345678901"},
        {"id": "a", "nombre": "Prensa", "url": "https://youtu.be/12345678901"},
        {"id": "b", "nombre": "sentadillas", "url": "https://www.youtube.com/watch?v=1"},
    ]}}
    with tempfile.TemporaryDirectory() as carpeta:
        ruta = Path(carpeta) / "videos.yaml"
        ruta.write_text(yaml.safe_dump(malo), encoding="utf-8")
        try:
            BibliotecaVideos(str(ruta))
        except ValueError as e:
            mensaje = str(e)
        else:
            raise AssertionError("cargó un YAML con errores")
    for parte in ("id vacío o repetido", "mismo video que a", "la url tiene que ser", "'sentadillas' ya es de a"):
        assert parte in mensaje, f"falta {parte!r} en:\n{mensaje}"


# ═══════════════════════════════════════════════════════════════
# Reconocer una línea
# ═══════════════════════════════════════════════════════════════

def test_lineas_con_la_dosis_adelante():
    casos = {
        "12 T2B": "t2b", "1' 40 DU": "du", "2' 10 DDb Squat Clean": "ddb_squat_clean",
        "18 Cal Assault Bike": "cal_bike", "200 Mts Run": "run", "40 Brazadas en Remo": "row",
        "30 Mts Front Rack Carry - RPE 8": "front_rack_carry", '30" Hang L-sit': "hang_l_sit",
        '20"/20" Side plank': "plancha_lateral", "12/12 Wood chop": "wood_chop",
        "Buy in: 100 DU": "du", "Buy out: 20 Suicides 7,5 mts": "suicide", "Cal Assault Bike": "cal_bike",
        "5 Rope climb": "rope_climb", "9 C&J": "clean_jerk", "Back Squat 4x3 al 84% RM (85 kg)": "back_squat",
    }
    for linea, esperado in casos.items():
        assert _id(linea) == esperado, f"{linea!r} → {_id(linea)}, era {esperado}"


def test_mayusculas_acentos_guiones_y_plurales_no_importan():
    for linea in ("Búlgara con mancuernas — 3×8", "BULGARAS CON MANCUERNA", "bulgara con mancuernas"):
        assert _id(linea) == "ddb_bulgarian", linea
    assert _id("Step up lateral") == _id("Step-ups lateral") == "step_up_lateral"


def test_gana_el_nombre_mas_largo():
    assert _id("Curl femoral — 3×10") == "curl_femoral"
    assert _id("Curl femoral con pelota — 3×10") == "curl_femoral_pelota"
    assert _id("Pallof press en polea — 3×10") == "pallof_polea"
    assert _id("Pallof press en polea (de rodillas) — 3×10") == "pallof_rodillas"
    assert _id("90/90 con rotaciones — 8/lado") == "noventa_noventa"


def test_una_nota_no_es_un_ejercicio():
    for linea in (
        "Superserie: curl W → press sentado → desc 1:15",
        "Curl W: reps de cada serie · hombro al día siguiente",
        "El curl femoral va primero, con el isquio fresco",
        "Bici o remo suave — 5 min", "Barbell: 40 Kg", "Time Cap: 12 Minutes",
        "3 Rounds For Time", "AMRAP 12 Minutes", "Every 3:30 Minutes x 5 Rounds", "",
    ):
        assert _id(linea) is None, f"{linea!r} → {_id(linea)}"


def test_los_bloques_de_lucas_tienen_todos_los_videos():
    """Los únicos ejercicios sin video son los que no son uno solo."""
    for bloque in ("lucas_b1", "lucas_retest_2026_12"):
        with open(f"data/bloques/{bloque}.yaml", encoding="utf-8") as f:
            dias = yaml.safe_load(f)["dias"].values()
        nombres = {e["nombre"] for d in dias for s in d["secciones"] for e in s.get("ejercicios") or []}
        sin_video = {n for n in nombres if not _id(n)}
        assert sin_video <= {"Metcon", "Bici o remo"}, f"{bloque}: {sin_video}"


# ═══════════════════════════════════════════════════════════════
# Buscador
# ═══════════════════════════════════════════════════════════════

def test_buscar():
    def nombres(texto):
        return [v.nombre for v in BIBLIOTECA.buscar(texto)]

    assert "Remo con mancuerna a una mano" in nombres("remo manc")
    assert nombres("remo")[0].startswith("Remo"), "primero los que empiezan con lo buscado"
    assert "T2B" in nombres("toes to bar"), "busca también en los sinónimos"
    assert "Búlgara" not in nombres("") and nombres("") == []
    assert nombres("trineo") == []


# ═══════════════════════════════════════════════════════════════
# Links en el Excel de un bloque
# ═══════════════════════════════════════════════════════════════

def _exportar(videos) -> list:
    semana = BloqueBuilder(nombre_bloque="lucas_b1").construir_semana(1)
    with tempfile.TemporaryDirectory() as carpeta:
        ruta = BloqueExporter(carpeta, "arena", videos=videos).exportar_semana(semana, "prueba")
        libro = openpyxl.load_workbook(ruta)
    return [c for fila in libro.active.iter_rows() for c in fila if c.value]


def test_el_bloque_sale_con_links():
    celdas = {c.value: c for c in _exportar(BIBLIOTECA)}
    press = next(c for texto, c in celdas.items() if texto.startswith("Press de piso con mancuernas"))
    assert press.hyperlink.target == BIBLIOTECA.por_id("ddb_floor_press").url
    nota = next(c for texto, c in celdas.items() if texto.startswith("1-2 series de aproximación"))
    assert nota.hyperlink is None

    # Solo el nombre va subrayado. El resto tiene que decir que no (si lo calla, Google
    # Sheets lo subraya igual) y llevar su letra (si la calla, Excel usa otra).
    partes = _con_link("Hip thrust — 3×8 · RIR 2", _Estilos(TEMAS["arena"]))
    letra = [{n.tag: n.get("val") or n.get("rgb") for n in p.to_tree().find("rPr")} for p in partes]
    assert letra == [{"rFont": "Arial", "sz": "12", "color": "007A5A1F", "u": "single"},
                     {"rFont": "Arial", "sz": "12", "color": "001A1A1A", "u": "none"}], letra


def test_el_texto_es_el_mismo_con_y_sin_links():
    con, sin = _exportar(BIBLIOTECA), _exportar(None)
    assert [c.value for c in con] == [c.value for c in sin]
    assert not any(c.hyperlink for c in sin), "sin biblioteca no tiene que haber links"


if __name__ == "__main__":
    tests = [
        test_estan_todos_los_ejercicios_del_wod,
        test_cada_linea_del_wod_encuentra_su_video,
        test_los_errores_dicen_que_corregir,
        test_lineas_con_la_dosis_adelante,
        test_mayusculas_acentos_guiones_y_plurales_no_importan,
        test_gana_el_nombre_mas_largo,
        test_una_nota_no_es_un_ejercicio,
        test_los_bloques_de_lucas_tienen_todos_los_videos,
        test_buscar,
        test_el_bloque_sale_con_links,
        test_el_texto_es_el_mismo_con_y_sin_links,
    ]

    print("🧪 Corriendo tests de la biblioteca de videos...\n")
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
