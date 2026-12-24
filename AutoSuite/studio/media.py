"""
Lectura de medios: fotogramas ya escalados y coloreados, miniaturas y ondas.

Los efectos los aplica libavfilter sobre el fotograma YA reducido al tamaño en
que se va a ver: por eso la vista previa es ligera en PCs modestos.
"""

import collections
import os
import threading
import time

import av
import av.filter
import numpy as np
from PySide6.QtCore import QObject, Qt, QThreadPool, QRunnable, Signal
from PySide6.QtGui import QImage, QImageIOHandler, QImageReader

from core.i18n import tp
from core.utils import AUDIO_EXTS, VIDEO_EXTS, decimal_point
from studio import looks

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".svg", ".avif", ".tif", ".tiff"}
MEDIA_EXTS = VIDEO_EXTS | AUDIO_EXTS | IMAGE_EXTS
av.logging.set_level(av.logging.PANIC)
QImageReader.setAllocationLimit(512)


def kind_of(path: str) -> str:
    e = os.path.splitext(path)[1].lower()
    return "image" if e in IMAGE_EXTS else "audio" if e in AUDIO_EXTS else "video" if e in VIDEO_EXTS else ""


def video_stream(c):
    """El video de verdad (en un mp3, la carátula también cuenta como «video»)."""
    return next((s for s in c.streams.video if not s.disposition & 0x400), None)


def info(path: str) -> dict:
    """Datos para la biblioteca. Lanza si el archivo no se puede usar."""
    k = kind_of(path)
    if k == "image":
        r = QImageReader(path)
        s = r.size()
        if not r.canRead() or s.isEmpty():
            raise RuntimeError("No se pudo leer la imagen.")
        if r.transformation() & QImageIOHandler.Transformation.TransformationRotate90:      # foto de móvil, de pie
            s.transpose()
        return {"kind": "image", "width": s.width(), "height": s.height(), "duration": 0.0, "audio": False, "fps": 0.0}
    from core.utils import probe
    d = probe(path)
    if not d["video"] and not d["audio"]:
        raise RuntimeError("El archivo no tiene imagen ni sonido.")
    d["kind"] = "video" if d["video"] else "audio"
    if d["video"]:                      # móvil de pie o píxeles alargados: el tamaño que de verdad se ve
        r = VideoReader(path, 1)
        try:
            if r.get(0) is None:
                raise RuntimeError("No se pudo leer la imagen del video.")
            d["width"], d["height"] = r.size
        finally:
            r.close()
    return d


def has_alpha(pix: str) -> bool:
    return pix.startswith(("yuva", "rgba", "bgra", "gbrap", "argb", "abgr", "ya", "pal"))


