"""
Tests del generador de WODs (src/wod_selector.py y src/wod_formatos.py).
Corré:  python tests/test_wod_selector.py

Arma el ciclo vigente entero y revisa cada WOD contra los YAML, sin usar las
cuentas del propio selector. Con pocos intentos tarda menos y elige peor, pero
las reglas se tienen que cumplir igual.
"""

import os
import re
import sys
import tempfile
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from random import Random

import openpyxl
import yaml

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
os.chdir(BASE)

from src.excel_exporter import CHARS_POR_LINEA, ExcelExporter
from src.models import Atleta, Wod
from src.week_builder import WeekBuilder
from src.wod_formatos import Pedido
from src.wod_selector import HistorialWods, WodSelector, lunes_de

INTENTOS = 4000
OPCIONES = 8                  # cuántos WODs se miran de cada día, además del aceptado
INICIO = date(2027, 1, 4)


def _yaml(ruta: str) -> dict:
    with open(ruta, encoding="utf-8") as f:
        return yaml.safe_load(f)


REGLAS = _yaml("data/wod_reglas.yaml")
MOVIMIENTOS = {m["id"]: m for m in _yaml("data/wod_movimientos.yaml")["movimientos"]}
_PERFIL = _yaml("config/atletas/novia.yaml")
BRISA = Atleta(_PERFIL["nombre"], _PERFIL["rm"], _PERFIL["crucero_rpm"])
BUILDER = WeekBuilder()


def _selector() -> WodSelector:
    """Un selector que no lee ni escribe el historial de verdad."""
    selector = WodSelector(intentos=INTENTOS)
    selector.historial = HistorialWods(Path(tempfile.mkdtemp()) / "historial.yaml")
    return selector


def _semana(selector, numero: int, dias: int = 5, lunes: date | None = None):
    semana = BUILDER.construir_semana(BRISA, numero, dias)
    return semana, selector.semana(semana, lunes or INICIO + timedelta(weeks=numero - 1))


def _armar_ciclo() -> list:
    """[(número de semana, SemanaDeWods con todos los días aceptados)], de 3, 4 y 5 días."""
    armadas = []
    for dias in (5, 4, 3):
        selector = _selector()
        for numero in range(1, 9):
            semana, wods = _semana(selector, numero, dias)
            for dia in semana.dias:
                wod = wods.sugerir(dia.numero)
                assert wod, f"S{numero} con {dias} días, día {dia.numero}: sin WOD"
                OTROS.extend((numero, wods, dia.numero, wods.sugerir(dia.numero)) for _ in range(OPCIONES))
                wods.aceptar(dia.numero, wod)
            wods.guardar()
            armadas.append((numero, wods))
    return armadas


OTROS: list = []              # (número de semana, SemanaDeWods, día, otra opción que se mostró)
SEMANAS = _armar_ciclo()


def _cada_wod():
    """(nombre para el mensaje, semana, día, wod) de lo aceptado y de las otras opciones."""
    aceptados = [(numero, wods, dia, wod) for numero, wods in SEMANAS for dia, wod in wods.elegidos.items()]
    for numero, wods, dia, wod in aceptados + OTROS:
        yield f"S{numero} de {len(wods.dias)} días, día {dia} ({wod.formato})", wods, dia, wod


def _total(wod: Wod) -> Counter:
    """Reps por ejercicio y por patrón; la carrera, en metros."""
    total = Counter(wod.volumen)
    for ident, reps in wod.volumen.items():
        for patron in MOVIMIENTOS[ident]["tipo"]["patrones"]:
            metros = MOVIMIENTOS[ident]["dosis"].get("metros", 1) if patron == "carrera" else 1
            total[patron] += reps * metros
    return total


def _patrones(ident: str) -> set:
    return set(MOVIMIENTOS[ident]["tipo"]["patrones"])


# ═══════════════════════════════════════════════════════════════
# Qué tiene cada día
# ═══════════════════════════════════════════════════════════════

def test_perfil_de_cada_dia():
    esperado = {
        1: {"sentadilla", "t2b"},
        2: {"traccion", "empuje"},
        3: {"bisagra", "sentadilla"},
        4: {"pacing"},
        5: {"cj", "hsw", "pliometria"},
    }
    _, wods = _semana(_selector(), 4)
    for dia, tiene in esperado.items():
        assert wods.dias[dia].tiene == tiene, f"día {dia}: {set(wods.dias[dia].tiene)}"
        assert wods.dias[dia].fase == "normal"


