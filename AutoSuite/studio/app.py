"""
La ventana de ClearCut: inicio, editor y herramientas, y lo que los une.

Aquí no se edita ni se calcula nada: cada cambio lo hace `doc.py`, lo que tarda
corre en otro proceso (`jobs.py`) y esta ventana solo reparte los avisos.
"""

import contextlib
import glob
import json
import os
import sys
import time
import traceback

from PySide6.QtCore import QByteArray, QEvent, QLockFile, QPoint, QProcess, QStandardPaths, Qt, QTimer
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (QAbstractButton, QAbstractSlider, QApplication, QComboBox, QFileDialog, QFrame, QLineEdit, QMenu,
                               QPlainTextEdit, QProgressBar, QSplitter, QStackedWidget, QWidget)

from core import about, donations, performance, settings, shortcut, uninstall, vault
from core.i18n import LANGUAGES, get_lang, set_lang, t, tp
from core.utils import open_folder
from studio import dialogs, doc, forms, style
from studio.doc import Document, autosave_file
from studio.fonts import load_fonts
from studio.home import Home, save_cover
from studio.inspector import Inspector
from studio.jobs import Jobs, free_name, sweep
from studio.library import Library
from studio.media import MediaCache, kind_of
from studio.model import Clip, Strangers, Track
from studio.player import Player
from studio.stage import FullScreen, Stage, Transport
from studio.style import C, Toast, box, btn, col, icon, label, panel, prop, row
from studio.tasks import Tasks
from studio.timeline import Timeline
from studio.tools import Tools

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXT, SUBS = ".clearcut", (".srt", ".vtt")
PAGES = [("inicio", "home", "Inicio"), ("editor", "film", "Editor"), ("herramientas", "tools", "Herramientas")]


def minutes(s: float) -> str:
    return t("quedan {n} s").format(n=max(1, round(s))) if s < 90 else t("quedan {n} min").format(n=round(s / 60)) if s < 5400 \
        else t("quedan {n} h").format(n=f"{s / 3600:.1f}")


class JobBar(QFrame):
    """El trabajo en marcha, en el pie: cuánto lleva, cuánto falta y cómo pararlo."""

    def __init__(self, jobs):
        super().__init__()
        self.jobs = jobs
        self.name, self.info, self.bar = label(""), label("", "soft"), QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.bar.setFixedWidth(180)
        self.stop = btn("", "close", lambda: jobs.cancel(), "ghost", t("Cancelar este trabajo"), size=14)
        self.setLayout(row(self.info, self.name, self.bar, self.stop, gap=10))
        jobs.changed.connect(self.refresh)
        jobs.progress.connect(lambda *_: self.refresh())
        self.refresh()

    def refresh(self):
        j = self.jobs.now
        self.setVisible(j is not None)
        if j is None:
            self.window().setWindowTitle(getattr(self.window(), "caption", about.NAME))
            return
        falta, n = j.left, len(self.jobs.queue) - 1
        self.name.setText(self.name.fontMetrics().elidedText(j.title, Qt.TextElideMode.ElideMiddle, 280))
        self.name.setToolTip(style.plain(j.title))
        self.info.setText(" · ".join(x for x in (
            t("{n} en espera").format(n=n) if n else "", j.message if j.p <= 0 else "", minutes(falta) if falta else "",
            f"{j.p * 100:.0f} %") if x))
        self.bar.setValue(round(j.p * 1000))
        self.window().setWindowTitle(f"{j.p * 100:.0f} % · {j.title}")


