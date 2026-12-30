"""
Tests del Bloque 1 · Base híbrida de Lucas (carril data-driven).
Corré:  python tests/test_bloque_lucas_b1.py
"""

import re
import sys
import os
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.bloque_builder import BloqueBuilder
from src.bloque_exporter import BloqueExporter

NOMBRE = "lucas_b1"
SEMANAS = range(1, 5)
VARIANTES = (3, 4)
DIAS_DE_PESAS = ("INFERIOR A", "SUPERIOR A", "FULL BODY B")

# Cargas de partida de S2 (seguimiento del 8/12): +5 kg en los tres básicos, lo demás según el
# RIR que contó Lucas, y liviano en lo que le marcó la lumbar. Lucas ajusta según el RIR.
CARGAS_S2 = {
    ("INFERIOR A", "Sentadilla con barra"): "arrancá con 95 kg",
    ("INFERIOR A", "Búlgara"): "arrancá con 12 kg por mancuerna",
    ("INFERIOR A", "Step-up"): "arrancá con 10 kg",
    ("SUPERIOR A", "Jalón"): "arrancá con 60 kg",
    ("SUPERIOR A", "Remo con pecho apoyado"): "arrancá con 17,5 kg por mancuerna",
    ("SUPERIOR A", "Press de piso"): "arrancá con 20 kg por mancuerna",
    ("FULL BODY B", "Peso muerto rumano"): "arrancá con 65 kg",
    ("FULL BODY B", "Hip thrust"): "arrancá con 17,5 kg por lado",
    ("FULL BODY B", "Goblet"): "arrancá con 20 kg",
    ("FULL BODY B", "Remo con mancuerna"): "arrancá con 17,5 kg",
}

# Cargas de partida de S3 (seguimiento de S2, 15/12): suben las que Lucas hizo con RIR 3 o "liviano",
# se repiten las que quedaron en RIR 2 o junto al límite del hombro.
CARGAS_S3 = {
    ("INFERIOR A", "Sentadilla con barra"): "arrancá con 90 kg",
    ("INFERIOR A", "Búlgara"): "arrancá con 12,5 kg por mancuerna",
    ("INFERIOR A", "Step-up"): "arrancá con 10 kg",
    ("SUPERIOR A", "Jalón"): "arrancá con 65 kg",
    ("SUPERIOR A", "Remo con pecho apoyado"): "arrancá con 20 kg por mancuerna",
    ("SUPERIOR A", "Press de piso"): "arrancá con 20 kg por mancuerna",
    ("FULL BODY B", "Peso muerto rumano"): "arrancá con 75 kg",
    ("FULL BODY B", "Hip thrust"): "arrancá con 20 kg por lado",
    ("FULL BODY B", "Goblet"): "arrancá con 22,5 kg",
    ("FULL BODY B", "Remo con mancuerna"): "arrancá con 20 kg",
}
# (El landmine press salió del bloque en S4: ya no está en ninguna semana re-renderizada.
#  El press plano pasó a press de piso con mancuernas en todas las semanas.)

# Cargas de partida de S4 (seguimiento de S3, 21/12): sentadilla 100 kg (Lucas hizo 100 × 8 RIR 1),
# step-up 12,5 kg (con el cajón de 30-40 cm). Superior y Full body: "cumplió todo con RIR 2" sin reps,
# así que repiten la carga.
CARGAS_S4 = {
    ("INFERIOR A", "Sentadilla con barra"): "arrancá con 100 kg",
    ("INFERIOR A", "Búlgara"): "arrancá con 12,5 kg por mancuerna",
    ("INFERIOR A", "Step-up"): "arrancá con 12,5 kg",
    ("SUPERIOR A", "Jalón"): "arrancá con 65 kg",
    ("SUPERIOR A", "Remo con pecho apoyado"): "arrancá con 20 kg por mancuerna",
    ("SUPERIOR A", "Press de piso"): "arrancá con 20 kg por mancuerna",
    ("FULL BODY B", "Peso muerto rumano"): "arrancá con 75 kg",
    ("FULL BODY B", "Hip thrust"): "arrancá con 20 kg por lado",
    ("FULL BODY B", "Goblet"): "arrancá con 22,5 kg",
    ("FULL BODY B", "Remo con mancuerna"): "arrancá con 20 kg",
    ("FULL BODY B", "Remo sentado en máquina"): "arrancá con 10 kg por lado",
}


