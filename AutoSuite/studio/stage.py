"""
El visor: enseña el fotograma y deja mover, agrandar y girar lo elegido con el
ratón. Debajo, los mandos de reproducción.
"""

import math

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPolygonF, QTransform
from PySide6.QtWidgets import QSizePolicy, QSlider, QWidget

from core.i18n import t
from studio.compositor import Compositor, wide
from studio.model import FORMATS, LIMITS
from studio.style import MIME, C, Combo, btn, clock, label, ltr, painted, plain, row
from studio.timeline import Timeline

# Lo que tapan los botones de TikTok, Reels y Shorts en un video vertical (izq., arriba, der., abajo).
SAFE_VERTICAL = (.05, .11, .15, .20)
SAFE = (.05, .05, .05, .05)


class _Sizes:
    """Da al compositor el tamaño de cada archivo sin abrirlo (el hilo de la interfaz no decodifica)."""

    def __init__(self, media):
        self.media = media

    def source_size(self, c):
        i = self.media.infos.get(c.path)
        if not i:
            return 0, 0
        a, b, d, e = c.crop
        return max(1, round(i["width"] * (1 - a - d))), max(1, round(i["height"] * (1 - b - e)))


class Stage(QWidget):
    resized = Signal(int, int)              # píxeles que conviene pintar
    edit_text = Signal(object)
    menu = Signal(object, object)           # clip o None, posición en pantalla
    dropped = Signal(str, str, object)      # (tipo, clave, clip)
    files_dropped = Signal(list)
    picking = Signal()                      # empieza o acaba el cuentagotas
    targets = staticmethod(lambda prop: [])  # a qué clips va cada ajuste; lo pone el panel de la derecha

    def __init__(self, doc, player):
        super().__init__()
        ltr(self)
        self.doc, self.player = doc, player
        self.comp = Compositor(_Sizes(doc.media), 0)
        self.img, self.op, self.guides, self.safe, self.pick = None, None, [], False, None
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.setMinimumSize(280, 160)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAccessibleName(t("Vista previa"))
        doc.selection.connect(self.update)
        doc.structure.connect(self._size)
        doc.structure.connect(self._forget)
        doc.selection.connect(lambda: self.pick and self.cancel())
        doc.flush.connect(self.cancel)

    def sizeHint(self):
        return QSize(720, 405)

    # ── medidas ──────────────────────────────────────────────────────────
    def canvas(self) -> QRectF:
        """Dónde está el video dentro del visor."""
        P, W, H = self.doc.project, self.width() - 20, self.height() - 20
        k = min(W / P.width, H / P.height)
        w, h = P.width * k, P.height * k
        return QRectF(round((self.width() - w) / 2), round((self.height() - h) / 2), round(w), round(h))

    def _size(self):
        r, d = self.canvas(), self.devicePixelRatioF()
        self.resized.emit(round(r.width() * d), round(r.height() * d))
        self.update()

    def resizeEvent(self, _):
        self._size()

    def set_frame(self, img: QImage):
        self.img = img
        self.update()

    def geometry_of(self, c):
        """(ancho, alto, centro, giro) del clip en píxeles del visor."""
        r, self.comp.wide = self.canvas(), wide(self.doc.project)
        g = self.comp.geometry(c, min(max(0.0, self.doc.t - c.start), c.dur), r.width(), r.height())
        return g and (g[0], g[1], QPointF(r.x() + g[2], r.y() + g[3]), g[4])

    @staticmethod
    def _matrix(g) -> QTransform:
        m = QTransform()
        m.translate(g[2].x(), g[2].y())
        m.rotate(g[3])
        return m

    def _here(self):
        """Los clips que se ven ahora, de arriba abajo."""
        s = self.doc.t
        return [c for tr in self.doc.project.tracks if tr.kind == "video" and not tr.hidden and not tr.locked
                for c in [tr.at(s)] if c]

    def _under(self, pos):
        for c in self._here():
            g = self.geometry_of(c)
            if g and self._inside(g, pos):
                return c
        return None

    def _inside(self, g, pos, extra=0.0) -> bool:
        q = self._matrix(g).inverted()[0].map(pos)
        return abs(q.x()) <= g[0] / 2 + extra and abs(q.y()) <= g[1] / 2 + extra

    def _active(self):
        c = self.doc.one
        if not c or not c.visual or self.doc.locked(c) or not c.start - 1e-3 <= self.doc.t < c.end + 1e-3:
            return None
        return c

    def _handles(self, c, g) -> dict:
        w, h = g[0] / 2, g[1] / 2
        m = self._matrix(g)
        out = {"nw": (-w, -h), "ne": (w, -h), "sw": (-w, h), "se": (w, h), "rot": (0, -h - 24)}
        if c.kind in ("shape", "text"):
            out |= {"e": (w, 0), "w": (-w, 0)}
        if c.kind == "shape":
            out |= {"n": (0, -h), "s": (0, h)}
        # Un clip que llena el lienzo tiene los tiradores justo en el borde: el de girar, dentro.
        if m.map(QPointF(0, -h - 24)).y() < 4:
            out["rot"] = (0, -h + 24)
        return {k: m.map(QPointF(*v)) for k, v in out.items()}

    # ── dibujo ───────────────────────────────────────────────────────────
    @painted
    def paintEvent(self, _, p):
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor(C.stage))
        r = self.canvas()
        if self.img is not None:
            p.drawImage(r, self.img)
        else:
            p.fillRect(r, QColor("#000"))
        self.player.ui_ready()
        if self.safe:
            a, b, c, d = SAFE_VERTICAL if self.doc.project.height > self.doc.project.width else SAFE
            p.setPen(QPen(QColor(255, 255, 255, 150), 1, Qt.PenStyle.DashLine))
            p.drawRect(r.adjusted(a * r.width(), b * r.height(), -c * r.width(), -d * r.height()))
            p.setPen(QPen(QColor(255, 255, 255, 60), 1))
            for k in (1 / 3, 2 / 3):
                p.drawLine(QPointF(r.x() + r.width() * k, r.y()), QPointF(r.x() + r.width() * k, r.bottom()))
                p.drawLine(QPointF(r.x(), r.y() + r.height() * k), QPointF(r.right(), r.y() + r.height() * k))
        p.setPen(QPen(QColor(C.gold), 1))
        for v, x in self.guides:
            p.drawLine(*((QPointF(x, r.y()), QPointF(x, r.bottom())) if v else (QPointF(r.x(), x), QPointF(r.right(), x))))
        c = None if self.player.playing or self.pick else self._active()
        g = c and self.geometry_of(c)
        if not g:
            return
        w, h = g[0] / 2, g[1] / 2
        p.setPen(QPen(QColor(C.accent), 1.6))
        p.drawPolygon(self._matrix(g).map(QPolygonF([QPointF(-w, -h), QPointF(w, -h), QPointF(w, h), QPointF(-w, h)])))
        for k, q in self._handles(c, g).items():
            p.setBrush(QColor("#ffffff"))
            p.setPen(QPen(QColor(C.accent), 1.6))
            if k == "rot":
                p.setBrush(QColor(C.accent))
                p.drawEllipse(q, 6.5, 6.5)
            elif len(k) == 2:
                p.drawEllipse(q, 5.5, 5.5)
            else:
                p.save()
                p.translate(q)
                p.rotate(g[3] + (90 if k in "ns" else 0))
                p.drawRoundedRect(QRectF(-3, -8, 6, 16), 3, 3)
                p.restore()

    # ── ratón ────────────────────────────────────────────────────────────
    def _grab(self, pos):
        c = self._active()
        g = c and self.geometry_of(c)
        if g:
            for k, q in self._handles(c, g).items():
                if (q - pos).manhattanLength() < 13:
                    return c, g, k
            if self._inside(g, pos):
                return c, g, "move"
        return None, None, ""

    def mousePressEvent(self, e):
        pos = e.position()
        if self.pick:
            r, fn = self.canvas(), self._picked()
            if self.img is not None and r.contains(pos) and e.button() == Qt.MouseButton.LeftButton:
                x = min(self.img.width() - 1, int((pos.x() - r.x()) / r.width() * self.img.width()))
                y = min(self.img.height() - 1, int((pos.y() - r.y()) / r.height() * self.img.height()))
                fn(self.img.pixelColor(x, y).name())
            else:
                fn("")
            return
        if e.button() == Qt.MouseButton.RightButton:
            c = self._under(pos)
            if c:
                self.doc.select([c])
            return self.menu.emit(c, e.globalPosition().toPoint())
        if e.button() != Qt.MouseButton.LeftButton:
            return
        c, g, k = self._grab(pos)
        nuevo = False
        if not c:
            c = self._under(pos)
            self.doc.select([c] if c else [])
            if not c:
                return
            g, k, nuevo = self.geometry_of(c), "move", True
        if self.player.playing:
            self.player.pause()
        rel = self.doc.t - c.start
        q = pos - g[2]
        self.op = {"c": c, "g": g, "k": k, "p": pos, "on": False, "nuevo": nuevo,
                   "x": c.value("x", rel), "y": c.value("y", rel), "s": c.value("scale", rel), "r": c.value("rotation", rel),
                   "w": c.w, "h": c.h, "wrap": c.wrap, "d": max(4.0, math.hypot(q.x(), q.y())), "a": math.atan2(q.y(), q.x())}

    def mouseMoveEvent(self, e):
        pos = e.position()
        if not self.op:
            if not self.pick:
                k = self._grab(pos)[2]
                self.setCursor({"move": Qt.CursorShape.SizeAllCursor, "rot": Qt.CursorShape.PointingHandCursor,
                                "nw": Qt.CursorShape.SizeFDiagCursor, "se": Qt.CursorShape.SizeFDiagCursor,
                                "ne": Qt.CursorShape.SizeBDiagCursor, "sw": Qt.CursorShape.SizeBDiagCursor,
                                "e": Qt.CursorShape.SizeHorCursor, "w": Qt.CursorShape.SizeHorCursor,
                                "n": Qt.CursorShape.SizeVerCursor, "s": Qt.CursorShape.SizeVerCursor}.get(
                    k, Qt.CursorShape.ArrowCursor))
                self.setToolTip(plain({"rot": t("Girar"), "move": t("Arrastra para mover")}.get(k, t("Cambiar el tamaño") if k else "")))
            return
        o = self.op
        if not o["on"] and (pos - o["p"]).manhattanLength() < 4:
            return
        o["on"], self.guides = True, []
        r, c, d = self.canvas(), o["c"], pos - o["p"]
        libre = bool(e.modifiers() & Qt.KeyboardModifier.ControlModifier)
        if o["k"] == "move":
            if e.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                d = QPointF(d.x(), 0) if abs(d.x()) > abs(d.y()) else QPointF(0, d.y())
            dx, dy = d.x(), d.y()
            if not libre:
                dx, dy = self._stick(o, r, dx, dy)
            v = {"x": o["x"] + dx / r.width(), "y": o["y"] + dy / r.height()}
        elif o["k"] == "rot":
            q = pos - o["g"][2]
            a = o["r"] + math.degrees(math.atan2(q.y(), q.x()) - o["a"])
            a = (a + 180) % 360 - 180
            cerca = round(a / 45) * 45
            v = {"rotation": cerca if abs(a - cerca) < 3.5 and not libre else a}
        elif len(o["k"]) == 2:
            q = pos - o["g"][2]
            v = {"scale": o["s"] * max(.02, math.hypot(q.x(), q.y()) / o["d"])}
            if c.kind != "text" and abs(v["scale"] - 1) < .02 and not libre:
                v["scale"] = 1.0
        else:
            q = self._matrix(o["g"]).inverted()[0].map(pos)
            lado = "w" if o["k"] in "ew" else "h"
            largo = 2 * abs(q.x() if lado == "w" else q.y())
            if c.kind == "text":
                v = {"wrap": min(1.99, largo / max(.01, o["s"]) / r.width())}      # 2 es «sin partir»
            else:
                v = {lado: max(.01, largo / max(.01, o["s"]) / min(r.width(), r.height()))}
        for k in v:
            lo, hi = LIMITS.get(k, (0, 8))
            v[k] = min(hi, max(lo, v[k]))
        # Subtítulos «todos a la vez»: van juntos también al arrastrar.
        cs = [x for x in self.targets(next(iter(v))) if x.subtitle] if c.subtitle else [c]
        self.doc.set(v, cs or [c], commit=False)
        self.update()

    def _stick(self, o, r, dx, dy):
        """Imán con el centro y los bordes del lienzo."""
        w, h, q, _ = o["g"]
        recto = abs(o["r"] % 90) < .01
        if recto and round(o["r"] / 90) % 2:
            w, h = h, w
        for eje, base, largo, ini, tam in ((1, q.x(), w, r.x(), r.width()), (0, q.y(), h, r.y(), r.height())):
            v = base + (dx if eje else dy)
            metas = [(ini + tam / 2, ini + tam / 2)]
            if recto:
                metas += [(ini + largo / 2, ini), (ini + tam - largo / 2, ini + tam)]
            m = min(metas, key=lambda k: abs(k[0] - v))
            if abs(m[0] - v) < 7:
                self.guides.append((eje, m[1]))
                if eje:
                    dx = m[0] - base
                else:
                    dy = m[0] - base
        return dx, dy

    def mouseReleaseEvent(self, e):
        o, self.op = self.op, None
        self.guides = []
        if o and o["on"]:
            self.doc.commit()
        elif o and not o["nuevo"] and o["k"] == "move":
            c = self._under(e.position())           # clic sin arrastrar: lo que esté más arriba
            if c:
                self.doc.select([c])
        self.update()

    def mouseDoubleClickEvent(self, e):
        c = self._under(e.position())
        if c and c.kind == "text":
            self.doc.select([c])
            self.edit_text.emit(c)

    def cancel(self) -> bool:
        if self.pick:
            self._picked()("")
            return True
        if not self.op:
            return False
        if self.op["on"]:
            self.doc._restore(self.doc.history._unpack(self.doc.history.past[-1]))
        self.op, self.guides = None, []
        self.update()
        return True

    def _forget(self):
        """Cambió la lista de clips con uno cogido: se suelta, porque puede que ya no exista."""
        self.op, self.guides = None, []
        if self.pick:
            self.cancel()

    def pick_color(self, fn):
        """El próximo clic en el visor llama a `fn` con el color («» si se cancela)."""
        self.player.pause()
        self.pick = fn
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.picking.emit()
        self.update()

    def _picked(self):
        fn, self.pick = self.pick, None
        self.unsetCursor()
        self.picking.emit()
        return fn

    # ── soltar ───────────────────────────────────────────────────────────
    def dragEnterEvent(self, e):
        if e.mimeData().hasFormat(MIME) or e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        tipo, k = Timeline._what(e.mimeData())
        if tipo == "archivos":
            self.files_dropped.emit(k)
        elif tipo:
            self.dropped.emit(tipo, k, self._under(e.position()))
        e.acceptProposedAction()


