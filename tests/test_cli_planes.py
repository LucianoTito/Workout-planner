"""
Tests del menú: elegir mesociclo o macrociclo, ver el plan completo y ver RM y pesos.
Corré:  python tests/test_cli_planes.py

Cada test maneja el CLI con respuestas fijas, como si las escribiera Luciano.
"""

import io
import os
import shutil
import sys
import tempfile
from datetime import date
from pathlib import Path

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
os.chdir(BASE)

from rich.console import Console

import main as cli
from src.bloque_builder import BloqueBuilder
from src.planes import MACROCICLO, MESOCICLO, cargas_por_semana, listar_planes, rm_estimado

ATLETAS = ["Brisa", "Lucas", "Luciano"]


def correr(funcion, *respuestas):
    """Lo que imprime el CLI. Falla si sobra una respuesta; si falta, corta ahí."""
    pendientes = list(respuestas)
    originales = cli.ask, cli.console
    salida = io.StringIO()
    cli.ask = lambda msg="": pendientes.pop(0)
    cli.console = Console(file=salida, width=120, highlight=False, no_color=True)
    try:
        funcion()
    except IndexError:
        pass        # el flujo siguió pidiendo datos que este test no necesita
    finally:
        cli.ask, cli.console = originales
    assert not pendientes, f"respuestas sin usar: {pendientes}"
    return salida.getvalue()


def _numero(nombre: str) -> str:
    """La posición de un atleta en el menú."""
    return str(ATLETAS.index(nombre) + 1)


def _posicion(clave: str, tipo: str | None = None) -> str:
    """La posición de un plan en la lista de su atleta (la opción 1 filtra por tipo)."""
    plan = next(p for p in listar_planes() if p.clave == clave)
    propios = [p for p in listar_planes()
               if p.atleta == plan.atleta and (tipo is None or p.tipo == tipo)]
    return str(propios.index(plan) + 1)


def _ciclo() -> str:
    return next(p.clave for p in listar_planes() if p.es_ciclo)


def _generar(*respuestas):
    """Corre la opción 1 y devuelve qué motor se llamó y con qué."""
    llamadas = []
    originales = cli.flujo_generar_semana, cli.flujo_generar_bloque
    cli.flujo_generar_semana = lambda atleta: llamadas.append(("ciclo", atleta.nombre))
    cli.flujo_generar_bloque = lambda plan: llamadas.append(("plan", plan.atleta, plan.clave))
    try:
        texto = correr(cli.flujo_generar, *respuestas)
    finally:
        cli.flujo_generar_semana, cli.flujo_generar_bloque = originales
    return texto, llamadas


# ─── Los planes ────────────────────────────────────────────────────

def test_estan_todos_los_planes():
    claves = {p.clave for p in listar_planes() if not p.es_ciclo}
    assert claves == {r.stem for r in Path("data/bloques").glob("*.yaml")}
    assert len([p for p in listar_planes() if p.es_ciclo]) == 1


def test_el_tipo_sale_de_las_semanas():
    for plan in listar_planes():
        esperado = MACROCICLO if plan.semanas > 4 else MESOCICLO
        assert plan.tipo == esperado, plan
    assert next(p for p in listar_planes() if p.es_ciclo).tipo == MACROCICLO


def test_del_mas_nuevo_al_mas_viejo():
    fechas = [p.inicio or date.min for p in listar_planes()]
    assert fechas == sorted(fechas, reverse=True)


def test_un_plan_con_errores_se_saltea_y_se_avisa():
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copytree("data/progresiones", Path(tmp) / "data" / "progresiones")
        bloques = Path(tmp) / "data" / "bloques"
        bloques.mkdir()
        (bloques / "roto.yaml").write_text("meta: {nombre: [", encoding="utf-8")
        (bloques / "sin_semanas.yaml").write_text("meta: {nombre: X}", encoding="utf-8")
        (bloques / "bien.yaml").write_text(
            "meta: {nombre: Bien, atleta: Lucas, total_semanas: 6}", encoding="utf-8")
        avisos = []
        planes = listar_planes(tmp, al_saltear=lambda archivo, e: avisos.append(archivo))
    assert [p.nombre for p in planes if not p.es_ciclo] == ["Bien"]
    assert [p.tipo for p in planes if not p.es_ciclo] == [MACROCICLO]
    assert avisos == ["roto.yaml", "sin_semanas.yaml"], avisos


def test_cada_atleta_con_plan_tiene_perfil():
    perfiles = [cli.cargar_atleta(a).nombre for a in cli.listar_atletas()]
    assert perfiles == ATLETAS, perfiles
    assert {p.atleta for p in listar_planes()} <= set(perfiles)


# ─── Opción 1 ──────────────────────────────────────────────────────

def test_macrociclo_va_al_ciclo_de_brisa():
    texto, llamadas = _generar("2")
    assert llamadas == [("ciclo", "Brisa")], llamadas
    assert "Mesociclo" in texto and "Macrociclo" in texto


def test_mesociclo_muestra_solo_los_planes_de_esa_persona():
    texto, llamadas = _generar("1", _numero("Lucas"), _posicion("lucas_b1", MESOCICLO))
    assert llamadas == [("plan", "Lucas", "lucas_b1")], llamadas
    assert "Recomposición" not in texto and "Descarga" not in texto


