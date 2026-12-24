"""
Lo que viene hecho: plantillas de texto y efectos de sonido.

Los sonidos se fabrican aquí con numpy (son obra propia, libres para usar en
cualquier video) y se guardan la primera vez en la carpeta de datos.
"""

import os
import tempfile

import numpy as np

from core import paths

# clave: (etiqueta, texto de ejemplo, propiedades del clip)
TEXTS = {
    "titulo": ("Título", "Tu título", {"size": .13, "anim_in": "subir", "anim_out": "aparecer"}),
    "subtitulo": ("Texto pequeño", "Texto más pequeño", {"size": .065, "bold": False, "font": "Poppins", "y": .15}),
    "sub": ("Subtítulo", "Lo que se dice", {"font": "Poppins", "size": .055, "stroke": .05, "y": .38, "subtitle": True}),
    "impacto": ("Impacto", "¡INCREÍBLE!", {"font": "Anton", "bold": False, "size": .19, "color": "#ffe14d",
                "color2": "#ff9d1f", "stroke": .07, "anim_in": "rebote"}),
    "borde": ("Borde grueso", "MIRA ESTO", {"font": "Bangers", "bold": False, "size": .17, "stroke": .09,
              "letter_gap": .03, "rotation": -4, "anim_in": "alejar"}),
    "etiqueta": ("Etiqueta", "Nuevo", {"size": .06, "color": "#0b1016", "box_color": "#2bd4d9", "box_pad": .4,
                 "box_radius": .35, "shadow": False, "anim_in": "pop"}),
    "rotulo": ("Rótulo de nombre", "Tu nombre\nA qué te dedicas", {"size": .055, "align": "left", "x": -.29, "y": .33,
               "box_color": "#cc121a24", "box_pad": .5, "box_radius": .15, "shadow": False, "anim_in": "izquierda",
               "anim_out": "aparecer"}),
    "pregunta": ("Pregunta", "¿Lo sabías?", {"font": "Poppins", "size": .11, "color": "#ffffff", "box_color": "#7c5cff",
                 "box_pad": .45, "box_radius": .6, "anim_in": "pop"}),
    "cine": ("Cine", "UNA HISTORIA REAL", {"font": "Oswald", "bold": False, "size": .075, "letter_gap": .28,
             "anim_in": "aparecer", "anim_in_dur": 1.4, "anim_out": "aparecer", "anim_out_dur": 1.2}),
    "elegante": ("Elegante", "Con cariño", {"font": "Playfair Display", "italic": True, "bold": False, "size": .13,
                 "color": "#fff3dc", "anim_in": "aparecer", "anim_in_dur": 1.0}),
    "mano": ("A mano", "Escrito a mano", {"font": "Caveat", "size": .15, "color": "#fff7a8", "anim_in": "escribir",
             "anim_in_dur": 1.4}),
    "marcador": ("Marcador", "importante", {"font": "Archivo Black", "bold": False, "size": .12, "color": "#111111",
                 "box_color": "#ffe14d", "box_pad": .25, "box_radius": 0, "shadow": False, "rotation": -2,
                 "anim_in": "izquierda"}),
    "juego": ("Videojuego", "NIVEL 1", {"font": "Press Start 2P", "size": .08, "color": "#7dff9a", "bold": False,
                "anim_in": "escribir", "anim_in_dur": 1.6}),
    "neon": ("Neón", "EN VIVO", {"font": "Bebas Neue", "bold": False, "size": .17, "color": "#eafffe", "stroke": .035,
             "stroke_color": "#12c9cf", "letter_gap": .06, "anim_loop": "parpadeo"}),
    "retro": ("Retro", "AÑOS 80", {"font": "Righteous", "bold": False, "size": .16, "color": "#ff6ad5",
              "color2": "#6a5cff", "stroke": .03, "stroke_color": "#ffffff", "anim_in": "acercar"}),
    "contador": ("Número grande", "1", {"font": "Anton", "bold": False, "size": .42, "color": "#ffffff",
                 "color2": "#9fb0c3", "anim_in": "alejar"}),
    "lista": ("Lista", "• Primero\n• Segundo\n• Tercero", {"font": "Poppins", "size": .065, "align": "left",
              "line_gap": 1.25, "anim_in": "palabras", "anim_in_dur": 2.0}),
    "suscribete": ("Suscríbete", "SUSCRÍBETE", {"font": "Poppins", "size": .06, "box_color": "#e62117", "box_pad": .6,
                   "box_radius": .3, "shadow": False, "y": .36, "anim_in": "rebote", "anim_loop": "latido",
                   "anim_out": "aparecer"}),
    "creditos": ("Créditos", "Dirección\nTu nombre\n\nMúsica\nAutor de la canción", {"size": .05, "bold": False,
                 "font": "Poppins", "line_gap": 1.3, "keys": {"y": [[0.0, .7, "lineal"], [6.0, -.7, "lineal"]]},
                 "dur": 6.0}),
}

SUBS = {        # estilos para los subtítulos automáticos
    "claro": ("Claro", {"font": "Poppins", "size": .055, "stroke": .05, "y": .38}),
    "caja": ("Con fondo", {"font": "Poppins", "size": .05, "box_color": "#b3000000", "box_pad": .35,
                           "box_radius": .3, "shadow": False, "y": .38}),
    "viral": ("Palabra resaltada", {"font": "Montserrat", "size": .075, "stroke": .07, "word_color": "#ffe14d",
                                    "y": .25}),
    "impacto": ("Grande", {"font": "Anton", "bold": False, "size": .1, "stroke": .06, "word_color": "#2bd4d9",
                           "y": .22}),
}


