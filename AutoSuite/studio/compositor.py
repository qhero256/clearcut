"""
Une las pistas en una imagen. La MISMA función pinta la vista previa y el video
exportado: lo que se ve es lo que sale.
"""

import collections
import functools
import math
import re
import threading
import unicodedata

import numpy as np
from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import (QBrush, QColor, QFont, QFontDatabase, QFontMetricsF, QImage, QLinearGradient, QPainter, QPainterPath,
                           QPen, QRadialGradient, QRawFont, QTransform)

from core.i18n import get_lang
from studio import fx
from studio.fonts import BREAK, VARIABLE
from studio.fx import ARGB

_M = QPainter.CompositionMode
BLENDS = {
    "normal": ("Normal", _M.CompositionMode_SourceOver), "trama": ("Trama (quita el negro)", _M.CompositionMode_Screen),
    "multiplicar": ("Multiplicar (quita el blanco)", _M.CompositionMode_Multiply),
    "superponer": ("Superponer", _M.CompositionMode_Overlay), "aclarar": ("Aclarar", _M.CompositionMode_Lighten),
    "oscurecer": ("Oscurecer", _M.CompositionMode_Darken), "sumar": ("Sumar luz", _M.CompositionMode_Plus),
    "luz_suave": ("Luz suave", _M.CompositionMode_SoftLight), "luz_fuerte": ("Luz fuerte", _M.CompositionMode_HardLight),
    "diferencia": ("Diferencia", _M.CompositionMode_Difference),
}
SHAPES = {
    "rect": "Rectángulo", "ellipse": "Círculo", "line": "Línea", "arrow": "Flecha", "triangle": "Triángulo",
    "star": "Estrella", "heart": "Corazón", "bubble": "Globo de texto", "frame": "Marco", "progress": "Barra de progreso",
    "pixel": "Pixelar zona", "blur": "Difuminar zona", "spot": "Foco", "lens": "Lupa",
}
AREA = ("pixel", "blur", "spot", "lens")        # actúan sobre lo que tienen debajo


