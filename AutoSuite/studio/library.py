"""
La biblioteca: todo lo que se puede poner en el proyecto, a un clic o arrastrando.

Las muestras de textos, efectos, filtros, animaciones y transiciones salen del
mismo compositor que el video final: lo que se ve en la ficha es lo que habrá.
"""

import os

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPolygonF, QRadialGradient
from PySide6.QtWidgets import QButtonGroup, QFrame, QHBoxLayout, QLabel, QMenu, QStackedWidget, QToolButton, QWidget

from core.i18n import t, tp
from core.utils import open_folder
from studio import fx, looks, presets
from studio.compositor import SHAPES, Compositor, wide
from studio.media import FramePool
from studio.model import Clip, Project, Track
from studio.style import C, Segment, Tiles, box, btn, clock, col, icon, label, prop, row, scroll

PAGES = {
    "medios": ("Medios", "film"), "audio": ("Audio", "music"), "texto": ("Texto", "text"),
    "transicion": ("Transiciones", "trans"), "efecto": ("Efectos", "magic"), "filtro": ("Filtros", "color"),
    "animacion": ("Animar", "anim"), "forma": ("Formas", "shapes"), "ia": ("Ayudantes", "bolt"),
}
A, B = "·a", "·b"           # fotos de muestra, solo en memoria


def _paint_a(w=480, h=270) -> QImage:
    im = QImage(w, h, QImage.Format.Format_RGB32)
    p = QPainter(im)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    g = QLinearGradient(0, 0, 0, h)
    for k, c in ((0, "#33508f"), (.45, "#e88f72"), (.7, "#ffd9a0"), (1, "#ffe9c9")):
        g.setColorAt(k, QColor(c))
    p.fillRect(im.rect(), g)
    s = QRadialGradient(w * .66, h * .5, h * .5)
    s.setColorAt(0, QColor(255, 250, 220, 255))
    s.setColorAt(.22, QColor(255, 240, 190, 230))
    s.setColorAt(1, QColor(255, 220, 160, 0))
    p.fillRect(im.rect(), s)
    p.setPen(Qt.PenStyle.NoPen)
    for color, base, pts in (("#7b6a9b", .62, (.0, .2, .12, .06, .28, .24, .44, .02, .6, .2, .78, .05, 1, .22)),
                             ("#4a5a86", .74, (.0, .05, .2, .2, .38, .03, .55, .18, .72, .02, .88, .16, 1, .04)),
                             ("#2c7f77", .86, (.0, .1, .25, .0, .5, .09, .75, .01, 1, .08))):
        q = [QPointF(0, h)] + [QPointF(pts[i] * w, (base - .2 + pts[i + 1]) * h) for i in range(0, len(pts), 2)]
        p.setBrush(QColor(color))
        p.drawPolygon(QPolygonF([*q, QPointF(w, h)]))
    p.setBrush(QColor("#d8443c"))       # una figura, para que se note el movimiento
    p.drawRoundedRect(QRectF(w * .2, h * .52, w * .12, h * .3), 14, 14)
    p.setBrush(QColor("#f2c7a5"))
    p.drawEllipse(QPointF(w * .26, h * .43), h * .085, h * .085)
    p.end()
    return im


def _paint_b(w=480, h=270) -> QImage:
    im = QImage(w, h, QImage.Format.Format_RGB32)
    p = QPainter(im)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    g = QLinearGradient(0, 0, 0, h)
    g.setColorAt(0, QColor("#0d2b45"))
    g.setColorAt(1, QColor("#1c8c94"))
    p.fillRect(im.rect(), g)
    p.setPen(Qt.PenStyle.NoPen)
    for i in range(9):
        p.setBrush(QColor(("#ffd166", "#ef6f6c", "#e8eef5")[i % 3]))
        a = h * (.2 + .11 * ((i * 5) % 6))
        p.drawRoundedRect(QRectF(w * (.06 + i * .1), h - a, w * .07, a), 5, 5)
    p.setBrush(QColor("#f4f1de"))
    p.drawEllipse(QPointF(w * .8, h * .22), h * .11, h * .11)
    p.end()
    return im