class Window(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(about.NAME)
        self.setAcceptDrops(True)
        self.setMinimumSize(1024, 600)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)      # al pulsar el fondo se sale de los campos de texto
        self.caption, self.full, self.born, self.leaving = about.NAME, None, time.monotonic(), False
        self.server, self.ready = None, False       # `ready`: `begin` ya terminó
        self.media = MediaCache()
        self.doc = Document(self.media)
        self.jobs = Jobs(self)
        self.player = Player()
        self.player.max_level = performance.PREVIEW[performance.level()]
        self.toast = Toast(self)
        self.pages = QStackedWidget()
        self.home, self.tools = Home(), Tools(self.jobs)
        for w in (self.home, self._editor(), self.tools):
            self.pages.addWidget(w)
        self.tasks = Tasks(self, self.doc, self.jobs, self.player, self.library)
        self.lang = btn(LANGUAGES[get_lang()], "globe", self._lang_menu, "ghost", t("Idioma"), size=16)     # a la vista: quien no entiende la app no da con Ajustes
        pie = panel(row(dialogs.signature(), dialogs.report(), self.lang, None, JobBar(self.jobs), gap=10, margins=(14, 3, 10, 3)))
        pie.setMinimumHeight(30)
        self.setLayout(col(self._top(), (self.pages, 1), pie, gap=0))
        self._wire()
        self._keys()
        self.go("inicio")
        self._name()
        for clave, w in (("window", self), ("split_v", self.split_v), ("split_h", self.split_h)):
            v = settings.get(clave)
            if isinstance(v, str):
                (w.restoreGeometry if w is self else w.restoreState)(QByteArray.fromBase64(v.encode("ascii", "ignore")))
        self.nag = QTimer(self, interval=donations.WAIT_MS)
        self.nag.timeout.connect(self._nag)
        self.nag.start()

    # ── piezas ───────────────────────────────────────────────────────────
    def _top(self) -> QWidget:
        self.nav = {}
        for k, ic, nom in PAGES:
            b = self.nav[k] = btn(t(nom), ic, lambda _=0, k=k: self.go(k), "ghost", check=True)
            b.setIcon(icon(ic, C.soft, C.accent))
        self.name = btn("·", "", lambda: self.save(), "ghost", t("Guardar el proyecto (Ctrl+S)"))
        self.undo = btn("", "undo", self.doc.undo, "ghost", t("Deshacer (Ctrl+Z)"))
        self.redo = btn("", "redo", self.doc.redo, "ghost", t("Rehacer (Ctrl+Y)"))
        self.file = btn("", "more", self._file_menu, "ghost", t("Proyecto: nuevo, abrir, guardar…"))
        self.only_edit = [self.name, self.undo, self.redo, self.file]
        self.level = btn("·", "bolt", self._level_menu, "ghost")
        self.export = btn(t("Exportar"), "export", self.do_export, "accent", t("Exportar el video (Ctrl+E)"))
        self.support = btn(t("Apoyar"), "heart", self.donate, "gold", t("Apoya a Qhero, el autor de ClearCut"))
        self._level_text()
        return panel(row(*self.nav.values(), None, self.undo, self.redo, self.name, self.file, None, self.level, self.support,
                         btn("", "gear", self.prefs, "ghost", t("Ajustes")),
                         btn("", "help", self.help, "ghost", t("Ayuda y teclas (F1)")), self.export,
                         gap=4, margins=(10, 7, 10, 7)))

    def _editor(self) -> QWidget:
        d = self.doc
        self.library = Library(d)
        self.stage = Stage(d, self.player)
        self.inspector = Inspector(d, self.stage)
        self.inspector.setMinimumWidth(316)
        self.transport = Transport(d, self.player, self.stage)
        self.timeline = Timeline(d)
        self.empty = panel(col(label(t("Empieza por aquí"), "h2"),
                               label(t("Arrastra tus videos, fotos o música a cualquier parte de la ventana."), "soft", True),
                               btn(t("Añadir archivos"), "import", self.pick_files, "accent"), gap=10, margins=(22, 18, 22, 18)), "card")
        self.empty.setMaximumWidth(330)
        self.stage.setLayout(col(None, row(None, self.empty, None), None))
        medio = QFrame()
        prop(medio, panel="true")
        medio.setLayout(col((self.stage, 1), self.transport, gap=0))
        self.split_h, self.split_v = QSplitter(Qt.Orientation.Horizontal), QSplitter(Qt.Orientation.Vertical)
        for w, k in ((self.library, 0), (medio, 1), (panel(col(self.inspector)), 0)):
            self.split_h.addWidget(w)
            self.split_h.setStretchFactor(self.split_h.count() - 1, k)
        self.split_h.setSizes([360, 660, 320])
        self.split_v.addWidget(self.split_h)
        self.split_v.addWidget(panel(col(self._strip(), (self.timeline, 1), gap=0)))
        self.split_v.setStretchFactor(0, 1)
        self.split_v.setSizes([390, 290])
        for s in (self.split_h, self.split_v):
            s.setChildrenCollapsible(False)
            s.setHandleWidth(6)
        return box(col(self.split_v, margins=(6, 6, 6, 6)))

    def _strip(self) -> QWidget:
        d, tl = self.doc, self.timeline

        def b(ic, fn, tip, **k):
            return btn("", ic, fn, "ghost", tip, **k)
        self.join = b("link", self._gapless, t("Sin huecos: al borrar o mover, los videos se juntan solos"), check=True)
        self.join.setChecked(d.gapless)
        self.magnet = b("magnet", self._magnet, t("Imán: los clips se pegan a los bordes y al cursor"), check=True)
        self.magnet.setChecked(d.magnet)
        self.bin = b("trash", d.remove, t("Borrar lo elegido (Supr)"))
        self.dup = b("copy", d.duplicate, t("Duplicar (Ctrl+D)"))
        self.cuts = [btn(t("Dividir"), "split", d.split, "ghost", t("Dividir por el cursor (S)")),
                     b("trim_l", lambda: d.cut_side(True), t("Quitar lo que hay a la izquierda del cursor (Q)")),
                     b("trim_r", lambda: d.cut_side(False), t("Quitar lo que hay a la derecha del cursor (W)"))]
        return box(row(*self.cuts, self.bin, self.dup, 8,
                       btn(t("Editar con IA"), "magic", lambda: self.tasks.run("asistente"), "ghost", t("Pide los cambios con tus palabras")),
                       btn(t("Quitar silencios"), "silence", lambda: self.tasks.run("silencios"), "ghost", t("Corta las pausas y junta lo que hablas")),
                       btn(t("Limpiar la voz"), "wave", lambda: self.tasks.run("limpiar"), "ghost", t("Quita ruido y respiros y empareja el volumen")),
                       b("mic", lambda: self.tasks.run("grabar"), t("Grabar mi voz")),
                       b("marker", d.marker, t("Poner una marca (M)")), None,
                       self.join, self.magnet, 8, b("zoom_out", lambda: tl.zoom(1 / 1.4), t("Alejar (−)")),
                       b("fit", tl.fit, t("Ver todo el proyecto (0)")), b("zoom_in", lambda: tl.zoom(1.4), t("Acercar (+)")),
                       gap=2, margins=(8, 4, 8, 2)))

    def _wire(self):
        d, p, tl, st = self.doc, self.player, self.timeline, self.stage
        self.later = QTimer(self, singleShot=True, interval=15)
        self.later.timeout.connect(self._sync)
        d.changed.connect(lambda: self.later.isActive() or self.later.start())
        d.structure.connect(self._buttons)
        d.changed.connect(self._buttons)
        d.selection.connect(self._buttons)
        d.renamed.connect(self._name)
        d.notice.connect(self.say)
        p.frame.connect(self._frame)
        p.trouble.connect(lambda m: self.say(m, True))
        p.playing_changed.connect(lambda si: si or d.move(p.position()))
        self.jobs.trouble.connect(lambda m: self.say(m, True))
        self.jobs.changed.connect(self._idle)
        st.resized.connect(p.set_size)
        st.edit_text.connect(lambda _: self.inspector.focus_text())
        st.menu.connect(self._clip_menu)
        st.dropped.connect(lambda tipo, k, c: self.put(tipo, k, None, c))
        st.files_dropped.connect(lambda fs: self.take(fs))
        st.picking.connect(self._sync)
        st.targets = self.inspector.targets
        tl.seek.connect(lambda s, rapido: (d.move(s), p.seek(s, rapido)))
        tl.menu.connect(self._clip_menu)
        tl.transition_asked.connect(self._transition)
        tl.dropped.connect(self.put)
        tl.files_dropped.connect(self.take)
        self.transport.full.connect(self.fullscreen)
        self.library.import_asked.connect(self.pick_files)
        self.library.record_asked.connect(lambda: self.tasks.run("grabar"))
        self.library.task.connect(self.tasks.run)
        self.library.edit_text.connect(lambda s: (self.transport.go(s), self.inspector.focus_text()))
        self.library.buttons["ia"].clicked.connect(lambda _: self.tasks.tags())
        self.inspector.ask.connect(self.tasks.run)
        self.inspector.goto = self.transport.go
        self.tools.to_editor.connect(lambda fs: (self.go("editor"), d.add_media(fs)))
        self.home.start.connect(lambda k: self.open() if k == "abrir" else self.new(k))
        self.home.tool.connect(lambda k: (self.go("herramientas"), self.tools.open(k)))
        self.home.project.connect(self.open)
        self._buttons()

    def _keys(self):
        d, tl, tr = self.doc, self.timeline, self.transport
        edit = {
            "Space": self.player.toggle, "S": d.split, "Q": lambda: d.cut_side(True), "W": lambda: d.cut_side(False),
            "Del": d.remove, "Backspace": d.remove, "Ctrl+Z": d.undo, "Ctrl+Y": d.redo, "Ctrl+Shift+Z": d.redo,
            "Ctrl+C": d.copy, "Ctrl+X": self.cut, "Ctrl+V": d.paste, "Ctrl+D": d.duplicate, "Ctrl+A": self.select_all,
            "Left": lambda: tr.step(-1), "Right": lambda: tr.step(1),
            "Shift+Left": lambda: tr.go(d.t - 1), "Shift+Right": lambda: tr.go(d.t + 1),
            "Home": lambda: tr.go(0), "End": lambda: tr.go(d.project.duration),
            "Up": lambda: self.edge(-1), "Down": lambda: self.edge(1),
            "Alt+Left": lambda: d.nudge(-1), "Alt+Right": lambda: d.nudge(1), "M": d.marker,
            "+": lambda: tl.zoom(1.4), "=": lambda: tl.zoom(1.4), "-": lambda: tl.zoom(1 / 1.4), "0": tl.fit,
            "F": self.fullscreen, "F11": self.fullscreen, "Ctrl+S": self.save, "Ctrl+Shift+S": lambda: self.save(True),
            "Ctrl+I": self.pick_files, "Ctrl+E": self.do_export, "Esc": self.escape,
        }
        self.edit_keys = [QShortcut(QKeySequence(k), self, lambda k=k, f=f: self._own_key(k) or f()) for k, f in edit.items()]
        for k, f in {"Ctrl+N": lambda: self.new("16:9"), "Ctrl+O": lambda: self.open(), "F1": self.help, "Ctrl+Q": self.close}.items():
            QShortcut(QKeySequence(k), self, f)

    def _own_key(self, k: str) -> bool:
        """La tecla es del control al que se llegó con Tab: Espacio lo pulsa y las flechas mueven la barra."""
        w = QApplication.focusWidget()
        if k == "Space" and isinstance(w, QAbstractButton):
            w.click()
        elif k == "Space" and isinstance(w, QComboBox):
            w.showPopup()
        elif k in ("Left", "Right") and isinstance(w, QAbstractSlider):
            w.triggerAction(QAbstractSlider.SliderAction.SliderSingleStepAdd if k == "Right" else
                            QAbstractSlider.SliderAction.SliderSingleStepSub)
        elif k in ("Del", "Backspace"):     # ahí no se está mirando la línea de tiempo: borrar sería una sorpresa
            return isinstance(w, QAbstractSlider) or bool(w) and self.library.isAncestorOf(w)
        else:
            return False
        return True

    # ── ir y venir ───────────────────────────────────────────────────────
    def go(self, k: str):
        i = [p[0] for p in PAGES].index(k)
        self.page = k
        if k != "editor":
            self.player.pause()
        if k == "inicio":
            self.home.refresh()
        self.pages.setCurrentIndex(i)
        for n, b in self.nav.items():
            b.setChecked(n == k)
        for w in (*self.only_edit, self.export):
            w.setVisible(k == "editor")
        for s in getattr(self, "edit_keys", ()):
            s.setEnabled(k == "editor")
        self.setFocus()

    def say(self, text: str, bad: bool = False):
        self.toast.show_text(text, bad)

    def _name(self):
        d = self.doc
        self.caption = f"{d.title}{' •' if d.dirty else ''} · {about.NAME}"
        self.name.setText(self.name.fontMetrics().elidedText(d.title, Qt.TextElideMode.ElideMiddle, 220) + (" •" if d.dirty else ""))
        if not self.jobs.now:
            self.setWindowTitle(self.caption)

    def _buttons(self):
        d = self.doc
        hay = any(True for _ in d.project.clips())
        self.empty.setVisible(not hay)
        self.export.setEnabled(hay)
        self.undo.setEnabled(len(d.history.past) > 1)
        self.redo.setEnabled(bool(d.history.future))
        for b in (self.bin, self.dup):
            b.setEnabled(bool(d.sel))
        for b in self.cuts:
            b.setEnabled(hay)

    def _idle(self):
        if not self.jobs.queue:
            self.tasks.tags()

    # ── vista previa ─────────────────────────────────────────────────────
    def _sync(self):
        d = self.doc
        if d.t > d.project.duration:
            d.move(d.project.duration)
        P = d.project.clone()
        if self.stage.pick:                 # cuentagotas: se ve el color que hay que quitar, sin tocar el proyecto
            for c in P.clips():
                c.chroma = False
        self.player.set_project(P)
        self.player.seek(d.t)

    def _frame(self, img, s):
        (self.full or self.stage).set_frame(img)
        if self.player.playing or self.full:
            self.doc.move(s)

    def fullscreen(self):
        if self.full or not any(True for _ in self.doc.project.clips()):
            return
        P = self.doc.project
        self.full = FullScreen(self.player, P.width / P.height)
        self.full.closed.connect(self._windowed)
        self.full.setGeometry(self.screen().geometry())
        self.full.showFullScreen()
        self.player.seek(self.doc.t)

    def _windowed(self):
        self.full = None
        self.activateWindow()           # si no, las teclas no responden hasta hacer clic
        self.stage._size()
        self.player.seek(self.doc.t)

    def edge(self, way: int):
        """Al corte anterior o al siguiente."""
        s, e = self.doc.t, .5 / self.doc.project.fps
        bordes = sorted({x for c in self.doc.project.clips() for x in (c.start, c.end)})
        otros = [x for x in bordes if (x > s + e if way > 0 else x < s - e)]
        if otros:
            self.transport.go(otros[0] if way > 0 else otros[-1])

    def escape(self):
        if not (self.timeline.cancel() or self.stage.cancel()):
            self.doc.select([])

    # ── edición ──────────────────────────────────────────────────────────
    def cut(self):
        self.doc.copy()
        self.doc.remove()

    def select_all(self):
        self.doc.select([c.id for tr in self.doc.project.tracks if not tr.locked for c in tr.clips])

    def _gapless(self):
        self.doc.gapless = self.join.isChecked()
        settings.set("gapless", self.doc.gapless)
        if self.doc.gapless:
            with self.doc.edit():
                pass

    def _magnet(self):
        self.doc.magnet = self.magnet.isChecked()
        settings.set("magnet", self.doc.magnet)

    def put(self, tipo: str, k: str, at, on):
        """Algo de la biblioteca soltado en el visor (`at` es None) o en la línea de tiempo."""
        clip, tr, lib = (on if isinstance(on, Clip) else None), (on if isinstance(on, Track) else None), self.library
        if tipo == "medio":
            self.doc.add_media([k], at, tr)
        elif tipo in ("sonido", "texto", "forma"):
            {"sonido": lib.add_sound, "texto": lib.add_text, "forma": lib.add_shape}[tipo](k, at, tr)
        elif tipo == "transicion":
            c = clip if clip and self.doc.project.track_of(clip).prev(clip) else self.doc.nearest_cut(at)
            self.doc.transition(k, c)
        elif clip is None and at is not None:
            self.say(t("Suéltalo encima de un clip."), True)
        elif tipo in ("filtro", "efecto"):
            lib._apply({"filtro": "filter", "efecto": "effect"}[tipo], k, clip)
        elif tipo == "animacion":
            lib._apply(*k.split("|", 1), clip)

    def take(self, files: list, at=None, track=None):
        """Archivos soltados desde el explorador."""
        pro = [f for f in files if f.lower().endswith(EXT)]
        if pro:
            return self.open(pro[0])
        self.go("editor")
        subs = [f for f in files if f.lower().endswith(SUBS)]
        files = [f for f in files if f not in subs]
        if files or not subs:
            self.doc.add_media(files, at, track)
        if subs:
            self.tasks.do_srt(subs[0])

    def pick_files(self):
        fs = forms.open_files(self, t("Añadir archivos"))
        if fs:
            self.take(fs)

    def _transition(self, c):
        """Pulsó el corte entre dos clips: a elegir la transición."""
        self.doc.select([c.id])
        self.transport.go(c.start)
        self.library.show_page("transicion")

    # ── menús ────────────────────────────────────────────────────────────
    def _show(self, items, pos):
        m = QMenu(self)
        for it in items:
            if it is None:
                m.addSeparator()
            else:
                texto, ic, fn, *si = it
                m.addAction(icon(ic, C.soft), texto, lambda fn=fn: fn()).setEnabled(si[0] if si else True)
        m.exec(pos)

    def _clip_menu(self, c, pos):
        d, k = self.doc, self.tasks.run
        if c is None:
            return self._show([(t("Pegar"), "copy", d.paste, bool(d.clipboard)), (t("Añadir archivos"), "import", self.pick_files),
                               (t("Poner una marca"), "marker", d.marker), (t("Elegir todo"), "grid", self.select_all)], pos)
        if c.id not in d.sel:
            d.select([c.id])
        ver, foto = c.kind == "video", c.kind in ("video", "image")
        items = [(t("Dividir por el cursor"), "split", d.split), (t("Copiar"), "copy", d.copy), (t("Cortar"), "cut", self.cut),
                 (t("Pegar"), "copy", d.paste, bool(d.clipboard)), (t("Duplicar"), "plus", d.duplicate), (t("Borrar"), "trash", d.remove)]
        if c.sounds:
            items += [None, (t("Limpiar la voz…"), "mic", lambda: k("limpiar")), (t("Quitar silencios…"), "silence", lambda: k("silencios")),
                      (t("Subtítulos automáticos…"), "sub", lambda: k("subtitulos")), (t("Separar voz y música…"), "cut", lambda: k("pistas"))]
        if ver and c.sounds:
            items.append((t("Pasar el sonido a su propia pista"), "volume", d.detach_audio))
        if foto:
            items += [None, (t("Quitar el fondo…"), "person", lambda: k("fondo")), (t("Mejorar resolución…"), "star", lambda: k("ampliar"))]
        if ver:
            items.append((t("Congelar el instante"), "camera", lambda: k("congelar")))
        if c.path:
            items += [None, (t("Cambiar por otro archivo…"), "reset", lambda: k("reemplazar")),
                      (t("Ver el archivo en su carpeta"), "folder", lambda: open_folder(os.path.dirname(c.path)))]
        self._show(items, pos)

    def _file_menu(self):
        self._show([(t("Nuevo horizontal"), "film", lambda: self.new("16:9")), (t("Nuevo vertical"), "resize", lambda: self.new("9:16")),
                    (t("Abrir…"), "folder", self.open), None, (t("Guardar"), "save", self.save),
                    (t("Guardar como…"), "save", lambda: self.save(True)), None, (t("Añadir archivos"), "import", self.pick_files)],
                   self.file.mapToGlobal(self.file.rect().bottomLeft()))

    def _level_text(self):
        self.level.setText(t(performance.LEVELS[performance.level()][0]))
        self.level.setToolTip(t("Potencia: cuánto le pide ClearCut a tu equipo"))

    def _level_menu(self):
        m, ahora = QMenu(self), performance.level()
        m.setToolTipsVisible(True)
        for k, v in performance.LEVELS.items():
            a = m.addAction(f"{t(v[0])} — {t(v[1])}", lambda k=k: self.set_level(k))
            a.setCheckable(True)
            a.setChecked(k == ahora)
        m.addSeparator()
        m.addAction(icon("gear", C.soft), t("Tarjeta gráfica y más…"), self.prefs)
        m.exec(self.level.mapToGlobal(self.level.rect().bottomLeft()))

    def set_level(self, k: str):
        performance.set_level(k)
        self._power()

    def _power(self):
        self.player.max_level = performance.PREVIEW[performance.level()]
        self._level_text()
        self.tasks.tags()
        self.later.start()

    # ── proyecto ─────────────────────────────────────────────────────────
    def leave(self) -> bool:
        """¿Se puede soltar el proyecto abierto? Pregunta si hay cambios sin guardar."""
        d = self.doc
        d.flush.emit()
        if not d.unsaved:
            return True
        r = forms.choose(self, t("¿Guardar los cambios?"), d.title, {"cancelar": t("Cancelar"), "no": t("No guardar"), "si": t("Guardar")})
        return self.save() if r == "si" else r == "no"     # el rescate se borra al abrir otro o al cerrar, no antes

    def new(self, fmt: str):
        if self.leave():
            self.player.pause()
            self.doc.new(fmt)
            self.go("editor")
            self.timeline.fit()

    def open(self, path: str = ""):
        if not self.leave():
            return
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, t("Abrir un proyecto"), self._projects(), f'{t("Proyecto de ClearCut")} (*{EXT})')
        if path:
            self._load(os.path.normpath(path))

    def _load(self, path: str, recovered: bool = False):
        self.player.pause()
        try:
            self.doc.load(path, recovered)
        except Strangers as e:          # antes de conectarse a otro equipo, que lo decida la persona
            if forms.choose(self, t("Este proyecto usa archivos de otro equipo"), t(
                    "Están en «{n}», un equipo de la red que no has usado antes con ClearCut. Ábrelo solo si lo conoces.").format(n="», «".join(e.names)),
                    {"no": t("No abrirlo"), "si": t("Lo conozco, abrirlo")}) == "si":
                settings.set("servers", [*settings.get("servers", []), *e.names])
                self._load(path, recovered)
            return
        except (OSError, ValueError) as e:
            return self.say(tp(getattr(e, "strerror", None) or str(e)), True)
        except (TypeError, LookupError, AttributeError, OverflowError, RecursionError):
            return self.say(t("Este proyecto está dañado y no se puede leer."), True)
        self.go("editor")
        self.timeline.fit()

    @staticmethod
    def _projects() -> str:
        base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.MoviesLocation) or os.path.expanduser("~")
        return os.path.join(base, "ClearCut")

    def save(self, other: bool = False) -> bool:
        d = self.doc
        path = "" if other else d.path
        if not path:
            with contextlib.suppress(OSError):
                os.makedirs(self._projects(), exist_ok=True)
            path = forms.save_file(self, t("Guardar proyecto"), free_name(os.path.join(self._projects(), d.idea + EXT)), EXT, t("Proyecto de ClearCut"))
        if not path:
            return False
        try:
            d.save(path)
        except OSError as e:
            self.say(t("No se pudo guardar: {e}").format(e=e.strerror or e), True)
            return False
        save_cover(path, self.stage.img)
        self.say(t("Guardado."))
        return True

    # ── ventanas ─────────────────────────────────────────────────────────
    def do_export(self):
        if any(True for _ in self.doc.project.clips()):
            self.player.pause()
            dialogs.ExportDialog(self, self.doc, self.jobs).exec()

    def exported(self, out: str):
        QApplication.alert(self)
        if QApplication.activeModalWidget() or self.full:
            return self.say(t("Listo: {n}").format(n=os.path.basename(out)))
        self.player.pause()
        dialogs.exported(self, out)
        self._nag()

    def donate(self):
        donations.shown()
        dialogs.DonateDialog(self).exec()

    def _nag(self):
        """La ventana de apoyo sale sola como mucho una vez al día, y nunca en medio de algo."""
        libre = not (self.player.playing or self.full or QApplication.activeModalWidget() or QApplication.activePopupWidget()
                     or QApplication.mouseButtons() != Qt.MouseButton.NoButton or not self.isActiveWindow()
                     or isinstance(QApplication.focusWidget(), (QLineEdit, QPlainTextEdit)))
        if libre and donations.due():
            self.donate()

    def help(self):
        dialogs.HelpDialog(self).exec()

    def prefs(self):
        self.player.pause()
        d = dialogs.PrefsDialog(self, self.jobs)
        d.exec()
        self._power()
        if d.erase:
            self._erase()
        elif d.restart:
            self._again()

    def _lang_menu(self):
        m = QMenu(self)
        for k, v in LANGUAGES.items():
            a = m.addAction(v, lambda k=k: self._lang(k))
            a.setCheckable(True)
            a.setChecked(k == get_lang())
        m.exec(self.lang.mapToGlobal(self.lang.rect().topLeft()) - QPoint(0, m.sizeHint().height()))

    def _lang(self, k: str):
        set_lang(k)             # también el que ya se ve: pudo elegir otro con un trabajo en marcha y arrepentirse
        if k != get_lang():
            self._again()

    def _again(self):
        """Vuelve a abrir la app donde estaba (idioma o tema nuevos)."""
        if self.jobs.queue:
            return self.say(t("El cambio se verá la próxima vez que abras ClearCut: hay un trabajo en marcha."))
        self.doc.flush.emit()
        if not self.doc.autosave():
            return self.say(t("El cambio se verá la próxima vez que abras ClearCut: ahora no se pudo guardar una copia de tu video."), True)
        sigue = ["--seguir"] if self.doc.unsaved else [self.doc.path] if self.doc.path else []
        self.leaving = True
        self.close()
        _unlock()
        QProcess.startDetached(sys.executable, [os.path.join(ROOT, "main.py"), *sigue])

    def _erase(self):
        if self.jobs.queue and not forms.ask(self, t("Hay un trabajo en marcha"), t("Si sigues, se cancela."), t("Cancelar el trabajo y seguir")):
            return
        if self.leave():                # las claves de IA están en el llavero del sistema, no en una carpeta, y puede pedir la contraseña
            dialogs._Ask(self, vault.clear, self._erased)

    def _erased(self, keys: bool):
        if not keys and not forms.ask(self, t("No se pudo borrar una clave de IA"), t(
                "El llavero de tu sistema no dejó borrarla. Desbloquéalo y vuelve a intentarlo."), t("Desinstalar de todos modos")):
            return
        self.leaving = True
        self.close()
        shortcut.remove()
        uninstall.remove_when_closed()

    # ── sistema ──────────────────────────────────────────────────────────
    def dragEnterEvent(self, e):
        if any(u.isLocalFile() for u in e.mimeData().urls()):
            e.acceptProposedAction()

    def dropEvent(self, e):
        fs = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        e.acceptProposedAction()
        self.receive(fs)

    def receive(self, files: list):
        """Archivos soltados fuera del editor, o que llegan al abrir la app con ellos."""
        pro = [f for f in files if f.lower().endswith(EXT)]
        buenos = [f for f in files if os.path.isdir(f) or kind_of(f) or f.lower().endswith(SUBS)]
        if pro:
            self.open(pro[0])
        elif buenos:
            if self.page != "editor":
                self.go("editor")
            QTimer.singleShot(0, lambda: self.take(buenos))
        elif files:
            self.say(t("ClearCut no abre ese tipo de archivo."), True)

    def begin(self, args: list):
        """Lo primero al abrir: recuperar lo que quedó sin guardar o abrir lo que se pidió."""
        f = autosave_file()
        while os.path.exists(f) or _orphan(f):
            if "--seguir" in args or forms.choose(
                    self, t("Tienes un video sin guardar"), t("ClearCut se cerró antes de guardarlo. ¿Seguimos donde lo dejaste?"),
                    {"no": t("Descartarlo"), "si": t("Recuperarlo")}) != "no":
                self._load(f, True)
                break
            self.doc.discard_autosave()
            if os.path.exists(f):       # no se deja borrar: no se pregunta sin fin
                break
        # Si se abrió con el mismo proyecto que se acaba de recuperar, ya está: abrirlo otra vez perdería lo recuperado.
        self.receive([a for a in map(os.path.abspath, (a for a in args if not a.startswith("--"))) if os.path.exists(a) and a != self.doc.path])
        if settings.get("level") is None:
            dialogs._Ask(self, performance.can_power, self._offer)

    def _offer(self, si: bool):
        if si:
            self.say(t("Tu equipo es potente: arriba, en «{n}», puedes activar el nivel Potente.").format(n=self.level.text()))

    def changeEvent(self, e):
        if e.type() == QEvent.Type.WindowStateChange and self.isMinimized():
            self.player.pause()
        super().changeEvent(e)

    def closeEvent(self, e):
        if not self.leaving:
            if self.jobs.queue and not forms.ask(self, t("Hay un trabajo en marcha"), t("Si cierras ahora, se cancela: {n}").format(
                    n=self.jobs.now.title), t("Cerrar de todos modos"), t("Seguir")):
                return e.ignore()
            if not self.leave():
                return e.ignore()
        for clave, w in (("window", self), ("split_v", self.split_v), ("split_h", self.split_h)):
            v = w.saveGeometry() if w is self else w.saveState()
            settings.set(clave, bytes(v.toBase64()).decode("ascii"))
        if self.full:
            self.full.close()
        self.doc.close(keep=self.leaving)
        self.nag.stop()
        self.jobs.close()
        self.library.close_all()
        self.tools.close_all()
        self.player.close()
        self.media.shutdown()
        if self.server:
            self.server.close()         # antes de soltar el candado: si no, al salir borraría la dirección de la ventana nueva
        e.accept()
        QApplication.quit()


