"""Tipos de letra que vienen con la app (libres, OFL): iguales en Windows, Linux y macOS."""

import functools
import os
import re
import sys

from PySide6.QtGui import QFontDatabase

DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "fonts")
VARIABLE = ("Montserrat", "Oswald", "Playfair Display", "Caveat")      # un solo archivo con todos los grosores

_CJK = "[\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff\uff66-\uff9f\U00020000-\U0003ffff]"
# Dónde se puede partir una línea sin espacios: junto a una letra china o japonesa, pero ni tras «(» ni antes de «。» o una letra pequeña.
BREAK = re.compile(f"(?:(?<={_CJK})|(?<=[、。，．！？：；）」』】〕》〉])|(?={_CJK}))(?<=.)(?=.)(?<![(（「『【〔《〈])(?![)）」』】〕》〉、。，．！？!?：；:;…ー々ぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮ])")

@functools.lru_cache(1)
def load_fonts() -> tuple[str, ...]:
    """Carga los incluidos una sola vez y devuelve sus familias."""
    out = []
    for n in sorted(os.listdir(DIR)) if os.path.isdir(DIR) else []:
        if n.endswith(".ttf"):
            i = QFontDatabase.addApplicationFont(os.path.join(DIR, n))
            out += QFontDatabase.applicationFontFamilies(i) if i >= 0 else []
    if sys.platform == "darwin":        # sin decirlo, el ancho de un emoji cambia según qué texto se dibujó antes (medido)
        QFontDatabase.setApplicationEmojiFontFamilies(["Apple Color Emoji"])
    return tuple(f for f in dict.fromkeys(out) if not f.endswith(" Thin"))


def families() -> list[str]:
    """Primero las incluidas; luego las del sistema."""
    suyas = [f for f in load_fonts() if f != "Inter"]
    return [*suyas, *(f for f in QFontDatabase.families() if f not in suyas and not f.startswith((".", "@"))
                      and f != "Montserrat Thin"
                      and QFontDatabase.isSmoothlyScalable(f))]
