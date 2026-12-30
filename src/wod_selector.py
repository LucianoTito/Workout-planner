"""
Selector de WODs del ciclo CrossFit.

Elige el WOD de cada día con los ejercicios de data/wod_movimientos.yaml y los
criterios de data/wod_reglas.yaml:

  1. perfil_del_dia: qué trabaja el día (fuerza, skills, pacing, tests).
  2. Limites: qué no puede ir y cuánto como máximo, juntando las reglas de hoy,
     de mañana, de ayer y las que valen siempre.
  3. El Armador (wod_formatos.py) hace miles de borradores del formato que toca.
  4. _descarte: afuera los que no cumplen algo.
  5. _Puntaje: ordena los que quedan y se sortea entre los mejores.

El WOD de un día depende de los anteriores, así que la semana se arma con una
SemanaDeWods, que va guardando lo que se acepta. El sorteo es determinista: misma
semana y mismos WODs aceptados, mismo resultado.

Lo que Brisa ya hizo sale de data/wod_biblioteca.yaml (2026) y de
data/wod_historial.yaml, donde el CLI anota cada semana que se exporta.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from random import Random

import yaml

from src.core_selector import contexto_del_dia, fase_del_dia
from src.models import DiaEntrenamiento, SemanaEntrenamiento, Wod
from src.videos import BibliotecaVideos
from src.wod_formatos import Armador, Borrador, Ejercicio, Pedido, Redactor


# Borradores que se prueban por día. Con menos encuentra igual, pero elige peor.
INTENTOS = 20_000

_BISAGRA = re.compile(r"sumo|deadlift|peso muerto", re.IGNORECASE)
_SENTADILLA = re.compile(r"front squat|back squat", re.IGNORECASE)
_TRACCION = re.compile(r"c2b|chest|pull-?ups", re.IGNORECASE)
_EMPUJE = re.compile(r"ring dips", re.IGNORECASE)
_TEST = re.compile(r"\bRE-TEST\b|\bTEST\b|Testeo")
_T2B_EN_EL_WOD = "volumen dentro del WOD"


def lunes_de(dia: date) -> date:
    return dia - timedelta(days=dia.weekday())


def _leer(ruta: Path) -> dict:
    with open(ruta, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


# ═══════════════════════════════════════════════════════════════
# QUÉ TIENE EL DÍA
# ═══════════════════════════════════════════════════════════════

@dataclass(frozen=True)
class PerfilDia:
    """Lo que las reglas necesitan saber de un día."""
    tiene: frozenset[str]            # bisagra, sentadilla... (ver `hoy` en las reglas)
    contexto: str                    # el mismo que usa el core
    fase: str                        # normal, test o descarga


def perfil_del_dia(dia: DiaEntrenamiento, fase_semana: str) -> PerfilDia:
    """Lee un día ya armado por el WeekBuilder."""
    fuerza = " ".join(ej.nombre for ej in dia.musculacion)
    superior = " ".join(ej.nombre for ej in dia.brazos)
    skills = f"{dia.skill_nombre} {dia.skill_nombre_2}"
    textos = [dia.skill_gimnastico, dia.skill_gimnastico_2, dia.skill_cj,
              *(ej.display for ej in dia.musculacion + dia.brazos)]
    if dia.pacing:
        textos += [dia.pacing.formato, dia.pacing.bloque1, dia.pacing.metrica]
    textos = " ".join(textos)

    condiciones = {
        "bisagra": _BISAGRA.search(fuerza),
        "sentadilla": _SENTADILLA.search(fuerza),
        "traccion": _TRACCION.search(skills) or _TRACCION.search(superior),
        "empuje": _EMPUJE.search(superior),
        "cj": dia.skill_cj,
        "hsw": "SKILL HSW" in (dia.skill_nombre, dia.skill_nombre_2),   # el toque corto no
        "pliometria": dia.pliometria and dia.pliometria.series > 0,
        "pacing": dia.pacing,
        "t2b": _T2B_EN_EL_WOD in textos,
        "test": _TEST.search(textos) or any(ej.porcentaje_rm == 100 for ej in dia.musculacion),
    }
    fase = fase_del_dia(dia, fase_semana)
    return PerfilDia(
        tiene=frozenset(nombre for nombre, valor in condiciones.items() if valor),
        contexto=contexto_del_dia(dia),
        fase=fase if fase in ("test", "descarga") else "normal",
    )


@dataclass
class Limites:
    """Lo que puede llevar el WOD de un día, con todas las reglas ya juntas."""
    fuera: dict[str, str] = field(default_factory=dict)      # patrón o ejercicio → por qué
    maximo: dict[str, int] = field(default_factory=dict)     # patrón o ejercicio → reps
    minimo: dict[str, int] = field(default_factory=dict)
    sentadilla_max_pct: float = math.inf                     # % del RM de front squat

    def sumar(self, regla: dict) -> None:
        for que in regla.get("fuera", ()):
            self.fuera.setdefault(que, regla["porque"])
        for que, reps in regla.get("maximo", {}).items():
            self.maximo[que] = min(reps, self.maximo.get(que, reps))
        for que, reps in regla.get("minimo", {}).items():
            self.minimo[que] = max(reps, self.minimo.get(que, reps))
        self.sentadilla_max_pct = min(self.sentadilla_max_pct, regla.get("carga_max_pct", math.inf))

    def por_que_no(self, e: Ejercicio) -> str:
        """El motivo por el que un ejercicio no va ese día, o '' si puede ir."""
        return next((self.fuera[que] for que in (e.id, *sorted(e.patrones)) if que in self.fuera), "")


# ═══════════════════════════════════════════════════════════════
# LO QUE YA HIZO
# ═══════════════════════════════════════════════════════════════

@dataclass(frozen=True)
class WodHecho:
    """Un WOD de la biblioteca o del historial."""
    lunes: date
    dia: int
    lineas: tuple[str, ...]
    ejercicios: frozenset[str]
    volumen: dict[str, int] = field(default_factory=dict, compare=False)
    contexto: str = ""
    formato: str = ""
    evento: str = ""
    resultado: str = ""
    repetible: bool = True
    ultima_vez: date = date.min      # la semana en que lo hizo por última vez

    @classmethod
    def desde_yaml(cls, raw: dict) -> "WodHecho":
        veces = [raw, *raw.get("repetido", ())]
        ultima = max(veces, key=lambda vez: vez["semana"])
        volumen = raw.get("volumen") or {}
        return cls(
            lunes=date.fromisoformat(raw["semana"]), dia=raw["dia"], lineas=tuple(raw["lineas"]),
            ejercicios=frozenset(volumen or raw.get("ejercicios", ())), volumen=volumen,
            contexto=raw.get("contexto", ""), formato=raw.get("formato", ""),
            evento=raw.get("evento", ""), resultado=ultima.get("resultado") or "",
            repetible=raw.get("repetible", True), ultima_vez=date.fromisoformat(ultima["semana"]),
        )


class _Marcas(yaml.SafeLoader):
    """YAML lee 14:20 sin comillas como 860 (base 60). Acá es una marca: queda como texto."""


_INT = "tag:yaml.org,2002:int"
_Marcas.yaml_implicit_resolvers = {
    letra: [par for par in pares if par[0] != _INT]
    for letra, pares in yaml.SafeLoader.yaml_implicit_resolvers.items()}
_Marcas.add_implicit_resolver(_INT, re.compile(r"^\d+$"), list("0123456789"))


class _EnUnaLinea(dict):
    """Para que el volumen se escriba {t2b: 60, run: 500} y no ocupe un renglón por ejercicio."""


yaml.SafeDumper.add_representer(
    _EnUnaLinea, lambda dumper, datos: dumper.represent_mapping("tag:yaml.org,2002:map", datos, flow_style=True))


class HistorialWods:
    """Los WODs elegidos en el CLI, semana por semana (data/wod_historial.yaml)."""

    ENCABEZADO = """\
