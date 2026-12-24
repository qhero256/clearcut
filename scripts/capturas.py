"""Rehace las capturas del README (docs/img/) con la app de verdad:  <python de ClearCut> scripts/capturas.py es|en

Los paisajes, la voz y la música los inventa este guion: en las imágenes no hay nada de nadie.
"""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
import base  # noqa: E402  (lo primero: aparta los ajustes y los proyectos de quien lo lanza)
import numpy as np  # noqa: E402
import soundfile as sf  # noqa: E402
from PIL import Image, ImageFilter  # noqa: E402
from PySide6.QtGui import QFontInfo  # noqa: E402
from PySide6.QtWidgets import QToolButton, QWidget  # noqa: E402

LANG = sys.argv[1] if len(sys.argv) > 1 else "es"
FOTOS, VOZ, MUSICA, TITULO, PIDE, DICE, FINAL = {
    "es": (("Amanecer", "Valle", "Noche", "Desierto"), "Narración", "Música tranquila", "Mi viaje a la montaña",
           "Quita el valle, acerca la imagen en la noche y despídete al final",
           "Quito el valle, acerco poco a poco la imagen en la noche y añado una despedida. La música baja un poco para que se oiga la voz.",
           "¡Hasta la próxima!"),
    "en": (("Sunrise", "Valley", "Night", "Desert"), "Voice-over", "Calm music", "My mountain trip",
           "Remove the valley, zoom in on the night shot and say goodbye at the end",
           "I remove the valley, slowly zoom in on the night shot and add a goodbye. The music goes down a little so the voice is clear.",
           "See you next time!")}[LANG]


def paisaje(name, cielo, tono, sol, seed, n=6, w=1920, h=1080):
    r, y, x = np.random.default_rng(seed), np.linspace(0, 1, h)[:, None, None], np.linspace(0, 1, w)
    a, b, c = (np.array(k, float) for k in cielo)
    im = np.where(y < .55, a + (b - a) * y / .55, b + (c - b) * (y - .55) / .45) * np.ones((1, w, 1))
    yy, xx = np.mgrid[0:h, 0:w]
    d = np.hypot(xx - sol[0] * w, yy - sol[1] * h)
    im += (np.array([255, 240, 205]) - im) * np.exp(-(d / 260) ** 1.2)[..., None] * .75
    im = np.where((d < 62)[..., None], [255, 246, 222], im)
    for i in range(n):
        p = i / (n - 1)
        s = sum(r.normal(0, 1) * np.sin(2 * np.pi * (f * x + r.random())) / f ** 1.05 for f in (1, 2, 3, 5, 8, 13, 21, 34, 55))
        borde = (.5 + .42 * p - .055 * s / np.abs(s).max() * (1.7 - p)) * h
        m, niebla = np.clip(yy - borde, 0, 1)[..., None], np.clip((yy - borde) / 230, 0, 1)[..., None]
        color = b * (1 - p) * .72 + np.array(tono, float) * (p + .18)
        im = im * (1 - m) + m * (color * (1 - .22 * niebla) + b * .12 * niebla * (1 - p))
    im += r.normal(0, 1.2, im.shape)
    f = os.path.join(base.TMP, name + ".jpg")
    Image.fromarray(np.clip(im, 0, 255).astype("uint8")).filter(ImageFilter.GaussianBlur(.6)).save(f, quality=93)
    return f


def sonidos(sr=48000):
    t, r, env, p = np.arange(16 * sr) / sr, np.random.default_rng(3), np.zeros(16 * sr), .4
    while p < 15:
        for _ in range(r.integers(3, 8)):
            d = r.uniform(.1, .26)
            env += r.uniform(.3, 1) * np.exp(-((t - p) / (d / 2)) ** 2)
            p += d * 1.05
        p += r.uniform(.25, .8)
    voz = .3 * env * (np.sin(2 * np.pi * 150 * t) + .5 * r.normal(0, 1, len(t)))
    acorde = sum(np.sin(2 * np.pi * f * t) for f in (220, 277, 330)) * (.3 + .2 * np.sin(2 * np.pi * t / 4))
    for name, y in ((VOZ, voz), (MUSICA, .3 * np.exp(-6 * (t % .5)) * np.sin(2 * np.pi * 60 * t) + .12 * acorde)):
        f = os.path.join(base.TMP, name + ".wav")
        sf.write(f, np.clip(y, -.9, .9), sr)
        yield f


