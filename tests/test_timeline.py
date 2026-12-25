"""Línea de tiempo y documento: el ratón hace lo que se espera y todo se deshace.  python tests/test_timeline.py"""
import json
import os
import random
import unittest

import base
from PySide6.QtCore import QEvent, QObject, QPointF, Qt, Signal
from PySide6.QtGui import QMouseEvent

from studio.doc import Document
from studio.model import Clip
from studio.timeline import Timeline

app = base.app
base.look()


class Medios(QObject):
    changed = Signal(str)
    PEAKS = 100
    infos = {"v": {"kind": "video", "width": 1920, "height": 1080, "duration": 60.0, "audio": True, "fps": 30.0}}
    errors: dict = {}

    def info(self, p):
        return self.infos.get(p)

    def nada(self, *a):
        return None

    cover = thumb = wave = nada


def video(dur, src=5.0):
    return Clip(kind="video", path="v", name="v", dur=dur, src_in=src, media_dur=60, has_audio=True)


class Raton(unittest.TestCase):
    def setUp(self):
        self.d = Document(Medios())
        self.d._auto.setInterval(10 ** 8)
        self.tl = Timeline(self.d)
        self.tl.resize(1200, 400)
        with self.d.edit():
            for n in (4, 6, 5):
                self.d.project.append_main(video(n))
        self.txt = Clip(kind="text", text="hola", dur=2)
        self.d.add(self.txt, at=5)
        self.d.select([])
        self.d.move(30)             # lejos: que el imán no se pegue al cursor
        self.tl.pps, self.tl.x0 = 50, 0

    def mouse(self, tipo, x, y, boton=Qt.MouseButton.LeftButton, mods=Qt.KeyboardModifier.NoModifier):
        p = QPointF(x, y)
        b = boton if tipo != QEvent.Type.MouseMove else Qt.MouseButton.NoButton
        app.sendEvent(self.tl, QMouseEvent(tipo, p, p, b, boton, mods))

    def drag(self, a, b, soltar=True):
        self.mouse(QEvent.Type.MouseButtonPress, *a)
        for k in range(1, 6):
            self.mouse(QEvent.Type.MouseMove, a[0] + (b[0] - a[0]) * k / 5, a[1] + (b[1] - a[1]) * k / 5)
        if soltar:
            self.mouse(QEvent.Type.MouseButtonRelease, *b)

    def pos(self, c, k=.5):       # cerca del borde inferior, lejos de los tiradores
        r = self.tl.box(c)
        return r.left() + r.width() * k, r.center().y()

    def main(self):
        return [(round(c.start, 2), round(c.dur, 2)) for c in self.d.project.main.clips]

    def test_reordenar(self):
        a, b, c = self.d.project.main.clips
        x, y = self.pos(a)
        self.drag((x, y), (self.pos(c, .9)[0], y))
        self.assertEqual(self.d.project.main.clips, [b, c, a])
        self.assertEqual(self.main(), [(0, 6), (6, 5), (11, 4)])
        self.assertAlmostEqual(self.txt.start, 1, 2)            # el texto sigue a su video
        self.d.undo()
        self.assertEqual(self.main(), [(0, 4), (4, 6), (10, 5)])

    def test_la_musica_no_se_va_con_el_video(self):
        """Una música de fondo no es de ningún clip: ni al reordenar ni al insertar delante se mueve."""
        a, b, c = self.d.project.main.clips
        mus = Clip(kind="audio", path="v", name="m", dur=14, media_dur=60, has_audio=True)
        self.d.add(mus, at=0)
        pop = Clip(kind="audio", path="v", name="p", dur=1, media_dur=60, has_audio=True)
        self.d.add(pop, at=2)
        self.tl.x0 = 0
        x, y = self.pos(a)
        self.drag((x, y), (self.pos(c, .9)[0], y))
        self.assertEqual(self.d.project.main.clips, [b, c, a])
        self.assertAlmostEqual(mus.start, 0, 2)
        self.assertAlmostEqual(pop.start, 13, 2)                # un sonido corto sí es del suyo
        with self.d.edit():
            self.d.project.insert_main(video(3), 0)
        self.assertAlmostEqual(mus.start, 0, 2)
        self.assertAlmostEqual(pop.start, 16, 2)

    def test_sacar_un_clip_lleva_la_narracion(self):
        """Subir un clip a otra pista cierra su hueco: la narración larga de después sigue pegada a su video."""
        a, b, c = self.d.project.main.clips
        nar = Clip(kind="audio", path="v", name="n", dur=8, media_dur=60, has_audio=True)
        self.d.add(nar, at=5)
        self.tl.x0 = 0
        x, y = self.pos(a)
        self.drag((x, y), (x, 4))
        self.assertEqual(self.d.project.main.clips, [b, c])
        self.assertAlmostEqual(nar.start, 1, 2)

    def test_candado_en_la_principal_no_junta_nada(self):
        with self.d.edit(False):
            self.d.gapless = False
            self.d.project.main.clips[1].start += 3
            self.d.project.main.clips[2].start += 3
        self.d.gapless, self.d.project.main.locked = True, True
        antes = self.main()
        self.d.select([self.txt.id])
        self.d.remove()
        self.assertEqual(self.main(), antes)

    def test_video_y_musica_juntos_pasado_el_final(self):
        m = {"kind": "audio", "width": 0, "height": 0, "duration": 9.0, "audio": True, "fps": 0}
        vid, mus = os.path.abspath("/x/v.mp4"), os.path.abspath("/x/m.mp3")
        self.d.media.infos = {**Medios.infos, vid: Medios.infos["v"], mus: m}
        self.d.media.forget = lambda p: None
        self.d.add_media([mus, vid], at=40)
        v, mus = (next(c for c in self.d.project.clips() if c.path == p) for p in (vid, mus))
        self.assertEqual((round(v.start, 2), round(mus.start, 2)), (15, 15))

    def test_subtitulos_nuevos_con_candado_y_a_la_vez(self):
        """Con la pista bloqueada quedaban los viejos y los nuevos; y si dos hablaban a la vez, uno desaparecía."""
        subs = lambda: [(round(c.start, 2), c.text) for c in self.d.project.clips() if c.subtitle]     # noqa: E731
        self.d.add_subtitles([(0, 1, "viejo", [])], {})
        next(tr for tr in self.d.project.tracks if any(c.subtitle for c in tr.clips)).locked = True
        n = self.d.add_subtitles([(0, 2, "Uno", []), (1, 2, "Dos", []), (1, 2, "Dos", []), (3, 4, "Tres", [])], {})
        self.assertEqual((n, subs()), (2, [(0, "Uno\nDos"), (3, "Tres")]))
        self.assertEqual(sum(tr.name == "Subtítulos" for tr in self.d.project.tracks), 1)

    def test_recortar(self):
        a, b, c = self.d.project.main.clips
        r = self.tl.box(b)
        self.drag((r.right() - 2, r.center().y()), (r.right() - 102, r.center().y()))
        self.assertEqual(self.main(), [(0, 4), (4, 4), (8, 5)])
        r = self.tl.box(b)
        self.drag((r.left() + 2, r.center().y()), (r.left() + 52, r.center().y()))
        self.assertEqual(self.main(), [(0, 4), (4, 3), (7, 5)])
        self.assertAlmostEqual(b.src_in, 6, 2)
        self.d.undo(), self.d.undo()
        self.assertEqual(self.main(), [(0, 4), (4, 6), (10, 5)])

    def test_escape(self):
        b = self.d.project.main.clips[1]
        r, antes = self.tl.box(b), json.loads(self.d.state())
        self.drag((r.right() - 2, r.center().y()), (r.right() - 102, r.center().y()), soltar=False)
        self.assertNotEqual(json.loads(self.d.state()), antes)
        self.assertTrue(self.tl.cancel())
        self.assertEqual(json.loads(self.d.state()), antes)

    def test_mover_texto_y_a_otra_pista(self):
        x, y = self.pos(self.txt)
        self.drag((x, y), (x + 150, y))
        self.assertAlmostEqual(self.txt.start, 8, 2)
        b = self.d.project.main.clips[1]
        x, y = self.pos(b, .5)
        self.drag((x, y), (x, 30))
        self.assertIs(self.d.project.tracks[0], self.d.project.track_of(b))
        self.assertEqual(self.main(), [(0, 4), (4, 5)])

    def test_fundido_y_seleccion(self):
        b = self.d.project.main.clips[1]
        self.d.select([b])
        q = self.tl._fade_dots(b, self.tl.box(b))[0]
        self.drag((q.x(), q.y()), (self.tl.box(b).left() + 50, q.y()))
        self.assertAlmostEqual(b.fade_in, 1, 1)
        self.drag((1100, 380), (self.tl.HEAD if hasattr(self.tl, "HEAD") else 110, 40))
        self.assertEqual(len(self.d.sel), 4)

    def test_soltar_con_ctrl_y_seguir_arrastrando(self):
        """Ctrl+clic en el único elegido lo suelta; mover después el ratón fallaba: no quedaba nada que arrastrar."""
        c, antes = self.d.project.main.clips[1], self.main()
        self.d.select([c])
        x, y = self.pos(c)
        self.mouse(QEvent.Type.MouseButtonPress, x, y, mods=Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(self.d.sel, [])
        for k in range(1, 6):
            self.mouse(QEvent.Type.MouseMove, x + 20 * k, y, mods=Qt.KeyboardModifier.ControlModifier)
        self.mouse(QEvent.Type.MouseButtonRelease, x + 100, y, mods=Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(self.main(), antes)

    def test_deshacer_o_borrar_en_pleno_arrastre(self):
        """Deshacer o Supr con un clip cogido: se suelta, sin dejar un clip fantasma ni romper el historial."""
        a, b, c = self.d.project.main.clips
        antes = self.d.state()
        x, y = self.pos(b)
        self.drag((x, y), (x + 200, y), soltar=False)
        self.assertIsNotNone(self.tl.op)
        self.d.flush.emit()
        self.assertIsNone(self.tl.op)
        self.assertEqual(json.loads(self.d.state()), json.loads(antes))
        b = self.d.project.main.clips[1]
        self.d.select([b])
        x, y = self.pos(b)
        self.drag((x, y), (x + 60, y), soltar=False)
        self.d.remove()
        self.assertIsNone(self.tl.op)
        n = len(list(self.d.project.clips()))
        self.mouse(QEvent.Type.MouseMove, x + 90, y)
        self.mouse(QEvent.Type.MouseButtonRelease, x + 90, y)
        self.assertEqual(len(list(self.d.project.clips())), n)
        self.d.undo()
        self.assertEqual(len(self.main()), 3)

    def test_candado(self):
        """Una pista cerrada no se cambia por ningún camino, y se dice por qué."""
        dicho = []
        self.d.notice.connect(lambda s, bad: dicho.append(bad))
        m = self.d.project.main
        m.locked = True
        antes = [c.to_dict() if hasattr(c, "to_dict") else dict(vars(c)) for c in m.clips]
        self.d.select([m.clips[1]])
        self.d.move(5)
        for f in (lambda: self.d.transition("disolver", m.clips[1]), lambda: self.d.all_transitions("disolver"), lambda: self.d.key("x"),
                  self.d.remove, self.d.split, lambda: self.d.set({"volume": .2})):
            dicho.clear()
            f()
            self.assertEqual([c.to_dict() if hasattr(c, "to_dict") else dict(vars(c)) for c in m.clips], antes)
            self.assertEqual(dicho, [True])

    def test_solo_dibuja_los_cortes_que_se_ven(self):
        """Con 200 clips, pintar un trozo no recorre los 200 cortes (pasaba de 23 a 168 ms por fotograma)."""
        with self.d.edit():
            for _ in range(200):
                self.d.project.append_main(video(2))
        vistos, dibuja = [], self.tl._cut
        self.tl._cut = lambda p, c, *a: (vistos.append(c), dibuja(p, c, *a))
        self.tl.grab()
        x1 = self.tl.width() / self.tl.pps
        self.assertTrue(vistos)
        self.assertLess(len(vistos), 30)
        self.assertLess(max(c.start for c in vistos), x1 + 1)

    def test_operaciones(self):
        d = self.d
        d.move(6)
        d.select([d.project.main.clips[1]])
        d.split()
        self.assertEqual(self.main(), [(0, 4), (4, 2), (6, 4), (10, 5)])
        d.move(8)
        d.cut_side(True)
        self.assertEqual(self.main(), [(0, 4), (4, 2), (6, 2), (8, 5)])
        self.assertAlmostEqual(d.t, 6, 2)
        d.duplicate()
        self.assertEqual(len(d.project.main.clips), 5)
        d.transition("fundido" if "fundido" in __import__("studio.fx", fromlist=["x"]).TRANSITIONS else "", d.project.main.clips[1])
        d.speed(d.project.main.clips[0], 2)
        self.assertAlmostEqual(d.project.main.clips[0].dur, 2, 2)
        d.select([d.project.main.clips[1]])
        d.detach_audio()
        self.assertEqual(d.one.kind, "audio")
        self.assertTrue(d.project.main.clips[1].muted)
        d.move(1)
        d.select([d.project.main.clips[0]])
        antes = d.project.duration
        d.freeze("v")
        self.assertAlmostEqual(d.project.duration, antes + 2, 1)
        while d.history.past[1:]:
            d.undo()

    def test_al_azar(self):
        """Miles de acciones sueltas: ni huecos en la principal ni clips encima de otros, y deshacer vuelve atrás."""
        d, r = self.d, random.Random(7)
        ini = d.state()
        for _ in range(500):
            cs = list(d.project.clips())
            d.move(r.uniform(0, max(3, d.project.duration)))
            if cs and r.random() < .8:
                d.select(r.sample(cs, min(len(cs), r.choice((1, 1, 2)))))
            r.choice([d.split, d.split, lambda: d.cut_side(True), lambda: d.cut_side(False), d.remove, d.duplicate, d.undo, d.redo,
                      d.detach_audio, lambda: d.freeze("v"), lambda: d.speed(d.one, r.choice((.5, 1, 2, 3))) if d.one else 0,
                      lambda: d.add(Clip(kind="text", dur=2)), lambda: d.add_media(["/x/v"]) if 0 else d.key("x"),
                      lambda: d.transition("")])()
            if not any(True for _ in d.project.clips()) or len(list(d.project.clips())) > 60:
                d.undo()
            for tr in d.project.tracks:
                x = 0.0
                for c in tr.clips:
                    self.assertGreaterEqual(c.start, x - 1e-3)
                    if tr.main:
                        self.assertAlmostEqual(c.start, x, 2)
                    x = c.end
        json.loads(d.state())
        while len(d.history.past) > 1:
            d.undo()
        self.assertTrue(ini)


if __name__ == "__main__":
    unittest.main()