def _todas_las_lineas(semana):
    lineas = []
    for dia in semana.dias:
        for _, ls in dia.bloques:
            lineas += ls
    return lineas


def _lineas_dia(semana, titulo):
    dia = [d for d in semana.dias if d.titulo == titulo][0]
    return [l for _, ls in dia.bloques for l in ls]


def _linea(semana, titulo, prefijo):
    """La única línea del día `titulo` que empieza con `prefijo`."""
    encontradas = [l for l in _lineas_dia(semana, titulo) if l.startswith(prefijo)]
    assert len(encontradas) == 1, f"{titulo}: esperaba 1 línea '{prefijo}', hay {len(encontradas)}"
    return encontradas[0]


def _indice(lineas, prefijo):
    encontrados = [i for i, l in enumerate(lineas) if l.startswith(prefijo)]
    assert len(encontrados) == 1, f"esperaba 1 línea '{prefijo}', hay {len(encontrados)}"
    return encontrados[0]


def _todas_las_semanas():
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    for n in VARIANTES:
        for s in SEMANAS:
            yield n, s, b.construir_semana(s, dias=n)


def test_carga_metadatos():
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    assert b.program.atleta == "Lucas"
    assert b.total_semanas == 4
    assert b.program.semana_deload == 0          # sin descarga: re-test al final
    assert b.dias_disponibles == [3, 4]
    assert b.program.variante_default == 4


def test_variantes_de_dias():
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    esperado = {
        3: ["INFERIOR A", "SUPERIOR A", "FULL BODY B"],
        4: ["INFERIOR A", "SUPERIOR A", "PUENTE", "FULL BODY B"],
    }
    for n, titulos in esperado.items():
        for s in SEMANAS:
            assert [d.titulo for d in b.construir_semana(s, dias=n).dias] == titulos


def test_variante_invalida():
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    for malo in (2, 5):
        try:
            b.construir_semana(1, dias=malo)
            assert False, f"dias={malo} debería fallar"
        except ValueError:
            pass


def test_ningun_dia_vacio():
    for n, s, semana in _todas_las_semanas():
        for dia in semana.dias:
            assert dia.bloques, f"{n}d · S{s}: {dia.titulo} vacío"


def test_calentamiento_de_hombro_en_cada_dia_de_pesas():
    for n, s, semana in _todas_las_semanas():
        for dia in semana.dias:
            if dia.titulo not in DIAS_DE_PESAS:
                continue
            header, lineas = dia.bloques[0]
            assert header.startswith("CALENTAMIENTO"), f"{n}d · S{s}: {dia.titulo} no arranca calentando"
            assert any(l.startswith("Rotación externa con banda") for l in lineas), \
                f"{n}d · S{s}: {dia.titulo} sin manguito en el calentamiento"


def test_movilidad_de_cadera_al_inicio_del_inferior():
    """5 min de cadera (psoas, figura 4, 90/90) justo después de la bici y antes del hombro; solo en el Inferior."""
    orden = ("Bici o remo suave", "Psoas en media rodilla — 2×30s/lado",
             "Figura 4 acostado — 2×30s/lado", "90/90 con rotaciones — 8/lado",
             "Rotación externa con banda")
    for n, s, semana in _todas_las_semanas():
        inferior = [d for d in semana.dias if d.titulo == "INFERIOR A"][0]
        assert "cadera" in inferior.bloques[0][0], f"{n}d · S{s}: el calentamiento no dice cadera"
        lineas = _lineas_dia(semana, "INFERIOR A")
        idx = [_indice(lineas, p) for p in orden]
        assert idx == list(range(idx[0], idx[0] + len(orden))), f"{n}d · S{s}: la movilidad no está al inicio -> {idx}"
        assert idx[0] == 0, f"{n}d · S{s}: el calentamiento no arranca con la bici"
        for titulo in ("SUPERIOR A", "FULL BODY B"):
            assert not any(l.startswith(("Psoas", "Figura 4", "90/90")) for l in _lineas_dia(semana, titulo)), \
                f"{n}d · S{s}: {titulo} con movilidad de cadera"


def test_no_hay_gestos_prohibidos_por_hombro():
    """Nada de barra en el empuje, fondos, flexiones, curl inclinado, olímpicos ni overhead en metcons."""
    prohibidos = ("press banca", "banca plana", "press militar", "fondos", "flexiones",
                  "curl inclinado", "clean", "snatch", "jerk", "push press", "thruster",
                  "wall ball", "burpee", "kipping")
    for n, s, semana in _todas_las_semanas():
        texto = " ".join(_todas_las_lineas(semana)).lower()
        for p in prohibidos:
            assert p not in texto, f"{n}d · S{s}: aparece '{p}'"