def test_perfil_con_tres_dias():
    """El día 1 se lleva HSW, C&J y los saltos, y el de pacing el C2B."""
    _, wods = _semana(_selector(), 4, 3)
    assert wods.dias[1].tiene == {"sentadilla", "t2b", "hsw", "cj", "pliometria"}, wods.dias[1].tiene
    assert wods.dias[3].tiene == {"pacing", "traccion"}, wods.dias[3].tiene


def test_perfil_en_semana_de_tests_y_liviana():
    _, tests = _semana(_selector(), 7)
    assert {p.fase for p in tests.dias.values()} == {"test"}
    assert all("test" in p.tiene for p in tests.dias.values())
    _, liviana = _semana(_selector(), 8)
    assert liviana.dias[3].fase == "test", "el día del back squat es de test"
    assert {p.fase for n, p in liviana.dias.items() if n != 3} == {"descarga"}


# ═══════════════════════════════════════════════════════════════
# Reglas de los días
# ═══════════════════════════════════════════════════════════════

def test_respeta_hoy_manana_y_ayer():
    """Nada de lo que cada regla deja afuera, y dentro de los máximos y mínimos."""
    for donde, wods, dia, wod in _cada_wod():
        total = _total(wod)
        for cuando, n in (("hoy", dia), ("manana", dia + 1), ("ayer", dia - 1)):
            perfil = wods.dias.get(n)
            for regla in REGLAS[cuando] if perfil else ():
                if not set(regla["si"]) <= perfil.tiene:
                    continue
                for que in regla.get("fuera", ()):
                    assert not total[que], f"{donde}: {que} no va ({regla['porque']})"
                for que, reps in regla.get("maximo", {}).items():
                    assert total[que] <= reps, f"{donde}: {total[que]} de {que}, máximo {reps}"
                for que, reps in regla.get("minimo", {}).items():
                    assert total[que] >= reps, f"{donde}: {total[que]} de {que}, mínimo {reps}"


def test_limites_generales():
    impacto = REGLAS["impacto"]
    for donde, _, _, wod in _cada_wod():
        total = _total(wod)
        for que, reps in REGLAS["volumen"]["maximo"].items():
            assert total[que] <= reps, f"{donde}: {total[que]} de {que}, máximo {reps}"
        assert total["carrera"] <= impacto["carrera_total_max_m"], donde
        assert total["salto_cajon"] <= impacto["saltos_cajon_max"], donde
        saltos = impacto["saltos_soga_max_con_carrera" if total["carrera"] else "saltos_soga_max"]
        assert total["salto"] <= saltos, f"{donde}: {total['salto']} saltos"
        for par in impacto["no_juntar"] + REGLAS["armado"]["no_juntar"]:
            assert not all(total[p] for p in par), f"{donde}: junta {par}"


def test_barra_pesada_con_menos_reps():
    for donde, _, _, wod in _cada_wod():
        kg = next((float(l.split()[1].replace(",", ".")) for l in wod.lineas if l.startswith("Barbell:")), 0)
        for ident, reps in wod.volumen.items():
            m = MOVIMIENTOS[ident]
            if not kg or "barra" not in m["tipo"]["elementos"] or not m["dosis"].get("kg"):
                continue
            assert kg in m["dosis"]["kg"], f"{donde}: {ident} con {kg} kg"
            patrones = _patrones(ident)
            rm = ("clean_and_jerk" if patrones & {"olimpico", "empuje_v"}
                  else "front_squat" if "sentadilla" in patrones else "sumo_deadlift")
            for tope in REGLAS["volumen"]["con_barra"]:
                if kg / BRISA.rm[rm] * 100 >= tope["desde_pct"]:
                    assert reps <= tope["maximo"], f"{donde}: {reps} {ident} con {kg} kg"


