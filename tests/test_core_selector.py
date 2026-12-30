"""
Tests del selector de core por bloques verificados (data/core_bloques.yaml).
Corré:  python tests/test_core_selector.py
"""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.core_selector import (
    CoreSelector, BloqueCore, contexto_del_dia, fase_del_dia, tiene_t2b,
    familia_ejercicio, validar_bloque, CONTEXTOS, FASES, FAMILIAS, LARGO_MAX_LINEA,
)
from src.excel_exporter import filas_necesarias
from src.models import Atleta, TipoDia, DiaEntrenamiento, EjercicioFuerza, SeccionPacing
from src.week_builder import WeekBuilder

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CICLO = "ciclo_2026_12"
NUEVOS = ["gluteo_big3", "sumo_clamshell", "sumo_side_plank",
          "squat_extension", "unilateral_pallof", "gluteo_liviano"]
T2B = ("hollow", "l-sit", "half t2b")

ATLETA = Atleta(
    nombre="Test",
    rm={
        "front_squat": 91, "sumo_deadlift": 105, "back_squat": 100,
        "hip_thrust": 160, "rumanian_deadlift": 90, "clean": 65,
        "clean_and_jerk": 65,
    },
    crucero_rpm=52,
)


def _sel() -> CoreSelector:
    return CoreSelector(os.path.join(BASE, "data", "core_bloques.yaml"))


def _builder(ciclo: str = CICLO) -> WeekBuilder:
    return WeekBuilder(base_dir=BASE, ciclo=ciclo)


def _yaml_temporal(texto: str) -> str:
    f = tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False, encoding="utf-8")
    f.write(texto)
    f.close()
    return f.name


def _ciclo(ciclo: str = CICLO, dias: int | None = None) -> dict:
    """
    {tipo de día: {semana: CoreBlock}} de las 8 semanas. Sin `dias`, usa los
    días por semana del ciclo (como el CLI); con `dias`, todas iguales.
    """
    b = _builder(ciclo)
    plan = b.loader.meta.get("dias_por_semana") or {}
    out = {}
    for s in range(1, 9):
        n = dias if dias else int(plan.get(f"S{s}", 5))
        for d in b.construir_semana(ATLETA, s, dias_disponibles=n).dias:
            out.setdefault(d.tipo.name, {})[s] = d.core_block
    return out


def _racha_maxima(semanas: dict) -> tuple[int, str]:
    """Mayor cantidad de semanas seguidas con el mismo ejercicio en un día."""
    familias = {familia_ejercicio(e.nombre) for cb in semanas.values() for e in cb.ejercicios}
    peor = (0, "")
    for f in familias:
        racha = 0
        for s in range(1, 9):
            if s in semanas and f in {familia_ejercicio(e.nombre) for e in semanas[s].ejercicios}:
                racha += 1
                peor = max(peor, (racha, f))
            else:
                racha = 0
    return peor


# ═══════════════════════════════════════════════════════════════
# Biblioteca
# ═══════════════════════════════════════════════════════════════

def test_biblioteca_carga():
    assert len(_sel().todos()) >= 60, f"solo {len(_sel().todos())} bloques"


def test_ids_unicos():
    ids = [b.id for b in _sel().todos()]
    assert len(ids) == len(set(ids))


def test_todo_bloque_es_valido():
    for b in _sel().todos():
        assert validar_bloque(b) == [], validar_bloque(b)


def test_contextos_y_fases_conocidos():
    for b in _sel().todos():
        assert set(b.contexto) <= set(CONTEXTOS), b.id
        assert set(b.fases) <= set(FASES), b.id


def test_reglas_del_yaml():
    s = _sel()
    assert s.max_semanas_seguidas == 3
    assert s.t2b_en_core == T2B


def test_rounds_llevan_dosis_en_cada_linea():
    for b in _sel().todos():
        if not b.es_tabata:
            for l in b.lineas:
                assert l[0].isdigit(), f"{b.id}: {l!r} sin reps, segundos ni metros"


def test_tabata_dos_lineas_sin_dosis():
    tabatas = [b for b in _sel().todos() if b.es_tabata]
    assert tabatas, "la biblioteca tiene que conservar los Tabatas"
    for b in tabatas:
        assert len(b.lineas) == 2, b.id
        assert not any(l[0].isdigit() for l in b.lineas), b.id