class Compositor:
    wide = 16 / 9           # ancho del lienzo entre su lado corto: el del proyecto, no el de la imagen ya redondeada

    def __init__(self, pool, final: bool = False):
        self.pool, self.final = pool, final
        self.failed = set()

    # ── entrada ──────────────────────────────────────────────────────────
    def render(self, project, t: float, size: tuple[int, int], quick: bool = False) -> QImage:
        W, H = size
        self.W, self.H, self.quick, self.dt, self.wide = W, H, quick, 1 / project.fps, wide(project)
        self.pool.begin()
        out = QImage(W, H, QImage.Format.Format_RGB32)
        out.fill(QColor(project.background))
        with self._painter(out) as p:      # se cierra también si algo falla: abierto, Qt tumba el programa
            for tr in reversed(project.tracks):
                if tr.kind != "video" or tr.hidden:
                    continue
                c, otro, u = self.active(tr, t)
                if otro is not None:
                    a, b = self._layer(c, t), self._layer(otro, t)
                    p.save()
                    f = fx.TRANSITIONS[otro.trans][1]
                    f(p, a, b, u, W, H)
                    p.restore()
                elif c is not None:
                    self._clip(p, out, c, t)
        return out

    @staticmethod
    def active(tr, t: float):
        """(clip, None, 0) normal; (izquierdo, derecho, avance) en plena transición."""
        for i, c in enumerate(tr.clips):
            if c.start > t + 5:
                break
            d = tr.cross(i) if c.trans in fx.TRANSITIONS else 0
            if d and c.start - d / 2 - 1e-4 <= t < c.start + d / 2 - 1e-4:
                return tr.clips[i - 1], c, max(0.0, (t - c.start + d / 2) / d)
        return tr.at(t), None, 0.0

    def _painter(self, img) -> QPainter:
        p = QPainter(img)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        return p

    def _layer(self, c, t: float) -> QImage:
        m = QImage(self.W, self.H, ARGB)
        m.fill(0)
        with self._painter(m) as p:
            self._clip(p, m, c, t)
        return m

    # ── un clip ──────────────────────────────────────────────────────────
    def geometry(self, c, rel: float, W: float, H: float) -> tuple | None:
        """(ancho, alto, centro x, centro y, giro) en píxeles, sin animaciones."""
        s = c.value("scale", rel)
        if c.kind in ("video", "image"):
            w, h = self.pool.source_size(c)
            if not w or not h:
                return None
            chico, grande = sorted((W / w, H / h))
            # Casi la misma forma (854×480 no es 16:9 exacto): se llena, que si no queda una raya negra de un píxel.
            k = grande if c.fit == "cover" or grande < chico * 1.01 else chico
            w, h = w * k * s, h * k * s
        elif c.kind == "text":
            im = text_image(*text_key(c), round(min(W, H)), self.wide)
            w, h = im.width() / im.devicePixelRatio() * s, im.height() / im.devicePixelRatio() * s
        else:
            w, h = c.w * min(W, H) * s, c.h * min(W, H) * s
        return w, h, W / 2 + c.value("x", rel) * W, H / 2 + c.value("y", rel) * H, c.value("rotation", rel)

    def _clip(self, p, canvas, c, t: float):
        W, H = self.W, self.H
        rel = t - c.start
        g = self.geometry(c, min(max(0, rel), c.dur), W, H)
        if g is None:
            self.failed.add(c.path)
            return
        w, h, cx, cy, rot = g
        a = fx.pose(c, rel)
        op = c.value("opacity", rel) * a["op"]
        if op <= .002 or w < 1 or h < 1:
            return
        cx, cy, rot = cx + a["dx"] * W, cy + a["dy"] * H, rot + a["rot"]
        if c.kind == "shape":
            p.save()
            p.setOpacity(op)
            p.setCompositionMode(BLENDS.get(c.blend, BLENDS["normal"])[1])
            self._shape(p, canvas, c, rel, w * a["sx"], h * a["sy"], cx, cy, rot, a)
            p.restore()
            return
        if c.kind == "text":
            img = self._text(c, rel, a, h / H)
        else:
            img = self._media(c, rel, w, h)
        if img is None:
            return
        if a["soft"]:
            img = fx.soften(img, a["soft"])
        p.save()
        if c.fit == "blur" and c.kind != "text" and (w < W - 1 or h < H - 1):
            self._backdrop(p, img, op)
        p.setOpacity(op)
        p.setCompositionMode(BLENDS.get(c.blend, BLENDS["normal"])[1])
        if a["sx"] == a["sy"] == 1 and not rot and not c.flip_h and not c.flip_v and not c.radius \
                and not any(a["clip"]) and abs(img.width() - w) < 2 and abs(img.height() - h) < 2:
            p.drawImage(round(cx - w / 2), round(cy - h / 2), img)       # sin remuestrear: nítido y rápido
        else:
            p.translate(cx, cy)
            p.rotate(rot)
            p.scale(a["sx"] * (-1 if c.flip_h else 1), a["sy"] * (-1 if c.flip_v else 1))
            r = QRectF(-w / 2, -h / 2, w, h)
            l, tt, rr, bb = a["clip"]
            if any(a["clip"]):
                p.setClipRect(r.adjusted(l * w, tt * h, -rr * w, -bb * h))
            if c.radius:
                q = QPainterPath()
                k = c.radius * min(w, h)
                q.addRoundedRect(r, k, k)
                b = QBrush(img)
                b.setTransform(QTransform.fromTranslate(r.x(), r.y()).scale(w / img.width(), h / img.height()))
                p.fillPath(q, b)
            else:
                p.drawImage(r, img)
        p.restore()

    def _media(self, c, rel, w, h) -> QImage | None:
        """Fotograma del tamaño justo. No cambia de tamaño a mitad de clip: rehacer la cadena cuesta."""
        ks = c.keys.get("scale")
        k = max(v for _, v, _ in ks) / max(.01, c.value("scale", rel)) if ks else 1.0
        w, h = w * k, h * k
        sw, sh = self.pool.source_size(c)
        tope = max(sw, 8) if not self.final else max(sw, 2 * self.W)
        tope = min(tope, self.W * (1.5 if self.final else 1.0) * max(1.0, w / h / (self.W / self.H)))
        if w > tope:
            w, h = tope, h * tope / w
        im = self.pool.frame(c, c.source_time(rel, self.dt), (round(w), round(h)), self.quick)
        if im is None:
            self.failed.add(c.path)
            return None
        return self._effects(im, c, rel)

    def _effects(self, im: QImage, c, rel) -> QImage:
        e, k = c.effect, c.effect_amount
        if not c.vignette and e not in ("glitch", "sueno", "espejo", "caleido", "flash", "barras", "vhs"):
            return im
        im = im.copy()
        W, H = im.width(), im.height()
        with self._painter(im) as p:
            if e == "espejo":
                p.drawImage(QRect(W // 2, 0, W - W // 2, H), im.copy(0, 0, W // 2, H).flipped(Qt.Orientation.Horizontal))
            elif e == "caleido":
                q = im.scaled(W // 2 + 1, H // 2 + 1, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
                h, v = Qt.Orientation.Horizontal, Qt.Orientation.Vertical
                p.drawImage(0, 0, q)
                p.drawImage(W // 2, 0, q.flipped(h))
                p.drawImage(0, H // 2, q.flipped(v))
                p.drawImage(W // 2, H // 2, q.flipped(h | v))
            elif e == "sueno":
                p.setOpacity(.25 + .5 * k)
                p.setCompositionMode(_M.CompositionMode_Screen)
                p.drawImage(0, 0, fx.soften(im, .35))
            elif e == "glitch":
                if (rel * 1.7) % 1 < .25 + k * .4:
                    fx._glitch(p, im.copy(), im.copy(), .5 - .4 * (1 - k) + (int(rel * 12) % 7) / 200, W, H)
            elif e == "vhs":
                p.fillRect(0, int((rel * .31 % 1) * H), W, max(2, H // 60), QColor(255, 255, 255, int(40 + 60 * k)))
                p.setPen(QColor(0, 0, 0, int(18 + 40 * k)))
                for y in range(0, H, max(3, H // 180)):
                    p.drawLine(0, y, W, y)
            elif e == "flash":
                v = max(0.0, 1 - (rel * 2 % 1) * 4)
                p.fillRect(im.rect(), QColor(255, 255, 255, int(220 * k * v)))
            elif e == "barras":
                b = round(H * (.06 + .12 * k))
                p.fillRect(0, 0, W, b, QColor("#000"))
                p.fillRect(0, H - b, W, b, QColor("#000"))
            if c.vignette:
                p.setOpacity(1)
                p.setCompositionMode(_M.CompositionMode_SourceAtop)
                g = QRadialGradient(QPointF(.5, .5), .72)
                g.setCoordinateMode(QRadialGradient.CoordinateMode.ObjectBoundingMode)
                g.setColorAt(.4, QColor(0, 0, 0, 0))
                g.setColorAt(1, QColor(0, 0, 0, int(230 * c.vignette)))
                p.fillRect(im.rect(), QBrush(g))
        return im

    def _backdrop(self, p, img, op):
        """El mismo video, grande y difuminado, tapa las franjas negras (video vertical en 16:9 y al revés)."""
        W, H = self.W, self.H
        k = max(W / img.width(), H / img.height())
        w, h = max(1, int(W / k)), max(1, int(H / k))
        q = img.copy((img.width() - w) // 2, (img.height() - h) // 2, w, h)
        q = q.scaled(max(2, W // 6), max(2, H // 6), Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        p.setOpacity(op)
        p.drawImage(QRect(0, 0, W, H), fx.soften(q, .4))
        p.fillRect(QRect(0, 0, W, H), QColor(0, 0, 0, 90))

    # ── texto ────────────────────────────────────────────────────────────
    def _text(self, c, rel, a, k) -> QImage:
        activa = ()
        if c.words and c.word_color:
            activa = _spoken(c.text, [w[2] for w in c.words], next((i for i, (x, y, _) in enumerate(c.words) if x <= rel < y), -1))
        chars = -1
        if a["chars"] < 1:
            if a["by_word"]:
                ps = c.text.split(" ")
                chars = len(" ".join(ps[:math.ceil(a["chars"] * len(ps))]))
            else:
                chars = math.ceil(a["chars"] * len(c.text))
        # Se dibuja al tamaño final para que la letra salga nítida al ampliar.
        s = max(c.value("scale", rel), max((v for _, v, _ in c.keys.get("scale", [])), default=0))
        alto = min(4320, round(min(self.W, self.H) * max(.25, s)))
        return text_image(*text_key(c, activa, chars), alto, self.wide)

    # ── formas ───────────────────────────────────────────────────────────
    def _shape(self, p, canvas, c, rel, w, h, cx, cy, rot, a):
        k = min(self.W, self.H)
        grosor = c.stroke * k * .2
        if c.shape in AREA:
            return self._area(p, canvas, c, w, h, cx, cy)
        p.translate(cx, cy)
        p.rotate(rot)
        r = QRectF(-w / 2, -h / 2, w, h)
        l, t, rr, b = a["clip"]
        if any(a["clip"]):
            p.setClipRect(r.adjusted(l * w, t * h, -rr * w, -b * h).adjusted(-grosor, -grosor, grosor, grosor))
        q = QPainterPath()
        if c.shape == "ellipse":
            q.addEllipse(r)
        elif c.shape == "triangle":
            q.moveTo(0, -h / 2)
            q.lineTo(w / 2, h / 2)
            q.lineTo(-w / 2, h / 2)
            q.closeSubpath()
        elif c.shape == "star":
            q = QTransform.fromScale(w / 2, h / 2).map(fx.star(0, 0, 1))
        elif c.shape == "heart":
            q = QTransform.fromScale(w / 2.1, h / 2).map(fx.heart(0, .12, .95))
        elif c.shape == "line":
            q.addRoundedRect(QRectF(-w / 2, -h / 2, w, h), h / 2, h / 2)
        elif c.shape == "arrow":
            v = min(w * .45, h)
            q.moveTo(-w / 2, -h * .16)
            for x, y in ((w / 2 - v, -h * .22), (w / 2 - v, -h / 2), (w / 2, 0), (w / 2 - v, h / 2), (w / 2 - v, h * .22),
                         (-w / 2, h * .16)):
                q.lineTo(x, y)
            q.closeSubpath()
        elif c.shape == "bubble":
            k = min(w, h) * .2
            x0, x1, y0, y1 = -w / 2, w / 2, -h / 2, h * .3
            q.moveTo(x0 + k, y0)
            q.lineTo(x1 - k, y0)
            q.quadTo(x1, y0, x1, y0 + k)
            q.lineTo(x1, y1 - k)
            q.quadTo(x1, y1, x1 - k, y1)
            q.lineTo(-w * .08, y1)
            q.lineTo(-w * .3, h / 2)
            q.lineTo(-w * .24, y1)
            q.lineTo(x0 + k, y1)
            q.quadTo(x0, y1, x0, y1 - k)
            q.lineTo(x0, y0 + k)
            q.quadTo(x0, y0, x0 + k, y0)
            q.closeSubpath()
        elif c.shape == "progress":
            f = QPainterPath()
            f.addRoundedRect(r, h * c.radius * 2, h * c.radius * 2)
            p.fillPath(f, QColor(c.stroke_color if c.box_color == "" else c.box_color))
            p.setClipRect(QRectF(r.x(), r.y(), w * min(1.0, max(0.0, rel / max(.05, c.dur))), h))
            p.fillPath(f, QColor(c.color))
            return
        else:
            q.addRoundedRect(r, c.radius * min(w, h), c.radius * min(w, h))
        if c.shape == "frame":
            p.strokePath(q, QPen(QColor(c.color), max(1.0, (c.stroke or .08) * k * .2), j=Qt.PenJoinStyle.MiterJoin))
            return
        if c.color2:
            g = QLinearGradient(r.topLeft(), r.bottomRight())
            g.setColorAt(0, QColor(c.color))
            g.setColorAt(1, QColor(c.color2))
            p.fillPath(q, g)
        else:
            p.fillPath(q, QColor(c.color))
        if grosor:
            p.strokePath(q, QPen(QColor(c.stroke_color), grosor, j=Qt.PenJoinStyle.RoundJoin))

    def _area(self, p, canvas, c, w, h, cx, cy):
        r = QRect(round(cx - w / 2), round(cy - h / 2), max(1, round(w)), max(1, round(h)))
        forma = QPainterPath()
        if c.radius >= .49:
            forma.addEllipse(QRectF(r))
        else:
            forma.addRoundedRect(QRectF(r), c.radius * min(w, h), c.radius * min(w, h))
        if c.shape == "spot":
            todo = QPainterPath()
            todo.addRect(QRectF(0, 0, self.W, self.H))
            p.fillPath(todo.subtracted(forma), QColor(0, 0, 0, int(80 + 160 * c.effect_amount)))
            return
        v = r.intersected(canvas.rect())
        if v.isEmpty():
            return
        if c.shape == "lens":
            z = 1.4 + 2 * c.effect_amount
            src = QRectF(cx - w / 2 / z, cy - h / 2 / z, w / z, h / z)
            img = canvas.copy()
            p.save()
            p.setClipPath(forma)
            p.drawImage(QRectF(r), img, src)
            p.restore()
            p.strokePath(forma, QPen(QColor(c.color), max(2.0, min(self.W, self.H) * .006)))
            return
        img = canvas.copy(v)
        n = max(2, round((.015 + .06 * c.effect_amount) * min(self.W, self.H)))
        img = fx.pixels(img, n) if c.shape == "pixel" else fx.soften(img, min(1, .15 + c.effect_amount))
        p.setClipPath(forma)
        p.drawImage(v, img)


# ── dibujo de texto (con memoria) ────────────────────────────────────────────
_TEXT = ("text", "font", "size", "color", "color2", "bold", "italic", "align", "line_gap", "letter_gap", "wrap",
         "stroke", "stroke_color", "shadow", "box_color", "box_pad", "box_radius", "word_color")


def wide(project) -> float:
    return project.width / min(project.width, project.height)


def text_key(c, activa: tuple = (), chars: int = -1) -> tuple:
    return tuple(getattr(c, k) for k in _TEXT), activa, chars


_ready, _lock, _ROOM = collections.OrderedDict(), threading.Lock(), 160_000_000


def text_image(*k) -> QImage:
    """`text_key(…)`, el lado corto del cuadro y `wide`. Recuerda lo ya dibujado, con tope en bytes: a 4K cada imagen pesa mucho."""
    with _lock:
        if k in _ready:
            _ready.move_to_end(k)
            return _ready[k]
    im = _draw_text(*k)
    with _lock:
        _ready[k] = im
        while len(_ready) > 4 and sum(x.sizeInBytes() for x in _ready.values()) > _ROOM:
            _ready.popitem(last=False)
    return im


# Emojis y símbolos, con sus uniones (familias, banderas, tono de piel).
_S = "[\u00a9\u00ae\u203c-\u3299\U0001f000-\U0001faff]"
_EMOJI = re.compile(f"[\U0001f1e6-\U0001f1ff]{{2}}|{_S}(?:[\ufe0f\u20e3\U0001f3fb-\U0001f3ff]|\u200d{_S})*|[0-9#*]\ufe0f?\u20e3")


@functools.lru_cache(512)
def _in_color(familia: str, s: str) -> bool:
    """¿Es un emoji en color? Se dibuja en blanco y se mira si sale de otro color. Preguntar por su contorno no vale: en
    Windows lo tienen (y salían rayados), y en Linux pedirlo estropea ESE tamaño de letra y desde ahí sale vacío."""
    im = QImage(48, 48, QImage.Format.Format_ARGB32_Premultiplied)
    im.fill(0)
    f, p = QFont(familia), QPainter(im)
    f.setPixelSize(24)
    p.setFont(f)
    p.setPen(QColor("white"))
    p.drawText(im.rect(), Qt.AlignmentFlag.AlignCenter, s)
    p.end()
    a = np.frombuffer(im.constBits(), np.uint8).reshape(-1, 4).astype(int)
    return bool((a[:, 3:] - a[:, :3] > 16).any())


def _pieces(familia: str, m, texto: str) -> list:
    """[(desplazamiento, trozo, es_emoji)]: la letra se rellena con su color, el emoji ya trae los suyos."""
    out, i = [], 0
    for x in _EMOJI.finditer(texto):
        if _in_color(familia, x[0]):
            out += [(i, texto[i:x.start()], False), (x.start(), x[0], True)]
            i = x.end()
    out.append((i, texto[i:], False))
    return [(m.horizontalAdvance(texto[:a]) if a else 0.0, s, e) for a, s, e in out if s]


_OTHER = re.compile("[\u0590-\u1dff\u3040-\ud7ff\uf900-\ufdff\ufe70-\ufeff\uff66-\uff9f]")      # ninguna letra incluida las trae todas


@functools.lru_cache(256)
def _family(familia: str, griegas: str) -> str:
    """Casi todas las letras traen solo unas pocas griegas (π, Ω…) y cada palabra saldría en dos tipos distintos: entonces, Inter."""
    r = QRawFont.fromFont(QFont(familia, 20)) if griegas else None
    return "Inter" if r and not all(r.supportsCharacter(ord(x)) for x in griegas) else familia


_WS = QFontDatabase.WritingSystem
_JA = (_WS.Japanese, "Hiragino Sans", "Noto Sans CJK JP", "Noto Sans JP")
_SYSTEM = {"ARABIC": (_WS.Arabic, "Geeza Pro"), "DEVANAGARI": (_WS.Devanagari, "Kohinoor Devanagari"), "HEBREW": (_WS.Hebrew, "Arial Hebrew"),
           "THAI": (_WS.Thai, "Thonburi"), "HANGUL": (_WS.Korean, "Apple SD Gothic Neo", "Noto Sans CJK KR"), "HIRAGANA": _JA, "KATAKANA": _JA,
           "CJK": (_WS.SimplifiedChinese, "PingFang SC", "Noto Sans CJK SC", "Noto Sans SC")}


def _sample(texto: str) -> str:
    """Una letra que diga de qué escritura es: el japonés y el chino comparten muchas, y con dibujos distintos."""
    if x := re.search("[\u3040-\u30ff]", texto) or _OTHER.search(texto):
        return "あ" if get_lang() == "ja" and "\u3400" <= x[0] <= "\u9fff" else x[0]
    return ""


@functools.lru_cache(64)
def _with_bold(familia: str, letra: str) -> str:
    """
    La letra del sistema que hay que nombrar para que `letra` tenga negrita; "" si no hace falta o no la hay. En Mac, la que Qt pone sola
    para el árabe o el hindi no trae negrita: Qt la engorda al pintar, pero no en el contorno, que es lo que se usa aquí.
    """
    def crece(otra):
        tinta = []
        for g in (QFont.Weight.Normal, QFont.Weight.Bold):
            f, p = QFont(familia), QPainterPath()
            f.setFamilies([x for x in (familia, otra) if x])
            f.setPixelSize(64)
            f.setWeight(g)
            p.addText(0, 0, f, letra)
            tinta.append(abs(sum(a.x() * b.y() - b.x() * a.y() for q in map(list, p.toSubpathPolygons()) for a, b in zip(q, q[1:] + q[:1]))))
        return tinta[1] > tinta[0] * 1.08
    ws, *buenas = _SYSTEM.get(unicodedata.name(letra, "?").split()[0].split("-")[0], (None,))
    if ws is None or crece(""):
        return ""
    hay = [f for f in QFontDatabase.families(ws) if not f.startswith((".", "@"))]
    hay.sort(key=lambda f: buenas.index(f) if f in buenas else 9)
    return next((f for f in hay[:40] if any(QFontDatabase.bold(f, e) for e in QFontDatabase.styles(f)) and crece(f)), "")


def _font(c: dict, px: float) -> QFont:
    f = QFont(c["font"])
    f.setPixelSize(max(1, round(px)))
    if c["font"] in VARIABLE:       # sin fijar el eje, Montserrat sale en su peso mínimo (100)
        f.setVariableAxis(QFont.Tag("wght"), 700 if c["bold"] else 400)
    if c["bold"] and (c["font"] not in VARIABLE or _OTHER.search(c["text"])):     # el eje no vale para la letra del sistema (árabe, hindi…)
        f.setWeight(QFont.Weight.Bold)
    if (x := _sample(c["text"])) and (otra := _with_bold(c["font"], x)):      # con negrita o sin ella: que no cambie de dibujo al pulsarla
        f.setFamilies([c["font"], otra])
    f.setItalic(c["italic"])
    f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)     # misma forma a cualquier tamaño
    if c["letter_gap"]:
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, c["letter_gap"] * px)
    return f


def _spoken(text: str, words: list, n: int) -> tuple:
    """(principio, fin) en el texto de la palabra `n`, la que suena; () si no suena ninguna."""
    sitios = [x.span() for x in re.finditer(r"\S+", text)]
    if n < 0 or len(sitios) == len(words):
        return sitios[n] if n >= 0 else ()
    i = 0
    for w in words[:n + 1]:     # en chino y en japonés las palabras van pegadas: se buscan una tras otra
        a = text.find(w, i)
        if a < 0:
            return ()
        i = a + len(w)
    return a, i


def _line(li: list) -> str:
    return "".join(x[0] + x[2] for x in li).removesuffix(" ")


def _right_to_left(s: str, base: bool = False) -> bool:
    """¿Se lee de derecha a izquierda? Lo dice su primera letra; sin letras (una cifra, un guion), `base`."""
    return next((x in ("R", "AL") for x in map(unicodedata.bidirectional, s) if x in ("L", "R", "AL")), base)


def _visual(li: list, rtl: bool) -> list:
    """
    [(palabra, ¿al revés?, marca)] como se ven, de izquierda a derecha: en árabe la primera palabra de la línea va a la derecha.
    La `marca`, invisible, pone la coma de «2025،» en su lado: suelta, una cifra o una palabra de otra lengua no sabe de qué lengua es la línea.
    """
    grupos, antes = [], rtl
    for x in li:
        antes = _right_to_left(x[0], antes)
        if not grupos or grupos[-1][0] != antes:
            grupos.append((antes, []))
        grupos[-1][1].append(x)
    def marca(w, base):
        return "" if _right_to_left(w) == base else "\u200f" if base else "\u200e"
    return [(x, r, marca(x[0], rtl if len(g) == 1 else r)) for r, g in (reversed(grupos) if rtl else grupos) for x in (reversed(g) if r else g)]


REF = 1080      # el texto se mide siempre a este tamaño y luego se escala: las líneas se parten igual al ver y al exportar


def _draw_text(key: tuple, activa: tuple, chars: int, corto: int, wide: float = 16 / 9) -> QImage:
    c = dict(zip(_TEXT, key))
    c["text"] = re.sub(r"[^\S\n]", " ", c["text"])       # los espacios «duros» de lo pegado también parten la línea
    c["font"] = _family(c["font"], "".join(sorted(set(re.findall("[\u0370-\u03ff\u1f00-\u1fff]", c["text"])))))
    px, ancho = max(4.0, c["size"] * REF), c["wrap"] * REF * wide if c["wrap"] < 2 else 1e9
    f = _font(c, px)
    piezas = {x for w in c["text"].split() for x in BREAK.split(w)}
    if c["wrap"] < 2:       # una palabra más ancha que el cuadro no se puede partir: se achica la letra
        larga = max(map(QFontMetricsF(f).horizontalAdvance, piezas or [""]))
        sobra = (larga + 2 * px * (c["stroke"] + (c["box_pad"] if c["box_color"] else 0))) / (REF * wide * .98)
        if sobra > 1:
            px /= sobra
            f = _font(c, px)
    m = QFontMetricsF(f)
    mide = functools.lru_cache(None)(m.horizontalAdvance)
    # partir en líneas sin perder la posición de cada letra (para «escribir» y resaltar palabras)
    lineas, pos = [], 0
    for parrafo in (c["text"] or " ").split("\n"):
        actual, rtl, suma = [], _right_to_left(parrafo), 0.0
        for w in parrafo.split(" "):
            trozos = BREAK.split(w)
            for i, s in enumerate(trozos):
                x = (s, pos, " " if i == len(trozos) - 1 else "")
                suma += mide(s + x[2])      # medir la línea entera es lento: solo cuando ya casi no cabe
                if actual and suma > ancho * .9 and m.horizontalAdvance(_line([*actual, x])) > ancho:
                    lineas.append((actual, rtl))
                    actual, suma = [], mide(s + x[2])
                actual.append(x)
                pos += len(s)
            pos += 1
        lineas.append((actual, rtl))
    anchos = [m.horizontalAdvance(_line(li)) for li, _ in lineas]
    alto = m.height() * c["line_gap"]
    borde = c["stroke"] * px
    caja = c["box_pad"] * px if c["box_color"] else 0
    marg = borde + caja + (px * .18 if c["shadow"] else 0) + px * .12
    W, Ht = max(anchos) + 2 * marg, alto * (len(lineas) - 1) + m.height() + 2 * marg
    k = min(corto / REF, 8192 / max(W, Ht))
    img = QImage(max(1, math.ceil(W * k)), max(1, math.ceil(Ht * k)), ARGB)
    img.fill(0)
    with QPainter(img) as p:
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        p.scale(k, k)
        normal, viva, emojis = QPainterPath(), QPainterPath(), []
        normal.setFillRule(Qt.FillRule.WindingFill)
        viva.setFillRule(Qt.FillRule.WindingFill)
        for i, (li, rtl) in enumerate(lineas):
            x = marg + {"left": 0, "right": max(anchos) - anchos[i]}.get(c["align"], (max(anchos) - anchos[i]) / 2)
            y = marg + i * alto + m.ascent()
            for j, ((w, p0, sep), reves, marca) in enumerate(_visual(li, rtl)):
                ver = w if chars < 0 else w[:max(0, chars - p0)]
                falta = m.horizontalAdvance(w) - m.horizontalAdvance(ver) if reves and ver != w else 0      # se escribe desde la derecha
                for d, s, emoji in _pieces(c["font"], m, ver):
                    d += falta
                    if emoji:
                        emojis.append((QPointF(x + d, y), s))
                    else:
                        (viva if activa and activa[0] <= p0 < activa[1] else normal).addText(QPointF(x + d, y), f, marca + s)
                x += m.horizontalAdvance(w + (sep if j < len(li) - 1 else ""))
        if c["box_color"] and (chars < 0 or chars):
            b = QPainterPath()
            r = QRectF(marg - caja, marg - caja * .7, max(anchos) + 2 * caja, Ht - 2 * marg + 1.4 * caja)
            b.addRoundedRect(r, c["box_radius"] * r.height() * .5, c["box_radius"] * r.height() * .5)
            p.fillPath(b, QColor(c["box_color"]))
        todo = QPainterPath(normal)
        todo.setFillRule(Qt.FillRule.WindingFill)
        todo.addPath(viva)
        if c["shadow"]:
            s = QImage(img.size(), ARGB)
            s.fill(0)
            q = QPainter(s)
            q.setRenderHint(QPainter.RenderHint.Antialiasing)
            q.scale(k, k)
            q.translate(0, px * .045)
            q.fillPath(todo, QColor(0, 0, 0, 200))
            if borde:
                q.strokePath(todo, QPen(QColor(0, 0, 0, 200), borde * 2, j=Qt.PenJoinStyle.RoundJoin))
            q.end()
            d = max(1, px * k * .06)
            chica = s.scaled(max(1, int(s.width() / d)), max(1, int(s.height() / d)), Qt.AspectRatioMode.IgnoreAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
            p.save()
            p.resetTransform()
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.drawImage(img.rect(), chica)
            p.restore()
        if borde:
            p.strokePath(todo, QPen(QColor(c["stroke_color"]), borde * 2, j=Qt.PenJoinStyle.RoundJoin))
        if c["color2"]:
            g = QLinearGradient(0, marg, 0, Ht - marg)
            g.setColorAt(0, QColor(c["color"]))
            g.setColorAt(1, QColor(c["color2"]))
            p.fillPath(normal, g)
        else:
            p.fillPath(normal, QColor(c["color"]))
        p.fillPath(viva, QColor(c["word_color"] or c["color"]))
        p.setFont(f)
        p.setPen(QColor(c["color"]))
        for punto, e in emojis:
            p.drawText(punto, e)
    img.setDevicePixelRatio(k * REF / corto)       # si topó con el máximo, `geometry` da la medida que le toca
    return img
