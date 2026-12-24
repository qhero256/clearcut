"""
Animaciones y transiciones: el catálogo y cómo se dibuja cada una.

Una animación devuelve cuánto se mueve, crece o gira el clip; una transición
pinta la mezcla de dos imágenes. Añadir una es añadir una línea.
"""

import math

import numpy as np
from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPolygonF

ARGB = QImage.Format.Format_ARGB32_Premultiplied


def out3(u):
    return 1 - (1 - u) ** 3


def back(u):
    return 1 + 2.70158 * (u - 1) ** 3 + 1.70158 * (u - 1) ** 2


def bounce(u):
    for lim, c, k in ((1 / 2.75, 0, 0), (2 / 2.75, 1.5, .75), (2.5 / 2.75, 2.25, .9375), (9, 2.625, .984375)):
        if u < lim:
            return 7.5625 * (u - c / 2.75) ** 2 + k
    return 1.0


def smooth(u):
    return u * u * (3 - 2 * u)


# ── animaciones de entrada y salida ──────────────────────────────────────────
# u va de 0 (fuera) a 1 (en su sitio). Claves: dx, dy (en lienzos), sx, sy, rot,
# op, clip (izq, arr, der, aba tapados), soft (desenfoque), chars (texto visto)

ANIMS = {
    "": ("Ninguna", None),
    "aparecer": ("Aparecer", lambda u: {"op": u}),
    "subir": ("Subir", lambda u: {"dy": .18 * (1 - out3(u)), "op": min(1, u * 1.6)}),
    "bajar": ("Bajar", lambda u: {"dy": -.18 * (1 - out3(u)), "op": min(1, u * 1.6)}),
    "izquierda": ("Desde la izquierda", lambda u: {"dx": -1.1 * (1 - out3(u))}),
    "derecha": ("Desde la derecha", lambda u: {"dx": 1.1 * (1 - out3(u))}),
    "arriba": ("Desde arriba", lambda u: {"dy": -1.1 * (1 - out3(u))}),
    "abajo": ("Desde abajo", lambda u: {"dy": 1.1 * (1 - out3(u))}),
    "acercar": ("Acercar", lambda u: {"s": .4 + .6 * out3(u), "op": min(1, u * 1.5)}),
    "alejar": ("Alejar", lambda u: {"s": 1.9 - .9 * out3(u), "op": min(1, u * 1.5)}),
    "pop": ("Pop", lambda u: {"s": max(0.0, back(u)), "op": min(1, u * 4)}),
    "rebote": ("Rebote", lambda u: {"dy": -.6 * (1 - bounce(u)), "op": min(1, u * 5)}),
    "elastico": ("Elástico", lambda u: {
        "s": 1 if u >= 1 else 1 - math.cos(u * 14) * 2 ** (-8 * u), "op": min(1, u * 5)}),
    "girar": ("Girar", lambda u: {"rot": -180 * (1 - out3(u)), "s": .2 + .8 * out3(u), "op": min(1, u * 2)}),
    "caer": ("Caer inclinado", lambda u: {"rot": 25 * (1 - bounce(u)), "dy": -.5 * (1 - out3(u)), "op": min(1, u * 3)}),
    "voltear": ("Voltear", lambda u: {"sx": max(.001, math.sin(out3(u) * math.pi / 2)), "op": min(1, u * 3)}),
    "aplastar": ("Aplastar", lambda u: {"sx": 1 + .9 * (1 - out3(u)), "sy": max(.001, out3(u)), "op": min(1, u * 3)}),
    "barrido": ("Barrido", lambda u: {"clip": (0, 0, 1 - smooth(u), 0)}),
    "barrido_sube": ("Barrido hacia arriba", lambda u: {"clip": (0, 1 - smooth(u), 0, 0)}),
    "abrir": ("Abrir desde el centro", lambda u: {"clip": ((1 - smooth(u)) / 2, 0, (1 - smooth(u)) / 2, 0)}),
    "enfocar": ("Enfocar", lambda u: {"soft": 1 - smooth(u), "op": min(1, u * 1.8)}),
    "parpadeo": ("Parpadeo", lambda u: {"op": 1.0 if u >= 1 or int(u * 9) % 2 else .08}),
    "sacudida": ("Sacudida", lambda u: {"dx": .04 * math.sin(u * 40) * (1 - u), "op": min(1, u * 6)}),
    "escribir": ("Máquina de escribir", lambda u: {"chars": u}),
    "palabras": ("Palabra a palabra", lambda u: {"chars": u, "by_word": True}),
}
TEXT_ONLY = ("escribir", "palabras")

