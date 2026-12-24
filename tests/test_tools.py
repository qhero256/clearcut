"""Las herramientas de la página «Herramientas»: prueba corta, proceso entero y resultado.  python tests/test_tools.py"""
import os
import unittest
import wave

import base

from studio.jobs import Jobs
from studio.media import info
from studio.tools import TOOLS, Tools


class ToolPages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base.look()
        cls.voice, cls.music = base.sound("voz.wav", 12), base.sound("musica.wav", 20, gaps=False)
        cls.video = base.video("v.mp4", 3)

    def setUp(self):
        self.jobs = Jobs()
        self.t = Tools(self.jobs)
        self.t.resize(1200, 700)
        self.t.show()

    def tearDown(self):
        self.t.close_all()
        self.jobs.close()
        self.t.close()
        self.t.deleteLater()
        base.wait(30)

    def page(self, key, path, **v):
        self.t.open(key, path)
        p = self.t.pages[key]
        if v:
            p.form.set_values(v)
        base.wait(30)
        self.assertTrue(p.b_go.isEnabled(), p.note.text())
        return p

    def made(self, p, press):
        """Pulsa el botón y devuelve los archivos del resultado."""
        press()
        self.assertTrue(base.until(lambda: p.job is None, 90000))
        base.wait(50)
        txt = [w.text() for w in p.out.parentWidget().findChildren(type(p.note)) if w.isVisible()]
        return txt

    def files(self, *mark):
        return sorted(f for f in os.listdir(base.TMP) if any(m in f for m in mark))

    def test_all_open_and_wait_for_a_file(self):
        for c in TOOLS:
            self.t.open(c.key)
            self.assertFalse(self.t.pages[c.key].b_go.isEnabled(), c.key)

    def test_clean_and_cut(self):
        p = self.page("limpieza", self.voice, enable_ai=False, enable_reafir=True, sound="full", split_audio_format="wav16")
        self.made(p, p.preview)
        self.assertTrue(p.tmp and os.path.exists(p.tmp), "no hubo prueba")
        self.assertTrue(p.view.ab.isVisible())
        self.made(p, p.start)
        f = self.files("(limpio)")
        self.assertEqual(f, ["voz (limpio).wav"])
        with wave.open(os.path.join(base.TMP, f[0])) as w:
            self.assertLess(w.getnframes() / w.getframerate(), 11.5)
        self.made(p, p.start)
        self.assertEqual(len(self.files("(limpio)")), 2, "la segunda vez pisó la primera")

    def test_clean_video(self):
        p = self.page("limpieza", self.video, enable_ai=False, sound="audio_only", output="video")
        self.made(p, p.start)
        i = info(os.path.join(base.TMP, "v (limpio).mp4"))
        self.assertAlmostEqual(i["duration"], 3, delta=.1)
        self.assertTrue(i["audio"])

    def test_music(self):
        p = self.page("musica", self.music, minutes=.5, ext=".mp3")
        self.made(p, p.preview)
        self.assertTrue(os.path.exists(p.tmp))
        self.made(p, p.start)
        self.assertAlmostEqual(info(os.path.join(base.TMP, "musica (0.5 min).mp3"))["duration"], 30, delta=.2)

    def test_loop(self):
        p = self.page("bucle", self.video, minutes=.2)
        self.made(p, p.start)
        self.assertAlmostEqual(info(os.path.join(base.TMP, "v (bucle 0.2 min).mp4"))["duration"], 12, delta=.2)

    def test_photos(self):
        d = os.path.join(base.TMP, "album")
        os.makedirs(d)
        for i in range(3):
            os.replace(base.photo(f"f{i}.png", 300 + i * 200, 400), os.path.join(d, f"f{i}.png"))
        p = self.page("fotos", d)
        self.made(p, p.preview)
        self.assertIsNotNone(p.view.im)
        self.made(p, p.start)
        from PIL import Image
        r = os.path.join(d, "ClearCut 1280x720")
        self.assertEqual(sorted(os.listdir(r)), ["f0.png", "f1.png", "f2.png"])
        self.assertEqual({Image.open(os.path.join(r, f)).size for f in os.listdir(r)}, {(1280, 720)})
        self.assertEqual(Image.open(os.path.join(d, "f0.png")).size, (300, 400), "tocó la original")

    def test_cancel_and_failure(self):
        p = self.page("musica", self.music, minutes=60)
        p.start()
        base.wait(1500)
        p.cancel()
        self.assertTrue(base.until(lambda: p.job is None, 8000))
        self.assertTrue(p.b_go.isVisible() and p.b_go.isEnabled())
        self.assertEqual(self.files("(60 min)"), [])
        roto = os.path.join(base.TMP, "roto.mp3")
        with open(roto, "wb") as f:
            f.write(b"esto no es musica" * 50)
        p = self.page("musica", roto)
        self.assertTrue(any("roto" in s or len(s) > 10 for s in self.made(p, p.start)))
        self.assertGreater(p.out.count(), 0, "falló sin decir nada")


class Placing(unittest.TestCase):
    """Llevar a su sitio lo que hace un trabajo."""

    def job(self, out, made):
        from studio.jobs import Job
        j = Job("x", {}, "x", out)
        j.near = os.path.join(base.TMP, ".clearcut-near")
        os.makedirs(j.near, exist_ok=True)
        for n in made:
            with open(os.path.join(j.near, n), "w") as f:
                f.write("nuevo")
        return j

    def test_hidden_name_and_busy_file(self):
        from unittest import mock

        from studio import jobs
        d = os.path.join(base.TMP, "sitio")
        os.makedirs(d, exist_ok=True)
        j = self.job(os.path.join(d, ".oculto.mp4"), [".oculto.mp4", ".resto"])
        self.assertEqual(j._place(os.path.join(j.near, ".oculto.mp4")), os.path.join(d, ".oculto.mp4"))
        self.assertEqual(os.listdir(d), [".oculto.mp4"])
        with open(os.path.join(d, "a.mp4"), "w") as f:
            f.write("viejo")
        real = os.replace

        def ocupado(a, b):
            if b == os.path.join(d, "a.mp4"):
                raise PermissionError(13, "en uso")
            real(a, b)
        j = self.job(os.path.join(d, "a.mp4"), ["a.mp4"])
        with mock.patch.object(jobs.os, "replace", ocupado):
            self.assertEqual(j._place([os.path.join(j.near, "a.mp4")]), [os.path.join(d, "a (2).mp4")])
        with open(os.path.join(d, "a.mp4")) as f:
            self.assertEqual(f.read(), "viejo")

    def test_leftovers_of_a_crash(self):
        """Tras un cierre brusco se borran las carpetas de trabajo apuntadas, y nada que no sea nuestro."""
        from core import settings
        from studio.jobs import sweep
        nuestra, ajena = os.path.join(base.TMP, ".clearcut-xyz"), os.path.join(base.TMP, "fotos de la boda")
        for d in (nuestra, ajena):
            os.makedirs(d)
        settings.set("work_dirs", [nuestra, ajena])
        sweep()
        self.assertEqual((os.path.exists(nuestra), os.path.exists(ajena), settings.get("work_dirs")), (False, True, []))


if __name__ == "__main__":
    unittest.main(verbosity=1)
