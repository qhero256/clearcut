"""Lo exportado es fiel: color, sincronía entre imagen y sonido, giro del móvil y recorte del fondo.  python tests/test_render.py"""
import json
import os
import subprocess
import sys
import unittest

import av
import base
import numpy as np

from studio.audio import AudioReader
from studio.compositor import Compositor
from studio.fonts import load_fonts
from studio.media import FramePool
from studio.model import Clip, Project
from studio.render import Export, export

COLORES = ((200, 40, 40), (40, 200, 40), (40, 40, 200), (200, 200, 40))


def barras(i, _t):
    """Cuatro barras de color arriba y, abajo, un destello blanco cada segundo."""
    m = np.full((360, 640, 3), 90, np.uint8)
    for k, c in enumerate(COLORES):
        m[:180, k * 160:(k + 1) * 160] = c
    if i and i % 25 == 0:
        m[180:] = 255
    return m


def con_pitidos():
    """El video de `barras` con un pitido de 40 ms en cada destello."""
    import wave
    mudo = base.video("barras.mp4", 8, fps=25, audio=False, paint=barras)
    wav, out = os.path.join(base.TMP, "pitidos.wav"), os.path.join(base.TMP, "sinc.mkv")
    t = np.arange(8 * 48000) / 48000
    y = np.sin(2 * np.pi * 1000 * t) * .5 * ((t % 1 < .04) & (t > .5))
    with wave.open(wav, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(48000)
        w.writeframes((y * 32767).astype("<i2").tobytes())
    from core.utils import run_cmd
    run_cmd(["ffmpeg", "-v", "error", "-y", "-i", mudo, "-i", wav, "-c:v", "copy", "-c:a", "pcm_s16le", out], check=True)
    return out


class Render(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        load_fonts()        # como la app y el proceso que exporta
        cls.src = con_pitidos()

    def lee(self, f):
        fl, col, n = [], None, 0
        with av.open(f) as c:
            for q in c.decode(video=0):
                n += 1
                if col is None:
                    g = q.to_ndarray(format="rgb24")
                    col = [g[g.shape[0] // 8, int(g.shape[1] * x)].tolist() for x in (.12, .38, .62, .88)]
                if q.reformat(16, 9, "gray").to_ndarray()[7].mean() > 200:
                    fl.append(q.time)
        s = np.abs(AudioReader(f).read(0, 48000 * 8)[:, 0])
        on = np.flatnonzero((s > .1) & (np.r_[np.zeros(480), s[:-480]] < .02)) / 48000
        pit = [x for i, x in enumerate(on) if not i or x - on[i - 1] > .3]
        return col, fl, pit, n

    def test_color_and_sync(self):
        """Por los dos caminos: el directo (plano) y el que compone fotograma a fotograma."""
        for nombre, extra in (("directo", {}), ("compuesto", {"scale": .999})):
            with self.subTest(nombre):
                p = Project.new(fps=30)
                for ini in (.3, 4.2, 1.7):
                    p.append_main(Clip(path=self.src, dur=2.5, src_in=ini, media_dur=8, has_audio=True, **extra))
                o = Export(path=os.path.join(base.TMP, f"x_{nombre}.mp4"), height=360, quality="maxima", loudness=0)
                export(p, o)
                col, fl, pit, n = self.lee(o.path)
                self.assertEqual(n, 225)
                for a, b in zip(col, COLORES):
                    self.assertLess(max(abs(x - y) for x, y in zip(a, b)), 7, f"{a} debía ser {b}")
                self.assertEqual(len(pit), 7)
                for x in pit:
                    self.assertLess(min(abs(x - y) for y in fl), .045, f"pitido {x:.3f}, destellos {fl}")
                q = Compositor(FramePool()).render(p, 0, (640, 360))
                for x, b in zip((80, 240, 400, 560), COLORES):
                    self.assertLess(max(abs(i - j) for i, j in zip(q.pixelColor(x, 40).getRgb()[:3], b)), 7, "vista previa")

    def test_phone_rotation(self):
        """Un video de móvil grabado de pie trae el giro apuntado aparte: tiene que verse de pie."""
        from core.utils import run_cmd
        f = os.path.join(base.TMP, "movil.mp4")
        run_cmd(["ffmpeg", "-v", "error", "-y", "-display_rotation", "90", "-i", base.video("tumbado.mp4", 1, paint=barras),
                 "-c", "copy", f], check=True)
        from studio.media import info
        i = info(f)
        self.assertEqual((i["width"], i["height"]), (360, 640))
        p = Project.new(fps=30)
        p.width, p.height = 1080, 1920
        p.append_main(Clip(path=f, dur=1, media_dur=1))
        q = Compositor(FramePool()).render(p, .2, (360, 640))
        lado = [q.pixelColor(90, y).getRgb()[:3] for y in (80, 240, 400, 560)]
        self.assertEqual(sorted(range(4), key=lambda k: min(range(4), key=lambda c: sum(abs(a - b) for a, b in zip(lado[k], COLORES[c])))),
                         [3, 2, 1, 0], lado)

    def test_crop_of_a_turned_video(self):
        """Recortar «Izquierda» quita la izquierda de lo que se VE, también en un video grabado de pie o al revés."""
        from core.utils import run_cmd
        plano = base.video("plano.mp4", 1, paint=barras)
        for giro in (90, 180, 270):
            f, recto = (os.path.join(base.TMP, f"{n}{giro}.mp4") for n in ("giro", "recto"))
            run_cmd(["ffmpeg", "-v", "error", "-y", "-display_rotation", str(giro), "-i", plano, "-c", "copy", f], check=True)
            run_cmd(["ffmpeg", "-v", "error", "-y", "-i", f, "-crf", "10", recto], check=True)      # ffmpeg lo endereza al recodificar
            for crop in ([.5, 0, 0, 0], [0, .5, 0, 0], [0, 0, .3, .2]):
                a, b = [], []
                for ruta, sale in ((f, a), (recto, b)):
                    p = Project.new(fps=30)
                    p.append_main(Clip(path=ruta, dur=1, media_dur=1, crop=crop))
                    q = Compositor(FramePool()).render(p, .2, (320, 180))
                    sale += [q.pixelColor(x, y).getRgb()[:3] for x in range(5, 320, 30) for y in range(15, 180, 20)]
                # en los bordes entre colores pueden diferir; en el resto, no
                mal = sum(max(abs(i - j) for i, j in zip(x, y)) > 12 for x, y in zip(a, b))
                self.assertLess(mal, len(a) * .06, f"giro {giro}, recorte {crop}")

    def test_a_damaged_packet_does_not_freeze_the_rest(self):
        f = base.video("roto.mp4", 5, fps=30, audio=False, paint=lambda i, t: np.roll(
            np.random.default_rng(1).integers(0, 255, (360, 640, 3), np.uint8), i * 4, 1))
        with av.open(f) as c:
            donde = [(q.pos, q.size) for q in c.demux(video=0) if q.size]
        pos, n = donde[40]
        with open(f, "r+b") as h:
            h.seek(pos)
            h.write(b"\xff" * n)
        p = Project.new(fps=30)
        p.append_main(Clip(path=f, dur=5, media_dur=5))
        o = Export(path=os.path.join(base.TMP, "x_roto.mp4"), height=360, quality="maxima", loudness=0)
        export(p, o)
        with av.open(o.path) as c:
            g = [q.reformat(64, 36, "gray").to_ndarray().astype(int) for q in c.decode(video=0)]
        self.assertEqual(len(g), 150)
        quietos = sum(np.abs(a - b).mean() < 1 for a, b in zip(g, g[1:]))
        self.assertLess(quietos, 10)

    def test_see_through_video_keeps_the_background(self):
        """Un video con transparencia él solo: al exportar se ve el color de fondo, como en la vista previa."""
        from fractions import Fraction
        f = os.path.join(base.TMP, "alfa.mov")
        with av.open(f, "w") as c:
            v = c.add_stream("qtrle", rate=30)
            v.width, v.height, v.pix_fmt = 640, 360, "argb"
            m = np.zeros((360, 640, 4), np.uint8)
            m[:, :320] = (220, 30, 30, 255)
            for i in range(15):
                q = av.VideoFrame.from_ndarray(m, "rgba").reformat(format="argb")
                q.pts, q.time_base = i, Fraction(1, 30)
                c.mux(v.encode(q))
            c.mux(v.encode())
        p = Project.new(fps=30)
        p.background = "#20c040"
        p.append_main(Clip(path=f, dur=.5, media_dur=.5))
        q = Compositor(FramePool()).render(p, .1, (640, 360))
        o = Export(path=os.path.join(base.TMP, "x_alfa.mp4"), height=360, quality="maxima", loudness=0)
        export(p, o)
        with av.open(o.path) as c:
            g = next(c.decode(video=0)).to_ndarray(format="rgb24")
        for x in (160, 480):
            visto = q.pixelColor(x, 180).getRgb()[:3]
            self.assertLess(max(abs(int(i) - j) for i, j in zip(g[g.shape[0] // 2, g.shape[1] * x // 640], visto)), 9)
        self.assertGreater(q.pixelColor(480, 180).green(), 150)

    def test_text_is_the_same_at_any_size(self):
        """Regla 28: el visor pinta en pequeño y la exportación en grande, con las mismas líneas y proporciones."""
        from studio.compositor import text_image, text_key
        frase = "Esta es una frase bastante larga, para que se parta en varias líneas según lo que mida cada letra"
        for w, k in ((16 / 9, frase), (1.0, frase), (1.0, "Otorrinolaringologicamente")):
            for size in (.05, .08, .2):
                m = [text_image(*text_key(Clip(kind="text", text=k, size=size)), a, w) for a in (142, 480, 1080, 2160)]
                for f in (lambda i: i.width(), lambda i: i.height()):
                    r = [f(i) / i.devicePixelRatio() / a for i, a in zip(m, (142, 480, 1080, 2160))]
                    self.assertLess(max(r) - min(r), .02, (w, size, r))

    def test_a_very_tall_text_is_not_exported_smaller(self):
        """A 4K un texto larguísimo topa con el máximo de imagen: se estira, no se encoge (regla 28)."""
        from studio.compositor import Compositor
        c = Clip(kind="text", text="\n".join(["línea"] * 60), size=.08, dur=2)
        r = []
        for w, h in ((640, 360), (3840, 2160)):
            g = Compositor(None).geometry(c, 0, w, h)
            r.append((g[0] / h, g[1] / h))
        self.assertAlmostEqual(r[0][0], r[1][0], delta=.02)
        self.assertAlmostEqual(r[0][1], r[1][1], delta=.02)

    def test_hard_spaces_also_break_the_line(self):
        """Lo pegado de una web trae espacios «duros»: la frase no cabía y se salía del cuadro."""
        from studio.compositor import text_image, text_key
        frase = "Una frase pegada de una página que no cabe en una sola línea del cuadro de texto"
        a, b = (text_image(*text_key(Clip(kind="text", text=x, size=.1)), 360, 16 / 9) for x in (frase, frase.replace(" ", "\xa0")))
        self.assertEqual((a.width(), a.height()), (b.width(), b.height()))

    def test_no_black_line_at_480p(self):
        """854 × 480 no es 16:9 exacto: quedaba una raya negra de un píxel."""
        v = base.video("lleno.mp4", 1, paint=lambda i, t: np.full((360, 640, 3), 200, np.uint8))
        p = Project.new("16:9", 30)
        p.append_main(Clip(kind="video", path=v, dur=1, media_dur=1))
        for w, h in ((854, 480), (426, 240), (1920, 1080)):
            pool = FramePool()
            im = Compositor(pool).render(p, .5, (w, h))
            g = np.frombuffer(im.constBits(), np.uint8).reshape(h, im.bytesPerLine())[:, :w * 4].reshape(h, w, 4)[..., :3]
            for borde in (g[0], g[-1], g[:, 0], g[:, -1]):
                self.assertGreater(borde.min(), 150, (w, h))
            pool.close()

    def test_emoji_is_drawn(self):
        from PySide6.QtGui import QFontDatabase

        from studio.compositor import _in_color, text_image, text_key
        for alto in (360, 361, 360):        # Qt lo dejaba vacío, y estrecho, desde la primera vez
            im = text_image(*text_key(Clip(kind="text", text="\U0001f600", stroke=0, shadow=False)), alto)
            self.assertGreater(sum(im.pixelColor(x, y).alpha() > 60 for x in range(0, im.width(), 2) for y in range(0, im.height(), 2)), 60)
        solo, junto = (text_image(*text_key(Clip(kind="text", text=s)), 360).width() for s in ("hola", "hola \U0001f600\u2764\ufe0f"))
        self.assertGreater(junto, solo + 40)

        # En Windows ❤️ y ⭐ salían rayados o en blanco: allí un emoji en color también tiene contorno.
        self.assertTrue(any("moji" in x for x in QFontDatabase.families()), "este equipo no tiene emojis")
        for s in ("\U0001f600", "\u2764\ufe0f", "\u2b50", "\u2705"):
            self.assertTrue(_in_color("Montserrat", s), ascii(s))
        self.assertFalse(_in_color("Montserrat", "\u00a9"))

    def test_exported_letters_are_the_ones_you_saw(self):
        """Regla 28, con el proceso aparte que usa la app: en Windows exportaba otra letra y cuadrados en vez de emojis."""
        p = Project.new("16:9", 30)
        p.append_main(Clip(kind="text", text="Mi viaje \U0001f600 \u2b50 \u65e5\u672c", font="Arial", size=.16, dur=1, stroke=0, shadow=False))
        e, f = (os.path.join(base.TMP, x) for x in ("letras.json", "letras.mp4"))
        with open(e, "w", encoding="utf-8") as g:
            json.dump({"task": "exportar", "args": {"project": p.to_dict(), "out": f, "export": {"height": 360, "quality": "maxima", "gpu": False}}}, g)
        r = subprocess.run([sys.executable, os.path.join(base.ROOT, "AutoSuite", "main.py"), "--trabajo", e], capture_output=True, text=True)
        self.assertTrue(os.path.exists(f), r.stdout[-500:] + r.stderr[-1500:])
        with av.open(f) as c:
            a = next(c.decode(video=0)).to_ndarray(format="bgr24").astype(int)
        im = Compositor(FramePool()).render(p, 0, (640, 360))
        b = np.frombuffer(im.constBits(), np.uint8).reshape(360, im.bytesPerLine())[:, :2560].reshape(360, 640, 4)[..., :3].astype(int)
        self.assertGreater((b.max(2) > 128).sum(), 1500, "la vista previa no pinta el texto")
        self.assertLess(np.abs(a - b).mean(), 2)

    def test_media_never_goes_to_the_network(self):
        """Un «video» que en realidad es una lista con direcciones de internet no hace ni una petición."""
        import http.server
        import threading

        from studio.media import VideoReader, info
        pedidos = []

        class Oye(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                pedidos.append(self.path)
                self.send_error(404)
            do_HEAD = do_GET

            def log_message(self, *a):
                pass
        s = http.server.HTTPServer(("127.0.0.1", 0), Oye)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        u = f"http://127.0.0.1:{s.server_port}"
        try:
            for nombre, txt in (("l.m3u8", f"#EXTM3U\n#EXT-X-TARGETDURATION:4\n#EXTINF:4,\n{u}/a.ts\n#EXT-X-ENDLIST\n"),
                                ("l.mp4", f"#EXTM3U\n#EXT-X-TARGETDURATION:4\n#EXTINF:4,\n{u}/b.ts\n#EXT-X-ENDLIST\n"),
                                ("c.mp4", f"ffconcat version 1.0\nfile {u}/c.mp4\n")):
                f = os.path.join(base.TMP, nombre)
                with open(f, "w") as h:
                    h.write(txt)
                for abre in (info, lambda x: VideoReader(x).get(0), lambda x: AudioReader(x).read(0, 4800)):
                    with self.assertRaises(Exception, msg=nombre):
                        if abre(f) is None:
                            raise ValueError
        finally:
            s.shutdown()
            s.server_close()
        self.assertEqual(pedidos, [])

    def test_background_mask(self):
        """La máscara de «quitar el fondo» casa con la imagen aunque el clip empiece a la mitad o vaya marcha atrás."""
        m = base.video("mascara.mp4", 4, 320, 180, 25, False,
                       lambda i, t: np.repeat(np.where(np.arange(320) < 320 * t / 4, 255, 0).astype(np.uint8)[None, :, None], 180, 0).repeat(3, 2))
        f = base.video("liso.mp4", 4, 640, 360, 25, False, lambda i, t: np.full((360, 640, 3), 220, np.uint8))
        for rev in (False, True):
            p = Project.new(fps=25)
            c = Clip(path=f, dur=2, src_in=1, media_dur=4, mask=m, reverse=rev)
            p.append_main(c)
            q = Compositor(FramePool()).render(p, .5, (640, 360))
            borde = next((x for x in range(640) if q.pixelColor(x, 180).red() < 110), 640)
            self.assertAlmostEqual(borde / 640, c.source_time(.5) / 4, delta=.03, msg=f"marcha atrás={rev}")

    def test_photo_without_background(self):
        """En una foto la máscara es la misma foto ya recortada: donde no hay nada se ve lo de debajo."""
        from PIL import Image
        f = base.photo("foto.png", 640, 360)
        m = os.path.join(base.TMP, "foto_sin_fondo.png")
        im = Image.open(f).convert("RGBA")
        im.paste((0, 0, 0, 0), (0, 0, 320, 360))
        im.save(m)
        p = Project.new(fps=25)
        p.background = "#ff0000"
        p.append_main(Clip(kind="image", path=f, dur=2, mask=m))
        q = Compositor(FramePool()).render(p, .5, (640, 360))
        self.assertEqual(q.pixelColor(100, 180).getRgb()[:3], (255, 0, 0))
        self.assertNotEqual(q.pixelColor(500, 180).getRgb()[:3], (255, 0, 0))


class Scripts(unittest.TestCase):
    """Títulos en idiomas que no usan nuestras letras."""
    @classmethod
    def setUpClass(cls):
        load_fonts()

    def draw(self, text, active=(), chars=-1, **k):
        from studio.compositor import text_image, text_key
        im = text_image(*text_key(Clip(kind="text", text=text, color="#ffffff", word_color="#ff0000", shadow=False, **k), active, chars), 480, 16 / 9)
        a = np.frombuffer(im.constBits(), np.uint8).reshape(im.height(), im.bytesPerLine() // 4, 4)[:, :im.width()].astype(int)
        return a[..., 3] > 128, (a[..., 2] > 128) & (a[..., 1] < 90)      # lo escrito · lo que va en rojo

    def test_arabic_reads_from_the_right(self):
        """Las palabras salían en orden inverso: la primera, a la izquierda."""
        todo, rojo = self.draw("مرحبا بكم في القناة", (0, 5))
        x = np.nonzero(rojo.any(0))[0]
        self.assertGreater(x.min(), todo.shape[1] * .6)
        _, rojo = self.draw("Hola a todos los demás", (0, 4))
        self.assertLess(np.nonzero(rojo.any(0))[0].max(), rojo.shape[1] * .4)
        escrito, _ = self.draw("مرحبا بكم في القناة", chars=5)      # al «escribirse», empieza por la derecha
        self.assertGreater(np.nonzero(escrito.any(0))[0].min(), escrito.shape[1] * .6)

    def test_punctuation_falls_on_its_side(self):
        """La coma de «2025،» salía a la derecha del número: suelta, una cifra no sabe que la línea va al revés."""
        import re
        from studio.compositor import _right_to_left, _visual

        def marcas(s):
            li = [(m[0], m.start(), " ") for m in re.finditer(r"\S+", s)]
            return {x[0]: q for x, _, q in _visual(li, _right_to_left(s))}
        self.assertEqual(marcas("مرحبا 2025، كيف"), {"كيف": "", "2025،": "\u200f", "مرحبا": ""})
        self.assertEqual(marcas("أحب YouTube، حقا")["YouTube،"], "\u200f")
        self.assertEqual(marcas("Hello مرحبا، you 2025!"), {"Hello": "", "مرحبا،": "\u200e", "you": "", "2025!": ""})
        coma, solo = self.draw("مرحبا ،2025")[0], self.draw("مرحبا 2025،")[0]
        self.assertEqual(coma.shape[0], solo.shape[0])
        izq = np.nonzero(solo.any(0))[0].min()
        self.assertGreater(np.nonzero(solo[:, izq:izq + 4].any(1))[0].min(), solo.shape[0] * .4)        # lo primero por la izquierda es la coma, abajo

    def test_chinese_and_japanese_break_into_lines(self):
        """No llevan espacios: el título entero contaba como una palabra y la letra se encogía hasta no leerse."""
        from studio.fonts import BREAK
        uno, _ = self.draw("日本語", size=.1)
        for s in ("これはとても長い日本語のタイトルなので、自動的に改行されるはずです。", "欢迎来到我的频道，今天我们来学习如何剪辑视频，非常简单。"):
            m, _ = self.draw(s, size=.1, wrap=.8)
            self.assertGreater(m.shape[0], uno.shape[0] * 1.8)
            self.assertLessEqual(m.shape[1], 480 * 16 / 9)
        trozos = BREAK.split("「世界」、iPhone 15で。ちょっと")
        self.assertIn("iPhone 15", trozos)
        self.assertFalse([x for x in trozos if x[0] in "」、。ょっ" or x[-1] == "「"], trozos)

    def test_the_word_being_spoken(self):
        from studio.compositor import _spoken
        self.assertEqual(_spoken("hola a todos", ["hola", "a", "todos"], 2), (7, 12))
        self.assertEqual(_spoken("今日は晴れ", ["今日", "は", "晴れ"], 2), (3, 5))
        self.assertEqual(_spoken("texto cambiado a mano del todo", ["hola", "todos"], 1), ())
        self.assertEqual(_spoken("hola", ["hola"], -1), ())

    def test_greek_uses_one_font_for_the_whole_word(self):
        """Montserrat solo trae unas pocas letras griegas: «τίτλος» salía con la λ en otro tipo."""
        from studio.compositor import _family
        self.assertEqual(_family("Montserrat", "λτ"), "Inter")
        self.assertEqual(_family("Montserrat", "Ωπ"), "Montserrat")
        self.assertEqual(_family("Montserrat", ""), "Montserrat")
        (a, _), (b, _) = (self.draw("Τίτλος", font=f) for f in ("Montserrat", "Inter"))
        self.assertTrue(np.array_equal(a, b))

    def test_bold_reaches_the_system_letters(self):
        """El botón «negrita» no hacía nada en árabe ni en hindi con las letras que traen todos los grosores en un archivo."""
        from PySide6.QtGui import QFontDatabase
        for s, w in (("مرحبا", QFontDatabase.WritingSystem.Arabic), ("नमस्ते", QFontDatabase.WritingSystem.Devanagari),
                     ("日本語", QFontDatabase.WritingSystem.Japanese), ("中文", QFontDatabase.WritingSystem.SimplifiedChinese)):
            if not any(QFontDatabase.bold(f, e) for f in QFontDatabase.families(w) for e in QFontDatabase.styles(f)):
                continue        # este equipo no tiene ninguna negrita para ese idioma
            with self.subTest(s):
                fina, gorda = (int(self.draw(s, bold=b)[0].sum()) for b in (False, True))
                self.assertGreater(gorda, fina * 1.1)


if __name__ == "__main__":
    unittest.main()
