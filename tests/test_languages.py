"""
Abre la app entera en otro idioma: nada en español en pantalla y ningún texto cortado.

    python tests/test_languages.py          en inglés
    CC_LANG=ar python tests/test_languages.py       en el que se diga; `CC_LANG=todos`, los trece
    CC_ANCHO=125 …                          con las letras un 25 % más anchas: en Windows lo son, y lo que aquí cabe justo allí se corta
"""
import os
import re
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

import base
import numpy as np

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QFontDatabase, QImage
from PySide6.QtWidgets import (QAbstractButton, QComboBox, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QScrollArea, QTabBar,
                               QTextEdit, QToolButton, QWidget)

from core import i18n, performance, settings

LANG = os.environ.get("CC_LANG", "en")
ANCHO = int(os.environ.get("CC_ANCHO", 0))
if LANG == "todos":     # cada idioma, en su proceso: la app solo abre uno
    def uno(x):
        ancho = ANCHO or (sys.platform == "linux" and (135 if x in ("ar", "fa", "hi") else 108))    # las que pone el sistema varían más
        return x, subprocess.run([sys.executable, *sys.argv], env=os.environ | {"CC_LANG": x, "CC_ANCHO": str(int(ancho))},
                                 capture_output=True, encoding="utf-8", errors="replace")

    mal = []
    with ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as e:
        for x, r in e.map(uno, [x for x in i18n.LANGUAGES if x != "es"]):
            print(f"{i18n.LANGUAGES[x]} ({x}): {'MAL' if r.returncode else 'bien'}", flush=True)
            if r.returncode:
                mal.append(x)
                print(r.stderr[-6000:], flush=True)
    sys.exit(f"MAL EN: {mal}" if mal else 0)
WORDS, FALTAN = i18n.words(LANG), set()


class Apunta(dict):
    """Las traducciones, que apuntan lo que se les pide y no tienen."""

    def get(self, k, d=None):
        if k not in self and re.search(r"[^\W\d_]{2}", str(k)):
            FALTAN.add(k)
        return super().get(k, d)


settings.set("lang", LANG)
i18n.load_lang()
i18n._words = Apunta(WORDS)
base.look()

from studio import app as A  # noqa: E402
from studio import dialogs  # noqa: E402
from studio.inspector import TABS  # noqa: E402
from studio.library import PAGES  # noqa: E402
from studio.style import Section, label  # noqa: E402
from studio.tools import TOOLS  # noqa: E402

# Palabras que delatan al español. En los idiomas parecidos sobran (el portugués también dice «que» y «para»): ahí basta con
# que no salga ningún texto que tenga traducción.
ES = re.compile(r"[áéíóúñ¿¡]|\b(el|los|las|una?|del|con|para|por|que|se|tu|tus|cada|más|sin|solo|clips? de)\b| y ", re.I) \
    if LANG in ("en", "tr", "el", "ja", "zh", "hi", "ar", "fa") else re.compile(r"[¿¡]|\b(los|las|del|más)\b", re.I)
DEJAR = {"Qhero", *i18n.LANGUAGES.values(), *WORDS.values(), *QFontDatabase.families()}      # en Mac hay una letra «Chalkboard SE»


def texts(w: QWidget):
    for x in [w, *w.findChildren(QWidget)]:
        yield x, x.toolTip()
        yield x, x.windowTitle()
        yield x, x.accessibleName()
        if isinstance(x, (QLabel, QAbstractButton)):
            yield x, re.sub(r"<[^>]+>", " ", x.text())
        if isinstance(x, QTabBar):
            for i in range(x.count()):
                yield x, x.tabText(i)
        for a in x.actions():
            yield x, a.text()
        if isinstance(x, QComboBox):
            for i in range(x.count()):
                yield x, x.itemText(i)
        if isinstance(x, (QLineEdit, QTextEdit, QPlainTextEdit)):
            yield x, x.placeholderText()


