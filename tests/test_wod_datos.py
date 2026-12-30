"""
Valida los datos del generador de WODs: data/wod_movimientos.yaml,
data/wod_biblioteca.yaml y data/wod_reglas.yaml. No necesita el motor.
Los videos se prueban en tests/test_videos.py.
Corré:  python tests/test_wod_datos.py
"""

import os
import re
import sys
from collections import Counter
from datetime import date

import yaml

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from src.excel_exporter import CHARS_POR_LINEA


def _cargar(archivo: str) -> dict:
    with open(os.path.join(BASE, "data", archivo), encoding="utf-8") as f:
        return yaml.safe_load(f)


MOV = _cargar("wod_movimientos.yaml")
BIB = _cargar("wod_biblioteca.yaml")
REG = _cargar("wod_reglas.yaml")
VIDEOS = {v["id"]: v for lista in _cargar("videos.yaml")["videos"].values() for v in lista}
RM = _cargar(os.path.join("..", "config", "atletas", "novia.yaml"))["rm"]

EJERCICIOS = MOV["movimientos"]
POR_ID = {e["id"]: e for e in EJERCICIOS}
ACTIVOS = [e for e in EJERCICIOS if e.get("activo", True)]
WODS = BIB["wods"]
CARGAS = MOV["gimnasio"]["cargas"]

MODALIDADES = {"M", "G", "W"}
ORIGENES = {"historial", "plan", "nuevo"}
PATRONES = {
    "sentadilla", "bisagra", "empuje_v", "empuje_h", "empuje_propio",
    "traccion_v", "traccion_h", "cuelgue", "core", "olimpico", "acarreo",
    "piso", "carrera", "salto", "salto_cajon", "bici", "remo",
}
CONTEXTOS = {"sentadilla_frontal", "bisagra", "sentadilla", "gimnasia", "aerobico", "potencia"}
CONDICIONES = {"bisagra", "sentadilla", "traccion", "empuje", "cj", "hsw", "pliometria", "pacing", "t2b", "test"}
FUENTES_PROPIAS = {"luciano", "planillas", "ciclo", "propuesta"}


def _linea(ej: dict, dosis) -> str:
    """La línea tal como va a salir en la planilla."""
    unidad = ej["dosis"].get("unidad", "reps")
    return REG["texto"]["unidades"][unidad].format(n=dosis, nombre=ej["nombre"])


def _dosis(ej: dict) -> list:
    """Todas las dosis posibles de un ejercicio."""
    d = ej["dosis"]
    return d["series"] + d.get("alta", []) + d.get("chipper", [])


def _reglas_por_dia() -> list:
    return REG["hoy"] + REG["manana"] + REG["ayer"]


# ═══════════════════════════════════════════════════════════════
# Ejercicios
# ═══════════════════════════════════════════════════════════════

def test_ids_y_nombres_unicos():
    for campo in ("id", "nombre"):
        repetidos = [k for k, v in Counter(e[campo] for e in EJERCICIOS).items() if v > 1]
        assert not repetidos, f"{campo} repetido: {repetidos}"


def test_campos_validos():
    gimnasio = set(MOV["gimnasio"]["elementos"])
    unidades = set(REG["texto"]["unidades"])
    for e in EJERCICIOS:
        t, d = e["tipo"], e["dosis"]
        assert t["modalidad"] in MODALIDADES, f"{e['id']}: modalidad {t['modalidad']}"
        assert t["nivel"] in (1, 2, 3), f"{e['id']}: nivel {t['nivel']}"
        assert t["patrones"] and set(t["patrones"]) <= PATRONES, f"{e['id']}: patrones {t['patrones']}"
        assert set(t["elementos"]) <= gimnasio, f"{e['id']}: elementos {t['elementos']}"
        assert e["origen"] in ORIGENES, f"{e['id']}: origen {e['origen']}"
        assert d["series"] and d["ritmo"] > 0, f"{e['id']}: sin dosis o sin ritmo"
        assert d.get("unidad", "reps") in unidades, f"{e['id']}: unidad {d.get('unidad')}"


def test_lo_que_pidio_sacar_no_esta_activo():
    """Snatch con barra, muscle ups y ring dips. El snatch con Db o Kb sí va."""
    for e in ACTIVOS:
        nombre = e["nombre"].lower()
        assert "muscle" not in nombre, e["nombre"]
        assert "ring dip" not in nombre, e["nombre"]
        if "snatch" in nombre:
            assert "barra" not in e["tipo"]["elementos"], e["nombre"]


def test_sin_elementos_que_no_hay():
    for prohibido in ("slam_ball", "d_ball", "sandbag", "trineo", "ski", "bike_erg"):
        assert prohibido not in MOV["gimnasio"]["elementos"], prohibido


