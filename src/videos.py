"""
Biblioteca de videos de ejercicios (data/videos.yaml).

La comparten los dos carriles: el WOD de Brisa y los bloques de cualquier
atleta. Tres formas de usarla:

  · por_id("t2b")        → el video de un ejercicio de wod_movimientos.yaml.
  · de_linea("...")      → el video de una línea de la planilla, por ejemplo
                           "Press de piso con mancuernas — 3×8-12 · RIR 2".
  · buscar("remo polea") → el buscador del CLI.

Para reconocer una línea se comparan palabras, sin mayúsculas, acentos, guiones
ni plurales. La línea tiene que EMPEZAR con el nombre del ejercicio (la dosis de
adelante no cuenta): así una nota como "Superserie: curl W → press" no se
confunde con un ejercicio.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import yaml


_URL = re.compile(r"^https://youtu\.be/[\w-]{11}$")
_PALABRA = re.compile(r"[a-z0-9&]+")

# Lo que va antes del nombre en la planilla: "1' 40 DU", '20"/20" Side plank',
# "18 Cal Assault Bike", "Buy in: 100 DU".
_NUMERO = r"\d+(?:[.,]\d+)?[\"”]?"
_DOSIS = re.compile(
    r"^\s*(?:(?:buy|cash)[ -]?(?:in|out)\s*:\s*)?(?:\d+['’]\s+)?"
    rf"(?:{_NUMERO}(?:\s*[/x×-]\s*{_NUMERO})*\s*)?"
    r"(?:(?:mts?|m|cal|seg|s|reps?)\b\s*)?",
    re.IGNORECASE,
)


def _normalizar(texto: str) -> str:
    """Minúsculas y sin acentos: 'Búlgara' → 'bulgara'."""
    partes = unicodedata.normalize("NFD", texto.lower())
    return "".join(c for c in partes if not unicodedata.combining(c))


def _singular(palabra: str) -> str:
    """'burpees' → 'burpee'. Alcanza con sacar la s: se compara igual de los dos lados."""
    return palabra[:-1] if len(palabra) > 2 and palabra.endswith("s") else palabra


def palabras(texto: str) -> tuple[str, ...]:
    """'Burpees Over the Bar' → ('burpee', 'over', 'the', 'bar')."""
    return tuple(_singular(p) for p in _PALABRA.findall(_normalizar(texto)))


def sin_dosis(linea: str) -> str:
    """'12 Wall Balls' → 'Wall Balls'."""
    return _DOSIS.sub("", linea, count=1)


@dataclass(frozen=True)
class Video:
    """Un ejercicio de la biblioteca."""
    id: str
    nombre: str
    url: str
    canal: str = ""
    grupo: str = ""
    tambien: tuple[str, ...] = ()

    @property
    def nombres(self) -> tuple[str, ...]:
        return (self.nombre, *self.tambien)


class BibliotecaVideos:
    """Carga la biblioteca y encuentra el video de un ejercicio."""

    def __init__(self, ruta: str = "data/videos.yaml"):
        with open(ruta, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}

        self._videos = [
            Video(
                id=str(v.get("id", "")), nombre=str(v.get("nombre", "")),
                url=str(v.get("url", "")), canal=str(v.get("canal", "")),
                grupo=grupo, tambien=tuple(v.get("tambien") or ()),
            )
            for grupo, lista in (data.get("videos") or {}).items()
            for v in lista
        ]
        errores = self._validar()
        if errores:
            raise ValueError(f"{Path(ruta).name} tiene errores:\n  - " + "\n  - ".join(errores))

        self._por_id = {v.id: v for v in self._videos}
        self._por_nombre = {palabras(n): v for v in self._videos for n in v.nombres}
        self._largo_max = max((len(clave) for clave in self._por_nombre), default=0)

    def _validar(self) -> list[str]:
        """Ids y nombres sin repetir y links bien escritos."""
        errores = [] if self._videos else ["no hay videos"]
        ids: set[str] = set()
        urls: dict[str, str] = {}
        nombres: dict[tuple[str, ...], str] = {}
        for v in self._videos:
            if not v.id or v.id in ids:
                errores.append(f"[{v.id or '¿sin id?'}] id vacío o repetido")
            ids.add(v.id)
            if not _URL.match(v.url):
                errores.append(f"[{v.id}] la url tiene que ser https://youtu.be/...: {v.url!r}")
            elif v.url in urls:
                errores.append(f"[{v.id}] mismo video que {urls[v.url]}")
            urls.setdefault(v.url, v.id)
            for nombre in v.nombres:
                clave = palabras(nombre)
                if not clave:
                    errores.append(f"[{v.id}] nombre vacío")
                elif nombres.get(clave, v.id) != v.id:
                    errores.append(f"[{v.id}] {nombre!r} ya es de {nombres[clave]}")
                nombres.setdefault(clave, v.id)
        return errores

    # ─── Consultas ─────────────────────────────────────────────

    def todos(self) -> list[Video]:
        return list(self._videos)

    def por_id(self, video_id: str) -> Video | None:
        return self._por_id.get(video_id)

    def de_linea(self, linea: str) -> Video | None:
        """
        Video del ejercicio con el que empieza la línea, o None. Prueba primero
        con la línea entera, por los nombres que arrancan con números ("90/90").
        """
        return self._empieza_con(linea) or self._empieza_con(sin_dosis(linea))

    def _empieza_con(self, texto: str) -> Video | None:
        """El nombre más largo de la biblioteca que calza con el principio."""
        normal = _normalizar(texto)
        encontradas = list(_PALABRA.finditer(normal))[:self._largo_max]
        if not encontradas or normal[:encontradas[0].start()].strip(" ·-¿¡"):
            return None
        claves = [_singular(m.group()) for m in encontradas]
        for n in range(len(claves), 0, -1):
            video = self._por_nombre.get(tuple(claves[:n]))
            if video and not self._es_una_nota(normal[encontradas[n - 1].end():]):
                return video
        return None

    @staticmethod
    def _es_una_nota(resto: str) -> bool:
        """'Curl W: reps de cada serie' habla del ejercicio; 'Ring Dips: 3x3' lo pide."""
        resto = resto.lstrip()
        return resto.startswith(":") and not resto[1:].lstrip()[:1].isdigit()

    def buscar(self, texto: str) -> list[Video]:
        """
        Videos que tienen todas las palabras buscadas, aunque estén a medio
        escribir ("remo manc"). Primero los que empiezan con lo que se buscó.
        """
        buscadas = palabras(texto)
        if not buscadas:
            return []

        def calza(nombre: str) -> bool:
            propias = palabras(nombre)
            return all(any(p.startswith(b) for p in propias) for b in buscadas)

        def orden(v: Video):
            empiezan = [palabras(n)[0].startswith(buscadas[0]) for n in v.nombres]
            return (not empiezan[0], not any(empiezan), v.nombre.lower())

        return sorted((v for v in self._videos if any(calza(n) for n in v.nombres)), key=orden)
