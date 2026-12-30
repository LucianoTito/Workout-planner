"""
Selector de Core por bloques verificados.

La unidad de selección es el BLOQUE ENTERO (formato + líneas), tomado de
data/core_bloques.yaml. Cada bloque declara en qué contextos sirve (qué fuerza
o qué skill tiene el día) y en qué fases de la semana.

Para cada día de la semana el selector mira:
  · el contexto (contexto_del_dia): pacing, sumo, back squat, front squat,
    gimnasia o potencia;
  · la fase (fase_del_dia): normal, pico, test o descarga;
  · los requisitos (requisitos_del_dia): si el día tiene T2B, el bloque lleva
    al menos uno de los ejercicios de mantenimiento (Hollow, L-sit, Half T2B);
  · el historial de ese mismo día en las semanas anteriores: ningún ejercicio
    se repite más de `max_semanas_seguidas` semanas seguidas (3 por defecto).

Entre los bloques que cumplen, prefiere el que menos veces salió en ese día,
después el que menos ejercicios comparte con la semana anterior y con los
otros días de la misma semana, y el que hace más tiempo que no sale. La
elección es determinista: misma semana, mismo resultado.

Las reglas duras de formato (dosis, Tabata, unilaterales, largo de línea) se
validan al cargar: un YAML mal escrito falla con un mensaje que dice qué
bloque y qué regla.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from src.models import TipoDia, CoreExercise


CONTEXTOS = (
    "sentadilla_frontal", "bisagra", "sentadilla",
    "gimnasia", "aerobico", "potencia",
)
FASES = ("normal", "pico", "test", "descarga")
ACTIVA = (
    "gluteo", "lumbar", "lateral", "anti_rotacion", "rotacion",
    "anti_extension", "compresion", "carry",
)

# Igual a CHARS_POR_LINEA del exporter: una línea más larga se combinaría en
# dos celdas.
LARGO_MAX_LINEA = 34

# Valores por defecto de la sección `reglas` del YAML.
MAX_SEMANAS_SEGUIDAS = 3
T2B_EN_CORE = ("hollow", "l-sit", "half t2b")

# Contexto por defecto según el tipo de día, cuando el contenido del día no
# alcanza para deducirlo.
CONTEXTO_POR_TIPO = {
    TipoDia.A_TREN_INFERIOR_T2B: "sentadilla_frontal",
    TipoDia.B_GIMNASIA_C2B: "gimnasia",
    TipoDia.C_FUERZA_ABSOLUTA: "bisagra",
    TipoDia.D_CAPACIDAD_AEROBICA: "aerobico",
    TipoDia.E_RECUPERACION_SKILLS: "potencia",
}

_DOSIS = re.compile(r"^\d")        # "12 …", "30\" …", "6/6 …", "30 Mts …"
_LADO = re.compile(r"\b(left|right|izquierda|derecha)\b", re.IGNORECASE)
_OTRO_LADO = {"left": "right", "right": "left",
              "izquierda": "derecha", "derecha": "izquierda"}
_RONDAS = re.compile(r"^(\d+) Rounds$")

_BISAGRA = re.compile(r"sumo|deadlift|peso muerto", re.IGNORECASE)
_SENTADILLA = re.compile(r"back squat", re.IGNORECASE)
_FRONTAL = re.compile(r"front squat", re.IGNORECASE)
_GIMNASIA = re.compile(r"c2b|t2b|pull|chest|toes", re.IGNORECASE)
_POTENCIA = re.compile(r"hsw|handstand|clean|jerk|c&j", re.IGNORECASE)
_T2B = re.compile(r"t2b|toes.to.bar", re.IGNORECASE)

# Qué cuenta como "el mismo ejercicio" para la regla de semanas seguidas:
# la dosis no importa (15" o 30" de L-sit es L-sit) y los sinónimos se juntan
# (side plank = lateral plank). El orden importa: gana la primera que calza.
_FAMILIAS = (
    ("plancha alta con pallof", r"plancha alta con pallof"),
    ("hollow rock", r"hollow rock"),
    ("hollow hold", r"hollow hold"),
    ("hollow crunch", r"hollow crunch"),
    ("l-sit", r"l-sit"),
    ("half t2b", r"half t2b"),
    ("strict t2b", r"strict t2b"),
    ("dragon flags", r"dragon flag"),
    ("superman", r"superman"),
    ("buenos días", r"buenos d[ií]as"),
    ("wood chop", r"wood chop"),
    ("pallof", r"pallof"),
    ("plank pull through", r"pull through"),
    ("shoulder taps", r"shoulder tap"),
    ("limb plank", r"limb plank"),
    ("side plank con abducción", r"(side plank|plancha lateral).*abducci"),
    ("side plank", r"side plank|lateral plank|plancha lateral"),
    ("plank + extensión de cadera", r"extensi[oó]n de cadera"),
    ("dead bug", r"dead bug|bicho muerto"),
    ("russian twist", r"russian twist"),
    ("roll out", r"roll ?out"),
    ("sit ups", r"sit ?-?ups?\b"),
    ("pull ups", r"pull ?-?ups?\b"),
    ("kipping", r"kipping"),
    ("hanging leg raises", r"hanging leg"),
    ("v-ups", r"v-ups"),
    ("glute bridge", r"glute bridge"),
    ("bird dog", r"bird dog"),
    ("clamshell", r"clamshell"),
    ("pasos laterales", r"pasos laterales"),
    ("farmer carry", r"farmer"),
    ("regional carry", r"regional"),
    ("front rack carry", r"front rack"),
    ("overhead carry", r"over ?head"),
    ("suitcase carry", r"suitcase"),
    ("american swing", r"american swing"),
    ("plancha", r"plancha|plank"),
)
FAMILIAS = tuple(nombre for nombre, _ in _FAMILIAS)
_FAMILIAS_RX = tuple((nombre, re.compile(rx)) for nombre, rx in _FAMILIAS)


def familia_ejercicio(linea: str) -> str:
    """
    Nombre del ejercicio sin dosis ni lado, para comparar semanas:
    '30" Hang L-sit' y '15" Hang L-sit' → 'l-sit'.
    """
    baja = linea.lower()
    for nombre, rx in _FAMILIAS_RX:
        if rx.search(baja):
            return nombre
    sin_dosis = re.sub(r'^[\d/"\s]+(mts\s+)?', "", baja)
    return _LADO.sub("", sin_dosis).strip()


# ═══════════════════════════════════════════════════════════════
# MODELOS
# ═══════════════════════════════════════════════════════════════

@dataclass(frozen=True)
class BloqueCore:
    """Un bloque de la biblioteca, tal como está en el YAML."""
    id: str
    contexto: tuple[str, ...]
    fases: tuple[str, ...]
    formato_linea: str             # "3 Rounds" o "Tabata 25\" ON - 10\" OFF"
    lineas: tuple[str, ...]
    activa: tuple[str, ...] = ()
    origen: str = ""

    @property
    def es_tabata(self) -> bool:
        return self.formato_linea.startswith("Tabata")

    @property
    def familias(self) -> frozenset[str]:
        return frozenset(familia_ejercicio(l) for l in self.lineas)


@dataclass
class CoreBlock:
    """Bloque de core asignado a un día (lo que leen el exporter y el CLI)."""
    header: str                    # "CORE" o "ESTABILIDAD"
    formato_linea: str             # "3 Rounds" o "Tabata 25\" ON - 10\" OFF"
    ejercicios: list[CoreExercise]
    id: str = ""                   # id del bloque en core_bloques.yaml
    contexto: str = ""             # contexto con el que se eligió
    fase: str = ""                 # fase con la que se eligió

    def to_lines(self) -> list[str]:
        """Genera las líneas tal como aparecen en el Excel."""
        return [self.formato_linea] + [ej.nombre for ej in self.ejercicios]


# ═══════════════════════════════════════════════════════════════
# CONTEXTO, FASE Y REQUISITOS DEL DÍA
# ═══════════════════════════════════════════════════════════════

def contexto_del_dia(dia) -> str:
    """
    Deduce el contexto de un DiaEntrenamiento ya armado, en este orden:
    pacing → aerobico; sumo/peso muerto → bisagra; back squat → sentadilla;
    front squat → sentadilla_frontal; días A y C sin básico → su contexto
    por tipo; skill de C2B/T2B/pull-ups → gimnasia; HSW o C&J → potencia.
    """
    if getattr(dia, "pacing", None) is not None:
        return "aerobico"

    nombres = " ".join(ej.nombre for ej in getattr(dia, "musculacion", []))
    if _BISAGRA.search(nombres):
        return "bisagra"
    if _SENTADILLA.search(nombres):
        return "sentadilla"
    if _FRONTAL.search(nombres):
        return "sentadilla_frontal"

    tipo = getattr(dia, "tipo", None)
    if tipo in (TipoDia.A_TREN_INFERIOR_T2B, TipoDia.C_FUERZA_ABSOLUTA):
        return CONTEXTO_POR_TIPO[tipo]

    skills = " ".join([getattr(dia, "skill_nombre", ""),
                       getattr(dia, "skill_nombre_2", "")])
    if _GIMNASIA.search(skills):
        return "gimnasia"
    if _POTENCIA.search(skills) or getattr(dia, "skill_cj", ""):
        return "potencia"
    return CONTEXTO_POR_TIPO.get(tipo, "gimnasia")


def fase_del_dia(dia, fase_semana: str) -> str:
    """
    Fase con la que se elige el bloque:
    test     → el día tiene un testeo de RM (100 %) o la semana es TOMA DE MARCAS
    descarga → semana de Descarga o Liviana
    pico     → Pico de Fuerza
    normal   → el resto
    """
    if any(getattr(ej, "porcentaje_rm", 0) == 100
           for ej in getattr(dia, "musculacion", [])):
        return "test"
    f = (fase_semana or "").lower()
    if "toma de marcas" in f:
        return "test"
    if "descarga" in f or "liviana" in f:
        return "descarga"
    if "pico" in f:
        return "pico"
    if "test" in f:
        return "test"
    return "normal"


def tiene_t2b(dia) -> bool:
    """El día trae T2B (skill, test o mantenimiento) y no es el aeróbico."""
    if getattr(dia, "pacing", None) is not None:
        return False
    skills = " ".join([getattr(dia, "skill_nombre", ""),
                       getattr(dia, "skill_nombre_2", "")])
    return bool(_T2B.search(skills))


# ═══════════════════════════════════════════════════════════════
# VALIDACIÓN
# ═══════════════════════════════════════════════════════════════

def _lados_sin_par(lineas) -> list[str]:
    """Líneas con un solo lado (left/right) cuyo otro lado no está en el bloque."""
    bajas = [l.lower() for l in lineas]
    faltan = []
    for original, baja in zip(lineas, bajas):
        lados = {m.group(1).lower() for m in _LADO.finditer(baja)}
        if len(lados) != 1:
            continue          # sin lado, o "right - left" en la misma línea
        lado = lados.pop()
        espejo = re.sub(rf"\b{lado}\b", _OTRO_LADO[lado], baja)
        if espejo not in bajas:
            faltan.append(original)
    return faltan


def validar_bloque(b: BloqueCore) -> list[str]:
    """Devuelve la lista de reglas que el bloque no cumple (vacía = válido)."""
    p = f"[{b.id or '¿sin id?'}]"
    errores = []
    if not b.id or " " in b.id:
        errores.append(f"{p} el id no puede estar vacío ni tener espacios")
    if not b.contexto:
        errores.append(f"{p} sin contexto")
    errores += [f"{p} contexto desconocido: {c}" for c in b.contexto if c not in CONTEXTOS]
    if not b.fases:
        errores.append(f"{p} sin fases")
    errores += [f"{p} fase desconocida: {f}" for f in b.fases if f not in FASES]
    errores += [f"{p} 'activa' desconocido: {a}" for a in b.activa if a not in ACTIVA]
    if not b.lineas:
        errores.append(f"{p} sin líneas")

    if b.es_tabata:
        if len(b.lineas) != 2:
            errores.append(f"{p} un Tabata lleva exactamente 2 líneas")
        errores += [f"{p} en un Tabata la línea va sin dosis: {l!r}"
                    for l in b.lineas if _DOSIS.match(l)]
    else:
        m = _RONDAS.match(b.formato_linea)
        if not m or not 1 <= int(m.group(1)) <= 5:
            errores.append(f"{p} formato inválido: {b.formato_linea!r} (1 a 5 Rounds)")
        errores += [f"{p} en un Rounds cada línea arranca con su dosis: {l!r}"
                    for l in b.lineas if not _DOSIS.match(l)]

    errores += [f"{p} línea de {len(l)} caracteres (máximo {LARGO_MAX_LINEA}): {l!r}"
                for l in b.lineas if len(l) > LARGO_MAX_LINEA]
    errores += [f"{p} unilateral sin el otro lado: {l!r}" for l in _lados_sin_par(b.lineas)]

    if {"bisagra", "sentadilla"} & set(b.contexto) and not {"gluteo", "lumbar"} & set(b.activa):
        errores.append(f"{p} un bloque de bisagra o sentadilla necesita glúteo o "
                       f"lumbar en 'activa'")
    return errores


def _orden_estable(bloque_id: str) -> str:
    """Orden fijo de desempate (no depende del orden del YAML ni del contexto)."""
    return hashlib.md5(bloque_id.encode("utf-8")).hexdigest()


# ═══════════════════════════════════════════════════════════════
# SELECTOR
# ═══════════════════════════════════════════════════════════════

class CoreSelector:
    """Elige el bloque de core de cada día desde core_bloques.yaml."""

    def __init__(self, catalog_path: str = "data/core_bloques.yaml"):
        ruta = Path(catalog_path)
        with open(ruta, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}

        self._headers = {"default": "CORE", **(data.get("headers") or {})}
        reglas = data.get("reglas") or {}
        self.max_semanas_seguidas = int(reglas.get("max_semanas_seguidas", MAX_SEMANAS_SEGUIDAS))
        self.t2b_en_core = tuple(str(x).lower() for x in
                                 (reglas.get("t2b_en_core") or T2B_EN_CORE))
        self._bloques = [self._parsear(raw) for raw in (data.get("bloques") or [])]

        errores = [e for b in self._bloques for e in validar_bloque(b)]
        ids = [b.id for b in self._bloques]
        repetidos = sorted({i for i in ids if ids.count(i) > 1})
        if repetidos:
            errores.append(f"ids repetidos: {', '.join(repetidos)}")
        if not self._bloques:
            errores.append("no hay bloques")
        if self.max_semanas_seguidas < 1:
            errores.append("reglas.max_semanas_seguidas tiene que ser 1 o más")
        if errores:
            raise ValueError(f"{ruta.name} tiene errores:\n  - " + "\n  - ".join(errores))

        self._por_id = {b.id: b for b in self._bloques}
        self._usados_semana: set[str] = set()

    @staticmethod
    def _parsear(raw: dict) -> BloqueCore:
        formato = raw.get("formato") or {}
        if "tabata" in formato:
            formato_linea = f"Tabata {formato['tabata']}"
        else:
            formato_linea = f"{formato.get('rondas', 3)} Rounds"

        def tupla(valor) -> tuple[str, ...]:
            if valor is None:
                return ()
            if isinstance(valor, str):
                return (valor,)
            return tuple(str(v) for v in valor)

        return BloqueCore(
            id=str(raw.get("id", "")),
            contexto=tupla(raw.get("contexto")),
            fases=tupla(raw.get("fases")),
            formato_linea=formato_linea,
            lineas=tupla(raw.get("lineas")),
            activa=tupla(raw.get("activa")),
            origen=str(raw.get("origen", "")),
        )

    # ─── Consultas ─────────────────────────────────────────────

    def todos(self) -> list[BloqueCore]:
        return list(self._bloques)

    def por_id(self, bloque_id: str) -> BloqueCore:
        if bloque_id not in self._por_id:
            raise KeyError(f"No hay un bloque de core con id {bloque_id!r}")
        return self._por_id[bloque_id]

    def header_de(self, contexto: str) -> str:
        return self._headers.get(contexto, self._headers["default"])

    def requisitos_del_dia(self, dia) -> tuple[str, ...]:
        """
        Ejercicios de los que el bloque tiene que llevar al menos uno.
        Días con T2B: los de mantenimiento (reglas.t2b_en_core).
        """
        return self.t2b_en_core if tiene_t2b(dia) else ()

    @staticmethod
    def cumple_requisitos(b: BloqueCore, requiere: tuple[str, ...]) -> bool:
        return not requiere or any(r in l.lower() for l in b.lineas for r in requiere)

    def candidatos(self, contexto: str, fase: str = "normal",
                   requiere: tuple[str, ...] = ()) -> list[BloqueCore]:
        """
        Bloques compatibles con el contexto y la fase, en orden fijo. Si no hay
        ninguno para la fase, usa los de fase normal. Con `requiere`, se queda
        con los que llevan alguno de esos ejercicios (si hay al menos uno).
        """
        del_contexto = [b for b in self._bloques if contexto in b.contexto]
        pool = [b for b in del_contexto if fase in b.fases]
        if not pool:
            pool = [b for b in del_contexto if "normal" in b.fases] or del_contexto
        if requiere:
            pool = [b for b in pool if self.cumple_requisitos(b, requiere)] or pool
        return sorted(pool, key=lambda b: _orden_estable(b.id))

    # ─── Reglas de variedad ────────────────────────────────────

    def racha(self, familia: str, semana: int, historial_dia: dict[int, str]) -> int:
        """Semanas seguidas, justo antes de `semana`, en que salió esa familia."""
        n, s = 0, semana - 1
        while s in historial_dia and familia in self.por_id(historial_dia[s]).familias:
            n += 1
            s -= 1
        return n

    def rompe_racha(self, b: BloqueCore, semana: int, historial_dia: dict[int, str]) -> bool:
        """Elegir `b` haría que algún ejercicio pase el máximo de semanas seguidas."""
        return any(self.racha(f, semana, historial_dia) >= self.max_semanas_seguidas
                   for f in b.familias)

    def _mejor(self, pool: list[BloqueCore], semana: int,
               historial_dia: dict[int, str],
               familias_semana: frozenset[str] = frozenset()) -> BloqueCore:
        """
        Entre los que cumplen: el que menos veces salió en ese día del ciclo,
        después el que menos ejercicios comparte con la semana anterior,
        después el que menos repite ejercicios de los otros días de esta
        semana, después el que hace más tiempo que no sale, y para desempatar
        un orden fijo que rota con la semana.
        """
        previo = historial_dia.get(semana - 1)
        fam_previa = self.por_id(previo).familias if previo else frozenset()
        orden = sorted(pool, key=lambda b: _orden_estable(b.id))
        n = len(orden)

        def semanas_usado(b: BloqueCore) -> list[int]:
            return [s for s, bid in historial_dia.items() if bid == b.id and s < semana]

        def clave(i_b):
            i, b = i_b
            usos = semanas_usado(b)
            return (len(usos), len(b.familias & fam_previa),
                    len(b.familias & familias_semana),
                    max(usos) if usos else 0, (i - semana) % n)

        return min(enumerate(orden), key=clave)[1]

    def _elegir(self, contexto: str, fase: str, requiere: tuple[str, ...],
                tipo_dia, semana: int, historial_dia: dict[int, str],
                usados: set[str],
                familias_semana: frozenset[str] = frozenset()) -> BloqueCore:
        """
        Elige respetando, en este orden de importancia: requisitos del día,
        máximo de semanas seguidas, fase y contexto. Si con todo junto no
        queda ninguno, primero se abre la fase, después el contexto, y recién
        al final se relaja una regla.
        """
        ctx_tipo = CONTEXTO_POR_TIPO.get(tipo_dia, "gimnasia")
        etapas = (
            lambda: self.candidatos(contexto, fase),
            lambda: self.candidatos(contexto, "normal"),
            lambda: [b for b in self._bloques if contexto in b.contexto],
            lambda: self.candidatos(ctx_tipo, fase),
        )
        for con_requisito, con_racha in ((True, True), (True, False),
                                          (False, True), (False, False)):
            for etapa in etapas:
                pool = [b for b in etapa() if b.id not in usados]
                if con_requisito and requiere:
                    pool = [b for b in pool if self.cumple_requisitos(b, requiere)]
                if con_racha:
                    pool = [b for b in pool if not self.rompe_racha(b, semana, historial_dia)]
                if pool:
                    return self._mejor(pool, semana, historial_dia, familias_semana)
        # Último recurso: repetir un bloque dentro de la semana.
        return self._mejor(self.candidatos(contexto, fase) or self._bloques,
                           semana, historial_dia, familias_semana)

    def _armar_core(self, b: BloqueCore, contexto: str, fase: str) -> CoreBlock:
        return CoreBlock(
            header=self.header_de(contexto),
            formato_linea=b.formato_linea,
            ejercicios=[CoreExercise(nombre=l, intensidad="", categoria=b.id)
                        for l in b.lineas],
            id=b.id,
            contexto=contexto,
            fase=fase,
        )

    # ─── Selección ─────────────────────────────────────────────

    def elegir_semana(self, dias: list, numero_semana: int, fase_semana: str = "",
                      historial: dict[str, dict[int, str]] | None = None) -> list[CoreBlock]:
        """
        Elige el core de todos los días de una semana ya armada.

        historial: {tipo de día: {semana: id del bloque}} con lo que salió en
        las semanas anteriores. Se actualiza con esta semana, así que se puede
        encadenar semana tras semana (es lo que hace el WeekBuilder).
        """
        historial = {} if historial is None else historial
        usados: set[str] = set()
        familias_semana: frozenset[str] = frozenset()
        cores = []
        for dia in dias:
            tipo = getattr(dia, "tipo", None)
            clave = tipo.name if tipo is not None else f"DIA_{dia.numero}"
            ctx = contexto_del_dia(dia)
            fase = fase_del_dia(dia, fase_semana)
            historial_dia = historial.setdefault(clave, {})
            b = self._elegir(ctx, fase, self.requisitos_del_dia(dia), tipo,
                             numero_semana, historial_dia, usados, familias_semana)
            usados.add(b.id)
            familias_semana = familias_semana | b.familias
            historial_dia[numero_semana] = b.id
            cores.append(self._armar_core(b, ctx, fase))
        return cores

    def reset_semana(self):
        """Olvida los bloques usados por seleccionar() (inicio de cada semana)."""
        self._usados_semana = set()

    def seleccionar(
        self,
        tipo_dia: TipoDia,
        seed: int | None = None,
        *,
        contexto: str | None = None,
        fase: str = "normal",
        numero_semana: int | None = None,
        requiere: tuple[str, ...] = (),
        bloque_id: str | None = None,
    ) -> CoreBlock:
        """
        Elige el bloque de un día suelto, sin historial de semanas anteriores
        (para eso está elegir_semana). No repite bloques entre llamadas hasta
        reset_semana().

        Args:
            tipo_dia: tipo de día; da el contexto si no se pasa uno.
            seed: solo se usa para rotar cuando no hay numero_semana.
            contexto: contexto del día (ver contexto_del_dia).
            fase: normal, pico, test o descarga (ver fase_del_dia).
            numero_semana: semana del ciclo; define la rotación.
            requiere: ejercicios de los que tiene que llevar al menos uno.
            bloque_id: fuerza un bloque puntual de la biblioteca.
        """
        ctx = contexto or CONTEXTO_POR_TIPO.get(tipo_dia, "gimnasia")
        if bloque_id:
            elegido = self.por_id(bloque_id)
        else:
            semana = numero_semana if numero_semana else (seed or 0)
            elegido = self._elegir(ctx, fase, requiere, tipo_dia, semana, {},
                                   self._usados_semana)
        self._usados_semana.add(elegido.id)
        return self._armar_core(elegido, ctx, fase)