class VideoReader:
    """Un archivo de video abierto. Da el fotograma que toca en cada segundo."""

    BACK = 150_000_000      # memoria para reproducir hacia atrás

    def __init__(self, path: str, threads: int = 0):
        self.c = av.open(path)
        self.s = video_stream(self.c)
        if self.s is None:
            self.c.close()
            raise RuntimeError("sin video")
        cc = self.s.codec_context
        cc.thread_type = "AUTO"
        if threads:
            cc.thread_count = threads
        self.base = float(self.s.time_base or 1 / 1000)
        self.t0 = (self.s.start_time or 0) * self.base
        self.fps = float(self.s.average_rate or 30) or 30.0
        self.cur = self.nxt = None      # (tiempo, fotograma) mostrado y el siguiente
        self.it = None
        self.back = collections.deque()
        self.rotation = 0
        self.dead = False

    def close(self):
        self.it = self.cur = self.nxt = None
        self.back.clear()
        self.c.close()

    @property
    def size(self) -> tuple[int, int]:
        """Tamaño ya derecho (hay que haber leído un fotograma para saber el giro)."""
        w, h = self.s.codec_context.width, self.s.codec_context.height
        sar = self.s.sample_aspect_ratio
        if sar and sar != 1:
            w = round(w * float(sar))
        return (h, w) if self.rotation % 180 else (w, h)

    def _time(self, f) -> float:
        return (f.pts * self.base - self.t0) if f.pts is not None else (self.cur[0] + 1 / self.fps if self.cur else 0.0)

    def _seek(self, t: float):
        self.c.seek(max(0, int((t + self.t0) / self.base)), stream=self.s)
        self.it = self._decode()
        self.cur = self.nxt = None

    def _decode(self):
        """Paquete a paquete: así uno dañado se salta. Con `decode()` a secas, el video se quedaba congelado ahí."""
        for q in self.c.demux(self.s):
            try:
                yield from q.decode()
            except av.EOFError:
                return
            except av.FFmpegError:
                continue

    def _next(self):
        while self.it is not None:
            try:
                f = next(self.it)
            except (StopIteration, av.EOFError):
                self.it = None
            except av.FFmpegError:
                self.it = None      # el archivo está cortado
            else:
                self.rotation = f.rotation or 0
                return self._time(f), f
        return None

    def get(self, t: float, quick: bool = False):
        """
        Fotograma visible en el segundo `t`. `quick` vale con el más cercano que
        salga enseguida (al arrastrar el cursor).
        """
        eps = 0.25 / self.fps
        for a, b, f in self.back:
            if a - eps <= t < b - eps:
                return f
        if self.cur and self.cur[0] - eps <= t and (self.nxt is None and self.it is None or
                                                    self.nxt and t < self.nxt[0] - eps):
            return self.cur[1]
        atras = self.cur is not None and t < self.cur[0] - eps
        if self.cur is None or atras or t > self.cur[0] + (0.5 if quick else 3.0):
            cerca = atras and self.cur[0] - t < 1.0 and not quick
            self._seek(max(0.0, t - 0.7) if cerca else t)
            if cerca:
                return self._fill_back(t)
        self.back.clear()
        if self.nxt is None:
            self.nxt = self._next()
        while self.nxt is not None:
            if self.cur is not None and self.nxt[0] > t + eps:
                break
            self.cur, self.nxt = self.nxt, None
            if quick:
                break
            self.nxt = self._next()
        return self.cur[1] if self.cur else None

    def _fill_back(self, t: float):
        """Guarda el último medio segundo para que ir hacia atrás no busque cada vez."""
        self.back.clear()
        ant, peso = None, 0
        while True:
            n = self._next()
            if ant:
                self.back.append((ant[0], n[0] if n else ant[0] + 1 / self.fps, ant[1]))
                peso += ant[1].width * ant[1].height * 1.5
                while peso > self.BACK and len(self.back) > 1:
                    f = self.back.popleft()[2]
                    peso -= f.width * f.height * 1.5
            if n is None or (ant and n[0] > t + 0.25 / self.fps):
                self.cur, self.nxt = (n or ant), None
                break
            ant = n
        return self.back[-1][2] if self.back else (self.cur[1] if self.cur else None)


