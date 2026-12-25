"""Un mono con ratón y teclado: pulsa, arrastra, escribe y elige al azar por toda la app, y ningún fallo interno se calla.

python tests/test_monkey.py · CC_MONO=segundos (20) · CC_SEMILLA=número (1) · CC_LANG=idioma (es) · CC_TAMANO=ancho,alto.
Sin red, y sin tocar nada fuera de su carpeta.
"""
import os
import random
import sys
import threading
import time
import traceback
import unittest
from unittest import mock

import base

for _k in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):      # ni la app ni sus procesos salen a la red
    os.environ[_k] = "http://127.0.0.1:9"

from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl  # noqa: E402
from PySide6.QtGui import QColor, QDragEnterEvent, QDragMoveEvent, QDropEvent, QWheelEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import (QAbstractButton, QAbstractSlider, QAbstractSpinBox, QApplication, QColorDialog, QComboBox, QDialog,  # noqa: E402
                               QFileDialog, QLineEdit, QMenu, QPlainTextEdit, QScrollBar, QTabBar, QWidget)

from core import i18n, settings, utils  # noqa: E402
from studio import app as A  # noqa: E402
from studio import dialogs, forms, home, library, stage, style, timeline  # noqa: E402

K, M, B = Qt.Key, Qt.KeyboardModifier, Qt.MouseButton
KEYS = [(K.Key_Space, 0), (K.Key_S, 0), (K.Key_Q, 0), (K.Key_W, 0), (K.Key_Delete, 0), (K.Key_Z, 1), (K.Key_Z, 1), (K.Key_Y, 1),
        (K.Key_C, 1), (K.Key_X, 1), (K.Key_V, 1), (K.Key_V, 1), (K.Key_D, 1), (K.Key_A, 1), (K.Key_Left, 0), (K.Key_Right, 0),
        (K.Key_Left, 2), (K.Key_Right, 2), (K.Key_Home, 0), (K.Key_End, 0), (K.Key_Up, 0), (K.Key_Down, 0), (K.Key_Left, 4),
        (K.Key_Right, 4), (K.Key_M, 0), (K.Key_Plus, 0), (K.Key_Minus, 0), (K.Key_0, 0), (K.Key_F, 0), (K.Key_S, 1), (K.Key_S, 3),
        (K.Key_N, 1), (K.Key_O, 1), (K.Key_I, 1), (K.Key_E, 1), (K.Key_F1, 0), (K.Key_Escape, 0), (K.Key_Tab, 0), (K.Key_Return, 0)]
MODS = [M.NoModifier, M.ControlModifier, M.ShiftModifier, M.ControlModifier | M.ShiftModifier, M.AltModifier]
WORDS = ["Hola", "", "0", "-5", "99999999", "1,5", "1.5", "ñandú 🎉 é", "سلام", "x" * 400, "<b>a</b>", "%s {n} \\", "00:01:02", "  "]
KINDS = (QAbstractButton, QComboBox, QAbstractSpinBox, QLineEdit, QPlainTextEdit, QTabBar, QAbstractSlider, timeline.Timeline,
         stage.Stage, library.Card, style.Tiles)


class _Log(list):
    def append(self, s):
        super().append(s)
        if os.environ.get("CC_CUENTA"):         # para saber qué hacía cuando algo se escribe en la consola o se cierra de golpe
            print("·", s, file=sys.stderr, flush=True)