def test_enter_elige_el_plan_mas_nuevo():
    for nombre in ATLETAS:
        propios = [p for p in listar_planes() if p.atleta == nombre and p.tipo == MESOCICLO]
        _, llamadas = _generar("1", _numero(nombre), "")
        assert llamadas == [("plan", nombre, propios[0].clave)], llamadas


def test_una_opcion_invalida_no_genera_nada():
    for respuestas in (("9",), ("",), ("hola",), ("1", "0"), ("1", "1", "99")):
        texto, llamadas = _generar(*respuestas)
        assert not llamadas and "Opción inválida" in texto, respuestas


def test_el_menu_no_dice_bloque():
    texto = correr(cli.flujo_generar, "1", _numero("Lucas"), _posicion("lucas_b1", MESOCICLO))
    texto = texto.replace("Bloque 1 · ", "").replace("BLOQUE 1 · ", "")     # nombres ya puestos
    assert "bloque" not in texto.lower(), texto


# ─── Opción 2 ──────────────────────────────────────────────────────

def test_ver_el_ciclo_completo():
    texto = correr(cli.flujo_ver_plan, _numero("Brisa"), _posicion(_ciclo()))
    for esperado in ("8 semanas", "S1", "S8", "¡TEST!", "Pacing"):
        assert esperado in texto, esperado


def test_ver_un_mesociclo_completo():
    texto = correr(cli.flujo_ver_plan, _numero("Lucas"), _posicion("lucas_b1"))
    for esperado in ("30/11/2026", "Calibración", "S4", "INFERIOR A", "FULL BODY B"):
        assert esperado in texto, esperado
    assert "S5" not in texto


# ─── Opción 3 ──────────────────────────────────────────────────────

def test_rm_testeados_de_brisa():
    brisa = cli.cargar_atleta("novia")
    texto = correr(cli.flujo_ver_pesos, _numero("Brisa"), _posicion(_ciclo()))
    for esperado in (cli.kilos(brisa.rm["front_squat"]), brisa.ultimo_testeo, "%RM", "Front Sq"):
        assert esperado in texto, esperado
    assert "estimado" not in texto


def test_rm_de_luciano_y_lucas_salen_como_estimados():
    for nombre in ("Luciano", "Lucas"):
        texto = correr(cli.flujo_ver_pesos, _numero(nombre), "")
        assert "1RM estimado" in texto and "orientativo" in texto, nombre
        assert "PESOS POR SEMANA" in texto and " 0 kg" not in texto, nombre


def test_sin_reps_no_se_estima():
    assert rm_estimado(105, None) is None
    assert rm_estimado(80, 1) == 80
    assert rm_estimado(67.5, 6) == 81       # igual que la planilla "Marcas y RM"
    atleta = cli.Atleta(nombre="X", rm={}, crucero_rpm=0,
                        marcas=[{"ejercicio": "Back squat", "kg": 105, "reps": None, "fecha": "hoy"}])
    fila = next(l for l in correr(lambda: cli.mostrar_rm(atleta)).splitlines() if "Back squat" in l)
    assert fila.split() == ["Back", "squat", "105", "kg", "—", "hoy"], fila


def test_sin_marcas_lo_dice():
    texto = correr(lambda: cli.mostrar_rm(cli.Atleta(nombre="X", rm={"clean": 0}, crucero_rpm=0)))
    assert "no tiene marcas" in texto and "0 kg" not in texto


def test_las_cargas_salen_del_plan():
    cargas = dict(cargas_por_semana(BloqueBuilder(nombre_bloque="lucas_b1")))
    assert cargas["Sentadilla con barra (back squat)"] == ["—", "95 kg", "90 kg", "100 kg"]
    assert cargas["Hip thrust en máquina"][-1] == "20 kg/lado"
    assert cargas["Press de piso con mancuernas"][-1] == "20 kg c/u"


def test_un_ejercicio_con_dos_cargas_dice_de_que_dia_es():
    cargas = dict(cargas_por_semana(BloqueBuilder(nombre_bloque="lucas_retest_2026_12")))
    assert cargas["Peso muerto rumano · RE-TEST B"] == ["80 kg"]
    assert cargas["Peso muerto rumano · FULL BODY B"] == ["75 kg"]


def test_los_kilos_de_un_wod_no_son_cargas():
    ejercicios = " ".join(e for e, _ in cargas_por_semana(
        BloqueBuilder(nombre_bloque="recomposicion_cierre_2026")))
    assert "AMRAP" not in ejercicios and "Por tiempo" not in ejercicios, ejercicios


def test_todos_los_planes_se_pueden_ver():
    for plan in listar_planes():
        if not plan.es_ciclo:
            assert "S1" in correr(lambda: cli.tabla_plan(plan)), plan.clave
            assert "Ejercicio" in correr(lambda: cli.pesos_plan(plan)), plan.clave


if __name__ == "__main__":
    tests = [f for nombre, f in list(globals().items()) if nombre.startswith("test_")]

    print("🧪 Corriendo tests del menú de planes...\n")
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
