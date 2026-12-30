"""
Tests de las respuestas equivocadas en el CLI: una que no sirve se pregunta de nuevo,
con "v" se vuelve a la pregunta anterior y nada cierra la app ni pierde lo elegido.
Corré:  python tests/test_cli_entradas.py

Cada test maneja el CLI con respuestas fijas, como si las escribiera Luciano. Drive y
los Excel son siempre de mentira: no se sube nada ni se escribe en output/.
"""

import copy
import io
import os
import re
import shutil
import sys
import tempfile
import types
from datetime import date, timedelta
from pathlib import Path
from random import Random

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
os.chdir(BASE)

from rich.console import Console

import main as cli
from src.planes import MESOCICLO, listar_planes
from src.wod_selector import HistorialWods, WodSelector

FECHA = "04/01/2027"
PESTANA = "Enero - Semana 1"
PLANES, SELECTOR = listar_planes(), WodSelector()       # se leen una sola vez, para que no tarde


class SinRespuestas(BaseException):
    """Se terminaron las respuestas del test y la app sigue preguntando."""


class ConsolaMuda(Console):
    """Imprime en memoria. "Presioná Enter para continuar" no espera nada."""

    def __init__(self):
        super().__init__(file=io.StringIO(), width=120, highlight=False, no_color=True)

    def input(self, *_, **__):
        return ""


class ExportadorFalso:
    """Anota qué se exportó, sin escribir un Excel de verdad."""
    exportado = []

    def __init__(self, output_dir, tema, videos=None):
        self.carpeta, self.tema, self.videos = Path(output_dir), tema, videos

    def exportar_semana(self, semana, nombre):
        ruta = self.carpeta / f"{nombre}.xlsx"
        self.exportado.append((nombre, self.tema, self.videos is not None,
                               [d.wod.lineas if getattr(d, "wod", None) else None for d in semana.dias]))
        return str(ruta)


class Sesion:
    """Una corrida del CLI. `preguntas` guarda lo que preguntó, en orden."""

    def __init__(self, historial: Path | None = None, intentos: int = 300, dias_lejos: int = 10**6,
                 en_drive=(), abiertos=()):
        self.historial = historial or Path(tempfile.mkdtemp()) / "historial.yaml"
        self.intentos, self.dias_lejos = intentos, dias_lejos      # FECHA no depende de cuándo se corra
        self.en_drive = en_drive                                    # pestañas que ya existen
        self.abiertos = set(abiertos)                               # archivos abiertos en Excel
        self.preguntas, self.exportado, self.subidas, self.rescatados, self.texto = [], [], [], [], ""

    def _selector(self) -> WodSelector:
        selector = copy.copy(SELECTOR)
        selector.intentos, selector.historial = self.intentos, HistorialWods(self.historial)
        return selector

    def _drive(self):
        """Un DriveUploader que no se conecta a nada."""
        return types.SimpleNamespace(
            obtener_o_crear_carpeta=lambda *_, **__: "carpeta",
            pestana_existe=lambda maestro, pestana, carpeta: pestana in self.en_drive,
            agregar_semana_como_pestana=lambda ruta, nombre_pestana, **_: (
                self.subidas.append(nombre_pestana) or {"link": "https://ejemplo"}))

    def correr(self, funcion, *respuestas, contestar=None):
        """
        Devuelve lo que devolvió, o la excepción con la que salió. En vez de respuestas
        fijas puede recibir `contestar`, que las inventa según la pregunta.
        """
        pendientes = list(respuestas)

        def ask(msg=""):
            if not contestar and not pendientes:
                raise SinRespuestas
            self.preguntas.append(msg)
            respuesta = contestar(msg) if contestar else pendientes.pop(0)
            if isinstance(respuesta, type):
                raise respuesta
            return respuesta() if callable(respuesta) else respuesta

        falsos = {
            "ask": ask, "console": ConsolaMuda(), "DIAS_LEJOS": self.dias_lejos,
            "WodSelector": self._selector, "listar_planes": lambda **_: PLANES,
            "esta_abierto": lambda ruta: ruta.name in self.abiertos,
            "ExcelExporter": ExportadorFalso, "BloqueExporter": ExportadorFalso,
            "shutil": types.SimpleNamespace(rmtree=shutil.rmtree,
                                            copy2=lambda de, a: self.rescatados.append(Path(a).name)),
        }
        originales = {n: getattr(cli, n) for n in falsos}
        drive = sys.modules.get("src.drive_uploader")
        sys.modules["src.drive_uploader"] = types.SimpleNamespace(DriveUploader=self._drive)
        for nombre, falso in falsos.items():
            setattr(cli, nombre, falso)
        ExportadorFalso.exportado = self.exportado
        try:
            salida = funcion()
        except (cli.Volver, SinRespuestas) as e:
            salida = type(e)
        finally:
            self.texto = cli.console.file.getvalue()
            for nombre, valor in originales.items():
                setattr(cli, nombre, valor)
            del sys.modules["src.drive_uploader"]
            if drive:
                sys.modules["src.drive_uploader"] = drive
        assert not pendientes, f"respuestas sin usar: {pendientes}"
        return salida