def test_hay_ejercicios_por_tiempo():
    """Los holds en segundos (ej. 30\" Hollow rock) se mantienen."""
    por_tiempo = [l for b in _sel().todos() for l in b.lineas if '"' in l.split()[0]]
    assert len(por_tiempo) >= 10, por_tiempo


def test_unilaterales_con_los_dos_lados():
    for b in _sel().todos():
        bajas = [l.lower() for l in b.lineas]
        for l in bajas:
            if "left" in l and "right" not in l:
                assert l.replace("left", "right") in bajas, f"{b.id}: falta el right de {l!r}"
            if "right" in l and "left" not in l:
                assert l.replace("right", "left") in bajas, f"{b.id}: falta el left de {l!r}"


def test_ninguna_linea_se_combina_en_el_excel():
    for b in _sel().todos():
        for l in [b.formato_linea, *b.lineas]:
            assert len(l) <= LARGO_MAX_LINEA, f"{b.id}: {l!r}"
            assert filas_necesarias(l) == 1, f"{b.id}: {l!r} ocuparía 2 celdas"


def test_bisagra_y_sentadilla_activan_gluteo_o_lumbar():
    for b in _sel().todos():
        if {"bisagra", "sentadilla"} & set(b.contexto):
            assert {"gluteo", "lumbar"} & set(b.activa), b.id


def test_cada_contexto_tiene_bloques_en_fase_normal():
    s = _sel()
    for c in CONTEXTOS:
        assert len([b for b in s.todos() if c in b.contexto and "normal" in b.fases]) >= 4, c


def test_dia_a_tiene_opciones_de_t2b_en_cada_fase():
    s = _sel()
    for fase in FASES:
        pool = [b for b in s.candidatos("sentadilla_frontal", fase)
                if s.cumple_requisitos(b, T2B)]
        assert len(pool) >= 2, (fase, [b.id for b in pool])
    normales = [b for b in s.candidatos("sentadilla_frontal", "normal")
                if s.cumple_requisitos(b, T2B)]
    for ejercicio in T2B:
        assert any(ejercicio in l.lower() for b in normales for l in b.lineas), ejercicio


def test_estan_los_bloques_nuevos():
    s = _sel()
    for bid in NUEVOS:
        b = s.por_id(bid)
        assert "bisagra" in b.contexto and "sentadilla" in b.contexto, bid
        assert "gluteo" in b.activa, bid
    assert set(s.por_id("gluteo_liviano").fases) == {"pico", "test", "descarga"}


def test_yaml_roto_falla_con_mensaje_claro():
    ruta = _yaml_temporal(
        "bloques:\n"
        "  - id: roto\n"
        "    contexto: [potencia]\n"
        "    fases: [normal]\n"
        "    formato: {tabata: '25\" ON - 10\" OFF'}\n"
        "    activa: [lumbar]\n"
        "    lineas: ['12 Buenos días con barra', 'Lateral plank right']\n"
    )
    try:
        CoreSelector(ruta)
    except ValueError as e:
        texto = str(e)
        assert "[roto]" in texto, texto
        assert "sin dosis" in texto, texto
        assert "unilateral sin el otro lado" in texto, texto
    else:
        raise AssertionError("un Tabata con reps y un solo lado debería fallar")
    finally:
        os.remove(ruta)


def test_bisagra_sin_gluteo_ni_lumbar_falla():
    b = BloqueCore(id="x", contexto=("bisagra",), fases=("normal",),
                   formato_linea="3 Rounds", lineas=("16 Limb plank", "12/12 Wood chop"),
                   activa=("anti_extension", "anti_rotacion"))
    assert any("glúteo o lumbar" in e for e in validar_bloque(b))


# ═══════════════════════════════════════════════════════════════
# "Mismo ejercicio" para la regla de semanas seguidas
# ═══════════════════════════════════════════════════════════════

def test_familia_ignora_dosis_lado_y_sinonimos():
    assert familia_ejercicio('30" Hang L-sit') == familia_ejercicio('15" Hang L-sit') == "l-sit"
    assert familia_ejercicio("12 Hollow rock") == familia_ejercicio('30" Hollow rock')
    assert familia_ejercicio("12 Hollow rock") != familia_ejercicio('30" Hollow hold')
    assert familia_ejercicio('30" Lateral plank left') == familia_ejercicio('20"/20" Side plank')
    assert familia_ejercicio("12 Wood chop left") == familia_ejercicio("12/12 Wood chop")
    assert (familia_ejercicio("30 Mts Over Head Walk con Kb")
            == familia_ejercicio("30 Mts Over Head Kb Carry - RPE 8"))
    assert (familia_ejercicio("30 Mts Front Rack Carry")
            == familia_ejercicio("30 Mts Front Rack Carry - RPE 8"))


