"""
Carpetas de ClearCut en cada sistema y puesta a punto del PATH.

Nada que se descargue va dentro de la carpeta del programa: puede ser de solo
lectura, y estar en un disco lento o con otro formato (en NTFS montado en Linux
los enlaces del entorno de Python se rompen; así dejó de abrir la v4.45).
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

APP = "ClearCut"
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


def data_dir() -> Path:
    forced = os.environ.get("CLEARCUT_DATA")
    if forced:
        base = Path(forced)
    elif sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local") / APP
    elif sys.platform == "darwin":
        base = Path.home() / "Library/Application Support" / APP
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / APP
    base.mkdir(parents=True, exist_ok=True)
    return base


def sub(name: str) -> Path:
    d = data_dir() / name
    d.mkdir(parents=True, exist_ok=True)
    return d


def bin_dir() -> Path:
    return sub("bin")


def models_dir() -> Path:
    return sub("models")


def venv_dir() -> Path:
    return data_dir() / "venv"


def exe(name: str) -> str:
    return name + (".exe" if sys.platform == "win32" else "")


def setup_path() -> None:
    """
    Deja `ffmpeg` localizable para todos los motores.

    Se usa el del sistema si lo hay; si no, el que trae el paquete de pip
    `imageio-ffmpeg` (comprobado por suma al instalar), con el nombre `ffmpeg`.
    La carpeta propia va al FINAL del PATH: así nunca tapa un programa del
    sistema.
    """
    b = str(bin_dir())
    partes = os.environ.get("PATH", "").split(os.pathsep)
    if b not in partes:
        os.environ["PATH"] = os.pathsep.join([*partes, b])
    if shutil.which("ffmpeg"):
        return
    try:
        import imageio_ffmpeg
        src = Path(imageio_ffmpeg.get_ffmpeg_exe())
    except Exception:
        return
    dst = bin_dir() / exe("ffmpeg")
    try:
        if dst.exists() or dst.is_symlink():
            dst.unlink()
        try:
            os.symlink(src, dst)
        except OSError:      # Windows sin permiso para enlaces
            shutil.copy2(src, dst)
    except OSError:
        pass


def runs(path: str, *args: str) -> bool:
    """True si el programa arranca de verdad (regla 21)."""
    try:
        return subprocess.run([path, *args], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              timeout=60, creationflags=NO_WINDOW).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False
