"""La ventana entera usada como la usa una persona: atajos, menús, guardar, exportar, tema.  python tests/test_window.py"""
import json
import os
import subprocess
import sys
import time
import unittest
from unittest import mock

import base
from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, Qt, QTimer, QUrl
from PySide6.QtGui import QDropEvent, QIcon, QKeyEvent, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QCheckBox, QMenu, QPushButton, QScrollArea, QWidget

from core import settings
from studio import app as A
from studio import dialogs, forms, style
from studio.model import Clip, Project
from studio.presets import SUBS

K, M = Qt.Key, Qt.KeyboardModifier


class _Menu(QMenu):
    seen = []

    def exec(self, *a):
        self.seen.append([x.text() for x in self.actions() if x.text()])


class Window(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base.look()
        cls.video, cls.music = base.video("v.mp4", 6), base.sound("m.wav", 8, gaps=False)

    def setUp(self):
        self.w = A.Window()
        self.w.resize(1366, 740)
        self.w.show()
        self.w.activateWindow()
        self.w.player.volume = 0
        self.w._nag = lambda: None
        self.said = []
        self.w.doc.notice.connect(lambda s, bad: self.said.append((s, bad)))
        self.w.jobs.trouble.connect(lambda s: self.said.append((s, True)))
        base.wait(150)
        self.d = self.w.doc

    def tearDown(self):
        self.w.leaving = True
        self.w.close()
        self.w.deleteLater()
        base.wait(50)

    def key(self, k, m=M.NoModifier):
        QTest.keyClick(self.w, k, m)
        base.wait(40)

    def load(self):
        self.w.receive([self.video])
        self.assertTrue(base.until(lambda: self.d.project.duration > 0), "el video no entró")
        base.wait(200)

    def test_report_button(self):
        """P18: «Reportar un error» está siempre a la vista y abre la página de contacto; lo mismo desde las ventanas."""
        with mock.patch.object(dialogs.QDesktopServices, "openUrl") as abre:
            for v in (self.w, dialogs.HelpDialog(self.w), dialogs.AboutDialog(self.w)):
                v.show()
                b = next(b for b in v.findChildren(QPushButton) if b.text() == "Reportar un error")
                for k in ("inicio", "editor", "herramientas") if v is self.w else ("",):
                    if k:
                        self.w.go(k)
                    self.assertTrue(b.isVisible())
                b.click()
        self.assertEqual([c.args[0].toString() for c in abre.call_args_list], ["https://qhero.net/contactanos/"] * 3)

    def test_language_button(self):
        """El idioma se cambia desde cualquier página. Con un trabajo en marcha espera, y arrepentirse vale."""
        self.addCleanup(settings.set, "lang", "es")
        for k in ("inicio", "editor", "herramientas"):
            self.w.go(k)
            self.assertTrue(self.w.lang.isVisible())
        with mock.patch.object(self.w, "close") as cierra, mock.patch.object(A.QProcess, "startDetached") as abre:
            self.w._lang("es")
            self.assertFalse(abre.called)
            with mock.patch.object(self.w.jobs, "queue", [1]):
                self.w._lang("fr")
                self.assertEqual((settings.get("lang"), abre.called), ("fr", False))
                self.w._lang("es")
                self.assertEqual(settings.get("lang"), "es")
            with mock.patch.object(A, "_unlock"):
                self.w._lang("ja")
            self.assertEqual((settings.get("lang"), abre.call_count, cierra.call_count), ("ja", 1, 1))
        self.w.leaving = False

    def test_looking_at_settings_saves_nothing(self):
        """Abrir Ajustes dejaba fijado el nivel de potencia que solo se estaba proponiendo."""
        settings._load().pop("level", None)
        d = dialogs.PrefsDialog(self.w, self.w.jobs)
        d.close_ok()
        self.assertIsNone(settings.get("level"))
        self.assertFalse(d.restart)

    def test_keys(self):
        d, w = self.d, self.w
        self.load()
        self.assertEqual(w.page, "editor")
        self.key(K.Key_End)
        self.assertAlmostEqual(d.t, 6, delta=.05)
        self.key(K.Key_Home)
        self.key(K.Key_Right)
        self.assertAlmostEqual(d.t, 1 / 30, delta=.001)
        self.key(K.Key_Right, M.ShiftModifier)
        self.assertAlmostEqual(d.t, 1.033, delta=.02)
        w.transport.go(2)
        self.key(K.Key_S)
        self.assertEqual(len(d.project.main.clips), 2)
        self.key(K.Key_Down)
        self.assertAlmostEqual(d.t, 6, delta=.05)
        self.key(K.Key_Up)
        self.assertAlmostEqual(d.t, 2, delta=.05)
        self.key(K.Key_Z, M.ControlModifier)
        self.assertEqual(len(d.project.main.clips), 1)
        self.key(K.Key_Y, M.ControlModifier)
        self.assertEqual(len(d.project.main.clips), 2)
        d.select([d.project.main.clips[0].id])
        self.key(K.Key_C, M.ControlModifier)
        self.key(K.Key_End)
        self.key(K.Key_V, M.ControlModifier)
        self.assertEqual(len(d.project.main.clips), 3)
        self.key(K.Key_Delete)
        self.assertEqual(len(d.project.main.clips), 2)
        self.key(K.Key_M)
        self.assertEqual(len(d.project.markers), 1)
        w.put("texto", "titulo", 1.0, None)
        a, i = d.one.start, d.one.id
        self.key(K.Key_Right, M.AltModifier)
        self.assertAlmostEqual(d.project.clip(i).start, a + 1 / 30, delta=.002)
        # Escribir en un cuadro de texto no puede disparar atajos.
        w.inspector.focus_text()
        base.wait(50)
        QTest.keyClicks(w.inspector.edit, "Sss q w m")
        base.wait(80)
        self.assertEqual(len(d.project.main.clips), 2)
        self.assertEqual(d.one.text, "Sss q w m")

    def test_play_and_full_screen(self):
        self.load()
        self.w.transport.go(0)
        self.key(K.Key_Space)
        self.assertTrue(base.until(lambda: self.d.t > .3), "no avanza")
        self.key(K.Key_Space)
        self.assertFalse(self.w.player.playing)
        self.w.fullscreen()
        self.assertTrue(base.until(lambda: self.w.full is not None and self.w.full.img is not None, 4000))
        QTest.keyClick(self.w.full, K.Key_Escape)
        base.wait(200)
        self.assertIsNone(self.w.full)

    def test_everything_can_be_added(self):
        self.load()
        self.w.transport.go(2)
        self.d.split()
        antes = len(list(self.d.project.clips()))
        for tipo, k in (("transicion", "disolver"), ("filtro", "cine"), ("efecto", "vhs"), ("animacion", "anim_in|zoom"),
                        ("texto", "titulo"), ("forma", "rect"), ("sonido", "pop"), ("medio", self.music)):
            self.w.put(tipo, k, 2.0, None)
            base.wait(50)
        self.assertGreaterEqual(len(list(self.d.project.clips())), antes + 4)
        self.assertEqual([s for s, bad in self.said if bad], [])
        with mock.patch.object(A, "QMenu", _Menu):
            for c in [*self.d.project.clips()][:4]:
                self.w._clip_menu(c, QPoint(0, 0))
            self.w._clip_menu(None, QPoint(0, 0))
            self.w._file_menu()
            self.w._level_menu()
        self.assertTrue(all(_Menu.seen), "un menú salió vacío")

    def test_music_goes_under_the_video(self):
        self.w.receive([self.music, self.video])
        self.assertTrue(base.until(lambda: len(list(self.d.project.clips())) == 2))
        self.assertEqual({c.kind: c.start for c in self.d.project.clips()}, {"video": 0, "audio": 0})

    def test_drop_with_the_mouse(self):
        m = QMimeData()
        m.setUrls([QUrl.fromLocalFile(self.video)])
        self.w.dropEvent(QDropEvent(QPointF(400, 300), Qt.DropAction.CopyAction, m, Qt.MouseButton.LeftButton, M.NoModifier))
        self.assertTrue(base.until(lambda: self.d.project.duration > 5))

    def test_save_open_recover(self):
        self.load()
        d, w, f = self.d, self.w, os.path.join(base.TMP, "mi proyecto ñ.clearcut")
        settings.set("recent", [])
        d.autosave()
        self.assertTrue(os.path.exists(A.autosave_file()))
        with mock.patch.object(forms, "save_file", lambda *a, **k: f), mock.patch.object(A.forms, "save_file", lambda *a, **k: f):
            self.key(K.Key_S, M.ControlModifier)
        base.wait(200)
        self.assertTrue(os.path.exists(f))
        self.assertFalse(d.dirty)
        self.assertFalse(os.path.exists(A.autosave_file()), "el rescate sobra después de guardar")
        w.go("inicio")
        base.wait(200)
        self.assertEqual(len(w.home.tiles.items), 1)
        n = d.project.duration
        w.new("9:16")
        self.assertEqual(d.project.height, 1920)
        w.open(f)
        self.assertAlmostEqual(d.project.duration, n, delta=.01)
        malo = os.path.join(base.TMP, "malo.clearcut")
        for s in ("{no", '{"app":"otra"}', "[]", '{"app":"clearcut","version":1,"tracks":7}', ""):
            with open(malo, "w", encoding="utf-8") as o:
                o.write(s)
            antes = len(self.said)
            with mock.patch.object(w, "say", lambda s, bad=False: self.said.append((s, bad))):
                w.open(malo)
            self.assertTrue(self.said[antes:] and self.said[-1][1], f"sin aviso con {s!r}")
            self.assertAlmostEqual(d.project.duration, n, delta=.01)

    def test_export_and_cancel(self):
        self.load()
        listo = []
        a, b = (os.path.join(base.TMP, n) for n in ("sale.mp4", "sale2.mp4"))
        with mock.patch.object(dialogs, "exported", lambda p, o: listo.append(o)):
            D = dialogs.ExportDialog(self.w, self.d, self.w.jobs)
            D.form.set_values({"height": 480, "quality": "ligera"})
            D.path = a
            D.go()
            self.assertTrue(base.until(lambda: not self.w.jobs.queue, 90000))
            self.assertEqual(listo, [a])
            self.assertGreater(os.path.getsize(a), 1000)
            D = dialogs.ExportDialog(self.w, self.d, self.w.jobs)
            D.path = b
            D.go()
            base.until(lambda: self.w.jobs.now and self.w.jobs.now.p > 0, 15000)
            self.w.jobs.cancel()
            self.assertTrue(base.until(lambda: not self.w.jobs.queue, 8000))
        self.assertEqual([x for x in os.listdir(base.TMP) if x.startswith(("sale2", ".clearcut-"))], [], "quedaron restos al cancelar")

    def test_changing_the_format_never_replaces_another_file(self):
        """Regla 27: se eligió «x.mp4»; al pasar a MP3 no se pisa un «x.mp3» que ya estaba."""
        self.load()
        ajeno = os.path.join(base.TMP, "mio.mp3")
        open(ajeno, "w").close()
        D = dialogs.ExportDialog(self.w, self.d, self.w.jobs)
        D.path = os.path.join(base.TMP, "mio.mp4")
        open(D.path, "w").close()
        self.assertEqual(D.out(), D.path, "este sí lo eligió la persona")
        D.form.set_values({"format": "mp3"})
        self.assertEqual(os.path.splitext(D.out())[1], ".mp3")
        self.assertNotEqual(D.out(), ajeno)
        D.reject()
        for f in (ajeno, D.path):
            os.unlink(f)

    def test_text_width_by_hand_never_stops_wrapping(self):
        """Estirar el cuadro a tope lo ponía en «sin partir» y la frase se salía de golpe."""
        self.load()
        self.w.library.add_text("titulo")
        base.wait(100)
        s, c = self.w.stage, self.d.one
        w, _, centro, _ = s.geometry_of(c)
        borde = QPoint(round(centro.x() + w / 2), round(centro.y()))
        self.assertEqual(s._grab(QPointF(borde))[2], "e")
        QTest.mousePress(s, Qt.MouseButton.LeftButton, pos=borde)
        for x in (20, 60, s.width() * 2):
            base.app.sendEvent(s, QMouseEvent(QEvent.Type.MouseMove, QPointF(borde.x() + x, borde.y()), QPointF(borde.x() + x, borde.y()),
                                              Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton, M.NoModifier))
        QTest.mouseRelease(s, Qt.MouseButton.LeftButton, pos=borde)
        self.assertGreater(c.wrap, 1)
        self.assertLess(c.wrap, 2)

    def test_export_with_a_missing_file_asks(self):
        """Exportar en negro sin decir nada es lo peor que puede pasar: se pregunta, y se puede volver."""
        self.load()
        self.d.project.main.clips[0].path = os.path.join(base.TMP, "ya-no-esta.mp4")
        for k, lanzados in (("no", 0), ("", 0), ("si", 1)):
            with mock.patch.object(forms, "choose", return_value=k) as pregunta, mock.patch.object(self.w.jobs, "run") as run:
                D = dialogs.ExportDialog(self.w, self.d, self.w.jobs)
                D.path = os.path.join(base.TMP, "negro.mp4")
                D.go()
            self.assertIn("ya-no-esta.mp4", pregunta.call_args[0][2])
            self.assertEqual(run.call_count, lanzados, k)

    def test_export_where_it_cannot_write(self):
        """Se dice en la misma ventana, y esa carpeta no se recuerda para la próxima vez."""
        self.load()
        settings.set("export_dir", base.TMP)
        archivo = os.path.join(base.TMP, "no-es-carpeta")
        open(archivo, "w").close()
        D = dialogs.ExportDialog(self.w, self.d, self.w.jobs)
        D.path = os.path.join(archivo, "dentro", "x.mp4")
        with mock.patch.object(self.w.jobs, "run") as run:
            D.go()
        self.assertFalse(run.called)
        self.assertIn("no se puede guardar", D.note.text())
        self.assertEqual(settings.get("export_dir"), base.TMP)
        D.reject()

    def test_a_new_title_is_seen_and_ready_to_type(self):
        """Recién puesto: el visor lo enseña, y las letras van al texto (la S cortaba el clip y la M ponía marcas)."""
        self.load()
        self.w.transport.go(1)
        for k in ("titulo", "creditos"):
            self.w.library.add_text(k)
            base.wait(100)
            c = self.d.one
            self.assertEqual(c.kind, "text")
            self.assertTrue(c.start < self.d.t < c.end, "el cursor quedó donde aún no se ve")
            self.assertTrue(self.w.inspector.edit.hasFocus())
            clips = len(list(self.d.project.clips()))
            for letra in "sm":
                QTest.keyClicks(base.app.focusWidget(), letra)
            base.wait(50)
            self.assertEqual((c.text, len(list(self.d.project.clips())), self.d.project.markers), ("sm", clips, []))

    def test_texts_fit_in_a_narrow_canvas(self):
        """En 9:16 los estilos se salían de la pantalla: ahora entran enteros, también el rótulo, que va a un lado."""
        from studio.presets import TEXTS
        self.d.format(1080, 1920)
        comp, W = self.w.library.samples.comp, 1080
        for k in TEXTS:
            self.w.library.add_text(k)
            c = self.d.one
            w, _, cx, _, _ = comp.geometry(c, c.dur / 2, W, 1920)
            sombra = .06 * W        # el borde de la imagen lleva sitio para la sombra
            self.assertGreaterEqual(cx - w / 2, -sombra, k)
            self.assertLessEqual(cx + w / 2, W + sombra, k)

    def test_after_importing_everything_fits(self):
        """Tras añadir varios, elegido solo el primero (Suprimir borraba todos) y la línea de tiempo entera a la vista."""
        otro = base.video("v2.mp4", 90, w=160, h=90, fps=10, audio=False)
        self.w.receive([self.video, otro])
        self.assertTrue(base.until(lambda: self.d.project.duration > 90))
        base.wait(200)
        self.assertEqual([c.path for c in self.d.clips()], [self.video])
        tl = self.w.timeline
        self.assertLessEqual(tl.box(self.d.project.main.clips[-1]).right(), tl.width())

    def test_second_split(self):
        """S, mover el cursor y otra vez S: el trozo de la derecha queda elegido y se vuelve a partir."""
        self.load()
        self.d.select([self.d.project.main.clips[0].id])
        for s in (2, 4):
            self.w.transport.go(s)
            self.w.setFocus()
            self.key(K.Key_S)
        self.assertEqual([round(c.start) for c in self.d.project.main.clips], [0, 2, 4])

    def test_tools_fit_in_a_small_screen(self):
        """A 1024 px los ajustes de «Limpiar y cortar» quedaban tapados por la derecha (en los demás idiomas lo mira test_languages)."""
        self.w.resize(1024, 700)
        self.w.go("herramientas")
        for k, p in self.w.tools.pages.items():
            self.w.tools.open(k)
            for q in p.findChildren(style.Section):
                q.open(True)
            base.wait(100)
            for s in p.findChildren(QScrollArea):
                if s.isVisible():
                    self.assertLessEqual(s.widget().width(), s.viewport().width(), k)

    def test_paused_picture_gets_sharp(self):
        """Lo que se pinta pequeño para ir rápido (mover el cursor) se repite entero en cuanto se para."""
        self.load()
        vistas = []                     # (ancho, segundo); se espera a verlas, no un tiempo fijo: hay equipos lentos
        self.w.player.frame.connect(lambda im, s: vistas.append((im.width(), round(s, 2))))
        self.w.timeline.seek.emit(2.0, True)

        def nitida():
            anchos = [w for w, s in vistas if s == 2]
            return anchos and anchos[-1] > min(anchos)
        self.assertTrue(base.until(nitida), f"no volvió a pintarse entera: {vistas}")
        n = len(vistas)
        base.wait(500)
        self.assertEqual(len(vistas), n, "quieto, no debe seguir pintando")

    def test_proposed_name(self):
        """Al exportar se propone el nombre del primer video, no «Mi video» para todos."""
        self.assertTrue(self.d.idea)
        self.load()
        self.assertTrue(os.path.basename(dialogs.ExportDialog(self.w, self.d, self.w.jobs).out()).startswith("v"))

    def test_theme_and_language_reopen_with_the_work(self):
        self.load()
        with mock.patch.object(A.QProcess, "startDetached") as lanza, mock.patch.object(A, "LOCK", mock.Mock()):
            self.w._again()
        prog, args = lanza.call_args[0]
        self.assertEqual(prog, sys.executable)
        self.assertEqual(args[1:], ["--seguir"])
        with open(A.autosave_file(), encoding="utf-8") as f:
            self.assertIn("v.mp4", json.dumps(json.load(f)))

    def test_full_disk_does_not_lose_the_work(self):
        self.load()
        with mock.patch("studio.model.tempfile.mkstemp", side_effect=OSError(28, "lleno")), \
                mock.patch.object(A.QProcess, "startDetached") as lanza:
            self.assertFalse(self.d.autosave())
            self.assertFalse(self.d.autosave())
            self.assertEqual(len([s for s, b in self.said if b]), 1, "se avisa una vez, no cada 15 segundos")
            self.w._again()
        self.assertFalse(lanza.called or self.w.leaving, "se cerraba sin haber guardado")

    def test_recovered_project_keeps_its_file(self):
        self.load()
        f = os.path.join(base.TMP, "origen.clearcut")
        self.d.save(f)
        self.d.dirty = True
        self.assertTrue(self.d.autosave())
        self.w._load(A.autosave_file(), True)
        self.assertEqual((self.d.path, self.d.dirty), (f, True))

    def test_rescue_of_a_second_window(self):
        """El trabajo de una ventana que no pudo ser la única también se ofrece al volver a abrir; el de una viva, no."""
        self.load()
        with mock.patch.object(A.doc, "RESCUE", "recuperar-1.clearcut"):
            self.assertTrue(self.d.autosave())
            otra = A.autosave_file()
        self.d.new()
        self.d.discard_autosave()
        viva = A._lock_file(otra + ".lock")
        self.assertTrue(viva.tryLock(0))
        with mock.patch.object(A.forms, "choose", return_value="si") as pide:
            self.w.begin([])
            self.assertFalse(pide.called)
            viva.unlock()
            self.w.begin([self.music])          # y el archivo con que se abrió tampoco se pierde
            self.assertEqual(pide.call_count, 1)
        self.assertTrue(base.until(lambda: {c.kind for c in self.d.project.clips()} == {"video", "audio"}))
        self.assertFalse(os.path.exists(otra))

    def test_a_rescue_that_cannot_be_deleted_asks_once(self):
        self.load()
        self.assertTrue(self.d.autosave())
        with mock.patch.object(A.forms, "choose", return_value="no") as pide, mock.patch.object(self.d, "discard_autosave"):
            self.w.begin([])
        self.assertEqual(pide.call_count, 1)

    def test_opened_with_the_same_project_it_recovers(self):
        self.load()
        f = os.path.join(base.TMP, "mismo.clearcut")
        self.d.save(f)
        self.d.add(Clip(kind="text", text="nuevo", dur=1), at=0)
        self.assertTrue(self.d.autosave())
        self.d.dirty = False
        with mock.patch.object(A.forms, "choose", return_value="si") as pide:
            self.w.begin([f])
        self.assertEqual((pide.call_count, self.d.path, self.d.dirty), (1, f, True))
        self.assertIn("nuevo", [c.text for c in self.d.project.clips()])

    def test_another_computer_is_asked_first(self):
        f = os.path.join(base.TMP, "red.clearcut")
        d = Project.new().to_dict()
        d["tracks"][0]["clips"] = [{"kind": "video", "path": "//equipo-raro/v/a.mp4", "dur": 2}]
        with open(f, "w", encoding="utf-8") as o:
            json.dump(d, o)
        for r, n in (("no", 0), ("si", 1)):
            with mock.patch.object(A.forms, "choose", return_value=r) as pide:
                self.w._load(f)
            self.assertEqual((pide.call_count, len(list(self.d.project.clips()))), (1, n))
        self.assertIn("equipo-raro", settings.get("servers"))
        self.assertEqual(next(self.d.project.clips()).path, "//equipo-raro/v/a.mp4")

    def test_two_quick_double_clicks(self):
        """La segunda copia encuentra a la primera aunque aún no haya ventana, y lo que manda no se pierde."""
        args = ["--x"]

        def otra(f):            # la segunda copia, en su propio proceso como en la vida real
            return subprocess.Popen([sys.executable, "-c", "import sys; from studio import app as A; sys.exit(A._only(sys.argv[1:]) is not None)", f],
                                    cwd=os.path.join(base.ROOT, "AutoSuite"))

        def entregado(p):
            return base.until(lambda: p.poll() is not None, 30000) and p.returncode == 0
        with mock.patch.object(A, "LOCK", None):
            srv = A._only(args)
            self.assertIsNotNone(srv)
            uno = A.LOCK
            self.assertFalse(A._hand_over([self.video]), "nadie contesta: no se puede dar por entregado")
            p = otra(self.video)
            time.sleep(2)
            A._listen(self.w, srv, args)
            self.assertTrue(entregado(p))
            self.assertTrue(base.until(lambda: self.video in args, 3000))
            self.w.ready = True
            self.assertTrue(entregado(otra(self.video)))
            self.assertTrue(base.until(lambda: self.d.project.duration > 0))
            n = len(list(self.d.project.clips()))
            aviso = dialogs.DonateDialog(self.w)
            aviso.open()
            self.assertTrue(entregado(otra(self.music)))
            base.wait(500)
            self.assertEqual(len(list(self.d.project.clips())), n)
            aviso.reject()              # al cerrar la pregunta entran los que esperaban
            self.assertTrue(base.until(lambda: len(list(self.d.project.clips())) == n + 1, 3000))
            srv.close()
            with mock.patch.object(A.doc, "RESCUE", A.doc.RESCUE), mock.patch.object(A.QLockFile, "tryLock", return_value=False):
                A._only([])         # la otra no contesta: se abre sin tocar su rescate
                self.assertNotIn("recuperar.clearcut", A.autosave_file())
            uno.unlock()

    def test_light_theme(self):
        try:
            style.apply(base.app, "claro")
            w = A.Window()
            w.resize(1366, 740)
            w.show()
            w.go("editor")
            base.wait(200)
            self.assertGreater(w.grab().toImage().pixelColor(5, 60).lightness(), 180)
            w.leaving = True
            w.close()
        finally:
            style.apply(base.app, "oscuro")

    def test_comma_and_dot_both_work(self):
        s = style.Slider("x", 0, 10, 1, dec=2)
        s.show()
        for tecla in (",", "."):
            s.num.setFocus()
            s.num.selectAll()
            for ch in f"2{tecla}5":
                base.app.sendEvent(s.num, QKeyEvent(QKeyEvent.Type.KeyPress, 0, M.NoModifier, ch))
            s.num.interpretText()
            self.assertAlmostEqual(s.num.value(), 2.5)

    # ── lo que encontraron los revisores en la ventana ──

    def text(self, s="uno", **k):
        c = Clip(kind="text", text=s, dur=2, **k)
        self.d.add(c, at=k.pop("start", 0))
        return c

    def test_marks_move_the_cursor(self):
        """Marca siguiente y anterior llevan el cursor a la marca (y el visor va detrás)."""
        self.load()
        c, ins = self.d.project.main.clips[0], self.w.inspector
        self.d.select([c])
        for s in (1, 3):
            self.w.transport.go(s)
            ins._mark()
        self.w.transport.go(2)
        ins._jump(1)
        self.assertAlmostEqual(self.d.t, 3, delta=.03)
        ins._jump(-1)
        self.assertAlmostEqual(self.d.t, 1, delta=.03)

    def test_undo_right_after_typing(self):
        """Escribir y deshacer enseguida quita solo lo escrito, no el texto entero."""
        c = self.text("hola")
        self.d.select([c])
        base.wait(50)
        self.w.inspector.edit.setPlainText("hola mundo")
        self.assertEqual(self.d.one.text, "hola mundo")
        self.d.undo()
        self.assertEqual([x.text for x in self.d.project.clips()], ["hola"])

    def test_text_goes_back_to_its_own_place(self):
        """«Volver al principio» deja los subtítulos abajo, no en mitad de la pantalla."""
        self.d.add_subtitles([(0, 1, "a", []), (1, 2, "b", [])], dict(list(SUBS.values())[0][1]))
        cs = [c for c in self.d.project.clips() if c.subtitle]
        y = cs[0].y
        self.assertGreater(y, .2)
        self.d.select([cs[0]])
        self.w.inspector._set("y", -.3)
        self.assertAlmostEqual(cs[1].y, -.3)
        self.w.inspector._to_new(["y"])
        self.assertEqual([round(c.y, 3) for c in cs], [round(y, 3)] * 2)

    def test_dragging_a_subtitle_moves_all(self):
        self.d.add_subtitles([(0, 1, "primero", []), (1, 2, "segundo", [])], dict(list(SUBS.values())[0][1]))
        a, b = [c for c in self.d.project.clips() if c.subtitle]
        st = self.w.stage
        self.w.transport.go(.5)
        self.d.select([a])
        base.wait(300)
        o, p = b.y, st.geometry_of(a)[2].toPoint()
        QTest.mousePress(st, Qt.MouseButton.LeftButton, M.NoModifier, p)
        for k in (10, 30, 60):
            QTest.mouseMove(st, p - QPoint(0, k))
        QTest.mouseRelease(st, Qt.MouseButton.LeftButton, M.NoModifier, p - QPoint(0, 60))
        self.assertLess(b.y, o - .05)
        self.assertAlmostEqual(a.y, b.y)

    def test_enter_leaves_the_number(self):
        """Tras escribir un número e Intro, las teclas vuelven a ser del editor."""
        self.load()
        self.d.select(self.d.project.main.clips[:1])
        s = next(s for s in self.w.inspector.findChildren(style.Slider) if s.isVisible())
        s.num.setFocus()
        QTest.keyClick(s.num, K.Key_Return)
        self.assertFalse(s.num.hasFocus())

    def test_keys_belong_to_the_focused_control(self):
        self.load()
        w = self.w
        with mock.patch.object(A.QApplication, "focusWidget", lambda: w.library.buttons["texto"]):
            self.assertTrue(w._own_key("Space"))
            self.assertTrue(w._own_key("Del"))
            self.assertFalse(w._own_key("S"))
        self.assertEqual(w.library.page, "texto")
        s = style.Slider("x", 0, 10, 5)
        with mock.patch.object(A.QApplication, "focusWidget", lambda: s.bar):
            v = s.bar.value()
            self.assertTrue(w._own_key("Right"))
            self.assertGreater(s.bar.value(), v)
        with mock.patch.object(A.QApplication, "focusWidget", lambda: w.timeline):
            self.assertFalse(w._own_key("Space") or w._own_key("Del") or w._own_key("Left"))

    def test_small_screens(self):
        """En pantallas pequeñas los mandos no se montan y los nombres de la barra se leen enteros."""
        w = self.w
        w.go("editor")
        for ancho, alto in ((1024, 600), (1280, 720), (1366, 740), (1600, 900)):
            w.resize(ancho, alto)
            base.wait(80)
            self.assertLessEqual(w.width(), ancho)
            fila = sorted((b for b in w.transport.findChildren(QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly) if b.isVisible()),
                          key=lambda b: b.x())
            for a, b in zip(fila, fila[1:]):
                self.assertLessEqual(a.geometry().right(), b.x(), f"{ancho}: mandos montados")
            self.assertLessEqual(fila[-1].geometry().right(), w.transport.width())
            for k, b in w.library.buttons.items():
                junto = b.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextBesideIcon
                texto = b.fontMetrics().horizontalAdvance(b.text())
                hace = (texto + b.iconSize().width() + 4, 20) if junto else (texto, b.iconSize().height() + b.fontMetrics().height())
                self.assertGreaterEqual(b.width(), hace[0], f"{ancho} {k}")
                self.assertGreaterEqual(b.height(), hace[1], f"{ancho} {k}")

    def test_closed_windows_leave_the_memory(self):
        """Cada ventana cerrada seguía viva hasta salir (15 veces Ajustes: 675 controles y 34 MB). Y lo escrito se lee igual."""
        def una():
            QTimer.singleShot(60, lambda: QApplication.activeModalWidget().accept())
            return forms.form(self.w, "x", "", "prueba", [forms.group("", forms.seg("alto", "x", 1080, {720: "720p", 1080: "1080p"}))], "x")
        una()
        base.wait(50)
        antes = len(QApplication.allWidgets())
        for _ in range(3):
            self.assertEqual(una(), {"alto": 1080})
            base.wait(50)
        self.assertEqual(len(QApplication.allWidgets()), antes)

    def test_choices_that_are_numbers(self):
        """Las opciones con número (720, 1080…) llegaban vacías a quien las escuchaba."""
        for cls in (style.Segment, style.Combo):
            oido = []
            x = cls({720: "720p", 1080: "1080p"}, 1080, oido.append)
            if cls is style.Segment:
                x.b[720].click()
            else:
                x.setCurrentIndex(0)
                x.activated.emit(0)
            self.assertEqual(oido, [720], cls.__name__)
            x.deleteLater()

    def test_several_choices_at_a_glance(self):
        """En una pantalla de portátil cada página del panel enseña al menos cuatro opciones (la de textos enseñaba una)."""
        self.w.go("editor")
        for k in ("texto", "transicion", "efecto", "filtro", "animacion", "forma"):
            self.w.library.show_page(k)
            base.wait(80)
            ti = self.w.library.stack.currentWidget().tiles
            alto = ti.parentWidget().height()
            self.assertGreaterEqual(sum(1 for i, r in zip(ti.items, ti.pos) if "key" in i and r.bottom() - 22 <= alto), 4, k)

    def test_eyedropper_shows_the_real_colour(self):
        """El cuentagotas enseña el color que hay que quitar y no cambia el clip si se cancela."""
        self.load()
        c, st = self.d.project.main.clips[0], self.w.stage
        self.d.select([c])
        self.d.set({"chroma": True, "chroma_color": "#00ff00"}, [c])
        self.w.inspector._pick()
        self.assertTrue(st.pick)
        self.assertFalse(next(self.w.player.project.clips()).chroma)
        self.assertTrue(self.d.project.main.clips[0].chroma)
        self.assertTrue(st.cancel())
        self.assertEqual((c.chroma, c.chroma_color), (True, "#00ff00"))
        self.assertTrue(next(self.w.player.project.clips()).chroma)
        self.w.inspector._pick()
        self.assertTrue(base.until(lambda: st.img is not None, 5000))
        QTest.mouseClick(st, Qt.MouseButton.LeftButton, M.NoModifier, st.canvas().center().toPoint())
        self.assertFalse(st.pick)
        self.assertNotEqual(c.chroma_color, "#00ff00")

    def test_filter_on_an_empty_spot_says_so(self):
        self.load()
        self.w.put("filtro", "cine", 20.0, None)
        self.assertEqual(self.d.project.main.clips[0].filter, "")
        self.w.put("filtro", "cine", None, None)
        self.assertEqual(self.d.project.main.clips[0].filter, "cine")

    def test_speed_of_several_is_one_step(self):
        self.load()
        self.w.transport.go(3)
        self.d.split()
        self.d.select(self.d.project.main.clips)
        self.w.inspector._speed(2)
        self.assertEqual([c.speed for c in self.d.project.main.clips], [2, 2])
        self.assertAlmostEqual(self.d.project.duration, 3, 1)
        self.d.undo()
        self.assertEqual([c.speed for c in self.d.project.main.clips], [1, 1])

    def test_arrows_follow_the_eye(self):
        """En árabe y persa la primera ficha está a la derecha: la flecha izquierda va a la siguiente."""
        for lado, tecla in ((Qt.LayoutDirection.LeftToRight, Qt.Key.Key_Right), (Qt.LayoutDirection.RightToLeft, Qt.Key.Key_Left)):
            w = style.Tiles()
            w.setLayoutDirection(lado)
            w.set_items([{"key": k, "label": k} for k in "abc"])
            w.resize(400, 200)
            w.over = 0
            QTest.keyClick(w, tecla)
            self.assertEqual(w.over, 1)

    def test_uninstall_says_if_a_key_stays(self):
        with mock.patch.object(A.forms, "ask", return_value=False) as pregunta, mock.patch.object(A.uninstall, "remove_when_closed") as quita, \
                mock.patch.object(A.shortcut, "remove"):
            self.w._erased(False)
            self.assertEqual((pregunta.call_count, quita.call_count, self.w.isVisible()), (1, 0, True))
            self.w._erased(True)
            self.assertEqual((pregunta.call_count, quita.call_count, self.w.isVisible()), (1, 1, False))

    def test_a_failure_while_drawing_does_not_close_the_app(self):
        """El pincel se quedaba abierto y Qt cerraba ClearCut de golpe, con el trabajo sin guardar."""
        w = style.Tiles()
        w.set_items([{"key": "a", "label": "A", "image": "esto no es una imagen"}])
        w.resize(300, 200)
        with self.assertRaises(AttributeError):
            w.grab()
        w.set_items([{"key": "a", "label": "A"}])
        self.assertFalse(w.grab().isNull())

    def test_colours_can_be_read(self):
        """Texto y avisos con contraste de 4,5 o más sobre los fondos de los dos temas (WCAG AA)."""
        def luz(h):
            v = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
            v = [x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4 for x in v]
            return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]
        try:
            for tema in ("oscuro", "claro"):
                style.apply(base.app, tema)
                for frente in ("text", "soft", "accent", "gold", "bad", "ok"):
                    for fondo in ("bg", "panel", "raised"):
                        a, b = sorted((luz(getattr(style.C, frente)), luz(getattr(style.C, fondo))), reverse=True)
                        self.assertGreaterEqual((a + .05) / (b + .05), 4.5, f"{tema}: {frente} sobre {fondo}")
        finally:
            style.apply(base.app, "oscuro")

    def test_a_box_is_seen_ticked_or_not(self):
        """En oscuro, la casilla sin marcar no se distinguía del fondo; ha de verse, y distinta de la marcada."""
        def luz(c):
            v = [x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4 for x in (c.redF(), c.greenF(), c.blueF())]
            return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]
        try:
            for tema in ("oscuro", "claro"):
                style.apply(base.app, tema)
                vistas = []
                for si in (False, True):
                    c = QCheckBox()
                    c.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                    c.setChecked(si)
                    c.resize(40, 40)
                    im = c.grab().toImage()
                    fondo = luz(im.pixelColor(im.width() - 2, 2))
                    tonos = [luz(im.pixelColor(x, y)) for x in range(im.width()) for y in range(im.height())]
                    vistas.append(sorted(tonos))
                    lejos = max((max(x, fondo) + .05) / (min(x, fondo) + .05) for x in tonos)
                    self.assertGreaterEqual(lejos, 3, f"{tema}: casilla {'marcada' if si else 'sin marcar'}")
                self.assertGreater(sum(abs(a - b) for a, b in zip(*vistas)), 20, tema)
                self.assertFalse(QIcon(f"clearcut:check-{tema}.svg").pixmap(14, 14).isNull(), tema)
        finally:
            style.apply(base.app, "oscuro")

    def test_preferences_are_kept(self):
        settings.set("form.prueba", {"x": 1})
        self.assertEqual(settings.get("form.prueba"), {"x": 1})


if __name__ == "__main__":
    unittest.main(verbosity=1)