class FullScreen(QWidget):
    """La vista previa a pantalla completa. Escape o doble clic para salir."""
    closed = Signal()

    def __init__(self, player, ratio: float):
        super().__init__()
        self.player, self.img, self.ratio = player, None, ratio
        self.setWindowTitle(t("Vista previa"))
        self.setCursor(Qt.CursorShape.BlankCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)

    def canvas(self) -> QRectF:
        w = min(self.width(), self.height() * self.ratio)
        h = w / self.ratio
        return QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h)

    def set_frame(self, img):
        self.img = img
        self.update()

    def resizeEvent(self, _):
        r, d = self.canvas(), self.devicePixelRatioF()
        self.player.set_size(round(r.width() * d), round(r.height() * d))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor("#000"))
        if self.img is not None:
            p.drawImage(self.canvas(), self.img)
        self.player.ui_ready()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Escape, Qt.Key.Key_F, Qt.Key.Key_F11):
            self.close()
        elif e.key() == Qt.Key.Key_Space:
            self.player.toggle()
        elif e.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            self.player.seek(max(0.0, self.player.position() + (5 if e.key() == Qt.Key.Key_Right else -5)))

    def mouseDoubleClickEvent(self, _):
        self.close()

    def closeEvent(self, e):
        self.closed.emit()
        super().closeEvent(e)


