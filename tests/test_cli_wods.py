"""
Tests del armado de WODs y del buscador de videos en el CLI (menú 1 y 5).
Corré:  python tests/test_cli_wods.py

Cada test maneja el CLI con respuestas fijas, como si las escribiera Luciano.
"""

import io
import os
import sys
import tempfile
from pathlib import Path

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
os.chdir(BASE)

from rich.console import Console

import main as cli
from src.week_builder import WeekBuilder
from src.wod_selector import HistorialWods, WodSelector

FECHA = "04/01/2027"
SEMANA = 4


class Sesion:
    """El CLI con las respuestas ya escritas y el historial en una carpeta temporal."""

    def __init__(self, historial: Path | None = None):
        self.historial = historial or Path(tempfile.mkdtemp()) / "historial.yaml"

    def _selector(self) -> WodSelector:
        selector = WodSelector(intentos=2500)
        selector.historial = HistorialWods(self.historial)
        return selector

    def correr(self, funcion, *args, respuestas=()):
        """Devuelve (texto impreso, valor devuelto). Sin respuestas de más ni de menos."""
        pendientes = list(respuestas)
        originales = cli.ask, cli.console, cli.WodSelector
        salida = io.StringIO()
        cli.ask = lambda msg="": pendientes.pop(0)
        cli.console = Console(file=salida, width=120, highlight=False, no_color=True)
        cli.WodSelector = self._selector
        try:
            valor = funcion(*args)
        finally:
            cli.ask, cli.console, cli.WodSelector = originales
        assert not pendientes, f"respuestas sin usar: {pendientes}"
        return salida.getvalue(), valor


def _semana(nombre: str = "novia"):
    atleta = cli.cargar_atleta(nombre)
    return WeekBuilder().construir_semana(atleta, SEMANA, 5, FECHA)


def _elegir(*respuestas, dia: int = 2):
    """Elige el WOD de un día. Devuelve (texto, DiaEntrenamiento, SemanaDeWods)."""
    sesion, semana = Sesion(), _semana()
    _, wods = sesion.correr(cli.preparar_wods, semana, FECHA, respuestas=[""])
    texto, _ = sesion.correr(cli.elegir_wod, semana.dias[dia - 1], wods, respuestas=respuestas)
    return texto, semana.dias[dia - 1], wods


# ═══════════════════════════════════════════════════════════════
# Elegir el WOD de un día
# ═══════════════════════════════════════════════════════════════

def test_enter_acepta_el_propuesto():
    texto, dia, wods = _elegir("")
    assert dia.wod is wods.elegidos[2] and dia.wod.origen == "generado"
    for linea in dia.wod.lineas:
        assert linea in texto, linea
    assert "EMOM" in dia.wod.lineas[0], "el día 2 va un EMOM"


def test_otro_y_otro_formato():
    _, primero, _ = _elegir("")
    _, otro, _ = _elegir("o", "")
    _, formato, _ = _elegir("f", "")
    assert otro.wod.lineas != primero.wod.lineas and otro.wod.formato == primero.wod.formato
    assert formato.wod.formato != primero.wod.formato


def test_modificar():
    _, original, _ = _elegir("")
    antes = original.wod.lineas
    _, dia, _ = _elegir("m", "2: 1' 12 T2B", "+2: 2' 10 Burpees", "-1", "", "")
    assert dia.wod.lineas == ["1' 12 T2B", "2' 10 Burpees", *antes[2:]], dia.wod.lineas
    assert dia.wod.origen == "modificado" and dia.wod.ejercicios[:2] == ["t2b", "burpee"]


def test_un_cambio_mal_escrito_no_rompe_nada():
    _, original, _ = _elegir("")
    texto, dia, _ = _elegir("m", "99: Burpees", "2 Burpees", "-2: Burpees", "2:", "hola", "", "")
    assert texto.count("No entendí el cambio") == 5, texto
    assert dia.wod.lineas == original.wod.lineas and dia.wod.origen == "generado"