# ── arranque ─────────────────────────────────────────────────────────────────

LOCK: QLockFile = None
OWN: QLockFile = None       # el de la copia de rescate de una ventana que no pudo coger LOCK


def _unlock():
    for k in (LOCK, OWN):
        if k:
            k.unlock()


def _lock_file(path: str) -> QLockFile:
    k = QLockFile(path)
    k.setStaleLockTime(0)       # solo caduca si aquel proceso ya no existe
    return k


def _orphan(f: str) -> bool:
    """Adopta como `f` el rescate más nuevo de una ventana sin LOCK que ya no existe. False: no hay ninguno."""
    def fecha(r):
        with contextlib.suppress(OSError):
            return os.path.getmtime(r)
        return 0
    for r in sorted(glob.glob(os.path.join(glob.escape(os.path.dirname(f)), "recuperar-*.clearcut")), key=fecha, reverse=True):
        k = _lock_file(r + ".lock")
        if r != f and k.tryLock(0):
            try:
                os.replace(r, f)
                return True
            except OSError:
                continue
            finally:
                k.unlock()
    return False


def _server_name() -> str:
    import hashlib
    return "clearcut-" + hashlib.sha256(str(settings.config_dir()).encode()).hexdigest()[:16]


def _hand_over(args: list) -> bool:
    """Ya hay un ClearCut abierto: se le pasan los archivos y esta copia se cierra."""
    s = QLocalSocket()
    s.connectToServer(_server_name())
    # Conectar no basta: el sistema acepta aunque la otra esté colgada. Tiene que saludar (`_listen`).
    if not s.waitForConnected(1500) or not s.waitForReadyRead(2000):
        return False
    s.write(json.dumps([os.path.abspath(a) for a in args if not a.startswith("--")]).encode())
    s.flush()
    s.waitForBytesWritten(1500)
    s.disconnectFromServer()
    return True