def test_en_pausa_con_motivo():
    for e in EJERCICIOS:
        if e.get("activo", True) is False:
            assert e.get("motivo"), f"{e['id']}: en pausa sin motivo"


def test_todos_tienen_video():
    """Están en videos.yaml, con el mismo id."""
    faltan = [e["id"] for e in EJERCICIOS if not VIDEOS.get(e["id"], {}).get("url")]
    assert not faltan, faltan


def test_unilaterales_con_dosis_par():
    for e in EJERCICIOS:
        if e["dosis"].get("unilateral"):
            impares = [n for n in _dosis(e) if n % 2 and e["dosis"].get("unidad") != "m"]
            assert not impares, f"{e['id']}: {impares}"


def test_couplet_sin_unilaterales():
    """21-15-9 tiene números impares: no cierra con ejercicios de un lado y otro."""
    malos = [e["id"] for e in EJERCICIOS if e["dosis"].get("couplet") and e["dosis"].get("unilateral")]
    assert not malos, malos


def test_cargas_que_hay_en_el_gimnasio():
    for e in EJERCICIOS:
        d, elem = e["dosis"], e["tipo"]["elementos"]
        if e["tipo"]["modalidad"] == "W":
            assert d.get("kg"), f"{e['id']}: ejercicio con carga y sin kg"
        for k in ("mancuernas", "kettlebells", "wall_ball", "discos"):
            if k not in elem or "barra" in elem or not d.get("kg"):
                continue
            lista = CARGAS["par_kettlebells"] if k == "kettlebells" and d.get("par") else CARGAS[k]
            assert set(d["kg"]) <= set(lista), f"{e['id']}: {d['kg']} no está en {k} {lista}"
        if "cajon" in d:
            assert d["cajon"] in CARGAS["cajon_cm"], f"{e['id']}: cajón de {d['cajon']}"


def test_barra_en_rango_de_wod():
    """Las cargas de barra quedan entre el 20 % y el 80 % del RM que las limita."""
    for e in ACTIVOS:
        if "barra" not in e["tipo"]["elementos"] or not e["dosis"].get("kg"):
            continue
        p = set(e["tipo"]["patrones"])
        if p & {"olimpico", "empuje_v"}:
            rm = RM["clean_and_jerk"]
        elif "sentadilla" in p:
            rm = RM["front_squat"]
        else:
            rm = RM["sumo_deadlift"]
        for kg in e["dosis"]["kg"]:
            assert 0.20 * rm <= kg <= 0.80 * rm, f"{e['id']}: {kg} kg sobre un RM de {rm}"


def test_lineas_entran_en_la_celda():
    """La línea más larga posible es la de un EMOM: 1' + dosis + nombre."""
    for e in ACTIVOS:
        for n in _dosis(e):
            linea = REG["texto"]["estacion_emom"].format(numero=1, linea=_linea(e, n))
            assert len(linea) <= CHARS_POR_LINEA, f"{len(linea)}: {linea}"
        if e["tipo"]["modalidad"] == "M" or e["tipo"]["patrones"] == ["core"]:
            for n in e["dosis"].get("chipper", []):      # los que pueden abrir y cerrar
                assert len(f"Buy out: {_linea(e, n)}") <= CHARS_POR_LINEA, _linea(e, n)


def test_usos_coinciden_con_la_biblioteca():
    usos = Counter(m for w in WODS for m in w["volumen"])
    for e in EJERCICIOS:
        if e["origen"] == "historial":
            assert e["usos"] == usos[e["id"]], f"{e['id']}: dice {e['usos']}, son {usos[e['id']]}"
        else:
            assert usos[e["id"]] == 0, f"{e['id']}: es {e['origen']} pero ya salió en un WOD"


# ═══════════════════════════════════════════════════════════════
# Biblioteca
# ═══════════════════════════════════════════════════════════════

def test_biblioteca_completa():
    assert len(WODS) == 69, f"hay {len(WODS)}"
    assert len({w["id"] for w in WODS}) == len(WODS), "ids repetidos"


def test_wods_validos():
    formatos = {"rondas", "chipper", "escalera", "emom", "intervalos", "amrap", "por_partes"}
    for w in WODS:
        assert w["formato"] in formatos, f"{w['id']}: {w['formato']}"
        assert w["contexto"] in CONTEXTOS, f"{w['id']}: {w['contexto']}"
        assert date.fromisoformat(w["semana"]).weekday() == 0, f"{w['id']}: {w['semana']} no es lunes"
        assert w["volumen"] and set(w["volumen"]) <= set(POR_ID), f"{w['id']}: {set(w['volumen']) - set(POR_ID)}"
        for linea in w["lineas"]:
            assert len(linea) <= CHARS_POR_LINEA, f"{w['id']}: {len(linea)}: {linea}"


