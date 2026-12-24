"""
Panel de propiedades: lo que se puede cambiar del clip elegido.

Cada página se construye una sola vez (la primera que hace falta) y después
solo se refrescan sus valores: elegir otro clip no crea controles nuevos.
"""

import contextlib

from PySide6.QtCore import QLocale, Qt, QTimer, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QPlainTextEdit, QStackedWidget, QWidget

from core.i18n import t
from studio.compositor import AREA, BLENDS, SHAPES
from studio.fonts import families, load_fonts
from studio.fx import ANIMS, LOOPS, TEXT_ONLY, TRANSITIONS
from studio.looks import EFFECTS, FILTERS
from studio.model import FORMATS, Clip
from studio.presets import home
from studio.style import C, ColorBtn, Combo, Section, Segment, Slider, Toggle, btn, clock, col, icon, label, ltr, plain, row, scroll

EASE_NAMES = {"suave": "Suave", "lineal": "Constante", "entrada": "Arranca despacio", "salida": "Frena al llegar",
              "salto": "De golpe"}
TABS = {
    "video": {"imagen": "Imagen", "color": "Color", "sonido": "Sonido", "animar": "Animar", "ritmo": "Velocidad"},
    "image": {"imagen": "Imagen", "color": "Color", "animar": "Animar"},
    "audio": {"sonido": "Sonido", "ritmo": "Velocidad"},
    "text": {"texto": "Texto", "animar": "Animar", "lugar": "Posición"},
    "shape": {"forma": "Forma", "animar": "Animar", "lugar": "Posición"},
}
LOOK = ("filter", "filter_amount", "brightness", "contrast", "saturation", "temperature", "tint", "shadows",
        "highlights", "sharpen", "blur", "vignette", "grain", "effect", "effect_amount")
PLACE = ("x", "y", "scale", "rotation", "opacity")
STYLE = ("font", "size", "color", "color2", "bold", "italic", "align", "line_gap", "letter_gap", "wrap", "stroke",
         "stroke_color", "shadow", "box_color", "box_pad", "box_radius", "word_color", "x", "y", "scale", "rotation",
         "opacity", "anim_in", "anim_in_dur", "anim_out", "anim_out_dur", "anim_loop", "anim_loop_speed")
_NEW = Clip()


