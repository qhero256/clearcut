"""
Exportar el proyecto. Corre en un proceso aparte (`studio/worker.py`): la
ventana sigue libre, se puede cancelar al momento y un fallo no cierra el
editor.
"""

import os
import queue
import tempfile
import threading
from dataclasses import dataclass
from fractions import Fraction

import av
import av.filter
import numpy as np

from core.utils import decimal_point
from studio import fx, looks
from studio.audio import SR, Mixer
from studio.compositor import Compositor
from studio.media import FramePool, has_alpha
from studio.model import Project


@dataclass
class Export:
    path: str = ""
    format: str = "mp4"             # mp4 | hevc | av1 | webm | mov | gif | mp3 | wav
    height: int = 1080              # lado corto
    fps: float = 0.0                # 0 = el del proyecto
    quality: str = "alta"           # maxima | alta | media | ligera
    gpu: bool = True
    loudness: float = -14.0         # 0 = sin tocar el volumen
    start: float = 0.0
    end: float = 0.0                # 0 = hasta el final
    threads: int = 0
    speed: str = "equilibrado"      # rapido | equilibrado | mejor


FORMATS = {
    "mp4": ("MP4 (H.264)", ".mp4", "El que funciona en todas partes"),
    "hevc": ("MP4 (HEVC)", ".mp4", "Mitad de peso, tarda más"),
    "av1": ("MP4 (AV1)", ".mp4", "El más ligero, para PCs potentes"),
    "webm": ("WebM (VP9)", ".webm", "Para páginas web"),
    "mov": ("MOV (ProRes)", ".mov", "Para seguir editando; pesa mucho"),
    "gif": ("GIF animado", ".gif", "Corto y sin sonido"),
    "mp3": ("Solo audio MP3", ".mp3", "Pódcast o música"),
    "wav": ("Solo audio WAV", ".wav", "Audio sin pérdida"),
}
_CRF = {"mp4": (15, 19, 23, 28), "hevc": (17, 21, 25, 30), "av1": (22, 28, 34, 42), "webm": (20, 28, 33, 40)}
_QUALITY = ("maxima", "alta", "media", "ligera")
_X264 = {"rapido": "veryfast", "equilibrado": "faster", "mejor": "slow"}
_HW = {"mp4": ("h264_nvenc", "h264_videotoolbox", "h264_qsv", "h264_amf"),
       "hevc": ("hevc_nvenc", "hevc_videotoolbox", "hevc_qsv", "hevc_amf"), "av1": ("av1_nvenc", "av1_qsv", "av1_amf")}


def frame_size(project, height: int) -> tuple[int, int]:
    """`height` es el lado corto: «1080p» en vertical son 1080×1920."""
    k = height / min(project.width, project.height)
    return max(2, round(project.width * k / 2) * 2), max(2, round(project.height * k / 2) * 2)


def _hw_options(codec: str, crf: int) -> dict:
    if "nvenc" in codec:
        return {"rc": "vbr", "cq": str(crf + 2), "b": "0", "preset": "p5"}
    if "qsv" in codec:
        return {"global_quality": str(crf + 2)}
    if "amf" in codec:
        return {"rc": "cqp", "qp_i": str(crf + 1), "qp_p": str(crf + 3), "quality": "quality"}
    return {"q:v": str(max(20, 100 - crf * 2))}


_tested = {}


def gpu_codec(fmt: str) -> str | None:
    """Codificador de la tarjeta gráfica que funciona DE VERDAD aquí (que exista no basta)."""
    if fmt in _tested:
        return _tested[fmt]
    ok = None
    for name in _HW.get(fmt, ()):
        try:
            c = av.CodecContext.create(name, "w")
            c.width, c.height, c.pix_fmt = 640, 360, "nv12" if "nvenc" not in name else "yuv420p"
            c.framerate, c.time_base = Fraction(30), Fraction(1, 30)
            n = 0
            for i in range(8):
                f = av.VideoFrame(640, 360, c.pix_fmt)
                f.pts = i
                n += len(c.encode(f))
            if n + len(c.encode(None)):
                ok = name
                break
        except Exception:
            continue
    _tested[fmt] = ok
    return ok