def _posicion(clave: str) -> str:
    """La posición de un plan entre los mesociclos de su atleta."""
    planes = [p for p in PLANES if p.tipo == MESOCICLO]
    plan = next(p for p in planes if p.clave == clave)
    return str([p for p in planes if p.atleta == plan.atleta].index(plan) + 1)


def _persona(nombre: str) -> str:
    return str(sorted({p.atleta for p in PLANES if p.tipo == MESOCICLO}).index(nombre) + 1)


# Los dos recorridos completos: (cómo empieza la pregunta, respuesta que sirve, las que no)
NUMEROS = ("x", "99", "0", "-1", "1.5", "²", "S1")
LUCAS = [
    ("Elegí (1-2", "1", ("", *NUMEROS)),
    ("Elegí (1-", _persona("Lucas"), ("", *NUMEROS)),
    ("Elegí (1-", _posicion("lucas_b1"), NUMEROS),
    ("¿Qué semana? (1-4", "04", ("", *NUMEROS)),
    ("Días (3-4", "3", ("7", *NUMEROS)),
    ("¿Confirmar?", "SI", ("x", "1", "sin")),
    ("Fecha de inicio", FECHA, ("", "x", "31/02/2027", "2027-01-04", "04/01/27")),
    ("¿Le pongo los links", "No", ("x", "0")),
    ("¿Subir a Google Drive?", "n", ("", "x", "1")),
    ("¿Guardar el Excel", "sí", ("", "x", "1")),
    ("Elegí tema (1-2", "1", NUMEROS),
]
WOD = ("", "", ("x", "9", "enter"))
BRISA = [
    ("Elegí (1-2", "2", ("", *NUMEROS)),
    ("¿Qué semana del ciclo? (1-8", "4", ("", *NUMEROS)),
    ("¿Cuántos días de entrenamiento? (3-5", "5", ("", "2", *NUMEROS)),
    ("Fecha de inicio", FECHA, ("", "x", "4 de enero")),
    ("¿Armamos los WODs?", "", ("x", "1")),
    *[WOD] * 5,
    ("¿Subir a Google Drive?", "no", ("", "x")),
    ("¿Guardar el Excel", "si", ("", "x")),
    ("Elegí tema (1-2", "", NUMEROS),
]
RECORRIDOS = {"Lucas": LUCAS, "Brisa": BRISA}


def _anterior(pasos: list, i: int) -> int:
    """La pregunta a la que se vuelve desde la `i`. "¿Confirmar?" es parte de la de los días."""
    return i - 2 if pasos[i - 1][0] == "¿Confirmar?" else i - 1


def _recorrer(nombre: str, *respuestas) -> Sesion:
    sesion = Sesion()
    assert sesion.correr(cli.flujo_generar, *respuestas) is None, f"{nombre}: no llegó al final"
    return sesion


def _limpio(nombre: str, _hechos={}) -> Sesion:
    """El recorrido sin errores, para comparar."""
    if nombre not in _hechos:
        _hechos[nombre] = _recorrer(nombre, *[bien for _, bien, _ in RECORRIDOS[nombre]])
    return _hechos[nombre]


# ═══════════════════════════════════════════════════════════════
# Una respuesta que no sirve
# ═══════════════════════════════════════════════════════════════

