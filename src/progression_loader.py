"""
Cargador de Progresiones.
Lee los archivos YAML de progresiones y devuelve los datos
correspondientes a cada semana del ciclo.

PROGRESIONES VERSIONADAS POR CICLO
    data/progresiones/
      ciclo_2026_08/   ← ciclo cerrado (histórico, no se toca)
      ciclo_2026_10/   ← ciclo cerrado (histórico, no se toca)
      ciclo_2026_12/   ← ciclo vigente

Cada ciclo es autocontenido: tiene sus propios YAML de progresión. Así se
conserva el histórico y se puede comparar la progresión de RM entre períodos
sin reconstruir nada a mano.
"""

import yaml
from pathlib import Path


# Ciclo que se usa cuando no se pide uno explícito.
CICLO_ACTUAL = "ciclo_2026_12"

# Archivos que no existían antes del ciclo 2026-10: si faltan, el loader
# devuelve {} en lugar de explotar, para que los ciclos viejos sigan cargando.
ARCHIVOS_OPCIONALES = {"ciclo", "brazos", "finishers"}


class ProgressionLoader:
    """Carga y gestiona las tablas de progresión desde archivos YAML."""

    def __init__(self, data_dir: str = "data/progresiones", ciclo: str | None = None):
        """
        Args:
            data_dir: Carpeta raíz de progresiones, o la de un ciclo concreto.
            ciclo: Nombre de la subcarpeta del ciclo (ej: "ciclo_2026_10").
                   Si es None y data_dir ya contiene los YAML, se usa data_dir
                   tal cual (compatibilidad con el layout previo al versionado).
                   Si es None y data_dir es la raíz, se usa CICLO_ACTUAL.
        """
        raiz = Path(data_dir)
        if ciclo is None and (raiz / "strength.yaml").exists():
            self.ciclo = raiz.name
            self.data_dir = raiz
        else:
            self.ciclo = ciclo or CICLO_ACTUAL
            self.data_dir = raiz / self.ciclo
        self.raiz_dir = raiz

        self._cache: dict[str, dict] = {}

    # ─── Ciclos disponibles ────────────────────────────────────────

    @staticmethod
    def ciclos_disponibles(data_dir: str = "data/progresiones") -> list[str]:
        """
        Devuelve los ciclos que hay en disco, ordenados por nombre.
        Un ciclo es una subcarpeta que contiene strength.yaml.
        """
        raiz = Path(data_dir)
        if not raiz.is_dir():
            return []
        return sorted(
            d.name for d in raiz.iterdir()
            if d.is_dir() and (d / "strength.yaml").exists()
        )

    # ─── Carga de archivos ─────────────────────────────────────────

    def _cargar_yaml(self, nombre: str) -> dict:
        """Carga un archivo YAML del ciclo y devuelve su contenido."""
        if nombre in self._cache:
            return self._cache[nombre]

        ruta = self.data_dir / f"{nombre}.yaml"
        if not ruta.exists() and nombre in ARCHIVOS_OPCIONALES:
            self._cache[nombre] = {}
            return self._cache[nombre]

        with open(ruta, "r", encoding="utf-8") as f:
            self._cache[nombre] = yaml.safe_load(f) or {}
        return self._cache[nombre]

    @property
    def gimnasticos(self) -> dict:
        return self._cargar_yaml("gimnasticos")

    @property
    def strength(self) -> dict:
        return self._cargar_yaml("strength")

    @property
    def pacing(self) -> dict:
        return self._cargar_yaml("pacing")

    @property
    def hip_thrust(self) -> dict:
        return self._cargar_yaml("hip_thrust")

    @property
    def pliometria(self) -> dict:
        return self._cargar_yaml("pliometria")

    @property
    def accesorios(self) -> dict:
        return self._cargar_yaml("accesorios")

    @property
    def acompanantes(self) -> dict:
        return self._cargar_yaml("acompanantes")

    @property
    def brazos(self) -> dict:
        return self._cargar_yaml("brazos")

    @property
    def finishers(self) -> dict:
        return self._cargar_yaml("finishers")

    @property
    def meta(self) -> dict:
        """Metadata del ciclo (ciclo.yaml): nombre, fechas, títulos de día."""
        return self._cargar_yaml("ciclo")

    # ─── Getters por semana ────────────────────────────────────────

    def get_gimnasticos(self, semana: int) -> dict:
        """
        Devuelve los protocolos de gimnásticos para una semana.

        Returns:
            {"c2b": "...", "t2b": "...", "hsw": "...", "hsw_corto": "..."}
            hsw_corto solo existe en ciclos que usan 2 toques de HSW.
        """
        return self.gimnasticos.get("semanas", {}).get(f"S{semana}", {})

    def get_strength(self, semana: int) -> dict:
        """
        Devuelve los datos de fuerza/levantamiento para una semana.

        Returns:
            {
                "fase": "Intensificación 2",
                "fuerza_base": {"series": 4, "reps": 4, "porcentaje_rm": 82, ...},
                "skill_cj": "5 rondas: ...",
                "skill_cj_ligero": "...",
                "accesorios": {"series": 3, "reps": 8, ...}
            }
        """
        return self.strength.get("semanas", {}).get(f"S{semana}", {})

    def get_fuerza_base(self, semana: int, ejercicio: str | None = None) -> dict:
        """
        Esquema de fuerza base de una semana (series, reps, porcentaje_rm).

        Si se pide un `ejercicio` y la semana trae `por_ejercicio` con esa
        clave, sus campos pisan a los generales. Sirve para separar tests o
        sacar un ejercicio una semana sin tocar a los otros: por ejemplo, el
        sumo se testea en S7 y el back squat en S8. Un porcentaje_rm de 0
        saca el ejercicio esa semana.
        """
        fb = dict(self.get_strength(semana).get("fuerza_base", {}))
        overrides = fb.pop("por_ejercicio", None) or {}
        if ejercicio and ejercicio in overrides:
            fb.update(overrides[ejercicio] or {})
        return fb

    def get_pacing(self, semana: int) -> dict:
        """Devuelve el protocolo de pacing para una semana."""
        return self.pacing.get("semanas", {}).get(f"S{semana}", {})

    def get_hip_thrust(self, semana: int) -> dict:
        """Devuelve los datos de hip thrust para una semana."""
        return self.hip_thrust.get("semanas", {}).get(f"S{semana}", {})

    def get_pliometria(self, semana: int) -> dict:
        """Devuelve el protocolo de pliometría para una semana."""
        return self.pliometria.get("semanas", {}).get(f"S{semana}", {})

    def get_accesorios(self, semana: int) -> dict:
        """Devuelve el esquema de la batería de accesorios para una semana."""
        return self.accesorios.get("semanas", {}).get(f"S{semana}", {})

    def get_accesorios_ejercicios(self) -> list:
        """Devuelve la lista fija de ejercicios accesorios (batería)."""
        return self.accesorios.get("ejercicios", [])

    def get_brazos(self, semana: int) -> dict:
        """
        Devuelve el esquema de brazos para una semana.
        {} si el ciclo no tiene sección de brazos.

        Returns:
            {"series": 3, "reps": "12-20", "rpe": 7, "descripcion": "..."}
        """
        return self.brazos.get("semanas", {}).get(f"S{semana}", {})

    def get_brazos_ejercicios(self) -> list:
        """Devuelve la lista fija de ejercicios de brazos."""
        return self.brazos.get("ejercicios", [])

    def get_brazos_titulo(self) -> str:
        """Header de la sección de brazos si el ciclo lo redefine ("" = BRAZOS)."""
        return self.brazos.get("titulo", "")

    def get_finisher(self, semana: int, tipo_dia: str) -> dict:
        """
        Devuelve el finisher metabólico de una semana para un día concreto.
        {} si esa semana o ese día no llevan finisher.

        Args:
            semana: Número de semana (1-8)
            tipo_dia: Nombre del miembro de TipoDia (ej: "A_TREN_INFERIOR_T2B")

        Returns:
            {"formato": "AMRAP 8'", "movimientos": [...], "nota": "..."}
        """
        sem = self.finishers.get("semanas", {}).get(f"S{semana}", {})
        return sem.get(tipo_dia, {})

    # ─── Acompañantes ──────────────────────────────────────────────

    def get_acompanante(self, clave: str, semana: int, nombre_default: str = "") -> dict:
        """
        Devuelve los datos de un acompañante fijo para una semana.

        Args:
            clave: Clave del acompañante en acompanantes.yaml
                   ("copenhague", "bulgara", "step_ups")
            semana: Número de semana (1-8)
            nombre_default: Nombre a usar si el YAML no lo trae
        """
        bloque = self.acompanantes.get(clave, {})
        data = bloque.get("semanas", {}).get(f"S{semana}", {})
        if not data:
            return {}
        return {
            "nombre": bloque.get("nombre", nombre_default),
            "unidad": bloque.get("unidad", "por pierna"),
            **data,
        }

    def get_copenhague(self, semana: int) -> dict:
        """Datos del Copenhague Plank para una semana (Día A)."""
        return self.get_acompanante("copenhague", semana, "Copenhague Plank")

    def get_bulgara(self, semana: int) -> dict:
        """Datos de la Sentadilla Búlgara para una semana (Día C)."""
        return self.get_acompanante("bulgara", semana, "Sentadilla Búlgara")

    def get_step_ups(self, semana: int) -> dict:
        """
        Datos de los Step-ups altos para una semana (Día A).
        {} si el ciclo no los incluye.
        """
        return self.get_acompanante("step_ups", semana, "Step-ups altos")

    # ─── Metadata del ciclo ────────────────────────────────────────

    def get_titulo_dia(self, tipo_dia: str) -> str:
        """
        Título del día definido por el ciclo, o "" si el ciclo no lo redefine
        (en ese caso manda el valor por defecto de TipoDia).

        Args:
            tipo_dia: Nombre del miembro de TipoDia (ej: "A_TREN_INFERIOR_T2B")
        """
        return self.meta.get("titulos_dias", {}).get(tipo_dia, "")

    def get_movilidad_fija(self, tipo_dia: str) -> str:
        """
        Texto de movilidad fija para un día, o "" si ese día no la lleva.

        Args:
            tipo_dia: Nombre del miembro de TipoDia
        """
        mov = self.meta.get("movilidad_fija", {})
        if tipo_dia in mov.get("dias", []):
            return mov.get("texto", "")
        return ""

    def get_fase(self, semana: int) -> str:
        """Devuelve el nombre de la fase para una semana."""
        return self.get_strength(semana).get("fase", f"Semana {semana}")

    def validar_semana(self, semana: int) -> bool:
        """Verifica que existan datos para la semana indicada."""
        clave = f"S{semana}"
        tiene_gim = clave in self.gimnasticos.get("semanas", {})
        tiene_str = clave in self.strength.get("semanas", {})
        tiene_pac = clave in self.pacing.get("semanas", {})
        return tiene_gim and tiene_str and tiene_pac

    def resumen_ciclo(self) -> list[dict]:
        """Devuelve un resumen de todas las semanas del ciclo."""
        total = self.meta.get("total_semanas", 8)
        resumen = []
        for i in range(1, total + 1):
            strength = self.get_strength(i)
            resumen.append({
                "semana": i,
                "fase": strength.get("fase", "?"),
                "porcentaje_rm": strength.get("fuerza_base", {}).get("porcentaje_rm", 0),
                "formato_pacing": self.get_pacing(i).get("formato", "?"),
            })
        return resumen