class _ToYuv:
    """Pasa las imágenes al formato del video con el color bien etiquetado (BT.709)."""

    def __init__(self, w, h, pix):
        self.w, self.h, self.pix, self.graphs = w, h, pix, {}

    def __call__(self, f, key, matrix=None):
        g = self.graphs.get(key)
        if g is None:
            g = av.filter.Graph()
            yuv = f.format.name.startswith(("yuv", "nv", "p0"))
            arg = f"video_size={f.width}x{f.height}:pix_fmt={f.format.name}:time_base=1/1000"
            if yuv:
                arg += f":colorspace={int(f.colorspace or 2)}:range={int(f.color_range or 0)}"
            n = g.add("buffer", arg)
            esc = f"w={self.w}:h={self.h}:flags=bicubic+accurate_rnd+full_chroma_int:out_color_matrix=bt709:out_range=limited"
            if matrix:
                esc += f":in_color_matrix={matrix}"
            for nom, a in (("scale", esc), ("format", self.pix), ("buffersink", None)):
                x = g.add(nom, a) if a else g.add(nom)
                n.link_to(x)
                n = x
            g.configure()
            if len(self.graphs) > 8:
                self.graphs.clear()
            self.graphs[key] = g
        f.pts, f.time_base = None, Fraction(1, 1000)
        g.push(f)
        o = g.pull()
        o.colorspace, o.color_range = 1, 1
        return o


def plain_clip(project, t: float, ratio: float):
    """El clip que se ve si no hay NADA que componer: se copia directo, sin pasar por RGB."""
    found = None
    for tr in project.tracks:
        if tr.kind != "video" or tr.hidden:
            continue
        c, otro, _ = Compositor.active(tr, t)
        if otro is not None:
            return None
        if c is not None:
            if found is not None:
                return None
            found = c
    c = found
    if c is None or c.kind != "video" or c.keys or c.mask or c.chroma or c.effect or c.vignette or c.sharpen \
            or c.blur or c.grain or c.radius or c.flip_h or c.flip_v or c.x or c.y or c.rotation or c.scale != 1 \
            or c.opacity != 1 or c.blend != "normal" or any(c.crop) or looks.spec(c):
        return None
    if any(fx.pose(c, t - c.start)[k] != v for k, v in
           (("dx", 0), ("dy", 0), ("sx", 1), ("sy", 1), ("rot", 0), ("op", 1), ("soft", 0), ("clip", (0, 0, 0, 0)))):
        return None
    return c


def measure(project, a: float, b: float, step) -> float:
    """Volumen percibido (LUFS, BS.1770) de la mezcla entre `a` y `b`. -70 = silencio."""
    g = av.filter.Graph()
    n = src = g.add_abuffer(sample_rate=SR, format="flt", layout="stereo")
    for nom, arg in (("highshelf", "f=1681.97:g=3.9998:t=q:w=0.7072"), ("highpass", "f=38.135:t=q:w=0.5003"),
                     ("aformat", "sample_fmts=flt")):
        x = g.add(nom, arg)
        n.link_to(x)
        n = x
    n.link_to(g.add("abuffersink"))
    g.configure()
    m, k = Mixer(), SR // 10
    pot, pos, fin = [], round(a * SR), round(b * SR)
    while pos < fin:
        x = m.mix(project, pos, k * 20)
        src.push(_audio_frame(x))
        while True:
            try:
                y = g.pull().to_ndarray().reshape(-1, 2)
            except (av.BlockingIOError, av.EOFError):
                break
            q = len(y) // k
            pot += (y[:q * k].reshape(q, k, 2) ** 2).mean(axis=1).sum(axis=1).tolist()
        pos += k * 20
        step(min(1.0, (pos - a * SR) / max(1, fin - a * SR)))
    m.close()
    p = np.asarray(pot)
    if len(p) < 4:
        return -70.0
    p = np.convolve(p, np.ones(4) / 4, "valid")         # ventanas de 400 ms cada 100 ms
    p = p[p > 10 ** ((-70 + .691) / 10)]
    if not len(p):
        return -70.0
    p = p[p > p.mean() * .1]
    return float(-.691 + 10 * np.log10(p.mean()))