class Meter(QWidget):
    """Medidor de volumen: verde bien, dorado alto, rojo satura."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(14)
        self.setMinimumWidth(74)
        self.v = [0.0, 0.0]
        self.setToolTip(t("Volumen que está sonando. Si llega al rojo, satura."))
        self.fall = QTimer(self, interval=60)
        self.fall.timeout.connect(self._fall)

    def push(self, a, b):
        self.v = [max(a, self.v[0]), max(b, self.v[1])]
        if not self.fall.isActive():
            self.fall.start()

    def _fall(self):
        self.v = [x * .8 if x > .002 else 0.0 for x in self.v]
        if not any(self.v):
            self.fall.stop()
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        W = self.width()
        for i, v in enumerate(self.v):
            y = i * 7 + 1
            p.fillRect(0, y, W, 5, QColor(C.hover))
            db = 20 * math.log10(max(v, 1e-5))
            x = int(W * min(1, max(0, (db + 48) / 48)))
            p.fillRect(0, y, x, 5, QColor(C.ok))
            for desde, col in ((-9, C.gold), (-1, C.bad)):
                a = int(W * (desde + 48) / 48)
                if x > a:
                    p.fillRect(a, y, x - a, 5, QColor(col))


class Transport(QWidget):
    """Mandos bajo el visor. En una ventana estrecha se guardan los que menos falta hacen, en vez de montarse."""
    full = Signal()

    def resizeEvent(self, _):
        sobra = self.wide - self.width()
        for w, ancho in self.spare:
            w.setVisible(sobra <= 0)
            sobra -= ancho

    def __init__(self, doc, player, stage):
        super().__init__()
        ltr(self)
        self.doc, self.player, self.stage = doc, player, stage
        self.time = label("0:00.00", "")
        self.time.setFixedWidth(138)
        self.time.setStyleSheet(f"color:{C.soft}; font-size:12px;")
        self.play = btn("", "play", player.toggle, "accent", t("Reproducir o parar (Espacio)"), size=20)
        self.play.setFixedSize(42, 34)
        self.loop = btn("", "loop", self._loop, "ghost", t("Repetir lo elegido una y otra vez"), check=True)
        self.meter = Meter()
        self.meter.setFixedWidth(74)
        self.vol = QSlider(Qt.Orientation.Horizontal)
        self.vol.setRange(0, 100)
        self.vol.setValue(100)
        self.vol.setFixedWidth(70)
        self.vol.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.vol.setToolTip(t("Volumen de la vista previa (no cambia el video final)"))
        self.vol.setAccessibleName(self.vol.toolTip())
        self.vol.valueChanged.connect(lambda v: setattr(player, "volume", (v / 100) ** 1.6))
        self.safe = btn("", "grid", self._safe, "ghost", t("Guías: zona que no tapan los botones de las redes"), check=True)
        self.fmt = Combo({k: k for k in FORMATS}, on=self._format)
        self.fmt.setToolTip(t("Formato del video: 16:9 YouTube, 9:16 TikTok, Reels y Shorts"))
        self.fmt.setMinimumContentsLength(4)
        inicio = btn("", "start", lambda: self.go(0), "ghost", t("Ir al principio (Inicio)"))
        fin = btn("", "end", lambda: self.go(doc.project.duration), "ghost", t("Ir al final (Fin)"))
        self.setLayout(row(
            self.time, None,
            inicio,
            btn("", "prev", lambda: self.step(-1), "ghost", t("Un fotograma atrás (←)")),
            self.play,
            btn("", "next", lambda: self.step(1), "ghost", t("Un fotograma adelante (→)")),
            fin,
            self.loop, None, self.meter, self.vol, self.fmt, self.safe,
            btn("", "full", self.full.emit, "ghost", t("Pantalla completa (F)")), gap=4, margins=(12, 6, 10, 6)))
        self.wide = self.sizeHint().width()
        self.spare = [(w, w.sizeHint().width() if w is self.fmt else w.width())
                      for w in (self.meter, self.vol, self.safe, self.loop, fin, inicio, self.fmt)]
        self.setMinimumWidth(self.wide - sum(a + 4 for _, a in self.spare))
        player.playing_changed.connect(self._playing)
        player.level.connect(self.meter.push)
        doc.moved.connect(self._time)
        doc.structure.connect(self.refresh)
        doc.changed.connect(self._time)
        doc.selection.connect(lambda: self.loop.isChecked() and self._loop())
        self.refresh()

    def refresh(self):
        P = self.doc.project
        k = next((k for k, v in FORMATS.items() if v[0] * P.height == v[1] * P.width), "")
        self.fmt.set(k)
        self._time()

    def _time(self, *_):
        self.time.setText(f"{clock(self.doc.t, 1)} / {clock(self.doc.project.duration, 1)}")

    def _playing(self, si):
        from studio.style import icon
        self.play.setIcon(icon("pause" if si else "play", C.on_accent))
        self.stage.update()

    def go(self, s):
        self.doc.move(self.doc.project.snap(max(0.0, min(self.doc.project.duration, s))))
        self.player.seek(self.doc.t)

    def step(self, n):
        self.player.pause()
        self.go(self.doc.t + n / self.doc.project.fps)

    def _safe(self):
        self.stage.safe = self.safe.isChecked()
        self.stage.update()

    def _format(self, k):
        self.doc.format(*FORMATS[k])
        self.stage._size()

    def _loop(self):
        c = self.doc.clips()
        if not self.loop.isChecked():
            self.player.loop = None
        else:
            self.player.loop = (min(x.start for x in c), max(x.end for x in c)) if c else (0.0, self.doc.project.duration)