def home(c) -> float:
    """A qué altura nace un texto: los subtítulos, abajo según su estilo; lo demás, en el centro."""
    if not c.subtitle:
        return 0.0
    return next((s["y"] for _, s in SUBS.values() if s["font"] == c.font and s.get("box_color", "") == c.box_color), .38)


SR = 48000


def _t(s):
    return np.arange(int(s * SR)) / SR


def _env(x, a=.005, b=.05):
    """Entrada y salida suaves, para que no chasquee."""
    n, m = max(1, int(a * SR)), max(1, int(b * SR))
    x[:n] *= np.linspace(0, 1, n)
    x[-m:] *= np.linspace(1, 0, m)
    return x


def _noise(s, lo, hi, seed=1):
    """Ruido entre dos frecuencias; `lo` y `hi` pueden ser curvas (barridos)."""
    n = int(s * SR)
    r, out, w, v = np.random.default_rng(seed), np.zeros(n + 2048), 2048, np.hanning(2048)
    f = np.fft.rfftfreq(w, 1 / SR)
    lo, hi = np.broadcast_to(lo, n), np.broadcast_to(hi, n)
    for i in range(0, n, w // 2):
        k = min(i, n - 1)
        e = np.exp(-np.clip((lo[k] - f) / (lo[k] * .3 + 1), 0, 9) - np.clip((f - hi[k]) / (hi[k] * .3 + 1), 0, 9))
        out[i:i + w] += (np.fft.irfft(np.fft.rfft(r.standard_normal(w)) * e) * v)[:len(out) - i]
    return out[:n]


def _sweep(s, a, b):
    t = _t(s)
    return np.sin(2 * np.pi * np.cumsum(a * (b / a) ** (t / s)) / SR)


def _whoosh(s=.6, up=True):
    u = _t(s) / s
    c = 300 + 5000 * np.sin(np.pi * u) ** 2 * (1 if up else .5)
    return _noise(s, c * .4, c * 1.4) * np.sin(np.pi * u) ** 2


def _tap(f, d, s=.12):
    t = _t(s)
    return np.sin(2 * np.pi * f * t) * np.exp(-t / d)


def _pad(x, s):
    return np.concatenate([x, np.zeros(max(0, int(s * SR) - len(x)))])


def _keys():
    out = np.zeros(int(1.5 * SR))
    for i, a in enumerate((0, .13, .22, .37, .49, .58, .74, .85, .99, 1.1, 1.24)):
        k = _noise(.05, 1500, 5000, i + 3) * np.exp(-_t(.05) / .008) + .4 * _tap(180 + 20 * (i % 3), .01, .05)
        out[int(a * SR):int(a * SR) + len(k)] += k
    return out


SOUNDS = {
    "whoosh": ("Pasada rápida", lambda: _whoosh()),
    "whoosh2": ("Pasada larga", lambda: _whoosh(1.1, False)),
    "pop": ("Pop", lambda: _sweep(.11, 320, 1150) * np.exp(-_t(.11) / .035)),
    "clic": ("Clic", lambda: _noise(.04, 2000, 7000) * np.exp(-_t(.04) / .004) + .5 * _tap(1400, .004, .04)),
    "campana": ("Campanita", lambda: sum(a * _tap(f, d, 1.6) for f, a, d in (
        (1568, 1, .5), (3136, .5, .3), (4704, .25, .18), (2349, .3, .4)))),
    "acierto": ("Acierto", lambda: _pad(_tap(784, .12, .14), 1.0) + np.concatenate(
        [np.zeros(int(.14 * SR)), _tap(1175, .28, .86)])[:SR]),
    "error": ("Error", lambda: np.tanh(4 * np.sin(2 * np.pi * 140 * _t(.5))) * (np.sin(2 * np.pi * 4 * _t(.5)) > -.3)),
    "golpe": ("Golpe grave", lambda: np.tanh(3 * _sweep(1.2, 130, 34) * np.exp(-_t(1.2) / .3))
              + .3 * _noise(1.2, 60, 900) * np.exp(-_t(1.2) / .05)),
    "subida": ("Subida de tensión", lambda: (_noise(2.5, 200 * 20 ** (_t(2.5) / 2.5), 900 * 12 ** (_t(2.5) / 2.5))
               + .5 * _sweep(2.5, 110, 880)) * (_t(2.5) / 2.5) ** 2),
    "teclas": ("Teclado", _keys),
    "foto": ("Cámara de fotos", lambda: _pad(_noise(.05, 1200, 6000, 5) * np.exp(-_t(.05) / .012), .3) + np.concatenate(
        [np.zeros(int(.11 * SR)), _noise(.19, 800, 4500, 6) * np.exp(-_t(.19) / .02)])),
    "latido": ("Latido", lambda: _pad(_sweep(.18, 90, 45) * np.exp(-_t(.18) / .07), .9) + .8 * np.concatenate(
        [np.zeros(int(.28 * SR)), _sweep(.62, 80, 40) * np.exp(-_t(.62) / .07)])),
}


def sound(key: str, name: str) -> str:
    """Ruta del efecto de sonido; lo fabrica si aún no existe."""
    import soundfile as sf
    dst = paths.sub("sonidos") / f"{name}.wav"
    if not dst.exists():
        x = _env(np.asarray(SOUNDS[key][1](), "float64"))
        fd, tmp = tempfile.mkstemp(suffix=".wav", dir=dst.parent)
        os.close(fd)
        sf.write(tmp, (x / max(1e-9, np.abs(x).max()) * .7).astype("float32"), SR, subtype="PCM_16")
        os.replace(tmp, dst)
    return str(dst)