def test_los_repetibles_respetan_las_restricciones():
    r = REG["impacto"]
    for w in WODS:
        if not w["repetible"]:
            assert w.get("motivo"), f"{w['id']}: sin motivo"
            continue
        assert "ring_dip" not in w["volumen"], w["id"]
        assert w["volumen"].get("run", 0) <= r["carrera_total_max_m"], f"{w['id']}: {w['volumen']['run']} m"


# ═══════════════════════════════════════════════════════════════
# Reglas
# ═══════════════════════════════════════════════════════════════

def test_semana_y_formatos():
    dias = REG["semana"]["dias"]
    assert [d for d in dias if dias[d]["estimulo"] == "fuerte"] == [1, 3, 5], "fuertes: 1, 3 y 5"
    assert [d for d in dias if dias[d]["estimulo"] == "controlado"] == [2, 4], "controlados: 2 y 4"
    for bloque in list(dias.values()) + [REG["semana"]["test"], REG["semana"]["descarga"]]:
        for f in bloque["formatos"]:
            assert f in REG["formatos"], f"formato {f} sin definir"
    for nombre, f in REG["formatos"].items():
        assert nombre in REG["texto"]["formatos"], f"formato {nombre} sin texto"
        assert f["minutos"][0] <= f["minutos"][1], nombre
        assert 2 <= f["movimientos"][0] <= f["movimientos"][1] <= 6, nombre


def test_formatos_variados():
    """En una semana no se repite el formato, y hay de 4 o más ejercicios."""
    dias = REG["semana"]["dias"]
    for s in range(8):
        semana = [d["formatos"][s % len(d["formatos"])] for d in dias.values()]
        assert len(set(semana)) == len(semana), f"S{s + 1}: {semana}"
    for especial in ("test", "descarga"):
        formatos = REG["semana"][especial]["formatos"]
        assert len(formatos) == len(dias), f"{especial}: va un formato por día"
        assert len(set(formatos)) >= 4, f"{especial}: poca variedad {formatos}"
        for_time = [f for f in formatos if any("For Time" in x for x in REG["texto"]["formatos"][f])]
        assert not for_time, f"{especial}: For Time no va en una semana controlada: {for_time}"
    en_uso = {f for d in dias.values() for f in d["formatos"]}
    assert en_uso == set(REG["formatos"]), f"sin usar: {set(REG['formatos']) - en_uso}"
    cupo = REG["cantidad"]["cuatro_o_mas_por_semana"]
    for dias_semana, n in cupo.items():
        assert 1 <= n < dias_semana / 2, f"{dias_semana} días: {n} de 4 o más no es la menor parte"


def test_dosis_altas():
    """Las dosis altas son para los Every y parecidos. El EMOM y el resto,
    que Luciano ya aprobó, siguen con las de siempre."""
    altas = [e for e in EJERCICIOS if "alta" in e["dosis"]]
    assert altas, "ningún ejercicio tiene dosis alta"
    for e in altas:
        assert min(e["dosis"]["alta"]) > max(e["dosis"]["series"]), f"{e['id']}: la alta no supera a la normal"
    usan = {n for n, f in REG["formatos"].items() if f.get("dosis_alta")}
    assert {"intervalos", "on_off"} <= usan, f"faltan los Every: {usan}"
    assert not usan & {"emom", "amrap", "rondas", "triplet"}, f"de más: {usan}"


def test_every_con_carga():
    """Los Every y los ON-OFF ocupan buena parte de la ventana, sin llenarla.
    Solo sobra tiempo de más en la semana de tests y en la liviana."""
    for f in ("intervalos", "on_off"):
        desde, hasta = REG["formatos"][f]["trabajo"]
        assert 0.75 <= desde < hasta <= 0.95, f"{f}: {desde} a {hasta}"
    for especial in ("test", "descarga"):
        desde, hasta = REG["semana"][especial]["trabajo"]
        assert 0.5 <= desde < hasta <= 0.7, f"{especial}: {desde} a {hasta}"


def test_textos_de_formatos():
    """Las líneas fijas entran en la celda y las variables existen."""
    variables = {"rondas", "minutos", "esquema", "ventana", "on", "off", "paso", "meta",
                 "freno", "descanso", "cuantos", "ventanas", "remate", "entrada",
                 "ejercicios", "ejercicios_a", "ejercicios_b"}
    for nombre, lineas in REG["texto"]["formatos"].items():
        assert any("{ejercicios" in x or "{meta}" in x for x in lineas), f"{nombre}: sin ejercicios"
        for linea in lineas:
            usadas = set(re.findall(r"{(\w+)}", linea))
            assert usadas <= variables, f"{nombre}: {usadas - variables}"
            assert len(re.sub(r"{\w+}", "00", linea)) <= CHARS_POR_LINEA, f"{nombre}: {linea}"