def test_toda_linea_tiene_familia_conocida():
    for b in _sel().todos():
        for l in b.lineas:
            assert familia_ejercicio(l) in FAMILIAS, f"{b.id}: {l!r} → {familia_ejercicio(l)!r}"


# ═══════════════════════════════════════════════════════════════
# Selección
# ═══════════════════════════════════════════════════════════════

def test_seleccion_reproducible():
    a = _sel().seleccionar(TipoDia.C_FUERZA_ABSOLUTA, contexto="bisagra", numero_semana=3)
    b = _sel().seleccionar(TipoDia.C_FUERZA_ABSOLUTA, contexto="bisagra", numero_semana=3)
    assert a.id == b.id and a.to_lines() == b.to_lines()


def test_rota_semana_a_semana():
    s = _sel()
    pool = s.candidatos("bisagra", "normal")
    ids = []
    for semana in range(1, len(pool) + 1):
        s.reset_semana()
        ids.append(s.seleccionar(TipoDia.C_FUERZA_ABSOLUTA, contexto="bisagra",
                                 numero_semana=semana).id)
    assert len(set(ids)) == len(pool), ids


def test_no_repite_bloque_en_la_semana():
    s = _sel()
    s.reset_semana()
    a = s.seleccionar(TipoDia.C_FUERZA_ABSOLUTA, contexto="bisagra", numero_semana=1)
    b = s.seleccionar(TipoDia.C_FUERZA_ABSOLUTA, contexto="bisagra", numero_semana=1)
    assert a.id != b.id


def test_descarga_usa_bloques_de_descarga():
    s = _sel()
    for semana in range(1, 9):
        s.reset_semana()
        cb = s.seleccionar(TipoDia.C_FUERZA_ABSOLUTA, contexto="bisagra",
                           fase="descarga", numero_semana=semana)
        assert "descarga" in s.por_id(cb.id).fases, cb.id


def test_fase_sin_bloques_usa_los_normales():
    ruta = _yaml_temporal(
        "bloques:\n"
        "  - id: solo_normal\n"
        "    contexto: [gimnasia]\n"
        "    fases: [normal]\n"
        "    formato: {rondas: 3}\n"
        "    activa: [compresion]\n"
        "    lineas: ['10 Half T2B con abmat', '30\" Hollow rock']\n"
    )
    try:
        cb = CoreSelector(ruta).seleccionar(TipoDia.B_GIMNASIA_C2B, contexto="gimnasia",
                                            fase="pico", numero_semana=6)
        assert cb.id == "solo_normal"
    finally:
        os.remove(ruta)


def test_forzar_bloque_por_id():
    cb = _sel().seleccionar(TipoDia.C_FUERZA_ABSOLUTA, bloque_id="gluteo_big3")
    assert cb.id == "gluteo_big3"
    assert cb.to_lines()[0] == "3 Rounds"


def test_aerobico_sale_como_estabilidad():
    cb = _sel().seleccionar(TipoDia.D_CAPACIDAD_AEROBICA, contexto="aerobico", numero_semana=1)
    assert cb.header == "ESTABILIDAD"


def test_candidatos_con_requisito():
    s = _sel()
    con = s.candidatos("sentadilla_frontal", "normal", T2B)
    assert con and all(s.cumple_requisitos(b, T2B) for b in con)
    # Si nadie cumple, el requisito no vacía la lista.
    assert s.candidatos("aerobico", "normal", ("no existe",)) == s.candidatos("aerobico", "normal")


def _dia_gimnasia() -> DiaEntrenamiento:
    dia = DiaEntrenamiento(numero=2, tipo=TipoDia.B_GIMNASIA_C2B)
    dia.skill_nombre = "SKILL PULL-UPS & C2B"
    return dia


