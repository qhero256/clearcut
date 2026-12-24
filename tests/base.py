"""Lo común de las pruebas: ajustes y datos en una carpeta temporal, sin ventanas en pantalla, y medios de muestra.

Se importa lo primero, antes que nada de la app. Todas juntas:  scripts/probar.sh
"""
import atexit
import os
import shutil
import sys
import tempfile
import wave

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "AutoSuite"))
sys.dont_write_bytecode = True
TMP = tempfile.mkdtemp(prefix="cc-prueba-", dir="/dev/shm" if os.path.isdir("/dev/shm") and "TMPDIR" not in os.environ else None)
atexit.register(shutil.rmtree, TMP, ignore_errors=True)
os.environ.update(XDG_CONFIG_HOME=os.path.join(TMP, "cfg"), APPDATA=os.path.join(TMP, "cfg"),
                  CLEARCUT_DATA=os.path.join(TMP, "datos"),
                  PYTHON_KEYRING_BACKEND="keyring.backends.fail.Keyring")      # el llavero del equipo no se toca
if sys.platform == "darwin":        # en Mac los ajustes salen de la carpeta personal
    os.environ["HOME"] = TMP
for d in ("cfg", "datos"):
    os.makedirs(os.path.join(TMP, d))

if os.environ.get("CC_PANTALLA"):        # con la ventana de verdad de cada sistema: así se sacan las capturas en GitHub
    from core import screen
    screen.missing()
elif sys.platform == "win32" and "render" in sys.argv[0]:
    os.environ.pop("QT_QPA_PLATFORM", None)     # sin las letras de verdad de Windows esta prueba no probaría nada
else:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"

from core import i18n, settings  # noqa: E402
settings.set("lang", "es")      # las pruebas buscan los textos en español, esté como esté el equipo (test_languages pone el suyo)
i18n.load_lang()

import numpy as np  # noqa: E402
from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])


def wait(ms: int = 50):
    b = QEventLoop()
    QTimer.singleShot(ms, b.quit)
    b.exec()


def until(cond, ms: int = 20000) -> bool:
    for _ in range(ms // 50):
        if cond():
            return True
        wait(50)
    return bool(cond())


def look(theme: str = "oscuro"):
    from studio import style
    from studio.fonts import load_fonts
    load_fonts()
    style.apply(app, theme)


def sound(name: str = "voz.wav", seconds: float = 6, sr: int = 48000, gaps: bool = True) -> str:
    """Una «voz» de mentira: sílabas de tono con armónicos y, si se pide, pausas de 1 s cada 2 s."""
    f = os.path.join(TMP, name)
    x = np.arange(int(seconds * sr)) / sr
    y = sum(np.sin(2 * np.pi * 140 * k * x) / k for k in range(1, 9)) * (.55 + .45 * np.sin(2 * np.pi * 4 * x)) * .18
    if gaps:
        y = y * (x % 3 < 2)
    y = y + np.random.default_rng(1).normal(0, .0006, len(x))
    with wave.open(f, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.clip(y, -1, 1) * 32767).astype("<i2").tobytes())
    return f


def video(name: str = "video.mp4", seconds: float = 3, w: int = 640, h: int = 360, fps: int = 30, audio: bool = True, paint=None) -> str:
    """Video de colores lisos (o lo que pinte `paint(i, t) -> matriz RGB`), con un pitido si `audio`."""
    from fractions import Fraction

    import av
    f = os.path.join(TMP, name)
    with av.open(f, "w") as c:
        v = c.add_stream("libx264", rate=fps, options={"crf": "12", "preset": "ultrafast"})
        v.width, v.height, v.pix_fmt = w, h, "yuv420p"
        v.codec_context.color_range = 1
        v.codec_context.colorspace = v.codec_context.color_primaries = v.codec_context.color_trc = 1
        a = c.add_stream("aac", rate=48000, layout="mono") if audio else None
        for i in range(int(seconds * fps)):
            t = i / fps
            m = paint(i, t) if paint else np.full((h, w, 3), (int(60 + 120 * t / seconds), 90, 160), np.uint8)
            q = av.VideoFrame.from_ndarray(m, "rgb24").reformat(format="yuv420p", dst_colorspace=1)
            q.pts, q.time_base = i, Fraction(1, fps)
            c.mux(v.encode(q))
        c.mux(v.encode())
        if a:
            x = np.arange(int(seconds * 48000)) / 48000
            y = (np.sin(2 * np.pi * 440 * x) * .2).astype(np.float32)
            for i in range(0, len(y), 1024):
                q = av.AudioFrame.from_ndarray(y[None, i:i + 1024], "fltp", "mono")
                q.sample_rate, q.pts, q.time_base = 48000, i, Fraction(1, 48000)
                c.mux(a.encode(q))
            c.mux(a.encode())
    return f


def photo(name: str = "foto.png", w: int = 400, h: int = 300, color: str = "#d06030") -> str:
    from PIL import Image
    f = os.path.join(TMP, name)
    Image.new("RGB", (w, h), color).save(f)
    return f


def stamped(name: str, times: list, seconds: float, late: float = 0, codec: str = "libx264") -> str:
    """Cada imagen lleva pintado su instante (en ms, 16 barras) y el sonido VALE su instante: así se mide el desfase real.

    `late`: segundos que tarda en empezar el sonido."""
    from fractions import Fraction

    import av
    f, sr = os.path.join(TMP, name), 48000
    with av.open(f, "w") as c:
        v = c.add_stream(codec, rate=max(1, round((len(times) - 1) / times[-1])), options={"crf": "12"})
        v.width, v.height, v.pix_fmt = 256, 64, "yuv420p"
        v.codec_context.time_base = Fraction(1, 90000)
        a = c.add_stream("pcm_s16le", rate=sr, layout="mono")
        for t in times:
            barras = np.array([[235 if round(t * 1000) >> i & 1 else 16 for i in range(16)]], np.uint8).repeat(16, 1).repeat(64, 0)
            q = av.VideoFrame.from_ndarray(np.dstack([barras] * 3), "rgb24")
            q.pts, q.time_base = round(t * 90000), Fraction(1, 90000)
            c.mux(v.encode(q))
        c.mux(v.encode())
        x = (np.arange(round(late * sr), round(seconds * sr)) / sr / seconds * 60000 - 30000).astype("<i2")
        for i in range(0, len(x), 1024):
            q = av.AudioFrame.from_ndarray(x[None, i:i + 1024], "s16", "mono")
            q.sample_rate, q.pts, q.time_base = sr, i + round(late * sr), Fraction(1, sr)
            c.mux(a.encode(q))
        c.mux(a.encode())
    return f


def lag(path: str, seconds: float):
    """Desfase de cada imagen de un video hecho con `stamped`: instante que muestra menos instante que suena (s)."""
    import av
    v, a = [], []
    with av.open(path) as c:
        for f in c.decode(video=0):
            g = f.to_ndarray(format="gray")[32, 8::16][:16] > 128
            v.append((f.time, sum(1 << i for i, b in enumerate(g) if b) / 1000))
    with av.open(path) as c:
        for f in c.decode(audio=0):
            a.append(f.to_ndarray().reshape(-1).astype(float))
    a = (np.concatenate(a) + 30000) / 60000 * seconds
    return np.array([s - a[min(len(a) - 1, round(t * 48000))] for t, s in v]), len(a) / 48000, len(v)
