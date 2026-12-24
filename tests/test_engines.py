"""Los motores de siempre, uno por uno y con medios de muestra.  python tests/test_engines.py"""
import os
import unittest

import base
import numpy as np
import soundfile as sf
from PIL import Image

from core import utils
from modules.clearcut import cutter, splitter
from modules.clearcut.config import ClearCutConfig
from modules.loopy.engine import LoopConfig
from modules.loopy.engine import process as bucle
from modules.mixcut.config import MixCutConfig
from modules.mixcut.engine import process as mezcla
from modules.piccut.config import PicCutConfig
from modules.piccut.engine import process as fotos
from modules.pipeline import process as proceso
from modules.pythocut import remix


def nada(_m, _p):
    pass


class Engines(unittest.TestCase):
    def setUp(self):
        self.d = os.path.join(base.TMP, self.id().rsplit(".", 1)[-1])
        os.makedirs(self.d)

    def out(self, n):
        return os.path.join(self.d, n)

    def test_silences(self):
        """Voz 2 s, pausa 1 s: se van las pausas y no se come ninguna sílaba."""
        f = base.sound("pausas.wav", 12)
        segs, _ = cutter.find_segments(f, margin=.1)
        self.assertEqual(len(segs), 4)
        for k, (a, b) in enumerate(s[:2] for s in segs):
            self.assertLessEqual(a, k * 3 + .02)
            self.assertGreaterEqual(b, k * 3 + 1.95)
            self.assertLess(b - a, 2.45)

    def test_quiet_voice(self):
        """Una voz 25 dB más floja se corta igual (regla 23: el umbral se ata al audio)."""
        y, sr = sf.read(base.sound("pausas2.wav", 9))
        f = self.out("floja.wav")
        sf.write(f, y * .056, sr)
        self.assertEqual(len(cutter.find_segments(f, margin=.1)[0]), 3)

    def test_sound_without_pauses(self):
        """Música o habla seguida: no hay nada que cortar y el video sale entero, sin error."""
        f = base.sound("seguida.wav", 6, gaps=False)
        self.assertEqual(cutter.find_segments(f)[0], [(0.0, 6.0)])
        sf.write(self.out("vacio.wav"), np.zeros(48000 * 3), 48000)
        with self.assertRaises(RuntimeError):
            cutter.find_segments(self.out("vacio.wav"))

    def test_pipeline(self):
        v = base.video("tuberia.mp4", 3)
        for sonido, salida, hay in (("cuts_only", "video", "va"), ("audio_only", "audio", "a"), ("none", "split", ""), ("none", "video_only", "v")):
            with self.subTest(f"{sonido} {salida}"):
                c = ClearCutConfig(input_file=v, output_file=self.out(f"{sonido}_{salida}." + ("wav" if salida == "audio" else "mp4")), enable_ai=False)
                r = proceso(c, MixCutConfig(), sonido, salida, False, nada)
                self.assertTrue(r)
                for f in r:
                    i = utils.probe(f)
                    self.assertAlmostEqual(i["duration"], 3, delta=.15)
                    if hay:
                        self.assertEqual((bool(i["video"]), bool(i["audio"])), ("v" in hay, "a" in hay), f)
        self.assertAlmostEqual(utils.probe(v)["duration"], 3, delta=.1, msg="el original no se toca")

    def test_cuts_keep_sync(self):
        """Tras muchos cortes la imagen sigue casando con el sonido: ritmo fijo o variable, y aunque el sonido empiece tarde."""
        import random
        import subprocess
        r, dur, segs, t = random.Random(3), 40, [], .3
        while t < dur - 2:
            n = r.uniform(.4, 1.6)
            segs.append((round(t, 3), round(t + n, 3)))
            t += n + r.uniform(.2, .8)
        variable, t = [], 0
        while t < dur:
            variable.append(t)
            t += r.choice([1 / 60, 1 / 30, 1 / 15, .1]) if t < 20 else 1 / 30
        for nombre, tiempos, tarde in (("25", [i / 25 for i in range(dur * 25)], 0), ("60", [i / 60 for i in range(dur * 60)], .5), ("variable", variable, .5)):
            with self.subTest(nombre):
                f, o = base.stamped(f"sinc{nombre}.mkv", tiempos, dur, tarde), self.out(nombre + ".mkv")
                cmd, guion = cutter.build_command(f, o, segs, True, ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "14"], ["-c:a", "pcm_s16le"])
                p = subprocess.run(cmd, capture_output=True)
                os.remove(guion)
                self.assertEqual(p.returncode, 0, p.stderr)
                d, largo, fotos_ = base.lag(o, dur)
                self.assertAlmostEqual(largo, cutter.expected_duration(segs), delta=.02)
                for q in np.array_split(d, 4):
                    self.assertLess(abs(np.median(q)), .04)
                self.assertAlmostEqual(utils.probe(o)["duration"], largo, delta=.06)

    def test_many_cuts(self):
        """Mil trozos: ni expresiones imposibles para ffmpeg ni minutos de espera."""
        import subprocess
        segs = [(i * .02, i * .02 + .016) for i in range(1000)]
        o = self.out("m.mp4")
        cmd, guion = cutter.build_command(base.video("mil.mp4", 21, 160, 90), o, segs, True, ["-c:v", "libx264", "-preset", "ultrafast"], ["-c:a", "aac"])
        p = subprocess.run(cmd, capture_output=True, timeout=60)
        os.remove(guion)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertAlmostEqual(utils.probe(o)["duration"], 16, delta=.1)

    def test_late_sound_stays_late(self):
        """El sonido empieza 1 s después que la imagen: al sacarlo o limpiarlo no se adelanta."""
        f = base.stamped("tarde.mkv", [i / 25 for i in range(150)], 6, 1)
        r = proceso(ClearCutConfig(input_file=f, output_file=self.out("a.wav"), enable_ai=False), MixCutConfig(), "none", "audio", False, nada)
        y, sr = sf.read(r[0])
        self.assertAlmostEqual(len(y) / sr, 6, delta=.03)
        self.assertEqual(np.abs(y[:int(.95 * sr)]).max(), 0)
        self.assertGreater(np.abs(y[int(1.05 * sr):int(1.2 * sr)]).max(), .3)

    def test_old_formats_and_short_sound(self):
        """Un WebM (VP8) no cabe en un MP4 sin recodificar, y si el sonido acaba antes el video no se acorta."""
        import subprocess
        v = self.out("viejo.webm")
        subprocess.run(["ffmpeg", "-v", "error", "-i", base.video("v8.mp4", 4, audio=False), "-i", base.sound("s8.wav", 2, gaps=False), "-c:v", "libvpx",
                        "-c:a", "libopus", v], check=True)
        antes = sorted(os.listdir(self.d))
        for sonido, salida, ext in (("audio_only", "video", False), ("none", "video_only", False), ("none", "split", False), ("none", "video", True), ("audio_only", "video", True)):
            with self.subTest(f"{sonido} {salida} {ext}"):
                c = ClearCutConfig(input_file=v, output_file=os.path.join(self.d, "sal", f"{sonido}{salida}{ext}.mp4"), enable_ai=False)
                os.makedirs(self.out("sal"), exist_ok=True)
                r = proceso(c, MixCutConfig(audio_file=base.sound("largo.wav", 4)), sonido, salida, ext, nada)
                self.assertAlmostEqual(utils.probe(r[0])["duration"], 4, delta=.15)
        self.assertEqual(sorted(os.listdir(self.d)), sorted([*antes, "sal"]), "dejó temporales junto al original")
        self.assertFalse([f for f in os.listdir(self.out("sal")) if f.startswith(".")])

    def test_turned_and_wide_pixels(self):
        """Los bucles de un video de móvil salen derechos, y los de píxel ancho no salen aplastados."""
        import subprocess
        g, a = self.out("girado.mp4"), self.out("ancho.mp4")
        v = base.video("tumbado.mp4", 2, 320, 180, paint=lambda i, t: np.vstack([np.full((90, 320, 3), 230, np.uint8), np.full((90, 320, 3), 20, np.uint8)]))
        subprocess.run(["ffmpeg", "-v", "error", "-display_rotation", "90", "-i", v, "-c", "copy", g], check=True)
        subprocess.run(["ffmpeg", "-v", "error", "-i", v, "-vf", "setsar=4/3", a], check=True)
        import av
        with av.open(g) as c:
            f = next(c.decode(video=0))
            bien = np.rot90(f.to_ndarray(format="gray"), f.rotation % 360 // 90)
        for vuelta in (False, True):
            r = bucle(LoopConfig(g, self.out(f"g{vuelta}.mp4"), .1, vuelta, "none", ""), nada)
            with av.open(r) as c:
                m = next(c.decode(video=0)).to_ndarray(format="gray")
            self.assertEqual(m.shape, (320, 180))
            self.assertLess(np.abs(m.astype(float) - bien).mean(), 12)
        i = utils.probe(bucle(LoopConfig(a, self.out("a2.mp4"), .1, False, "none", ""), nada))
        self.assertEqual((i["width"], i["height"]), (426, 180))

    def test_photos_16_bits_print_and_repeats(self):
        """16 bits no sale blanca, la de imprenta sale en RGB sin su perfil de tintas y no se repasan resultados viejos."""
        d = self.out("fotos")
        os.makedirs(d + "/ClearCut 640x480")
        os.makedirs(d + "/viaje")
        Image.fromarray(np.full((200, 300), 32768, np.uint16)).save(d + "/a16.png")
        Image.new("CMYK", (300, 200), (0, 255, 255, 0)).save(d + "/tinta.jpg", icc_profile=b"no es un perfil")
        Image.new("RGB", (30, 20)).save(d + "/ClearCut 640x480/hecha.png")
        Image.new("RGB", (30, 20)).save(d + "/viaje/otra.png")
        o = fotos(PicCutConfig(input_dir=d, output_dir=self.out("sale"), recursive=True), nada)
        self.assertEqual(sorted(os.listdir(o)), ["a16.png", "otra.png", "tinta.jpg"])
        self.assertAlmostEqual(np.asarray(Image.open(o + "/a16.png").convert("L")).mean(), 128, delta=2)
        with Image.open(o + "/tinta.jpg") as t:
            self.assertEqual((t.mode, t.info.get("icc_profile")), ("RGB", None))
            self.assertGreater(t.getpixel((9, 9))[0], 200)

    def test_replace_sound(self):
        v, s = base.video("reemplazo.mp4", 3), base.sound("otra.wav", 5)
        mezcla(MixCutConfig(input_file=v, audio_file=s, mode="replace", output_file=self.out("r.mp4")), nada)
        i = utils.probe(self.out("r.mp4"))
        self.assertTrue(i["video"] and i["audio"])
        self.assertAlmostEqual(i["duration"], 3, delta=.15)

    def test_split_in_parts(self):
        r = splitter.split_file(base.sound("larga.wav", 27), .2, nada)
        self.assertEqual(len(r), 3)
        self.assertAlmostEqual(sum(utils.probe(f)["duration"] for f in r), 27, delta=.2)

    def test_loop(self):
        r = bucle(LoopConfig(base.video("corto.mp4", 2), self.out("b.mp4"), .25, True, "none", ""), nada)
        self.assertAlmostEqual(utils.probe(r)["duration"], 15, delta=.2)

    def test_music_length(self):
        """Encuentra el pulso y alarga saltando compases enteros."""
        sr, spb = 22050, 22050 * 60 // 120
        y = np.zeros(spb * 4 * 24, np.float32)
        t = np.arange(spb) / sr
        for b in range(len(y) // spb):
            ch = [(220, 277, 330), (196, 247, 294), (175, 220, 262), (165, 208, 247)][b // 4 % 4]
            y[b * spb:(b + 1) * spb] = sum(np.sin(2 * np.pi * f * t) for f in ch) * .08 * np.exp(-t * 1.5) \
                + .5 * np.sin(2 * np.pi * (50 + 80 * np.exp(-t * 40)) * t) * np.exp(-t * 12)
        for meta in (90, 32):
            tramos, vel = remix.plan(y, sr, meta)
            self.assertAlmostEqual(sum(b - a for a, b in tramos) / sr / vel, meta, delta=.6)
            self.assertLess(abs(vel - 1), .03)
            for (_, fin), (ini, _) in zip(tramos, tramos[1:]):
                resto = ((fin - ini) / spb) % 4
                self.assertLess(min(resto, 4 - resto), .1, f"para {meta} s el salto no es de compases enteros")

    def test_photos(self):
        d = self.out("fotos")
        os.makedirs(d)
        Image.new("RGB", (300, 200), "red").save(d + "/a.jpg")
        Image.new("RGBA", (900, 700), (0, 255, 0, 90)).save(d + "/b.png")
        Image.new("CMYK", (400, 400)).save(d + "/c.jpg")
        with open(d + "/mala.jpg", "w") as f:
            f.write("no soy una foto")
        for modo in ("scale_crop", "canvas"):
            o = fotos(PicCutConfig(input_dir=d, output_dir=self.out(modo), resize_mode=modo), nada)
            r = {f: Image.open(os.path.join(o, f)).size for f in os.listdir(o)}
            self.assertEqual(len(r), 3)
            self.assertEqual(len(set(r.values())), 1)
        antes = open(d + "/a.jpg", "rb").read()
        with self.assertRaises(RuntimeError):
            fotos(PicCutConfig(input_dir=d, output_dir=d), nada)
        self.assertEqual(open(d + "/a.jpg", "rb").read(), antes, "pisó la foto original")

    def test_percent_and_quotes_in_names(self):
        """Nombres con %, comillas, emojis y espacios: ffmpeg los recibe tal cual."""
        import shutil
        for n in ("100% real.mp4", "la 'mía' (1).mp4", "ñandú 🎬.mp4", "-raro.mp4"):
            with self.subTest(n):
                f = self.out(n)
                shutil.copy(base.video("nombre.mp4", 2), f)
                r = proceso(ClearCutConfig(input_file=f, output_file=self.out("sale " + n), enable_ai=False), MixCutConfig(), "cuts_only", "video", False, nada)
                self.assertGreater(utils.probe(r[0])["duration"], 1.5)


class Subtitles(unittest.TestCase):
    def test_lines_and_srt(self):
        from modules.power import subs
        w = [[0, .4, " Hola"], [.4, .8, " a"], [.8, 1.2, " todos."], [1.2, 1.6, " Hoy"], [1.6, 2, " vamos"],
             [3.5, 3.9, " lejos"]] + [[4 + i * .3, 4.3 + i * .3, " palabra"] for i in range(12)]
        li = subs.lines(w)
        self.assertEqual([x[2] for x in li[:2]], ["Hola a todos.", "Hoy vamos"])     # fin de frase, pausa
        self.assertTrue(all(len(x[2]) <= 32 and x[0] < x[1] for x in li))
        self.assertTrue(all(a[1] <= b[0] for a, b in zip(li, li[1:])), "una línea pisa a la siguiente")
        self.assertEqual(sum(len(x[3]) for x in li), len(w))
        li = subs.lines([[0, .5, "今日は"], [.5, 1, "晴れ。"], [1, 1.5, "行こう"]])
        self.assertEqual([x[2] for x in li], ["今日は晴れ。", "行こう"], "el punto japonés también acaba la frase")
        self.assertTrue(subs.srt([[3661.5, 3662.0004, "Sí"]]).startswith("1\n01:01:01,500 --> 01:01:02,000\nSí"))


if __name__ == "__main__":
    unittest.main()