def test_regla_de_semanas_seguidas_con_biblioteca_chica():
    """Dos bloques con L-sit y uno con Hollow: el L-sit no pasa de 3 semanas."""
    ruta = _yaml_temporal(
        "reglas: {max_semanas_seguidas: 3}\n"
        "bloques:\n"
        "  - {id: lsit_a, contexto: [gimnasia], fases: [normal], formato: {rondas: 3},\n"
        "     activa: [compresion], lineas: ['20\" Hang L-sit', '16 Limb plank']}\n"
        "  - {id: lsit_b, contexto: [gimnasia], fases: [normal], formato: {rondas: 3},\n"
        "     activa: [compresion], lineas: ['30\" Hang L-sit', '12/12 Wood chop']}\n"
        "  - {id: hollow, contexto: [gimnasia], fases: [normal], formato: {rondas: 3},\n"
        "     activa: [compresion], lineas: ['30\" Hollow rock', '16 Limb plank']}\n"
    )
    try:
        s = CoreSelector(ruta)
        historial: dict = {}
        elegidos = {}
        for semana in range(1, 13):
            cb = s.elegir_semana([_dia_gimnasia()], semana, "Intensificación", historial)[0]
            elegidos[semana] = cb
        assert _racha_maxima(elegidos)[0] <= 3, [elegidos[k].id for k in sorted(elegidos)]
    finally:
        os.remove(ruta)


def test_con_un_solo_bloque_no_se_rompe():
    ruta = _yaml_temporal(
        "bloques:\n"
        "  - {id: unico, contexto: [gimnasia], fases: [normal], formato: {rondas: 3},\n"
        "     activa: [compresion], lineas: ['20\" Hang L-sit', '16 Limb plank']}\n"
    )
    try:
        s = CoreSelector(ruta)
        historial: dict = {}
        for semana in range(1, 7):
            cb = s.elegir_semana([_dia_gimnasia()], semana, "", historial)[0]
            assert cb.id == "unico"
    finally:
        os.remove(ruta)


# ═══════════════════════════════════════════════════════════════
# Contexto, fase y requisitos del día
# ═══════════════════════════════════════════════════════════════

def _ej(nombre, pct=80):
    return EjercicioFuerza(nombre=nombre, series=3, reps=3, porcentaje_rm=pct, peso_kg=50)


def test_contexto_sale_del_contenido_y_no_del_tipo():
    dia = DiaEntrenamiento(numero=2, tipo=TipoDia.B_GIMNASIA_C2B)
    dia.musculacion = [_ej("Sumo Deadlift")]
    assert contexto_del_dia(dia) == "bisagra"

    dia = DiaEntrenamiento(numero=1, tipo=TipoDia.C_FUERZA_ABSOLUTA)
    dia.musculacion = [_ej("Back Squat")]
    assert contexto_del_dia(dia) == "sentadilla"

    dia = DiaEntrenamiento(numero=4, tipo=TipoDia.D_CAPACIDAD_AEROBICA)
    dia.skill_nombre = "SKILL C2B + PACING"
    dia.pacing = SeccionPacing(formato="EMOM", bloque1="", bloque2="", metrica="")
    assert contexto_del_dia(dia) == "aerobico"


def test_requisitos_del_dia():
    s = _sel()
    dia = DiaEntrenamiento(numero=1, tipo=TipoDia.A_TREN_INFERIOR_T2B)
    dia.skill_nombre, dia.skill_nombre_2 = "SKILL HSW (TOQUE CORTO)", "T2B"
    assert tiene_t2b(dia) and s.requisitos_del_dia(dia) == T2B
    dia.skill_nombre_2 = ""
    assert s.requisitos_del_dia(dia) == ()
    dia.skill_nombre = "SKILL T2B"
    dia.pacing = SeccionPacing(formato="EMOM", bloque1="", bloque2="", metrica="")
    assert s.requisitos_del_dia(dia) == (), "los días aeróbicos no tienen requisito"


def test_fase_del_dia():
    dia = DiaEntrenamiento(numero=3, tipo=TipoDia.C_FUERZA_ABSOLUTA)
    dia.musculacion = [_ej("Back Squat", 100)]
    assert fase_del_dia(dia, "Liviana · Test de Back Squat") == "test"

    dia.musculacion = [_ej("Back Squat", 62)]
    assert fase_del_dia(dia, "Liviana · Test de Back Squat") == "descarga"
    assert fase_del_dia(dia, "TOMA DE MARCAS") == "test"
    assert fase_del_dia(dia, "Descarga Técnica") == "descarga"
    assert fase_del_dia(dia, "Pico de Fuerza") == "pico"
    assert fase_del_dia(dia, "Intensificación 3") == "normal"


# ═══════════════════════════════════════════════════════════════
# Integración con el motor (ciclo vigente)
# ═══════════════════════════════════════════════════════════════

