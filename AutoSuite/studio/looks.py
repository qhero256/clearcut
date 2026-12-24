"""
Color de los clips. Todos los ajustes y filtros se juntan en UNA tabla 3D (LUT),
así que diez cambios cuestan lo mismo que uno y se ven igual al exportar.
"""

import os
import tempfile
from functools import lru_cache

import numpy as np

from core.utils import session_tmp

N = 25      # puntos por eje: más no se distingue y tarda más en generarse

# nombre → (etiqueta en español)
FILTERS = {
    "": "Sin filtro", "natural": "Natural", "vivo": "Vívido", "claro": "Claro y limpio", "calido": "Cálido",
    "frio": "Frío", "dorado": "Hora dorada", "cine": "Cine", "cine_verde": "Cine verde", "azul_noche": "Noche azul",
    "neon": "Neón", "pastel": "Pastel", "mate": "Mate", "retro": "Retro 70", "polaroid": "Instantánea",
    "vhs": "Cinta VHS", "sepia": "Sepia", "byn": "Blanco y negro", "noir": "Cine negro",
    "byn_mate": "B y N suave", "duotono": "Duotono turquesa", "invertir": "Negativo",
}
_KEYS = ("filter", "filter_amount", "brightness", "contrast", "saturation", "temperature", "tint",
         "shadows", "highlights")


def _luma(c):
    return (c @ np.array([0.2126, 0.7152, 0.0722], "float32"))[..., None]


def _sat(c, k):
    y = _luma(c)
    return y + (c - y) * k


def _curve(c, k):
    """Contraste en S alrededor del gris medio."""
    c = np.clip(c, 0, 1)
    s = np.where(c < 0.5, 2 * c * c, 1 - 2 * (1 - c) ** 2)
    return c + (s - c) * k


def _tone(c, sombras, luces):
    """Tiñe por separado lo oscuro y lo claro."""
    y = np.clip(_luma(c), 0, 1)
    return c + np.array(sombras, "float32") * (1 - y) ** 2 + np.array(luces, "float32") * y ** 2


def _filter(c, name):
    y = _luma(c)
    f = {
        "natural": lambda: _sat(_curve(c, .15), 1.08),
        "vivo": lambda: _sat(_curve(c, .3), 1.4),
        "claro": lambda: _sat(np.clip(c, 0, 1) ** .82, 1.08) + .01,
        "calido": lambda: _sat(c * [1.07, 1.01, .88], 1.08),
        "frio": lambda: _sat(c * [.9, 1.0, 1.1], 1.02),
        "dorado": lambda: _tone(_sat(_curve(c, .15), 1.15), (.04, .0, -.03), (.09, .035, -.09)),
        "cine": lambda: _tone(_sat(_curve(c, .35), .95), (-.05, .02, .06), (.07, .02, -.06)),
        "cine_verde": lambda: _tone(_sat(_curve(c, .3), .82), (-.03, .035, .0), (.02, .04, -.03)),
        "azul_noche": lambda: _tone(_sat(_curve(c, .2) * .78, .7), (-.02, .0, .1), (-.04, .0, .08)),
        "neon": lambda: _tone(_sat(_curve(c, .45), 1.5), (.07, -.04, .13), (.04, -.02, .06)),
        "pastel": lambda: _sat(c, .72) * .8 + .19,
        "mate": lambda: _sat(c, .88) * .86 + .08,
        "retro": lambda: _tone(_sat(c, .75) * .88 + .07, (.03, .0, .02), (.06, .03, -.1)),
        "polaroid": lambda: _tone(_sat(_curve(c, .1), .9) * .9 + .07, (.0, .02, .05), (.05, .03, -.04)),
        "vhs": lambda: _tone(_sat(c, 1.2) * .85 + .07, (.03, -.02, .05), (.0, .02, .04)),
        "sepia": lambda: y * [1.07, .9, .68] + [.03, .015, 0],
        "byn": lambda: _curve(np.repeat(y, 3, -1), .15),
        "noir": lambda: _curve(_curve(np.repeat(y, 3, -1), 1), .6),
        "byn_mate": lambda: np.repeat(y, 3, -1) * .82 + .1,
        "duotono": lambda: np.array([.04, .06, .16]) * (1 - y) + np.array([.55, 1.0, .95]) * y,
        "invertir": lambda: 1 - c,
    }.get(name)
    return f().astype("float32") if f else c


