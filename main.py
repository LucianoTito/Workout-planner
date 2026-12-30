#!/usr/bin/env python3
"""
🏋️ Planificador de Entrenamiento — CLI
Genera semanas de entrenamiento con progresiones automáticas.
"""

import re
import sys
import math
import shutil
import tempfile
import yaml
from datetime import datetime
from functools import partial
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.markup import escape
from rich import box

from src.models import Atleta, Wod
from src.week_builder import WeekBuilder
from src.excel_exporter import ExcelExporter
from src.rm_calculator import reporte_pesos
from src.bloque_builder import BloqueBuilder
from src.bloque_exporter import BloqueExporter
from src.planes import (
    MACROCICLO, MESOCICLO, SEMANAS_MESOCICLO, Plan, cargas_por_semana, listar_planes, rm_estimado,
)
from src.videos import BibliotecaVideos
from src.wod_selector import SemanaDeWods, WodSelector, lunes_de


console = Console(highlight=False)


# ── Paleta de color (C3 · Dorado profundo) ───────────────────────────
# Un solo lugar para cambiar tonos: editá acá y afecta todo el CLI.
PAL = {
    "border":  "#b8860b",        # bordes de paneles / reglas
    "title":   "bold #cba135",   # títulos de paneles
    "num":     "bold #d9b74a",   # números de opción / semana
    "section": "bold #b8860b",   # encabezados de tabla y de sección
    "ok":      "#8fbf6f",        # éxito
    "danger":  "bold #a8432f",   # errores / TEST
    "accent":  "bold #c79a2e",   # días, avisos, énfasis
    "prompt":  "#c79a2e",        # flecha de los prompts
}


# ── Helpers de presentación ──────────────────────────────────────────
def say(msg="", style=None):
    """Imprime texto literal (sin parsear markup), con estilo opcional a toda la línea."""
    console.print(msg, style=style, markup=False, soft_wrap=True)


def ask(msg=""):
    """Prompt con flecha dorada; el texto del mensaje se escapa para no romper por corchetes."""
    return console.input(f"  [{PAL['prompt']}]→[/] " + escape(msg))


def ok(msg):
    say(msg, style=PAL["ok"])


def err(msg):
    say(msg, style=PAL["danger"])


def info(msg):
    say(msg, style="dim")


def warn(msg):
    say(msg, style=PAL["accent"])


def head(msg):
    say(msg, style=PAL["section"])


def sep(titulo=""):
    console.rule(f"[{PAL['title']}]{escape(titulo)}[/]" if titulo else "", style=PAL["border"])


# ── Preguntas ────────────────────────────────────────────────────────
# Toda pregunta nueva va con estas funciones: si la respuesta no sirve se pregunta
# de nuevo, y con "v" se vuelve a la pregunta anterior.
class Volver(Exception):
    """Escribieron "v": hay que hacer de nuevo la pregunta anterior."""


def leer_respuesta(msg: str = "") -> str:
    """Lee una respuesta. Con "v" levanta Volver."""
    leer_respuesta.veces += 1
    resp = ask(msg).strip()
    if resp.lower() == "v":
        raise Volver
    return resp


leer_respuesta.veces = 0     # para que por_pasos sepa qué pasos preguntaron algo


def preguntar(msg: str, opciones: str, convertir, error: str, default: str = ""):
    """
    Pregunta hasta que la respuesta sirva. `convertir` la pasa al valor que se devuelve,
    o a None si no sirve. Enter vale `default`; sin default hay que contestar algo.
    """
    marca = f" [{default}]" if default else ""
    while True:
        valor = convertir(leer_respuesta(f"{msg} ({opciones} · v volver){marca}: ") or default)
        if valor is not None:
            return valor
        err(f"  ❌ {error}")


def pedir_numero(msg: str, validos, default: int | None = None) -> int:
    """Uno de los números de `validos` (una lista o un range)."""
    numeros = {str(n): n for n in validos}
    seguidos = max(validos) - min(validos) + 1 == len(numeros)
    rango = f"{min(validos)}-{max(validos)}" if seguidos else "/".join(numeros)
    return preguntar(msg, rango, lambda resp: numeros.get(resp.lstrip("0")),
                     f"Opción inválida ({rango})", str(default or ""))


SI_O_NO = {"s": True, "si": True, "sí": True, "n": False, "no": False}


def dice_que_si(msg: str, default: str = "s") -> bool:
    """Pregunta de sí o no. Enter es sí, salvo con default="": ahí hay que contestar."""
    return preguntar(msg, "s/n", lambda resp: SI_O_NO.get(resp.lower()), "Respondé s o n", default)


def confirmar(msg: str = "¿Confirmar?", default: str = "s") -> None:
    """Con "n" se vuelve a la pregunta anterior, igual que con "v"."""
    if not dice_que_si(msg, default):
        raise Volver


def por_pasos(*pasos) -> list:
    """
    Corre los pasos en orden y devuelve lo que devolvió cada uno. Cada paso recibe lo
    de los anteriores. Si en uno eligen volver, se repite el último que haya preguntado
    algo; si no hay ninguno, el Volver sigue hacia arriba (al final, hasta el menú).
    """
    respuestas, preguntaron = [], []
    while len(respuestas) < len(pasos):
        i, antes = len(respuestas), leer_respuesta.veces
        try:
            respuestas.append(pasos[i](*respuestas))
        except Volver:
            if not preguntaron:
                raise
            del respuestas[preguntaron.pop():]
        else:
            if leer_respuesta.veces > antes:
                preguntaron.append(i)
    return respuestas


MESES_ES = [
    "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio",
    "Julio", "Agosto", "Setiembre", "Octubre", "Noviembre", "Diciembre",
]
DIAS_ES = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
DIAS_LEJOS = 60         # una fecha a más días que estos de hoy puede ser un error de tipeo


def nombre_pestana_desde_fecha(fecha_str: str) -> str:
    """
    Convierte 'dd/mm/aaaa' en 'Mes - Semana N'.
    N = techo(día / 7): días 1-7→1, 8-14→2, 15-21→3, 22-28→4, 29-31→5.
    El mes sale de la propia fecha.
    """
    d = datetime.strptime(fecha_str, "%d/%m/%Y")
    mes = MESES_ES[d.month - 1]
    semana_mes = math.ceil(d.day / 7)
    return f"{mes} - Semana {semana_mes}"