def test_como_se_combinan_los_ejercicios():
    armado = REGLAS["armado"]
    for donde, wods, dia, wod in _cada_wod():
        tipos = [MOVIMIENTOS[i]["tipo"] for i in wod.ejercicios]
        assert all(MOVIMIENTOS[i].get("activo", True) for i in wod.ejercicios), donde
        assert sum(t["nivel"] == 3 for t in tipos) <= armado["nivel_3"], f"{donde}: {wod.ejercicios}"
        assert sum("piso" in t["patrones"] for t in tipos) <= armado["de_piso"], f"{donde}: {wod.ejercicios}"
        patrones = [frozenset(t["patrones"]) for t in tipos]
        assert len(set(patrones)) == len(patrones), f"{donde}: dos con los mismos patrones"
        if len(tipos) == 2:
            for grupo, incluye in REGLAS["grupos"].items():
                assert sum(bool(p & set(incluye)) for p in patrones) < 2, f"{donde}: dos de {grupo}"
        ayer = {frozenset(_patrones(i)) for i in getattr(wods.elegidos.get(dia - 1), "ejercicios", ())}
        for p in patrones:
            assert p not in ayer or p & set(armado["puede_repetir_de_ayer"]), f"{donde}: repite {set(p)} de ayer"


def test_estan_todos_los_pesos_y_uno_solo_por_implemento():
    """Una barra con un peso, un par de mancuernas... y un solo cajón."""
    etiquetas = {"barra": "Barbell", "mancuernas": "Db", "kettlebells": "Kb", "wall_ball": "Ball", "discos": "Disco"}
    for donde, _, _, wod in _cada_wod():
        cargas = [l.split(":")[0].replace("'s", "") for l in wod.lineas
                  if re.match(r"(Barbell|Db|Db's|Kb|Kb's|Ball|Disco|Box): ", l)]
        assert len(set(cargas)) == len(cargas), f"{donde}: {wod.lineas}"
        assert len(set(cargas) - {"Box"}) <= REGLAS["armado"]["implementos"], f"{donde}: {cargas}"
        for m in (MOVIMIENTOS[i] for i in wod.ejercicios):
            elementos = set(m["tipo"]["elementos"]) & set(etiquetas)
            if m["dosis"].get("kg"):
                falta = {etiquetas[e] for e in elementos - ({"discos"} if "barra" in elementos else set())}
                assert falta <= set(cargas), f"{donde}: falta el peso de {m['nombre']} en {wod.lineas}"
            assert "cajon" not in m["dosis"] or "Box" in cargas, f"{donde}: falta el cajón"


def test_el_armador_no_mezcla_pesos():
    """En los 17 formatos, con todos los ejercicios a mano: un peso por implemento."""
    selector = _selector()
    rng = Random(1)
    for formato in REGLAS["formatos"]:
        borradores = [selector.armador.armar(Pedido(formato, selector.activos), rng) for _ in range(3000)]
        assert any(borradores), f"{formato}: no arma ninguno"
        for b in filter(None, borradores):
            pesos = {}
            for item in (i for ronda in b.rondas for i in ronda if i.kg):
                clave = item.ejercicio.implementos
                peso = (item.kg, item.ejercicio.par)
                assert pesos.setdefault(clave, peso) == peso, f"{formato}: {set(clave)} con {pesos[clave]} y {peso}"


def test_todo_lo_que_cumple_respeta_su_formato():
    """No solo los WODs que se muestran: todos los que pasan los filtros, de S1 a S6."""
    unbroken = REGLAS["tiempo"]["unbroken"]
    selector = _selector()
    for numero in range(1, 7):
        _, wods = _semana(selector, numero)
        for dia, perfil in wods.dias.items():
            nombre = wods.formatos(dia)[0]
            formato = REGLAS["formatos"][nombre]
            borradores = wods._buscar(dia, nombre)
            assert borradores, f"S{numero} día {dia}: ninguno cumple"
            desde, hasta = formato.get("estacion_seg", REGLAS["armado"]["estacion_seg"])
            for b in borradores:
                donde = f"S{numero} día {dia} ({nombre}): {[(i.ejercicio.id, i.cantidad, i.kg) for i in b.items]}"
                usa = set().union(*(e.implementos for e in b.ejercicios))
                assert len(usa) <= REGLAS["armado"]["implementos"], donde
                assert not formato.get("lleva_cardio") or any(e.modalidad == "M" for e in b.ejercicios), donde
                assert all(formato["vueltas"][0] <= v <= formato["vueltas"][1] for v in b.vueltas), donde
                for i in b.por_ronda:
                    maximo = formato.get("parte_del_unbroken", 99) * unbroken.get(i.ejercicio.id, 999)
                    assert i.cantidad <= maximo, donde
                    assert desde <= i.segundos <= hasta or "carrera" in i.ejercicio.patrones, donde
                for i in b.items:
                    if "sentadilla" in perfil.tiene & i.ejercicio.patrones:
                        kg = i.kg * (2 if i.ejercicio.par else 1)
                        assert kg <= 0.40 * BRISA.rm["front_squat"], donde