def _only(args: list) -> QLocalServer | None:
    """
    Una sola ventana por persona. Quien coge el candado escucha enseguida, antes de dibujar nada: con dos
    dobles clics seguidos la segunda copia ya tiene a quién pasarle sus archivos. None: esta copia sobra.
    """
    global LOCK, OWN
    LOCK = _lock_file(os.path.join(settings.config_dir(), "abierto.lock"))
    for _ in range(10):
        if LOCK.tryLock(1500 if "--seguir" in args else 300):
            break
        if _hand_over(args):
            return None
    srv = QLocalServer()
    srv.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)        # solo este usuario
    if LOCK.isLocked():
        QLocalServer.removeServer(_server_name())
        srv.listen(_server_name())
    else:       # la otra no contesta o no se puede escribir: se abre, pero sin tocar su copia de rescate
        doc.RESCUE = f"recuperar-{os.getpid()}.clearcut"
        OWN = _lock_file(autosave_file() + ".lock")
        OWN.tryLock(0)
    return srv


def _listen(win: Window, srv: QLocalServer, args: list):
    """Lo que manden otras copias. Hasta que `begin` termine se apunta en `args`: abrirlo antes pisaría el rescate."""
    win.server = srv

    def entrega(fs):
        if QApplication.activeModalWidget():        # con una ventana de preguntas abierta, esperan a que se cierre
            QTimer.singleShot(300, lambda: entrega(fs))
        else:
            win.receive(fs)

    def llega():
        s = srv.nextPendingConnection()

        def lee():
            with contextlib.suppress(ValueError, UnicodeDecodeError):
                fs = json.loads(bytes(s.readAll().data())[:200_000].decode())
                win.setWindowState(win.windowState() & ~Qt.WindowState.WindowMinimized)
                win.raise_()
                win.activateWindow()
                fs = [f for f in fs if isinstance(f, str) and os.path.exists(f)] if isinstance(fs, list) else []
                if not win.ready:
                    args.extend(fs)
                elif fs:
                    entrega(fs)
            s.deleteLater()
        s.write(b"1")
        s.flush()
        if s.state() == QLocalSocket.LocalSocketState.UnconnectedState:     # mandó y se fue antes de que hubiera ventana
            lee()
        else:
            s.disconnected.connect(lee)
    srv.newConnection.connect(llega)
    while srv.hasPendingConnections():
        llega()