class Samples:
    """Fotogramas de muestra hechos con el compositor de verdad."""

    def __init__(self):
        self.pool = FramePool()
        self.pool.images[A], self.pool.images[B] = _paint_a(), _paint_b()
        self.comp = Compositor(self.pool, False)
        self.memo = {}

    def shot(self, clips: list, at: float, size=(176, 99), key=None, bg="#1a2431") -> QImage:
        if key is not None and key in self.memo:
            return self.memo[key]
        for n, im in ((A, _paint_a), (B, _paint_b)):        # el almacén olvida las que no usa
            if n not in self.pool.images:
                self.pool.images[n] = im()
        P = Project.new()
        P.background = bg
        P.tracks = [Track(kind="video", main=True, clips=clips)]
        im = self.comp.render(P, at, size)
        if key is not None:
            self.memo[key] = im
        return im

    @staticmethod
    def still(path=A, **k) -> Clip:
        return Clip(kind="image", path=path, dur=2.0, fit="cover", **k)


class Page(QWidget):
    """Título, controles arriba y una cuadrícula con desplazamiento."""

    def __init__(self, title: str, tiles: Tiles, *top, hint: str = "", foot=()):
        super().__init__()
        self.tiles = tiles
        cab = [label(title, "h2"), *top]
        if hint:
            cab.append(label(hint, "soft", True))
        self.setLayout(col(*cab, (scroll(tiles), 1), *foot, gap=9, margins=(12, 12, 4, 10)))