def _audio_frame(x: np.ndarray):
    f = av.AudioFrame.from_ndarray(np.ascontiguousarray(x, "float32").reshape(1, -1), format="flt", layout="stereo")
    f.sample_rate = SR
    return f


class _Loud:
    """Sube o baja al volumen pedido y sujeta los picos."""

    def __init__(self, gain_db: float):
        g = av.filter.Graph()
        n = self.src = g.add_abuffer(sample_rate=SR, format="flt", layout="stereo")
        for nom, arg in (("volume", f"{gain_db:.2f}dB"), ("alimiter", "limit=0.89:attack=5:release=80:level=0:latency=1"),
                         ("aformat", f"sample_fmts=flt:sample_rates={SR}:channel_layouts=stereo")):
            x = g.add(nom, arg)
            n.link_to(x)
            n = x
        n.link_to(g.add("abuffersink"))
        g.configure()
        self.g = g

    def __call__(self, x):
        self.src.push(_audio_frame(x) if x is not None else None)
        out = []
        while True:
            try:
                out.append(self.g.pull().to_ndarray().reshape(-1, 2))
            except (av.BlockingIOError, av.EOFError):
                return out


def export(project: Project, o: Export, progress=lambda m, p: None, cancel=lambda: False) -> str:
    """Escribe el archivo final. Devuelve su ruta."""
    decimal_point()
    fin = min(o.end or project.duration, project.duration)
    ini = max(0.0, min(o.start, fin))
    dur = fin - ini
    if dur <= 0.02:
        raise RuntimeError("El proyecto está vacío: añade algún clip a la línea de tiempo.")
    if o.format not in FORMATS:
        raise RuntimeError("Formato de salida desconocido.")
    solo_audio, sin_audio = o.format in ("mp3", "wav"), o.format == "gif"
    suena = any(c.sounds and not t.muted for t in project.tracks for c in t.clips)
    if solo_audio and not suena:
        raise RuntimeError("El proyecto no tiene sonido.")

    gan = 0.0
    if suena and not sin_audio and o.loudness:
        progress("Midiendo el volumen…", 0.0)
        lufs = measure(project, ini, fin, lambda p: progress("Midiendo el volumen…", 0.05 * p))
        gan = 0.0 if lufs <= -69 else max(-20.0, min(20.0, o.loudness - lufs))

    carpeta = os.path.dirname(os.path.abspath(o.path))
    os.makedirs(carpeta, exist_ok=True)
    ext = FORMATS[o.format][1]
    fd, tmp = tempfile.mkstemp(suffix=ext, prefix=".clearcut-", dir=carpeta)
    os.close(fd)
    try:
        _write(project, o, tmp, ini, dur, gan, suena and not sin_audio, solo_audio, progress, cancel)
        if os.name != "nt":
            um = os.umask(0)
            os.umask(um)
            os.chmod(tmp, 0o666 & ~um)      # mkstemp lo deja solo para el dueño
        os.replace(tmp, o.path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    progress("Listo", 1.0)
    return o.path


def _video_stream(c, o: Export, w, h, fps, threads):
    q = _QUALITY.index(o.quality) if o.quality in _QUALITY else 1
    fr = Fraction(fps).limit_denominator(1001)
    if o.format == "gif":
        s = c.add_stream("gif", rate=fr)
        s.codec_context.pix_fmt = "pal8"
    elif o.format == "mov":
        s = c.add_stream("prores_ks", rate=fr, options={"profile": ("3", "3", "2", "1")[q], "vendor": "apl0"})
        s.codec_context.pix_fmt = "yuv422p10le"
    else:
        crf = _CRF[o.format][q]
        hw = gpu_codec(o.format) if o.gpu else None
        if hw:
            s = c.add_stream(hw, rate=fr, options=_hw_options(hw, crf))
            s.codec_context.pix_fmt = "yuv420p" if "nvenc" in hw or "videotoolbox" in hw else "nv12"
        elif o.format == "mp4":
            s = c.add_stream("libx264", rate=fr, options={"crf": str(crf), "preset": _X264.get(o.speed, "faster")})
            s.codec_context.pix_fmt = "yuv420p"
        elif o.format == "hevc":
            s = c.add_stream("libx265", rate=fr, options={"crf": str(crf), "preset": _X264.get(o.speed, "faster"),
                                                         "x265-params": "log-level=none"})
            s.codec_context.pix_fmt = "yuv420p"
            s.codec_context.codec_tag = "hvc1"      # sin esto no se abre en Apple
        elif o.format == "av1":
            s = c.add_stream("libsvtav1", rate=fr, options={
                "crf": str(crf), "preset": {"rapido": "10", "equilibrado": "8", "mejor": "5"}.get(o.speed, "8")})
            s.codec_context.pix_fmt = "yuv420p10le"
        else:
            s = c.add_stream("libvpx-vp9", rate=fr, options={"crf": str(crf), "b": "0", "row-mt": "1",
                                                            "cpu-used": {"rapido": "6", "mejor": "2"}.get(o.speed, "4")})
            s.codec_context.pix_fmt = "yuv420p"
    cc = s.codec_context
    cc.width, cc.height = w, h
    cc.time_base = 1 / fr
    if o.format != "gif":
        cc.gop_size = max(12, round(fps * 2))
        cc.color_range, cc.colorspace, cc.color_primaries, cc.color_trc = 1, 1, 1, 1
    if threads:
        cc.thread_count = threads
    return s


def _write(project, o, tmp, ini, dur, gan, suena, solo_audio, progress, cancel):
    fps = o.fps or project.fps
    if o.format == "gif":
        fps = min(fps, 15)
    w, h = frame_size(project, o.height)
    total = max(1, round(dur * fps))
    opts = {"movflags": "+faststart"} if o.format in ("mp4", "hevc", "av1", "mov") else {}
    with av.open(tmp, "w", options=opts) as c:
        c.metadata["encoder"] = "ClearCut · qhero.net"
        vs = None if solo_audio else _video_stream(c, o, w, h, fps, o.threads)
        sa = None
        if suena:
            cod = {"mp3": "libmp3lame", "wav": "pcm_s24le", "webm": "libopus", "mov": "pcm_s24le"}.get(o.format, "aac")
            sa = c.add_stream(cod, rate=SR)
            sa.codec_context.layout = "stereo"
            if not cod.startswith("pcm"):
                sa.codec_context.bit_rate = 192_000 if o.quality == "ligera" else 320_000
        mixer, loud = Mixer(), _Loud(gan)
        fifo = av.AudioFifo()
        n_total, estado = round(dur * SR), {"leidas": 0, "escritas": 0}

        def sonido(hasta: int):
            """Codifica el sonido hasta la muestra `hasta` (relativa al inicio)."""
            tam = sa.codec_context.frame_size or 4096
            while estado["leidas"] < min(hasta, n_total):
                k = min(8192, n_total - estado["leidas"])
                trozos = loud(mixer.mix(project, round(ini * SR) + estado["leidas"], k))
                estado["leidas"] += k
                if estado["leidas"] >= n_total:
                    trozos += loud(None)
                for x in trozos:
                    x = x[:n_total - estado["escritas"]]
                    if len(x):
                        f = _audio_frame(x)
                        f.pts, f.time_base = estado["escritas"], Fraction(1, SR)
                        estado["escritas"] += len(x)
                        fifo.write(f)
                fin = estado["leidas"] >= n_total
                while (f := fifo.read(tam, partial=fin)) is not None:
                    f.time_base = Fraction(1, SR)
                    c.mux(sa.encode(f))
            if estado["leidas"] >= n_total and not estado.get("fin"):
                estado["fin"] = True
                c.mux(sa.encode(None))

        try:
            if vs is None:
                for i in range(0, n_total + SR * 5, SR * 5):
                    if cancel():
                        raise InterruptedError
                    sonido(i + SR * 5)
                    progress("Exportando el sonido…", 0.05 + 0.94 * min(1.0, i / n_total))
                return
            for i, f in enumerate(_frames(project, o, w, h, fps, ini, total, vs.codec_context.pix_fmt, cancel)):
                f.pts, f.time_base = i, 1 / Fraction(fps).limit_denominator(1001)
                if sa and i % 8 == 0:
                    sonido(round((i + 24) / fps * SR))
                c.mux(vs.encode(f))
                if i % 5 == 0:
                    progress(f"Exportando… {i * 100 // total} %", 0.05 + 0.94 * i / total)
            if sa:
                sonido(n_total)
            c.mux(vs.encode(None))
        finally:
            mixer.close()


def _frames(project, o, w, h, fps, ini, total, pix, cancel):
    """Fotogramas ya en el formato del video. Se componen en otro hilo para aprovechar los dos núcleos."""
    cola, parar = queue.Queue(6), threading.Event()

    def poner(x):
        while not parar.is_set():
            try:
                return cola.put(x, timeout=.2)
            except queue.Full:
                pass

    def trabajo():
        pool = FramePool(6, final=2 if o.speed == "mejor" else 1)
        comp, yuv = Compositor(pool, final=True), _ToYuv(w, h, "rgb24" if pix == "pal8" else pix)
        try:
            for i in range(total):
                if parar.is_set():
                    return
                t = ini + i / fps
                c = plain_clip(project, t, w / h) if pix != "pal8" else None
                f = None
                if c is not None:
                    pool.begin()
                    sw, sh = pool.source_size(c)
                    r = pool.reader(c.path, c.id)
                    if r and not r.rotation and sw and (abs(sw / sh - w / h) < .004):
                        s = r.get(c.source_time(t - c.start, 1 / project.fps))
                        if s is not None and int(s.color_trc or 0) not in (16, 18) and not has_alpha(s.format.name):
                            m = None if s.colorspace not in (None, 0, 2) else \
                                "bt709" if s.height >= 700 or s.width >= 1200 else "bt601"
                            f = yuv(s, ("d", s.width, s.height, s.format.name, int(s.colorspace or 2),
                                        int(s.color_range or 0)), m)
                if f is None:
                    q = comp.render(project, t, (w, h))
                    b = av.VideoFrame.from_ndarray(
                        np.frombuffer(q.constBits(), "uint8").reshape(h, w, 4), format="bgra")
                    f = yuv(b, "rgb")
                poner(f)
            poner(None)
        except BaseException as e:
            poner(e)
        finally:
            pool.close()

    th = threading.Thread(target=trabajo, daemon=True)
    th.start()
    gif = _Gif(w, h) if pix == "pal8" else None
    try:
        while True:
            if cancel():
                raise InterruptedError
            f = cola.get()
            if f is None:
                return
            if isinstance(f, BaseException):
                raise f
            yield gif(f) if gif else f
    finally:
        parar.set()
        th.join(10)


class _Gif:
    """Una paleta propia por fotograma: colores fieles y sin guardar todo el video en memoria."""

    def __init__(self, w, h):
        g = av.filter.Graph()
        self.src = g.add("buffer", f"video_size={w}x{h}:pix_fmt=rgb24:time_base=1/1000")
        s, gen, use = g.add("split"), g.add("palettegen", "stats_mode=single"), g.add("paletteuse", "new=1:dither=bayer:bayer_scale=4")
        out = g.add("buffersink")
        self.src.link_to(s)
        s.link_to(use, 0, 0)
        s.link_to(gen, 1, 0)
        gen.link_to(use, 0, 1)
        use.link_to(out)
        g.configure()
        self.g, self.n = g, 0

    def __call__(self, f):
        f.pts, f.time_base = self.n, Fraction(1, 1000)
        self.n += 1
        self.src.push(f)
        return self.g.pull()


# ── proceso aparte ───────────────────────────────────────────────────────────