def test_un_solo_empuje_press_de_piso_con_mancuernas():
    """Desde S4 el único empuje es el press de piso con mancuernas (el press plano le dolía, el de piso no).
    El press francés es tríceps, no cuenta como empuje. Sin barra libre, máquina de pecho ni landmine."""
    for n, s, semana in _todas_las_semanas():
        empujes = [l for l in _todas_las_lineas(semana)
                   if l.lower().startswith(("press", "landmine")) and not l.startswith("Press francés")]
        assert len(empujes) == 1, f"{n}d · S{s}: esperaba 1 empuje, hay {len(empujes)} -> {empujes}"
        assert empujes[0].startswith("Press de piso con mancuernas"), f"{n}d · S{s}: {empujes[0]}"


def test_el_remo_en_maquina_reemplaza_al_landmine():
    """Desde S4 (21/12) el landmine sale de forma preventiva: la superserie 4 del Full body es
    remo sentado en máquina de discos (a dos manos, agarre neutro) → curl en polea baja."""
    for n, s, semana in _todas_las_semanas():
        texto = " ".join(_todas_las_lineas(semana)).lower()
        assert "militar" not in texto, f"{n}d · S{s}: sigue el press militar"
        assert "landmine" not in texto, f"{n}d · S{s}: sigue el landmine"
        full = dict([d for d in semana.dias if d.titulo == "FULL BODY B"][0].bloques)
        assert not any(h.startswith("4 · HOMBRO") for h in full), f"{n}d · S{s}: quedó el header de hombro"
        superserie, remo, curl = full["4 · ESPALDA + BÍCEPS"]
        assert superserie == "Superserie · desc 1:15", f"{n}d · S{s}: {superserie}"
        assert remo.startswith("Remo sentado en máquina de discos, agarre neutro"), f"{n}d · S{s}: {remo}"
        assert curl.startswith("Curl en polea baja"), f"{n}d · S{s}: {curl}"
        assert not any(l.startswith("Elevación lateral") for l in _lineas_dia(semana, "FULL BODY B")), \
            f"{n}d · S{s}: el Full body volvió a la elevación lateral"


def test_el_hombro_se_registra_en_superior_y_full():
    for n, s, semana in _todas_las_semanas():
        piso = _linea(semana, "SUPERIOR A", "Press de piso con mancuernas")
        assert "si el hombro pasa de 3/10" in piso, piso
        for titulo in ("SUPERIOR A", "FULL BODY B"):
            assert any("dolor de hombro (0-10)" in l and "metcon" in l for l in _lineas_dia(semana, titulo)), \
                f"{n}d · S{s}: {titulo} no pide el dolor de hombro del metcon"


def test_s1_es_calibracion_a_rir_3():
    for n, s, semana in _todas_las_semanas():
        if s != 1:
            continue
        series = [l for l in _todas_las_lineas(semana) if "RIR" in l and "×" in l]
        assert series, f"{n}d · S1 sin series con RIR"
        for l in series:
            assert "RIR 3" in l, f"{n}d · S1: {l}"


def test_rir_basicos_2_aislamiento_1_nunca_al_fallo():
    """S2: RIR 2 en todo, salvo lo liviano por la lumbar (búlgara, step-up): RIR 3 ·
    S3-S4: básicos RIR 2, aislamiento RIR 1, salvo el press francés (nuevo en S4): RIR 2 · nunca RIR 0."""
    basicos = ("Sentadilla con barra", "Búlgara", "Step-up", "Peso muerto rumano", "Hip thrust",
               "Goblet", "Jalón", "Remo", "Press de piso")
    aislamiento = ("Extensión de cuádriceps", "Curl femoral", "Curl predicador", "Curl martillo",
                   "Tríceps pushdown", "Elevación lateral", "Press francés", "Curl en polea baja")
    rir_3_en_s2 = ("Búlgara", "Step-up")
    for n, s, semana in _todas_las_semanas():
        for l in _todas_las_lineas(semana):
            assert "RIR 0" not in l, f"{n}d · S{s}: {l}"
            if "RIR" not in l:
                continue
            if l.startswith(basicos):
                esperado = "RIR 3" if s == 1 or (s == 2 and l.startswith(rir_3_en_s2)) else "RIR 2"
            elif l.startswith(aislamiento):
                esperado = {1: "RIR 3", 2: "RIR 2"}.get(s, "RIR 1")
                if s == 4 and l.startswith("Press francés"):
                    esperado = "RIR 2"
            else:
                assert False, f"{n}d · S{s}: ejercicio sin clasificar -> {l}"
            assert esperado in l, f"{n}d · S{s}: esperaba {esperado} -> {l}"


