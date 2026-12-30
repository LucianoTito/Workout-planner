"""
Constructor de Semana.
Orquesta todos los componentes (progresiones, RM, core) para
generar una semana completa de entrenamiento.
"""

from src.models import (
    Atleta, TipoDia, DiaEntrenamiento, SemanaEntrenamiento,
    EjercicioFuerza, SeccionPacing, SeccionPliometria, SeccionFinisher,
    AccesorioEjercicio,
)
from src.progression_loader import ProgressionLoader
from src.core_selector import CoreSelector
from src.rm_calculator import calcular_peso


# ═══════════════════════════════════════════════════════════════
# DISTRIBUCIÓN DE BLOQUES SEGÚN CANTIDAD DE DÍAS
# ═══════════════════════════════════════════════════════════════
#
# 5 días: A, B, C, D, E (todos separados)
# 4 días: A, C, D, B+E (el día de gimnasia absorbe los skills de E)
# 3 días: A+E(skills), C, D+B(C2B) (comprimir más)
#
# Lo que nunca se cae es la fuerza (A y C) ni el pacing (D).
# ═══════════════════════════════════════════════════════════════

DISTRIBUCION_5_DIAS = [
    TipoDia.A_TREN_INFERIOR_T2B,
    TipoDia.B_GIMNASIA_C2B,
    TipoDia.C_FUERZA_ABSOLUTA,
    TipoDia.D_CAPACIDAD_AEROBICA,
    TipoDia.E_RECUPERACION_SKILLS,
]

DISTRIBUCION_4_DIAS = [
    TipoDia.A_TREN_INFERIOR_T2B,
    TipoDia.C_FUERZA_ABSOLUTA,
    TipoDia.D_CAPACIDAD_AEROBICA,
    TipoDia.B_GIMNASIA_C2B,        # Se le agregan skills de E
]

DISTRIBUCION_3_DIAS = [
    TipoDia.A_TREN_INFERIOR_T2B,   # Se le agregan skills de E
    TipoDia.C_FUERZA_ABSOLUTA,
    TipoDia.D_CAPACIDAD_AEROBICA,  # Se le agrega C2B de B
]


def get_distribucion(dias: int) -> list[TipoDia]:
    """Devuelve la distribución de bloques para N días."""
    if dias >= 5:
        return DISTRIBUCION_5_DIAS
    elif dias == 4:
        return DISTRIBUCION_4_DIAS
    else:
        return DISTRIBUCION_3_DIAS


def _esquema(series, reps, unidad: str = "") -> str:
    """Arma un esquema tipo '3x8/pierna' a partir de series, reps y unidad."""
    texto = f"{series}x{reps}"
    if unidad:
        texto += f"/{unidad.replace('por ', '')}"
    return texto


