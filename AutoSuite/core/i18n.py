"""
Los idiomas de ClearCut.

Las claves son el texto en español: el código se lee en castellano y, si falta una traducción, sale
el español en vez de un hueco. Cada idioma es un archivo, `core/lang/<código>.json`, y solo se carga el elegido.

    from core.i18n import t, tp
    label(t("Procesar"))        # textos fijos
    say(tp(mensaje))            # avisos de los motores, que ya traen sus números y nombres dentro

El idioma se recuerda en los ajustes del usuario. La primera vez se toma del sistema: español si no se sabe,
e inglés si el equipo está en uno que ClearCut no habla. Control: `tools/i18n_check.py` y `tests/test_languages.py`.
"""

import json
import functools
import locale
import os
import re
import sys
from pathlib import Path

from core import settings

_LEGACY_LANG_FILE = Path(__file__).resolve().parent.parent / ".lang"      # hasta la v4.41 se guardaba aquí
_lang = "es"
_words: dict[str, str] = {}

LANGUAGES = {
    "es": "Español", "en": "English", "pt": "Português", "fr": "Français", "it": "Italiano", "id": "Bahasa Indonesia", "fil": "Filipino",
    "tr": "Türkçe", "el": "Ελληνικά", "ja": "日本語", "zh": "中文", "hi": "हिन्दी", "ar": "العربية", "fa": "فارسی",
}
RTL = {"ar", "fa"}      # se escriben de derecha a izquierda


def words(lang: str) -> dict[str, str]:
    """{texto en español: traducción}. Vacío en español, y si el archivo no se puede leer: la app sale en español, pero sale."""
    try:
        return {} if lang == "es" else json.loads((Path(__file__).parent / "lang" / f"{lang}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _use(lang: str) -> str:
    global _lang, _words
    _lang, _words = lang, words(lang)
    _patterns.cache_clear()
    return lang


def get_lang() -> str:
    return _lang


def set_lang(lang: str):
    """Cambia el idioma y lo recuerda para la próxima vez."""
    settings.set("lang", _use(lang if lang in LANGUAGES else "es"))


def system_lang() -> str:
    """El idioma del equipo, si ClearCut lo habla."""
    cod = ""
    try:
        if sys.platform == "win32":
            import ctypes
            cod = locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage(), "")
        elif sys.platform == "darwin":
            import subprocess
            r = subprocess.run(["/usr/bin/defaults", "read", "-g", "AppleLanguages"], capture_output=True, encoding="utf-8", errors="replace", timeout=3)
            cod = (re.findall(r"[a-z]{2,3}", r.stdout) or [""])[0]
        else:
            cod = next((v for v in map(os.environ.get, ("LC_ALL", "LC_MESSAGES", "LANG")) if v), "")
    except Exception:
        pass        # no saberlo no puede impedir que la app abra
    cod = re.match("[a-z]*", cod.lower())[0]
    cod = {"": "es", "c": "es", "posix": "es", "tl": "fil", "in": "id"}.get(cod, cod)
    return cod if cod in LANGUAGES else "en"


def load_lang() -> str:
    """Lee el idioma guardado; si no hay ninguno, el del equipo."""
    saved = settings.get("lang")
    if saved not in LANGUAGES:
        try:
            saved = _LEGACY_LANG_FILE.read_text(encoding="utf-8").strip().lower()
        except (OSError, UnicodeDecodeError):
            saved = None
        if saved in LANGUAGES:
            settings.set("lang", saved)
    return _use(saved if saved in LANGUAGES else system_lang())


def t(text: str) -> str:
    """Traduce un texto. Si no hay traducción, devuelve el original."""
    return _words.get(text, text)


@functools.lru_cache(1)
def _patterns() -> list:
    """Avisos con huecos, de más a menos texto fijo: así gana siempre el más concreto."""
    ks = sorted((k for k in _words if "{}" in k), key=len, reverse=True)
    return [(re.compile("(.*?)".join(map(re.escape, k.split("{}"))), re.S), _words[k]) for k in ks]


def tp(text: str) -> str:
    """Traduce un aviso que ya trae sus datos dentro («Exportando… 40 %»)."""
    if text in _words:
        return t(text)
    for rx, otro in _patterns():
        m = rx.fullmatch(text)
        if m:
            return otro.format(*map(t, m.groups()))
    return text


load_lang()
