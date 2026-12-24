"""
Traducción español/inglés.

Las claves son el texto en español: el código se lee en castellano y, si falta una traducción, sale
el español en vez de un hueco. El inglés vive en `core/lang_en.py`.

    from core.i18n import t, tp
    label(t("Procesar"))        # textos fijos
    say(tp(mensaje))            # avisos de los motores, que ya traen sus números y nombres dentro

El idioma se recuerda en los ajustes del usuario. La primera vez se toma del sistema: español si el
equipo está en español (o no se sabe) e inglés si está en cualquier otro idioma.
Control: `tools/i18n_check.py` y `tests/test_english.py`.
"""

import functools
import locale
import os
import re
import sys
from pathlib import Path

from core import settings
from core.lang_en import EN as _EN

_LEGACY_LANG_FILE = Path(__file__).resolve().parent.parent / ".lang"      # hasta la v4.41 se guardaba aquí
_lang = "es"

LANGUAGES = {"es": "Español", "en": "English"}


def get_lang() -> str:
    return _lang


def set_lang(lang: str):
    """Cambia el idioma y lo recuerda para la próxima vez."""
    global _lang
    _lang = "en" if str(lang).lower().startswith("en") else "es"
    settings.set("lang", _lang)


def system_lang() -> str:
    """Idioma del equipo: "es" o "en"."""
    cod = ""
    try:
        if sys.platform == "win32":
            import ctypes
            cod = locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage(), "")
        elif sys.platform == "darwin":
            import subprocess
            r = subprocess.run(["/usr/bin/defaults", "read", "-g", "AppleLanguages"], capture_output=True, encoding="utf-8", errors="replace", timeout=3)
            cod = (re.findall(r"[a-z]{2}", r.stdout) or [""])[0]
        else:
            cod = next((v for v in map(os.environ.get, ("LC_ALL", "LC_MESSAGES", "LANG")) if v), "")
    except Exception:
        pass        # no saberlo no puede impedir que la app abra
    return "es" if cod[:2].lower() in ("", "es", "c", "c.", "po") else "en"


def load_lang() -> str:
    """Lee el idioma guardado; si no hay ninguno, el del equipo."""
    global _lang
    saved = settings.get("lang")
    if saved not in LANGUAGES:
        try:
            saved = _LEGACY_LANG_FILE.read_text(encoding="utf-8").strip().lower()
        except (OSError, UnicodeDecodeError):
            saved = None
        if saved in LANGUAGES:
            settings.set("lang", saved)
    _lang = saved if saved in LANGUAGES else system_lang()
    return _lang


def t(text: str) -> str:
    """Traduce un texto. Si no hay traducción, devuelve el original."""
    return _EN.get(text, text) if _lang == "en" else text


@functools.lru_cache(1)
def _patterns() -> list:
    """Avisos con huecos, de más a menos texto fijo: así gana siempre el más concreto."""
    ks = sorted((k for k in _EN if "{}" in k), key=len, reverse=True)
    return [(re.compile("(.*?)".join(map(re.escape, k.split("{}"))), re.S), _EN[k]) for k in ks]


def tp(text: str) -> str:
    """Traduce un aviso que ya trae sus datos dentro («Exportando… 40 %»)."""
    if _lang != "en" or text in _EN:
        return t(text)
    for rx, en in _patterns():
        m = rx.fullmatch(text)
        if m:
            return en.format(*(_EN.get(g, g) for g in m.groups()))
    return text


load_lang()