def test_los_recorridos_hacen_las_preguntas_esperadas():
    for nombre, pasos in RECORRIDOS.items():
        preguntas = _limpio(nombre).preguntas
        assert len(preguntas) == len(pasos), preguntas
        for (empieza, _, _), pregunta in zip(pasos, preguntas):
            assert pregunta.startswith(empieza), f"{nombre}: esperaba '{empieza}', preguntó '{pregunta}'"


def test_se_pregunta_de_nuevo_y_no_se_pierde_nada():
    """Con todas las equivocaciones juntas se llega al mismo Excel que sin ninguna."""
    for nombre, pasos in RECORRIDOS.items():
        sesion = _recorrer(nombre, *[r for _, bien, mal in pasos for r in (*mal, bien)])
        assert sesion.exportado == _limpio(nombre).exportado, nombre
        esperadas = [p for (_, _, mal), p in zip(pasos, _limpio(nombre).preguntas) for _ in range(len(mal) + 1)]
        assert sesion.preguntas == esperadas, f"{nombre}: tiene que repetir la misma pregunta"


def test_avisa_que_estuvo_mal():
    for funcion, mal, aviso in (
        (lambda: cli.pedir_numero("¿Qué semana?", range(1, 9)), "9", "Opción inválida (1-8)"),
        (lambda: cli.pedir_numero("Días", [2, 4]), "3", "Opción inválida (2/4)"),
        (lambda: cli.dice_que_si("¿Subir?"), "x", "Respondé s o n"),
        (cli.pedir_fecha, "31/02/2027", "Fecha inválida"),
        (lambda: cli.confirmar_nombre_pestana(FECHA), "n", "Escribí el nombre completo"),
    ):
        sesion = Sesion()
        assert sesion.correr(funcion, mal) is SinRespuestas
        assert aviso in sesion.texto, sesion.texto


def test_si_o_no():
    for resp, esperado in (("s", True), ("SI", True), (" sí ", True), ("n", False), ("No", False), ("", True)):
        assert Sesion().correr(lambda: cli.dice_que_si("¿Confirmar?"), resp) is esperado, resp


def test_un_enter_de_mas_no_descarta_la_semana():
    """Antes, dos Enter en Drive y Excel valían "no" y se perdían los WODs elegidos."""
    hasta_drive = [bien for _, bien, _ in BRISA[:-3]]
    sesion = _recorrer("Brisa", *hasta_drive, "", "", "n", "", "s", "")
    assert sesion.exportado == _limpio("Brisa").exportado


# ═══════════════════════════════════════════════════════════════
# Volver
# ═══════════════════════════════════════════════════════════════

def test_v_vuelve_a_la_pregunta_anterior():
    """Desde cada pregunta se vuelve a la anterior y se termina con el mismo Excel."""
    for nombre, pasos in RECORRIDOS.items():
        bien = [b for _, b, _ in pasos]
        limpias = _limpio(nombre).preguntas
        for i in range(1, len(pasos)):
            j = _anterior(pasos, i)
            sesion = _recorrer(nombre, *bien[:i], "v", *bien[j:])
            assert sesion.preguntas == limpias[:i + 1] + limpias[j:], f"{nombre}, desde '{limpias[i]}'"
            assert sesion.exportado == _limpio(nombre).exportado, f"{nombre}, desde '{limpias[i]}'"


def test_se_puede_volver_hasta_el_menu():
    for nombre, pasos in RECORRIDOS.items():
        sesion, limpias = Sesion(), _limpio(nombre).preguntas
        vuelta = [len(pasos) - 1]
        while vuelta[-1] > 0:
            vuelta.append(_anterior(pasos, vuelta[-1]))
        bien = [b for _, b, _ in pasos[:-1]]
        assert sesion.correr(cli.flujo_generar, *bien, *["V"] * len(vuelta)) is cli.Volver
        assert sesion.preguntas == limpias[:-1] + [limpias[i] for i in vuelta], nombre


def test_volver_para_cambiar_la_eleccion():
    """Eligió la semana 3, vuelve desde la fecha y la cambia por la 4."""
    bien = [b for _, b, _ in LUCAS]
    sesion = _recorrer("Lucas", *bien[:3], "3", "3", "s", "v", "v", *bien[3:])
    assert sesion.exportado == _limpio("Lucas").exportado