class Language(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if ANCHO:
            f = base.app.font()
            f.setStretch(ANCHO)
            base.app.setFont(f)
            base.app.setStyleSheet(base.app.styleSheet() + " ")      # con el mismo texto Qt no vuelve a mirar la letra
        cls.w = A.Window()
        cls.w.resize(1366, 720)
        cls.w.show()
        cls.v, cls.s, cls.f = base.video(), base.sound(), base.photo()
        base.wait(300)

    @classmethod
    def tearDownClass(cls):
        cls.w.leaving = True
        cls.w.close()

    def check(self, w, donde):
        base.wait(120)
        malos, cortos = set(), set()
        for x, s in texts(w):
            s = s.strip()
            s = s if s in DEJAR else s.replace("\n", " ")      # los paneles parten en dos líneas lo que no cabe
            if s and s not in DEJAR and (WORDS.get(s, s) != s or ES.search(s)):
                malos.add(s[:90])
        for x in w.findChildren(QWidget):
            if x.isVisible() and x.width() > 1 and isinstance(x, (QLabel, QPushButton)) and x.text() and not (isinstance(x, QLabel) and x.wordWrap()):
                pide = x.fontMetrics().horizontalAdvance(re.sub(r"<[^>]+>", "", x.text()).split("\n")[0])
                if pide > x.contentsRect().width() + 1 and "…" not in x.text():
                    cortos.add(f"{x.text()[:60]} ({pide} > {x.contentsRect().width()})")
            if isinstance(x, QToolButton) and x.isVisible() and x.text() and x.sizeHint().width() > x.width():
                cortos.add(f"{x.text()} ({x.sizeHint().width()} > {x.width()})")
        for x in w.findChildren(QScrollArea):
            if x.isVisible() and x.widget() and x.widget().width() > x.viewport().width():
                cortos.add(f"panel de {x.viewport().width()} px con {x.widget().width()} px dentro")
        self.assertFalse(malos, f"en español, en {donde}")
        self.assertFalse(cortos, f"no cabe, en {donde}")

    def test_every_language_keeps_its_name(self):
        """Con la app en indonesio, el español salía como «Spanyol» y no había quien lo encontrara."""
        d = dialogs.PrefsDialog(self.w, self.w.jobs)
        self.addCleanup(d.close)
        self.assertEqual([d.lang.itemText(i) for i in range(d.lang.count())], list(i18n.LANGUAGES.values()))
        self.assertEqual(self.w.lang.text(), i18n.LANGUAGES[LANG])
        vistos = []
        with mock.patch.object(A, "QMenu", type("Menu", (A.QMenu,), {"exec": lambda m, *_: vistos.extend(x.text() for x in m.actions())})):
            self.w._lang_menu()
        self.assertEqual(vistos, list(i18n.LANGUAGES.values()))

    def test_pages(self):
        for p in ("inicio", "herramientas", "editor"):
            with self.subTest(p):
                self.w.go(p)
                self.check(self.w, p)

    def test_tools(self):
        self.w.go("herramientas")
        self.addCleanup(self.w.resize, 1366, 720)
        for ancho in (1366, 1024):      # 1024 es lo que queda en un portátil con Windows agrandado: «Limpiar y cortar» se salía
            self.w.resize(ancho, 720)
            for x in TOOLS:
                with self.subTest(x.key, ancho=ancho):
                    self.w.tools.open(x.key)
                    for q in self.w.tools.pages[x.key].findChildren(Section):
                        q.open(True)
                    self.check(self.w.tools, x.key)

    def test_editor(self):
        w, d = self.w, self.w.doc
        w.go("editor")
        for p in PAGES:
            with self.subTest(p):
                w.library.show_page(p)
                self.check(w.library, p)
        w.receive([self.v])
        self.assertTrue(base.until(lambda: d.project.duration > 1))
        for k, c in (("texto", "titulo"), ("forma", "rect")):
            w.put(k, c, 0.5, None)
        d.add_media([self.s, self.f])
        self.assertTrue(base.until(lambda: len(list(d.project.clips())) >= 5), len(list(d.project.clips())))
        for c in list(d.project.clips()):
            d.select([c.id])
            for tab in TABS[c.kind]:
                with self.subTest(f"{c.kind} {tab}"):
                    w.inspector.show_tab(tab)
                    self.check(w.inspector, f"inspector {c.kind} {tab}")
        d.select([])
        self.check(w, "editor con clips")

    def test_dialogs(self):
        w = self.w
        w.receive([self.v]) if not w.doc.project.duration else None
        base.until(lambda: w.doc.project.duration > 1)
        for nom, f in (("exportar", lambda: dialogs.ExportDialog(w, w.doc, w.jobs)), ("donar", lambda: dialogs.DonateDialog(w)),
                       *((f"acerca {i}", lambda i=i: dialogs.AboutDialog(w, i)) for i in range(4)),
                       *((f"ayuda {i}", lambda i=i: dialogs.HelpDialog(w, i)) for i in range(2)),
                       ("ajustes", lambda: dialogs.PrefsDialog(w, w.jobs)), ("ajustes con gráfica", lambda: dialogs.PrefsDialog(w, w.jobs))):
            gpu = {"kind": "directml", "name": "DirectX 12", "vram": 0} if "gráfica" in nom else {"kind": "", "name": "", "vram": 0}
            with self.subTest(nom), mock.patch.object(performance, "gpu", lambda gpu=gpu: gpu):
                x = f()
                x.show()
                base.wait(400)
                try:
                    self.check(x, nom)
                finally:
                    x.close()

    def test_direction(self):
        """En árabe y en persa la ventana se da la vuelta, pero el tiempo sigue yendo de izquierda a derecha."""
        w = self.w
        w.go("editor")
        base.wait(100)
        x = lambda q: q.mapTo(w, QPoint(0, 0)).x()  # noqa: E731
        self.assertEqual(x(w.library) > x(w.inspector), LANG in i18n.RTL)
        self.assertEqual(x(w.library.bar) > x(w.library.stack), LANG in i18n.RTL)
        for q in (w.timeline, w.stage, w.transport):
            self.assertEqual(q.layoutDirection(), Qt.LayoutDirection.LeftToRight, q)

    def test_letters_are_whole(self):
        """Con una letra que mide mal su altura, el hindi perdía los signos de encima. El 2 % es el borde suavizado."""
        def ink(text, margin):
            q = label(text, "title", True)
            q.setStyleSheet("background:#000; color:#fff;")
            q.setMargin(margin)
            q.setFixedWidth(300 + 2 * margin)
            q.resize(q.width(), q.heightForWidth(q.width()))
            im = q.grab().toImage().convertToFormat(QImage.Format.Format_Grayscale8)
            return int((np.frombuffer(im.constBits(), np.uint8).reshape(im.height(), -1)[:, :im.width()] > 90).sum())
        for x in sorted(i18n.words(LANG).values(), key=len)[-300::15] or ["Ñandú, Ángel"]:
            self.assertGreater(ink(x, 0), ink(x, 12) * .98, x)

    @unittest.skipUnless(LANG in i18n.RTL, "solo al escribir de derecha a izquierda")
    def test_last_letter_of_a_line(self):
        """Qt corre cada renglón el ancho de un espacio: la última letra se cortaba por la izquierda."""
        x, mal = max(i18n.words(LANG).values(), key=len), []
        for w in range(200, 320, 2):
            q = label(x, "soft", True)
            q.setStyleSheet("background:#000; color:#fff;")
            q.resize(w, q.heightForWidth(w))
            im = q.grab().toImage().convertToFormat(QImage.Format.Format_Grayscale8)
            if any(im.pixelColor(0, y).lightness() > 60 for y in range(im.height())):
                mal.append(w)
        self.assertEqual(mal, [])

    @unittest.skipUnless(LANG == "en", "con el inglés basta")
    def test_messages(self):
        for es, en in (("Exportando… 40 %", "Exporting… 40 %"), ("({}/{}) foto.jpg".format(1, 3), "(1/3) foto.jpg"),
                       ("Trozo 2 de 5...", "Piece 2 of 5..."), ("ffmpeg error:\nuna\ndos", "ffmpeg error:\nuna\ndos"),
                       ("No se pudo descargar: la página respondió con el error 503. Inténtalo más tarde.",
                        "Could not download: the site answered with error 503. Try again later."),
                       ("algo desconocido", "algo desconocido")):
            self.assertEqual(i18n.tp(es), en)


    def test_zz_all_translated(self):
        """Va la última: todo lo que las otras pidieron traducir tiene su traducción."""
        self.maxDiff = None
        propios = {"503", "una\ndos", self.v, self.s, self.f, *QFontDatabase.families()}       # Mac descubre letras sobre la marcha
        self.assertEqual(sorted(k[:80] for k in FALTAN if k not in propios | DEJAR), [])


if __name__ == "__main__":
    unittest.main()
