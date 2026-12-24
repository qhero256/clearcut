"""Subtítulos automáticos con Whisper (faster-whisper): el sonido no sale del equipo."""

import codecs
import html
import re

import numpy as np

from modules import power

SR = 16000
# Los que Whisper entiende mejor; "" = que lo adivine.
LANGS = {"": "Detectar solo", "es": "Español", "en": "Inglés", "pt": "Portugués", "fr": "Francés", "it": "Italiano",
         "de": "Alemán", "ca": "Catalán", "ru": "Ruso", "ja": "Japonés", "ko": "Coreano", "zh": "Chino",
         "ar": "Árabe", "hi": "Hindi", "id": "Indonesio", "tl": "Filipino", "tr": "Turco", "el": "Griego", "fa": "Persa"}


def lines(words, max_chars: int = 32, max_sec: float = 4.0, pause: float = .6) -> list:
    """
    Agrupa palabras [ini, fin, texto] en líneas cortas: corta en las pausas, al
    acabar la frase y cuando ya no cabe. → [(ini, fin, texto, palabras)]
    """
    out, cur = [], []

    def cierra():
        if cur:
            out.append([cur[0][0], cur[-1][1], "".join(w[2] for w in cur).strip(), [[a, b, w.strip()] for a, b, w in cur]])
            cur.clear()

    for w in words:
        if cur:
            largo = len("".join(x[2] for x in cur).strip()) + len(w[2].rstrip())
            fin = cur[-1][2].rstrip()
            if (w[0] - cur[-1][1] > pause or largo > max_chars or w[1] - cur[0][0] > max_sec
                    or fin.endswith((".", "?", "!", "…", "。", "？", "！", "؟", "।")) or fin.endswith((",", ";", ":", "、", "，", "،", "؛")) and largo > max_chars * .6):
                cierra()
        cur.append(list(w))
    cierra()
    for i, x in enumerate(out):         # un poco más en pantalla, sin pisar la siguiente
        tope = out[i + 1][0] if i + 1 < len(out) else x[1] + .5
        x[1] = max(x[1], min(x[1] + .35, tope))
    return out


def transcribe(audio: np.ndarray, quality: str, lang: str | None = "", progress=None, max_chars: int = 32) -> dict:
    """`audio`: mono a 16 kHz. → {"lang": idioma, "lines": [...]} con los tiempos en segundos."""
    carpeta, progress = power.ensure("subtitulos", quality, progress)
    progress("Cargando el modelo...", 0)
    import onnxruntime
    if "CUDAExecutionProvider" in onnxruntime.get_available_providers():
        onnxruntime.preload_dlls()          # las mismas bibliotecas que usa Whisper en la tarjeta
    import ctranslate2
    from faster_whisper import WhisperModel
    modelo = None
    if ctranslate2.get_cuda_device_count():
        try:
            modelo = WhisperModel(str(carpeta), device="cuda", compute_type="auto", local_files_only=True)
            modelo.detect_language(np.zeros(SR, "f4"))
        except Exception:
            modelo = None       # sin memoria o controlador viejo: procesador
    if modelo is None:
        modelo = WhisperModel(str(carpeta), device="cpu", compute_type="int8", local_files_only=True)
    total = max(.1, len(audio) / SR)
    segs, info = modelo.transcribe(audio.astype("f4"), language=lang or None, word_timestamps=True, vad_filter=True,
                                   condition_on_previous_text=False, beam_size=5 if quality != "rapida" else 1)
    palabras = []
    for s in segs:
        palabras += [[float(w.start), float(w.end), w.word] for w in s.words or ()]
        progress("Escribiendo los subtítulos...", min(.99, s.end / total))
    # En los idiomas sin espacios cada letra ocupa el doble.
    return {"lang": info.language, "lines": lines(palabras, max_chars // 2 if info.language in ("zh", "ja") else max_chars)}


def srt(lineas) -> str:
    """Formato SubRip, el que entiende YouTube."""
    def h(s):
        ms = max(0, round(s * 1000))
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"
    return "\n".join(f"{i}\n{h(x[0])} --> {h(x[1])}\n{x[2]}\n" for i, x in enumerate(lineas, 1))


_TIME = re.compile(r"(?:(\d{1,3}):)?(\d{1,2}):(\d{1,2})[,.](\d{1,3})\s*-->\s*(?:(\d{1,3}):)?(\d{1,2}):(\d{1,2})[,.](\d{1,3})")
_BIG = 5_000_000


def read(path: str) -> list:
    """Lee un .srt o un .vtt → [(ini, fin, texto, [])]. Sin líneas si no lo es."""
    with open(path, "rb") as f:
        crudo = f.read(_BIG)
    for cod in ("utf-16" if crudo[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig", "cp1252", "latin-1"):
        try:
            # Si es enorme se lee el principio, y la letra que quedó a medias no cuenta.
            texto = codecs.getincrementaldecoder(cod)().decode(crudo, len(crudo) < _BIG)
            break
        except UnicodeDecodeError:
            continue
    texto = texto.replace("\r\n", "\n").replace("\r", "\n")
    out, tiempos = [], list(_TIME.finditer(texto))
    for m, sig in zip(tiempos, [*tiempos[1:], None]):
        filas = texto[m.end():sig.start() if sig else None].split("\n")[1:]
        if sig:
            filas = filas[:-1]
        vacia = next((i for i, x in enumerate(filas) if not x.strip()), None)
        if vacia is not None:
            filas = filas[:vacia]
        elif sig and filas and filas[-1].strip().isdigit():     # sin línea en blanco: ese número es el del siguiente
            filas = filas[:-1]
        a, b = (int(h or 0) * 3600 + int(n) * 60 + int(s) + int(ms.ljust(3, "0")) / 1000 for h, n, s, ms in (m.groups()[:4], m.groups()[4:]))
        dicho = html.unescape(re.sub(r"<[^<>\n]*>|\{\\[^{}\n]*\}", "", "\n".join(filas))).strip()
        if b > a and dicho:
            out.append((a, b, dicho, []))
    return sorted(out, key=lambda x: x[0])