def _hdr(c, trc):
    """De HDR (PQ o HLG, como graba el móvil) a color normal: sin esto se ve lavado."""
    if trc == 16:
        m1, m2, c1, c2, c3 = .1593017578125, 78.84375, .8359375, 18.8515625, 18.6875
        p = c ** (1 / m2)
        lin = (np.maximum(p - c1, 0) / (c2 - c3 * p)) ** (1 / m1) * 10000 / 203
    else:
        a, b, k = .17883277, .28466892, .55991073
        lin = np.where(c <= .5, c * c / 3, (np.exp((c - k) / a) + b) / 12)
        lin = lin * np.maximum(1e-4, lin @ np.array([.2627, .678, .0593]))[..., None] ** .2 * 1000 / 203
    pico = lin.max(axis=-1, keepdims=True)
    alto = 1000 / 203
    lin = lin * ((1 + pico / alto ** 2) / (1 + pico)) * 1.35
    lin = lin @ np.array([[1.6605, -.1246, -.0182], [-.5876, 1.1329, -.1006], [-.0728, -.0083, 1.1187]])
    lin = np.clip(lin, 0, 1)
    return np.where(lin < .018, 4.5 * lin, 1.099 * lin ** .45 - .099)


def spec(clip, trc: int = 0) -> tuple | None:
    """Lo que define la tabla de un clip, o None si no hay nada que cambiar."""
    v = [getattr(clip, k) for k in _KEYS]
    trc = trc if trc in (16, 18) else 0
    if not trc and not (v[0] and v[1]) and not any(v[2:]):
        return None
    return (trc, *(round(x, 3) if isinstance(x, float) else x for x in v))


def table(s: tuple) -> np.ndarray:
    trc, name, amount, bri, con, sat, temp, tint, sh, hi = s
    e = np.linspace(0, 1, N, dtype="float32")
    b, g, r = np.meshgrid(e, e, e, indexing="ij")       # .cube: el rojo cambia más rápido
    c = np.stack([r, g, b], -1).reshape(-1, 3)
    if trc:
        c = _hdr(c, trc).astype("float32")
    if temp or tint:
        c = c * np.array([1 + .22 * temp, 1 - .12 * tint, 1 - .28 * temp], "float32")
    if bri:
        c = np.clip(c, 0, 1) ** (2 ** (-bri * 1.1))
    if sh or hi:
        y = np.clip(_luma(c), 0, 1)
        c = c + sh * .45 * y * (1 - y) ** 3 * 2.4 + hi * .45 * (1 - y) * y ** 3 * 2.4
    if con:
        c = _curve(c, con) if con > 0 else c + (.5 - c) * -con * .7
    if sat:
        c = _sat(c, 1 + sat if sat < 0 else 1 + sat * 1.2)
    if name and amount:
        c = c + (_filter(np.clip(c, 0, 1), name) - c) * amount
    return np.clip(c, 0, 1)


@lru_cache(maxsize=256)
def cube_file(s: tuple) -> str:
    """Escribe la tabla como archivo .cube temporal (lo lee el filtro `lut3d`)."""
    fd, path = tempfile.mkstemp(suffix=".cube", dir=session_tmp())
    with os.fdopen(fd, "w") as f:
        f.write(f"LUT_3D_SIZE {N}\n")
        f.write("\n".join("%.4f %.4f %.4f" % tuple(x) for x in table(s).tolist()))
        f.write("\n")
    return path


def swatch(name: str, img: np.ndarray) -> np.ndarray:
    """Aplica un filtro a una imagen RGB pequeña (las miniaturas del catálogo)."""
    c = img.astype("float32") / 255
    return (np.clip(_filter(c, name), 0, 1) * 255).astype("uint8") if name else img


# efectos que no son de color: nombre → etiqueta
EFFECTS = {
    "": "Sin efecto", "rgb": "Colores separados", "glitch": "Interferencia", "vhs": "Cinta vieja",
    "pixel": "Pixelado", "sueno": "Sueño", "bordes": "Dibujo de líneas", "espejo": "Espejo",
    "caleido": "Cuatro espejos", "temblor": "Cámara en mano", "flash": "Destellos", "zoom_ritmo": "Zoom a golpes",
    "barras": "Barras de cine", "poster": "Póster",
}