class Library(QWidget):
    task = Signal(str)              # ayudante elegido
    import_asked = Signal()
    record_asked = Signal()
    edit_text = Signal(float)       # texto recién puesto: dónde se ve ya entero, y a escribir

    def __init__(self, doc):
        super().__init__()
        self.doc, self.media = doc, doc.media
        self.samples = Samples()
        self.made = {}
        self.stack = QStackedWidget()
        prop(self.stack, panel="true")
        self.bar, self.group = QWidget(), QButtonGroup(self)
        self.buttons = {}
        for k, (nom, ic) in PAGES.items():
            b = QToolButton()
            b.setText(t(nom))
            b.setProperty("kind", "side")
            b.setIcon(icon(ic, C.soft, C.accent))
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setIconSize(QSize(18, 18))
            b.clicked.connect(lambda _=0, k=k: self.show_page(k))
            self.group.addButton(b)
            self.buttons[k] = b
        self._narrow(False)
        self.bar.setLayout(col(*self.buttons.values(), None, gap=2, margins=(0, 6, 0, 6)))
        self.bar.setMinimumHeight(26 * len(PAGES) + 12)
        lay = QHBoxLayout()
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.bar)
        lay.addWidget(self.stack, 1)
        self.setLayout(lay)
        self.setMinimumWidth(330)
        doc.structure.connect(self._refresh_media)
        self.media.changed.connect(self._media_changed)
        doc.selection.connect(self._mark)
        self.show_page("medios")

    def resizeEvent(self, _):
        """En una pantalla baja, el nombre va al lado del icono: debajo salía cortado y no se leía."""
        chica = self.height() < 44 * len(PAGES) + 12
        if chica != self.small:
            self._narrow(chica)

    def _narrow(self, chica: bool):
        self.small = chica
        for b in self.buttons.values():
            b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon if chica else Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        ancho = max(102 if chica else 78, *(b.sizeHint().width() for b in self.buttons.values()))
        for b in self.buttons.values():
            b.setFixedWidth(ancho)

    def show_page(self, k: str):
        self.buttons[k].setChecked(True)
        if k not in self.made:
            w = getattr(self, "_page_" + k)()
            self.made[k] = w
            self.stack.addWidget(w)
        self.stack.setCurrentWidget(self.made[k])
        self.page = k
        self._mark()

    # ── medios y audio ───────────────────────────────────────────────────
    def _media_page(self, title, kinds, *extra):
        ti = Tiles((104, 60), "medio", plus=True)
        ti.kinds = kinds
        ti.activated.connect(lambda p: self.doc.add_media([p]))
        ti.menu.connect(self._media_menu)
        vacio = label(t("Aquí aparecerán tus archivos. También puedes arrastrarlos desde cualquier carpeta."), "soft", True)
        vacio.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ti.empty = vacio
        w = Page(title, ti, btn(t("Importar archivos"), "import", self.import_asked.emit, "accent"), *extra, vacio)
        self._fill_media(ti)
        return w

    def _page_medios(self):
        return self._media_page(t("Tus archivos"), ("video", "image", "audio"))

    def _page_audio(self):
        ti = Tiles((104, 44), "sonido", plus=True)
        ti.set_items([{"key": k, "label": t(n), "icon": "wave"} for k, (n, _) in presets.SOUNDS.items()])
        ti.activated.connect(self.add_sound)
        ti.clicked.connect(self.try_sound)
        w = self._media_page(t("Música y voz"), ("audio",),
                             btn(t("Grabar mi voz"), "mic", self.record_asked.emit))
        w.layout().addWidget(label(t("Efectos de sonido"), "h3"))
        w.layout().addWidget(label(t("Haz clic para escuchar y pulsa + para ponerlo."), "soft", True))
        w.layout().addWidget(scroll(ti), 1)
        self.sounds = ti
        return w

    def add_sound(self, key: str, at=None, track=None):
        f = presets.sound(key, t(presets.SOUNDS[key][0]))
        self.doc.media.info(f)
        c = self.doc.make(f)
        if c:
            self.doc.add(c, at, track if track and track.kind == "audio" else None)

    def try_sound(self, key: str):
        import sounddevice as sd
        import soundfile as sf
        try:
            x, sr = sf.read(presets.sound(key, t(presets.SOUNDS[key][0])), dtype="float32")
            sd.play(x, sr)
        except Exception as e:      # sin tarjeta de sonido no hay nada que oír
            self.doc.notice.emit(t("No se pudo reproducir: ") + tp(str(e)), True)

    def _fill_media(self, ti):
        usados = {c.path for c in self.doc.project.clips()}
        items = []
        for p in self.doc.project.media:
            i = self.media.info(p)
            if i is not None and i["kind"] not in ti.kinds:
                continue
            d = {"key": p, "label": os.path.basename(p), "tip": p, "used": p in usados}
            if i is None:
                d |= {"icon": "help", "tag": t("No se encuentra")}
            else:
                im = self.media.cover(p) if i["kind"] != "audio" else None
                d |= {"image": im} if im is not None else {"icon": "music" if i["kind"] == "audio" else "film"}
                if i["duration"]:
                    d["tag"] = clock(i["duration"], 0)
            items.append(d)
        ti.set_items(items)
        ti.empty.setVisible(not items)

    def _refresh_media(self):
        for k in ("medios", "audio"):
            if k in self.made:
                self._fill_media(self.made[k].tiles)

    def _media_changed(self, p):
        if p in self.doc.project.media:
            self._refresh_media()

    def _media_menu(self, p, pos):
        m = QMenu(self)
        m.addAction(icon("plus", C.text), t("Añadir a la línea de tiempo"), lambda: self.doc.add_media([p]))
        c = self.doc.one
        if c and c.path:
            m.addAction(icon("reset", C.text), t("Cambiar el clip elegido por este"), lambda: self.doc.replace(c, p))
        m.addAction(icon("folder", C.text), t("Abrir su carpeta"), lambda: open_folder(p))
        m.addSeparator()
        q = m.addAction(icon("trash", C.text), t("Quitar de la lista"), lambda: self._forget(p))
        q.setEnabled(p not in {c.path for c in self.doc.project.clips()})
        m.exec(pos)

    def _forget(self, p):
        self.doc.project.media.remove(p)
        self.doc.commit(True)

    # ── texto ────────────────────────────────────────────────────────────
    def _page_texto(self):
        ti = Tiles((104, 60), "texto")

        def foto(k):
            def f(u):
                c = text_clip(k)
                c.start, c.dur, c.x, c.y = 0.0, max(c.dur, 2.6), 0.0, 0.0
                c.size = min(c.size * 1.5, .5 if k == "contador" else .26)
                c.anim_out, c.keys = "", {}
                q = max(len(x) for x in c.text.split("\n")) or 1
                c.size = min(c.size, 2.1 / q, .8 / (c.text.count("\n") + 1))
                return self.samples.shot([c], 2.2 if u < 0 else u * 1.8, (264, 148), None if u >= 0 else ("t", k),
                                         "#263447")
            return f
        ti.set_items([{"key": k, "label": t(v[0]), "image": foto(k)} for k, v in presets.TEXTS.items()])
        ti.clicked.connect(self.add_text)
        pie = (btn(t("Subtítulos"), "sub", lambda: self.task.emit("subtitulos"), tip=t("Crear subtítulos automáticos")),
               btn(t("Abrir .srt"), "import", lambda: self.task.emit("srt"), tip=t("Abrir subtítulos (.srt)")))
        return Page(t("Texto"), ti, hint=t("Haz clic en un estilo y escribe tu texto."),
                    foot=(row(*pie),) if max(x.sizeHint().width() for x in pie) <= 126 else pie)      # si no caben juntos, uno debajo del otro

    def add_text(self, key: str, at=None, track=None):
        c, P, comp = text_clip(key), self.doc.project, self.samples.comp
        comp.wide = wide(P)
        libre = max(0.0, .47 - comp.geometry(c, 0, P.width, P.height)[0] / P.width / 2)
        c.x = min(libre, max(-libre, c.x))      # que quepa entero también en un lienzo estrecho
        self.doc.add(c, at, track if track and track.kind == "video" else None)
        # El cursor va a donde ya se ve (al principio aún está entrando) y el teclado al cuadro de texto:
        # si no, al escribir se disparaban los atajos (S corta, M pone marcas).
        self.edit_text.emit(c.start + (c.dur / 2 if c.keys else min(c.anim_in_dur, c.dur / 2) if c.anim_in else 0))

    # ── transiciones ─────────────────────────────────────────────────────
    def _page_transicion(self):
        ti = Tiles((104, 58), "transicion", plus=False)

        def foto(k):
            def f(u):
                b = self.samples.still(B, start=2.0, trans=k, trans_dur=1.0)
                return self.samples.shot([self.samples.still(A, start=0.0), b], 1.5 + ((.3 if k in ("negro", "blanco") else .5) if u < 0 else u * .999),
                                         key=("tr", k) if u < 0 else None)
            return f
        items, cat = [], None
        for k, (nom, _, c) in fx.TRANSITIONS.items():
            if not k:
                continue
            if c != cat:
                cat = c
                items.append({"head": t(c)})
            items.append({"key": k, "label": t(nom), "image": foto(k)})
        ti.set_items(items)
        ti.clicked.connect(self.doc.transition)
        self.trans_all = btn(t("En todos"), "trans", self._all_trans, tip=t("Poner la elegida en todos los cortes"))
        return Page(t("Transiciones"), ti,
                    hint=t("Haz clic para ponerla en el corte más cercano al cursor, o arrástrala entre dos clips."),
                    foot=(row(self.trans_all, btn(t("Quitar todas"), "close", lambda: self.doc.all_transitions(""), "ghost", t("Quitar todas las transiciones"))),))

    def _all_trans(self):
        k = self.made["transicion"].tiles.sel
        if not k:
            return self.doc.notice.emit(t("Elige primero una transición de la lista."), True)
        self.doc.all_transitions(k)

    # ── filtros, efectos y animaciones ───────────────────────────────────
    def _apply(self, prop: str, key: str, clip=None):
        cs = [clip] if clip is not None else [c for c in self.doc.target() if c.visual]
        if not cs:
            return self.doc.notice.emit(t("Elige primero un clip en la línea de tiempo."), True)
        if prop in ("filter", "effect"):
            cs = [c for c in cs if c.kind in ("video", "image")]
            if not cs and clip is None:     # lo elegido es un texto: va al video que hay debajo
                m = self.doc.project.main.at(self.doc.t)
                cs = [m] if m and m.kind in ("video", "image") else []
            if not cs:
                return self.doc.notice.emit(t("Los filtros y efectos son para videos y fotos."), True)
        extra = {}
        if prop == "effect" and key and not cs[0].effect_amount:
            extra["effect_amount"] = .6
        if not self.doc.clips():
            self.doc.select(cs)
        self.doc.set({prop: key, **extra}, cs)
        self._mark()

    def _look_page(self, title, prop, names, drag, hint, move=False):
        ti = Tiles((104, 58), drag)

        def foto(k):
            def f(u):
                c = self.samples.still(start=0.0, **{prop: k})
                return self.samples.shot([c], .5 if u < 0 else u * 2, key=(prop, k) if u < 0 or not move else None)
            return f
        ti.set_items([{"key": k, "label": t(n), "image": foto(k)} for k, n in names.items()])
        ti.clicked.connect(lambda k: self._apply(prop, k))
        ti.prop = prop
        return Page(title, ti, hint=hint)

    def _page_filtro(self):
        return self._look_page(t("Filtros de color"), "filter", looks.FILTERS, "filtro",
                               t("Un clic y cambia el color del clip elegido. La fuerza se ajusta a la derecha."))

    def _page_efecto(self):
        return self._look_page(t("Efectos"), "effect", looks.EFFECTS, "efecto",
                               t("Pasa el ratón por encima para verlo en movimiento."), True)

    def _page_animacion(self):
        ti = Tiles((104, 58), "animacion")

        def foto(prop, k):
            def f(u):
                c = self.samples.still(start=0.0, scale=.72, **{prop: k})
                c.anim_in_dur = c.anim_out_dur = .9
                return self.samples.shot([c], 1.0 if u < 0 or not k else u * (2 if prop == "anim_loop" else 1.1)
                                         + (.9 if prop == "anim_out" else 0), key=("an", prop) if u < 0 else None)
            return f

        def llena(prop):
            nombres = fx.LOOPS if prop == "anim_loop" else fx.ANIMS
            ti.prop = prop
            ti.set_items([{"key": f"{prop}|{k}", "label": t(v[0]), "image": foto(prop, k)} for k, v in nombres.items()
                          if k not in fx.TEXT_ONLY])
            self._mark()
        seg = Segment({"anim_in": t("Entrada"), "anim_out": t("Salida"), "anim_loop": t("Todo el rato")}, "anim_in", llena)
        ti.clicked.connect(lambda k: self._apply(*k.split("|")))
        pag = Page(t("Animaciones"), ti, seg, hint=t("Pasa el ratón por encima para ver cómo se mueve."))
        self.made["animacion"] = pag
        llena("anim_in")
        return pag

    def _page_forma(self):
        ti = Tiles((104, 64), "forma")

        def foto(k):
            c = shape_clip(k)
            c.start, c.x, c.y = 0.0, 0.0, 0.0
            if k in ("pixel", "blur", "spot", "lens"):
                P = Project.new()
                P.tracks = [Track(kind="video", clips=[c]), Track(kind="video", main=True, clips=[self.samples.still(start=0.0)])]
                return self.samples.comp.render(P, .5, (208, 128))
            return self.samples.shot([c], .5, (208, 128), bg="#263447")
        ti.set_items([{"key": k, "label": t(n), "image": foto(k)} for k, n in SHAPES.items()])
        ti.clicked.connect(self.add_shape)
        return Page(t("Formas y zonas"), ti, hint=t("Señala algo con una flecha, o tapa una cara o una matrícula con "
                                                    "«Pixelar zona»."))

    def add_shape(self, key: str, at=None, track=None):
        self.doc.add(shape_clip(key), at, track if track and track.kind == "video" else None)

    # ── ayudantes ────────────────────────────────────────────────────────
    def _page_ia(self):
        from studio.tasks import CARDS
        w = QWidget()
        cajas = []
        self.cards = {}
        for grupo, tarjetas in CARDS:
            cajas.append(label(t(grupo), "h3"))
            for k, ic, nom, desc in tarjetas:
                c = Card(k, ic, t(nom), t(desc))
                c.clicked.connect(self.task)
                self.cards[k] = c
                cajas.append(c)
        w.setLayout(col(*cajas, None, gap=8, margins=(0, 0, 8, 0)))
        pag = QWidget()
        pag.setLayout(col(label(t("Ayudantes"), "h2"),
                          label(t("Hacen solos el trabajo pesado sobre el clip elegido."), "soft", True),
                          (scroll(w), 1), gap=9, margins=(12, 12, 4, 10)))
        return pag

    def set_card(self, key: str, tag: str):
        if "ia" in self.made and key in self.cards:
            self.cards[key].tag.setText(tag)
            self.cards[key].tag.setVisible(bool(tag))

    def _mark(self):
        """Señala en la cuadrícula lo que ya tiene puesto el clip elegido."""
        w = self.made.get(self.page)
        c = self.doc.one
        if self.page in ("filtro", "efecto") and w:
            w.tiles.select(getattr(c, w.tiles.prop) if c else None)
        elif self.page == "animacion" and w:
            w.tiles.select(f"{w.tiles.prop}|{getattr(c, w.tiles.prop)}" if c else None)
        elif self.page == "transicion" and w:
            w.tiles.select(c.trans or w.tiles.sel if c else w.tiles.sel)

    def close_all(self):
        self.samples.pool.close()


