"""
Formatos de WOD: cómo se arma, cuánto dura y cómo se escribe cada uno.

Acá no se decide si un WOD le conviene al día (eso es de wod_selector.py). El
Armador hace borradores al azar con los ejercicios que el selector le pasa,
respetando las medidas de cada formato (sección `formatos` de
data/wod_reglas.yaml). El Redactor los pasa a las líneas de la planilla
(sección `texto`) y el Cronometro estima cuánto tarda Brisa (sección `tiempo`).
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field
from random import Random


# Implementos que hay que armar o llevar al lugar del WOD.
IMPLEMENTOS = ("barra", "mancuernas", "kettlebells", "wall_ball", "discos")


# ═══════════════════════════════════════════════════════════════
# MODELOS
# ═══════════════════════════════════════════════════════════════

@dataclass(frozen=True, eq=False)
class Ejercicio:
    """Un ejercicio de data/wod_movimientos.yaml."""
    id: str
    nombre: str
    modalidad: str                   # M cardio · G gimnástico · W con carga
    nivel: int
    patrones: frozenset[str]
    elementos: frozenset[str]
    origen: str                      # historial, plan o nuevo
    series: tuple[int, ...]
    alta: tuple[int, ...] = ()
    chipper: tuple[int, ...] = ()
    unidad: str = "reps"
    kg: tuple[float, ...] = ()
    par: bool = False                # dos mancuernas o dos kettlebells
    cajon: int = 0
    ritmo: float = 1.0               # segundos por repetición
    pesado: tuple[float, float] | None = None   # (desde estos kg, este ritmo)
    couplet: bool = False
    suave: bool = False
    metros: float = 1.0

    @classmethod
    def desde_yaml(cls, raw: dict) -> "Ejercicio":
        tipo, dosis = raw["tipo"], raw["dosis"]
        pesado = dosis.get("pesado")
        return cls(
            id=raw["id"], nombre=raw["nombre"], origen=raw["origen"],
            modalidad=tipo["modalidad"], nivel=tipo["nivel"],
            patrones=frozenset(tipo["patrones"]), elementos=frozenset(tipo["elementos"]),
            series=tuple(dosis["series"]), alta=tuple(dosis.get("alta", ())),
            chipper=tuple(dosis.get("chipper", ())), unidad=dosis.get("unidad", "reps"),
            kg=tuple(dosis.get("kg", ())), par=bool(dosis.get("par")),
            cajon=dosis.get("cajon", 0), ritmo=dosis["ritmo"],
            pesado=(pesado["desde_kg"], pesado["ritmo"]) if pesado else None,
            couplet=bool(dosis.get("couplet")), suave=bool(dosis.get("suave")),
            metros=dosis.get("metros", 1.0),
        )

    @property
    def implementos(self) -> frozenset[str]:
        """Los discos de la barra no cuentan aparte."""
        usa = self.elementos & set(IMPLEMENTOS)
        return usa - {"discos"} if "barra" in usa else usa

    def segundos_por_rep(self, kg: float = 0) -> float:
        if self.pesado and kg >= self.pesado[0]:
            return self.pesado[1]
        return self.ritmo


@dataclass(frozen=True)
class Item:
    """Un ejercicio con su dosis: '12 T2B'. Con cantidad 0 se escribe solo el nombre."""
    ejercicio: Ejercicio
    cantidad: int
    kg: float = 0

    @property
    def segundos(self) -> float:
        return self.cantidad * self.ejercicio.segundos_por_rep(self.kg)

    def con(self, cantidad: int) -> "Item":
        return Item(self.ejercicio, cantidad, self.kg)


Ronda = list[Item]


@dataclass
class Borrador:
    """Un WOD armado, todavía sin saber si sirve para el día."""
    formato: str
    rondas: list[Ronda]              # todo el trabajo, en orden
    segundos: float                  # duración total, con los descansos
    # Lo que completa las líneas del formato. Un Item o una lista de Items se
    # escriben como ejercicios; el resto, tal cual.
    textos: dict = field(default_factory=dict)
    # Qué ejercicio queda al lado de cuál: (ejercicios, si vuelve a empezar).
    circuitos: list[tuple[Ronda, bool]] = field(default_factory=list)
    por_ronda: Ronda = field(default_factory=list)   # lo que se repite en cada ronda
    vueltas: tuple[float, ...] = ()  # rondas que llega a hacer (AMRAP)
    trabajo: tuple[float, float] | None = None       # (segundos que trabaja, ventana)
    remate: Item | None = None       # el ejercicio a máximas reps

    @property
    def ejercicios(self) -> list[Ejercicio]:
        """Ejercicios distintos, en orden de aparición."""
        return list({i.ejercicio.id: i.ejercicio for r in self.rondas for i in r}.values())

    @property
    def items(self) -> Ronda:
        """La primera aparición de cada ejercicio, con su carga."""
        return list({i.ejercicio.id: i for r in reversed(self.rondas) for i in reversed(r)}.values())[::-1]

    def volumen(self) -> Counter:
        """Reps de todo el WOD por ejercicio (id)."""
        total: Counter = Counter()
        for ronda in self.rondas:
            for item in ronda:
                total[item.ejercicio.id] += item.cantidad
        return total

    def vecinos(self) -> list[tuple[Ejercicio, Ejercicio]]:
        """Pares de ejercicios que quedan uno detrás del otro."""
        pares = []
        for ronda, da_la_vuelta in self.circuitos:
            ejercicios = [i.ejercicio for i in ronda]
            pares += zip(ejercicios, ejercicios[1:])
            if da_la_vuelta and len(ejercicios) > 2:
                pares.append((ejercicios[-1], ejercicios[0]))
        return pares


@dataclass
class Pedido:
    """Lo que el selector le pide al Armador para un día."""
    formato: str
    ejercicios: list[Ejercicio]                  # los que el día permite
    obligatorios: list[Ejercicio] = field(default_factory=list)
    cuantos: tuple[int, int] | None = None       # recorta `movimientos` del formato
    minutos: tuple[int, int] | None = None       # semana de tests o liviana
    trabajo: tuple[float, float] | None = None   # ídem, para los Every


# ═══════════════════════════════════════════════════════════════
# TIEMPO
# ═══════════════════════════════════════════════════════════════

class Cronometro:
    """Estima cuánto tarda Brisa en hacer un trabajo."""

    def __init__(self, tiempo: dict):
        self._t = tiempo

    def segundos(self, rondas: list[Ronda]) -> float:
        """Reps x ritmo + transiciones + cortes, y todo un poco más lento por la fatiga."""
        t = self._t
        varios = len(rondas) > 1 or len(rondas[0]) > 1
        total = 0.0
        for n, ronda in enumerate(rondas):
            for item in ronda:
                total += item.segundos + (t["transicion_seg"] if varios else 0)
                total += t["corte_seg"] * self._cortes(item, n)
        # La fatiga depende del tiempo final: se despeja de t = total * (1 + f * t).
        f = t["fatiga"] / (15 * 60)
        if total * f < 1 and total / (1 - total * f) <= 30 * 60:
            return total / (1 - total * f)
        return total * (1 + f * 30 * 60)

    def serie_comoda(self, e: Ejercicio, ronda: int = 0) -> float:
        """Reps que hace sin cortar: una parte de su máximo, que se achica en cada ronda."""
        maximo = self._t["unbroken"].get(e.id, math.inf)
        return max(1, self._t["serie_comoda"] * maximo * (1 - self._t["cae_por_ronda"] * min(ronda, 6)))

    def _cortes(self, item: Item, ronda: int) -> int:
        """Veces que corta la serie."""
        return max(0, math.ceil(item.cantidad / self.serie_comoda(item.ejercicio, ronda)) - 1)

    def por_ronda(self, ronda: Ronda, rondas: int = 2) -> float:
        """Lo que tarda cada ronda, en promedio."""
        return self.segundos([ronda] * rondas) / rondas


# ═══════════════════════════════════════════════════════════════
# ARMADO
# ═══════════════════════════════════════════════════════════════

class Armador:
    """Arma un borrador al azar. Devuelve None si las piezas no encajan."""

    def __init__(self, reglas: dict, ejercicios: list[Ejercicio]):
        self.formatos = reglas["formatos"]
        self.unbroken = reglas["tiempo"]["unbroken"]
        self.reloj = Cronometro(reglas["tiempo"])
        self.transicion = reglas["tiempo"]["transicion_seg"]
        self._armado = reglas["armado"]
        self._no_juntar = [set(p) for p in reglas["armado"]["no_juntar"] + reglas["impacto"]["no_juntar"]]
        self._no_van = {a.id: {b.id for b in ejercicios if not self._van_juntos(a, b)}
                        for a in ejercicios}
        self._como = {
            "couplet": self._con_esquema, "escalera": self._con_esquema,
            "triplet": self._con_rondas, "rondas": self._con_rondas, "sprint": self._con_rondas,
            "chipper": self._una_pasada, "espejo": self._una_pasada,
            "intervalos": self._con_ventana, "on_off": self._con_ventana,
            "cada_minuto": self._cada_minuto, "escalera_amrap": self._escalera_amrap,
            "max_reps": self._max_reps, "estaciones": self._estaciones,
            "amrap": self._amrap, "amrap_partes": self._amrap_partes,
            "buy_in": self._buy_in, "emom": self._emom,
        }

    def armar(self, pedido: Pedido, rng: Random) -> Borrador | None:
        return self._como[pedido.formato](pedido, self.formatos[pedido.formato], rng)

    # ─── Qué ejercicios van juntos ─────────────────────────────

    def _van_juntos(self, a: Ejercicio, b: Ejercicio) -> bool:
        """Reglas de `armado` e `impacto` que dependen solo del par."""
        if a.id == b.id or (a.patrones == b.patrones and not self._armado["mismos_patrones"]):
            return False
        if a.nivel == b.nivel == 3 and self._armado["nivel_3"] < 2:
            return False
        if "piso" in a.patrones & b.patrones and self._armado["de_piso"] < 2:
            return False
        if any(p <= a.patrones | b.patrones for p in self._no_juntar):
            return False
        if a.cajon and b.cajon and a.cajon != b.cajon:
            return False
        comparten = a.implementos & b.implementos
        if comparten and a.kg and b.kg:
            if "barra" in comparten and self._armado["con_barra"] < 2:
                return False
            return a.par == b.par and bool(set(a.kg) & set(b.kg))   # un solo juego de pesos
        return True

    def _elegir(self, pool: list[Ejercicio], n: int, rng: Random,
                obligatorios: list[Ejercicio]) -> list[Ejercicio] | None:
        """`n` ejercicios que se puedan hacer juntos, en orden al azar."""
        if not pool:
            return None
        elegidos = [e for e in obligatorios if e in pool]
        for _ in range(12 * n):
            if len(elegidos) >= n:
                break
            nuevo = rng.choice(pool)
            if any(nuevo.id in self._no_van[e.id] for e in elegidos):
                continue
            usa = frozenset().union(nuevo.implementos, *(e.implementos for e in elegidos))
            if len(usa) <= self._armado["implementos"]:
                elegidos.append(nuevo)
        if len(elegidos) != n:
            return None
        rng.shuffle(elegidos)
        return elegidos

    @staticmethod
    def _pesos(ejercicios: list[Ejercicio], rng: Random, liviano: bool = False) -> dict[str, float] | None:
        """Un peso por implemento: si dos ejercicios lo comparten, uno que sirva a los dos."""
        por_implemento: dict[frozenset, set] = {}
        for e in ejercicios:
            if e.kg:
                posibles = por_implemento.setdefault(e.implementos, set(e.kg))
                por_implemento[e.implementos] = posibles & set(e.kg)
        elegido = {}
        for implemento, posibles in por_implemento.items():
            if not posibles:
                return None
            elegido[implemento] = min(posibles) if liviano else rng.choice(sorted(posibles))
        return {e.id: elegido[e.implementos] if e.kg else 0 for e in ejercicios}

    def _mismo_peso(self, ronda: Ronda, extra: Ejercicio, rng: Random) -> tuple[Ronda, float]:
        """
        Reparte los pesos contando también un ejercicio que va fuera de la ronda.
        `extra` ya tiene que ir bien con los de la ronda (ver _no_van).
        """
        pesos = self._pesos([extra, *(i.ejercicio for i in ronda)], rng)
        return [Item(i.ejercicio, i.cantidad, pesos[i.ejercicio.id]) for i in ronda], pesos[extra.id]

    def _cuantos(self, pedido: Pedido, formato: dict, rng: Random) -> int | None:
        desde, hasta = formato["movimientos"]
        if pedido.cuantos:
            desde, hasta = max(desde, pedido.cuantos[0]), min(hasta, pedido.cuantos[1])
        return rng.randint(desde, hasta) if desde <= hasta else None

    def _ronda(self, pedido: Pedido, formato: dict, rng: Random, pool: list[Ejercicio],
               n: int | None = None, dosis: str = "series") -> Ronda | None:
        """Elige los ejercicios de una ronda, con su dosis y su peso."""
        n = n or self._cuantos(pedido, formato, rng)
        if not n:
            return None
        ejercicios = self._elegir(pool, n, rng, pedido.obligatorios)
        pesos = self._pesos(ejercicios, rng) if ejercicios else None
        if pesos is None:
            return None
        alta = formato.get("dosis_alta") and dosis == "series"
        return [Item(e, rng.choice(getattr(e, dosis) + (e.alta if alta else ())), pesos[e.id])
                for e in ejercicios]

    def _elegibles(self, pedido: Pedido, formato: dict) -> list[Ejercicio]:
        """Saca los que van por segundos (plancha, wall sit) y los suaves si el formato lo pide."""
        por_segundos = pedido.formato in self._armado["por_segundos_solo_en"]
        return [e for e in pedido.ejercicios
                if (por_segundos or e.unidad != "seg") and not (formato.get("sin_suaves") and e.suave)]

    # ─── Por tiempo ────────────────────────────────────────────

    def _con_esquema(self, pedido, formato, rng) -> Borrador | None:
        """21-15-9, 10 a 1 y parecidos: la misma cuenta para todos los ejercicios."""
        ronda = self._ronda(pedido, formato, rng, [e for e in pedido.ejercicios if e.couplet])
        if not ronda:
            return None
        esquema = rng.choice(formato["esquemas"])
        rondas = [[i.con(n) for i in ronda] for n in esquema]
        separador = " - " if len(esquema) < 7 else "-"
        return Borrador(
            pedido.formato, rondas, self.reloj.segundos(rondas),
            textos={"esquema": separador.join(map(str, esquema)), "ejercicios": [i.con(0) for i in ronda]},
            circuitos=[(ronda, True)],
        )

    def _con_rondas(self, pedido, formato, rng) -> Borrador | None:
        ronda = self._ronda(pedido, formato, rng, self._elegibles(pedido, formato))
        if not ronda:
            return None
        n = rng.choice(formato["rondas"])
        textos = {"rondas": n, "ejercicios": ronda}
        rondas, trabajo = [ronda] * n, None
        segundos = self.reloj.segundos(rondas)
        if "ronda_seg" in formato:                      # sprint: descansa lo mismo que trabaja
            por_ronda = self.reloj.por_ronda(ronda)
            if not formato["ronda_seg"][0] <= por_ronda <= formato["ronda_seg"][1]:
                return None
            descanso = math.ceil(por_ronda / 15) * 15
            textos["descanso"] = f"{descanso // 60}:{descanso % 60:02d}"
            segundos = n * por_ronda + (n - 1) * descanso
            trabajo = (por_ronda, por_ronda + descanso)
        return Borrador(pedido.formato, rondas, segundos, textos, [(ronda, True)],
                        por_ronda=ronda, trabajo=trabajo)

    def _una_pasada(self, pedido, formato, rng) -> Borrador | None:
        """Chipper, o ida y vuelta (A B C B A)."""
        ida = self._ronda(pedido, formato, rng,
                          [e for e in self._elegibles(pedido, formato) if e.chipper], dosis="chipper")
        if not ida:
            return None
        camino = ida + ida[-2::-1] if pedido.formato == "espejo" else ida
        return Borrador(pedido.formato, [camino], self.reloj.segundos([camino]),
                        {"ejercicios": camino}, [(ida, False)])

    def _buy_in(self, pedido, formato, rng) -> Borrador | None:
        """Entrada, rondas y la misma entrada para cerrar."""
        pool = self._elegibles(pedido, formato)
        entradas = [e for e in pool if e.chipper and e not in pedido.obligatorios
                    and (e.modalidad == "M" or e.patrones == {"core"})]
        n = self._cuantos(pedido, formato, rng)
        if not entradas or not n:
            return None
        e = rng.choice(entradas)
        ronda = self._ronda(pedido, formato, rng, [x for x in pool if x.id not in self._no_van[e.id]], n=n - 1)
        if not ronda:
            return None
        ronda, peso = self._mismo_peso(ronda, e, rng)
        entrada = Item(e, rng.choice(e.chipper), peso)
        if not formato["entrada_seg"][0] <= entrada.segundos <= formato["entrada_seg"][1]:
            return None
        rondas = rng.choice(formato["rondas"])
        todo = [[entrada], *[ronda] * rondas, [entrada]]
        return Borrador(pedido.formato, todo, self.reloj.segundos(todo),
                        {"entrada": entrada, "rondas": rondas, "ejercicios": ronda},
                        [(ronda, True)], por_ronda=ronda)

    def _cada_minuto(self, pedido, formato, rng) -> Borrador | None:
        """For Time de un ejercicio, con otro que frena al empezar cada minuto."""
        principales = [e for e in pedido.ejercicios if e.id == "cal_bike" or (e.couplet and e.modalidad != "M")]
        if not principales:
            return None
        e = rng.choice(principales)
        frenos = [x for x in pedido.ejercicios
                  if x.id not in self._no_van[e.id] and (x.couplet or "salto" in x.patrones)]
        if not frenos:
            return None
        f = rng.choice(frenos)
        cortas = (4, 5) if "piso" in f.patrones or f.id in self.unbroken else ()
        pesos = self._pesos([e, f], rng)
        freno = Item(f, rng.choice(f.series + cortas), pesos[f.id])
        meta = Item(e, rng.choice(formato["meta"]), pesos[e.id])

        if meta.cantidad > formato["meta_max_unbroken"] * self.unbroken.get(e.id, math.inf):
            return None
        if freno.cantidad > formato["parte_del_unbroken"] * self.unbroken.get(f.id, math.inf):
            return None
        if not formato["freno_seg"][0] <= freno.segundos <= formato["freno_seg"][1]:
            return None
        # Reps del principal que entran en lo que queda de cada minuto (15 % de fatiga).
        avance = (60 - freno.segundos - 2 * self.transicion) / (e.segundos_por_rep(meta.kg) * 1.15)
        avance = min(avance, self.reloj.serie_comoda(e))
        if not formato["avance"][0] <= avance <= formato["avance"][1]:
            return None
        minutos = math.ceil(meta.cantidad / avance)
        return Borrador(pedido.formato, [[meta], [freno.con(freno.cantidad * minutos)]], minutos * 60,
                        {"meta": meta, "freno": freno}, [([meta, freno], True)])

    # ─── Con reloj ─────────────────────────────────────────────

    def _con_ventana(self, pedido, formato, rng) -> Borrador | None:
        """Every y ON - OFF: el trabajo ocupa buena parte de la ventana."""
        ronda = self._ronda(pedido, formato, rng, self._elegibles(pedido, formato))
        if not ronda:
            return None
        trabaja = self.reloj.por_ronda(ronda)
        desde, hasta = pedido.trabajo or formato["trabajo"]
        if "ventanas" in formato:
            posibles = [(on, off) for on, off in formato["ventanas"] if desde <= trabaja / (on * 60) <= hasta]
        else:
            primera, ultima = formato["ventana_seg"]
            posibles = [(v / 60, 0) for v in range(primera, ultima + 1, 30) if desde <= trabaja / v <= hasta]
        if not posibles:
            return None
        on, off = rng.choice(posibles)
        n = rng.choice(formato["rondas"])
        return Borrador(
            pedido.formato, [ronda] * n, n * (on + off) * 60,
            {"rondas": n, "ventana": reloj_corto(on), "on": reloj_corto(on), "off": reloj_corto(off),
             "ejercicios": ronda},
            [(ronda, True)], por_ronda=ronda, trabajo=(trabaja, on * 60),
        )

    def _max_reps(self, pedido, formato, rng) -> Borrador | None:
        """Intervalos con una parte fija y lo que queda a máximas reps, hasta una meta."""
        pool = self._elegibles(pedido, formato)
        remates = [e for e in pool if e.id not in self._armado["sin_maximas_reps"]
                   and e not in pedido.obligatorios
                   and (e.id == "cal_bike" or (e.couplet and e.modalidad == "W"))]
        n = self._cuantos(pedido, formato, rng)
        if not remates or not n:
            return None
        e = rng.choice(remates)
        fijos = self._ronda(pedido, formato, rng, [x for x in pool if x.id not in self._no_van[e.id]], n=n - 1)
        if not fijos:
            return None
        fijos, peso = self._mismo_peso(fijos, e, rng)

        ventanas = rng.choice(formato["ventanas"])
        fija = self.reloj.segundos([fijos])
        desde, hasta = formato["parte_fija"]
        if not desde <= fija / (min(ventanas) * 60) <= hasta:
            return None
        libre = sum(max(0, v * 60 - fija * 1.08) for v in ventanas)
        llega = libre / (e.segundos_por_rep(peso) * 1.45)      # con cortes y fatiga
        # La meta tiene que quedar cerca, pero alcanzarla.
        metas = [m for m in formato["meta"] if 0.70 * llega <= m <= 0.95 * llega]
        if not metas:
            return None
        remate = Item(e, max(metas), peso)
        iguales = len(set(ventanas)) == 1
        minutos = sum(ventanas) + formato["descanso_min"] * (len(ventanas) - 1)
        return Borrador(
            pedido.formato, [fijos] * len(ventanas) + [[remate]], minutos * 60,
            {"cuantos": len(ventanas), "descanso": formato["descanso_min"],
             "ventanas": ventanas[0] if iguales else "{}, {} y {}".format(*ventanas),
             "ejercicios": fijos, "remate": remate.con(0),
             "meta": f"{remate.cantidad} {e.unidad}"},
            [([*fijos, remate], False)], por_ronda=fijos, remate=remate,
        )

    def _estaciones(self, pedido, formato, rng) -> Borrador | None:
        """Como Fight Gone Bad: un minuto por estación, máximas reps."""
        n = self._cuantos(pedido, formato, rng)
        pool = [e for e in self._elegibles(pedido, formato)
                if e.nivel < 3 and "carrera" not in e.patrones and e.id not in self._armado["sin_maximas_reps"]
                and (e.couplet or e.modalidad == "M" or e.id in formato["tambien"])]
        elegidos = self._elegir(pool, n, rng, pedido.obligatorios) if n else None
        pesos = self._pesos(elegidos, rng, liviano=True) if elegidos else None
        if pesos is None:
            return None
        # De cada minuto se calculan unos 36 segundos de trabajo real.
        items = [Item(e, max(1, int(36 / e.segundos_por_rep(pesos[e.id]))), pesos[e.id]) for e in elegidos]
        rondas = formato["rondas"][0]
        minutos = rondas * (n + 1) - 1
        return Borrador(pedido.formato, [items] * rondas, minutos * 60,
                        {"rondas": rondas, "ejercicios": [i.con(0) for i in items]}, [(items, True)])

    def _amrap(self, pedido, formato, rng) -> Borrador | None:
        ronda = self._ronda(pedido, formato, rng, self._elegibles(pedido, formato))
        if not ronda:
            return None
        desde, hasta = pedido.minutos or formato["minutos"]
        minutos = rng.choice(range(desde, hasta + 1, 2))
        vueltas = minutos * 60 / self.reloj.por_ronda(ronda, 3)
        return Borrador(pedido.formato, [ronda] * max(1, int(vueltas)), minutos * 60,
                        {"minutos": minutos, "ejercicios": ronda}, [(ronda, True)],
                        por_ronda=ronda, vueltas=(vueltas,))

    def _amrap_partes(self, pedido, formato, rng) -> Borrador | None:
        """Dos AMRAP distintos con descanso entre medio."""
        ronda = self._ronda(pedido, formato, rng, self._elegibles(pedido, formato))
        if not ronda:
            return None
        a, b = ronda[:len(ronda) // 2], ronda[len(ronda) // 2:]
        minutos = rng.choice(formato["bloque_min"])
        vueltas = tuple(minutos * 60 / self.reloj.por_ronda(parte, 3) for parte in (a, b))
        rondas = [a] * max(1, int(vueltas[0])) + [b] * max(1, int(vueltas[1]))
        return Borrador(pedido.formato, rondas, (2 * minutos + formato["descanso_min"]) * 60,
                        {"minutos": minutos, "descanso": formato["descanso_min"],
                         "ejercicios_a": a, "ejercicios_b": b},
                        [(a, True), (b, True)], por_ronda=ronda, vueltas=vueltas)

    def _escalera_amrap(self, pedido, formato, rng) -> Borrador | None:
        """AMRAP que suma reps en cada ronda: 3, 6, 9, 12..."""
        ronda = self._ronda(pedido, formato, rng, [e for e in pedido.ejercicios if e.couplet])
        if not ronda:
            return None
        paso = rng.choice(formato["pasos"])
        minutos = rng.randint(*formato["minutos"])
        rondas: list[Ronda] = []
        for n in range(1, formato["vueltas"][1] + 2):
            siguiente = rondas + [[i.con(paso * n) for i in ronda]]
            if self.reloj.segundos(siguiente) > minutos * 60:
                break
            rondas = siguiente
        if not rondas:
            return None
        return Borrador(
            pedido.formato, rondas, minutos * 60,
            {"minutos": minutos, "paso": paso, "ejercicios": [i.con(0) for i in ronda],
             "esquema": " - ".join(str(paso * n) for n in range(1, 6)) + " ..."},
            [(ronda, True)], vueltas=(len(rondas),),
        )

    def _emom(self, pedido, formato, rng) -> Borrador | None:
        ronda = self._ronda(pedido, formato, rng, self._elegibles(pedido, formato))
        if not ronda:
            return None
        vueltas = rng.choice(formato["vueltas"])
        minutos = len(ronda) * vueltas
        return Borrador(pedido.formato, [ronda] * vueltas, minutos * 60,
                        {"minutos": minutos, "ejercicios": ronda}, [(ronda, True)], por_ronda=ronda)


def reloj_corto(minutos: float) -> str:
    """4 → '4' · 4.5 → '4:30'."""
    entero = int(minutos)
    return f"{entero}:30" if minutos != entero else str(entero)


# ═══════════════════════════════════════════════════════════════
# TEXTO
# ═══════════════════════════════════════════════════════════════

class Redactor:
    """Pasa un borrador a las líneas de la planilla, con los textos del YAML."""

    CON_TOPE = ("couplet", "triplet", "rondas", "escalera", "chipper", "espejo", "buy_in", "cada_minuto")

    def __init__(self, reglas: dict):
        self._textos = reglas["texto"]
        self._margen = reglas["tiempo"]["margen_tope"]

    def item(self, item: Item) -> str:
        """'12 T2B' · '200 Mts Run' · 'T2B' si no lleva cantidad."""
        molde = self._textos["unidades"][item.ejercicio.unidad]
        return molde.format(n=item.cantidad or "", nombre=item.ejercicio.nombre).strip()

    def escribir(self, b: Borrador) -> list[tuple[str, Ejercicio | None]]:
        """Las líneas del WOD, cada una con el ejercicio que nombra (si nombra uno)."""
        lineas: list[tuple[str, Ejercicio | None]] = []
        for molde in self._textos["formatos"][b.formato]:
            clave = molde.strip("{}")
            valor = b.textos.get(clave)
            if molde == f"{{{clave}}}" and isinstance(valor, list):
                lineas += [self._de_lista(b.formato, n, i) for n, i in enumerate(valor, 1)]
                continue
            nombrado = next((v.ejercicio for k, v in b.textos.items()
                             if isinstance(v, Item) and f"{{{k}}}" in molde), None)
            textos = {k: self.item(v) if isinstance(v, Item) else v for k, v in b.textos.items()}
            lineas.append((molde.format(**textos), nombrado))
        return lineas + [(t, None) for t in self._cargas(b) + self._tope(b)]

    def _de_lista(self, formato: str, numero: int, item: Item) -> tuple[str, Ejercicio]:
        texto = self.item(item)
        if formato == "emom":
            texto = self._textos["estacion_emom"].format(numero=numero, linea=texto)
        return texto, item.ejercicio

    def _cargas(self, b: Borrador) -> list[str]:
        """'Barbell: 40 Kg' · "Db's: 15 Kg" · 'Box: 50 cm', una vez cada una."""
        moldes, lineas = self._textos["cargas"], []
        for item in b.items:
            if not item.kg:
                continue
            for implemento in sorted(item.ejercicio.implementos):
                clave = f"par_{implemento}" if item.ejercicio.par else implemento
                lineas.append(moldes[clave].format(kg=f"{item.kg:g}".replace(".", ",")))
        lineas += [moldes["cajon"].format(cm=e.cajon) for e in b.ejercicios if e.cajon]
        return list(dict.fromkeys(lineas))

    def _tope(self, b: Borrador) -> list[str]:
        if b.formato not in self.CON_TOPE:
            return []
        return [self._textos["tope"].format(minutos=math.ceil(b.segundos * self._margen / 60))]
