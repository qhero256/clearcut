"""
Quitar de este equipo todo lo que ClearCut instaló, descargó o guardó.

Solo toca carpetas propias y conocidas. Los proyectos y los videos no se borran
nunca. Lo mismo hacen `uninstall.sh` y `uninstall.ps1` sin necesitar la app:
`tests/test_core.py` comprueba que las listas coinciden y
`scripts/probar_instalacion.py`, en los tres sistemas, que no queda nada.
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

from core import paths, settings

# «app» es el propio programa cuando se instaló con la orden; con el ZIP está donde lo puso la persona y no se toca.
OWN = ("app", "app.nueva", "app.vieja", "venv", "packs", "models", "bin", "sonidos", "python")


def folders() -> list[Path]:
    d = paths.data_dir()
    return [p for n in OWN if (p := d / n).exists()]


def size(dirs=None) -> int:
    n = 0
    for d in folders() if dirs is None else dirs:
        for raiz, _, archivos in os.walk(d):
            for a in archivos:
                try:
                    n += os.lstat(os.path.join(raiz, a)).st_size
                except OSError:
                    pass
    return n


def by_command() -> bool:
    """¿El programa vive en la carpeta de datos (instalado con la orden) o donde lo descomprimió la persona?"""
    return Path(__file__).resolve().is_relative_to(paths.data_dir().resolve())


def traces() -> list[Path]:
    """Lo que hay que borrar al desinstalar: descargas, ajustes, temporales de un cierre brusco y, en Mac, lo que apunta el sistema."""
    todo = [*folders(), settings.config_dir(), *Path(tempfile.gettempdir()).glob("clearcut[_-]*")]
    if sys.platform == "darwin":
        for n in ("Preferences", "Caches", "Saved Application State", "HTTPStorages"):
            todo += (Path.home() / "Library" / n).glob("net.qhero.clearcut*")
    return todo


_SH = """i=0; while kill -0 "$1" 2>/dev/null && [ $i -lt 300 ]; do sleep .2; i=$((i+1)); done
d=$2; shift 2; rm -rf -- "$@"; rm -f -- "$d/instalando.lock"; rmdir -- "$d/.preparando" "$d" 2>/dev/null"""


def remove_when_closed() -> None:
    """
    Borra todo cuando la app ya se haya cerrado: Windows no deja borrar un
    python.exe en marcha, y la app aún escribe al salir. Las rutas viajan como
    argumento o como variable, nunca dentro del texto de la orden: valen con
    espacios, comillas o «%».
    """
    datos, dirs = str(paths.data_dir()), [str(p) for p in traces()]
    if sys.platform != "win32":
        subprocess.Popen(["/bin/sh", "-c", _SH, "sh", str(os.getpid()), datos, *dirs],
                         start_new_session=True, close_fds=True, cwd="/",
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return
    env = {**os.environ, "CC_D": datos, "CC_PID": str(os.getpid()), **{f"CC_{i}": d for i, d in enumerate(dirs)}}
    lineas = ["@echo off", "set n=0", ":espera", "ping -n 2 127.0.0.1 >nul", "set /a n+=1", "if %n% geq 60 goto borra",
              'tasklist /fi "PID eq %CC_PID%" 2>nul | find "%CC_PID%" >nul', "if not errorlevel 1 goto espera", ":borra"]
    for _ in range(5):              # el lanzador de Python tarda un poco más que la app en soltar sus archivos
        lineas += ["ping -n 3 127.0.0.1 >nul"] + [x for i in range(len(dirs))
                                                 for x in (f'if exist "%CC_{i}%" rmdir /s /q "%CC_{i}%"', f'if exist "%CC_{i}%" del /f /q "%CC_{i}%"')]
    lineas += ['del /q "%CC_D%\\instalando.lock" 2>nul', 'rmdir "%CC_D%" 2>nul', 'del "%~f0"', ""]
    fd, bat = tempfile.mkstemp(suffix=".bat", prefix="clearcut_quitar_")
    with os.fdopen(fd, "w", newline="\r\n") as f:
        f.write("\n".join(lineas))
    # cmd quita las comillas de una ruta con «&» o paréntesis si no van dobles, y la variable evita que lea sus «%».
    # Se trabaja desde System32: ahí están «ping», «tasklist» y «find», y con Git instalado «find» podría ser otro.
    sistema = os.path.join(os.environ["SystemRoot"], "System32")
    subprocess.Popen(f'"{sistema}\\cmd.exe" /d /s /c ""%CC_BAT%""', env={**env, "CC_BAT": bat}, cwd=sistema, close_fds=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=paths.NO_WINDOW | 0x00000200)     # sin ventana y suelto de esta app