def pedir_fecha() -> str:
    """La fecha de inicio, siempre como dd/mm/aaaa. Si queda lejos de hoy, pide confirmarla."""
    def leer(resp):
        try:
            return datetime.strptime(re.sub(r"[-.]", "/", resp), "%d/%m/%Y").strftime("%d/%m/%Y")
        except ValueError:
            return None

    def confirmar_si_esta_lejos(fecha):
        dias = (datetime.strptime(fecha, "%d/%m/%Y").date() - datetime.now().date()).days
        if abs(dias) > DIAS_LEJOS:
            warn(f"  ⚠️  El {fecha} {'es dentro de' if dias > 0 else 'fue hace'} {abs(dias)} días")
            confirmar("¿Es esa la fecha?", default="")

    fecha, _ = por_pasos(
        lambda: preguntar("Fecha de inicio", "dd/mm/aaaa", leer,
                          "Fecha inválida. Formato dd/mm/aaaa (ej. 31/08/2026)"),
        confirmar_si_esta_lejos,
    )
    return fecha


def leer_nombre_pestana(resp: str) -> str | None:
    """Un "no" o una sola letra son una respuesta de apuro, no el nombre de una pestaña."""
    return None if len(resp) == 1 or resp.lower() in SI_O_NO else resp


def confirmar_nombre_pestana(fecha: str) -> str:
    """Sugiere el nombre de la pestaña y permite confirmarlo o corregirlo (Ruta 1)."""
    sugerido = nombre_pestana_desde_fecha(fecha)
    console.print(f"\n  🏷️  Pestaña sugerida: [{PAL['title']}]{escape(sugerido)}[/]")
    return preguntar(
        "Nombre de la pestaña", "Enter usa la sugerida, o escribí otro",
        lambda resp: sugerido if not resp or SI_O_NO.get(resp.lower()) else leer_nombre_pestana(resp),
        "Escribí el nombre completo, o Enter para usar la sugerida")


