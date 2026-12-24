"""Los asistentes del editor, de punta a punta: ventana, proceso aparte y resultado.  python tests/test_tasks.py"""
import itertools
import os
import time
import unittest
from unittest import mock

import base
import numpy as np
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QLabel, QLineEdit, QPushButton

from core import i18n, settings
from studio import app as A
from studio import forms, tasks
from studio.audio import Mixer
from studio.model import Clip


def answer(ok: bool = True, seen: list | None = None):
    """Acepta (o cierra) la próxima ventana que se abra, como haría una persona."""
    def mira(n=60):
        d = base.app.activeModalWidget()
        if d is None:
            if n:
                QTimer.singleShot(50, lambda: mira(n - 1))
            return
        if seen is not None:
            seen.append([x.text()[:40] for x in d.findChildren(QLabel) if x.isVisible() and x.wordWrap()
                         and x.height() < x.heightForWidth(x.width())])
        (d.accept if ok else d.reject)()
    QTimer.singleShot(50, mira)


class Tasks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base.look()
        cls.voice, cls.music = base.sound("voz.wav", 12), base.sound("musica.wav", 20, gaps=False)
        cls.video, cls.photo = base.video("v.mp4", 4), base.photo()
        cls.works = os.path.join(base.TMP, "trabajos")
        os.makedirs(cls.works, exist_ok=True)

    def setUp(self):
        p = mock.patch.object(tasks, "works_dir", lambda: self.works)
        p.start()
        self.addCleanup(p.stop)
        self.w = A.Window()
        self.w.resize(1366, 740)
        self.w.show()
        self.w.player.volume = 0
        self.d, self.said = self.w.doc, []
        self.d.notice.connect(lambda s, bad: self.said.append((s, bad)))
        self.w.jobs.trouble.connect(lambda s: self.said.append((s, True)))
        self.T = self.w.tasks

    def tearDown(self):
        self.w.leaving = True
        self.w.close()
        self.w.deleteLater()
        base.wait(50)

    def add(self, *files):
        self.d.add_media(list(files))
        base.wait(50)

    def pick(self, kind):
        c = next(c for c in self.d.project.clips() if c.kind == kind)
        self.d.select([c.id])
        return c

    def idle(self, ms=90000):
        self.assertTrue(base.until(lambda: not self.w.jobs.queue, ms), "el trabajo no acabó")
        base.wait(50)

    def heard(self):
        m = Mixer()
        try:
            return m.mix(self.d.project, 24000, 24000).copy()
        finally:
            m.close()

    def bad(self):
        return [s for s, b in self.said if b]

    def test_cut_silences(self):
        self.add(self.voice)
        self.pick("audio")
        answer()
        self.T.run("silencios")
        self.idle()
        self.assertEqual(self.bad(), [])
        self.assertLess(self.d.project.duration, 11.5)
        self.assertGreater(self.d.project.duration, 8)
        self.d.undo()
        self.assertAlmostEqual(self.d.project.duration, 12, delta=.05)

    def test_music_drops_under_voice(self):
        self.d.project.place(Clip(kind="audio", path=self.voice, dur=12, media_dur=12, has_audio=True))
        m = Clip(kind="audio", path=self.music, dur=20, media_dur=20, has_audio=True)
        self.d.project.place(m)
        self.d.commit(True)
        self.d.select([m.id])
        self.assertIsNot(self.d.project.track_of(m), self.d.project.track_of(next(self.d.project.clips())))
        answer()
        self.T.run("bajar")
        self.idle()
        self.assertEqual(self.bad(), [])
        ks = self.d.project.clip(m.id).keys["volume"]
        self.assertAlmostEqual(min(k[1] for k in ks), .25, delta=.01)
        self.assertAlmostEqual(ks[-1][1], 1, delta=.01, msg="después de hablar, la música tiene que volver")
        self.assertEqual([k[0] for k in ks], sorted(k[0] for k in ks))

    def test_fit_music_to_video(self):
        self.add(self.video)
        self.add(self.music)
        c = self.pick("audio")
        c.start = 0
        self.d.commit(True)
        settings.set("form.ajustar", {"minutes": .5, "fade_out": 1})
        answer()
        self.T.run("ajustar")
        self.idle()
        self.assertEqual(self.bad(), [])
        self.assertAlmostEqual(self.d.project.clip(c.id).dur, 30, delta=.05)
        self.assertTrue(self.d.project.clip(c.id).path.startswith(self.works))

    def test_clean_voice_keeps_the_picture(self):
        """Dos limpiezas seguidas del mismo archivo no se pisan, y se vuelve al sonido original."""
        self.add(self.voice)
        c = self.pick("audio")
        settings.set("form.limpiar", {"how": "fast"})
        for _ in range(2):
            answer()
            self.T.run("limpiar")
        self.assertEqual(len(self.w.jobs.queue), 2)
        outs = {j.out for j in self.w.jobs.queue}
        self.assertEqual(len(outs), 2)
        self.idle()
        self.assertEqual(self.bad(), [])
        c = self.d.project.clip(c.id)
        self.assertEqual(c.path, self.voice)
        self.assertIn(c.sound, outs)
        self.assertEqual(sum(f.endswith(").wav") and "voz limpia" in f for f in os.listdir(self.works)), 2)
        limpio = self.heard()
        self.d.select([c.id])
        self.T.run("limpiar_no")
        self.assertGreater(np.abs(self.heard() - limpio).max(), .001, "la voz limpia no sonaba")
        self.assertEqual(self.d.project.clip(c.id).sound, "")

    def test_freeze_and_vertical(self):
        self.add(self.video)
        self.pick("video")
        self.w.transport.go(1)
        self.T.run("congelar")
        self.assertEqual(self.bad(), [])
        self.assertAlmostEqual(self.d.project.duration, 6, delta=.1)
        QTimer.singleShot(100, lambda: base.app.activeModalWidget().foot.itemAt(1).widget().click())
        self.T.run("vertical")
        self.assertEqual((self.d.project.width, self.d.project.height), (1080, 1920))
        self.assertTrue(all(c.fit in ("blur", "cover") for c in self.d.project.main.clips))

    def test_split_audio_and_replace(self):
        self.add(self.video)
        c = self.pick("video")
        self.T.run("separar")
        self.assertEqual(sorted(x.kind for x in self.d.project.clips()), ["audio", "video"])
        self.d.select([c.id])
        with mock.patch.object(tasks, "open_files", lambda *a, **k: [self.photo]):
            self.T.run("reemplazar")
        self.assertEqual(self.d.project.clip(c.id).kind, "image")
        self.assertEqual(self.bad(), [])

    def test_saying_no_changes_nothing(self):
        self.add(self.video, self.music)
        antes = self.d.project.to_dict()
        self.addCleanup(i18n.set_lang, "es")
        for lang, (k, kind) in itertools.product(("es", "en"), (
                ("limpiar", "video"), ("silencios", "video"), ("ajustar", "audio"), ("pistas", "video"), ("subtitulos", "video"),
                ("fondo", "video"), ("ampliar", "video"), ("vertical", "video"))):
            i18n.set_lang(lang)
            self.pick(kind)
            vistos = []
            answer(False, vistos)
            self.T.run(k)
            self.assertTrue(vistos, f"{k}: no preguntó")
            self.assertEqual(vistos[0], [], f"{k}: textos cortados")
            self.assertFalse(self.w.jobs.queue, k)
        self.assertEqual(self.d.project.to_dict(), antes)

    def test_without_the_right_clip_it_explains(self):
        for k in ("limpiar", "silencios", "bajar", "ajustar", "pistas", "subtitulos", "fondo", "ampliar", "congelar"):
            self.said.clear()
            self.T.run(k)
            self.assertEqual(len(self.bad()), 1, f"{k}: {self.said}")

    def test_deleting_the_clip_while_it_works(self):
        self.add(self.voice)
        self.pick("audio")
        settings.set("form.limpiar", {"how": "fast"})
        answer()
        self.T.run("limpiar")
        self.d.remove()
        self.idle()
        self.assertEqual(self.bad(), [])
        self.assertIn(self.works, self.said[-1][0], "no dice dónde quedó el archivo")

    def test_splitting_and_moving_while_it_works(self):
        """Partir el clip a mitad del trabajo: el resultado llega a las dos mitades, y a ninguna otra cosa."""
        self.add(self.voice)
        c = self.pick("audio")
        otro = Clip(kind="audio", path=self.music, dur=5, media_dur=20, has_audio=True)
        self.d.project.place(otro)
        self.d.commit(True)
        settings.set("form.limpiar", {"how": "fast"})
        answer()
        self.T.run("limpiar")
        self.d.move(5)
        self.d.split()
        self.idle()
        self.assertEqual([bool(x.sound) for x in self.d.project.clips() if x.path == self.voice], [True, True])
        self.assertFalse(self.d.project.clip(otro.id).sound)
        # Y los silencios, que se buscan en la voz ya limpia, se quitan de las dos.
        self.d.select([x for x in self.d.project.clips() if x.path == self.voice])
        answer()
        self.T.run("silencios")
        self.d.project.clip(c.id).start += 1        # se movió mientras buscaba
        self.d.commit(True)
        self.idle()
        self.assertEqual(self.bad(), [])
        self.assertLess(sum(x.dur for x in self.d.project.clips() if x.path == self.voice), 11.5)

    def test_another_project_is_not_touched(self):
        self.add(self.voice)
        self.pick("audio")
        answer()
        self.T.run("silencios")
        self.d.dirty = False
        self.d.new()
        self.d.add_media([self.voice])
        self.idle()
        self.assertAlmostEqual(self.d.project.duration, 12, delta=.05)
        self.assertEqual(self.bad(), [])

    def test_subtitles_follow_the_edit(self):
        """Los subtítulos tardan: si entre medias se corta o se mueve un clip, cada línea va donde está su frase."""
        self.add(self.voice)
        c = self.pick("audio")
        m = tasks.Mark(self.d, [c])
        lineas = [(1.0, 2.0, "uno", [(1.0, 1.5, "uno")]), (5.0, 6.0, "dos", []), (9.0, 10.0, "tres", [])]
        self.assertIs(tasks.relocate(lineas, m), lineas)
        with self.d.edit() as p:
            p.cut_segments(c, [(0.0, 3.0), (8.0, 12.0)])
        r = tasks.relocate(lineas, m)
        self.assertEqual([x[2] for x in r], ["uno", "tres"])
        self.assertAlmostEqual(r[1][0], 4, delta=.05)
        for x in list(self.d.project.clips()):
            self.d.project.set_speed(x, 2)
        self.d.commit(True)
        r = tasks.relocate(lineas, m)
        self.assertAlmostEqual(r[0][3][0][0], .5, delta=.05)
        self.T._subs(m, {"lines": lineas}, "claro")
        self.assertEqual([x.text for x in self.d.project.clips() if x.subtitle], ["uno", "tres"])

    def test_longer_music_goes_to_a_free_track(self):
        a = Clip(kind="audio", path=self.music, dur=4, media_dur=20, has_audio=True)
        b = Clip(kind="audio", path=self.voice, start=5, dur=6, media_dur=12, has_audio=True)
        for x in (a, b):
            self.d.project.place(x)
        self.assertIs(self.d.project.track_of(a), self.d.project.track_of(b))
        self.d.commit(True)
        self.T._fitted(tasks.Mark(self.d, [a]), self.music, 18)
        self.assertIsNot(self.d.project.track_of(a), self.d.project.track_of(b))
        self.assertEqual((a.dur, b.start, len(list(self.d.project.clips()))), (18, 5, 2))

    def test_music_keys_survive_without_voice(self):
        """Si no se encuentra voz, el volumen que se movió a mano no se borra."""
        m, v = (Clip(kind="audio", path=f, dur=8, media_dur=12, has_audio=True) for f in (self.music, self.voice))
        for x in (m, v):
            self.d.project.place(x)
        m.keys["volume"] = [[0, 1, "suave"], [4, .5, "suave"]]
        self.d.commit(True)
        self.T._duck(tasks.Mark(self.d, [m]), tasks.Mark(self.d, [v], tasks._src), {self.voice: {"segs": []}}, .75)
        self.assertEqual(len(m.keys["volume"]), 2)

    def test_sound_that_starts_before_the_picture(self):
        """OBS y algunos móviles graban sonido antes de la primera imagen: limpio, sigue casando con ella."""
        import subprocess
        f = os.path.join(base.TMP, "antes.mkv")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", self.voice, "-itsoffset", "0.7", "-i", self.video, "-map", "1:v", "-map", "0:a",
                        "-c:v", "copy", "-c:a", "pcm_s16le", f], check=True)
        self.add(f)
        c = self.pick("video")
        settings.set("form.limpiar", {"how": "fast"})
        answer()
        self.T.run("limpiar")
        self.idle()
        self.assertEqual(self.bad(), [])
        import soundfile as sf
        limpio = self.d.project.clip(c.id).sound
        self.assertAlmostEqual(sf.info(limpio).duration, 11.3, delta=.05)
        from studio import worker
        r = worker.voz({"paths": [f, self.voice]}, lambda *_: None)
        self.assertAlmostEqual(r[self.voice]["segs"][1][0] - r[f]["segs"][1][0], .7, delta=.1)

    def test_missing_clean_voice_plays_the_original(self):
        """La voz limpia está en un disco sin conectar: suena el original y el proyecto no pierde el enlace."""
        self.add(self.video)
        c = next(self.d.project.clips())
        c.sound = os.path.join(base.TMP, "no-esta.wav")
        self.assertGreater(abs(self.heard()).max(), .01)
        self.assertEqual(tasks._src(c), self.video)
        f = os.path.join(base.TMP, "voz.clearcut")
        self.d.save(f)
        self.d.load(f)
        self.assertIn("no-esta.wav", self.bad()[-1])
        self.assertTrue(next(self.d.project.clips()).sound.endswith("no-esta.wav"))
        self.assertTrue(base.until(lambda: self.d.media.wave(self.video) is not None))
        self.w.go("editor")
        base.wait(300)
        self.assertTrue(any(k[0] == self.video for k in self.w.timeline._waves), "la onda del original no se dibuja")

    @unittest.skipIf(os.name == "nt", "solo Linux graba con otro programa")
    def test_replace_a_lost_file_everywhere(self):
        """Un video perdido y partido en trozos: se elige el archivo una vez y vuelven todos."""
        otro = base.video("nuevo.mp4", 4)
        self.add(self.video)
        for s in (1, 2):
            self.w.transport.go(s)
            self.d.split()
        cs = self.d.project.main.clips
        self.d.replace(cs[1], otro)
        self.assertEqual([c.path == otro for c in cs], [False, True, False], "el original existe: solo cambia el elegido")
        for c in cs:
            c.path = os.path.join(base.TMP, "perdido.mp4")
        self.d.replace(cs[0], otro)
        self.assertEqual({c.path for c in cs}, {otro})
        self.assertEqual([round(c.src_in, 1) for c in cs], [0, 1, 2])

    def test_subtitle_files(self):
        """.srt y .vtt de cualquier programa: con BOM, con letras de Windows, con marcas; y lo que no lo es, se dice."""
        from modules.power.subs import read
        srt = "1\r\n00:00:01,000 --> 00:00:02,500\r\n<i>¿Qué tal?</i>\r\nBien\r\n\r\n2\r\n00:00:03,000 --> 00:00:04,000\r\n{\\an8}Adiós\r\n"
        bien = [(1.0, 2.5, "¿Qué tal?\nBien"), (3.0, 4.0, "Adiós")]
        f = os.path.join(self.works, "s.srt")
        for cod in ("utf-8", "utf-8-sig", "cp1252", "utf-16"):
            with open(f, "wb") as x:
                x.write(srt.encode(cod))
            self.assertEqual([r[:3] for r in read(f)], bien, cod)
        v = os.path.join(self.works, "s.vtt")
        with open(v, "w", encoding="utf-8") as x:
            x.write("WEBVTT\n\nNOTE nada\n\n00:01.000 --> 00:02.500 align:start\n¿Qué tal?\nBien\n\n00:00:03.000 --> 00:00:04.000\nAdiós\n")
        self.assertEqual([r[:3] for r in read(v)], bien)
        self.add(self.video)
        self.w.receive([f])
        base.wait(100)
        subs = [c for c in self.d.project.clips() if c.subtitle]
        self.assertEqual([(round(c.start, 2), c.text) for c in subs], [(1, "¿Qué tal?\nBien"), (3, "Adiós")])
        self.assertEqual(self.bad(), [])
        for basura in (b"", b"hola", bytes(range(256)) * 50, self.photo):
            p = basura if isinstance(basura, str) else f
            if p is f:
                with open(f, "wb") as x:
                    x.write(basura)
            self.T.do_srt(p)
        self.T.do_srt(os.path.join(self.works, "no-existe.srt"))
        self.assertEqual(len(self.bad()), 5)
        self.assertEqual(len([c for c in self.d.project.clips() if c.subtitle]), 2, "la basura no quita los que había")

    def test_odd_subtitle_files(self):
        """Sin líneas en blanco entre medias, con letras de página web y de más de 5 MB."""
        from modules.power import subs
        f = os.path.join(self.works, "raro.srt")

        def lee(s):
            with open(f, "wb") as x:
                x.write(s if isinstance(s, bytes) else s.encode())
            return [(a, b, c) for a, b, c, _ in subs.read(f)]
        self.assertEqual(lee("1\n00:00:01,000 --> 00:00:02,000\nHola\n2\n00:00:03,000 --> 00:00:04,000\nTom &amp; Ana&nbsp;1\n"),
                         [(1, 2, "Hola"), (3, 4, "Tom & Ana\xa01")])
        self.assertEqual(lee("1\n00:00:01,000 --> 00:00:02,000\n10\n\n2\n00:00:03,000 --> 00:00:04,000\n\n"), [(1, 2, "10")])
        with mock.patch.object(subs, "_BIG", 38):       # corta la «ñ» por la mitad
            self.assertEqual(lee("1\n00:00:01,000 --> 00:00:02,000\nmañaña"), [(1, 2, "maña")])
        with mock.patch.object(subs, "_BIG", 5_000_000):
            t0 = time.monotonic()
            for mala in ("<", "1", "{\\"):
                lee("1\n00:00:01,000 --> 00:00:02,000\n" + mala * 1_000_000)
            self.assertLess(time.monotonic() - t0, 8, "un archivo hecho a mala idea no puede congelar la ventana")

    def test_replace_from_a_known_computer(self):
        """Un archivo de la red que eligió la persona no se trata como desconocido al volver a abrir."""
        self.add(self.video)
        c = self.pick("video")
        red = "//equipo-de-casa/v/a.mp4"
        with mock.patch.object(self.d.media, "info", return_value={"kind": "video", "width": 640, "height": 360, "duration": 4.0,
                                                                   "audio": True, "fps": 30.0}):
            self.d.replace(c, red)
        self.assertEqual(c.path, red)
        self.assertIn("equipo-de-casa", A.settings.get("servers", []))

    def test_typed_subtitle_counts(self):
        """Un subtítulo escrito a mano también sale en el .srt al exportar."""
        from studio.dialogs import ExportDialog
        self.add(self.video)
        self.w.library.add_text("sub")
        self.assertTrue(self.d.one.subtitle)
        self.assertEqual(len(ExportDialog(self.w, self.d, self.w.jobs).lines), 1)

    def test_the_download_is_announced(self):
        """Limpiar la voz baja 36 MB la primera vez: se dice antes, y después ya no."""
        for ya, sale in ((None, True), ("/x/deep-filter", False)):
            with mock.patch.object(tasks.components, "deep_filter", return_value=ya):
                self.assertEqual("36 MB" in tasks.voice_ai_note(), sale)

    def test_recording_with_a_full_disk_ends(self):
        from studio import record

        def llena(*_):
            raise OSError(28, "No queda espacio")
        with mock.patch.object(record._Pipe, "CMDS", (["cat", "/dev/zero"],)), mock.patch.object(record.threading, "excepthook"):
            p = record._Pipe(llena)
            p.start()
            self.assertTrue(base.until(lambda: not p.active, 3000), "se quedaba grabando nada")
            p.stop()
            p.close()

    def test_a_stuck_microphone_is_closed(self):
        from studio import record
        with mock.patch.object(record._Pipe, "CMDS", (["sh", "-c", "trap '' TERM; echo listo; while :; do sleep .1; done"],)):
            p = record._Pipe(lambda *_: None)
            p.p.stdout.read(6)          # ya no atiende a la orden de parar
            p.start()
            p.stop()
            p.close()
        self.assertTrue(base.until(lambda: p.p.poll() is not None, 3000))

    def test_recorder(self):
        import soundfile as sf      # antes de fingir otro sistema: busca su librería según cuál sea

        from studio import record
        f = os.path.join(self.works, "grabado.wav")

        class Mic:
            def __init__(self, fn):
                self.fn, self.t = fn, QTimer(interval=20, timeout=self.dato)

            def dato(self):
                self.fn(np.full((960, 1), .3, "f4"), 960, None, None)

            def start(self):
                self.t.start()

            def stop(self):
                self.t.stop()

            def close(self):
                pass

            active = True
        with mock.patch.object(record, "_Pipe", Mic), mock.patch.object(record.sys, "platform", "linux"):
            r = record.Recorder(self.w, self.d, self.w.player, f)
            r.show()
            r.start()
            base.wait(700)
            r.toggle()
        self.assertEqual(r.path, f)
        self.assertGreater(sf.info(f).duration, .3)

        def graba(escoge=None, espera=700):
            """Graba un rato y pulsa Escape. `escoge`: botón de la pregunta que sale (None = también Escape)."""
            g = os.path.join(self.works, "otra.wav")
            r = record.Recorder(self.w, self.d, self.w.player, g)
            r.show()
            r.start()
            base.wait(espera)
            QTimer.singleShot(100, lambda: (d := base.app.activeModalWidget()) and (
                d.reject() if escoge is None else next(b for b in d.findChildren(QPushButton) if b.text() == escoge).click()))
            r.reject()
            return r, os.path.exists(g)
        with mock.patch.object(record, "_Pipe", Mic), mock.patch.object(record.sys, "platform", "linux"):
            r, hay = graba("Borrarlo")
            self.assertEqual((r.path, hay), ("", False))
            for k in ("Guardarlo", None):
                r, hay = graba(k)
                self.assertTrue(r.path and hay, f"{k}: se perdió la grabación")
            # El micrófono se desconecta: se guarda lo que había y se avisa.
            r = record.Recorder(self.w, self.d, self.w.player, os.path.join(self.works, "corte.wav"))
            r.start()
            base.wait(500)
            r.stream.active = False
            base.wait(200)
            self.assertTrue(r.path)
            self.assertEqual(len(self.bad()), 1)
            # No llega nada: se dice, y no queda un archivo vacío.
            with mock.patch.object(Mic, "dato", lambda self: None):
                r = record.Recorder(self.w, self.d, self.w.player, os.path.join(self.works, "mudo.wav"))
                r.start()
                r.stream.active = False
                base.wait(200)
            self.assertEqual((r.path, os.path.exists(r.out), r.mics.isEnabled()), ("", False, True))
        with mock.patch.object(record, "_Pipe", side_effect=RuntimeError("sin micrófono")), mock.patch.object(record.sys, "platform", "linux"):
            g = os.path.join(self.works, "nada.wav")
            r = record.Recorder(self.w, self.d, self.w.player, g)
            r.start()
            self.assertIn("sin micrófono", r.msg.text())
            r.show()
            base.wait(50)
            self.assertGreaterEqual(r.msg.height(), r.msg.heightForWidth(r.msg.width()), "el aviso sale cortado")
            self.assertFalse(os.path.exists(g), "dejó un archivo vacío")
            r.reject()

    def test_text_dialogs_do_not_eat_enter(self):
        vistos = []
        QTimer.singleShot(100, lambda: (vistos.append(base.app.activeModalWidget().findChildren(QLineEdit)), base.app.activeModalWidget().accept()))
        v = forms.form(self.w, "x", "", "prueba_texto", [forms.group("", forms.text("a", "A", "hola"))], "Aceptar")
        self.assertEqual(v, {"a": "hola"})


if __name__ == "__main__":
    unittest.main(verbosity=1)