LOOPS = {
    "": ("Ninguna", None),
    "zoom_lento": ("Zoom lento", lambda t, d: {"s": 1 + .15 * t / d}),
    "zoom_atras": ("Zoom lento hacia atrás", lambda t, d: {"s": 1.15 - .15 * t / d}),
    "paneo_d": ("Paneo a la derecha", lambda t, d: {"s": 1.14, "dx": .06 - .12 * t / d}),
    "paneo_i": ("Paneo a la izquierda", lambda t, d: {"s": 1.14, "dx": -.06 + .12 * t / d}),
    "latido": ("Latido", lambda t, d: {"s": 1 + .06 * max(0, math.sin(t * 2 * math.pi)) ** 3}),
    "flotar": ("Flotar", lambda t, d: {"dy": .014 * math.sin(t * math.pi)}),
    "balanceo": ("Balanceo", lambda t, d: {"rot": 5 * math.sin(t * math.pi)}),
    "girar": ("Girar sin parar", lambda t, d: {"rot": t * 90 % 360}),
    "temblor": ("Temblor", lambda t, d: {"dx": .004 * math.sin(t * 61), "dy": .004 * math.cos(t * 47)}),
    "parpadeo": ("Parpadeo", lambda t, d: {"op": .5 + .5 * math.cos(t * 2 * math.pi)}),
    "respirar": ("Respirar", lambda t, d: {"s": 1 + .03 * math.sin(t * math.pi)}),
}


def pose(clip, rel: float) -> dict:
    """Suma de las animaciones del clip en el segundo `rel`."""
    out = {"dx": 0.0, "dy": 0.0, "sx": 1.0, "sy": 1.0, "rot": 0.0, "op": 1.0, "soft": 0.0,
           "clip": (0, 0, 0, 0), "chars": 1.0, "by_word": False}

    def suma(d):
        for k, v in d.items():
            if k == "s":
                out["sx"] *= v
                out["sy"] *= v
            elif k in ("sx", "sy", "op"):
                out[k] *= v
            elif k in ("dx", "dy", "rot"):
                out[k] += v
            elif k == "clip":
                out[k] = tuple(max(a, b) for a, b in zip(out[k], v))
            else:
                out[k] = v
    d = max(.05, clip.dur)
    a = min(clip.anim_in_dur, d if not clip.anim_out else d / 2)
    f = ANIMS.get(clip.anim_in, ("", None))[1]
    if f and rel < a:
        suma(f(max(0.0, rel / a)))
    b = min(clip.anim_out_dur, d if not clip.anim_in else d / 2)
    f = ANIMS.get(clip.anim_out, ("", None))[1]
    if f and rel > d - b:
        suma(f(max(0.0, (d - rel) / b)))
    f = LOOPS.get(clip.anim_loop, ("", None))[1]
    if f:
        lento = clip.anim_loop.startswith(("zoom", "paneo"))
        suma(f(max(0.0, rel) if lento else rel * clip.anim_loop_speed, d))
    if clip.effect == "temblor":
        k = clip.effect_amount * .02
        suma({"s": 1 + 2 * k, "dx": k * (math.sin(rel * 5.1) + .5 * math.sin(rel * 13.7)),
              "dy": k * (math.cos(rel * 4.3) + .5 * math.sin(rel * 11.9))})
    elif clip.effect == "zoom_ritmo":
        suma({"s": 1 + clip.effect_amount * .3 * (1 - rel * 2 % 1) ** 3})
    return out


# ── ayudas de dibujo ─────────────────────────────────────────────────────────