class Monkey(unittest.TestCase):
    def setUp(self):
        i18n._use(os.environ.get("CC_LANG", "es"))
        base.look()
        semilla = int(os.environ.get("CC_SEMILLA", 1))
        self.r, self.log, self.bad, self.deep = random.Random(semilla), _Log(), {}, 0
        roto, subs = os.path.join(base.TMP, "roto.mp4"), os.path.join(base.TMP, "s.srt")
        self.files = [base.video("v.mp4", 4), base.video("mudo.mp4", 2, 360, 640, audio=False), base.sound("m.wav", 5), base.photo(), roto, subs]
        with open(roto, "wb") as f:
            f.write(b"esto no es un video" * 99)
        with open(subs, "w", encoding="utf-8") as f:
            f.write("1\n00:00:00,500 --> 00:00:02,000\nHola\n\n2\n00:00:02,000 --> 00:00:03,000\nAdiós\n")
        self.out = os.path.join(base.TMP, "salida")
        os.makedirs(self.out, exist_ok=True)
        mono, r = self, self.r

        def nada(*a, **k):
            pass

        class Menu(QMenu):
            def exec(self, *a):
                q = [x for x in self._todas(self) if x.isEnabled() and not x.isSeparator()]
                if q and r.random() < .85:
                    x = r.choice(q)
                    mono.log.append(f"menú «{x.text()}»")
                    x.trigger()

            def _todas(self, m):
                return [y for x in m.actions() for y in (self._todas(x.menu()) if x.menu() else [x])]

        def pone(*a):
            p = mock.patch.object(*a)
            p.start()
            self.addCleanup(p.stop)
        for m in (A, home, library, timeline, style):
            pone(m, "QMenu", Menu)
        pone(forms.Dialog, "exec", lambda d: mono.dialog(d))
        pone(QFileDialog, "getOpenFileNames", lambda *a, **k: (r.sample(self.files, r.randint(0, 3)), ""))
        pone(QFileDialog, "getOpenFileName", lambda *a, **k: (r.choice([*self.files, "", self.project()]), ""))
        pone(QFileDialog, "getExistingDirectory", lambda *a, **k: r.choice(["", self.out]))
        pone(QFileDialog, "getSaveFileName", lambda s, ti, n, f: (r.choice(["", os.path.join(self.out, os.path.basename(n))]), ""))
        pone(QColorDialog, "getColor", lambda *a, **k: QColor(r.choice(["", "#12ab34", "#80ffffff"])))
        pone(dialogs.QDesktopServices, "openUrl", nada)
        pone(A.QProcess, "startDetached", nada)
        pone(A.shortcut, "create", nada)
        pone(A.shortcut, "remove", nada)
        pone(A.uninstall, "remove_when_closed", nada)
        pone(utils, "open_file", nada)
        for n, m in list(sys.modules.items()):
            for f in ("open_folder", "open_file"):
                if n.startswith("studio.") and hasattr(m, f):
                    pone(m, f, nada)
        pone(sys, "excepthook", lambda *a: self.fallo(*a))
        pone(threading, "excepthook", lambda a: self.fallo(a.exc_type, a.exc_value, a.exc_traceback))
        pone(A.Window, "close", nada)
        self.w = A.Window()
        self.w.resize(*map(int, os.environ.get("CC_TAMANO", "1366,740").split(",")))
        self.w.show()
        self.w.activateWindow()
        self.w.player.volume = 0
        self.w.doc.notice.connect(lambda s, malo: self.log.append(f"{'ERROR' if malo else 'aviso'}: {s}"))
        self.w.jobs.trouble.connect(lambda s: self.log.append(f"ERROR de trabajo: {s}"))
        base.wait(150)

    def tearDown(self):
        self.w.leaving = True
        for x in QApplication.topLevelWidgets():
            if x is not self.w:
                x.close()
        QWidget.close(self.w)
        self.w.deleteLater()
        base.wait(50)
        settings.set("lang", "es")

    def fallo(self, tipo, valor, tb):
        q = traceback.extract_tb(tb)
        q = [f for f in q if "AutoSuite" in f.filename] or list(q)
        k = f"{tipo.__name__} @ {os.path.basename(q[-1].filename)}:{q[-1].lineno}" if q else f"{tipo.__name__}: {valor}"
        if k not in self.bad:
            self.bad[k] = "".join(traceback.format_exception(tipo, valor, tb)[-7:]) + "   antes: " + " → ".join(self.log[-8:])

    def project(self):
        q = [os.path.join(self.out, f) for f in os.listdir(self.out) if f.endswith(A.EXT)]
        return self.r.choice(q) if q else ""

    def dialog(self, d):
        if self.deep > 2:
            return 0
        self.deep += 1
        self.log.append(f"ventana «{d.windowTitle()}»")
        d.show()
        base.wait(20)
        for _ in range(self.r.randint(0, 6)):
            if not d.isVisible():
                break
            self.act(d)
        r = 0 if d.isVisible() else QDialog.result(d)
        if d.isVisible():
            d.reject()
        self.deep -= 1
        base.wait(5)
        d.deleteLater()         # como la de verdad: se suelta cuando quien la abrió ya leyó lo que quería
        return r

    def act(self, top):
        """Una acción cualquiera de las que esa ventana tiene a la vista."""
        r, clases = self.r, {}
        try:
            for x in top.findChildren(QWidget):
                if x.isVisible() and x.isEnabled() and x.window() is top and not isinstance(x, QScrollBar) and not x.visibleRegion().isEmpty():
                    c = next((c for c in KINDS if isinstance(x, c)), None)
                    if c:
                        clases.setdefault(c, []).append(x)
            if top is self.w and r.random() < .25 or not clases:
                k, m = r.choice(KEYS)
                self.log.append(f"tecla {k.name[4:]}+{m}")
                f = QApplication.focusWidget()
                QTest.keyClick(f if f and r.random() < .3 else top, k, MODS[m])
            else:
                self.touch(r.choice(clases[r.choice(list(clases))]))
        except Exception as e:
            if "already deleted" not in str(e):     # el control desapareció al pulsarlo: es cosa del mono
                self.fallo(*sys.exc_info())
        base.wait(r.choice((1, 1, 5, 30)))

    def touch(self, x):
        r, z = self.r, x.visibleRegion().boundingRect()

        def pt():
            return QPoint(r.randint(z.left(), z.right()), r.randint(z.top(), z.bottom()))
        self.log.append(f"{type(x).__name__} «{(x.text() if isinstance(x, QAbstractButton) else '') or x.toolTip()[:30]}»")
        if isinstance(x, QAbstractButton):
            QTest.mouseClick(x, B.LeftButton, M.NoModifier, z.center())
        elif isinstance(x, QComboBox):
            if x.count():
                i = r.randrange(x.count())
                x.setCurrentIndex(i)
                x.activated.emit(i)
        elif isinstance(x, QTabBar):
            x.setCurrentIndex(r.randrange(max(1, x.count())))
        elif isinstance(x, (QLineEdit, QAbstractSpinBox, QPlainTextEdit)):
            x.setFocus()
            x.selectAll()
            s = r.choice(WORDS)
            if isinstance(x, QPlainTextEdit):
                x.insertPlainText(s)
            elif isinstance(x, QLineEdit):
                x.insert(s)
            elif s.isascii() and len(s) < 20:
                QTest.keyClicks(x, s)
            QTest.keyClick(x, r.choice((K.Key_Return, K.Key_Tab, K.Key_Up, K.Key_Escape)))
        elif isinstance(x, QAbstractSlider):
            x.setValue(r.randint(x.minimum(), x.maximum()))
        else:
            q = r.random()
            if q < .15:
                QTest.mouseDClick(x, B.LeftButton, M.NoModifier, pt())
            elif q < .3:
                p = pt()
                QTest.mousePress(x, B.RightButton, M.NoModifier, p)
                QTest.mouseRelease(x, B.RightButton, M.NoModifier, p)
            elif q < .4:
                p = QPointF(pt())
                QApplication.sendEvent(x, QWheelEvent(p, x.mapToGlobal(p), QPoint(), QPoint(0, r.choice((-120, 120))), B.NoButton,
                                                      r.choice(MODS[:3]), Qt.ScrollPhase.NoScrollPhase, False))
            else:
                m = r.choice(MODS[:3])
                QTest.mousePress(x, B.LeftButton, m, pt())
                for _ in range(r.randint(0, 5)):
                    QTest.mouseMove(x, pt())
                    if r.random() < .1:         # una tecla a medio arrastre
                        k, n = r.choice(KEYS[:26])
                        self.log.append(f"arrastrando, tecla {k.name[4:]}+{n}")
                        QTest.keyClick(self.w, k, MODS[n])
                    base.wait(1)
                QTest.mouseRelease(x, B.LeftButton, m, pt())

    def drop(self):
        """Trae algo de la biblioteca, o archivos del explorador, y lo suelta en cualquier sitio."""
        r, m = self.r, QMimeData()
        q = [(x.drag, i["key"]) for x in self.w.library.findChildren(style.Tiles) if x.drag for i in x.items if "key" in i]
        if q and r.random() < .7:
            tipo, k = r.choice([x for x in q if x[0] == r.choice(q)[0]] or q)
            m.setData(style.MIME, f"{tipo}\n{k}".encode())
        else:
            tipo, k = "archivos", r.sample(self.files, r.randint(1, 3))
            m.setUrls([QUrl.fromLocalFile(f) for f in k])
        x = r.choice([self.w.timeline, self.w.timeline, self.w.stage] if tipo != "archivos" else [self.w.timeline, self.w.stage, self.w])
        self.log.append(f"soltar {tipo} {k if tipo != 'archivos' else [os.path.basename(f) for f in k]} en {type(x).__name__}")

        def pt():
            return QPoint(r.randrange(max(1, x.width())), r.randrange(max(1, x.height())))
        co, izq, no = Qt.DropAction.CopyAction, B.LeftButton, M.NoModifier
        try:
            QApplication.sendEvent(x, QDragEnterEvent(pt(), co, m, izq, no))
            for _ in range(r.randint(1, 3)):
                p = pt()
                QApplication.sendEvent(x, QDragMoveEvent(p, co, m, izq, no))
                base.wait(1)
            QApplication.sendEvent(x, QDropEvent(QPointF(p), co, m, izq, no))
        except Exception:
            self.fallo(*sys.exc_info())
        base.wait(10)

    def sane(self):
        for tr in self.w.doc.project.tracks:
            x = 0.0
            for c in tr.clips:
                self.assertGreater(c.dur, 0, self.log[-8:])
                self.assertGreaterEqual(c.start, x - 1e-3, ("clips encimados", self.log[-8:]))
                x = c.end

    def test_monkey(self):
        self.w.receive(self.files[:4])
        base.until(lambda: self.w.doc.project.duration > 0)
        fin, n = time.monotonic() + float(os.environ.get("CC_MONO", 20)), 0
        while time.monotonic() < fin:
            n += 1
            full = self.w.full
            if self.r.random() < .06 and self.w.page == "editor" and not full:
                self.drop()
            self.act(full if full and full.isVisible() else self.w)
            self.sane()
            if len(self.w.jobs.queue) > 2:
                self.w.jobs.cancel()
            if n % 40 == 0:
                self.w.go(self.r.choice(("inicio", "editor", "editor", "editor", "herramientas")))
            if len(list(self.w.doc.project.clips())) > 60:
                self.w.doc.new()
            if not self.w.doc.project.duration and self.r.random() < .1:
                self.w.receive([self.files[self.r.randrange(4)]])
        print(f"{n} acciones, semilla {os.environ.get('CC_SEMILLA', 1)}, {len(self.bad)} fallos", file=sys.stderr)
        self.assertFalse(self.bad, "\n\n" + "\n\n".join(self.bad.values()))


if __name__ == "__main__":
    unittest.main()