def test_los_nuevos_debutan_en_un_dia_controlado():
    for dias in (5, 4, 3):
        conocidos = set()
        for _, wods in (s for s in SEMANAS if len(s[1].dias) == dias):
            for dia, wod in wods.elegidos.items():
                debutan = {i for i in wod.ejercicios if MOVIMIENTOS[i]["origen"] == "nuevo"} - conocidos
                assert len(debutan) <= REGLAS["nuevos"]["por_wod"], f"{debutan} en el mismo WOD"
                assert not debutan or dia in REGLAS["nuevos"]["dias"], f"{debutan} debuta el día {dia}"
                conocidos |= debutan


# ═══════════════════════════════════════════════════════════════
# Variedad
# ═══════════════════════════════════════════════════════════════

def test_formatos_de_la_semana():
    for numero, wods in SEMANAS:
        formatos = [w.formato for w in wods.elegidos.values()]
        if numero < 7:
            assert len(set(formatos)) == len(formatos), f"S{numero}: repite formato {formatos}"
        for dia, wod in wods.elegidos.items():
            tope = REGLAS["semana"].get(wods.dias[dia].fase, {}).get("minutos")
            assert not tope or not any("For Time" in l for l in wod.lineas), f"S{numero} día {dia}: {wod.lineas}"


def test_duracion():
    """Dentro de los minutos del formato, y más cortos en la semana de tests y la liviana."""
    for donde, wods, dia, wod in _cada_wod():
        minutos = int(re.match(r"unos (\d+) min", wod.detalle)[1])
        fase = REGLAS["semana"].get(wods.dias[dia].fase, {})
        desde, hasta = fase.get("minutos") or REGLAS["formatos"][wod.formato]["minutos"]
        assert desde <= minutos <= hasta, f"{donde}: {minutos} min, van {desde} a {hasta}"
        tope = next((int(l.split()[2]) for l in wod.lineas if l.startswith("Time Cap")), None)
        con_margen = REGLAS["tiempo"]["margen_tope"] * (minutos - 0.5)
        assert tope is None or con_margen <= tope <= con_margen + 3, f"{donde}: tope {tope} para {minutos} min"


def test_los_de_cuatro_o_mas_son_los_menos():
    for numero, wods in SEMANAS:
        largos = sum(len(w.ejercicios) >= 4 for w in wods.elegidos.values())
        cupo = REGLAS["cantidad"]["cuatro_o_mas_por_semana"][len(wods.dias)]
        assert largos <= cupo, f"S{numero} de {len(wods.dias)} días: {largos}, máximo {cupo}"
    assert any(len(w.ejercicios) >= 4 for _, s in SEMANAS for w in s.elegidos.values()), "nunca salió uno de 4"


def test_no_repite_wods_parecidos():
    for dias in (5, 4, 3):
        vistos = []
        for _, wods in (s for s in SEMANAS if len(s[1].dias) == dias):
            for wod in wods.elegidos.values():
                propios = set(wod.ejercicios)
                for otro in vistos:
                    assert 2 * len(propios & otro) <= max(len(propios), len(otro)), f"{propios} y {otro}"
                vistos.append(propios)


def test_otro_y_otro_formato():
    _, wods = _semana(_selector(), 4)
    primero, segundo = wods.sugerir(1), wods.sugerir(1)
    assert primero.lineas != segundo.lineas and primero.formato == segundo.formato
    assert 2 * len(set(primero.ejercicios) & set(segundo.ejercicios)) <= len(segundo.ejercicios)
    assert wods.sugerir(1, otro_formato=True).formato != primero.formato