def test_s2_trae_la_carga_de_partida_en_cada_linea():
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    for n in VARIANTES:
        semana = b.construir_semana(2, dias=n)
        for (titulo, prefijo), esperado in CARGAS_S2.items():
            linea = _linea(semana, titulo, prefijo)
            assert esperado in linea, f"{n}d · {titulo}: '{prefijo}' sin '{esperado}' -> {linea}"


def test_s3_trae_la_carga_de_partida_en_cada_linea():
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    for n in VARIANTES:
        semana = b.construir_semana(3, dias=n)
        for (titulo, prefijo), esperado in CARGAS_S3.items():
            linea = _linea(semana, titulo, prefijo)
            assert esperado in linea, f"{n}d · {titulo}: '{prefijo}' sin '{esperado}' -> {linea}"


def test_s3_no_baja_las_cargas_de_lo_que_hizo_lucas_en_s2():
    """Doble progresión: las cargas de S3 son iguales o mayores a las de S2 (en kg, por línea)."""
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    for n in VARIANTES:
        s2, s3 = b.construir_semana(2, dias=n), b.construir_semana(3, dias=n)
        for (titulo, prefijo) in CARGAS_S3:
            kg2 = [float(x.replace(",", ".")) for x in re.findall(r"arrancá con ([\d,]+) kg", _linea(s2, titulo, prefijo))]
            kg3 = [float(x.replace(",", ".")) for x in re.findall(r"arrancá con ([\d,]+) kg", _linea(s3, titulo, prefijo))]
            assert kg2 and kg3, f"{n}d · {titulo}: {prefijo} sin kg en S2 o S3"
            # la sentadilla de S2 pedía 95 kg y Lucas usó 90: S3 repite lo que hizo
            piso = 90.0 if prefijo == "Sentadilla con barra" else kg2[0] - (0.5 if prefijo == "Búlgara" else 0.0)
            assert kg3[0] >= piso, f"{n}d · {titulo}: {prefijo} baja de {piso} a {kg3[0]}"


def test_s4_trae_la_carga_de_partida_en_cada_linea():
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    for n in VARIANTES:
        semana = b.construir_semana(4, dias=n)
        for (titulo, prefijo), esperado in CARGAS_S4.items():
            linea = _linea(semana, titulo, prefijo)
            assert esperado in linea, f"{n}d · {titulo}: '{prefijo}' sin '{esperado}' -> {linea}"


def test_s4_no_baja_las_cargas_de_s3():
    """Lucas cumplió S3 con RIR 2: S4 no baja ninguna carga; la sentadilla y el step-up suben."""
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    kg = lambda l: [float(x.replace(",", ".")) for x in re.findall(r"arrancá con ([\d,]+) kg", l)]
    for n in VARIANTES:
        s3, s4 = b.construir_semana(3, dias=n), b.construir_semana(4, dias=n)
        for (titulo, prefijo) in CARGAS_S3:
            k3, k4 = kg(_linea(s3, titulo, prefijo)), kg(_linea(s4, titulo, prefijo))
            assert k3 and k4 and k4[0] >= k3[0], f"{n}d · {titulo}: {prefijo} {k3} -> {k4}"
        for prefijo, minimo in (("Sentadilla con barra", 100.0), ("Step-up", 12.5)):
            assert kg(_linea(s4, "INFERIOR A", prefijo))[0] >= minimo, f"{n}d · {prefijo} no sube"


def test_el_cajon_nunca_pasa_de_40_cm_y_desde_s2_es_de_30_a_40():
    for n, s, semana in _todas_las_semanas():
        step = _linea(semana, "INFERIOR A", "Step-up lateral")
        alturas = [int(x) for x in re.findall(r"(\d+) cm", step)]
        assert alturas and max(alturas) <= 40, f"{n}d · S{s}: {step}"
        if s >= 2:
            assert "30-40 cm" in step, f"{n}d · S{s}: {step}"


