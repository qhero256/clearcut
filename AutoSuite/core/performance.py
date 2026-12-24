"""
Qué puede con este equipo: núcleos, memoria y tarjeta gráfica, y el nivel elegido.

El nivel cambia la nitidez de la vista previa, la velocidad de exportar y qué
modelo de IA se propone. «Potente» nunca se activa solo: lo decide el usuario.
"""

import functools
import os
import shutil
import subprocess
import sys

from core import settings
from core.components import machine
from core.paths import NO_WINDOW

LEVELS = {
    "ligero": ("Ligero", "Para equipos modestos: todo va fluido y gasta poco."),
    "equilibrado": ("Equilibrado", "Para un PC normal de los últimos años."),
    "potente": ("Potente", "Usa los modelos de IA más grandes y la tarjeta gráfica."),
}
PREVIEW = {"ligero": 2, "equilibrado": 1, "potente": 0}         # Player.max_level (0 = nitidez completa)
SPEED = {"ligero": "rapido", "equilibrado": "equilibrado", "potente": "mejor"}


def cores() -> int:
    return os.cpu_count() or 2


@functools.lru_cache(1)
def ram_gb() -> float:
    try:
        if sys.platform == "win32":
            import ctypes

            class M(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong)] + [
                    (n, ctypes.c_ulonglong) for n in ("total", "free", "tp", "ap", "tv", "av", "ae")]
            m = M(dwLength=ctypes.sizeof(M))
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return m.total / 2**30
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30
    except (AttributeError, OSError, ValueError):
        return 4.0


@functools.lru_cache(1)
def gpu() -> dict:
    """{"kind": nvidia|directml|coreml|"", "name", "vram"}. Tarda un instante: fuera del hilo de la ventana."""
    smi = shutil.which("nvidia-smi")
    if smi and sys.platform in ("linux", "win32") and machine() == "x86_64":
        try:
            r = subprocess.run([smi, "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader,nounits"],
                               capture_output=True, encoding="utf-8", errors="replace", timeout=10, creationflags=NO_WINDOW)
            nom, mb, drv = [x.strip() for x in r.stdout.strip().splitlines()[0].split(",")]
            if int(drv.split(".")[0]) >= 525 and int(mb) >= 3500:       # lo que pide CUDA 12
                return {"kind": "nvidia", "name": nom, "vram": int(mb) / 1024}
        except (OSError, ValueError, IndexError, subprocess.SubprocessError):
            pass
    if sys.platform == "win32" and machine() == "x86_64" and sys.getwindowsversion().build >= 18362:
        return {"kind": "directml", "name": "DirectX 12", "vram": 0}
    if sys.platform == "darwin" and machine() == "arm64":
        return {"kind": "coreml", "name": "Apple", "vram": ram_gb()}
    return {"kind": "", "name": "", "vram": 0}


def suggested() -> str:
    """El nivel que se pone solo la primera vez (nunca «potente»)."""
    return "ligero" if cores() <= 4 or ram_gb() < 7.5 else "equilibrado"


def can_power() -> bool:
    """¿Se le puede recomendar el modo Potente?"""
    return cores() >= 8 and ram_gb() >= 14 and (gpu()["kind"] in ("nvidia", "coreml") or cores() >= 12)


def level() -> str:
    v = settings.get("level")
    return v if v in LEVELS else suggested()


def set_level(v: str) -> None:
    settings.set("level", v)
