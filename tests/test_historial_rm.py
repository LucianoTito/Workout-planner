"""
Tests del historial de marcas (data/historial/*.yaml).
Corré:  python tests/test_historial_rm.py

Regla principal: el perfil del atleta (config/atletas/<x>.yaml) tiene que
mostrar, para cada ejercicio, el valor testeado MÁS RECIENTE del historial.
Así nunca queda un RM nuevo cargado en un lado y olvidado en el otro.

Excepción: un ejercicio puede tener en el perfil un RM de TRABAJO que nadie
midió (una variante nueva recalibrada, por ejemplo). Eso se declara en
`rm_trabajo:` del historial y se compara contra el valor declarado. Solo vale
mientras el ejercicio no tenga ninguna marca medida: cuando se mide, el test
falla hasta que se borre la entrada de `rm_trabajo`.
"""

import sys
import os
from pathlib import Path

import yaml

RAIZ = Path(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CARPETA = RAIZ / "data" / "historial"


def _cargar(ruta):
    with open(ruta, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def _historiales():
    return sorted(CARPETA.glob("*.yaml"))


def _ultimo_valor(periodos, seccion, clave):
    """Valor no-null más reciente de `seccion.clave` (o de `clave` si seccion=None)."""
    for p in reversed(periodos):
        valor = p.get(clave) if seccion is None else (p.get(seccion) or {}).get(clave)
        if valor is not None:
            return valor
    return None


def test_hay_historiales_y_cada_uno_tiene_perfil():
    assert _historiales(), "no hay archivos en data/historial/"
    for ruta in _historiales():
        perfil = RAIZ / "config" / "atletas" / ruta.name
        assert perfil.exists(), f"{ruta.name} no tiene perfil en config/atletas/"


def test_periodos_en_orden_y_sin_claves_repetidas():
    for ruta in _historiales():
        claves = [p["clave"] for p in _cargar(ruta)["periodos"]]
        assert claves == sorted(claves), f"{ruta.name}: períodos fuera de orden {claves}"
        assert len(claves) == len(set(claves)), f"{ruta.name}: clave repetida"


def test_perfil_coincide_con_el_ultimo_valor_testeado():
    for ruta in _historiales():
        hist = _cargar(ruta)
        periodos = hist["periodos"]
        rm_trabajo = hist.get("rm_trabajo") or {}
        perfil = _cargar(RAIZ / "config" / "atletas" / ruta.name)

        for ejercicio, valor_perfil in perfil.get("rm", {}).items():
            if ejercicio in rm_trabajo:
                declarado = rm_trabajo[ejercicio]["valor"]
                assert declarado == valor_perfil, (
                    f"{ruta.name}: {ejercicio} = {valor_perfil} en el perfil, "
                    f"pero rm_trabajo del historial declara {declarado}"
                )
                continue
            ultimo = _ultimo_valor(periodos, "rm", ejercicio)
            assert ultimo == valor_perfil, (
                f"{ruta.name}: {ejercicio} = {valor_perfil} en el perfil, "
                f"pero el último testeo del historial dice {ultimo}"
            )

        ultimo_rpm = _ultimo_valor(periodos, None, "crucero_rpm")
        assert ultimo_rpm == perfil.get("crucero_rpm"), (
            f"{ruta.name}: crucero_rpm {perfil.get('crucero_rpm')} en el perfil "
            f"vs {ultimo_rpm} en el historial"
        )


def test_rm_trabajo_no_tapa_una_marca_medida():
    """Un RM de trabajo solo vale mientras el ejercicio no tenga marca medida."""
    for ruta in _historiales():
        hist = _cargar(ruta)
        for ejercicio, datos in (hist.get("rm_trabajo") or {}).items():
            medido = _ultimo_valor(hist["periodos"], "rm", ejercicio)
            assert medido is None, (
                f"{ruta.name}: {ejercicio} está declarado como RM de trabajo "
                f"pero el historial ya tiene una marca medida ({medido}). "
                f"Borrá la entrada de rm_trabajo."
            )
            assert datos.get("motivo"), (
                f"{ruta.name}: {ejercicio} en rm_trabajo sin `motivo`"
            )


def test_atleta_coincide_con_el_perfil():
    for ruta in _historiales():
        hist = _cargar(ruta)
        perfil = _cargar(RAIZ / "config" / "atletas" / ruta.name)
        assert hist["atleta"] == perfil["nombre"]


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