def misma_letra(w):
    """macOS pone su letra, más pequeña, a algunos controles; las pruebas no lo ven: no usan la ventana de verdad."""
    otras = set()
    for x in w.findChildren(QWidget):
        x.ensurePolished()
        i = QFontInfo(x.font())
        if i.family() != "Inter" or isinstance(x, QToolButton) and x.property("kind") != "side" and i.pixelSize() != 13:
            otras.add((type(x).__name__, i.family(), i.pixelSize()))
    if otras:
        sys.exit(f"Controles con otra letra: {otras}")


def guarda(w, name):
    f = os.path.join(base.TMP, "c.png")
    w.grab().save(f)
    Image.open(f).convert("RGB").save(ROOT / f"docs/img/{name}-{LANG}.jpg", quality=88, optimize=True, progressive=True)


from core import i18n, settings  # noqa: E402
settings.set("lang", LANG)
i18n.load_lang()
base.look()
from studio import app as A, assistant  # noqa: E402
from studio.fx import TRANSITIONS  # noqa: E402
from studio.presets import TEXTS  # noqa: E402

w = A.Window()
w._nag = lambda: None
w.player.volume = 0
w.resize(1440, 860)
w.show()
w.receive([paisaje(FOTOS[0], ((38, 50, 104), (246, 150, 110), (255, 208, 150)), (26, 20, 52), (.62, .42), 4),
           paisaje(FOTOS[1], ((70, 140, 190), (190, 226, 226), (230, 240, 220)), (10, 52, 58), (.3, .25), 11),
           paisaje(FOTOS[2], ((8, 10, 34), (60, 58, 130), (150, 110, 170)), (6, 6, 22), (.74, .2), 23),
           paisaje(FOTOS[3], ((70, 60, 120), (240, 120, 90), (250, 180, 110)), (74, 22, 30), (.4, .47), 31, 4)])
d = w.doc
base.until(lambda: len(d.project.main.clips) == 4)
base.wait(400)
for i, c in enumerate(d.project.main.clips[1:]):
    d.select([c.id])
    d.transition(list(TRANSITIONS)[i * 5 + 1], c)
for f in sonidos():
    d.add_media([f], 0.0, main=False)
    base.wait(300)
w.library.add_text(list(TEXTS)[0], 1.0)
d.set({"text": TITULO})
d.move(2.6)
w.timeline.fit()
w.library.show_page("texto")
base.wait(3000)
guarda(w, "editor")
w.go("herramientas")
base.wait(1500)
guarda(w, "herramientas")
misma_letra(w)
w.go("editor")
settings.set("ai", {"service": "gemini", "models": {}})
a, (uno, valle, noche, _) = assistant.Assistant(w, d, []), d.project.main.clips
musica = next(c for t in d.project.tracks for c in t.clips if c.name.startswith(MUSICA))
a.show()
a.resize(640, 600)
a.wish.setPlainText(PIDE)
a.seen, a.opened, a.until = d.history.past[-1], d.opened, None
a.answer(json.dumps({"mensaje": DICE, "cambios": [
    {"tipo": "quitar", "clips": [valle.id]},
    {"tipo": "zoom", "desde": noche.start + .5, "hasta": noche.end - .5, "escala": 1.2, "hacia": [.74, .2]},
    {"tipo": "texto", "texto": FINAL, "desde": d.project.main.clips[-1].end - 3, "dur": 3},
    {"tipo": "ajuste", "clips": [musica.id], "props": {"volume": .4}}]}))
base.wait(400)
guarda(a, "ia")
a.close()
w.leaving = True
w.close()