# ═══════════════════════════════════════════════════════════════
# HISTORIAL DE WODs — lo escribe el CLI al exportar cada semana
# ═══════════════════════════════════════════════════════════════
# Sirve para no repetir ejercicios de más, saber cuáles ya hizo una vez y poder
# repetir un WOD para comparar. Lo único para completar a mano es `resultado`,
# con lo que anote Brisa (por ejemplo: resultado: 14:20). Los WODs de 2026
# están en wod_biblioteca.yaml.
"""

    def __init__(self, ruta: Path):
        self.ruta = ruta
        self._wods: list[dict] = []
        if ruta.exists():
            self._wods = (yaml.load(ruta.read_text(encoding="utf-8"), _Marcas) or {}).get("wods") or []

    def hechos(self) -> list[WodHecho]:
        return [WodHecho.desde_yaml(raw) for raw in self._wods]

    def semana(self, lunes: date) -> dict[int, dict]:
        """Lo guardado de una semana: {número de día: datos del WOD}."""
        return {raw["dia"]: raw for raw in self._wods if raw["semana"] == lunes.isoformat()}

    def guardar(self, lunes: date, wods: dict[int, Wod], contextos: dict[int, str]) -> None:
        """Anota la semana. Si ya estaba la reemplaza, y conserva la marca de los WODs que no cambiaron."""
        antes = self.semana(lunes)
        nuevos = []
        for dia, wod in sorted(wods.items()):
            igual = dia in antes and antes[dia]["lineas"] == wod.lineas
            que_lleva = {"volumen": _EnUnaLinea(wod.volumen)} if wod.volumen else {
                "ejercicios": list(wod.ejercicios)}
            nuevos.append({
                "semana": lunes.isoformat(), "dia": dia,
                "resultado": antes[dia].get("resultado") if igual else None,
                "contexto": contextos[dia], "formato": wod.formato, "origen": wod.origen,
                "lineas": list(wod.lineas), **que_lleva,
            })
        otras = [raw for raw in self._wods if raw["semana"] != lunes.isoformat()]
        for raw in otras:
            if raw.get("volumen"):
                raw["volumen"] = _EnUnaLinea(raw["volumen"])
        self._wods = sorted(otras + nuevos, key=lambda raw: (raw["semana"], raw["dia"]))
        texto = yaml.safe_dump({"wods": self._wods}, allow_unicode=True, sort_keys=False, width=1000)
        self.ruta.write_text(self.ENCABEZADO + texto.replace("- semana:", "\n- semana:"), encoding="utf-8")


# ═══════════════════════════════════════════════════════════════
# SELECTOR
# ═══════════════════════════════════════════════════════════════

class WodSelector:
    """Reglas, ejercicios e historial. Para armar una semana: `semana()`."""

    def __init__(self, base_dir: str = ".", intentos: int = INTENTOS):
        data = Path(base_dir) / "data"
        self.reglas = _leer(data / "wod_reglas.yaml")
        self.atleta: str = self.reglas["atleta"]
        self.intentos = intentos
        self.videos = BibliotecaVideos(str(data / "videos.yaml"))
        self.historial = HistorialWods(data / "wod_historial.yaml")
        self.biblioteca = [WodHecho.desde_yaml(raw) for raw in _leer(data / "wod_biblioteca.yaml")["wods"]]

        movimientos = _leer(data / "wod_movimientos.yaml")["movimientos"]
        self.ejercicios = {raw["id"]: Ejercicio.desde_yaml(raw) for raw in movimientos}
        self.no_van = {raw["id"]: raw["motivo"] for raw in movimientos if not raw.get("activo", True)}
        self.activos = [e for e in self.ejercicios.values() if e.id not in self.no_van]

        self.armador = Armador(self.reglas, self.activos)
        self.redactor = Redactor(self.reglas)
        self._grupos = {e.id: {nombre for nombre, patrones in self.reglas["grupos"].items()
                               if e.patrones & set(patrones)} for e in self.activos}
        self._afinidades: dict[tuple[str, str], float] = {}

    def semana(self, semana: SemanaEntrenamiento, lunes: date) -> "SemanaDeWods":
        return SemanaDeWods(self, semana, lunes)

    def hechos(self) -> list[WodHecho]:
        """Todo lo que hizo, de la biblioteca y del historial."""
        return self.biblioteca + self.historial.hechos()

    def afinidad(self, e: Ejercicio, contexto: str) -> float:
        """
        En qué parte de los WODs de ese tipo de día usó Luciano el ejercicio. Los
        que nunca usó toman la mitad de lo que usó los parecidos.
        """
        clave = (e.id, contexto)
        if clave not in self._afinidades:
            del_contexto = [w.ejercicios for w in self.biblioteca if w.contexto == contexto]

            def usos(x: Ejercicio) -> float:
                return sum(x.id in ejercicios for ejercicios in del_contexto) / max(1, len(del_contexto))

            if e.origen == "historial":
                valor = usos(e)
            else:
                parecidos = [usos(x) for x in self.activos if x.origen == "historial"
                             and x.modalidad == e.modalidad and x.patrones & e.patrones]
                media = sum(parecidos) / len(parecidos) if parecidos else 0.05
                valor = media * self.reglas["puntaje"]["afinidad_sin_historial"]
            self._afinidades[clave] = valor
        return self._afinidades[clave]

    def vuelve_cada(self, e: Ejercicio) -> float:
        """Cada cuántas semanas volvía el ejercicio en las planillas de 2026, con un máximo."""
        lunes = [w.lunes for w in self.biblioteca]
        semanas = (max(lunes) - min(lunes)).days // 7 + 1
        usos = sum(e.id in w.ejercicios for w in self.biblioteca)
        return min(self.reglas["puntaje"]["vuelta_max_semanas"], semanas / usos if usos else math.inf)

    def grupos(self, e: Ejercicio) -> set[str]:
        """Empuje, tracción o pierna."""
        return self._grupos[e.id]

    def volumen_total(self, por_ejercicio: dict[str, int]) -> Counter:
        """Suma las reps por ejercicio y también por patrón (la carrera, en metros)."""
        total = Counter(por_ejercicio)
        for ident, reps in por_ejercicio.items():
            e = self.ejercicios[ident]
            for patron in e.patrones:
                total[patron] += reps * (e.metros if patron == "carrera" else 1)
        return total

    def links(self, nombrados: list[tuple[str, Ejercicio | None]]) -> dict[str, str]:
        """El video de cada línea con un ejercicio que no estaba en los WODs de 2026."""
        return {linea: self.videos.por_id(e.id).url
                for linea, e in nombrados if e and e.origen != "historial"}

    def wod_a_mano(self, lineas: list[str], origen: str, formato: str = "") -> Wod:
        """Un WOD con las líneas de Luciano: reconoce los ejercicios y les pone el video."""
        videos = [(linea, self.videos.de_linea(linea)) for linea in lineas]
        nombrados = [(linea, self.ejercicios[v.id]) for linea, v in videos if v and v.id in self.ejercicios]
        return Wod(list(lineas), self.links(nombrados), list(dict.fromkeys(e.id for _, e in nombrados)),
                   formato=formato, origen=origen)


class SemanaDeWods:
    """Los WODs de una semana: lo ya elegido y lo que se puede elegir cada día."""

    def __init__(self, selector: WodSelector, semana: SemanaEntrenamiento, lunes: date):
        self._s = selector
        self._reglas = selector.reglas
        self.lunes = lunes
        self.numero = semana.numero_semana
        self.dias = {dia.numero: perfil_del_dia(dia, semana.fase) for dia in semana.dias}
        self.elegidos: dict[int, Wod] = {}
        self._rm = {rm: semana.atleta.rm.get(rm) or math.inf
                    for rm in ("clean_and_jerk", "front_squat", "sumo_deadlift")}
        self._hechos = [w for w in selector.hechos() if w.lunes < lunes]
        hace = timedelta(weeks=self._reglas["armado"]["semanas_sin_uno_parecido"])
        self._recientes = [w.ejercicios for w in self._hechos if w.lunes >= lunes - hace]
        self._mostrados: dict[int, list[frozenset[str]]] = {n: [] for n in self.dias}
        self._turno = dict.fromkeys(self.dias, 0)
        self._busquedas: dict[tuple, list[Borrador]] = {}

    # ─── Para el CLI ───────────────────────────────────────────

    def sugerir(self, dia: int, otro_formato: bool = False) -> Wod | None:
        """
        El mejor WOD para ese día que todavía no se mostró, o None si no queda
        ninguno que cumpla. Con `otro_formato` pasa al formato siguiente.
        """
        formatos = self.formatos(dia)
        if otro_formato:
            self._turno[dia] += 1
        for _ in formatos:
            formato = formatos[self._turno[dia] % len(formatos)]
            borrador = self._sin_mostrar(dia, self._buscar(dia, formato))
            if borrador:
                self._mostrados[dia].append(frozenset(e.id for e in borrador.ejercicios))
                return self._a_wod(borrador)
            self._turno[dia] += 1
        return None

    def aceptar(self, dia: int, wod: Wod) -> None:
        self.elegidos[dia] = wod

    def guardar(self) -> None:
        """Anota en el historial los WODs elegidos."""
        contextos = {dia: perfil.contexto for dia, perfil in self.dias.items()}
        self._s.historial.guardar(self.lunes, self.elegidos, contextos)

    def guardados(self) -> dict[int, Wod]:
        """
        Los WODs que esta semana ya tiene en el historial. Si se generó con otra
        cantidad de días no sirven: estaban pensados para otro reparto.
        """
        guardados, semana = {}, self._s.historial.semana(self.lunes)
        if any(dia not in self.dias or raw["contexto"] != self.dias[dia].contexto for dia, raw in semana.items()):
            return {}
        for dia, raw in semana.items():
            guardados[dia] = self._s.wod_a_mano(raw["lineas"], raw["origen"], raw["formato"])
            if raw.get("volumen"):
                guardados[dia].volumen = dict(raw["volumen"])
                guardados[dia].ejercicios = list(raw["volumen"])
        return guardados

    def a_mano(self, lineas: list[str], original: Wod | None = None) -> Wod:
        """Un WOD escrito por Luciano, o uno generado (`original`) que modificó."""
        if original and lineas == original.lineas:
            return original
        return self._s.wod_a_mano(lineas, "modificado" if original else "escrito",
                                  original.formato if original else "")

    def avisos(self, dia: int, wod: Wod) -> list[str]:
        """Por qué convendría cambiar algo de un WOD escrito a mano. Solo avisa."""
        limites, avisos = self._limites(dia), []
        for ident in wod.ejercicios:
            e = self._s.ejercicios[ident]
            motivo = self._s.no_van.get(ident) or limites.por_que_no(e)
            if motivo:
                avisos.append(f"{e.nombre}: {motivo}")
        return avisos

    def para_repetir(self, dia: int) -> list[WodHecho]:
        """
        WODs viejos para hacer de nuevo y comparar la marca: los que respetan las
        reglas del día, primero los que tienen marca y los más viejos.
        """
        repetir = self._reglas["repetir_wod"]
        ya = sum(w.origen == "repetido" for w in self.elegidos.values())
        if self.dias[dia].fase != "normal" or ya >= repetir["maximo_por_semana"]:
            return []
        hasta = self.lunes - timedelta(weeks=repetir["semanas_minimas"])
        limites = self._limites(dia)
        limites.minimo.clear()       # el mínimo de T2B se puede cubrir otro día
        # Si ya lo repitió, cuenta la última vez.
        ultimos = {frozenset(w.volumen.items()): w for w in sorted(self._hechos, key=lambda w: w.ultima_vez)}

        def sirve(w: WodHecho) -> bool:
            return (w.repetible and bool(w.volumen) and w.ultima_vez <= hasta
                    and not any(ident in self._s.no_van or limites.por_que_no(self._s.ejercicios[ident])
                                for ident in w.ejercicios)
                    and not self._se_pasa(w.volumen, limites))

        return sorted(filter(sirve, ultimos.values()), key=lambda w: (not w.resultado, w.ultima_vez))

    def repetir(self, hecho: WodHecho) -> Wod:
        """El mismo WOD, con la marca anterior al final."""
        lineas = list(hecho.lineas)
        if hecho.resultado:
            lineas.append(f"Marca del {hecho.ultima_vez:%d/%m}: {hecho.resultado}")
        wod = self._s.wod_a_mano(lineas, "repetido", hecho.formato)
        wod.ejercicios, wod.volumen = list(hecho.volumen), dict(hecho.volumen)
        return wod

    # ─── Qué formato toca ──────────────────────────────────────

    def formatos(self, dia: int) -> list[str]:
        """
        Los formatos posibles, primero el que toca esta semana del ciclo. Después
        siguen los de los otros días con el mismo estímulo. En una semana normal
        no se repite ninguno.
        """
        semana, fase = self._reglas["semana"], self.dias[dia].fase
        if fase != "normal":
            lista, desde = semana[fase]["formatos"], dia - 1
        else:
            lista, desde = semana["dias"][dia]["formatos"], self.numero - 1
        desde %= len(lista)
        orden = lista[desde:] + lista[:desde]
        if fase == "normal":
            orden += [f for d in semana["dias"].values() for f in d["formatos"]
                      if d["estimulo"] == semana["dias"][dia]["estimulo"]]
            usados = {w.formato for n, w in self.elegidos.items() if n != dia}
            orden = [f for f in orden if f not in usados] or orden
        return list(dict.fromkeys(orden))

    def _es_fuerte(self, dia: int) -> bool:
        return (self.dias[dia].fase == "normal"
                and self._reglas["semana"]["dias"][dia]["estimulo"] == "fuerte")

    def _cuantos(self, dia: int, formato: str) -> tuple[int, int]:
        """
        Cuántos ejercicios lleva. Los WODs de 4 o más son la menor parte de la
        semana y se los van turnando los días cuyo formato lo permite.
        """
        rango = {f: datos["movimientos"] for f, datos in self._reglas["formatos"].items()}
        desde, hasta = rango[formato]
        if desde >= 4 or hasta < 4:
            return desde, hasta
        previstos = {n: self.formatos(n)[0] for n in self.dias if n > dia and n not in self.elegidos}
        previstos[dia] = formato
        lugares = self._reglas["cantidad"]["cuatro_o_mas_por_semana"][len(self.dias)]
        lugares -= sum(len(w.ejercicios) >= 4 for n, w in self.elegidos.items() if n != dia)
        lugares -= sum(rango[f][0] >= 4 for f in previstos.values())
        pueden = sorted((n for n, f in previstos.items() if rango[f][0] < 4 <= rango[f][1]),
                        key=lambda n: (n + self.numero) % len(self.dias))
        return (4, hasta) if dia in pueden[:max(0, lugares)] else (desde, 3)

    # ─── Reglas del día ────────────────────────────────────────

    def _limites(self, dia: int) -> Limites:
        limites, impacto = Limites(), self._reglas["impacto"]
        limites.sumar(self._reglas["volumen"])
        limites.sumar({"maximo": {"carrera": impacto["carrera_total_max_m"],
                                  "salto": impacto["saltos_soga_max"],
                                  "salto_cajon": impacto["saltos_cajon_max"]}})
        for cuando, n in (("hoy", dia), ("manana", dia + 1), ("ayer", dia - 1)):
            perfil = self.dias.get(n)
            for regla in self._reglas[cuando] if perfil else ():
                if set(regla["si"]) <= perfil.tiene:
                    limites.sumar(regla)
        return limites

    def _se_pasa(self, volumen: dict[str, int], limites: Limites) -> str:
        """Qué máximo o mínimo no cumple un volumen, o ''."""
        total = self._s.volumen_total(volumen)
        for que, reps in limites.maximo.items():
            if total[que] > reps:
                return f"más de {reps} de {que}"
        for que, reps in limites.minimo.items():
            if total[que] < reps:
                return f"menos de {reps} de {que}"
        if total["carrera"] and total["salto"] > self._reglas["impacto"]["saltos_soga_max_con_carrera"]:
            return "muchos saltos con carrera"
        return ""

    def _conocidos(self) -> set[str]:
        """Los ejercicios que ya hizo en algún WOD."""
        return {ident for w in self._hechos for ident in w.ejercicios} | {
            ident for w in self.elegidos.values() for ident in w.ejercicios}

    def _es_debut(self, e: Ejercicio, conocidos: set[str]) -> bool:
        return e.origen == "nuevo" and e.id not in conocidos

    def _permitidos(self, dia: int, limites: Limites, conocidos: set[str]) -> list[Ejercicio]:
        """Los ejercicios que pueden ir ese día."""
        repetibles = set(self._reglas["armado"]["puede_repetir_de_ayer"])
        ayer = {self._s.ejercicios[ident].patrones
                for ident in getattr(self.elegidos.get(dia - 1), "ejercicios", ())}
        debutan = dia in self._reglas["nuevos"]["dias"]
        return [e for e in self._s.activos
                if not limites.por_que_no(e)
                and (e.patrones not in ayer or e.patrones & repetibles)
                and (debutan or not self._es_debut(e, conocidos))]

    # ─── Búsqueda ──────────────────────────────────────────────

    def _buscar(self, dia: int, formato: str) -> list[Borrador]:
        """Los borradores que cumplen todo: primero los mejores, sorteados, y después el resto."""
        otros = tuple((n, *w.ejercicios) for n, w in sorted(self.elegidos.items()) if n != dia)
        clave = (dia, formato, otros)
        if clave not in self._busquedas:
            cuantos = self._cuantos(dia, formato)
            encontrados = self._probar(dia, formato, cuantos)
            if not encontrados and cuantos[0] >= 4:      # con 4 no entra: prueba con menos
                encontrados = self._probar(dia, formato, None)
            self._busquedas[clave] = encontrados
        return self._busquedas[clave]

    def _probar(self, dia: int, formato: str, cuantos: tuple[int, int] | None) -> list[Borrador]:
        fase = self._reglas["semana"].get(self.dias[dia].fase, {})
        limites, conocidos = self._limites(dia), self._conocidos()
        permitidos = self._permitidos(dia, limites, conocidos)
        pedido = Pedido(
            formato, permitidos, [e for e in permitidos if e.id in limites.minimo], cuantos,
            minutos=fase.get("minutos"), trabajo=fase.get("trabajo"),
        )
        puntaje = _Puntaje(self, dia, conocidos)
        rng = Random(f"{self.lunes}-{dia}-{formato}")
        mejores: dict[frozenset[str], tuple[float, Borrador]] = {}
        for _ in range(self._s.intentos):
            b = self._s.armador.armar(pedido, rng)
            if b is None or self._descarte(b, limites, conocidos, pedido.minutos):
                continue
            clave = frozenset(e.id for e in b.ejercicios)
            puntos = puntaje.de(b)
            if clave not in mejores or puntos > mejores[clave][0]:
                mejores[clave] = (puntos, b)
        ordenados = sorted(mejores.values(), key=lambda par: -par[0])
        corte = ordenados[0][0] - self._reglas["puntaje"]["margen_sorteo"] if ordenados else 0
        buenos = [b for puntos, b in ordenados if puntos >= corte]
        rng.shuffle(buenos)
        return buenos + [b for puntos, b in ordenados if puntos < corte]

    def _descarte(self, b: Borrador, limites: Limites, conocidos: set[str],
                  minutos: tuple[int, int] | None) -> str:
        """Qué regla rompe el borrador, o '' si sirve."""
        formato, armado = self._reglas["formatos"][b.formato], self._reglas["armado"]
        ejercicios = b.ejercicios
        desde, hasta = minutos or formato["minutos"]
        if not desde * 60 <= b.segundos <= hasta * 60:
            return "duración"
        se_pasa = self._se_pasa(b.volumen(), limites)
        if se_pasa:
            return se_pasa
        if len(ejercicios) == 2 and not armado["de_a_dos_mismo_grupo"]:
            if self._s.grupos(ejercicios[0]) & self._s.grupos(ejercicios[1]):
                return "los dos cargan lo mismo"
        if self._es_parecido(ejercicios):
            return "parecido a uno reciente"
        if len(frozenset().union(*(e.implementos for e in ejercicios))) > armado["implementos"]:
            return "muchos implementos"
        if len(frozenset().union(*(e.patrones for e in ejercicios))) < 2:
            return "un solo patrón"
        if sum(self._es_debut(e, conocidos) for e in ejercicios) > self._reglas["nuevos"]["por_wod"]:
            return "muchos nuevos"
        if formato.get("lleva_cardio") and not any(e.modalidad == "M" for e in ejercicios):
            return "sin cardio"
        if b.vueltas and not all(formato["vueltas"][0] <= v <= formato["vueltas"][1] for v in b.vueltas):
            return "vueltas"
        return self._descarte_por_peso(b, limites) or self._descarte_por_ronda(b, formato)

    def _es_parecido(self, ejercicios: list[Ejercicio]) -> bool:
        """Comparte más de la mitad de los ejercicios con otro WOD reciente o de esta semana."""
        propios = {e.id for e in ejercicios}
        otros = self._recientes + [set(w.ejercicios) for w in self.elegidos.values()]
        return any(2 * len(propios & otro) > max(len(propios), len(otro)) for otro in otros)

    def _descarte_por_peso(self, b: Borrador, limites: Limites) -> str:
        """Pierna liviana en los días de sentadilla, y menos reps con la barra pesada."""
        volumen = b.volumen()
        for item in b.items:
            e, kg = item.ejercicio, item.kg * (2 if item.ejercicio.par else 1)
            if "sentadilla" in e.patrones and kg / self._rm["front_squat"] * 100 > limites.sentadilla_max_pct:
                return "sentadilla pesada"
            if "barra" in e.elementos and kg:
                rm = ("clean_and_jerk" if e.patrones & {"olimpico", "empuje_v"}
                      else "front_squat" if "sentadilla" in e.patrones else "sumo_deadlift")
                for tope in self._reglas["volumen"]["con_barra"]:
                    if kg / self._rm[rm] * 100 >= tope["desde_pct"] and volumen[e.id] > tope["maximo"]:
                        return "muchas reps con barra pesada"
        return ""

    def _descarte_por_ronda(self, b: Borrador, formato: dict) -> str:
        """Lo que se mira ejercicio por ejercicio dentro de cada ronda."""
        desde, hasta = formato.get("estacion_seg", self._reglas["armado"]["estacion_seg"])
        parte = formato.get("parte_del_unbroken", math.inf)
        for item in b.por_ronda:
            maximo = self._reglas["tiempo"]["unbroken"].get(item.ejercicio.id, math.inf)
            if item.cantidad > parte * maximo:
                return "serie muy larga"
            if "carrera" in item.ejercicio.patrones and b.formato != "emom":
                continue
            if not desde <= item.segundos <= hasta:
                return "estación muy corta o muy larga"
        return ""

    def _sin_mostrar(self, dia: int, borradores: list[Borrador]) -> Borrador | None:
        """El primero que cambie al menos la mitad de los ejercicios de los que ya se vieron."""
        vistos = self._mostrados[dia]

        def distinto(b: Borrador) -> bool:
            propios = {e.id for e in b.ejercicios}
            return all(len(propios & v) * 2 <= len(propios) for v in vistos)

        nuevos = [b for b in borradores if frozenset(e.id for e in b.ejercicios) not in vistos]
        return next(filter(distinto, nuevos), None) or next(iter(nuevos), None)

    # ─── De borrador a WOD ─────────────────────────────────────

    def _a_wod(self, b: Borrador) -> Wod:
        lineas = self._s.redactor.escribir(b)
        debutan = [e.nombre for e in b.ejercicios if self._es_debut(e, self._conocidos())]
        detalle = [f"unos {round(b.segundos / 60)} min"]
        if b.formato in ("intervalos", "on_off"):
            trabaja, ventana = b.trabajo
            detalle.append(f"trabaja {_minutos(trabaja)} de cada {_minutos(ventana)}")
        elif b.formato in ("amrap", "amrap_partes"):
            detalle.append(f"unas {' y '.join(str(round(v)) for v in b.vueltas)} vueltas")
        if debutan:
            detalle.append(f"primera vez: {', '.join(debutan)}")
        return Wod([linea for linea, _ in lineas], self._s.links(lineas), [e.id for e in b.ejercicios],
                   dict(b.volumen()), b.formato, "generado", " · ".join(detalle))


def _minutos(segundos: float) -> str:
    """175 → '2:55'."""
    return f"{int(segundos // 60)}:{int(segundos % 60):02d}"


class _Puntaje:
    """Puntúa los borradores de un día (sección `puntaje` de las reglas)."""

    PIERNA = {"sentadilla", "bisagra"}

    def __init__(self, semana: SemanaDeWods, dia: int, conocidos: set[str]):
        self._s = semana._s
        self._pesos = semana._reglas["puntaje"]
        self._perfil = semana.dias[dia]
        self._es_debut = lambda e: semana._es_debut(e, conocidos)
        self._quiere_debut = dia in semana._reglas["nuevos"]["dias"]
        self._por_ejercicio = {
            e.id: self._propio(e, semana, dia) for e in self._s.activos}

    def _propio(self, e: Ejercicio, semana: SemanaDeWods, dia: int) -> float:
        """Lo que suma o resta un ejercicio por sí solo, sin mirar con qué va."""
        p, tiene = self._pesos, self._perfil.tiene
        otros = [w.ejercicios for n, w in semana.elegidos.items() if n != dia]
        en_la_semana = sum(e.id in ejercicios for ejercicios in otros)
        patrones = Counter(patron for ejercicios in otros for ident in ejercicios
                           for patron in self._s.ejercicios[ident].patrones)
        ultima = max((w.lunes for w in semana._hechos if e.id in w.ejercicios), default=None)
        semanas = 0 if en_la_semana else (semana.lunes - ultima).days // 7 if ultima else None
        vuelta = 0 if semanas is None else min(1, semanas / self._s.vuelve_cada(e) - 1)

        puntos = (p["ya_salio_en_la_semana"] * en_la_semana
                  + p["vuelta"] * vuelta
                  # En promedio: un wall ball no tiene que pagar por empuje y por pierna.
                  + p["patron_en_la_semana"] * sum(patrones[x] for x in e.patrones) / len(e.patrones))
        if semana._es_fuerte(dia) and e.suave:
            puntos += p["suave_en_dia_fuerte"]
        if tiene & self.PIERNA:
            puntos += p["pierna_en_dia_de_basico"] * bool(e.patrones & self.PIERNA)
            puntos += p["cajon_en_dia_de_basico"] * ("salto_cajon" in e.patrones)
        # Estos valores están pensados para un WOD de 3 ejercicios.
        puntos *= 3
        return puntos + p["afinidad"] * self._s.afinidad(e, self._perfil.contexto)

    def de(self, b: Borrador) -> float:
        p, tiene = self._pesos, self._perfil.tiene
        ejercicios = b.ejercicios
        puntos = sum(self._por_ejercicio[e.id] for e in ejercicios) / len(ejercicios)

        vecinos = b.vecinos()
        for a, z in vecinos:
            puntos += 3 / len(vecinos) * (
                p["vecinos_mismo_patron"] * len(a.patrones & z.patrones)
                + p["vecinos_mismo_grupo"] * len(self._s.grupos(a) & self._s.grupos(z)))
        repetidos = Counter(patron for e in ejercicios for patron in e.patrones)
        puntos += p["patron_repetido_en_el_wod"] * sum(n - 1 for n in repetidos.values())

        modalidades = len({e.modalidad for e in ejercicios})
        puntos += {3: p["tres_modalidades"], 1: p["una_modalidad"]}.get(modalidades, 0)
        if len(frozenset().union(*(e.implementos for e in ejercicios))) > 1:
            puntos += p["dos_implementos"]
        if "pacing" in tiene:
            puntos += p["bici_en_dia_de_pacing"] * sum("bici" in e.patrones for e in ejercicios)
        if {"hsw", "cj"} <= tiene:
            puntos += p["empuje_en_dia_de_hsw_y_cj"] * sum("empuje_v" in e.patrones for e in ejercicios)

        for e in ejercicios:         # burpees over the bar: solo si ya hay una barra
            if "piso" in e.patrones and e.elementos:
                acompanado = any(e.elementos & x.elementos for x in ejercicios if x is not e)
                puntos += p["burpee_con_su_elemento"] * (1 if acompanado else -1)
        if b.remate and b.remate.ejercicio.modalidad == "W":
            puntos += p["remate_con_carga"]
        if self._quiere_debut and any(map(self._es_debut, ejercicios)):
            puntos += 100
        return puntos