def test_n_en_confirmar_vuelve_a_elegir_los_dias():
    bien = [b for _, b, _ in LUCAS]
    sesion = _recorrer("Lucas", *bien[:5], "n", "", *bien[6:])
    assert sesion.exportado[0][0].endswith(FECHA.replace("/", "-")), "con 4 días el nombre va sin sufijo"


def test_ver_plan_y_pesos_tambien_vuelven():
    for flujo in (cli.flujo_ver_plan, cli.flujo_ver_pesos):
        sesion = Sesion()
        assert sesion.correr(flujo, "x", "2", "99", "v", "2", "1") is None
        assert "Bloque 1" in sesion.texto or "BLOQUE 1" in sesion.texto
        assert Sesion().correr(flujo, "v") is cli.Volver


def test_un_plan_con_errores_vuelve_a_la_lista():
    original = cli.BloqueBuilder

    def roto(**_):
        raise KeyError("dias")
    cli.BloqueBuilder = roto
    try:
        sesion = Sesion()
        assert sesion.correr(cli.flujo_ver_plan, "2", "1") is SinRespuestas
        assert "No pude cargar" in sesion.texto
    finally:
        cli.BloqueBuilder = original
    assert sesion.preguntas[-1].startswith("Elegí")


# ═══════════════════════════════════════════════════════════════
# La fecha y la pestaña
# ═══════════════════════════════════════════════════════════════

def test_la_fecha_queda_siempre_igual():
    for escrita in ("4/1/2027", "04-01-2027", " 04.1.2027 "):
        assert Sesion().correr(cli.pedir_fecha, escrita) == FECHA, escrita


def test_una_fecha_lejana_se_confirma():
    """En enero es fácil escribir el año anterior."""
    hoy, limite = date.today(), cli.DIAS_LEJOS
    cerca, vieja, futura = (f"{hoy + timedelta(days=d):%d/%m/%Y}" for d in (limite, -359, limite + 1))
    sesion = Sesion(dias_lejos=limite)
    assert sesion.correr(cli.pedir_fecha, vieja, "", "n", vieja, "v", cerca) == cerca, "la cercana no se confirma"
    assert f"El {vieja} fue hace 359 días" in sesion.texto
    sesion = Sesion(dias_lejos=limite)
    assert sesion.correr(cli.pedir_fecha, futura, "s") == futura
    assert f"es dentro de {limite + 1} días" in sesion.texto


def test_un_no_no_es_el_nombre_de_la_pestana():
    for resp in ("", "s", "Si", "sí"):
        assert Sesion().correr(lambda: cli.confirmar_nombre_pestana(FECHA), resp) == PESTANA
    pedir = lambda: cli.confirmar_nombre_pestana(FECHA)
    assert Sesion().correr(pedir, "n", "no", "1", "Enero - Semana 9") == "Enero - Semana 9"


def _subir(*respuestas, en_drive=(PESTANA,), abiertos=()) -> Sesion:
    """Exporta solo a Drive, donde ya existen las pestañas `en_drive`."""
    sesion = Sesion(en_drive=en_drive, abiertos=abiertos)
    sesion.correr(
        lambda: cli.exportar_y_subir(types.SimpleNamespace(dias=[]), exporter_cls=ExportadorFalso, tema="rosa",
                                     nombre_archivo="prueba", fecha=FECHA, atleta="Brisa"),
        "s", "n", "", *respuestas)
    return sesion


def test_si_la_pestana_ya_existe():
    otra = PESTANA + " bis"
    assert _subir(en_drive=()).subidas == [PESTANA], "si no existe, no pregunta nada"
    assert _subir("x", "", "si").subidas == [PESTANA], "la reemplaza"
    assert _subir("n", "x", "si", otra).subidas == [otra], "le pone otro nombre"
    assert _subir("n", otra, "s", en_drive=(PESTANA, otra)).subidas == [otra], "el otro nombre también existía"
    assert _subir("v", "v", "s").subidas == [PESTANA], "va y vuelve entre las dos preguntas"