class Card(QFrame):
    clicked = Signal(str)

    def __init__(self, key: str, ic: str, title: str, text: str, big: bool = False):
        super().__init__()
        self.key = key
        prop(self, card="true", hot="true")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAccessibleName(title)
        i = QLabel()
        i.setPixmap(icon(ic, C.accent).pixmap(*(40, 40) if big else (24, 24)))
        nom = label(title, "h2" if big else "", not big)
        if not big:
            nom.setStyleSheet("font-weight:600;")
        self.tag = label("", "soft")
        self.tag.setStyleSheet(f"color:{C.gold}; font-size:11px;")
        self.tag.hide()
        self.setLayout(row(i, (box(col(nom, label(text, "soft", True), self.tag, gap=2)), 1),
                           gap=18 if big else 12, margins=(20, 16, 16, 16) if big else (12, 10, 10, 10)))

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit(self.key)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit(self.key)
        else:
            super().keyPressEvent(e)


def text_clip(key: str) -> Clip:
    nom, texto, props = presets.TEXTS.get(key, presets.TEXTS["titulo"])
    c = Clip(kind="text", text=t(texto), name=t(nom), dur=4.0)
    for k, v in props.items():
        setattr(c, k, {a: [list(x) for x in b] for a, b in v.items()} if k == "keys" else v)
    return c


def shape_clip(key: str) -> Clip:
    c = Clip(kind="shape", shape=key, name=t(SHAPES.get(key, "Forma")), dur=4.0, color="#2bd4d9")
    c.w, c.h = {"line": (.8, .02), "arrow": (.5, .22), "progress": (1.2, .04), "frame": (1.2, .7),
                "bubble": (.7, .42), "rect": (.6, .4)}.get(key, (.45, .45))
    if key == "progress":
        c.y = .42
    return c