def test_un_formato_ya_usado_no_vuelve_en_la_semana():
    """Si un día se cambia el formato por el que le tocaba a otro, el otro cambia."""
    _, wods = _semana(_selector(), 2)
    toca = wods.formatos(5)[0]
    wod = wods.sugerir(1)
    while wod.formato != toca:
        wod = wods.sugerir(1, otro_formato=True)
    wods.aceptar(1, wod)
    assert toca not in wods.formatos(5) and wods.sugerir(5).formato != toca


def test_misma_semana_mismo_resultado():
    """Generar dos veces la misma semana da lo mismo."""
    salidas = []
    for _ in range(2):
        _, wods = _semana(_selector(), 5)
        for dia in wods.dias:
            wods.aceptar(dia, wods.sugerir(dia))
        salidas.append([w.lineas for w in wods.elegidos.values()])
    assert salidas[0] == salidas[1]


# ═══════════════════════════════════════════════════════════════
# Cómo se escribe
# ═══════════════════════════════════════════════════════════════

def test_las_lineas_entran_en_la_celda():
    for donde, _, _, wod in _cada_wod():
        for linea in wod.lineas:
            assert 0 < len(linea) <= CHARS_POR_LINEA, f"{donde}: {len(linea)}: {linea}"
            assert "{" not in linea and "None" not in linea, f"{donde}: {linea}"


def test_links_solo_en_los_que_no_hacia_en_los_wods():
    selector = _selector()
    for donde, _, _, wod in _cada_wod():
        con_link = {selector.videos.de_linea(linea).id for linea in wod.videos}
        esperado = {i for i in wod.ejercicios if MOVIMIENTOS[i]["origen"] != "historial"}
        assert con_link == esperado, f"{donde}: {con_link} / {esperado}"


def test_un_wod_a_mano_reconoce_los_ejercicios():
    _, wods = _semana(_selector(), 4)
    wod = wods.a_mano(["For Time", "21 Ring Dips", "15 Sumo Dead Lift", "9 Devil Press", "Barbell: 50 Kg"])
    assert wod.ejercicios == ["ring_dip", "sumo_deadlift", "devil_press"], wod.ejercicios
    assert list(wod.videos) == ["15 Sumo Dead Lift"], wod.videos
    avisos = " ".join(wods.avisos(3, wod))
    assert "Ring Dips" in avisos and "Sumo Dead Lift" in avisos, avisos
    for donde, semana, dia, generado in _cada_wod():
        assert not semana.avisos(dia, generado), f"{donde}: {semana.avisos(dia, generado)}"


def test_sale_en_el_excel():
    semana, wods = _semana(_selector(), 4)
    semana.dias[1].wod = wods.sugerir(2)
    with tempfile.TemporaryDirectory() as carpeta:
        hoja = openpyxl.load_workbook(ExcelExporter(carpeta).exportar_semana(semana, "prueba")).active
    columna = [c for c in hoja["B"] if c.value]
    desde = next(i for i, c in enumerate(columna) if c.value == "WOD") + 1
    celdas = columna[desde:desde + len(semana.dias[1].wod.lineas)]
    assert [c.value for c in celdas] == semana.dias[1].wod.lineas
    assert celdas[0].font.b, "la primera línea va en negrita"
    links = {c.value: c.hyperlink.target for c in celdas if c.hyperlink}
    assert links == semana.dias[1].wod.videos and links, links
    assert "[COMPLETAR MANUALMENTE]" in [c.value for c in hoja["A"]], "los días sin WOD quedan para completar"


# ═══════════════════════════════════════════════════════════════
# Historial y WODs viejos
# ═══════════════════════════════════════════════════════════════

def test_historial_se_guarda_y_se_reemplaza():
    selector = _selector()
    _, wods = _semana(selector, 4)
    for dia in wods.dias:
        wods.aceptar(dia, wods.sugerir(dia))
    wods.guardar()

    # Se leen igual que como se eligieron.
    ruta = selector.historial.ruta
    selector.historial = HistorialWods(ruta)
    _, otra_vez = _semana(selector, 4)
    for dia, wod in otra_vez.guardados().items():
        elegido = wods.elegidos[dia]
        assert (wod.lineas, wod.videos, wod.volumen) == (elegido.lineas, elegido.videos, elegido.volumen)

    # Luciano anota las marcas sin comillas y después cambia el WOD del día 1.
    texto = ruta.read_text(encoding="utf-8")
    assert texto.count("resultado: null") == 5
    ruta.write_text(texto.replace("resultado: null", "resultado: 14:20"), encoding="utf-8")
    selector.historial = HistorialWods(ruta)
    wods.aceptar(1, wods.a_mano(["For Time", "100 Burpees"]))
    wods.guardar()
    marcas = {w.dia: w.resultado for w in HistorialWods(ruta).hechos()}
    assert marcas == {1: "", 2: "14:20", 3: "14:20", 4: "14:20", 5: "14:20"}, marcas