def test_escribir_uno_nuevo():
    lineas = ["For Time", "50 Cal Assault Bike", "30 Devil Press", "Time Cap: 12 Minutes"]
    _, dia, _ = _elegir("n", *lineas, "", "")
    assert dia.wod.lineas == lineas and dia.wod.origen == "escrito"


def test_avisa_si_hoy_no_convenia_pero_lo_deja():
    texto, dia, _ = _elegir("n", "For Time", "21 Pull ups", "", "")
    assert "Pull ups: el C2B y las estrictas se entrenan frescas" in " ".join(texto.split()), texto
    assert dia.wod.lineas == ["For Time", "21 Pull ups"]


def test_dejar_en_blanco():
    _, dia, wods = _elegir("d")
    assert dia.wod is None and 2 not in wods.elegidos


def test_repetir_uno_viejo():
    texto, dia, _ = _elegir("r", "v", "r", "1", "", dia=5)
    assert dia.wod.origen == "repetido" and dia.wod.lineas[-1].startswith("Marca del "), dia.wod.lineas
    assert "Última vez" in texto


# ═══════════════════════════════════════════════════════════════
# La semana entera y el historial
# ═══════════════════════════════════════════════════════════════

def test_solo_para_brisa():
    _, wods = Sesion().correr(cli.preparar_wods, _semana("yo"), FECHA)
    assert wods is None, "para otro atleta ni siquiera pregunta"


def test_se_puede_decir_que_no():
    _, wods = Sesion().correr(cli.preparar_wods, _semana(), FECHA, respuestas=["n"])
    assert wods is None


def test_ofrece_los_wods_guardados():
    sesion, semana = Sesion(), _semana()
    _, wods = sesion.correr(cli.preparar_wods, semana, FECHA, respuestas=[""])
    for dia in semana.dias:
        sesion.correr(cli.elegir_wod, dia, wods, respuestas=[""])
    wods.guardar()

    otra = _semana()
    texto, wods = Sesion(sesion.historial).correr(cli.preparar_wods, otra, FECHA, respuestas=["", ""])
    assert [d.wod.lineas for d in otra.dias] == [d.wod.lineas for d in semana.dias]
    assert set(wods.elegidos) == {1, 2, 3, 4, 5}


def _exportar(subir: str, guardar: str) -> int:
    """Cuántas veces se anotó el historial al terminar de exportar."""
    anotado = []
    carpeta = os.getcwd()
    with tempfile.TemporaryDirectory() as temporal:
        os.chdir(temporal)
        try:
            respuestas = [subir, guardar] + (["1"] if "s" in (subir, guardar) else [])
            Sesion().correr(
                lambda: cli.exportar_y_subir(
                    SEMANA_ARMADA, exporter_cls=cli.ExcelExporter, nombre_archivo="prueba",
                    fecha=FECHA, atleta="Brisa", al_exportar=lambda: anotado.append(1)),
                respuestas=respuestas)
        finally:
            os.chdir(carpeta)
    return len(anotado)


SEMANA_ARMADA = _semana()


def test_el_historial_se_anota_solo_si_se_exporta():
    assert _exportar("n", "s") == 1
    assert _exportar("n", "n") == 0


# ═══════════════════════════════════════════════════════════════
# Buscador de videos
# ═══════════════════════════════════════════════════════════════

def test_buscar_video():
    texto, _ = Sesion().correr(cli.flujo_buscar_video, respuestas=["hip thrust", "trineo", ""])
    assert "Hip Thrust" in texto and "https://youtu.be/" in texto
    assert "No está en la biblioteca" in texto


if __name__ == "__main__":
    tests = [
        test_enter_acepta_el_propuesto,
        test_otro_y_otro_formato,
        test_modificar,
        test_un_cambio_mal_escrito_no_rompe_nada,
        test_escribir_uno_nuevo,
        test_avisa_si_hoy_no_convenia_pero_lo_deja,
        test_dejar_en_blanco,
        test_repetir_uno_viejo,
        test_solo_para_brisa,
        test_se_puede_decir_que_no,
        test_ofrece_los_wods_guardados,
        test_el_historial_se_anota_solo_si_se_exporta,
        test_buscar_video,
    ]

    print("🧪 Corriendo tests del CLI de WODs...\n")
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