def test_reglas_apuntan_a_algo_que_existe():
    validos = PATRONES | set(POR_ID)
    for r in _reglas_por_dia():
        assert set(r["si"]) <= CONDICIONES, r["si"]
        usados = set(r.get("fuera", [])) | set(r.get("maximo", {})) | set(r.get("minimo", {}))
        assert usados <= validos, f"{r['si']}: {usados - validos}"
        assert r.get("porque") and r.get("fuente"), f"{r['si']}: sin porqué o sin fuente"
    assert set(REG["volumen"]["maximo"]) <= validos
    assert set(REG["armado"]["puede_repetir_de_ayer"]) <= PATRONES
    assert set(REG["armado"]["sin_maximas_reps"]) <= set(POR_ID)
    assert set(REG["formatos"]["estaciones"]["tambien"]) <= {e["id"] for e in ACTIVOS}
    for par in REG["armado"]["no_juntar"] + REG["impacto"]["no_juntar"]:
        assert set(par) <= PATRONES, par
    for grupo, patrones in REG["grupos"].items():
        assert set(patrones) <= PATRONES, grupo


def test_topes_de_barra():
    """A más peso, menos reps; y nunca más de lo que ya hizo en un WOD."""
    topes = REG["volumen"]["con_barra"]
    assert [t["desde_pct"] for t in topes] == sorted(t["desde_pct"] for t in topes)
    assert [t["maximo"] for t in topes] == sorted((t["maximo"] for t in topes), reverse=True)


def test_vispera_de_test():
    """El día antes de un test queda afuera lo que se mide."""
    mide = {"bisagra": "bisagra", "sentadilla": "sentadilla", "traccion": "traccion_v",
            "empuje": "empuje_propio", "cj": "empuje_v", "pacing": "bici"}
    for condicion, patron in mide.items():
        fuera = {x for r in REG["manana"] if set(r["si"]) <= {"test", condicion} for x in r.get("fuera", [])}
        assert patron in fuera, f"antes de un test de {condicion} puede salir {patron}"
        if condicion in ("bisagra", "sentadilla", "cj"):
            assert "salto_cajon" in fuera, f"antes de un test de {condicion} pueden salir saltos al cajón"


def test_fuentes_definidas():
    citadas = [r["fuente"] for r in _reglas_por_dia()]
    citadas += [f["fuente"] for f in REG["formatos"].values()]
    citadas += [s["fuente"] for s in REG.values() if isinstance(s, dict) and "fuente" in s]
    for f in {x for lista in citadas for x in lista}:
        assert f in FUENTES_PROPIAS or f in REG["fuentes"], f"fuente {f} sin definir"
    for clave, f in REG["fuentes"].items():
        assert f.get("cita") and f.get("aporta") and f.get("url", "").startswith("https://"), clave


def test_alcanzan_los_ejercicios_en_cada_tipo_de_dia():
    """Con lo que cada día deja afuera, tienen que quedar opciones de sobra."""
    combinaciones = [set(r["si"]) for r in REG["hoy"]] + [{"bisagra", "sentadilla"}, {"traccion", "empuje"}, {"cj", "hsw", "pliometria"}]
    for tiene in combinaciones:
        fuera = {x for r in REG["hoy"] if set(r["si"]) <= tiene for x in r.get("fuera", [])}
        quedan = [e for e in ACTIVOS if e["id"] not in fuera and not set(e["tipo"]["patrones"]) & fuera]
        assert len(quedan) >= 30, f"{sorted(tiene)}: solo quedan {len(quedan)}"


if __name__ == "__main__":
    tests = [
        test_ids_y_nombres_unicos,
        test_campos_validos,
        test_lo_que_pidio_sacar_no_esta_activo,
        test_sin_elementos_que_no_hay,
        test_en_pausa_con_motivo,
        test_todos_tienen_video,
        test_unilaterales_con_dosis_par,
        test_couplet_sin_unilaterales,
        test_cargas_que_hay_en_el_gimnasio,
        test_barra_en_rango_de_wod,
        test_lineas_entran_en_la_celda,
        test_usos_coinciden_con_la_biblioteca,
        test_biblioteca_completa,
        test_wods_validos,
        test_los_repetibles_respetan_las_restricciones,
        test_semana_y_formatos,
        test_formatos_variados,
        test_dosis_altas,
        test_every_con_carga,
        test_textos_de_formatos,
        test_reglas_apuntan_a_algo_que_existe,
        test_topes_de_barra,
        test_vispera_de_test,
        test_fuentes_definidas,
        test_alcanzan_los_ejercicios_en_cada_tipo_de_dia,
    ]

    print("🧪 Corriendo tests de los datos del generador de WODs...\n")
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