def cargar_atleta(nombre_archivo: str) -> Atleta:
    """Carga un perfil de atleta desde YAML."""
    ruta = Path("config/atletas") / f"{nombre_archivo}.yaml"
    if not ruta.exists():
        err(f"  ❌ No encontré el archivo {ruta}")
        sys.exit(1)

    with open(ruta, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    return Atleta(
        nombre=data["nombre"],
        rm=data.get("rm", {}),
        crucero_rpm=data.get("crucero_rpm", 0),
        ultimo_testeo=data.get("ultimo_testeo", ""),
        notas=data.get("notas", ""),
        marcas=data.get("marcas") or [],
    )


def listar_atletas() -> list[str]:
    """Los perfiles de config/atletas/, por orden alfabético del nombre."""
    archivos = [f.stem for f in Path("config/atletas").glob("*.yaml")]
    return sorted(archivos, key=lambda archivo: cargar_atleta(archivo).nombre)


def unica_opcion(etiqueta: str, valor) -> None:
    """Avisa qué quedó elegido cuando no había nada que preguntar."""
    console.print(f"  [{PAL['ok']}]✅ {etiqueta}:[/] [bold]{escape(str(valor))}[/]")


def elegir(titulo: str, columnas: list[str], filas: list[list[str]], default: int | None = None) -> int:
    """
    Muestra una tabla numerada y devuelve el índice elegido. Si hay una sola fila, no
    pregunta. Con `default` (1, 2...), Enter elige esa fila.
    """
    if len(filas) == 1:
        unica_opcion(columnas[0], filas[0][0])
        return 0
    head(f"\n  {titulo}")
    tabla = Table(box=box.ROUNDED, header_style=PAL["section"], padding=(0, 1))
    tabla.add_column("#", justify="center", style=PAL["num"])
    for i, columna in enumerate(columnas):
        tabla.add_column(columna, style="dim" if i else "white")
    for i, fila in enumerate(filas, 1):
        tabla.add_row(str(i), *(escape(celda) for celda in fila))
    console.print(tabla)
    return pedir_numero("Elegí", range(1, len(filas) + 1), default) - 1


def en_semanas(n: int) -> str:
    return "1 semana" if n == 1 else f"{n} semanas"


def todos_los_planes() -> list[Plan]:
    return listar_planes(al_saltear=lambda archivo, e: warn(
        f"  ⚠️  Saltée {archivo}: tiene un error ({e.__class__.__name__})"))


def elegir_plan(planes: list[Plan]) -> Plan:
    """Del más nuevo al más viejo; Enter elige el más nuevo."""
    filas = [[p.nombre, f"{p.inicio:%d/%m/%Y}" if p.inicio else "—", str(p.semanas)] for p in planes]
    return planes[elegir("🗂️  ¿Qué plan?", ["Plan", "Inicio", "Sem."], filas, default=1)]


def elegir_plan_de(atleta: Atleta) -> Plan:
    """Uno de los planes de un atleta, de cualquier duración."""
    planes = [p for p in todos_los_planes() if p.atleta == atleta.nombre]
    if not planes:
        err(f"  ❌ {atleta.nombre} no tiene planes cargados")
        raise Volver
    return elegir_plan(planes)


def mostrar_banner():
    console.print(Panel(
        f"[{PAL['title']}]🏋️  PLANIFICADOR DE ENTRENAMIENTO[/]\n[dim]Mesociclos y macrociclos[/]",
        box=box.ROUNDED, border_style=PAL["border"], padding=(0, 2)))


def menu_principal() -> str:
    """Menú principal del CLI. Devuelve el número elegido."""
    mostrar_banner()
    tabla = Table(box=box.SIMPLE_HEAD, header_style=PAL["section"], padding=(0, 1))
    tabla.add_column("#", justify="center", style=PAL["num"], no_wrap=True)
    tabla.add_column("Opción", style="white")
    tabla.add_row("1", "Generar semana de entrenamiento")
    tabla.add_row("2", "Ver plan completo (todas las semanas)")
    tabla.add_row("3", "Ver RM y pesos por semana")
    tabla.add_row("4", "Buscar el video de un ejercicio")
    tabla.add_row("5", f"[{PAL['danger']}]Salir[/]")
    console.print(tabla)
    say()
    while (opcion := ask("Opción (1-5): ").strip()) not in ("1", "2", "3", "4", "5"):
        err("  ❌ Opción inválida (1-5)")
    return opcion


def seleccionar_atleta() -> Atleta:
    """Deja elegir uno de los perfiles de config/atletas/."""
    atletas = [cargar_atleta(archivo) for archivo in listar_atletas()]
    return atletas[elegir("📋 ¿De quién?", ["Atleta"], [[a.nombre] for a in atletas])]


def flujo_generar():
    """Opción 1: mesociclo o macrociclo, de quién y qué plan. Después, el flujo de su motor."""
    planes = todos_los_planes()
    duracion = {MESOCICLO: f"{SEMANAS_MESOCICLO} semanas", MACROCICLO: f"más de {SEMANAS_MESOCICLO} semanas"}

    def elegir_tipo():
        tipos = [t for t in duracion if any(p.tipo == t for p in planes)]
        return tipos[elegir("🗓️  ¿Qué vas a generar?", ["Tipo", "Duración"], [[t, duracion[t]] for t in tipos])]

    def elegir_nombre(tipo):
        nombres = sorted({p.atleta for p in planes if p.tipo == tipo})
        return nombres[elegir("📋 ¿De quién?", ["Atleta"], [[n] for n in nombres])]

    por_pasos(
        elegir_tipo,
        elegir_nombre,
        lambda tipo, nombre: elegir_plan([p for p in planes if (p.tipo, p.atleta) == (tipo, nombre)]),
        lambda tipo, nombre, plan: generar(plan),
    )


def generar(plan: Plan):
    """Sigue con el flujo del motor que arma ese plan."""
    if not plan.es_ciclo:
        flujo_generar_bloque(plan)
        return
    perfiles = {a.nombre: a for a in map(cargar_atleta, listar_atletas())}
    if plan.atleta not in perfiles:
        err(f"  ❌ Falta el perfil de {plan.atleta} en config/atletas/")
        raise Volver
    flujo_generar_semana(perfiles[plan.atleta])


def flujo_generar_semana(atleta: Atleta):
    """Genera una semana del ciclo CrossFit."""
    # Mostrar RM actual
    head(f"\n  📊 RM actual de {atleta.nombre}:")
    for key, val in atleta.rm.items():
        if val > 0:
            nombre = key.replace("_", " ").title()
            say(f"    • {nombre}: {val} kg")
    say(f"    • RPM Crucero: {atleta.crucero_rpm}")

    builder = WeekBuilder()
    por_pasos(
        lambda: pedir_semana_ciclo(builder),
        lambda numero: pedir_dias_ciclo(),
        lambda numero, dias: pedir_fecha(),      # obligatoria: define el nombre de la pestaña
        partial(armar_semana_ciclo, builder, atleta),
    )


def pedir_semana_ciclo(builder: WeekBuilder) -> int:
    """Muestra las semanas del ciclo y pregunta cuál."""
    resumen = builder.loader.resumen_ciclo()
    head(f"\n  📅 {builder.nombre_ciclo} — {len(resumen)} semanas:")
    tabla = Table(box=box.SIMPLE, header_style=PAL["section"], padding=(0, 1))
    tabla.add_column("Sem", justify="center", style=PAL["num"])
    tabla.add_column("Fase", style="white")
    tabla.add_column("%RM", justify="right", style=PAL["ok"])
    for s in resumen:
        tabla.add_row(f"S{s['semana']}", s['fase'], f"{s['porcentaje_rm']}%")
    console.print(tabla)
    return pedir_numero("¿Qué semana del ciclo?", range(1, len(resumen) + 1))


REPARTO_DEL_CICLO = {
    4: ["Día 1: Tren Inferior + T2B",
        "Día 2: Fuerza Absoluta",
        "Día 3: Capacidad Aeróbica + Pacing",
        "Día 4: Gimnasia + C2B + Skills (HSW/C&J combinados)"],
    3: ["Día 1: Tren Inferior + T2B + Skills (HSW/C&J)",
        "Día 2: Fuerza Absoluta",
        "Día 3: Capacidad Aeróbica + Pacing + C2B"],
}


def pedir_dias_ciclo() -> int:
    """Cuántos días entrena. Con menos de 5 muestra cómo se reparten, para confirmar."""
    def confirmar_reparto(dias):
        if dias in REPARTO_DEL_CICLO:
            info(f"\n  ℹ️  Con {dias} días, la distribución será:")
            for linea in REPARTO_DEL_CICLO[dias]:
                say(f"    {linea}")
            confirmar()

    dias, _ = por_pasos(lambda: pedir_numero("¿Cuántos días de entrenamiento?", range(3, 6)), confirmar_reparto)
    return dias


def armar_semana_ciclo(builder: WeekBuilder, atleta: Atleta, numero: int, dias: int, fecha: str):
    """Construye la semana y sigue con los WODs, la vista previa y el Excel."""
    semana = builder.construir_semana(
        atleta=atleta,
        numero_semana=numero,
        dias_disponibles=dias,
        fecha_inicio=fecha,
        seed=numero * 100,      # Reproducible pero diferente cada semana
    )
    dia = DIAS_ES[datetime.strptime(fecha, "%d/%m/%Y").weekday()]
    console.print(f"\n  [{PAL['accent']}]⏳ Generando Semana {numero} ({escape(semana.fase)}) "
                  f"desde el {dia} {fecha}...[/]")

    wods = None

    def pedir_wods():
        nonlocal wods           # si volvés hasta acá, siguen los WODs que ya habías elegido
        wods = preparar_wods(semana, fecha, wods)
        return wods

    por_pasos(pedir_wods, partial(ver_semana_ciclo, semana, fecha))


def ver_semana_ciclo(semana, fecha: str, wods: SemanaDeWods | None):
    """La vista previa, donde se elige el WOD de cada día, y al final el Excel."""
    sep(f"SEMANA {semana.numero_semana} — {semana.fase}")
    nombre = f"S{semana.numero_semana}_{semana.atleta.nombre}_{fecha}".replace("/", "-")
    por_pasos(
        # Los que ya tienen WOD (el guardado) solo se muestran
        *[partial(ver_dia, dia, None if dia.wod else wods) for dia in semana.dias],
        # Drive y Excel son independientes; ver exportar_y_subir
        lambda *_: exportar_y_subir(
            semana,
            exporter_cls=ExcelExporter,
            nombre_archivo=nombre,
            fecha=fecha,
            atleta=semana.atleta.nombre,
            tema=None,                  # None = preguntar rosa/arena
            al_exportar=wods.guardar if wods else None,
        ),
    )


def ver_dia(dia, wods: SemanaDeWods | None, *_) -> None:
    """Todo lo que lleva un día. Con `wods`, además se elige el WOD ahí mismo."""
    console.print(f"\n  [{PAL['accent']}]📌 {escape(dia.titulo)}[/] "
                  f"[dim]│ {escape(dia.subtitulo)}[/]")
    say("  " + "·" * 48, style="dim")

    # Core
    cb = dia.core_block
    if cb and cb.ejercicios:
        head(f"  {cb.header}:")
        say(f"    {cb.formato_linea}")
        for ej in cb.ejercicios:
            say(f"    {ej.nombre}")

    # Skill
    if dia.skill_nombre:
        head(f"  {dia.skill_nombre}:")
        say(f"    {dia.skill_gimnastico}")

    # Musculación
    if dia.musculacion or dia.acompanantes:
        head("  MUSCULACIÓN:")
        for ej in dia.musculacion:
            say(f"    {ej.display}")
        for ej in dia.acompanantes:
            say(f"    {ej.display}")

    # Pliometría
    if dia.pliometria:
        p = dia.pliometria
        head("  PLIOMETRÍA:")
        if p.series > 0:
            say(f"    {p.ejercicio} {p.series}x{p.reps}")
            say(f"    Altura: {p.altura}")
        else:
            say(f"    {p.ejercicio} — {p.altura}")
        if p.foco:
            say(f"    Foco: {p.foco}")

    # Accesorios (batería)
    if dia.accesorios_lista:
        head("  ACCESORIOS:")
        for ej in dia.accesorios_lista:
            say(f"    {ej.display}")

    # C&J
    if dia.skill_cj:
        head("  SKILL C&J:")
        say(f"    {dia.skill_cj}")

    # C&J técnico (2º toque ligero, 2×/sem)
    if dia.skill_cj_tecnico:
        head("  SKILL C&J (TÉCNICO):")
        say(f"    {dia.skill_cj_tecnico}")

    # Pacing
    if dia.pacing:
        p = dia.pacing
        head(f"  PACING ({p.formato}):")
        say(f"    Min Impares: {p.bloque1}")
        say(f"    Min Pares: {p.bloque2}")
        say(f"    Métrica: {p.metrica}")

    if wods:
        elegir_wod(dia, wods)
    elif dia.wod:
        mostrar_wod(dia.wod)
    if not dia.wod:
        say("  WOD: [COMPLETAR MANUALMENTE]", style="dim")


# ── WODs ─────────────────────────────────────────────────────────────
OPCIONES_WOD = """\
  Enter usar este · o ver otro · f otro formato · m modificarlo
  n escribir uno nuevo · r repetir uno viejo · d dejarlo en blanco · v volver"""

AYUDA_EDITAR = """\
  2: texto  cambia la línea 2      -2  la borra
  +2: texto agrega una debajo      Enter  listo      v  descarta los cambios"""


def preparar_wods(semana, fecha: str, anteriores: SemanaDeWods | None = None) -> SemanaDeWods | None:
    """
    Deja listo el generador de WODs, o devuelve None si no se usa (otro atleta o
    los escribís aparte). Si la semana ya se había armado, ofrece los mismos.
    `anteriores` son los de esta misma semana, si volvió hasta acá desde un día.
    """
    try:
        selector = WodSelector()
    except (OSError, KeyError, ValueError, yaml.YAMLError) as e:
        err(f"  ❌ No pude cargar los datos de los WODs: {e}")
        return None
    if semana.atleta.nombre != selector.atleta:
        return None

    wods = anteriores or selector.semana(semana, lunes_de(datetime.strptime(fecha, "%d/%m/%Y").date()))
    guardados = wods.guardados()
    armar, los_mismos = por_pasos(
        lambda: dice_que_si("¿Armamos los WODs?"),
        lambda armar: bool(armar and guardados)
        and dice_que_si("Esta semana ya tiene WODs guardados. ¿Uso los mismos?"),
    )
    for dia in semana.dias:
        dia.wod = guardados.get(dia.numero) if los_mismos else None
        if dia.wod:
            wods.aceptar(dia.numero, dia.wod)
    return wods if armar else None


def mostrar_wod(wod: Wod, avisos=(), numerado: bool = False) -> None:
    """Las líneas del WOD, con ▶ en las que llevan video."""
    head("  WOD:")
    for i, linea in enumerate(wod.lineas, 1):
        numero = f"{i:>2}  " if numerado else ""
        say(f"    {numero}{linea}{'  ▶' if linea in wod.videos else ''}")
    detalle = " · ".join(filter(None, [wod.detalle, "▶ lleva el link al video" if wod.videos else ""]))
    if detalle and not numerado:
        info(f"    {detalle}")
    for aviso in avisos:
        warn(f"  ⚠️  {aviso}")


def elegir_wod(dia, wods: SemanaDeWods) -> None:
    """Propone un WOD para el día hasta que lo aceptes, lo cambies o lo dejes en blanco."""
    def sugerir(**opciones):
        with console.status("  Armando el WOD..."):
            return wods.sugerir(dia.numero, **opciones)

    wod = wods.elegidos.pop(dia.numero, None) or sugerir()     # si volvió a este día, sigue el que tenía
    while True:
        if wod:
            mostrar_wod(wod, wods.avisos(dia.numero, wod))
        else:
            warn("  ⚠️  No quedan WODs que cumplan las reglas de este día")
        say(OPCIONES_WOD, style="dim")
        try:
            opcion = leer_respuesta().lower()
        except Volver:
            if wod:
                wods.aceptar(dia.numero, wod)       # lo encuentra igual al pasar otra vez por este día
            raise

        if opcion == "" and wod:
            wods.aceptar(dia.numero, wod)
            dia.wod = wod
            ok(f"  ✅ WOD del {dia.titulo} listo")
            return
        if opcion == "d":
            dia.wod = None
            return
        try:
            if opcion in ("o", "f"):
                wod = sugerir(otro_formato=opcion == "f") or wod
            elif opcion == "m" and wod:
                wod = wods.a_mano(editar_wod(wod), wod)
            elif opcion == "n":
                lineas = escribir_wod()
                wod = wods.a_mano(lineas) if lineas else wod
            elif opcion == "r":
                wod = elegir_wod_viejo(dia, wods) or wod
            else:
                err("  ❌ Opción no válida")
        except Volver:
            pass                                    # se arrepintió: el WOD queda como estaba


def editar_wod(wod: Wod) -> list[str]:
    """Edita un WOD línea por línea. Devuelve las líneas como quedaron."""
    lineas = list(wod.lineas)
    while True:
        mostrar_wod(Wod(lineas), numerado=True)
        say(AYUDA_EDITAR, style="dim")
        cambio = leer_respuesta()
        if not cambio:
            return lineas
        partes = re.match(r"^([+-]?)(\d+)(?:\s*:\s*(.+))?$", cambio)
        signo, numero, texto = partes.groups() if partes else ("", "0", None)
        i = int(numero) - 1
        if not 0 <= i < len(lineas) or (signo == "-") == bool(texto):
            err("  ❌ No entendí el cambio")
        elif signo == "-":
            del lineas[i]
        elif signo == "+":
            lineas.insert(i + 1, texto)
        else:
            lineas[i] = texto


def escribir_wod() -> list[str]:
    """Pide un WOD línea por línea, hasta una línea vacía."""
    say("  Escribilo línea por línea (Enter en una vacía para terminar · v volver sin cambiarlo)", style="dim")
    lineas = []
    while linea := leer_respuesta():
        lineas.append(linea)
    return lineas


def elegir_wod_viejo(dia, wods: SemanaDeWods) -> Wod | None:
    """Lista WODs que ya hizo y que hoy se pueden repetir para comparar la marca."""
    viejos = wods.para_repetir(dia.numero)[:10]
    if not viejos:
        info("  ℹ️  Hoy no hay ninguno para repetir (va uno por semana, de hace 8 o más)")
        return None
    tabla = Table(box=box.SIMPLE, header_style=PAL["section"], padding=(0, 1))
    tabla.add_column("#", justify="center", style=PAL["num"])
    tabla.add_column("Última vez", style="dim", no_wrap=True)
    tabla.add_column("WOD", style="white")
    tabla.add_column("Marca", style=PAL["ok"])
    for i, w in enumerate(viejos, 1):
        nombre = f"{w.evento}: " if w.evento else ""
        tabla.add_row(str(i), f"{w.ultima_vez:%d/%m/%Y}", escape(nombre + " · ".join(w.lineas)),
                      escape(w.resultado or "—"))
    console.print(tabla)
    return wods.repetir(viejos[pedir_numero("¿Cuál repetimos?", range(1, len(viejos) + 1)) - 1])


def pedir_tema(default: str = "rosa") -> str:
    """Pregunta el tema de colores del Excel. Enter deja el default."""
    head("\n  🎨 Tema de colores:")
    tabla = Table(box=box.SIMPLE, show_header=False, padding=(0, 1))
    tabla.add_column("#", justify="center", style=PAL["num"])
    tabla.add_column("Tema", style="white")
    tabla.add_row("1", "Rosa (Brisa)")
    tabla.add_row("2", "Arena (Luciano)")
    console.print(tabla)
    temas = ("rosa", "arena")
    return temas[pedir_numero("Elegí tema", range(1, 3), temas.index(default) + 1) - 1]


def esta_abierto(ruta: Path) -> bool:
    """Si ese archivo no se puede pisar. En Windows pasa cuando está abierto en Excel."""
    try:
        if ruta.exists():
            ruta.open("r+b").close()
        return False
    except PermissionError:
        return True


def otra_version(ruta: Path) -> Path:
    """La misma ruta con _v2, _v3...: la primera que se pueda escribir."""
    n = 2
    while esta_abierto(otra := ruta.with_stem(f"{ruta.stem}_v{n}")):
        n += 1
    return otra


def nombre_para_guardar(nombre: str) -> str:
    """El nombre del Excel. Si ese está abierto, espera a que lo cierre o guarda otra versión."""
    ruta = Path("output") / f"{nombre}.xlsx"
    while esta_abierto(ruta):
        otra = otra_version(ruta)
        warn(f"  ⚠️  No puedo reemplazar {ruta.name}: fijate si lo tenés abierto en Excel.")
        say(f"      Cerralo, o lo guardo aparte como {otra.name}")
        if not dice_que_si("¿Ya lo cerraste?"):
            return otra.stem
    return nombre


def exportar_y_subir(semana, *, exporter_cls, nombre_archivo, fecha, atleta,
                     tema=None, tema_default="rosa", al_exportar=None):
    """
    Pregunta por Drive y por Excel — independientes, y en ese orden. Primero hace
    todas las preguntas y recién después arma el archivo. Ahí Enter no vale como "no":
    un Enter de más descartaría la semana con los WODs ya elegidos.

    Drive necesita sí o sí un .xlsx en disco para subir (Google lo convierte a
    Sheets del otro lado). Si pedís Drive pero no el Excel, se arma en una
    carpeta temporal y se borra después: no queda nada en output/.

    Si la subida falla y no pediste el Excel, se rescata igual a output/ para
    no perder la semana ya generada.

    tema=None significa "preguntalo", y `tema_default` es lo que queda si
    apretás Enter (rosa en CrossFit, el del YAML en Reconstrucción).

    `al_exportar` se llama cuando el .xlsx ya está armado (ahí se anotan los
    WODs en el historial: si no se exporta nada, no se anotan).

    Devuelve la ruta final del .xlsx, o None si no quedó ningún archivo.
    """
    sep()
    subir, guardar, tema, nombre_pestana, nombre_archivo = por_pasos(
        lambda: dice_que_si("¿Subir a Google Drive?", default=""),
        lambda subir: dice_que_si("¿Guardar el Excel en output/?", default=""),
        lambda subir, guardar: tema or (pedir_tema(tema_default) if subir or guardar else None),
        lambda subir, guardar, tema: confirmar_nombre_pestana(fecha) if subir else None,
        lambda subir, guardar, *_: nombre_para_guardar(nombre_archivo) if guardar else nombre_archivo,
    )
    if not subir and not guardar:
        info("  ℹ️  Listo, no se generó ningún archivo (quedó solo la vista previa)")
        return None

    tmpdir = None if guardar else tempfile.mkdtemp(prefix="workout_planner_")
    try:
        exporter = exporter_cls(output_dir=tmpdir or "output", tema=tema)
        ruta = exporter.exportar_semana(semana, nombre_archivo)
        if al_exportar:
            al_exportar()
        if guardar:
            ok(f"  ✅ Archivo generado: {ruta}")

        if not subir:
            return ruta

        d = datetime.strptime(fecha, "%d/%m/%Y")
        mes = MESES_ES[d.month - 1]
        exito = subir_a_drive(ruta, nombre_pestana,
                              f"{mes} - {atleta}", f"{atleta} - {d.year}")

        if exito or guardar:
            return ruta if guardar else None

        # No se subió y no pediste el Excel: lo rescatamos para no perderlo
        rescate = Path("output") / Path(ruta).name
        rescate.parent.mkdir(parents=True, exist_ok=True)
        if esta_abierto(rescate):
            rescate = otra_version(rescate)
        shutil.copy2(ruta, rescate)
        warn(f"  💾 No se subió, así que te dejé el Excel acá: {rescate}")
        return str(rescate)
    finally:
        if tmpdir:
            shutil.rmtree(tmpdir, ignore_errors=True)


def pestana_a_usar(uploader, maestro: str, pestana: str, carpeta_id: str) -> str:
    """Si la pestaña ya existe, la reemplaza o le pone otro nombre. "" es no subirla."""
    while uploader.pestana_existe(maestro, pestana, carpeta_id):
        warn(f"  ⚠️  Ya existe la pestaña '{pestana}' en '{maestro}'.")
        try:
            if dice_que_si("¿La reemplazo?", default=""):
                return pestana
        except Volver:
            pass                                    # la pregunta anterior era el nombre
        try:
            pestana = preguntar("Otro nombre", "Enter para no subirla", leer_nombre_pestana,
                                "Escribí el nombre completo, o Enter para no subirla")
        except Volver:
            continue
        if not pestana:
            return ""
    return pestana


def subir_a_drive(ruta_xlsx: str, nombre_pestana: str,
                  nombre_maestro: str, subcarpeta: str) -> bool:
    """
    Agrega la semana como una pestaña dentro del Sheets maestro del atleta.

    Devuelve True si la subida se completó, False si falló o se canceló.
    """
    try:
        # Importación local: solo se carga si el usuario elige subir.
        from src.drive_uploader import DriveUploader

        info("  ⏳ Conectando con Google Drive...")
        uploader = DriveUploader()
        raiz_id = uploader.obtener_o_crear_carpeta("Workout Planner")
        carpeta_id = uploader.obtener_o_crear_carpeta(subcarpeta, parent_id=raiz_id)

        # Red de seguridad: no pisar una pestaña editada a mano sin avisar
        nombre_pestana = pestana_a_usar(uploader, nombre_maestro, nombre_pestana, carpeta_id)
        if not nombre_pestana:
            err("  ❌ Cancelado. No se tocó el maestro.")
            return False

        info("  ⏳ Subiendo y agregando la pestaña al maestro...")
        resultado = uploader.agregar_semana_como_pestana(
            ruta_xlsx,
            nombre_pestana=nombre_pestana,
            nombre_maestro=nombre_maestro,
            carpeta_id=carpeta_id,
        )

        ok(f"  ✅ ¡Listo! Pestaña '{nombre_pestana}' en '{nombre_maestro}'")
        say(f"  🔗 Link: {resultado['link']}", style="blue")
        return True
    except FileNotFoundError as e:
        err(f"  ❌ {e}")
        return False
    except ImportError:
        err("  ❌ Faltan las librerías de Google. Instalá con:")
        info("     pip install google-auth google-auth-oauthlib google-api-python-client")
        return False
    except Exception as e:
        err(f"  ❌ Error al subir a Drive: {e}")
        return False


def flujo_ver_plan():
    """Opción 2: todas las semanas de un plan de un vistazo."""
    por_pasos(seleccionar_atleta, elegir_plan_de, mostrar_plan)


def mostrar_plan(atleta: Atleta, plan: Plan):
    datos = [en_semanas(plan.semanas)]
    if plan.inicio:
        datos.append(f"desde el {plan.inicio:%d/%m/%Y}")
    if atleta.crucero_rpm and plan.es_ciclo:
        datos.append(f"RPM crucero: {atleta.crucero_rpm}")
    console.print(Panel(
        f"[{PAL['title']}]📅 {escape(plan.nombre.upper())} — {escape(atleta.nombre)}[/]\n"
        f"[dim]{' · '.join(datos)}[/]",
        box=box.ROUNDED, border_style=PAL["border"], padding=(0, 2)))
    if plan.es_ciclo:
        tabla_ciclo(atleta)
    else:
        tabla_plan(plan)


def tabla_ciclo(atleta: Atleta):
    """Las semanas del ciclo CrossFit: fase, intensidad, front squat y pacing."""
    from src.rm_calculator import calcular_peso

    tabla = Table(box=box.SIMPLE_HEAD, header_style=PAL["section"], padding=(0, 1))
    tabla.add_column("Sem", justify="center", style=PAL["num"])
    tabla.add_column("Fase", style="white")
    tabla.add_column("%RM", justify="right", style=PAL["ok"])
    tabla.add_column("Front Sq", justify="right")
    tabla.add_column("Pacing", style="white")

    for sem in WeekBuilder().loader.resumen_ciclo():
        s = sem["semana"]
        fase = sem["fase"]
        pct = sem["porcentaje_rm"]
        fmt = sem["formato_pacing"]
        rm_fs = atleta.rm.get("front_squat", 0)
        peso_fs = calcular_peso(rm_fs, pct) if rm_fs > 0 and pct > 0 else 0

        if pct == 100:
            pct_txt = f"[{PAL['danger']}]100%[/]"
            fs_txt = f"[{PAL['danger']}]¡TEST![/]"
        elif pct == 0:
            pct_txt, fs_txt = "—", "—"
        else:
            pct_txt = f"{pct}%"
            fs_txt = f"{peso_fs:.1f} kg" if peso_fs else "—"

        tabla.add_row(f"S{s}", fase, pct_txt, fs_txt, fmt)

    console.print(tabla)


def tabla_plan(plan: Plan):
    """Las semanas de un plan de data/bloques/ y qué se entrena cada día."""
    builder = cargar_plan(plan)
    mostrar_semanas(builder)
    head("  Días de cada semana:")
    tabla = Table(box=box.SIMPLE, show_header=False, padding=(0, 1))
    tabla.add_column(style="white")
    tabla.add_column(style="dim")
    for dia in builder.construir_semana(1).dias:
        tabla.add_row(escape(dia.titulo), escape(dia.subtitulo.replace("\n", " · ")))
    console.print(tabla)


def flujo_ver_pesos():
    """Opción 3: los RM del atleta y los kilos de cada semana de su plan."""
    def ver_rm_y_elegir_plan(atleta):
        mostrar_rm(atleta)
        return elegir_plan_de(atleta)

    por_pasos(seleccionar_atleta, ver_rm_y_elegir_plan, mostrar_pesos)


def mostrar_pesos(atleta: Atleta, plan: Plan):
    head(f"\n  🏋️  PESOS POR SEMANA — {plan.nombre}")
    if plan.es_ciclo:
        pesos_ciclo(atleta)
    else:
        pesos_plan(plan)


def mostrar_rm(atleta: Atleta):
    """Los RM testeados, o el 1RM estimado desde la mejor serie si no testea."""
    testeados = [(clave, kg) for clave, kg in atleta.rm.items() if kg > 0]
    if not testeados and not atleta.marcas:
        info(f"\n  ℹ️  {atleta.nombre} no tiene marcas cargadas en config/atletas/")
        return

    head(f"\n  📊 RM — {atleta.nombre}")
    tabla = Table(box=box.SIMPLE_HEAD, header_style=PAL["section"], padding=(0, 1))
    tabla.add_column("Ejercicio", style="white")
    if testeados:
        tabla.add_column("RM", justify="right", style=PAL["ok"])
        for clave, kg in testeados:
            tabla.add_row(clave.replace("_", " ").capitalize(), kilos(kg))
        console.print(tabla)
        info(f"  Último testeo: {atleta.ultimo_testeo}")
        return

    tabla.add_column("Mejor serie", justify="right")
    tabla.add_column("1RM estimado", justify="right", style=PAL["ok"])
    tabla.add_column("Fecha", style="dim")
    for m in atleta.marcas:
        estimado = rm_estimado(m["kg"], m.get("reps"))
        serie = kilos(m["kg"]) + (f" × {m['reps']}" if m.get("reps") else "")
        tabla.add_row(escape(m["ejercicio"]), serie, kilos(estimado) if estimado else "—",
                      m.get("fecha") or "—")
    console.print(tabla)
    info("  El 1RM estimado es orientativo: si quedaron reps en reserva, el real es más alto.")


def kilos(kg: float) -> str:
    """67.5 → '67,5 kg'.  80.0 → '80 kg'."""
    return f"{kg:g} kg".replace(".", ",")


def pesos_plan(plan: Plan):
    """Los kilos escritos en el YAML del plan, semana por semana."""
    builder = cargar_plan(plan)
    tabla = Table(box=box.SIMPLE_HEAD, header_style=PAL["section"], padding=(0, 1))
    tabla.add_column("Ejercicio", style="white")
    for n in range(1, builder.total_semanas + 1):
        tabla.add_column(f"S{n}", justify="right")
    for ejercicio, cargas in cargas_por_semana(builder):
        tabla.add_row(escape(ejercicio), *cargas)
    console.print(tabla)


def pesos_ciclo(atleta: Atleta):
    """Los kilos del ciclo CrossFit, calculados con el % de RM de cada semana."""
    from src.rm_calculator import calcular_peso

    builder = WeekBuilder()
    tabla = Table(box=box.SIMPLE_HEAD, header_style=PAL["section"], padding=(0, 1))
    tabla.add_column("Sem", justify="center", style=PAL["num"])
    tabla.add_column("Fase", style="white")
    tabla.add_column("%RM", justify="right", style=PAL["ok"])
    tabla.add_column("Front Sq", justify="right")
    tabla.add_column("Sumo DL", justify="right")
    tabla.add_column("Back Sq", justify="right")

    def celda(num: int, key: str) -> str:
        """Peso de un ejercicio esa semana, respetando su esquema propio."""
        p = builder.loader.get_fuerza_base(num, key).get("porcentaje_rm", 0)
        if p == 100:
            return f"[{PAL['danger']}]¡TEST![/]"
        if p <= 0:
            return "—"
        return f"{calcular_peso(atleta.rm.get(key, 0), p):.1f} kg"

    for s in builder.loader.resumen_ciclo():
        num = s["semana"]
        fase = s["fase"]
        pct = s["porcentaje_rm"]
        pct_txt = f"{pct}%" if pct > 0 else "—"
        tabla.add_row(f"S{num}", fase, pct_txt,
                      celda(num, "front_squat"), celda(num, "sumo_deadlift"),
                      celda(num, "back_squat"))

    console.print(tabla)


def clave_visible(titulo: str) -> str:
    """'DÍA F1' → 'F1'. Es la forma corta que va en la columna Sesiones."""
    return titulo.replace("DÍA ", "").strip()


def enumerar_dias(numeros: list[int]) -> str:
    """[4, 5] → '4 y 5'.  [3, 4, 5] → '3, 4 y 5'."""
    if len(numeros) == 1:
        return str(numeros[0])
    return f"{', '.join(str(n) for n in numeros[:-1])} y {numeros[-1]}"


def leyenda_dias(variantes) -> None:
    """
    Traduce las claves de la columna "Sesiones" (F1, Z2B, A, E) a lo que
    realmente es cada día, para no tener que adivinar antes de elegir.

    Junta los días de todas las variantes en orden de aparición. La clave sola
    no alcanza como identidad: en Reconstrucción el "DÍA A" de la variante de 3
    días es otro día que el de 4 y 5, así que la identidad es (clave, subtítulo)
    y cada entrada aclara en qué variantes aparece cuando no está en todas.
    """
    dias: dict[tuple[str, str], list[int]] = {}
    for v in variantes:
        for d in v["dias"]:
            if not d["subtitulo"]:
                continue
            dias.setdefault((clave_visible(d["titulo"]), d["subtitulo"]), []).append(
                v["n_dias"])
    if not dias:
        return

    # Las claves repetidas quedan juntas: en Reconstrucción los dos "A" tienen
    # que leerse de corrido para que se note que son días distintos.
    orden = list(dict.fromkeys(clave for clave, _ in dias))
    entradas = sorted(dias.items(), key=lambda kv: orden.index(kv[0][0]))

    todas = len(variantes)
    ancho = max(len(clave) for clave, _ in dias)
    ancho_sub = max(len(sub) for _, sub in dias)
    head("\n  Qué es cada día:")
    for (clave, subtitulo), en_variantes in entradas:
        if len(en_variantes) == todas:
            say(f"    {clave:<{ancho}}   {subtitulo}", style="dim")
            continue
        solo = "solo " if len(en_variantes) == 1 else ""
        say(f"    {clave:<{ancho}}   {subtitulo:<{ancho_sub}}   "
            f"({solo}con {enumerar_dias(en_variantes)} días)", style="dim")


def pedir_dias_bloque(builder) -> int | None:
    """
    Pregunta cuántos días por semana se entrenan y muestra qué días arma cada
    variante, para confirmar antes de generar.

    Devuelve el número elegido, o None si el bloque no declara variantes
    (comportamiento histórico).
    """
    variantes = builder.resumen_variantes()
    if not variantes:
        return None

    opciones = [v["n_dias"] for v in variantes]
    default = next((v["n_dias"] for v in variantes if v["default"]), opciones[0])
    if len(opciones) == 1:
        unica_opcion("Días", default)
        return default

    head("\n  🗓️  ¿Cuántos días por semana vas a entrenar?")
    tabla = Table(box=box.SIMPLE, header_style=PAL["section"], padding=(0, 1))
    tabla.add_column("Días", justify="center", style=PAL["num"])
    tabla.add_column("Estructura", style="white")
    tabla.add_column("Sesiones", style="dim")
    for v in variantes:
        marca = "  ← por defecto" if v["default"] else ""
        tabla.add_row(f"{v['n_dias']}{marca}", v["descripcion"],
                      " · ".join(clave_visible(d["titulo"]) for d in v["dias"]))
    console.print(tabla)

    leyenda_dias(variantes)

    def confirmar_reparto(elegido):
        if elegido == default:
            return
        dias = next(v["dias"] for v in variantes if v["n_dias"] == elegido)
        info(f"\n  ℹ️  Con {elegido} días, la semana queda así:")
        ancho = max(len(d["titulo"]) for d in dias)
        ancho_sub = max(len(d["subtitulo"]) for d in dias)
        for d in dias:
            sub = d["subtitulo"].ljust(ancho_sub) if d["duracion"] else d["subtitulo"]
            duracion = f"   {d['duracion']}" if d["duracion"] else ""
            say(f"    {d['titulo']:<{ancho}}   {sub}{duracion}")
        confirmar()

    say("")
    elegido, _ = por_pasos(lambda: pedir_numero("Días", opciones, default), confirmar_reparto)
    return elegido


def cargar_plan(plan: Plan) -> BloqueBuilder:
    """El plan listo para usar. Si el YAML tiene un error, avisa y vuelve a la pregunta anterior."""
    try:
        return BloqueBuilder(nombre_bloque=plan.clave)
    except (FileNotFoundError, KeyError, ValueError) as e:
        err(f"  ❌ No pude cargar '{plan.nombre}': {e}")
        raise Volver


def mostrar_semanas(builder: BloqueBuilder) -> None:
    tabla = Table(box=box.SIMPLE, header_style=PAL["section"], padding=(0, 1))
    tabla.add_column("Sem", justify="center", style=PAL["num"])
    tabla.add_column("Fase", style="white")
    for r in builder.resumen():
        marca = "  ← deload" if r["deload"] else ""
        tabla.add_row(f"S{r['semana']}", f"{r['fase']}{marca}")
    console.print(tabla)


def flujo_generar_bloque(plan: Plan):
    """Genera una semana de un plan de data/bloques/."""
    builder = cargar_plan(plan)
    prog = builder.program

    console.print(Panel(
        f"[{PAL['title']}]📋 {escape(prog.nombre.upper())}[/]\n"
        f"[dim]{escape(prog.atleta)} · {en_semanas(builder.total_semanas)}[/]",
        box=box.ROUNDED, border_style=PAL["border"], padding=(0, 2)))
    por_pasos(
        lambda: pedir_semana_bloque(builder),
        lambda numero: pedir_dias_bloque(builder),
        lambda numero, dias: pedir_fecha(),
        partial(armar_semana_bloque, builder),
    )


def pedir_semana_bloque(builder: BloqueBuilder) -> int:
    """Muestra las semanas del plan y pregunta cuál. Si es de una sola, no pregunta."""
    mostrar_semanas(builder)
    if builder.total_semanas == 1:
        return 1
    return pedir_numero("¿Qué semana?", range(1, builder.total_semanas + 1))


def armar_semana_bloque(builder: BloqueBuilder, numero: int, dias: int | None, fecha: str):
    """Construye la semana, la muestra y sigue con el Excel."""
    prog = builder.program
    semana = builder.construir_semana(numero, dias=dias)

    # Preview en consola
    sep(f"{semana.nombre_bloque.upper()} — SEMANA {semana.numero_semana} de "
        f"{semana.total_semanas} · {semana.fase}")
    if semana.nota_global:
        warn(f"  ⚠️  {semana.nota_global}")
    for dia in semana.dias:
        console.print(f"\n  [{PAL['accent']}]📌 {escape(dia.titulo)}[/] "
                      f"[dim]│ {escape(dia.subtitulo.replace(chr(10), ' · '))}[/]")
        say("  " + "·" * 48, style="dim")
        for header_txt, lineas in dia.bloques:
            head(f"  {header_txt}:")
            for linea in lineas:
                say(f"    {linea}")

    # El sufijo de días solo se agrega si NO es la variante por defecto,
    # así los archivos de 4 días conservan el nombre de siempre.
    sufijo = "" if dias in (None, prog.variante_default) else f"_{dias}dias"
    nombre = (f"S{semana.numero_semana}_{prog.nombre.replace(' ', '_')}"
              f"_{fecha}{sufijo}").replace("/", "-")
    por_pasos(
        lambda: dice_que_si("¿Le pongo los links a los videos?"),
        # Drive y Excel son independientes; ver exportar_y_subir
        lambda con_links: exportar_y_subir(
            semana,
            exporter_cls=partial(BloqueExporter, videos=cargar_videos() if con_links else None),
            nombre_archivo=nombre,
            fecha=fecha,
            atleta=prog.atleta,
            tema=None,                  # None = preguntar
            tema_default=prog.tema,     # Enter deja el del YAML (arena)
        ),
    )


def cargar_videos() -> BibliotecaVideos | None:
    """La biblioteca de videos, o None con un aviso si el YAML tiene un error."""
    try:
        return BibliotecaVideos()
    except (OSError, ValueError, yaml.YAMLError) as e:
        err(f"  ❌ No pude cargar la biblioteca de videos: {e}")
        return None


def flujo_buscar_video():
    """Busca ejercicios en la biblioteca y muestra el link de cada uno."""
    biblioteca = cargar_videos()
    if not biblioteca:
        return
    info(f"\n  ℹ️  {len(biblioteca.todos())} ejercicios. Alcanza con parte del nombre: remo manc, t2b...")
    while (buscado := ask("Ejercicio (Enter o v para volver): ").strip()) not in ("", "v", "V"):
        encontrados = biblioteca.buscar(buscado)
        if not encontrados:
            err("  ❌ No está en la biblioteca (se suman en data/videos.yaml)")
            continue
        tabla = Table(box=box.SIMPLE, header_style=PAL["section"], padding=(0, 1))
        tabla.add_column("Ejercicio", style="white")
        tabla.add_column("Video", style="blue", no_wrap=True)
        tabla.add_column("Canal", style="dim")
        for v in encontrados:
            tabla.add_row(escape(v.nombre), v.url, escape(v.canal))
        console.print(tabla)


CORTAR = (KeyboardInterrupt, EOFError)      # Ctrl+C, y Ctrl+Z en Windows


def main():
    """Punto de entrada principal."""
    flujos = {"1": flujo_generar, "2": flujo_ver_plan, "3": flujo_ver_pesos, "4": flujo_buscar_video}
    while True:
        try:
            opcion = menu_principal()
        except CORTAR:
            break
        if opcion not in flujos:
            break
        try:
            flujos[opcion]()
            console.input("\n  [dim]Presioná Enter para continuar...[/]")
        except Volver:
            pass                                    # eligió volver en la primera pregunta
        except CORTAR:
            warn("\n  ⚠️  Cancelado")
    console.print(f"\n  [{PAL['accent']}]👋 ¡Hasta la próxima! A romperla en el box 💪[/]\n")


if __name__ == "__main__":
    main()