def test_los_guardados_no_sirven_con_otra_cantidad_de_dias():
    selector = _selector()
    _, wods = _semana(selector, 4)
    for dia in wods.dias:
        wods.aceptar(dia, wods.a_mano(["For Time", "100 Burpees"]))
    wods.guardar()
    _, cinco = _semana(selector, 4)
    _, tres = _semana(selector, 4, dias=3)
    assert set(cinco.guardados()) == {1, 2, 3, 4, 5} and not tres.guardados()


def test_historial_guarda_varias_semanas():
    selector = _selector()
    for numero in (5, 4):
        _, wods = _semana(selector, numero)
        wods.aceptar(1, wods.sugerir(1))
        wods.guardar()
    lunes = [w.lunes for w in HistorialWods(selector.historial.ruta).hechos()]
    assert lunes == [INICIO + timedelta(weeks=3), INICIO + timedelta(weeks=4)], lunes


def test_para_repetir():
    selector = _selector()
    _, wods = _semana(selector, 4)
    hace = REGLAS["repetir_wod"]["semanas_minimas"]
    for dia in wods.dias:
        viejos = wods.para_repetir(dia)
        assert viejos, f"día {dia}: ninguno para repetir"
        for w in viejos:
            assert w.repetible and (wods.lunes - w.ultima_vez).days >= 7 * hace, w.lineas
            assert not wods.avisos(dia, wods.repetir(w)), f"día {dia}: {w.lineas}"
    con_marca = [bool(w.resultado) for w in wods.para_repetir(5)]
    assert con_marca == sorted(con_marca, reverse=True), "primero los que tienen marca"

    elegido = wods.repetir(wods.para_repetir(5)[0])
    assert elegido.lineas[-1].startswith("Marca del "), elegido.lineas
    wods.aceptar(5, elegido)
    assert not wods.para_repetir(4), "va uno por semana"
    wods.guardar()
    _, siguiente = _semana(selector, 5)
    assert elegido.volumen not in [w.volumen for w in siguiente.para_repetir(5)], "lo repitió la semana pasada"
    _, tests = _semana(selector, 7)
    assert not tests.para_repetir(1), "en la semana de tests no"


def test_lunes_de():
    assert lunes_de(date(2027, 1, 4)) == lunes_de(date(2027, 1, 10)) == date(2027, 1, 4)


if __name__ == "__main__":
    tests = [
        test_perfil_de_cada_dia,
        test_perfil_con_tres_dias,
        test_perfil_en_semana_de_tests_y_liviana,
        test_respeta_hoy_manana_y_ayer,
        test_limites_generales,
        test_barra_pesada_con_menos_reps,
        test_como_se_combinan_los_ejercicios,
        test_estan_todos_los_pesos_y_uno_solo_por_implemento,
        test_el_armador_no_mezcla_pesos,
        test_todo_lo_que_cumple_respeta_su_formato,
        test_los_nuevos_debutan_en_un_dia_controlado,
        test_formatos_de_la_semana,
        test_duracion,
        test_los_de_cuatro_o_mas_son_los_menos,
        test_no_repite_wods_parecidos,
        test_otro_y_otro_formato,
        test_un_formato_ya_usado_no_vuelve_en_la_semana,
        test_misma_semana_mismo_resultado,
        test_las_lineas_entran_en_la_celda,
        test_links_solo_en_los_que_no_hacia_en_los_wods,
        test_un_wod_a_mano_reconoce_los_ejercicios,
        test_sale_en_el_excel,
        test_historial_se_guarda_y_se_reemplaza,
        test_los_guardados_no_sirven_con_otra_cantidad_de_dias,
        test_historial_guarda_varias_semanas,
        test_para_repetir,
        test_lunes_de,
    ]

    print("🧪 Corriendo tests del generador de WODs...\n")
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
