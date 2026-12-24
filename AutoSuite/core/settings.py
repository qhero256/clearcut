"""
Ajustes que se recuerdan entre sesiones (idioma, avisos ya vistos...).

Se guardan en la carpeta de configuración que le corresponde a cada sistema, NO
dentro de la carpeta del programa:

    Windows   %APPDATA%\\ClearCut\\settings.json
    macOS     ~/Library/Application Support/ClearCut/settings.json
    Linux     ~/.config/ClearCut/settings.json

Por qué fuera del programa: la carpeta de la app puede estar en un sitio de solo
lectura (Archivos de programa, /opt, una unidad de red, un .dmg montado) y
entonces no habría dónde escribir. Además así el desinstalador tiene un único
sitio que limpiar.

Todo está blindado con try/except a propósito: un ajuste que no se puede leer o
escribir NUNCA debe impedir que la app arranque. En el peor caso se usan los
valores por defecto y solo se pierde la memoria entre sesiones.

Uso:
    from core import settings
    settings.get("hide_donate", False)
    settings.set("hide_donate", True)
"""

import json
import os
import platform
from pathlib import Path


_APP_DIR_NAME = "ClearCut"
_cache: dict | None = None


def config_dir() -> Path:
    """Carpeta de configuración del usuario para esta app."""
    system = platform.system()
    if system == "Windows":
        base = os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming")
    elif system == "Darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config")
    return Path(base) / _APP_DIR_NAME


def config_file() -> Path:
    return config_dir() / "settings.json"


def _load() -> dict:
    global _cache
    if _cache is None:
        try:
            _cache = json.loads(config_file().read_text(encoding="utf-8"))
            if not isinstance(_cache, dict):
                _cache = {}
        except Exception:
            _cache = {}
    return _cache


def get(key: str, default=None):
    return _load().get(key, default)


def set(key: str, value) -> bool:  # noqa: A001 (nombre corto a propósito)
    """Guarda un ajuste. Devuelve True si se pudo escribir en disco."""
    data = _load()
    data[key] = value
    try:
        d = config_dir()
        d.mkdir(parents=True, exist_ok=True)
        # Escritura atómica: si la app se cierra a media escritura, el archivo
        # viejo sigue entero en vez de quedar truncado y romper el arranque.
        tmp = d / "settings.json.tmp"
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=True),     # una ruta que no sea UTF-8 también se guarda
                       encoding="utf-8")
        tmp.replace(config_file())
        return True
    except Exception:
        return False