def test_contextos_en_la_semana_de_5_dias():
    semana = _builder().construir_semana(ATLETA, 1, dias_disponibles=5)
    ctx = [d.core_block.contexto for d in semana.dias]
    assert ctx == ["sentadilla_frontal", "gimnasia", "bisagra", "aerobico", "potencia"], ctx
    assert semana.dias[3].core_block.header == "ESTABILIDAD"
    assert all(d.core_block.header == "CORE" for i, d in enumerate(semana.dias) if i != 3)


def test_contextos_en_semanas_de_4_y_3_dias():
    s4 = _builder().construir_semana(ATLETA, 1, dias_disponibles=4)
    assert [d.core_block.contexto for d in s4.dias] == [
        "sentadilla_frontal", "bisagra", "aerobico", "gimnasia"]
    s3 = _builder().construir_semana(ATLETA, 2, dias_disponibles=3)
    assert [d.core_block.contexto for d in s3.dias] == [
        "sentadilla_frontal", "bisagra", "aerobico"]


def test_dia_con_t2b_lleva_hollow_lsit_o_half_t2b():
    """El ciclo pide el mantenimiento de T2B en el core (Hollow, L-Sit, Half T2B)."""
    b = _builder()
    for semana in range(1, 9):
        for dias in (3, 4, 5):
            for d in b.construir_semana(ATLETA, semana, dias_disponibles=dias).dias:
                if tiene_t2b(d):
                    lineas = " ".join(e.nombre.lower() for e in d.core_block.ejercicios)
                    assert any(x in lineas for x in T2B), (semana, dias, d.numero, lineas)


def test_las_tres_de_t2b_rotan_en_el_ciclo():
    dia_a = _ciclo()["A_TREN_INFERIOR_T2B"]
    for ejercicio in T2B:
        semanas = [s for s, cb in dia_a.items()
                   if any(ejercicio in e.nombre.lower() for e in cb.ejercicios)]
        assert semanas, f"{ejercicio} no sale nunca en el Día A"


def test_ningun_ejercicio_mas_de_3_semanas_seguidas_en_el_mismo_dia():
    for dia, semanas in _ciclo().items():
        racha, ejercicio = _racha_maxima(semanas)
        assert racha <= 3, f"{dia}: {ejercicio} {racha} semanas seguidas"


def test_regla_de_semanas_seguidas_en_ciclos_anteriores():
    """Sin dias_por_semana en el ciclo, el historial supone semanas iguales."""
    for ciclo in ("ciclo_2026_08", "ciclo_2026_10"):
        b = _builder(ciclo)
        if b.loader.meta.get("dias_por_semana"):
            continue
        for dias in (3, 4, 5):
            for dia, semanas in _ciclo(ciclo, dias).items():
                racha, ejercicio = _racha_maxima(semanas)
                assert racha <= 3, f"{ciclo} {dias} días · {dia}: {ejercicio} {racha} semanas"


def test_dias_de_la_misma_semana_casi_no_comparten_ejercicios():
    b = _builder()
    plan = b.loader.meta["dias_por_semana"]
    for s in range(1, 9):
        sem = b.construir_semana(ATLETA, s, dias_disponibles=int(plan[f"S{s}"]))
        fams = [{familia_ejercicio(e.nombre) for e in d.core_block.ejercicios} for d in sem.dias]
        for i in range(len(fams)):
            for j in range(i + 1, len(fams)):
                comunes = fams[i] & fams[j]
                assert len(comunes) <= 1, (s, sem.dias[i].numero, sem.dias[j].numero, comunes)


def test_el_dia_aerobico_no_alterna_siempre_los_mismos_dos():
    aerobico = _ciclo()["D_CAPACIDAD_AEROBICA"]
    assert len({cb.id for cb in aerobico.values()}) >= 5, [cb.id for cb in aerobico.values()]


def test_dia_de_sumo_activa_gluteo_o_lumbar_todo_el_ciclo():
    s = _sel()
    b = _builder()
    for semana in range(1, 9):
        for dias in (3, 4, 5):
            for d in b.construir_semana(ATLETA, semana, dias_disponibles=dias).dias:
                if any("Sumo" in ej.nombre for ej in d.musculacion):
                    activa = set(s.por_id(d.core_block.id).activa)
                    assert {"gluteo", "lumbar"} & activa, (semana, dias, d.core_block.id)