def test_si_no_la_sube_queda_el_excel():
    sesion = _subir("n", "")
    assert not sesion.subidas and sesion.rescatados == ["prueba.xlsx"]
    assert "No se subió" in sesion.texto and "Error" not in sesion.texto, sesion.texto


# ═══════════════════════════════════════════════════════════════
# El Excel abierto
# ═══════════════════════════════════════════════════════════════

EXCEL = "S4_Brisa_04-01-2027"


def test_si_el_excel_esta_abierto_no_se_pierde_la_semana():
    """Windows no deja pisar un archivo abierto en Excel: antes la app se cerraba ahí."""
    bien, limpio = [b for _, b, _ in BRISA], _limpio("Brisa").exportado[0]

    def cerrarlo():
        sesion.abiertos.clear()
        return ""
    sesion = Sesion(abiertos=[f"{EXCEL}.xlsx"])
    assert sesion.correr(cli.flujo_generar, *bien, "s", "x", cerrarlo) is None
    assert sesion.exportado == [limpio], "lo cerró: lo reemplaza"
    assert sesion.texto.count("No puedo reemplazar") == 2, "si sigue abierto, avisa de nuevo"

    sesion = Sesion(abiertos=[f"{EXCEL}.xlsx", f"{EXCEL}_v2.xlsx"])
    assert sesion.correr(cli.flujo_generar, *bien, "v", "", "n") is None
    assert sesion.exportado == [(f"{EXCEL}_v3", *limpio[1:])], "no lo cerró: lo guarda aparte"


def test_el_excel_rescatado_tampoco_pisa_uno_abierto():
    assert _subir("n", "", abiertos=["prueba.xlsx"]).rescatados == ["prueba_v2.xlsx"]


def test_esta_abierto():
    with tempfile.TemporaryDirectory() as carpeta:
        ruta = Path(carpeta) / "semana.xlsx"
        assert not cli.esta_abierto(ruta), "todavía no existe"
        ruta.write_bytes(b"excel")
        assert not cli.esta_abierto(ruta) and ruta.read_bytes() == b"excel", "mirar no lo cambia"

        def bloqueado(*_, **__):
            raise PermissionError(13, "Permission denied")
        original, Path.open = Path.open, bloqueado
        try:
            assert cli.esta_abierto(ruta)
        finally:
            Path.open = original


# ═══════════════════════════════════════════════════════════════
# Los WODs
# ═══════════════════════════════════════════════════════════════

HASTA_WODS = [bien for _, bien, _ in BRISA[:5]]
DESPUES = [bien for _, bien, _ in BRISA[-3:]]


def _wods(*respuestas, sesion=None) -> list:
    """Los WODs de cada día al terminar la semana."""
    sesion = sesion or Sesion()
    assert sesion.correr(cli.flujo_generar, *HASTA_WODS, *respuestas, *DESPUES) is None
    return sesion.exportado[0][3]


def test_volver_a_un_dia_para_cambiar_solo_ese():
    limpios = _wods(*[""] * 5)
    cambiado = _wods("", "", "", "v", "v", "d", "", "", "")       # del día 4 vuelve al 2 y lo deja en blanco
    assert cambiado[1] is None
    assert [cambiado[i] for i in (0, 2, 3)] == [limpios[i] for i in (0, 2, 3)], "los otros días siguen igual"


def test_lo_escrito_a_mano_sigue_ahi_al_volver():
    lineas = ["For Time", "50 Cal Assault Bike"]
    wods = _wods("", "n", *lineas, "", "v", "", "", "", "", "")
    assert wods[1] == lineas, wods


def test_v_descarta_lo_que_estaba_escribiendo():
    limpios = _wods(*[""] * 5)
    assert _wods("m", "1: Cualquier cosa", "v", "n", "For Time", "v", *[""] * 5) == limpios
    assert _wods(*[""] * 4, "r", "", "x", "99", "v", "") == limpios, "tampoco cambia al mirar los viejos"


def test_volver_antes_del_primer_dia_no_pierde_los_wods():
    lineas = ["For Time", "50 Cal Assault Bike"]
    wods = _wods("n", *lineas, "", "", "v", "v", "s", *[""] * 5)      # hasta "¿Armamos los WODs?" y de nuevo
    assert wods[0] == lineas, wods


