"""
Estadísticas de progresión de marcas.

Lee data/historial/<atleta>.yaml y exporta un Excel con la tabla de períodos
y gráficos nativos de Excel (no imágenes: se pueden tocar desde la planilla).

REGLAS QUE RESPETA, Y POR QUÉ IMPORTAN
  · Un `null` del historial es "no se testeó", NO "se mantuvo igual". Esa regla
    gobierna el DATO: el YAML nunca arrastra el valor anterior.
    El DIBUJO es otra cosa. Los gráficos unen por encima de un período sin
    testeo (display_blanks="span") porque la línea entre dos marcas reales no
    afirma nada sobre el período del medio, y cortarla dejaría casi todas las
    series hechas pedazos: cada ejercicio se testea en momentos distintos.
    Ejemplo: Hip Thrust tiene 135 → 150 → (sin test) → 160. Con huecos, los
    160 quedarían como un punto suelto y se perdería la progresión real.
    Qué período tiene medición y cuál no se lee en la tabla, que va arriba.
  · Los RM de TRABAJO (`rm_trabajo:` del historial) NO son marcas medidas, así
    que van a la tabla marcados como tales pero quedan FUERA de los gráficos.
  · Un ejercicio que cambió de variante es otra serie. back_squat_cuadriceps y
    back_squat se grafican por separado: unirlos mostraría un retroceso que no
    pasó — son patrones distintos.
  · Las claves que no estén en el catálogo de abajo igual se exportan, al final
    y con su nombre crudo. Un ejercicio nuevo no desaparece del reporte.
"""

from pathlib import Path

import yaml
import openpyxl
from openpyxl.chart import LineChart, Reference
from openpyxl.styles import Font, Alignment
from openpyxl.utils import get_column_letter

from src.excel_exporter import TEMAS, TEMA_DEFAULT, BORDER_THIN, ALIGN_CENTER


# ═══════════════════════════════════════════════════════════
# CATÁLOGO DE MÉTRICAS
# ═══════════════════════════════════════════════════════════
# (clave, etiqueta, grupo). El orden manda en la tabla y en los gráficos.
# Grupos: "kg" · "reps" · "rpm"
CATALOGO = [
    ("front_squat",           "Front Squat",             "kg"),
    ("back_squat",            "Back Squat",              "kg"),
    ("back_squat_cuadriceps", "Back Squat (Cuádriceps)", "kg"),
    ("sumo_deadlift",         "Sumo DL",                 "kg"),
    ("rumanian_deadlift",     "Rumanian DL",             "kg"),
    ("hip_thrust",            "Hip Thrust",              "kg"),
    ("clean",                 "Clean",                   "kg"),
    ("clean_and_jerk",        "Clean & Jerk",            "kg"),
    ("t2b_max_ub",            "T2B máx UB",              "reps"),
    ("c2b_max_ub",            "C2B máx UB",              "reps"),
    ("pullups_max_ub",        "Pull-ups máx UB",         "reps"),
    ("hsw_max_metros",        "HSW máx (m)",             "reps"),
    ("crucero_rpm",           "RPM de crucero",          "rpm"),
]

MESES = {"01": "Ene", "02": "Feb", "03": "Mar", "04": "Abr",
         "05": "May", "06": "Jun", "07": "Jul", "08": "Ago",
         "09": "Set", "10": "Oct", "11": "Nov", "12": "Dic"}


def etiqueta_corta(periodo: dict) -> str:
    """'2026-05' -> 'May 2026'. Los gráficos no entran la etiqueta larga."""
    clave = str(periodo.get("clave", ""))
    if len(clave) == 7 and clave[4] == "-" and clave[5:] in MESES:
        return f"{MESES[clave[5:]]} {clave[:4]}"
    return clave or periodo.get("etiqueta", "")


TITULO_GRUPO = {
    "kg":   "Fuerza — RM en kg",
    "reps": "Gimnásticos — reps y metros",
    "rpm":  "Capacidad aeróbica",
}