class Look:
    """Cadena de filtros de un clip: recorte, tamaño, color, desenfoque, croma…"""

    def __init__(self, clip, frame, size: tuple[int, int], rotation: int, final: bool):
        g = av.filter.Graph()
        cc = frame
        arg = f"video_size={cc.width}x{cc.height}:pix_fmt={cc.format.name}:time_base=1/1000"
        if cc.format.name.startswith(("yuv", "nv", "p0")):
            # Sin declararlo, ffmpeg avisa y rehace la cadena en cada fotograma.
            arg += f":colorspace={int(cc.colorspace or 2)}:range={int(cc.color_range or 0)}"
        n = g.add("buffer", arg)
        self.src = n

        def add(name, *a, **k):
            nonlocal n
            f = g.add(name, *a, **{x: str(y) for x, y in k.items()})
            n.link_to(f)
            n = f
        l, t, r, b = clip.crop
        W, H = cc.width, cc.height
        rot = rotation % 360
        if any(clip.crop):
            # el recorte se define sobre la imagen ya derecha
            for _ in range(rot // 90):
                l, t, r, b = b, l, t, r
            cw, ch = max(2, int(W * (1 - l - r)) // 2 * 2), max(2, int(H * (1 - t - b)) // 2 * 2)
            add("crop", w=cw, h=ch, x=int(W * l) // 2 * 2, y=int(H * t) // 2 * 2)
        w, h = size if rot in (0, 180) else size[::-1]
        escala = {"w": w, "h": h, "flags": ("bilinear", "bicubic+accurate_rnd", "bicubic+accurate_rnd+full_chroma_int")[int(final)],
                  "out_range": "full"}
        if cc.format.name.startswith(("yuv", "nv", "p0")) and cc.colorspace in (None, 0, 2):
            escala["in_color_matrix"] = "bt709" if H >= 700 or W >= 1200 else "bt601"
        add("scale", **escala)
        s = looks.spec(clip, int(cc.color_trc or 0))
        alfa = clip.chroma
        if clip.chroma:
            add("format", "yuva444p")
            add("chromakey", color=clip.chroma_color, similarity=round(clip.chroma_sim, 3),
                blend=round(clip.chroma_smooth, 3))
            add("format", "gbrap")
            rr, gg, bb = (int(clip.chroma_color[i:i + 2], 16) for i in (1, 3, 5))
            if max(gg, bb) > rr:
                add("despill", type="green" if gg >= bb else "blue")
        if s:
            add("format", "gbrap" if alfa else "gbrp")
            add("lut3d", file=looks.cube_file(s), interp="tetrahedral")
        k = clip.effect_amount
        esc = h / 1080
        if clip.sharpen:
            add("format", "gbrap" if alfa else "gbrp")
            add("unsharp", lx=5, ly=5, la=round(clip.sharpen * 1.6, 2))
        if clip.effect in ("rgb", "vhs", "glitch"):
            add("format", "gbrap" if alfa else "gbrp")
            d = max(1, round(k * 22 * esc))
            add("rgbashift", rh=d, bh=-d, rv=0 if clip.effect != "glitch" else d // 3)
        if clip.effect == "pixel":
            p = max(2, round((4 + 60 * k) * esc))
            add("pixelize", w=p, h=p)
        if clip.effect == "bordes":
            add("format", "gbrp")
            add("edgedetect", mode="colormix" if k < .5 else "wires", low=.08, high=.2)
        if clip.effect == "poster":
            add("format", "gbrap" if alfa else "gbrp")
            q = max(16, int(90 * k + 20))
            e = f"floor(val/{q})*{q}*255/{255 // q * q}"
            add("lutrgb", r=e, g=e, b=e)
        blur = clip.blur ** 2 * 60 * esc
        if blur > .3:
            add("gblur", sigma=round(blur, 2), steps=2)
        ruido = max(clip.grain * 45, 14 * k if clip.effect == "vhs" else 0)
        if ruido >= 1:
            add("noise", alls=int(ruido), allf="t")
        if rot:
            for _ in range(rot // 90):
                add("transpose", dir="cclock")
        self.alfa = alfa or has_alpha(cc.format.name)
        add("format", "bgra")
        add("buffersink")
        g.configure()
        self.g = g

    def run(self, frame) -> QImage:
        self.src.push(frame)
        f = self.g.pull()
        return to_qimage(f, self.alfa)


from fractions import Fraction  # noqa: E402

av_tb = Fraction(1, 1000)


def to_qimage(f, alfa: bool) -> QImage:
    p = f.planes[0]
    q = QImage(memoryview(p), f.width, f.height, p.line_size,
               QImage.Format.Format_ARGB32 if alfa else QImage.Format.Format_RGB32)
    # El color se mezcla mucho más rápido «premultiplicado».
    return q.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied) if alfa else q.copy()


_LOOK_KEYS = ("crop", "chroma", "chroma_color", "chroma_sim", "chroma_smooth", "sharpen", "blur", "grain",
              "effect", "effect_amount", *looks._KEYS)


class FramePool:
    """
    Fotogramas de los clips para quien los pide (la vista previa o la
    exportación). Mantiene pocos videos abiertos: cada uno gasta memoria.
    """

    def __init__(self, max_open: int = 5, final: int = 0, proxies=None):
        # final: 0 = vista previa · 1 = exportar · 2 = exportar con el máximo detalle de color (el doble de lento)
        decimal_point()
        self.readers, self.looks, self.images = collections.OrderedDict(), collections.OrderedDict(), {}
        self.max_open, self.final, self.proxies = max_open, final, proxies or {}
        self.bad = {}           # ruta que no abrió → cuándo volver a intentarlo (un USB que se vuelve a conectar)

    def close(self):
        for r in self.readers.values():
            r.close()
        self.readers.clear()
        self.looks.clear()
        self.images.clear()

    def reader(self, path: str, uso) -> VideoReader | None:
        """`uso` separa dos clips del mismo archivo: compartir uno obligaría a buscar a cada rato."""
        path = self.proxies.get(path, path)
        k = (path, uso)
        r = self.readers.get(k)
        if r is None:
            if time.monotonic() < self.bad.get(path, 0):
                return None
            # Reaprovecha uno abierto del mismo archivo que ya no se use.
            for q in list(self.readers):
                if q[0] == path and q[1] != uso and not self.readers[q].dead and q not in self.fresh:
                    r = self.readers.pop(q)
                    break
            else:
                try:
                    r = VideoReader(path)
                except Exception:
                    self.bad[path] = time.monotonic() + 3
                    return None
            self.readers[k] = r
            while len(self.readers) > self.max_open:
                q = next((x for x in self.readers if x not in self.fresh and x != k), None)
                if q is None:
                    break
                self.readers.pop(q).close()
        self.readers.move_to_end(k)
        self.fresh.add(k)
        return r

    fresh = set()

    def begin(self):
        """Empieza un fotograma nuevo: lo usado hasta ahora puede cerrarse si hace falta sitio."""
        self.fresh = set()

    def source_size(self, clip) -> tuple[int, int]:
        """Tamaño de la imagen ya derecha y recortada."""
        if clip.kind == "image":
            im = self.image(clip.path)
            w, h = (im.width(), im.height()) if im else (0, 0)
        else:
            r = self.reader(clip.path, clip.id)
            if r is None:
                return 0, 0
            if r.cur is None and not r.back:
                r.get(clip.src_in)
            w, h = r.size
        l, t, rr, b = clip.crop
        return max(1, round(w * (1 - l - rr))), max(1, round(h * (1 - t - b)))

    def image(self, path: str) -> QImage | None:
        im = self.images.get(path)
        if im is None and time.monotonic() >= self.bad.get(path, 0):
            r = QImageReader(path)
            r.setAutoTransform(True)
            s = r.size()
            if s.isValid() and max(s.width(), s.height()) > 4096:
                r.setScaledSize(s.scaled(4096, 4096, Qt.AspectRatioMode.KeepAspectRatio))
            im = r.read()
            if im.isNull():
                self.bad[path] = time.monotonic() + 3
                return None
            im = im.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied if im.hasAlphaChannel()
                                    else QImage.Format.Format_RGB32)
            if len(self.images) > 24:
                self.images.pop(next(iter(self.images)))
            self.images[path] = im
        return im

    def frame(self, clip, src_t: float, size: tuple[int, int], quick: bool = False) -> QImage | None:
        """Imagen del clip en el segundo `src_t` del archivo, ya con su color, a tamaño `size`."""
        size = (max(2, size[0] // 2 * 2), max(2, size[1] // 2 * 2))
        if clip.kind == "image":
            return self._still(clip, size)
        r = self.reader(clip.path, clip.id)
        f = r.get(src_t, quick) if r else None
        if f is None:
            return None
        k = (clip.id, size, f.width, f.height, f.format.name, r.rotation, int(f.colorspace or 0),
             *(tuple(v) if isinstance(v := getattr(clip, a), list) else v for a in _LOOK_KEYS))
        g = self.looks.get(k)
        if g is None:
            g = self.looks[k] = Look(clip, f, size, r.rotation, self.final)
            while len(self.looks) > 16:
                self.looks.popitem(last=False)
        self.looks.move_to_end(k)
        f.pts, f.time_base = None, av_tb
        im = g.run(f)
        return self._masked(im, clip, src_t, quick) if clip.mask else im

    def _masked(self, im: QImage, clip, src_t: float, quick: bool) -> QImage:
        r = self.reader(clip.mask, -clip.id)
        m = r.get(src_t, quick) if r else None
        if m is None:
            return im
        l, t, rr, b = clip.crop         # la máscara es del cuadro entero: se recorta igual que la imagen
        W, H = max(2, round(im.width() / (1 - l - rr))), max(2, round(im.height() / (1 - t - b)))
        x, y = min(round(W * l), W - im.width()), min(round(H * t), H - im.height())
        g = m.reformat(W, H, "gray").to_ndarray()[max(0, y):, max(0, x):][:im.height(), :im.width()]
        im = im.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
        a = np.frombuffer(im.bits(), "uint8").reshape(im.height(), im.bytesPerLine())[:, :im.width() * 4]
        a = a.reshape(im.height(), im.width(), 4)
        a[:] = (a.astype("uint16") * g[..., None] // 255).astype("uint8")
        return im

    def _still(self, clip, size) -> QImage | None:
        # En las fotos, `mask` es la misma foto ya sin fondo (PNG).
        k = (clip.mask or clip.path, size, *(tuple(v) if isinstance(v := getattr(clip, a), list) else v for a in _LOOK_KEYS))
        im = self.looks.get(k)
        if im is None:
            src = self.image(clip.mask) or self.image(clip.path) if clip.mask else self.image(clip.path)
            if src is None:
                return None
            if any(getattr(clip, a) for a in ("chroma", "sharpen", "blur", "grain", "effect", *looks._KEYS[2:], "filter")):
                q = src.convertToFormat(QImage.Format.Format_ARGB32 if src.hasAlphaChannel() else QImage.Format.Format_RGB32)
                a = np.frombuffer(q.constBits(), "uint8").reshape(q.height(), q.width(), 4)
                f = av.VideoFrame.from_ndarray(a, format="bgra")
                f.time_base = av_tb
                im = Look(clip, f, size, 0, self.final).run(f)
            else:
                l, t, r, b = clip.crop
                W, H = src.width(), src.height()
                im = src.copy(int(W * l), int(H * t), max(1, int(W * (1 - l - r))), max(1, int(H * (1 - t - b)))) \
                    if any(clip.crop) else src
                im = im.scaled(*size, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
            self.looks[k] = im
            while len(self.looks) > 16:
                self.looks.popitem(last=False)
        self.looks.move_to_end(k)
        return im


# ── miniaturas y ondas, en segundo plano ─────────────────────────────────────

class _Job(QRunnable):
    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def run(self):
        try:
            self.fn()
        except Exception:
            pass


class MediaCache(QObject):
    """Datos, miniaturas y onda de cada archivo. Todo en memoria: no escribe en el disco."""

    changed = Signal(str)
    THUMB_H = 54
    PEAKS = 100         # valores de onda por segundo

    def __init__(self):
        super().__init__()
        self.infos, self.errors, self.thumbs, self.peaks = {}, {}, {}, {}
        self.pool = QThreadPool()
        self.pool.setMaxThreadCount(1 if (os.cpu_count() or 2) <= 4 else 2)
        self.pool.setThreadPriority(self.pool.threadPriority().LowestPriority)
        self.asked, self.lock, self.stop = set(), threading.Lock(), False

    def shutdown(self):
        self.stop = True
        self.pool.clear()
        self.pool.waitForDone(3000)

    def info(self, path: str) -> dict | None:
        if path not in self.infos and path not in self.errors:
            try:
                self.infos[path] = info(path)
            except Exception as e:
                self.errors[path] = tp(str(e))
        return self.infos.get(path)

    def forget(self, path: str):
        """Olvida que falló: el archivo pudo volver (un USB) o arreglarse."""
        self.errors.pop(path, None)
        with self.lock:
            self.asked -= {(k, path) for k, listo in (("t", self.thumbs), ("w", self.peaks)) if path not in listo}

    def _ask(self, key, fn, prio=0):
        with self.lock:
            if key in self.asked or self.stop:
                return
            self.asked.add(key)
        self.pool.start(_Job(fn), prio)

    def cover(self, path: str) -> QImage | None:
        """Miniatura para la biblioteca."""
        t = self.thumbs.get(path)
        if t:
            return t.get(0) or next(iter(t.values()), None)
        self._ask(("t", path), lambda: self._thumbs(path), 1)
        return None

    def thumb(self, path: str, sec: float) -> QImage | None:
        t = self.thumbs.get(path)
        if t is None:
            self.cover(path)
            return None
        paso = self.step(path)
        i = int(sec / paso)
        for d in (0, -1, 1, -2, 2, -3, 3, -4, -5, -6, -7, -8):
            if i + d in t:
                return t[i + d]
        return next(iter(t.values()), None)

    def step(self, path: str) -> float:
        """Una miniatura cada tantos segundos: 60 por archivo como mucho."""
        d = (self.infos.get(path) or {}).get("duration") or 1
        return max(1.0, d / 60)

    def _thumbs(self, path: str):
        k = kind_of(path)
        if k == "image":
            r = QImageReader(path)
            r.setAutoTransform(True)
            s = r.size()
            if s.isValid():
                r.setScaledSize(s.scaled(400, self.THUMB_H * 2, Qt.AspectRatioMode.KeepAspectRatio))
            self.thumbs[path] = {0: r.read()}
            self.changed.emit(path)
            return
        if k != "video" or not self.info(path):
            return
        out = self.thumbs[path] = {}
        paso, dur = self.step(path), self.infos[path]["duration"]
        with av.open(path) as c:
            s = video_stream(c)
            s.codec_context.skip_frame = "NONKEY"       # solo fotogramas clave: baratísimo
            base, t0 = float(s.time_base), (s.start_time or 0)
            for i in range(int(dur / paso) + 1):
                if self.stop:
                    return
                if i in out:
                    continue
                try:
                    c.seek(int(i * paso / base) + t0, stream=s)
                    f = next(c.decode(s), None)
                except av.FFmpegError:
                    f = None
                if f is None:
                    continue
                w = max(2, round(f.width * self.THUMB_H * 1.6 / f.height / 2) * 2)
                im = to_qimage(f.reformat(w, round(self.THUMB_H * .8) * 2, "bgra"), False)
                if f.rotation:
                    from PySide6.QtGui import QTransform
                    im = im.transformed(QTransform().rotate(-f.rotation))
                out[max(0, int((f.pts * base - t0 * base) / paso))] = out[i] = im
                if i % 6 == 0:
                    self.changed.emit(path)
        self.changed.emit(path)

    def wave(self, path: str) -> np.ndarray | None:
        p = self.peaks.get(path)
        if p is None:
            self._ask(("w", path), lambda: self._wave(path))
        return p

    def _wave(self, path: str):
        d = self.info(path)
        if not d:               # no abre: que se repinte con la onda del original
            self.changed.emit(path)
        if not d or not d["audio"]:
            return
        n = int(d["duration"] * self.PEAKS) + 2
        out = np.zeros(n, "float32")
        from studio.audio import origin
        with av.open(path) as c:
            s = c.streams.audio[0]
            rs = av.AudioResampler("flt", "mono", 8000)
            t0 = origin(c, s)
            pos, k = None, 8000 // self.PEAKS
            cola, avisado = np.zeros(0, "float32"), 0
            for f in c.decode(s):
                if self.stop:
                    return
                if pos is None:
                    pos = max(0, int(((f.time or 0) - t0) * self.PEAKS))
                f.pts = None
                for g in rs.resample(f):
                    cola = np.concatenate([cola, g.to_ndarray().reshape(-1)])
                m = len(cola) // k
                if m >= 50:
                    v = np.abs(cola[:m * k]).reshape(m, k).max(axis=1)
                    if pos + m > len(out):
                        out = np.pad(out, (0, pos + m - len(out) + 1000))
                    out[pos:pos + m] = v
                    cola, pos = cola[m * k:], pos + m
                    if pos - avisado > 6000:
                        avisado = pos
                        self.peaks[path] = out
                        self.changed.emit(path)
        self.peaks[path] = out[:max(2, (pos or 0) + 1)]
        self.changed.emit(path)