def test_ciclo_completo_sin_repetir_en_la_semana():
    b = _builder()
    for semana in range(1, 9):
        for dias in (3, 4, 5):
            sem = b.construir_semana(ATLETA, semana, dias_disponibles=dias)
            ids = [d.core_block.id for d in sem.dias]
            assert len(ids) == len(set(ids)), (semana, dias, ids)
            for d in sem.dias:
                assert d.core_block.ejercicios, (semana, dias, d.numero)


def test_fases_en_el_ciclo_vigente():
    b = _builder()
    s6 = b.construir_semana(ATLETA, 6, dias_disponibles=5)        # Pico de Fuerza
    assert {d.core_block.fase for d in s6.dias} == {"pico"}
    s7 = b.construir_semana(ATLETA, 7, dias_disponibles=5)        # TOMA DE MARCAS
    assert {d.core_block.fase for d in s7.dias} == {"test"}
    s8 = b.construir_semana(ATLETA, 8, dias_disponibles=5)        # Liviana + test BS
    fases = {d.numero: d.core_block.fase for d in s8.dias}
    assert fases[3] == "test", fases                                 # Día C: test de Back Squat
    assert all(f == "descarga" for n, f in fases.items() if n != 3), fases


def test_semana_reproducible():
    a = _builder().construir_semana(ATLETA, 4, dias_disponibles=5, seed=400)
    b = _builder().construir_semana(ATLETA, 4, dias_disponibles=5, seed=1)
    assert [d.core_block.to_lines() for d in a.dias] == [d.core_block.to_lines() for d in b.dias]


def test_ciclos_anteriores_siguen_armando():
    for ciclo in ("ciclo_2026_08", "ciclo_2026_10"):
        b = _builder(ciclo)
        for semana in range(1, 9):
            sem = b.construir_semana(ATLETA, semana, dias_disponibles=5)
            assert all(d.core_block.ejercicios for d in sem.dias), (ciclo, semana)


if __name__ == "__main__":
    tests = [
        test_biblioteca_carga,
        test_ids_unicos,
        test_todo_bloque_es_valido,
        test_contextos_y_fases_conocidos,
        test_reglas_del_yaml,
        test_rounds_llevan_dosis_en_cada_linea,
        test_tabata_dos_lineas_sin_dosis,
        test_hay_ejercicios_por_tiempo,
        test_unilaterales_con_los_dos_lados,
        test_ninguna_linea_se_combina_en_el_excel,
        test_bisagra_y_sentadilla_activan_gluteo_o_lumbar,
        test_cada_contexto_tiene_bloques_en_fase_normal,
        test_dia_a_tiene_opciones_de_t2b_en_cada_fase,
        test_estan_los_bloques_nuevos,
        test_yaml_roto_falla_con_mensaje_claro,
        test_bisagra_sin_gluteo_ni_lumbar_falla,
        test_familia_ignora_dosis_lado_y_sinonimos,
        test_toda_linea_tiene_familia_conocida,
        test_seleccion_reproducible,
        test_rota_semana_a_semana,
        test_no_repite_bloque_en_la_semana,
        test_descarga_usa_bloques_de_descarga,
        test_fase_sin_bloques_usa_los_normales,
        test_forzar_bloque_por_id,
        test_aerobico_sale_como_estabilidad,
        test_candidatos_con_requisito,
        test_regla_de_semanas_seguidas_con_biblioteca_chica,
        test_con_un_solo_bloque_no_se_rompe,
        test_contexto_sale_del_contenido_y_no_del_tipo,
        test_requisitos_del_dia,
        test_fase_del_dia,
        test_contextos_en_la_semana_de_5_dias,
        test_contextos_en_semanas_de_4_y_3_dias,
        test_dia_con_t2b_lleva_hollow_lsit_o_half_t2b,
        test_las_tres_de_t2b_rotan_en_el_ciclo,
        test_ningun_ejercicio_mas_de_3_semanas_seguidas_en_el_mismo_dia,
        test_regla_de_semanas_seguidas_en_ciclos_anteriores,
        test_dias_de_la_misma_semana_casi_no_comparten_ejercicios,
        test_el_dia_aerobico_no_alterna_siempre_los_mismos_dos,
        test_dia_de_sumo_activa_gluteo_o_lumbar_todo_el_ciclo,
        test_ciclo_completo_sin_repetir_en_la_semana,
        test_fases_en_el_ciclo_vigente,
        test_semana_reproducible,
        test_ciclos_anteriores_siguen_armando,
    ]

    print("🧪 Corriendo tests del selector de core...\n")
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