def cargar_historial(ruta: Path | str) -> dict:
    """Carga un archivo de historial."""
    with open(ruta, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def historiales_disponibles(carpeta: str = "data/historial") -> list[str]:
    """Nombres de atleta con historial (el stem del archivo)."""
    return sorted(p.stem for p in Path(carpeta).glob("*.yaml"))


def _valor(periodo: dict, clave: str):
    """Busca una clave en rm, en gimnasticos o suelta en el período."""
    if clave in ("crucero_rpm",):
        return periodo.get(clave)
    rm = periodo.get("rm") or {}
    if clave in rm:
        return rm[clave]
    gim = periodo.get("gimnasticos") or {}
    return gim.get(clave)


def _claves_presentes(periodos: list[dict]) -> list[tuple[str, str, str]]:
    """
    Catálogo filtrado a lo que el historial realmente tiene, más las claves
    desconocidas al final para que nada quede fuera del reporte.
    """
    vistas = set()
    for p in periodos:
        vistas |= set((p.get("rm") or {}).keys())
        vistas |= set((p.get("gimnasticos") or {}).keys())
        if "crucero_rpm" in p:
            vistas.add("crucero_rpm")

    conocidas = [e for e in CATALOGO if e[0] in vistas]
    sueltas = sorted(vistas - {e[0] for e in CATALOGO})
    return conocidas + [(k, k, "kg") for k in sueltas]


def _tiene_alguna_medicion(periodos, clave) -> bool:
    return any(_valor(p, clave) is not None for p in periodos)


class EstadisticasExporter:
    """Arma el Excel de progresión a partir de un historial."""

    def __init__(self, output_dir: str = "output", tema: str = TEMA_DEFAULT):
        self.output_dir = Path(output_dir)
        self.tema = tema if tema in TEMAS else TEMA_DEFAULT

    def exportar(self, historial: dict, nombre_archivo: str | None = None) -> str:
        periodos = historial.get("periodos") or []
        if not periodos:
            raise ValueError("el historial no tiene períodos")

        atleta = historial.get("atleta", "Atleta")
        rm_trabajo = historial.get("rm_trabajo") or {}
        metricas = _claves_presentes(periodos)
        tema = TEMAS[self.tema]

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Progresión"

        f_titulo = Font(name="Arial", bold=True, size=14, color=tema["dia"]["font"])
        f_head = Font(name="Arial", bold=True, size=11, color=tema["bloque"]["font"])
        f_celda = Font(name="Arial", size=11)
        f_gris = Font(name="Arial", size=10, italic=True, color="808080")

        from openpyxl.styles import PatternFill
        fill_head = PatternFill("solid", fgColor=tema["bloque"]["fill"])
        fill_dia = PatternFill("solid", fgColor=tema["dia"]["fill"])

        # ─── Título ───
        ws.cell(1, 1, f"PROGRESIÓN DE MARCAS — {atleta}").font = f_titulo
        ws.cell(2, 1,
                "Una celda vacía = no se testeó ese período. Los gráficos unen "
                "por encima: la línea va entre marcas reales, no inventa el "
                "período del medio.").font = f_gris

        # ─── Encabezado de la tabla ───
        FILA_HEAD = 4
        c = ws.cell(FILA_HEAD, 1, "MÉTRICA")
        c.font = Font(name="Arial", bold=True, size=11, color=tema["dia"]["font"])
        c.fill = fill_dia
        c.alignment = ALIGN_CENTER
        c.border = BORDER_THIN

        for j, p in enumerate(periodos, start=2):
            c = ws.cell(FILA_HEAD, j, etiqueta_corta(p))
            c.font = Font(name="Arial", bold=True, size=11, color=tema["dia"]["font"])
            c.fill = fill_dia
            c.alignment = ALIGN_CENTER
            c.border = BORDER_THIN

        # Segunda línea del encabezado: la etiqueta larga del período. La corta
        # de arriba es la que usan los gráficos como categoría — la larga no
        # entra en el eje X sin cortarse.
        for j, p in enumerate(periodos, start=2):
            c = ws.cell(FILA_HEAD + 1, j, p.get("etiqueta", ""))
            c.font = f_gris
            c.alignment = ALIGN_CENTER
            c.border = BORDER_THIN
        ws.cell(FILA_HEAD + 1, 1).border = BORDER_THIN

        # ─── Filas de métricas, agrupadas ───
        fila = FILA_HEAD + 2
        filas_de_grupo: dict[str, list[tuple[int, str]]] = {}

        for grupo in ("kg", "reps", "rpm"):
            del_grupo = [m for m in metricas if m[2] == grupo]
            if not del_grupo:
                continue

            c = ws.cell(fila, 1, TITULO_GRUPO[grupo])
            c.font = f_head
            c.fill = fill_head
            c.border = BORDER_THIN
            for j in range(2, len(periodos) + 2):
                ws.cell(fila, j).fill = fill_head
                ws.cell(fila, j).border = BORDER_THIN
            fila += 1

            for clave, etiqueta, _ in del_grupo:
                es_trabajo = clave in rm_trabajo
                medido = _tiene_alguna_medicion(periodos, clave)

                texto = etiqueta
                if es_trabajo:
                    texto += f"  ·  RM de trabajo: {rm_trabajo[clave]['valor']} (sin medir)"

                c = ws.cell(fila, 1, texto)
                c.font = f_gris if (es_trabajo and not medido) else f_celda
                c.alignment = Alignment(horizontal="left", vertical="center")
                c.border = BORDER_THIN

                for j, p in enumerate(periodos, start=2):
                    v = _valor(p, clave)
                    c = ws.cell(fila, j, v)
                    c.font = f_celda
                    c.alignment = ALIGN_CENTER
                    c.border = BORDER_THIN

                # Solo las series con alguna medición van al gráfico.
                if medido:
                    filas_de_grupo.setdefault(grupo, []).append((fila, clave))
                fila += 1

            fila += 1  # aire entre grupos

        # ─── Anchos ───
        ws.column_dimensions["A"].width = 42
        for j in range(2, len(periodos) + 2):
            ws.column_dimensions[get_column_letter(j)].width = 22

        # ─── Gráficos ───
        ancla_fila = fila + 1
        for grupo in ("kg", "reps", "rpm"):
            entradas = filas_de_grupo.get(grupo)
            if not entradas:
                continue
            filas = [f for f, _ in entradas]
            ch = LineChart()
            ch.title = TITULO_GRUPO[grupo]
            ch.style = 2
            ch.height, ch.width = 9, 24
            ch.y_axis.title = {"kg": "kg", "reps": "reps / metros", "rpm": "RPM"}[grupo]
            ch.x_axis.title = "Período"
            # Unir por encima de un período sin testeo (ver docstring):
            # la tabla de arriba es la que dice dónde hubo medición.
            ch.display_blanks = "span"

            cats = Reference(ws, min_col=2, max_col=len(periodos) + 1,
                             min_row=FILA_HEAD, max_row=FILA_HEAD)
            for f in filas:
                datos = Reference(ws, min_col=1, max_col=len(periodos) + 1,
                                  min_row=f, max_row=f)
                ch.add_data(datos, from_rows=True, titles_from_data=True)
            ch.set_categories(cats)
            for s in ch.series:
                s.smooth = False
                s.marker.symbol = "circle"
            ws.add_chart(ch, f"A{ancla_fila}")

            # Una serie necesita DOS mediciones para dibujar una línea. Si
            # ninguna llega a dos, el gráfico son puntos sueltos: conviene
            # decirlo antes que parezca que falló.
            puntos_max = max(
                sum(1 for p in periodos if _valor(p, clave) is not None)
                for _, clave in entradas
            )
            if puntos_max < 2:
                ws.cell(ancla_fila + 17, 1,
                        f"({TITULO_GRUPO[grupo]}: ninguna métrica tiene todavía "
                        f"dos mediciones, así que son puntos sueltos. Las líneas "
                        f"se arman a partir del próximo testeo.)").font = f_gris

            ancla_fila += 19

        # ─── Notas al pie ───
        if rm_trabajo:
            ws.cell(ancla_fila, 1, "RM DE TRABAJO (no medidos, fuera de los gráficos)").font = f_head
            ancla_fila += 1
            for clave, datos in rm_trabajo.items():
                etiqueta = next((e for k, e, _ in CATALOGO if k == clave), clave)
                motivo = " ".join(str(datos.get("motivo", "")).split())
                ws.cell(ancla_fila, 1,
                        f"{etiqueta}: {datos['valor']} — {motivo}").font = f_gris
                ancla_fila += 1

        self.output_dir.mkdir(parents=True, exist_ok=True)
        nombre = nombre_archivo or f"Progresion_{atleta}"
        ruta = self.output_dir / f"{nombre}.xlsx"
        wb.save(ruta)
        return str(ruta)