class Inspector(QWidget):
    ask = Signal(str)               # tarea larga sobre el clip elegido: limpiar, silencios, fondo…

    def __init__(self, doc, stage):
        super().__init__()
        self.doc, self.stage = doc, stage
        self.pages, self.links, self.keys, self.tab = {}, {}, {}, {}
        self.title = label("", "h2")
        self.info = label("", "soft", True)
        self.tabs = QStackedWidget()
        self.tabs.setFixedHeight(40)
        self.body = QStackedWidget()
        self.setLayout(col(col(self.title, self.info, gap=1, margins=(14, 12, 12, 0)),
                           row(self.tabs, margins=(6, 0, 6, 0)), (self.body, 1), gap=6))
        self.strip = {}
        for k, v in TABS.items():
            s = Segment(v, next(iter(v)), lambda tab, k=k: self._go(k, tab))
            for b in s.b.values():
                b.setStyleSheet("padding:5px 1px;")      # cinco pestañas: en algunos idiomas caben justas
            self.strip[k] = s
            self.tabs.addWidget(s)
        self.now = ""
        self.later = QTimer(self, singleShot=True, interval=0)
        self.later.timeout.connect(self.refresh)
        doc.selection.connect(self.later.start)
        doc.changed.connect(self.later.start)
        doc.structure.connect(self.later.start)
        doc.moved.connect(lambda _: self.isVisible() and self.now and any(
            c.keys for c in doc.clips()) and self.later.start())
        self.refresh()

    # ── páginas ──────────────────────────────────────────────────────────
    def _go(self, kind: str, tab: str):
        self.tab[kind] = tab
        self.refresh()

    def show_tab(self, tab: str):
        c = self.doc.one
        if c and tab in TABS[c.kind]:
            self.strip[c.kind].set(tab)
            self._go(c.kind, tab)

    def refresh(self):
        c = self.doc.one
        n = len(self.doc.clips())
        if c is None:
            name = "proyecto"
            self.title.setText(t("Proyecto"))
            self.info.setText(t("Elige un clip para ver sus opciones."))
            self.tabs.hide()
        else:
            tab = self.tab.setdefault(c.kind, next(iter(TABS[c.kind])))
            # «Animar» y «Posición» son iguales para texto y forma salvo las opciones de texto.
            name = f"{tab}_{c.kind}" if tab in ("animar", "imagen") else tab
            self.title.setText(self.title.fontMetrics().elidedText(
                c.text.replace("\n", " ") if c.kind == "text" else c.name or t(SHAPES.get(c.shape, "Clip")),
                Qt.TextElideMode.ElideMiddle, max(120, self.width() - 34)))
            self.info.setText(t("{n} clips elegidos: el cambio va a todos").format(n=n) if n > 1 else
                              t("Dura {d}").format(d=clock(c.dur, 1)))
            self.tabs.setCurrentWidget(self.strip[c.kind])
            self.tabs.setVisible(len(TABS[c.kind]) > 1)
        if name not in self.pages:
            self.links[name], self.keys[name] = [], []
            self.now = name
            w = QWidget()
            w.setLayout(col(*getattr(self, "_" + name.split("_")[0])(c), None, gap=10, margins=(14, 4, 14, 16)))
            self.pages[name] = scroll(w)
            self.body.addWidget(self.pages[name])
        self.now = name
        self.body.setCurrentWidget(self.pages[name])
        for f in self.links[name]:
            f(c)
        for b, prop in self.keys[name]:
            self._paint_key(b, prop, c)

    # ── piezas ───────────────────────────────────────────────────────────
    def targets(self, prop: str = ""):
        """Los clips elegidos a los que les sirve; en subtítulos, el aspecto va a todos."""
        c = self.doc.one
        if not c:
            return []
        if c.subtitle and prop in STYLE and self.all_subs:
            return [x for x in self.doc.project.clips() if x.subtitle]
        sirve = {"text": ("text",), "audio": ("audio", "video"), "shape": ("shape",)}.get(c.kind, ("video", "image"))
        if c.kind == "video" and prop in ("volume", "pan", "fade_in", "fade_out", "voice", "muted"):
            sirve = ("video", "audio")
        elif prop in PLACE or prop.startswith("anim_"):
            sirve = ("video", "image", "text", "shape")
        return [x for x in self.doc.clips() if x.kind in sirve]

    all_subs = True

    def _set(self, prop: str, v, commit: bool = True):
        self.doc.set({prop: v}, self.targets(prop), commit)

    def _read(self, c, prop: str):
        return c.value(prop, self.doc.t - c.start) if c.keys.get(prop) else getattr(c, prop)

    def slider(self, prop: str, name: str, lo, hi, unit="", k=1.0, dec=0, key=False, curve=1.0, tip="", show=None):
        extra = None
        if key:
            extra = btn("", "key", lambda: self.doc.key(prop), "ghost", t("Marcar este valor aquí (fotograma clave)"), size=14)
            extra.setFixedSize(24, 24)
            self.keys[self.now].append((extra, prop))
        s = Slider(name, lo, hi, getattr(_NEW, prop), unit, k, dec, getattr(_NEW, prop), extra, curve, tip)
        s.changed.connect(lambda v: self._set(prop, v, False))
        s.done.connect(self.doc.commit)

        def ver(c):
            if c:
                s.set(self._read(c, prop))
                if prop == "y":
                    s.default = home(c)
        self.links[self.now].append(ver)
        self._when(s, show)
        return s

    def _when(self, w, show):
        if show:
            self.links[self.now].append(lambda c: w.setVisible(bool(c and show(c))))

    def combo(self, prop: str, name: str, options: dict, show=None, after=None):
        q = Combo(options, on=lambda v: (self._set(prop, v), after and after(v)))
        q.setAccessibleName(name)
        self.links[self.now].append(lambda c: c and q.set(getattr(c, prop)))
        w = _line(name, q, 1)
        self._when(w, show)
        return w

    def toggle(self, prop: str, name: str, tip="", inverse=False, show=None):
        q = Toggle(on=lambda v: self._set(prop, v != inverse), tip=name)
        self.links[self.now].append(lambda c: c and q.set(getattr(c, prop) != inverse))
        w = _line(name, q)
        w.setToolTip(plain(tip))
        self._when(w, show)
        return w

    def color(self, prop: str, name: str, none="", show=None):
        q = ColorBtn(on=lambda v: self._set(prop, v), none=none)
        q.setAccessibleName(name)
        self.links[self.now].append(lambda c: c and q.set(getattr(c, prop)))
        w = _line(name, q)
        self._when(w, show)
        return w

    def task(self, text: str, ic: str, name: str, tip: str = ""):
        return btn(text, ic, lambda: self.ask.emit(name), tip=tip)

    def _reset(self, props):
        return btn("", "reset", lambda: self._to_new(props), "ghost", t("Volver a como estaba al principio"), size=14)

    def _to_new(self, props):
        for p in props:
            for c in self.doc.free(self.targets(p)):
                c.keys.pop(p, None)
                v = home(c) if p == "y" else getattr(_NEW, p)
                setattr(c, p, list(v) if isinstance(v, list) else v)
        self.doc.commit()

    def _paint_key(self, b, prop, c):
        ks = c.keys.get(prop) if c else None
        aqui = ks and any(abs(k[0] - (self.doc.t - c.start)) <= .02 for k in ks)
        estado = "key_on" if aqui else "key"
        color = C.gold if ks else C.faint
        if b.property("st") != (estado, color):
            b.setProperty("st", (estado, color))
            b.setIcon(icon(estado, color))

    # ── proyecto ─────────────────────────────────────────────────────────
    def _proyecto(self, _):
        P = self.doc.project
        fmt = Segment({k: k for k in FORMATS}, on=lambda k: self.doc.format(*FORMATS[k]))
        for b in fmt.b.values():
            b.setStyleSheet("padding:5px 2px;")
        fps = Combo({"24": "24 · cine", "25": "25", "30": "30 · normal", "50": "50", "60": "60 · muy fluido"}, on=self._fps)
        fondo = ColorBtn(P.background, lambda v: (setattr(self.doc.project, "background", v), self.doc.commit()))
        datos = label("", "soft", True)

        def ver(_c):
            P = self.doc.project
            fmt.set(next((k for k, v in FORMATS.items() if v[0] * P.height == v[1] * P.width), ""))
            fps.set(str(round(P.fps)))
            fondo.set(P.background)
            n = sum(1 for _ in P.clips())
            datos.setText(t("{n} clips · dura {d} · {w}×{h}").format(n=n, d=clock(P.duration), w=P.width, h=P.height))
        self.links["proyecto"].append(ver)
        pistas = [("import", t("Arrastra tus videos, fotos y música a la ventana.")),
                  ("split", t("S divide el clip donde está el cursor.")),
                  ("trash", t("Supr borra lo elegido y junta lo que queda.")),
                  ("trans", t("Pulsa el cuadrito entre dos clips para poner una transición.")),
                  ("text", t("Doble clic en un texto del visor para cambiarlo."))]
        ayuda = []
        for ic, x in pistas:
            q = label("")
            q.setPixmap(icon(ic, C.accent).pixmap(18, 18))
            q.setFixedWidth(24)
            ayuda.append(row(q, (label(x, "soft", True), 1)))
        return [Section(t("Formato del video"), fmt, _line(t("Fotogramas/s"), fps, 1),
                        _line(t("Color de fondo"), fondo), datos),
                Section(t("Lo básico en un minuto"), *ayuda)]

    def _fps(self, v):
        self.doc.project.fps = float(v)
        self.doc.commit(True)

    # ── imagen ───────────────────────────────────────────────────────────
    def _place(self):
        return [self.slider("scale", t("Tamaño"), .05, 5, " %", 100, key=True, curve=2),
                self.slider("x", t("Horizontal"), -1, 1, " %", 100, 1, key=True),
                self.slider("y", t("Vertical"), -1, 1, " %", 100, 1, key=True),
                self.slider("rotation", t("Giro"), -180, 180, "°", key=True),
                self.slider("opacity", t("Opacidad"), 0, 1, " %", 100, key=True)]

    def _imagen(self, c):
        fit = Segment({"contain": "Entero", "cover": "Llenar", "blur": "Fondo borroso"}, on=lambda v: self._set("fit", v))
        self.links[self.now].append(lambda c: c and fit.set(c.fit))
        giros = row(btn(t("Voltear"), "flip", lambda: self._flip("flip_h"), tip=t("Como en un espejo")),
                    btn("", "flip", lambda: self._flip("flip_v"), tip=t("Voltear de arriba abajo")),
                    btn("", "rotate", self._turn, tip=t("Girar 90 grados")),
                    btn("", "fit", lambda: self._to_new(("x", "y")), tip=t("Centrar")), None)
        lados = []
        for i, n in enumerate((t("Izquierda"), t("Arriba"), t("Derecha"), t("Abajo"))):
            s = Slider(n, 0, .49, 0, " %", 100, 1, 0)
            s.changed.connect(lambda v, i=i: self._crop(i, v))
            s.done.connect(self.doc.commit)
            self.links[self.now].append(lambda c, s=s, i=i: c and s.set(c.crop[i]))
            lados.append(s)
        croma = Toggle(on=self._chroma_on, tip=t("Quitar un color (pantalla verde)"))
        self.links[self.now].append(lambda c: c and croma.set(c.chroma))
        gotas = btn(t("Elegir en el video"), "color", self._pick, tip=t("Pulsa y luego toca el color que sobra en el visor"))
        self._when(gotas, lambda c: c.chroma)
        quitar = [_line(t("Quitar un color (pantalla verde)"), croma), gotas,
                  self.color("chroma_color", t("Color que se quita"), show=lambda c: c.chroma),
                  self.slider("chroma_sim", t("Cuánto se quita"), .01, .6, " %", 100, show=lambda c: c.chroma),
                  self.slider("chroma_smooth", t("Bordes suaves"), 0, .5, " %", 100, show=lambda c: c.chroma),
                  self.task(t("Quitar el fondo con IA"), "person", "fondo",
                            t("Recorta a la persona sin pantalla verde. Necesita el módulo de IA.")),
                  self.task(t("Volver a mostrar el fondo"), "reset", "fondo_no")]
        self._when(quitar[-1], lambda c: bool(c.mask))
        self._when(quitar[-2], lambda c: not c.mask)
        return [Section(t("Tamaño y posición"), fit, *self._place(), giros, extra=self._reset((*PLACE, "fit", "flip_h", "flip_v"))),
                Section(t("Fondo"), *quitar, opened=False),
                Section(t("Recorte"), *lados, opened=False, extra=self._reset(("crop",))),
                Section(t("Bordes y mezcla"),
                        self.slider("radius", t("Esquinas redondas"), 0, .5, " %", 200),
                        self.combo("blend", t("Mezcla"), {k: v[0] for k, v in BLENDS.items()}), opened=False),
                row(self.task(t("Cambiar el archivo"), "file", "reemplazar", t("Pone otro archivo y conserva los ajustes")), None)]

    def _lugar(self, _):
        return [Section(t("Tamaño y posición"), *self._place(), extra=self._reset(PLACE))]

    def _flip(self, prop):
        c = self.doc.one
        if c:
            self._set(prop, not getattr(c, prop))

    def _turn(self):
        c = self.doc.one
        if c:
            self._set("rotation", (self._read(c, "rotation") + 90 + 180) % 360 - 180)

    def _crop(self, i, v):
        for c in self.doc.free(self.targets("crop")):
            c.crop[i] = v
        self.doc.touch()

    def _chroma_on(self, v):
        self._set("chroma", v)

    def _pick(self):
        """Cuentagotas: mientras se elige, el visor enseña el color que hay que quitar (`Window._sync`)."""
        cs = self.targets("chroma")
        self.stage.pick_color(lambda color: color and self.doc.set({"chroma": True, "chroma_color": color}, cs))

    # ── color ────────────────────────────────────────────────────────────
    def _color(self, _):
        def s(prop, name, lo=-1):
            return self.slider(prop, name, lo, 1, "", 100)
        return [Section(t("Filtro"), self.combo("filter", t("Filtro"), FILTERS),
                        self.slider("filter_amount", t("Fuerza"), 0, 1, " %", 100, show=lambda c: bool(c.filter))),
                Section(t("Luz"), s("brightness", t("Brillo")), s("contrast", t("Contraste")),
                        s("highlights", t("Luces")), s("shadows", t("Sombras")),
                        extra=self._reset(("brightness", "contrast", "highlights", "shadows"))),
                Section(t("Color"), s("saturation", t("Saturación")), s("temperature", t("Temperatura")), s("tint", t("Tinte")),
                        extra=self._reset(("saturation", "temperature", "tint"))),
                Section(t("Detalle"), s("sharpen", t("Nitidez"), 0), s("blur", t("Desenfoque"), 0),
                        s("vignette", t("Viñeta"), 0), s("grain", t("Grano"), 0), opened=False,
                        extra=self._reset(("sharpen", "blur", "vignette", "grain"))),
                Section(t("Efecto"), self.combo("effect", t("Efecto"), EFFECTS),
                        self.slider("effect_amount", t("Fuerza"), 0, 1, " %", 100, show=lambda c: bool(c.effect))),
                btn(t("Poner este aspecto a todos los clips"), "copy", self._look_all,
                    tip=t("Copia filtro, luz, color y efecto a los demás videos y fotos"))]

    def _look_all(self):
        c = self.doc.one
        if c:
            self.doc.set({k: getattr(c, k) for k in LOOK}, [x for x in self.doc.project.clips() if x.kind in ("video", "image")])
            self.doc.notice.emit(t("Aspecto copiado a todos los clips."), False)

    # ── sonido ───────────────────────────────────────────────────────────
    def _sonido(self, _):
        sin = label(t("Este clip no tiene sonido."), "soft", True)
        self.links[self.now].append(lambda c: sin.setVisible(bool(c and not c.has_audio)))
        original = self.task(t("Volver al sonido original"), "reset", "limpiar_no")
        self._when(original, lambda c: bool(c.sound))
        voz = Section(t("Voz"),
                      self.toggle("voice", t("Voz clara al instante"), t("Quita zumbido y ruido suave mientras se reproduce")),
                      self.task(t("Limpiar la voz con IA"), "mic", "limpiar",
                                t("Quita ruido, eco y respiraciones. Tarda, pero suena mucho mejor.")),
                      original,
                      self.task(t("Cortar los silencios"), "silence", "silencios", t("Quita las pausas y junta lo que queda")))
        musica = Section(t("Música"), self.task(t("Bajar la música cuando se habla"), "wave", "bajar",
                                                t("Busca dónde hay voz y baja este sonido en esos momentos")),
                         self.task(t("Ajustar la duración con ritmo"), "music", "ajustar",
                                   t("Alarga o acorta la canción sin que se note el corte")))
        self._when(musica, lambda c: c.kind == "audio")
        separar = self.task(t("Separar el sonido del video"), "unlock", "separar", t("Pone el sonido en su propia pista"))
        self._when(separar, lambda c: c.kind == "video" and c.has_audio and not c.muted)
        return [sin, Section(t("Volumen"), self.slider("volume", t("Volumen"), 0, 3, " %", 100, key=True, curve=1.6),
                             self.toggle("muted", t("Con sonido"), inverse=True),
                             self.slider("fade_in", t("Entra poco a poco"), 0, 10, " s", 1, 1, curve=1.6),
                             self.slider("fade_out", t("Se va poco a poco"), 0, 10, " s", 1, 1, curve=1.6),
                             self.slider("pan", t("Izquierda o derecha"), -1, 1, "", 100),
                             extra=self._reset(("volume", "muted", "fade_in", "fade_out", "pan"))),
                voz, musica, separar]

    # ── velocidad ────────────────────────────────────────────────────────
    def _ritmo(self, _):
        s = Slider(t("Velocidad"), .1, 16, 1, "×", 1, 2, 1, curve=2.6)
        dura = label("", "soft")
        s.changed.connect(lambda v: self.doc.one and dura.setText(
            t("Durará {d}").format(d=clock(self.doc.one.dur * self.doc.one.speed / v, 1))))
        s.done.connect(lambda: self._speed(s.get()))

        def ver(c):
            if c:
                s.set(c.speed)
                dura.setText(t("Dura {d}").format(d=clock(c.dur, 1)))
        self.links[self.now].append(ver)
        rapido = row(*[btn(QLocale().toString(float(v), "g", 3) + "×", "", lambda v=v: self._speed(v))
                       for v in (.25, .5, 1, 1.5, 2, 4)], gap=4)
        for i in range(rapido.count()):
            rapido.itemAt(i).widget().setStyleSheet("padding:6px 2px;")
        reves = self.toggle("reverse", t("Al revés"), t("Se ve hacia atrás y sin sonido"), show=lambda c: c.kind == "video")
        foto = self.task(t("Congelar este instante"), "camera", "congelar", t("Mete una foto de 2 segundos de lo que se ve"))
        self._when(foto, lambda c: c.kind == "video")
        return [Section(t("Velocidad"), s, rapido, dura,
                        label(t("La voz conserva su tono al cambiar la velocidad."), "soft", True)), reves, foto]

    def _speed(self, v):
        cs = [c for c in self.doc.free(self.targets("speed")) if abs(c.speed - v) > 1e-3]
        if cs:
            self.doc.speed(cs, v)

    # ── animación ────────────────────────────────────────────────────────
    def _animar(self, c):
        es_texto = c.kind == "text"
        an = {k: v[0] for k, v in ANIMS.items() if es_texto or k not in TEXT_ONLY}
        dt = Slider(t("Duración"), .1, 3, .8, " s", 1, 1, .8)
        dt.changed.connect(lambda v: self._trans(v))
        dt.done.connect(self.doc.commit)
        tr = Combo({k: v[0] for k, v in TRANSITIONS.items()}, on=lambda v: self.doc.transition(v, self.doc.one))
        todas = btn(t("Poner en todos los cortes"), "copy", lambda: self.doc.all_transitions(tr.get()))
        sec = Section(t("Transición con el clip anterior"), tr, dt, todas)

        def ver(c):
            pista = self.doc.project.track_of(c) if c else None
            si = bool(pista and pista.prev(c))
            sec.setVisible(si)
            if si:
                tr.set(c.trans)
                dt.set(c.trans_dur)
                dt.setVisible(bool(c.trans))
        self.links[self.now].append(ver)
        ritmo = Combo(EASE_NAMES, on=self._ease)
        cuantas = label("", "soft", True)

        def marcas(c):
            ts = self._times(c) if c else []
            cuantas.setText(t("Marcas puestas: {n}").format(n=len(ts)) if ts else
                            t("1. Pon el cursor donde empieza y pulsa «Marcar aquí».\n2. Mueve el cursor y cambia el tamaño "
                              "o la posición en el visor.\nSe anima solo entre las dos marcas."))
            ritmo.setVisible(len(ts) > 1)
            for b in (ant, sig, borra):
                b.setEnabled(bool(ts))
            if ts:
                ritmo.set(next(iter(c.keys.values()))[-1][2])
        ant = btn("", "prev", lambda: self._jump(-1), tip=t("Marca anterior"))
        sig = btn("", "next", lambda: self._jump(1), tip=t("Marca siguiente"))
        borra = btn("", "trash", self._no_keys, tip=t("Quitar todas las marcas"))
        self.links[self.now].append(marcas)
        return [sec,
                Section(t("Entrada"), self.combo("anim_in", t("Cómo entra"), an),
                        self.slider("anim_in_dur", t("Duración"), .1, 4, " s", 1, 1, show=lambda c: bool(c.anim_in))),
                Section(t("Salida"), self.combo("anim_out", t("Cómo se va"), an),
                        self.slider("anim_out_dur", t("Duración"), .1, 4, " s", 1, 1, show=lambda c: bool(c.anim_out))),
                Section(t("Mientras se ve"), self.combo("anim_loop", t("Movimiento"), {k: v[0] for k, v in LOOPS.items()}),
                        self.slider("anim_loop_speed", t("Rapidez"), .1, 5, "×", 1, 1, curve=1.8, show=lambda c: bool(c.anim_loop))),
                Section(t("Movimiento propio"), cuantas,
                        row(btn(t("Marcar aquí"), "key_on", self._mark, tip=t("Guarda posición, tamaño, giro y opacidad en este instante")),
                            ant, sig, borra, None), ritmo)]

    def _trans(self, v):
        c = self.doc.one
        ant = self.doc.project.track_of(c).prev(c) if c and self.doc.free([c]) else None
        if ant:
            c.trans_dur = min(v, c.dur, ant.dur)
            self.doc.touch()

    @staticmethod
    def _times(c):
        return sorted({round(k[0], 2) for p, ks in c.keys.items() if p in PLACE for k in ks})

    def _mark(self):
        c = self.doc.one
        if not c or not self.doc.free([c]):
            return
        rel = self.doc.t - c.start
        if not -.02 <= rel <= c.dur + .02:
            return self.doc.notice.emit(t("Pon el cursor encima del clip para marcar el movimiento."), True)
        for p in PLACE:
            c.add_key(p, rel)
        self.doc.commit()

    def _jump(self, d):
        c = self.doc.one
        ts = [c.start + x for x in self._times(c)] if c else []
        ts = [x for x in ts if (x - self.doc.t) * d > .015]
        if ts:
            self.goto((min if d > 0 else max)(ts))

    goto = staticmethod(lambda s: None)       # lo conecta app.py con el reproductor

    def _no_keys(self):
        for c in self.doc.free(self.targets("x")):
            for p in PLACE:
                if c.keys.get(p):
                    v = c.value(p, self.doc.t - c.start)
                    c.keys.pop(p)
                    setattr(c, p, v)
        self.doc.commit()

    def _ease(self, how):
        c = self.doc.one
        for p, ks in (c.keys.items() if c and self.doc.free([c]) else ()):
            if p in PLACE:
                for k in ks:
                    k[2] = how
        self.doc.commit()

    # ── texto ────────────────────────────────────────────────────────────
    def _texto(self, _):
        self.edit = q = _Text()
        q.setFixedHeight(92)
        q.setPlaceholderText(t("Escribe aquí"))
        q.setAccessibleName(t("Texto"))
        guarda = QTimer(q, singleShot=True, interval=700)
        guarda.timeout.connect(self.doc.commit)
        quien = [None]

        def ya():
            """Lo escrito cuenta desde ya: si no, Deshacer se llevaba el texto entero."""
            if guarda.isActive():
                guarda.stop()
                self.doc.commit()
        self.doc.flush.connect(ya)

        def escribe():
            c = self.doc.one
            if c and c.kind == "text" and c.id == quien[0] and q.toPlainText() != c.text:
                set_text(c, q.toPlainText())
                self.doc.touch()
                guarda.start()

        def ver(c):
            q.setReadOnly(bool(c) and self.doc.locked(c))
            if c and c.kind == "text" and (c.id != quien[0] or q.toPlainText() != c.text):
                if c.id != quien[0]:
                    ya()
                quien[0] = c.id
                q.blockSignals(True)
                q.setPlainText(c.text)
                q.blockSignals(False)
        q.textChanged.connect(escribe)
        self.links[self.now].append(ver)

        todos = Toggle(True, lambda v: setattr(self, "all_subs", v), t("Cambiar todos los subtítulos a la vez"))
        fila = _line(t("Cambiar todos los subtítulos a la vez"), todos)
        self._when(fila, lambda c: c.subtitle)
        fuentes = self.combo("font", t("Letra"), {f: f for f in families()})
        lista = fuentes.findChild(Combo)
        lista.setMaxVisibleItems(18)
        for i in range(len(load_fonts()) - 1):
            lista.setItemData(i, QFont(lista.itemText(i), 11), Qt.ItemDataRole.FontRole)
        est = {}
        for k, ic, tip in (("bold", "B", t("Negrita")), ("italic", "I", t("Cursiva"))):
            b = btn(ic, "", lambda k=k: self._set(k, est[k].isChecked()), tip=tip, check=True)
            b.setStyleSheet("font-weight:800;" if k == "bold" else "font-style:italic;")
            b.setFixedWidth(36)
            est[k] = b
        self.links[self.now].append(lambda c: c and [est[k].setChecked(getattr(c, k)) for k in est])
        al = Segment({"left": "Izquierda", "center": "Centro", "right": "Derecha"}, on=lambda v: self._set("align", v),
                     icons={k: f"al_{k}" for k in ("left", "center", "right")})
        ltr(al)     # «izquierda» va a la izquierda también en árabe
        for b in al.b.values():     # con el dibujo basta: en griego o en italiano las tres palabras no caben
            b.setAccessibleName(b.text())
            b.setText("")
        self.links[self.now].append(lambda c: c and al.set(c.align))
        no = t("Sin color")
        return [q, fila, Section(t("Letra"), fuentes, row(est["bold"], est["italic"], (al, 1)),
                                 self.slider("size", t("Tamaño"), .015, .5, "", 1000, curve=1.7),
                                 self.color("color", t("Color")), self.color("color2", t("Segundo color (degradado)"), no),
                                 self.toggle("shadow", t("Sombra"))),
                Section(t("Borde"), self.slider("stroke", t("Grosor"), 0, .3, " %", 100, 1),
                        self.color("stroke_color", t("Color del borde"))),
                Section(t("Caja de fondo"), self.color("box_color", t("Color de la caja"), no),
                        self.slider("box_pad", t("Espacio alrededor"), 0, 1.5, " %", 100, show=lambda c: bool(c.box_color)),
                        self.slider("box_radius", t("Esquinas redondas"), 0, 1, " %", 100, show=lambda c: bool(c.box_color))),
                Section(t("Resaltar al hablar"), self.color("word_color", t("Color de la palabra que suena"), no),
                        label(t("Funciona con los subtítulos hechos con IA."), "soft", True), opened=False),
                Section(t("Separación"), self.slider("line_gap", t("Entre líneas"), .6, 2.5, " %", 100),
                        self.slider("letter_gap", t("Entre letras"), -.1, .6, " %", 100),
                        self.slider("wrap", t("Ancho máximo"), .1, 1, " %", 100), opened=False)]

    def focus_text(self):
        self.show_tab("texto")
        self.refresh()
        with contextlib.suppress(AttributeError):
            self.edit.setFocus()
            self.edit.selectAll()

    # ── forma ────────────────────────────────────────────────────────────
    def _forma(self, _):
        zona = lambda c: c.shape in AREA                                # noqa: E731
        return [Section(t("Forma"), self.combo("shape", t("Forma"), SHAPES),
                        self.slider("effect_amount", t("Fuerza"), 0, 1, " %", 100, show=zona),
                        self.color("color", t("Color"), show=lambda c: c.shape not in ("pixel", "blur", "spot")),
                        self.color("color2", t("Segundo color (degradado)"), t("Sin color"),
                                   show=lambda c: not zona(c) and c.shape not in ("frame", "progress")),
                        self.color("box_color", t("Color de atrás"), t("Sin color"), show=lambda c: c.shape == "progress")),
                Section(t("Medidas"), self.slider("w", t("Ancho"), .01, 3, " %", 100, 1, curve=1.6),
                        self.slider("h", t("Alto"), .01, 3, " %", 100, 1, curve=1.6),
                        self.slider("radius", t("Esquinas redondas"), 0, .5, " %", 200)),
                Section(t("Borde"), self.slider("stroke", t("Grosor"), 0, .5, " %", 100, 1),
                        self.color("stroke_color", t("Color del borde")), opened=False)]


class _Text(QPlainTextEdit):
    """El Ctrl+Z de dentro deshace letras; al salir, el de la app deshace el cambio entero."""

    def __init__(self):
        super().__init__()
        self.setTabChangesFocus(True)


def set_text(c, text: str) -> None:
    """Cambia el texto sin perder los tiempos de cada palabra cuando siguen siendo las mismas."""
    w = text.split()
    c.words = [[a, b, n] for (a, b, _), n in zip(c.words, w)] if len(w) == len(c.words) else []
    c.text = text


def _line(name: str, w, stretch: int = 0) -> QWidget:
    """Nombre a la izquierda y control a la derecha."""
    q = QWidget()
    n = label(name, wrap=not stretch)
    if stretch:
        n.setMinimumWidth(92)
        q.setLayout(row(n, (w, 1)))
    else:
        q.setLayout(row((n, 1), w))
    return q