def soften(img: QImage, k: float) -> QImage:
    """Desenfoque barato: reducir y volver a ampliar."""
    if k <= .01:
        return img
    f = 1 + k * max(img.width(), img.height()) / 45
    w, h = max(2, int(img.width() / f)), max(2, int(img.height() / f))
    S, I = Qt.TransformationMode.SmoothTransformation, Qt.AspectRatioMode.IgnoreAspectRatio
    p = img.scaled(w, h, I, S)
    if w * 3 < img.width():
        p = p.scaled(w * 3, h * 3, I, S)
        p = p.scaled(max(2, w * 3 // 2), max(2, h * 3 // 2), I, S)
    return p.scaled(img.size(), I, S)


def pixels(img: QImage, n: int) -> QImage:
    """Pixelado en bloques de `n`."""
    I = Qt.AspectRatioMode.IgnoreAspectRatio
    s = img.scaled(max(1, img.width() // n), max(1, img.height() // n), I, Qt.TransformationMode.SmoothTransformation)
    return s.scaled(img.size(), I, Qt.TransformationMode.FastTransformation)


def star(cx, cy, r, puntas=5, dentro=.45, giro=0.0) -> QPainterPath:
    p = QPainterPath()
    p.addPolygon(QPolygonF([QPointF(cx + math.sin(giro + i * math.pi / puntas) * r * (dentro if i % 2 else 1),
                                    cy - math.cos(giro + i * math.pi / puntas) * r * (dentro if i % 2 else 1))
                            for i in range(puntas * 2)]))
    p.closeSubpath()
    return p


def heart(cx, cy, r) -> QPainterPath:
    p = QPainterPath(QPointF(cx, cy + r * .9))
    p.cubicTo(cx - r * 1.9, cy - r * .3, cx - r * .8, cy - r * 1.5, cx, cy - r * .55)
    p.cubicTo(cx + r * .8, cy - r * 1.5, cx + r * 1.9, cy - r * .3, cx, cy + r * .9)
    return p


# ── transiciones ─────────────────────────────────────────────────────────────

def _put(p, img, W, H, dx=0.0, dy=0.0, s=1.0, rot=0.0, op=1.0, sx=1.0, sy=1.0):
    p.save()
    p.setOpacity(max(0.0, min(1.0, op)))
    p.translate(W / 2 + dx * W, H / 2 + dy * H)
    if rot:
        p.rotate(rot)
    p.scale(max(1e-3, s * sx), max(1e-3, s * sy))
    p.drawImage(QRectF(-W / 2, -H / 2, W, H), img)
    p.restore()


def _color(p, W, H, c, op):
    p.setOpacity(max(0.0, min(1.0, op)))
    p.fillRect(QRect(0, 0, W, H), QColor(c))
    p.setOpacity(1)


def _reveal(path_of):
    """La imagen nueva asoma dentro de una figura que crece."""
    def f(p, a, b, u, W, H):
        p.drawImage(0, 0, a)
        p.save()
        p.setClipPath(path_of(smooth(u), W, H))
        p.drawImage(0, 0, b)
        p.restore()
    return f


def _rects(gen):
    def path(u, W, H):
        q = QPainterPath()
        q.setFillRule(Qt.FillRule.WindingFill)
        for x, y, w, h in gen(u, W, H):
            if w > 0 and h > 0:
                q.addRect(QRectF(x, y, w, h))
        return q
    return _reveal(path)


def _circle(u, W, H, r=None):
    q = QPainterPath()
    q.addEllipse(QPointF(W / 2, H / 2), *(2 * [u * math.hypot(W, H) / 2]))
    return q


def _pie(u, W, H):
    q = QPainterPath(QPointF(W / 2, H / 2))
    r = math.hypot(W, H)
    q.arcTo(QRectF(W / 2 - r, H / 2 - r, 2 * r, 2 * r), 90, -360 * u)
    q.closeSubpath()
    return q


def _diamond(u, W, H):
    q, r = QPainterPath(), u * (W + H) / 2
    q.addPolygon(QPolygonF([QPointF(W / 2, H / 2 - r), QPointF(W / 2 + r, H / 2), QPointF(W / 2, H / 2 + r),
                            QPointF(W / 2 - r, H / 2)]))
    q.closeSubpath()
    return q


def _diagonal(u, W, H):
    q, d = QPainterPath(), u * (W + H)
    q.addPolygon(QPolygonF([QPointF(0, 0), QPointF(d, 0), QPointF(0, d)]))
    q.closeSubpath()
    return q


def _fade(p, a, b, u, W, H):
    p.drawImage(0, 0, a)
    p.setOpacity(u)
    p.drawImage(0, 0, b)
    p.setOpacity(1)


def _through(c):
    def f(p, a, b, u, W, H):
        p.drawImage(0, 0, a if u < .5 else b)
        _color(p, W, H, c, 1 - abs(u - .5) * 2.4 + .2)
    return f


def _push(dx, dy):
    def f(p, a, b, u, W, H):
        e = smooth(u)
        p.drawImage(QPointF(dx * e * W, dy * e * H), a)
        p.drawImage(QPointF(dx * (e - 1) * W, dy * (e - 1) * H), b)
    return f


def _slide(dx, dy):
    def f(p, a, b, u, W, H):
        e = out3(u)
        p.drawImage(0, 0, a)
        _color(p, W, H, "#000", .5 * e)
        p.drawImage(QPointF(dx * (e - 1) * W, dy * (e - 1) * H), b)
    return f


def _whip(d, vert=False):
    def f(p, a, b, u, W, H):
        e = u ** 3 * 4 if u < .5 else 1 - (1 - u) ** 3 * 4
        k = math.sin(u * math.pi)
        for img, x in ((a, d * e), (b, d * (e - 1))):
            if abs(x) >= 1:
                continue
            n = 7 if k > .15 else 1         # varias copias corridas: parece la estela de la cámara
            for i in range(n):
                q = x + (i / max(1, n - 1) - .5) * k * .16 * (n > 1)
                p.setOpacity(1 / (i + 1))
                p.drawImage(QPointF(0, q * H) if vert else QPointF(q * W, 0), img)
        p.setOpacity(1)
    return f


def _zoom(p, a, b, u, W, H):
    if u < .5:
        _put(p, a, W, H, s=1 + (2 * u) ** 3 * 2.5)
    e = max(0.0, min(1.0, (u - .35) / .3))
    if e:
        _put(p, b, W, H, s=.45 + .55 * out3(min(1, max(0, (u - .35) / .65))), op=e)
        if e < 1:
            return


def _zoom_out(p, a, b, u, W, H):
    _put(p, b, W, H, s=1 + (1 - out3(u)) * .8)
    _put(p, a, W, H, s=1 - .6 * smooth(u), op=1 - smooth(min(1, u * 1.4)))


def _spin(p, a, b, u, W, H):
    e = smooth(u)
    p.fillRect(QRect(0, 0, W, H), QColor("#000"))
    if u < .5:
        _put(p, a, W, H, s=1 + e, rot=180 * e, op=1)
    else:
        _put(p, b, W, H, s=1 + (1 - e), rot=-180 * (1 - e), op=1)


def _blur(p, a, b, u, W, H):
    k = 1 - abs(2 * u - 1)
    p.drawImage(0, 0, soften(a if u < .3 else b if u > .7 else _mix(a, b, (u - .3) / .4), k * .8))


def _mix(a, b, u):
    m = QImage(a.size(), ARGB)
    m.fill(0)
    q = QPainter(m)
    _fade(q, a, b, u, a.width(), a.height())
    q.end()
    return m


def _pixel(p, a, b, u, W, H):
    k = 1 - abs(2 * u - 1)
    p.drawImage(0, 0, pixels(a if u < .5 else b, max(1, round(k * H / 9))))


def _glitch(p, a, b, u, W, H):
    r = np.random.default_rng(int(u * 24) + 5)
    p.drawImage(0, 0, a if u < .5 else b)
    k = 1 - abs(2 * u - 1)
    y = 0
    while y < H:
        h = int(r.integers(max(2, H // 40), max(4, H // 9)))
        if r.random() < .65 * k + .1:
            img = a if r.random() > u else b
            p.drawImage(QPointF((r.random() - .5) * W * .28 * k, y), img, QRectF(0, y, W, h))
            if r.random() < .3:
                p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Screen)
                p.fillRect(QRectF(0, y, W, h), QColor(*(255, 0, 90) if r.random() < .5 else (0, 220, 255), 90))
                p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        y += h


def _burn(p, a, b, u, W, H):
    _fade(p, a, b, smooth(u), W, H)
    k = 1 - abs(2 * u - 1)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
    from PySide6.QtGui import QRadialGradient
    g = QRadialGradient(QPointF(W * (.1 + .8 * u), H * .4), W * .75)
    g.setColorAt(0, QColor(255, 150, 40, int(255 * k)))
    g.setColorAt(.5, QColor(230, 50, 10, int(150 * k)))
    g.setColorAt(1, QColor(0, 0, 0, 0))
    p.fillRect(QRect(0, 0, W, H), g)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)


_noise = {}


def _luma(kind):
    """Disolver con un dibujo: el píxel cambia antes o después según una máscara."""
    def mapa(w=256, h=144):
        if kind == "ruido":
            return np.random.default_rng(1).random((h, w)).astype("float32")
        r = np.random.default_rng(7)
        m = sum(np.asarray(_grow(r.random((k * 9 // 16 + 2, k + 2)), h, w)) / 2 ** i
                for i, k in enumerate((5, 11, 23, 47)))
        return ((m - m.min()) / (m.max() - m.min())).astype("float32")

    def f(p, a, b, u, W, H):
        m = _noise.get(kind)
        if m is None:
            m = _noise[kind] = mapa()
        k = np.clip((u * 1.25 - m) / .25 if kind != "ruido" else (u > m) * 1.0, 0, 1)
        al = np.zeros((*m.shape, 4), "uint8")
        al[..., 3] = (k * 255).astype("uint8")
        q = QImage(al.tobytes(), m.shape[1], m.shape[0], m.shape[1] * 4, QImage.Format.Format_ARGB32)
        c = QImage(b.size(), ARGB)
        c.fill(0)
        s = QPainter(c)
        s.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, kind != "ruido")
        s.drawImage(QRect(0, 0, W, H), q)
        s.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
        s.drawImage(0, 0, b)
        s.end()
        p.drawImage(0, 0, a)
        p.drawImage(0, 0, c)
    return f


def _grow(m, h, w):
    y, x = np.linspace(0, m.shape[0] - 1.001, h), np.linspace(0, m.shape[1] - 1.001, w)
    i, j = y.astype(int), x.astype(int)
    fy, fx = (y - i)[:, None], (x - j)[None]
    fy, fx = fy * fy * (3 - 2 * fy), fx * fx * (3 - 2 * fx)
    return ((m[i][:, j] * (1 - fx) + m[i][:, j + 1] * fx) * (1 - fy)
            + (m[i + 1][:, j] * (1 - fx) + m[i + 1][:, j + 1] * fx) * fy)


def _flip(vert=False):
    def f(p, a, b, u, W, H):
        p.fillRect(QRect(0, 0, W, H), QColor("#000"))
        k = abs(math.cos(u * math.pi))
        _put(p, a if u < .5 else b, W, H, **{"sy" if vert else "sx": k}, s=1 - .15 * (1 - k))
    return f


def _cube(p, a, b, u, W, H):
    p.fillRect(QRect(0, 0, W, H), QColor("#000"))
    e = smooth(u)
    for img, x0, w in ((a, 0, 1 - e), (b, 1 - e, e)):
        if w <= 0:
            continue
        p.drawImage(QRectF(x0 * W, 0, w * W + 1, H), img)
        p.fillRect(QRectF(x0 * W, 0, w * W + 1, H), QColor(0, 0, 0, int(150 * (1 - w))))


def _split_door(vert):
    def f(p, a, b, u, W, H):
        e = smooth(u)
        p.drawImage(0, 0, b)
        if vert:
            p.drawImage(QPointF(0, -e * H / 2), a, QRectF(0, 0, W, H / 2))
            p.drawImage(QPointF(0, H / 2 + e * H / 2), a, QRectF(0, H / 2, W, H / 2))
        else:
            p.drawImage(QPointF(-e * W / 2, 0), a, QRectF(0, 0, W / 2, H))
            p.drawImage(QPointF(W / 2 + e * W / 2, 0), a, QRectF(W / 2, 0, W / 2, H))
    return f


def _stripes(p, a, b, u, W, H):
    p.drawImage(0, 0, a)
    n = 8
    for i in range(n):
        e = out3(max(0.0, min(1.0, u * 1.6 - i * .6 / n)))
        x = i * W / n
        p.drawImage(QPointF(x, (e - 1) * H * (1 if i % 2 else -1)), b, QRectF(x, 0, W / n + 1, H))


def _flash(p, a, b, u, W, H):
    p.drawImage(0, 0, a if u < .25 else b)
    _color(p, W, H, "#fff", u / .25 if u < .25 else (1 - (u - .25) / .75) ** 2)


def _bars(p, a, b, u, W, H):
    """Barras de color que cruzan, como en los canales de tecnología."""
    e = smooth(u) * 1.5
    p.save()
    p.drawImage(0, 0, a)
    p.setClipRect(QRectF(0, 0, (e - .25) * W, H))
    p.drawImage(0, 0, b)
    p.restore()
    for i, c in enumerate(("#2bd4d9", "#f3ba2f", "#ffffff")):
        x = (e - .25 + i * .08) * W
        p.fillRect(QRectF(x, 0, .085 * W, H), QColor(c))


TRANSITIONS = {
    "": ("Sin transición", None, ""),
    "fundido": ("Fundido", _fade, "Básicas"),
    "negro": ("Fundido a negro", _through("#000"), "Básicas"),
    "blanco": ("Fundido a blanco", _through("#fff"), "Básicas"),
    "flash": ("Destello", _flash, "Básicas"),
    "desenfoque": ("Desenfoque", _blur, "Básicas"),
    "nubes": ("Disolver en nubes", _luma("nubes"), "Básicas"),
    "ruido": ("Disolver en puntos", _luma("ruido"), "Básicas"),
    "zoom": ("Zoom adentro", _zoom, "Movimiento"),
    "zoom_out": ("Zoom afuera", _zoom_out, "Movimiento"),
    "latigazo_i": ("Latigazo a la izquierda", _whip(-1), "Movimiento"),
    "latigazo_d": ("Latigazo a la derecha", _whip(1), "Movimiento"),
    "latigazo_s": ("Latigazo hacia arriba", _whip(-1, True), "Movimiento"),
    "giro": ("Giro", _spin, "Movimiento"),
    "voltear": ("Voltear", _flip(), "Movimiento"),
    "voltear_v": ("Voltear en vertical", _flip(True), "Movimiento"),
    "cubo": ("Cubo", _cube, "Movimiento"),
    "empujar_i": ("Empujar a la izquierda", _push(-1, 0), "Movimiento"),
    "empujar_d": ("Empujar a la derecha", _push(1, 0), "Movimiento"),
    "empujar_s": ("Empujar arriba", _push(0, -1), "Movimiento"),
    "empujar_b": ("Empujar abajo", _push(0, 1), "Movimiento"),
    "deslizar_i": ("Deslizar desde la derecha", _slide(-1, 0), "Movimiento"),
    "deslizar_d": ("Deslizar desde la izquierda", _slide(1, 0), "Movimiento"),
    "deslizar_s": ("Deslizar desde abajo", _slide(0, -1), "Movimiento"),
    "barrido_d": ("Barrido a la derecha", _rects(lambda u, W, H: [(0, 0, u * W, H)]), "Formas"),
    "barrido_i": ("Barrido a la izquierda", _rects(lambda u, W, H: [(W - u * W, 0, u * W, H)]), "Formas"),
    "barrido_b": ("Barrido hacia abajo", _rects(lambda u, W, H: [(0, 0, W, u * H)]), "Formas"),
    "diagonal": ("Diagonal", _reveal(_diagonal), "Formas"),
    "circulo": ("Círculo", _reveal(_circle), "Formas"),
    "rombo": ("Rombo", _reveal(_diamond), "Formas"),
    "estrella": ("Estrella", _reveal(lambda u, W, H: star(W / 2, H / 2, u * math.hypot(W, H) * 1.15, giro=u)), "Formas"),
    "corazon": ("Corazón", _reveal(lambda u, W, H: heart(W / 2, H / 2, u * math.hypot(W, H) * 1.1)), "Formas"),
    "reloj": ("Reloj", _reveal(_pie), "Formas"),
    "puerta": ("Puertas", _split_door(False), "Formas"),
    "puerta_v": ("Puertas en vertical", _split_door(True), "Formas"),
    "abrir": ("Abrir desde el centro", _rects(lambda u, W, H: [((1 - u) * W / 2, 0, u * W, H)]), "Formas"),
    "persianas": ("Persianas", _rects(lambda u, W, H: [(0, i * H / 8, W, u * H / 8 + (u >= 1)) for i in range(8)]), "Formas"),
    "persianas_v": ("Persianas verticales", _rects(
        lambda u, W, H: [(i * W / 12, 0, u * W / 12 + (u >= 1), H) for i in range(12)]), "Formas"),
    "tablero": ("Tablero", _rects(lambda u, W, H: [
        (x * W / 8, y * H / 5, W / 8 * min(1, max(0, u * 2 - (x + y) % 2)) + 1, H / 5 + 1)
        for x in range(8) for y in range(5) if u * 2 > (x + y) % 2]), "Formas"),
    "mosaico": ("Mosaico", _rects(lambda u, W, H: [
        (x * W / 12, y * H / 7, W / 12 + 1, H / 7 + 1) for x in range(12) for y in range(7)
        if (x * 37 + y * 59) % 84 < u * 85]), "Formas"),
    "franjas": ("Franjas", _stripes, "Formas"),
    "barras": ("Barras de color", _bars, "Con efecto"),
    "pixel": ("Pixelado", _pixel, "Con efecto"),
    "glitch": ("Interferencia", _glitch, "Con efecto"),
    "quemado": ("Película quemada", _burn, "Con efecto"),
}