def _errors(win: Window):
    """Un fallo nuestro no se calla ni cierra la app: queda en un registro (solo en este equipo) y se avisa."""
    f = os.path.join(settings.config_dir(), "errores.log")

    def anota(tipo, valor, tb):
        texto = "".join(traceback.format_exception(tipo, valor, tb))
        if sys.stderr:
            sys.stderr.write(texto)
        with contextlib.suppress(OSError):
            viejo = os.path.exists(f) and os.path.getsize(f) > 500_000
            with open(f, "w" if viejo else "a", encoding="utf-8") as h:
                h.write(f"── {time.strftime('%Y-%m-%d %H:%M:%S')} · {about.VERSION}\n{texto}\n")
        with contextlib.suppress(RuntimeError):
            win.say(t("Algo no salió bien, pero puedes seguir. Cuéntamelo con «Reportar un error», abajo; el detalle está en Ayuda › Acerca de."), True)
    sys.excepthook = anota


def run(args: list) -> int:
    app = QApplication(sys.argv[:1])
    app.setApplicationName(about.NAME)
    app.setApplicationVersion(about.VERSION)
    app.setOrganizationDomain("qhero.net")
    app.setDesktopFileName("clearcut")
    app.setWindowIcon(QIcon(os.path.join(ROOT, "assets", "icon.png")))
    if sys.platform == "win32":     # para que la barra de tareas enseñe el icono de ClearCut y no el de Python
        with contextlib.suppress(Exception):
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("qhero.clearcut")
    os.makedirs(settings.config_dir(), exist_ok=True)
    srv = _only(args)
    if srv is None:
        return 0
    if LOCK.isLocked():
        sweep()
    load_fonts()
    style.apply(app, settings.get("theme", "oscuro"))
    win = Window()
    _listen(win, srv, args)
    _errors(win)
    shortcut.refresh()
    win.resize(1360, 760)
    if not settings.get("window"):
        win.showMaximized()
    else:
        win.show()

    def abre():
        try:
            win.begin(args)
        finally:
            win.ready = True
    QTimer.singleShot(0, abre)
    r = app.exec()
    _unlock()
    return r

