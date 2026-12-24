"""Abre la app entera en inglés: nada en español en pantalla y ningún texto cortado.  python tests/test_english.py"""
import re
import unittest
from unittest import mock

import base

from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import (QAbstractButton, QComboBox, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QScrollArea, QTabBar,
                               QTextEdit, QWidget)

from core import i18n, performance, settings
from core.lang_en import EN

FALTAN = set()


class Apunta(dict):
    """El diccionario inglés, que apunta lo que se le pide y no tiene."""

    def get(self, k, d=None):
        if k not in self and re.search(r"[^\W\d_]{2}", str(k)):
            FALTAN.add(k)
        return super().get(k, d)


i18n._EN = Apunta(EN)
settings.set("lang", "en")
i18n.load_lang()
base.look()

from studio import app as A  # noqa: E402
from studio import dialogs  # noqa: E402
from studio.inspector import TABS  # noqa: E402
from studio.library import PAGES  # noqa: E402
from studio.style import Section  # noqa: E402
from studio.tools import TOOLS  # noqa: E402

ES = re.compile(r"[áéíóúñ¿¡]|\b(el|los|las|una?|del|con|para|por|que|se|tu|tus|cada|más|sin|solo|clips? de)\b| y ", re.I)
DEJAR = {"Español", "Qhero", *EN.values(), *QFontDatabase.families()}      # en Mac hay una letra «Chalkboard SE»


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


class English(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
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
            if s and s not in DEJAR and (EN.get(s, s) != s or ES.search(s)):
                malos.add(s[:90])
        for x in w.findChildren(QWidget):
            if x.isVisible() and x.width() > 1 and isinstance(x, (QLabel, QPushButton)) and x.text() and not (isinstance(x, QLabel) and x.wordWrap()):
                pide = x.fontMetrics().horizontalAdvance(re.sub(r"<[^>]+>", "", x.text()).split("\n")[0])
                if pide > x.contentsRect().width() + 1 and "…" not in x.text():
                    cortos.add(f"{x.text()[:60]} ({pide} > {x.contentsRect().width()})")
        for x in w.findChildren(QScrollArea):
            if x.isVisible() and x.widget() and x.widget().width() > x.viewport().width():
                cortos.add(f"panel de {x.viewport().width()} px con {x.widget().width()} px dentro")
        self.assertFalse(malos, f"en español, en {donde}")
        self.assertFalse(cortos, f"no cabe, en {donde}")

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

    def test_messages(self):
        for es, en in (("Exportando… 40 %", "Exporting… 40 %"), ("({}/{}) foto.jpg".format(1, 3), "(1/3) foto.jpg"),
                       ("Trozo 2 de 5...", "Piece 2 of 5..."), ("ffmpeg error:\nuna\ndos", "ffmpeg error:\nuna\ndos"),
                       ("No se pudo descargar: la página respondió con el error 503. Inténtalo más tarde.",
                        "Could not download: the site answered with error 503. Try again later."),
                       ("algo desconocido", "algo desconocido")):
            self.assertEqual(i18n.tp(es), en)


    def test_zz_all_translated(self):
        """Va la última: todo lo que las otras pidieron traducir tiene su inglés."""
        self.maxDiff = None
        propios = {"503", "una\ndos", self.v, self.s, self.f, *QFontDatabase.families()}       # Mac descubre letras sobre la marcha
        self.assertEqual(sorted(k[:80] for k in FALTAN if k not in propios | set(EN.values()) | DEJAR), [])


if __name__ == "__main__":
    unittest.main()
