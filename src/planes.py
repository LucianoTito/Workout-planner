"""
Los planes de cada atleta, para el menú: qué hay, de quién es y cuánto dura.

Junta los dos motores en una sola lista. El que usa el menú no tiene por qué saber
cuál es cuál: `Plan.es_ciclo` lo dice, y main.py llama al que corresponde.
"""

import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import yaml

from src.progression_loader import ProgressionLoader

MESOCICLO, MACROCICLO = "Mesociclo", "Macrociclo"
SEMANAS_MESOCICLO = 4       # con más semanas que estas ya es un macrociclo

# Secciones donde los kilos no son la carga de un ejercicio de fuerza
SIN_CARGAS = ("CALENTAMIENTO", "WOD", "METCON", "FINISHER", "TEST DEL GLÚTEO", "PLAN B")
_KG = re.compile(r"(?:\d×)?\d+(?:,\d+)? kg(?:/lado| por lado| por mancuerna)?")


@dataclass(frozen=True)
class Plan:
    clave: str              # archivo de data/bloques/ sin .yaml, o carpeta del ciclo
    nombre: str
    atleta: str
    semanas: int
    inicio: date | None = None
    es_ciclo: bool = False  # True: ciclo CrossFit, con cargas por % de RM

    @property
    def tipo(self) -> str:
        return MACROCICLO if self.semanas > SEMANAS_MESOCICLO else MESOCICLO


def listar_planes(base: str = ".", al_saltear=None) -> list[Plan]:
    """
    El ciclo CrossFit vigente y los planes de data/bloques/, del más nuevo al más
    viejo (los que no tienen `inicio`, al final). Un YAML con errores se saltea y se
    avisa con `al_saltear(nombre_de_archivo, error)`.
    """
    loader = ProgressionLoader(str(Path(base) / "data" / "progresiones"))
    planes = [Plan(clave=loader.ciclo, nombre=loader.meta.get("nombre", loader.ciclo),
                   atleta=loader.meta.get("atleta", ""), semanas=len(loader.resumen_ciclo()),
                   inicio=_fecha(loader.meta.get("inicio")), es_ciclo=True)]

    for ruta in sorted((Path(base) / "data" / "bloques").glob("*.yaml")):
        try:
            meta = yaml.safe_load(ruta.read_text(encoding="utf-8"))["meta"]
            planes.append(Plan(clave=ruta.stem, nombre=meta["nombre"], atleta=meta.get("atleta", ""),
                               semanas=int(meta["total_semanas"]), inicio=_fecha(meta.get("inicio"))))
        except (yaml.YAMLError, KeyError, TypeError, ValueError) as e:
            if al_saltear:
                al_saltear(ruta.name, e)
    return sorted(planes, key=lambda p: p.inicio or date.min, reverse=True)


def _fecha(valor) -> date | None:
    """Acepta 2026-12-28 con o sin comillas."""
    return valor if isinstance(valor, date) else date.fromisoformat(valor) if valor else None


def cargas_por_semana(builder) -> list[tuple[str, list[str]]]:
    """
    [(ejercicio, [kilos de la S1, S2...])] con lo que dice el YAML del plan. Toma la
    primera carga de cada semana y "—" si esa semana no hay una escrita. Un ejercicio
    con cargas distintas en dos días sale una vez por día, con el día al lado.
    """
    prog = builder.program
    if prog.variantes:
        claves = prog.variantes[prog.variante_default].dias
    else:
        claves = list(prog.dias)

    filas = []      # (ejercicio, día, kilos)
    for clave in claves:
        for seccion in prog.dias[clave].secciones:
            if seccion.header.upper().startswith(SIN_CARGAS):
                continue
            for ejercicio in seccion.ejercicios:
                kilos = [_kilos(texto) for texto in ejercicio.semanas]
                repetida = any(e == ejercicio.nombre and k == kilos for e, _, k in filas)
                if any(k != "—" for k in kilos) and not repetida:
                    filas.append((ejercicio.nombre, prog.dias[clave].titulo, kilos))

    nombres = [e for e, _, _ in filas]
    return [(f"{e} · {dia}" if nombres.count(e) > 1 else e, kilos) for e, dia, kilos in filas]


def _kilos(texto: str) -> str:
    """La primera carga del texto, abreviada para que entre en la tabla."""
    m = _KG.search(texto or "")
    return m.group(0).replace(" por mancuerna", " c/u").replace(" por lado", "/lado") if m else "—"


def rm_estimado(kg: float, reps: int | None) -> float | None:
    """1RM estimado con Epley, la misma cuenta que la planilla "Marcas y RM"."""
    if not reps:
        return None
    return kg if reps == 1 else round(kg * (1 + reps / 30), 1)
