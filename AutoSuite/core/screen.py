"""
Lo que Qt necesita del sistema para abrir ventanas en Linux.

Qt exige `libxcb-cursor` y casi ninguna distribución la trae puesta: sin ella el
programa se cierra solo y sin decir nada. ClearCut lleva la suya (Debian, MIT) y
la usa únicamente si el sistema no la tiene.
"""

import contextlib
import ctypes
import importlib.util
import os
import platform
import sys
from pathlib import Path

from core import paths

LIB = "libxcb-cursor.so.0"
OWN = Path(__file__).resolve().parents[1] / "assets" / "linux"


def _load_own() -> None:
    """Una vez cargada, Qt la encuentra por su nombre."""
    src = OWN / platform.machine() / LIB
    try:
        ctypes.CDLL(str(src), mode=ctypes.RTLD_GLOBAL)
        return
    except OSError:
        pass
    # Hay discos (NTFS comprimido, montajes sin ejecución) de los que Linux no
    # carga librerías: se usa una copia en la carpeta de datos.
    with contextlib.suppress(OSError):
        dst, datos = paths.bin_dir() / LIB, src.read_bytes()
        if not dst.exists() or dst.read_bytes() != datos:
            dst.unlink(missing_ok=True)
            dst.write_bytes(datos)
        ctypes.CDLL(str(dst), mode=ctypes.RTLD_GLOBAL)


def missing() -> str:
    """Nombre de la pieza que falta para mostrar ventanas, o «» si está todo."""
    if sys.platform != "linux" or os.environ.get("QT_QPA_PLATFORM"):
        return ""
    try:
        ctypes.CDLL(LIB, mode=ctypes.RTLD_GLOBAL)
    except OSError:
        _load_own()
    if os.environ.get("WAYLAND_DISPLAY"):
        return ""                               # ahí Qt no pasa por xcb
    qt = importlib.util.find_spec("PySide6").submodule_search_locations[0]
    try:
        ctypes.CDLL(os.path.join(qt, "Qt", "plugins", "platforms", "libqxcb.so"))
    except OSError as e:
        return str(e).split(":")[0]
    return ""