def test_arrepentirse_de_usar_los_guardados():
    sesion = Sesion()
    limpios = _wods(*[""] * 5, sesion=sesion)
    # Dice que sí a los guardados y vuelve desde Drive: "¿Armamos los WODs?" → no
    otra = Sesion(sesion.historial)
    assert otra.correr(cli.flujo_generar, *HASTA_WODS, "s", "v", "s", "v", "n", *DESPUES) is None
    assert otra.exportado[0][3] == [None] * 5, "sin WODs, no tiene que quedar ninguno"
    # Vuelve y dice que no los usa tal cual: los repasa día por día y cambia uno solo
    otra = Sesion(sesion.historial)
    assert otra.correr(cli.flujo_generar, *HASTA_WODS, "s", "v", "s", "n", "", "", "d", "", "", *DESPUES) is None
    assert otra.exportado[0][3] == [*limpios[:2], None, *limpios[3:]]


# ═══════════════════════════════════════════════════════════════
# El menú principal
# ═══════════════════════════════════════════════════════════════

def test_menu_principal():
    sesion = Sesion()
    assert sesion.correr(cli.main, "x", "", "9", "1", "v", "3", "v", "4", "v", "5") is None
    assert sesion.texto.count("Opción inválida (1-5)") == 3
    assert sesion.texto.count("PLANIFICADOR DE ENTRENAMIENTO") == 4, "una vez al abrir y una por cada vuelta"
    assert "¡Hasta la próxima!" in sesion.texto


def test_ctrl_c_vuelve_al_menu_y_en_el_menu_sale():
    for corte in (KeyboardInterrupt, EOFError):
        sesion = Sesion()
        assert sesion.correr(cli.main, "1", "2", "4", corte, "2", corte, corte) is None
        assert sesion.texto.count("Cancelado") == 2
        assert "¡Hasta la próxima!" in sesion.texto


CUALQUIERA = ["", "x", "99", "0", "-1", "²", "1.5", "v", "V", "hola", "31/02/2027", "04/01/1900", "[bold]", "[/]", "ñ" * 300]
EN_UN_WOD = ["", "", "", "o", "f", "m", "n", "r", "d", "1: 20 Burpees", "-1", "+1: 10 T2B", "50 Cal Remo"]


def _contestar_al_azar(azar: Random, cuantas: int):
    """Casi siempre algo que sirve, para llegar lejos; el resto, cualquier cosa."""
    hechas = iter(range(cuantas))

    def contestar(pregunta: str):
        if next(hechas, None) is None:
            return SinRespuestas
        rango = re.search(r"\((\d+)-(\d+)", pregunta)
        if azar.random() < 0.3:
            return azar.choice([*CUALQUIERA, KeyboardInterrupt])
        if pregunta.startswith("Opción"):
            return azar.choice("111234")        # sin el 5, que es salir
        if rango:
            return str(azar.randint(int(rango[1]), int(rango[2])))
        if "dd/mm/aaaa" in pregunta:
            return azar.choice([FECHA, "4-1-2027", "01/12/2026"])
        if "s/n" in pregunta:
            return azar.choice("ssn")
        return azar.choice(EN_UN_WOD) if not pregunta else ""
    return contestar


def test_respuestas_al_azar_no_cierran_la_app():
    """Cientos de respuestas, muchas sin sentido, en todos los menús."""
    subidas, preguntas = 0, set()
    for n in range(12):
        sesion = Sesion(intentos=40, en_drive=(PESTANA,))
        sesion.correr(cli.main, contestar=_contestar_al_azar(Random(n), 200))
        subidas += len(sesion.subidas)
        preguntas |= {p.split("(")[0].strip() for p in sesion.preguntas}
    assert subidas > 3, f"casi no llegó al final: {subidas}"
    assert {"¿Armamos los WODs?", "¿Le pongo los links a los videos?", "¿La reemplazo?", "Otro nombre"} <= preguntas


if __name__ == "__main__":
    tests = [f for nombre, f in list(globals().items()) if nombre.startswith("test_")]

    print("🧪 Corriendo tests de las respuestas equivocadas...\n")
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