class WeekBuilder:
    """Construye una semana de entrenamiento completa."""

    def __init__(self, base_dir: str = ".", ciclo: str | None = None):
        """
        Args:
            base_dir: Raíz del proyecto.
            ciclo: Carpeta del ciclo de progresiones (ej: "ciclo_2026_10").
                   None usa el ciclo vigente (ProgressionLoader.CICLO_ACTUAL).
        """
        self.loader = ProgressionLoader(f"{base_dir}/data/progresiones", ciclo=ciclo)
        self.core_selector = CoreSelector(f"{base_dir}/data/core_bloques.yaml")

    @property
    def ciclo(self) -> str:
        """Nombre de la carpeta del ciclo que se está usando."""
        return self.loader.ciclo

    @property
    def nombre_ciclo(self) -> str:
        """Nombre legible del ciclo, si el ciclo trae metadata."""
        return self.loader.meta.get("nombre", self.loader.ciclo)

    def construir_semana(
        self,
        atleta: Atleta,
        numero_semana: int,
        dias_disponibles: int = 5,
        fecha_inicio: str = "",
        seed: int | None = None,
    ) -> SemanaEntrenamiento:
        """
        Construye una semana completa de entrenamiento.

        Args:
            atleta: Datos del atleta (RM, RPM, etc.)
            numero_semana: Número de semana del ciclo (1-8)
            dias_disponibles: Cuántos días puede entrenar (3-5)
            fecha_inicio: Fecha del primer día de la semana
            seed: Se conserva por compatibilidad (el core no usa semilla)

        Returns:
            SemanaEntrenamiento completamente armada
        """
        if not self.loader.validar_semana(numero_semana):
            raise ValueError(f"No hay datos para la semana {numero_semana}")

        dias = self._armar_dias(atleta, numero_semana, dias_disponibles, seed)

        # ─── CORE ───
        # Se elige con la semana ya armada: depende de lo que trabaja cada día,
        # de la fase y de lo que salió ese mismo día en las semanas anteriores
        # (ningún ejercicio más de 3 semanas seguidas en el mismo día).
        historial = self._historial_core(atleta, numero_semana, dias_disponibles)
        cores = self.core_selector.elegir_semana(
            dias, numero_semana, self.loader.get_fase(numero_semana), historial,
        )
        for dia, core in zip(dias, cores):
            dia.core_block = core

        return SemanaEntrenamiento(
            numero_semana=numero_semana,
            fase=self.loader.get_fase(numero_semana),
            atleta=atleta,
            dias=dias,
            fecha_inicio=fecha_inicio,
            dias_disponibles=dias_disponibles,
        )

    def _armar_dias(
        self,
        atleta: Atleta,
        numero_semana: int,
        dias_disponibles: int,
        seed: int | None = None,
    ) -> list[DiaEntrenamiento]:
        """Arma los días de una semana con todo menos el core."""
        strength = self.loader.get_strength(numero_semana)
        fb = strength.get("fuerza_base", {})

        # Todo lo que la semana necesita, cargado una sola vez.
        datos = {
            "gim": self.loader.get_gimnasticos(numero_semana),
            "strength": strength,
            "pacing": self.loader.get_pacing(numero_semana),
            "hip_thrust": self.loader.get_hip_thrust(numero_semana),
            "pliometria": self.loader.get_pliometria(numero_semana),
            "accesorios": self.loader.get_accesorios(numero_semana),
            "accesorios_ejercicios": self.loader.get_accesorios_ejercicios(),
            "brazos": self.loader.get_brazos(numero_semana),
            "brazos_ejercicios": self.loader.get_brazos_ejercicios(),
            "copenhague": self.loader.get_copenhague(numero_semana),
            "bulgara": self.loader.get_bulgara(numero_semana),
            "step_ups": self.loader.get_step_ups(numero_semana),
            "series": fb.get("series", 0),
            "reps": fb.get("reps", 0),
            "porcentaje": fb.get("porcentaje_rm", 0),
            # Esquema propio de un ejercicio esa semana (ej: test separado)
            "fuerza_por_ejercicio": fb.get("por_ejercicio") or {},
            # Texto propio para los tests (ej: single a RPE 9 en déficit)
            "texto_test": fb.get("texto_test", ""),
            "brazos_titulo": self.loader.get_brazos_titulo(),
        }

        distribucion = get_distribucion(dias_disponibles)

        dias = []
        for i, tipo_dia in enumerate(distribucion, 1):
            dia = self._construir_dia(
                numero=i,
                tipo=tipo_dia,
                atleta=atleta,
                numero_semana=numero_semana,
                datos=datos,
                dias_disponibles=dias_disponibles,
                seed=(seed + i) if seed is not None else None,
            )
            dias.append(dia)

        return dias

    def _historial_core(
        self, atleta: Atleta, numero_semana: int, dias_disponibles: int,
    ) -> dict:
        """
        Rearma el core de las semanas anteriores del ciclo para saber qué salió
        cada día: la regla de semanas seguidas mira hacia atrás. Usa los días
        por semana del ciclo (ciclo.yaml → dias_por_semana); si el ciclo no los
        define, supone los mismos días que esta semana.
        """
        plan = self.loader.meta.get("dias_por_semana") or {}
        historial: dict = {}
        for semana in range(1, numero_semana):
            if not self.loader.validar_semana(semana):
                continue
            dias_semana = int(plan.get(f"S{semana}", dias_disponibles))
            dias = self._armar_dias(atleta, semana, dias_semana)
            self.core_selector.elegir_semana(
                dias, semana, self.loader.get_fase(semana), historial,
            )
        return historial

    def _construir_dia(
        self,
        numero: int,
        tipo: TipoDia,
        atleta: Atleta,
        numero_semana: int,
        datos: dict,
        dias_disponibles: int,
        seed: int | None,
    ) -> DiaEntrenamiento:
        """Construye un día individual de entrenamiento."""
        dia = DiaEntrenamiento(numero=numero, tipo=tipo)
        gim = datos["gim"]
        strength = datos["strength"]
        porcentaje = datos["porcentaje"]

        # Título y movilidad fija vienen del ciclo (si los define)
        dia.subtitulo_override = self.loader.get_titulo_dia(tipo.name)
        dia.movilidad = self.loader.get_movilidad_fija(tipo.name)

        # ─── SKILLS GIMNÁSTICOS ───
        if tipo == TipoDia.A_TREN_INFERIOR_T2B:
            # Si el ciclo usa 2 toques de HSW, el día A lleva el corto y el
            # T2B queda como mantenimiento en el 2º slot.
            if gim.get("hsw_corto"):
                dia.skill_nombre = "SKILL HSW (TOQUE CORTO)"
                dia.skill_gimnastico = gim["hsw_corto"]
                if gim.get("t2b"):
                    dia.skill_nombre_2 = "T2B"
                    dia.skill_gimnastico_2 = gim["t2b"]
            else:
                dia.skill_nombre = "SKILL T2B"
                dia.skill_gimnastico = gim.get("t2b", "")

        elif tipo == TipoDia.B_GIMNASIA_C2B:
            dia.skill_nombre = "SKILL PULL-UPS & C2B"
            dia.skill_gimnastico = gim.get("c2b", "")
            # Si 4 días, B absorbe los skills de E (C&J + HSW principal)
            if dias_disponibles == 4:
                dia.skill_cj = strength.get("skill_cj", "")
                if gim.get("hsw"):
                    dia.skill_nombre_2 = "SKILL HSW"
                    dia.skill_gimnastico_2 = gim["hsw"]

        elif tipo == TipoDia.E_RECUPERACION_SKILLS:
            dia.skill_nombre = "SKILL HSW"
            dia.skill_gimnastico = gim.get("hsw", "")
            dia.skill_cj = strength.get("skill_cj", "")

        # Si 3 días: A absorbe HSW principal + C&J, D absorbe C2B
        if dias_disponibles == 3:
            if tipo == TipoDia.A_TREN_INFERIOR_T2B:
                dia.skill_cj = strength.get("skill_cj", "")
                if gim.get("hsw"):
                    # El toque corto se reemplaza por la sesión principal
                    dia.skill_nombre = "SKILL HSW"
                    dia.skill_gimnastico = gim["hsw"]
            elif tipo == TipoDia.D_CAPACIDAD_AEROBICA:
                dia.skill_nombre = "SKILL C2B + PACING"
                dia.skill_gimnastico = gim.get("c2b", "")

        # ─── MUSCULACIÓN (FUERZA BASE) ───
        if tipo == TipoDia.A_TREN_INFERIOR_T2B:
            self._agregar_fuerza_base(
                dia, atleta, [("front_squat", "Front Squat")], datos
            )
            self._agregar_hip_thrust(dia, atleta, datos["hip_thrust"])
            # Acompañantes del día A
            self._agregar_acompanante(dia, datos["step_ups"], "Step-ups altos")
            self._agregar_acompanante(dia, datos["copenhague"], "Copenhague Plank")

        elif tipo == TipoDia.C_FUERZA_ABSOLUTA:
            self._agregar_fuerza_base(
                dia, atleta,
                [("sumo_deadlift", "Sumo Deadlift"), ("back_squat", "Back Squat")],
                datos,
            )
            self._agregar_acompanante(dia, datos["bulgara"], "Sentadilla Búlgara")

        # ─── PLIOMETRÍA ───
        # Acompaña al bloque olímpico → cae en el día que lo absorbe:
        #   5 días → Día E · 4 días → Día B · 3 días → Día A
        plio_en_este_dia = (
            (dias_disponibles == 5 and tipo == TipoDia.E_RECUPERACION_SKILLS)
            or (dias_disponibles == 4 and tipo == TipoDia.B_GIMNASIA_C2B)
            or (dias_disponibles == 3 and tipo == TipoDia.A_TREN_INFERIOR_T2B)
        )
        if plio_en_este_dia and datos["pliometria"]:
            p = datos["pliometria"]
            dia.pliometria = SeccionPliometria(
                series=p.get("series", 0),
                reps=p.get("reps", 0),
                altura=p.get("altura", ""),
                foco=p.get("foco", ""),
                ejercicio=p.get("ejercicio", "Seated Box Jump"),
            )

        # ─── BATERÍA DE ACCESORIOS + BRAZOS — van en Día B (Estética) ───
        if tipo == TipoDia.B_GIMNASIA_C2B:
            self._agregar_accesorios(dia, datos)
            self._agregar_brazos(dia, datos)

        # ─── PACING + 2º toque C&J técnico (completa el estímulo 2×/semana) ───
        if tipo == TipoDia.D_CAPACIDAD_AEROBICA:
            pac = datos["pacing"]
            dia.pacing = SeccionPacing(
                formato=pac.get("formato", ""),
                bloque1=pac.get("bloque1", ""),
                bloque2=pac.get("bloque2", ""),
                metrica=pac.get("metrica", ""),
            )
            dia.skill_cj_tecnico = strength.get("skill_cj_ligero", "")

        # ─── FINISHER METABÓLICO (solo las semanas que lo definen) ───
        fin = self.loader.get_finisher(numero_semana, tipo.name)
        if fin:
            dia.finisher = SeccionFinisher(
                formato=fin.get("formato", ""),
                movimientos=list(fin.get("movimientos", [])),
                nota=fin.get("nota", ""),
            )

        return dia

    # ─── Helpers de armado ─────────────────────────────────────────

    def _agregar_fuerza_base(
        self, dia: DiaEntrenamiento, atleta: Atleta,
        ejercicios: list[tuple[str, str]], datos: dict,
    ) -> None:
        """
        Agrega ejercicios de fuerza base calculados por % RM.
        Si la semana trae `por_ejercicio` para una clave, ese esquema pisa al
        general solo para ese ejercicio (porcentaje 0 = no va esa semana).
        En las semanas de test (100%), `texto_test` reemplaza el
        "¡Testeo de 1 RM Absoluto!" por el formato que pida el ciclo.
        """
        for key, nombre in ejercicios:
            ov = datos.get("fuerza_por_ejercicio", {}).get(key) or {}
            series = ov.get("series", datos["series"])
            reps = ov.get("reps", datos["reps"])
            porcentaje = ov.get("porcentaje_rm", datos["porcentaje"])
            rm_val = atleta.rm.get(key, 0)
            if rm_val <= 0 or porcentaje <= 0:
                continue
            ej = EjercicioFuerza(
                nombre=nombre,
                series=series, reps=reps,
                porcentaje_rm=porcentaje,
                peso_kg=calcular_peso(rm_val, porcentaje),
            )
            ej.generar_display()
            texto_test = ov.get("texto_test", datos.get("texto_test", ""))
            if porcentaje == 100 and texto_test:
                ej.display = f"{nombre} — {texto_test} (RM actual: {rm_val:g} kg)"
            dia.musculacion.append(ej)

    def _agregar_hip_thrust(
        self, dia: DiaEntrenamiento, atleta: Atleta, ht: dict,
    ) -> None:
        """Agrega el Hip Thrust, que tiene progresión propia por % RM."""
        rm_ht = atleta.rm.get("hip_thrust", 0)
        pct = ht.get("porcentaje_rm", 0)
        if rm_ht <= 0 or pct <= 0:
            return

        if pct == 100:
            ej = EjercicioFuerza(
                nombre="Hip Thrust", series=0, reps=0,
                porcentaje_rm=100, peso_kg=rm_ht,
            )
            ej.generar_display()
            dia.musculacion.append(ej)
            return

        ej = EjercicioFuerza(
            nombre="Hip Thrust",
            series=ht.get("series", 0), reps=ht.get("reps", 0),
            porcentaje_rm=pct, peso_kg=calcular_peso(rm_ht, pct),
        )
        ej.generar_display()
        descripcion = ht.get("descripcion", "")
        if "Tempo" in descripcion:
            ej.display += f" · Tempo: {descripcion.split('Tempo:')[-1].strip()}"
        dia.musculacion.append(ej)

    def _agregar_acompanante(
        self, dia: DiaEntrenamiento, data: dict, nombre_default: str,
    ) -> None:
        """Agrega un acompañante fijo (Copenhague, Búlgara, Step-ups)."""
        if not data or data.get("series", 0) <= 0:
            return
        dia.acompanantes.append(AccesorioEjercicio(
            nombre=data.get("nombre", nombre_default),
            esquema=_esquema(
                data.get("series", 0), data.get("reps", 0),
                data.get("unidad", "por pierna"),
            ),
            rpe=data.get("rpe", 0),
            nota=data.get("nota", ""),
        ))

    def _agregar_accesorios(self, dia: DiaEntrenamiento, datos: dict) -> None:
        """Agrega la batería fija de accesorios del día B."""
        acc = datos["accesorios"]
        series = acc.get("series", 0)
        if series <= 0:
            return
        reps = acc.get("reps", 0)
        rpe = acc.get("rpe", 0)

        for ej in datos["accesorios_ejercicios"]:
            texto_fijo = ej.get("texto_fijo", "")
            if texto_fijo:
                # Burnout: reps fijas propias, solo anteponemos series.
                override = f"{ej['nombre']} — {series} series: {texto_fijo}"
                nota = ej.get("nota", "")
                if nota:
                    override += f" ({nota})"
                dia.accesorios_lista.append(AccesorioEjercicio(
                    nombre=ej["nombre"], esquema="", rpe=0,
                    display_override=override,
                ))
            else:
                dia.accesorios_lista.append(AccesorioEjercicio(
                    nombre=ej["nombre"],
                    esquema=_esquema(series, reps, ej.get("unidad", "")),
                    rpe=rpe,
                    nota=ej.get("nota", ""),
                ))

    def _agregar_brazos(self, dia: DiaEntrenamiento, datos: dict) -> None:
        """
        Agrega el bloque de brazos del día B.
        Volumen de retención de tono: 6 series semanales por grupo, solo
        bíceps y hombro posterior (los dos que no aportan ancho).
        """
        br = datos["brazos"]
        series = br.get("series", 0)
        if series <= 0:
            return
        reps = br.get("reps", "")
        rpe = br.get("rpe", 0)
        # Texto propio por ejercicio esa semana (progresiones por variante,
        # como dips: negativos → estrictos). "" = el ejercicio no va.
        textos = br.get("por_ejercicio") or {}
        dia.brazos_titulo = datos.get("brazos_titulo", "")

        for ej in datos["brazos_ejercicios"]:
            if ej.get("id") in textos:
                texto = textos[ej["id"]]
                if not texto:
                    continue
                override = f"{ej['nombre']} — {texto}"
                if ej.get("nota"):
                    override += f" ({ej['nota']})"
                dia.brazos.append(AccesorioEjercicio(
                    nombre=ej["nombre"], esquema="", rpe=0,
                    display_override=override,
                ))
                continue
            dia.brazos.append(AccesorioEjercicio(
                nombre=ej["nombre"],
                esquema=_esquema(series, reps, ej.get("unidad", "")),
                rpe=rpe,
                nota=ej.get("nota", ""),
            ))

    # ─── Preview ───────────────────────────────────────────────────

    def preview_ciclo(self, atleta: Atleta) -> str:
        """Genera un resumen textual del ciclo completo."""
        resumen = self.loader.resumen_ciclo()
        lineas = [
            f"═══ CICLO {self.nombre_ciclo.upper()} — {atleta.nombre} "
            f"({len(resumen)} semanas) ═══\n",
            f"RPM Crucero: {atleta.crucero_rpm}",
            f"Último testeo RM: {atleta.ultimo_testeo}\n",
        ]

        for sem in resumen:
            pct = sem["porcentaje_rm"]
            rm_fs = atleta.rm.get("front_squat", 0)

            if pct == 100:
                fuerza = "Fuerza: ¡TESTEO DE 1 RM!"
            elif pct > 0:
                peso_fs = calcular_peso(rm_fs, pct) if rm_fs > 0 else 0
                fuerza = f"Fuerza: {pct}% RM"
                if peso_fs:
                    fuerza += f" (FS: {peso_fs:.1f}kg)"
            else:
                fuerza = "Fuerza: —"

            lineas.append(
                f"S{sem['semana']} | {sem['fase']:<22} | {fuerza} | "
                f"Pacing: {sem['formato_pacing']}"
            )

        return "\n".join(lineas)
