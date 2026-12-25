"""
La línea de tiempo. Un solo widget que lo dibuja todo: mover un clip o
reproducir solo repinta la franja que cambia, así va suelta en PCs modestos.
"""

import math
import os

import numpy as np
from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QFont, QFontMetrics, QImage, QLinearGradient, QPainter, QPainterPath, QPen,
                           QPolygonF)
from PySide6.QtWidgets import QMenu, QScrollBar, QWidget

from core.i18n import t
from studio.compositor import SHAPES
from studio.fx import TRANSITIONS
from studio.style import MIME, C, clock, ltr, painted, pix, plain

HEAD, RULER, GAP, EDGE = 104, 28, 4, 7


class Timeline(QWidget):
    seek = Signal(float, bool)              # (segundo, arrastrando)
    menu = Signal(object, QPoint)           # clip o None
    transition_asked = Signal(object)       # pulsó el corte entre dos clips
    dropped = Signal(str, str, float, object)   # (tipo, clave, segundo, pista)
    files_dropped = Signal(list, float, object)

    def __init__(self, doc):
        super().__init__()
        ltr(self)
        self.doc = doc
        self.pps, self.x0, self.y0 = 60.0, 0.0, 0
        self.op, self.hover, self.guide, self.drop = None, None, None, None
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setMinimumHeight(150)
        self.setAccessibleName(t("Línea de tiempo"))
        self.hb, self.vb = QScrollBar(Qt.Orientation.Horizontal, self), QScrollBar(Qt.Orientation.Vertical, self)
        self.hb.valueChanged.connect(self._hscroll)
        self.vb.valueChanged.connect(self._vscroll)
        self._waves, self._main = {}, False
        doc.changed.connect(self.refresh)
        doc.structure.connect(self.refresh)
        doc.structure.connect(self._forget)
        doc.flush.connect(lambda: self._holding() and self.cancel())
        doc.selection.connect(self.update)
        doc.moved.connect(self._moved)
        doc.media.changed.connect(self._media)
        self._px = 0
        self.edge = QTimer(self, interval=40)       # desplazar al arrastrar hasta el borde
        self.edge.timeout.connect(self._autoscroll)

    # ── medidas ──────────────────────────────────────────────────────────
    def x(self, s: float) -> float:
        return HEAD + s * self.pps - self.x0

    def s(self, x: float) -> float:
        return max(0.0, (x - HEAD + self.x0) / self.pps)

    @staticmethod
    def height_of(tr) -> int:
        if tr.kind == "audio":
            return 46
        if tr.main or any(c.kind in ("video", "image") for c in tr.clips):
            return 62
        return 30

    def rows(self):
        """[(pista, y, alto)] ya con el desplazamiento."""
        y, out = RULER + 8 - self.y0, []
        for tr in self.doc.project.tracks:
            h = self.height_of(tr)
            out.append((tr, y, h))
            y += h + GAP
        return out

    def box(self, c, start=None, tr=None) -> QRectF:
        tr = tr or self.doc.project.track_of(c)
        for q, y, h in self.rows():
            if q is tr:
                a = self.x(c.start if start is None else start)
                return QRectF(a, y, max(2.0, c.dur * self.pps), h)
        return QRectF()

    def refresh(self):
        hay, self._main = self._main, bool(self.doc.project.main.clips)
        if self._main and not hay:      # lo primero que se pone se ve entero
            QTimer.singleShot(0, self.fit)
        self._bars()
        self.update()

    def _bars(self):
        W, H = self.width() - HEAD, self.height()
        total = (self.doc.project.duration + 8) * self.pps
        self.hb.setRange(0, max(0, int(total - W * .9), int(self.x0)))
        self.hb.setPageStep(max(1, W))
        self.hb.setSingleStep(60)
        self.hb.setGeometry(HEAD, H - 10, W - 10, 10)
        alto = sum(self.height_of(q) + GAP for q in self.doc.project.tracks) + RULER + 30
        self.vb.setRange(0, max(0, alto - H + 40))
        self.vb.setPageStep(H)
        self.vb.setSingleStep(30)
        self.vb.setGeometry(self.width() - 10, RULER, 10, H - RULER - 10)
        self.vb.setVisible(self.vb.maximum() > 0)

    def resizeEvent(self, _):
        self._bars()

    def _hscroll(self, v):
        self.x0 = float(v)
        self.update()

    def _vscroll(self, v):
        self.y0 = v
        self.update()

    def zoom(self, k: float, at: float | None = None):
        """Acerca o aleja dejando quieto el punto `at` (por defecto, el cursor)."""
        px = self.x(self.doc.t) if at is None else at
        if not HEAD <= px <= self.width():
            px = HEAD + (self.width() - HEAD) / 2
        s = self.s(px)
        self.pps = min(600.0, max(.3, self.pps * k))
        self.x0 = max(0.0, s * self.pps - (px - HEAD))
        self._waves.clear()
        self._bars()
        self.hb.setValue(int(self.x0))
        self.update()

    def fit(self):
        d = max(3.0, self.doc.project.duration)
        self.pps = min(600.0, max(.3, (self.width() - HEAD - 60) / d))
        self.x0 = 0.0
        self._waves.clear()
        self._bars()
        self.hb.setValue(0)
        self.update()

    def _moved(self, s: float):
        x = self.x(s)
        if self.op is None and not HEAD <= x <= self.width() - 24:
            self.hb.setMaximum(max(self.hb.maximum(), int(s * self.pps)))
            self.hb.setValue(max(0, int(s * self.pps - 80)))
            x = self.x(s)
        for px in (self._px, x):
            self.update(int(px) - 8, 0, 17, self.height())
        self.update(0, 0, HEAD, RULER)      # el contador de la esquina
        self._px = x

    def _media(self, path: str):
        for tr, y, h in self.rows():
            for c in tr.clips:
                if path in (c.path, c.sound):
                    b = self.box(c)
                    if b.right() > HEAD and b.left() < self.width():
                        self._waves.clear()
                        self.update(b.toRect().adjusted(-2, -2, 2, 2))

    # ── dibujo ───────────────────────────────────────────────────────────
    @painted
    def paintEvent(self, e, p):
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        W, H, zona = self.width(), self.height(), QRectF(e.rect())
        p.fillRect(e.rect(), QColor(C.panel))
        f = QFont(self.font())
        f.setPixelSize(11)
        p.setFont(f)
        P, sel = self.doc.project, set(self.doc.sel)
        mueve = self.op and self.op["what"] == "move" and self.op.get("on")
        filas = self.rows()
        p.setClipRect(QRect(HEAD, RULER, W - HEAD, H - RULER))
        for tr, y, h in filas:
            r = QRectF(HEAD, y, W - HEAD, h)
            if not r.intersects(zona):
                continue
            p.fillRect(r, QColor(C.bg) if not tr.main else QColor(C.raised))
            for c in tr.clips:
                b = QRectF(self.x(c.start), y, max(2.0, c.dur * self.pps), h)
                if b.right() < zona.left() - 12 or b.left() > zona.right() + 12:
                    continue
                p.setOpacity(.3 if mueve and c.id in sel else .45 if tr.hidden or tr.muted and tr.kind == "audio" else 1)
                self._clip(p, c, b, c.id in sel, zona, tr)
            p.setOpacity(1)
            for c in tr.cuts() if tr.kind == "video" else ():
                x, m = self.x(c.start), 12 + (c.trans_dur * self.pps if c.trans else 0)
                if zona.left() - m <= x <= zona.right() + m:
                    self._cut(p, c, y, h, tr)
        if not P.duration and not self.drop:
            p.setPen(QColor(C.soft))
            g = QFont(f)
            g.setPixelSize(14)
            p.setFont(g)
            p.drawText(QRectF(HEAD, RULER, W - HEAD, H - RULER), Qt.AlignmentFlag.AlignCenter,
                       t("Arrastra aquí tus videos, fotos o música"))
            p.setFont(f)
        if mueve:
            self._ghosts(p)
        if self.drop:
            self._drop_mark(p)
        if self.op and self.op["what"] == "band":
            p.setPen(QPen(QColor(C.accent), 1))
            q = QColor(C.accent)
            q.setAlpha(40)
            p.fillRect(self.op["rect"], q)
            p.drawRect(self.op["rect"])
        p.setClipping(False)
        self._ruler(p, W, zona)
        if zona.left() < HEAD:
            self._heads(p, filas, H)
        if self.guide is not None:
            p.setPen(QPen(QColor(C.gold), 1, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(self.x(self.guide), RULER), QPointF(self.x(self.guide), H))
        x = self.x(self.doc.t)
        self._px = x
        if x >= HEAD - 1:
            p.setPen(QPen(QColor(C.text), 1.6))
            p.drawLine(QPointF(x, 12), QPointF(x, H - 10))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(C.text))
            p.drawPolygon(QPolygonF([QPointF(x - 6, 4), QPointF(x + 6, 4), QPointF(x + 6, 12), QPointF(x, 19),
                                     QPointF(x - 6, 12)]))

    def _ruler(self, p, W, zona):
        p.fillRect(QRectF(HEAD, 0, W - HEAD, RULER), QColor(C.panel))
        paso = next((s for s in (.1, .2, .5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 1800, 3600) if s * self.pps >= 74), 7200)
        p.setPen(QColor(C.soft))
        i = int(self.s(max(HEAD, zona.left() - 80)) / paso)
        while self.x(i * paso) < min(W, zona.right() + 10):
            x = self.x(i * paso)
            if x >= HEAD - 1:
                p.setPen(QColor(C.faint))
                p.drawLine(QPointF(x, 17), QPointF(x, RULER - 3))
                for k in range(1, 5):
                    p.drawLine(QPointF(x + k * paso * self.pps / 5, 22), QPointF(x + k * paso * self.pps / 5, RULER - 3))
                p.setPen(QColor(C.soft))
                txt = clock(i * paso) if paso >= 1 else f"{i * paso:.1f}"
                p.drawText(QPointF(x + 4, 16), txt)
            i += 1
        for m in self.doc.project.markers:
            x = self.x(m)
            if x >= HEAD:
                p.drawPixmap(QPointF(x - 7, 13), pix("marker", C.gold, 14))
        p.setPen(QColor(C.line))
        p.drawLine(QPointF(0, RULER), QPointF(W, RULER))

    def _heads(self, p, filas, H):
        p.fillRect(QRectF(0, 0, HEAD, H), QColor(C.panel))
        p.save()
        p.setClipRect(QRectF(0, RULER + 1, HEAD, H))
        for tr, y, h in filas:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(C.raised))
            p.drawRoundedRect(QRectF(4, y, HEAD - 10, h), 6, 6)
            for (nom, r) in self._head_icons(tr, y, h):
                apag = nom in ("eye_off", "mute", "lock")
                p.drawPixmap(r.topLeft(), pix(nom, C.gold if apag else C.soft, 16))
            if h > 40:
                p.setPen(QColor(C.soft))
                nom = tr.name or (t("Principal") if tr.main else t("Sonido") if tr.kind == "audio" else t("Encima"))
                p.drawText(QRectF(12, y + 5, HEAD - 22, 16), Qt.AlignmentFlag.AlignVCenter,
                           QFontMetrics(p.font()).elidedText(nom, Qt.TextElideMode.ElideRight, HEAD - 26))
        p.restore()
        p.setPen(QColor(C.line))
        p.drawLine(QPointF(HEAD - 1, 0), QPointF(HEAD - 1, H))
        p.setPen(QColor(C.text))
        p.drawText(QRectF(10, 0, HEAD - 14, RULER), Qt.AlignmentFlag.AlignVCenter, clock(self.doc.t, 1))

    @staticmethod
    def _head_icons(tr, y, h):
        yy = y + (h - 22 if h > 40 else (h - 16) / 2)
        out = []
        if tr.kind == "video":
            out.append(("eye_off" if tr.hidden else "eye", QRectF(12, yy, 16, 16)))
        out.append(("mute" if tr.muted else "volume", QRectF(12 + 26 * len(out), yy, 16, 16)))
        out.append(("lock" if tr.locked else "unlock", QRectF(12 + 26 * len(out), yy, 16, 16)))
        return out

    def _color(self, c) -> QColor:
        return QColor({"video": C.video, "image": C.image, "audio": C.audio, "text": C.text_clip}.get(c.kind, C.shape))

    def _clip(self, p, c, b: QRectF, elegido: bool, zona, tr):
        base = self._color(c)
        r = b.adjusted(.5, 1, -.5, -1)
        ruta = QPainterPath()
        ruta.addRoundedRect(r, 6, 6)
        p.save()
        p.setClipPath(ruta, Qt.ClipOperation.IntersectClip)
        p.fillRect(r, base)
        suena = c.kind == "audio" or c.kind == "video" and c.has_audio and not c.muted
        alto_foto = r.height() - (18 if suena and c.kind == "video" else 0)
        va, vb = max(r.left(), zona.left() - 80, HEAD), min(r.right(), zona.right() + 80)
        if c.kind in ("video", "image") and r.width() > 14:
            im = self.doc.media.thumb(c.path, c.source_time(0)) if c.kind == "video" else self.doc.media.cover(c.path)
            if im is not None and not im.isNull():
                w = max(8.0, im.width() * alto_foto / im.height())
                x = r.left() + math.floor((va - r.left()) / w) * w
                while x < vb:
                    if c.kind == "video":
                        im = self.doc.media.thumb(c.path, c.source_time(min(c.dur, max(0, (x - r.left() + w / 2) / self.pps)))) or im
                    p.drawImage(QRectF(x, r.top(), w + .5, alto_foto), im)
                    x += w
        if suena:
            self._wave(p, c, r, QRectF(r.left(), r.top() + alto_foto, r.width(), 18) if c.kind == "video"
                       else r.adjusted(0, 14, 0, -2), va, vb)
        # nombre y etiquetas
        if r.width() > 26:
            g = QLinearGradient(0, r.top(), 0, r.top() + 18)
            g.setColorAt(0, QColor(0, 0, 0, 150 if c.kind in ("video", "image") else 0))
            g.setColorAt(1, QColor(0, 0, 0, 0))
            p.fillRect(QRectF(r.left(), r.top(), r.width(), 18), g)
            nombre = {"text": c.text.replace("\n", " ") or t("Texto"), "shape": t(SHAPES.get(c.shape, ""))}.get(
                c.kind, c.name or os.path.basename(c.path))
            marcas = []
            if abs(c.speed - 1) > .01:
                marcas.append(f"{c.speed:g}×")
            if c.reverse:
                marcas.append("◀")
            if c.path and (c.path in self.doc.media.errors):
                marcas.append("⚠")
            # Con sonido, sitio para el punto de volumen, que sale encima al pasar el ratón.
            izq = max(r.left() + (18 if c.sounds and r.width() > 50 and not tr.locked else 7), HEAD + 7)
            texto = "  ".join([*marcas, nombre])
            p.setPen(QColor("#ffffff"))
            alinea = Qt.AlignmentFlag.AlignVCenter
            alto = r.height() if r.height() < 34 else 17
            p.drawText(QRectF(izq, r.top(), r.right() - izq - 4, alto), alinea,
                       QFontMetrics(p.font()).elidedText(texto, Qt.TextElideMode.ElideRight, max(8, int(r.right() - izq - 6))))
        # subidas y bajadas de volumen
        if suena and (c.fade_in or c.fade_out):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, 110))
            for d, lado in ((c.fade_in, 1), (c.fade_out, -1)):
                if d:
                    x = r.left() if lado > 0 else r.right()
                    p.drawPolygon(QPolygonF([QPointF(x, r.top()), QPointF(x + lado * d * self.pps, r.top()), QPointF(x, r.bottom())]))
        for d, lado, si in ((c.anim_in_dur, 1, c.anim_in), (c.anim_out_dur, -1, c.anim_out)):
            if si:
                x = r.left() if lado > 0 else r.right() - d * self.pps
                p.fillRect(QRectF(x, r.bottom() - 4, d * self.pps, 4), QColor(C.accent))
        if c.keys:
            ts = sorted({round(k[0], 3) for ks in c.keys.values() for k in ks})
            for k in ts:
                x = r.left() + k * self.pps
                if va - 10 < x < vb + 10:
                    p.drawPixmap(QPointF(x - 6, r.bottom() - 14), pix("key_on", C.gold, 12))
        p.restore()
        encima = self.hover and self.hover[0] == c.id
        if elegido or encima:
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(C.accent if elegido else C.soft), 2.2 if elegido else 1.2))
            p.drawPath(ruta)
        if elegido and not tr.locked and r.width() > 20:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(C.accent))
            for x in (r.left(), r.right() - 5):
                p.drawRoundedRect(QRectF(x, r.top() + r.height() * .25, 5, r.height() * .5), 2, 2)
        if suena and (elegido or encima) and r.width() > 50 and not tr.locked:
            p.setBrush(QColor("#fff"))
            p.setPen(QPen(QColor(0, 0, 0, 120), 1))
            for q in self._fade_dots(c, r):
                p.drawEllipse(q, 4.5, 4.5)

    def _fade_dots(self, c, r):
        return (QPointF(r.left() + max(9, c.fade_in * self.pps), r.top() + 7),
                QPointF(r.right() - max(9, c.fade_out * self.pps), r.top() + 7))

    def _wave(self, p, c, r, z: QRectF, va, vb):
        media = self.doc.media
        f = c.sound if c.sound and c.sound not in media.errors else c.path
        pk = media.wave(f)
        if pk is None or vb - va < 1:
            return
        # Trozos fijos de 256 px, guardados: al reproducir no se recalcula nada.
        h, vol = max(6, int(z.height())), c.volume
        i = int((va - r.left()) // 256)
        while r.left() + i * 256 < vb:
            k = (f, len(pk), round(c.src_in, 3), round(c.speed, 3), c.reverse, round(c.dur, 3) if c.reverse else 0,
                 round(vol, 2), i, h, round(self.pps, 3))
            im = self._waves.get(k)
            if im is None:
                x = np.arange(i * 256, i * 256 + 257) / self.pps * c.speed
                s = (c.src_in + (c.dur * c.speed - x if c.reverse else x)) * media.PEAKS
                a = np.clip(np.minimum(s[:-1], s[1:]).astype(int), 0, len(pk) - 1)
                b = np.clip(np.maximum(s[:-1], s[1:]).astype(int), 0, len(pk) - 1)
                v = pk[a].copy()
                n = int((b - a).max()) if len(a) else 0
                for d in range(1, min(n, 64) + 1):
                    v = np.maximum(v, pk[np.minimum(a + (d if n <= 64 else d * n // 64), b)])
                v = np.minimum(1, np.sqrt(v * vol)) * (h / 2)
                m = np.abs(np.arange(h)[:, None] - (h - 1) / 2) <= np.maximum(v, .5)
                px = np.zeros((h, 256), "uint32")
                px[m] = 0xC8C8C8C8
                im = QImage(px.tobytes(), 256, h, 1024, QImage.Format.Format_ARGB32_Premultiplied).copy()
                if len(self._waves) > 600:
                    self._waves.clear()
                self._waves[k] = im
            p.drawImage(QPointF(r.left() + i * 256, z.top()), im)
            i += 1

    def _cut_box(self, c, y, h) -> QRectF:
        # Abajo, para que el centro del borde quede libre para recortar.
        return QRectF(self.x(c.start) - 11, y + h - 25, 22, 22)

    def _cut(self, p, c, y, h, tr):
        if (self.pps * c.dur < 26 or h < 40) and not c.trans:
            return
        b = self._cut_box(c, y, h)
        if c.trans:
            w = tr.cross(tr.clips.index(c)) * self.pps
            q = QColor(C.accent)
            q.setAlpha(70)
            p.fillRect(QRectF(self.x(c.start) - w / 2, y + 1, w, h - 2), q)
        elif self.hover != (c.id, "cut") and c.id not in self.doc.sel:
            return
        p.setPen(QPen(QColor(0, 0, 0, 130), 1))
        vivo = c.trans or self.hover == (c.id, "cut")
        p.setBrush(QColor(C.accent if vivo else "#ffffff"))
        p.drawRoundedRect(b, 6, 6)
        p.drawPixmap(b.topLeft() + QPointF(3, 3), pix("trans" if c.trans else "plus", C.on_accent if vivo else "#06282b", 16))

    def _ghosts(self, p):
        o = self.op
        p.setOpacity(.85)
        for c, tr, ini in o["ghosts"]:
            y, h = self._row_y(tr)
            b = QRectF(self.x(ini), y, max(2.0, c.dur * self.pps), h)
            p.setPen(QPen(QColor(C.accent), 2))
            q = self._color(c)
            p.setBrush(q)
            p.drawRoundedRect(b, 6, 6)
            p.setPen(QColor("#fff"))
            p.drawText(b.adjusted(7, 0, -4, 0), Qt.AlignmentFlag.AlignVCenter, QFontMetrics(p.font()).elidedText(
                c.text or c.name or t("Clip"), Qt.TextElideMode.ElideRight, max(6, int(b.width() - 10))))
        p.setOpacity(1)
        if o.get("insert") is not None:
            self._insert(p, o["insert"])

    def _insert(self, p, s):
        y, h = self._row_y(self.doc.project.main)
        p.setPen(QPen(QColor(C.gold), 3))
        p.drawLine(QPointF(self.x(s), y - 3), QPointF(self.x(s), y + h + 3))

    def _row_y(self, tr):
        """`tr` puede ser una pista o «top»/«bottom» (una nueva)."""
        f = self.rows()
        if tr == "top":
            return max(RULER + 2, f[0][1] - 26), 24
        if tr == "bottom":
            return f[-1][1] + f[-1][2] + GAP, 30
        return next(((y, h) for q, y, h in f if q is tr), (RULER, 30))

    def _drop_mark(self, p):
        d = self.drop
        if d["kind"] == "transicion" and d.get("clip"):
            tr = self.doc.project.track_of(d["clip"])
            y, h = self._row_y(tr)
            q = QColor(C.accent)
            q.setAlpha(120)
            p.fillRect(QRectF(self.x(d["clip"].start) - 18, y, 36, h), q)
        elif d["kind"] in ("filtro", "efecto", "animacion") and d.get("clip"):
            p.setPen(QPen(QColor(C.accent), 3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(self.box(d["clip"]).adjusted(1, 1, -1, -1), 6, 6)
        elif d.get("insert") is not None:
            self._insert(p, d["insert"])
        elif d.get("t") is not None:
            y, h = self._row_y(d.get("track") or "top")
            p.setPen(QPen(QColor(C.accent), 2))
            q = QColor(C.accent)
            q.setAlpha(60)
            p.setBrush(q)
            p.drawRoundedRect(QRectF(self.x(d["t"]), y, max(30.0, 3 * self.pps), h), 6, 6)

    # ── ratón ────────────────────────────────────────────────────────────
    def _hit(self, pos):
        """(clip, parte, pista) bajo el ratón: parte = body | left | right | cut | fade_in | fade_out."""
        x, y = pos.x(), pos.y()
        for tr, ty, h in self.rows():
            if not ty <= y <= ty + h or x < HEAD or y < RULER:
                continue
            if tr.kind == "video" and not tr.locked:
                for c in tr.cuts():
                    if self._cut_box(c, ty, h).contains(pos) and (c.trans or self.pps * c.dur >= 26 and h > 40):
                        return c, "cut", tr
            for c in reversed(tr.clips):
                a, b = self.x(c.start), self.x(c.end)
                if a - 1 <= x <= b + 1:
                    r = QRectF(a, ty, b - a, h)
                    if tr.locked:
                        return c, "body", tr
                    if c.sounds and b - a > 50:
                        for q, n in zip(self._fade_dots(c, r), ("fade_in", "fade_out")):
                            if (q - pos).manhattanLength() < 9:
                                return c, n, tr
                    e = min(EDGE, (b - a) / 4)
                    return c, "left" if x < a + e else "right" if x > b - e else "body", tr
            return None, "", tr
        return None, "", None

    def _snap(self, s: float, skip=(), more=()) -> float:
        """Pega a bordes, marcas y cursor si están a menos de 8 píxeles."""
        self.guide = None
        if not self.doc.magnet:
            return s
        orillas = [*self.doc.project.edges(skip), self.doc.t, *more]
        q = min(orillas, key=lambda e: abs(e - s), default=None)
        if q is not None and abs(q - s) * self.pps < 8:
            self.guide = q
            return q
        return s

    def mousePressEvent(self, e):
        pos, x, y = e.position(), e.position().x(), e.position().y()
        self.mouse = pos
        if e.button() == Qt.MouseButton.MiddleButton:
            self.op = {"what": "pan", "x": x, "x0": self.x0}
            return
        if y < RULER and x >= HEAD:
            if e.button() == Qt.MouseButton.LeftButton:
                self.op = {"what": "seek"}
                self.edge.start()
                self.seek.emit(self.s(x), True)
            return
        if x < HEAD:
            return self._head_press(e)
        c, parte, tr = self._hit(pos)
        if e.button() == Qt.MouseButton.RightButton:
            if c and c.id not in self.doc.sel:
                self.doc.select([c])
            return self.menu.emit(c, e.globalPosition().toPoint())
        if e.button() != Qt.MouseButton.LeftButton:
            return
        multi = e.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
        if c is None:
            if not multi:
                self.doc.select([])
            self.op = {"what": "band", "p": pos, "rect": QRectF(), "sel": list(self.doc.sel)}
            return
        if parte == "cut":
            self.doc.select([c])
            return self.transition_asked.emit(c)
        if multi:
            s = self.doc.sel
            self.doc.select([i for i in s if i != c.id] if c.id in s else [*s, c.id])
        elif c.id not in self.doc.sel:
            self.doc.select([c])
        if tr.locked or c.id not in self.doc.sel:       # Ctrl+clic en uno elegido lo suelta: ya no hay qué arrastrar
            return
        if parte in ("left", "right"):
            self.op = {"what": "trim", "clip": c, "left": parte == "left", "x": x, "edge": c.start if parte == "left" else c.end,
                       "done": 0.0, "ripple": self.doc.gapless and tr.main, "anchors": self.doc.project.anchors()}
        elif parte.startswith("fade"):
            self.op = {"what": "fade", "clip": c, "prop": parte}
        else:
            self.op = {"what": "move", "x": x, "y": y, "clip": c, "track": tr, "single": not multi, "ghosts": [], "insert": None}
            self.edge.start()

    def _head_press(self, e):
        for tr, y, h in self.rows():
            if y <= e.position().y() <= y + h:
                if e.button() == Qt.MouseButton.RightButton:
                    return self._track_menu(tr, e.globalPosition().toPoint())
                for nom, r in self._head_icons(tr, y, h):
                    if r.adjusted(-4, -4, 4, 4).contains(e.position()):
                        campo = {"eye": "hidden", "eye_off": "hidden", "mute": "muted", "volume": "muted"}.get(nom, "locked")
                        setattr(tr, campo, not getattr(tr, campo))
                        self.doc.commit(True)
                return

    def _track_menu(self, tr, pos):
        m = QMenu(self)
        v = m.addMenu(t("Volumen de la pista"))
        for k in (0, 25, 50, 75, 100, 150, 200):
            a = v.addAction(f"{k} %")
            a.setCheckable(True)
            a.setChecked(abs(tr.volume * 100 - k) < 1)
            a.triggered.connect(lambda _=0, k=k: (setattr(tr, "volume", k / 100), self.doc.commit()))
        m.addAction(t("Elegir todos sus clips"), lambda: self.doc.select(tr.clips))
        if not tr.main:
            m.addAction(t("Vaciar esta pista"), lambda: (self.doc.select(tr.clips), self.doc.remove()))
        m.exec(pos)

    def mouseMoveEvent(self, e):
        self.mouse = e.position()
        if not self.op:
            return self._hover(e.position())
        self._drag(e.position())

    def _hover(self, pos):
        c, parte, _ = self._hit(pos)
        h = (c.id, "cut") if c and parte == "cut" else (c.id, "") if c else None
        self.setCursor({"left": Qt.CursorShape.SizeHorCursor, "right": Qt.CursorShape.SizeHorCursor,
                        "cut": Qt.CursorShape.PointingHandCursor, "fade_in": Qt.CursorShape.PointingHandCursor,
                        "fade_out": Qt.CursorShape.PointingHandCursor}.get(parte, Qt.CursorShape.ArrowCursor))
        tip = ""
        if pos.x() < HEAD:
            for tr, y, hh in self.rows():
                for nom, r in self._head_icons(tr, y, hh):
                    if r.adjusted(-4, -4, 4, 4).contains(pos):
                        tip = {"eye": t("Ocultar pista"), "eye_off": t("Mostrar pista"), "mute": t("Quitar silencio"),
                               "volume": t("Silenciar pista"), "lock": t("Desbloquear pista"),
                               "unlock": t("Bloquear pista")}[nom]
        elif parte == "cut":
            tip = t(TRANSITIONS.get(c.trans, TRANSITIONS[""])[0]) if c.trans else t("Añadir una transición")
        elif parte.startswith("fade"):
            tip = t("Arrastra: volumen gradual")
        elif c and c.path in self.doc.media.errors:
            tip = self.doc.media.errors[c.path]
        self.setToolTip(plain(tip))
        if h != self.hover:
            self.hover = h
            self.update()

    def _drag(self, pos):
        o, x = self.op, pos.x()
        P = self.doc.project
        if o["what"] == "seek":
            self.seek.emit(self._snap(self.s(x), more=()) if self.doc.magnet and abs(x - self.x(self.doc.t)) > 2 else self.s(x), True)
            self.guide = None
        elif o["what"] == "pan":
            self.hb.setValue(int(o["x0"] + o["x"] - x))
        elif o["what"] == "band":
            r = o["rect"] = QRectF(o["p"], pos).normalized()
            dentro = [c.id for tr, y, h in self.rows() for c in tr.clips
                      if not tr.locked and QRectF(self.x(c.start), y, c.dur * self.pps, h).intersects(r)]
            self.doc.select(dict.fromkeys([*o["sel"], *dentro]))
        elif o["what"] == "fade":
            c = o["clip"]
            s = self.s(x) - c.start if o["prop"] == "fade_in" else c.end - self.s(x)
            tope = c.dur - (c.fade_out if o["prop"] == "fade_in" else c.fade_in)
            v = max(0.0, min(tope, s))
            setattr(c, o["prop"], round(v, 2) if v > .06 else 0.0)
            o["on"] = True
            self.setToolTip(plain(f"{v:.1f} s"))
        elif o["what"] == "trim":
            if not o.get("on") and abs(x - o["x"]) < 3:
                return
            o["on"] = True
            c = o["clip"]
            meta = self._snap(o["edge"] + (x - o["x"]) / self.pps, (c.id,))
            if o["left"] and o["ripple"]:
                antes = c.dur
                P.trim(c, True, c.start + (meta - o["edge"]) - o["done"], True)
                o["done"] += antes - c.dur
            else:
                P.trim(c, o["left"], meta, o["ripple"])
            self.doc.touch()
            self.seek.emit(max(0.0, c.start if o["left"] else c.end - 1 / P.fps), True)
        elif o["what"] == "move":
            if not o.get("on") and (pos - QPointF(o["x"], o["y"])).manhattanLength() < 6:
                return
            o["on"] = True
            self._plan_move(pos)
        self.update()

    def _track_at(self, y, c):
        """Pista donde caería `c`, o «top»/«bottom» para una nueva."""
        clase = "video" if c.visual else "audio"
        f = self.rows()
        if clase == "video" and y < f[0][1]:
            return "top"
        for tr, ty, h in f:
            if ty - GAP / 2 <= y <= ty + h + GAP / 2:
                if tr.kind == clase and not tr.locked:
                    return tr
        if clase == "audio":
            return "bottom" if y > f[-1][1] + f[-1][2] else next((q for q in self.doc.project.tracks if q.kind == clase and not q.locked), "bottom")
        return next((q for q in reversed(self.doc.project.tracks) if q.kind == clase and not q.locked), "top")

    def _plan_move(self, pos):
        o, P = self.op, self.doc.project
        lista = [c for c in self.doc.clips() if not self.doc.locked(c)]
        base = o["clip"]
        d = (pos.x() - o["x"]) / self.pps
        ids = {c.id for c in lista}
        ini = max(0.0, base.start + d)
        a = self._snap(ini, ids)
        ga = self.guide
        if ga is None:
            b = self._snap(ini + base.dur, ids)
            if self.guide is not None:
                a = b - base.dur
        d = P.snap(a) - base.start
        d = max(d, -min(c.start for c in lista))
        destino = self._track_at(pos.y(), base)
        o["ghosts"], o["insert"] = [], None
        for c in lista:
            tr = destino if c is base or len(lista) == 1 else P.track_of(c)
            o["ghosts"].append((c, tr, c.start + d))
        if self.doc.gapless and destino is P.main:
            # En la principal sin huecos se elige ENTRE qué clips cae.
            s, resto, corre = self.s(pos.x()), [c for c in P.main.clips if c.id not in ids], 0.0
            i = 0
            for c in P.main.clips:
                if c.id in ids:
                    continue
                if s > c.start + c.dur / 2:
                    i += 1
            o["index"] = i
            o["insert"] = resto[i].start if i < len(resto) else (resto[-1].end if resto else corre)
            self.guide = None

    def _drop_move(self):
        o, doc, P = self.op, self.doc, self.doc.project
        if not o["ghosts"]:
            return
        mov = {c.id for c, _, _ in o["ghosts"]}
        principal = doc.gapless and o["insert"] is not None
        origen = {c.id: P.track_of(c) for c, _, _ in o["ghosts"]}
        # Cambiar el orden no arrastra la narración larga; sacar un clip de la principal, sí: es como quitarlo.
        a = P.anchors(order=principal and P.main in origen.values()) if doc.gapless else []
        a = [x for x in a if x[0].id not in mov]
        for tr in P.tracks:
            tr.clips = [c for c in tr.clips if c.id not in mov]
        i = o.get("index", 0)
        for c, tr, ini in sorted(o["ghosts"], key=lambda g: g[2]):
            c.start = P.snap(ini)
            if tr is P.main and principal:
                P.main.clips.insert(i, c)
                i += 1
                continue
            if isinstance(tr, str):
                tr = P.new_track("video" if tr == "top" else "audio")
            if tr is not origen[c.id] or c is o["clip"]:
                c.trans = c.trans if tr is origen[c.id] else ""
            P.place(c, tr)
        if doc.gapless and not P.main.locked:
            P.close_gaps(P.main)
        P.follow(a)
        doc.commit(True)

    def mouseReleaseEvent(self, e):
        o, self.op = self.op, None
        self.edge.stop()
        self.guide = None
        if not o:
            return
        if o["what"] == "seek":
            self.seek.emit(self.doc.t, False)
        elif o["what"] == "trim" and o.get("on"):
            if self.doc.gapless:
                self.doc.project.follow(o["anchors"])
            self.doc.commit(True)
            self.seek.emit(self.doc.t, False)
        elif o["what"] == "fade" and o.get("on"):
            self.doc.commit()
        elif o["what"] == "move":
            if o.get("on"):
                self.op = o
                self._drop_move()
                self.op = None
            elif o["single"]:
                self.doc.select([o["clip"]])
        elif o["what"] == "band" and o["rect"].width() < 4 and o["rect"].height() < 4:
            self.seek.emit(self.s(e.position().x()), False)     # clic en vacío: lleva el cursor ahí
        self._bars()
        self.update()

    def leaveEvent(self, _):
        if self.hover:
            self.hover = None
            self.update()

    def cancel(self) -> bool:
        """Escape durante un arrastre."""
        if not self.op:
            return False
        if self.op["what"] in ("trim", "fade") and self.op.get("on"):
            self.doc._restore(self.doc.history._unpack(self.doc.history.past[-1]))
        self.op, self.guide = None, None
        self.edge.stop()
        self.update()
        return True

    def _holding(self) -> bool:
        """¿Hay un clip cogido con el ratón?"""
        return bool(self.op) and self.op["what"] in ("move", "trim", "fade")

    def _forget(self):
        """Cambió la lista de clips (Supr, un trabajo que acaba…) con uno cogido: se suelta, porque puede que ya no exista."""
        if self._holding():
            self.op, self.guide = None, None
            self.edge.stop()

    def _autoscroll(self):
        if not self.op:
            return self.edge.stop()
        x = self.mouse.x()
        d = -1 if x < HEAD + 24 else 1 if x > self.width() - 30 else 0
        if d and (self.op["what"] == "seek" or self.op.get("on")) and (d > 0 or self.x0 > 0):
            if d > 0:
                self.hb.setMaximum(self.hb.maximum() + 18)
            self.hb.setValue(self.hb.value() + d * 18)
            if self.op["what"] == "move":
                self.op["x"] -= d * 18
            self._drag(self.mouse)

    def wheelEvent(self, e):
        d = e.angleDelta().y() or e.angleDelta().x()
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.zoom(1.0016 ** d, e.position().x())
        elif e.modifiers() & Qt.KeyboardModifier.ShiftModifier or e.angleDelta().x() or not self.vb.maximum():
            self.hb.setValue(int(self.hb.value() - d * .8))
        else:
            self.vb.setValue(int(self.vb.value() - d * .4))
        e.accept()

    # ── soltar cosas de la biblioteca o del explorador ───────────────────
    @staticmethod
    def _what(m):
        if m.hasFormat(MIME):
            a, _, b = bytes(m.data(MIME)).decode("utf-8", "replace").partition("\n")
            return a, b
        fs = [u.toLocalFile() for u in m.urls() if u.isLocalFile()]
        return ("archivos", fs) if fs else (None, None)

    def dragEnterEvent(self, e):
        if self._what(e.mimeData())[0]:
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        tipo, clave = self._what(e.mimeData())
        if not tipo:
            return
        pos = e.position()
        s = self.s(pos.x())
        c, _, tr = self._hit(pos)
        d = {"kind": tipo, "key": clave, "clip": None, "track": None}
        P = self.doc.project
        if tipo == "transicion":
            d["clip"] = self.doc.nearest_cut(s, tr if tr and tr.kind == "video" and not tr.locked else P.main)
        elif tipo in ("filtro", "efecto", "animacion"):
            d["clip"] = c if c and c.visual else None
        else:
            i = self.doc.media.infos.get(clave) if isinstance(clave, str) else None
            sonido = i and i["kind"] == "audio"
            d["track"] = tr if tr and not tr.locked and tr.kind == ("audio" if sonido else "video") else None
            if tipo in ("medio", "archivos") and not sonido and (tr is None and pos.y() > RULER + 30 or tr is P.main):
                d["track"] = P.main
                if self.doc.gapless:
                    en = P.main.at(s)
                    d["insert"] = (en.start if s - en.start < en.end - s else en.end) if en \
                        else max((x.end for x in P.main.clips), default=0.0)
            d["t"] = P.snap(self._snap(s))
            self.guide = None
        self.drop = d
        e.acceptProposedAction()
        self.update()

    def dragLeaveEvent(self, _):
        self.drop = None
        self.update()

    def dropEvent(self, e):
        d, self.drop = self.drop, None
        self.update()
        if not d:
            return
        e.acceptProposedAction()
        s = d.get("insert") if d.get("insert") is not None else d.get("t", 0.0)
        if d["kind"] == "archivos":
            self.files_dropped.emit(d["key"], s, d["track"])
        else:
            self.dropped.emit(d["kind"], d["key"], s or 0.0, d["clip"] if d["clip"] else d["track"])