def test_el_dolor_lumbar_se_registra_en_inferior_y_full():
    """Es un registro (0-10) para decidir en el seguimiento: el bloque no trae regla de corte lumbar."""
    for n, s, semana in _todas_las_semanas():
        for titulo in ("INFERIOR A", "FULL BODY B"):
            registro = [l for l in _lineas_dia(semana, titulo) if "dolor lumbar (0-10)" in l]
            assert len(registro) == 1, f"{n}d · S{s}: {titulo} no registra el dolor lumbar"


def test_sustituciones_pedidas_por_luciano():
    """Gemelos → step-up lateral · laterales → polea baja cruzada ·
    predicador → barra W en el banco inclinado · prensa → goblet con talones sobre un disco ·
    press de pecho en máquina → curl martillo · press militar → landmine press → (S4) remo en máquina ·
    hip thrust con barra → en máquina · elevación lateral del Full body → curl en polea baja ·
    (S4) press plano → press de piso · (S4) face pull con banda → press francés con mancuernas."""
    estan = ("Step-up lateral (cajón · db)", "Press francés con mancuernas",
             "Elevación lateral cruzada en polea baja", "Curl predicador con barra W",
             "Goblet squat con talones sobre un disco", "Curl martillo",
             "Remo sentado en máquina de discos, agarre neutro", "Hip thrust en máquina",
             "Curl en polea baja", "Press de piso con mancuernas")
    for n, s, semana in _todas_las_semanas():
        texto = " ".join(_todas_las_lineas(semana))
        for e in estan:
            assert e in texto, f"{n}d · S{s}: falta '{e}'"
        for no in ("Gemelos", "gemelos", "Prensa", "prensa", "Press militar", "press militar",
                   "Press de pecho en máquina", "press de pecho en máquina", "Landmine", "landmine",
                   "Face pull", "face pull", "Press plano", "press plano"):
            assert no not in texto, f"{n}d · S{s}: aparece '{no}'"


def test_un_metcon_martes_y_jueves_y_ninguno_en_lunes_ni_puente():
    for n, s, semana in _todas_las_semanas():
        for dia in semana.dias:
            metcons = [h for h, _ in dia.bloques if h.startswith("METCON")]
            esperado = 1 if dia.titulo in ("SUPERIOR A", "FULL BODY B") else 0
            assert len(metcons) == esperado, f"{n}d · S{s}: {dia.titulo} tiene {len(metcons)} metcons"


def test_puente_es_zona_2_de_40_min():
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    for s in SEMANAS:
        assert _linea(b.construir_semana(s, dias=4), "PUENTE", "Bici o remo").startswith("Bici o remo — 40 min")


def test_semana_de_3_dias_es_la_de_4_sin_puente_ni_zona_2_extra():
    """Los mismos días de pesas, línea por línea: no se suma cardio continuo a Superior ni a Full body."""
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    for s in SEMANAS:
        de4, de3 = b.construir_semana(s, dias=4), b.construir_semana(s, dias=3)
        for titulo in DIAS_DE_PESAS:
            assert _lineas_dia(de3, titulo) == _lineas_dia(de4, titulo), f"S{s}: {titulo} difiere entre 3 y 4 días"
        assert any(l.startswith("Bici o remo — 25 min") for l in _lineas_dia(de3, "INFERIOR A")), \
            f"S{s}: el Inferior perdió sus 25 min de Zona 2"
        for titulo in ("SUPERIOR A", "FULL BODY B"):
            assert not any(l.startswith("Bici o remo —") for l in _lineas_dia(de3, titulo)), \
                f"S{s}: {titulo} con Zona 2 extra"


def test_exporta_excel_para_cada_variante():
    b = BloqueBuilder(nombre_bloque=NOMBRE)
    with tempfile.TemporaryDirectory() as tmp:
        exp = BloqueExporter(output_dir=tmp, tema=b.program.tema)
        for n in VARIANTES:
            for s in SEMANAS:
                ruta = exp.exportar_semana(b.construir_semana(s, dias=n), f"prueba_S{s}_{n}dias")
                assert os.path.exists(ruta), ruta


def test_convive_con_los_otros_bloques():
    for clave in ("reconstruccion", "recomposicion", "recomposicion_b2"):
        assert BloqueBuilder(nombre_bloque=clave).total_semanas >= 1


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
