"""
Quitar el fondo sin pantalla verde.

De un video sale otro en grises (blanco = se queda) con los mismos tiempos que el
original; de una foto, un PNG ya transparente. El original no se toca.
"""

import os
from fractions import Fraction

import numpy as np

from modules import power

MAX = 1280          # lado mayor de la máscara: más no se nota y pesa


def _box(a: np.ndarray, r: int) -> np.ndarray:
    """Media en un cuadrado de lado 2r+1 (con sumas acumuladas: tarda igual con cualquier r)."""
    for eje in (0, 1):
        a = np.moveaxis(a, eje, 0)
        p = np.pad(a, ((r + 1, r), (0, 0)), "edge").cumsum(0, dtype="f8")
        a = np.moveaxis((p[2 * r + 1:] - p[:-2 * r - 1]) / (2 * r + 1), 0, eje)
    return a


def refine(mask: np.ndarray, gray: np.ndarray, r: int = 6, eps: float = 4e-4) -> np.ndarray:
    """Pega el borde de la máscara al borde real de la imagen (filtro guiado)."""
    mg, mm = _box(gray, r), _box(mask, r)
    a = (_box(gray * mask, r) - mg * mm) / (_box(gray * gray, r) - mg * mg + eps)
    b = mm - a * mg
    return np.clip(_box(a, r) * gray + _box(b, r), 0, 1).astype("f4")


class Matte:
    """Modelo cargado: `Matte(ruta, clave)(imagen RGB uint8) -> máscara 0-1`."""

    def __init__(self, folder, key: str):
        self.key = key
        self.s = power.session(folder / "model.onnx")
        self.inp = self.s.get_inputs()[0].name
        self.prev = None

    def _size(self, w: int, h: int) -> tuple[int, int]:
        if self.key == "selfie":
            return 256, 256
        if self.key == "birefnet":
            return 1024, 1024
        k = 512 / min(w, h)
        return tuple(max(32, round(v * k / 32) * 32) for v in (w, h))

    def __call__(self, rgb: np.ndarray, moving: bool = False) -> np.ndarray:
        from PIL import Image
        h, w = rgb.shape[:2]
        im = Image.fromarray(rgb)
        x = np.asarray(im.resize(self._size(w, h), Image.Resampling.BILINEAR), "f4") / 255
        if self.key == "modnet":
            x = (x - .5) / .5
        elif self.key == "birefnet":
            x = (x - np.array([.485, .456, .406], "f4")) / np.array([.229, .224, .225], "f4")
        y = self.s.run(None, {self.inp: x.transpose(2, 0, 1)[None].astype("f4")})[-1].astype("f4")
        y = np.squeeze(y)
        if self.key == "birefnet":
            y = 1 / (1 + np.exp(-np.clip(y, -30, 30)))
        y = np.clip(y, 0, 1)
        if moving:          # sin parpadeo donde nada se mueve; sin estela donde sí
            if self.prev is not None and self.prev.shape == y.shape:
                a = np.clip(np.abs(y - self.prev) * 4, .35, 1)
                y = self.prev + (y - self.prev) * a
            self.prev = y
        m = np.asarray(Image.fromarray(y).resize((w, h), Image.Resampling.BILINEAR))
        if self.key != "birefnet":
            m = refine(m, np.asarray(im.convert("L"), "f4") / 255, max(3, round(max(w, h) / 160)))
            m = np.clip((m - .08) / .84, 0, 1)      # fuera el velo gris del fondo
        return m


def _photo(m: Matte, src: str, out: str) -> str:
    from PIL import Image, ImageChops, ImageOps
    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im).convert("RGBA")
    k = min(1, 2048 / max(im.size))
    ch = im.convert("RGB").resize([max(2, round(v * k)) for v in im.size], Image.Resampling.LANCZOS)
    a = Image.fromarray((m(np.asarray(ch)) * 255).astype("u1")).resize(im.size, Image.Resampling.BICUBIC)
    im.putalpha(ImageChops.multiply(a, im.getchannel("A")))
    im.save(out, "PNG", compress_level=4)
    return out


def mask_file(path: str, out: str, quality: str = "rapida", start: float = 0, end: float = 0,
              progress=None, photo: bool = False) -> str:
    """Escribe en `out` la máscara de `path` entre `start` y `end` segundos (0 = hasta el final)."""
    import av
    carpeta, progress = power.ensure("fondo", quality, progress)
    progress("Quitando el fondo...", 0)
    m = Matte(carpeta, power.QUALITY["fondo"][quality][1])
    if photo:
        return _photo(m, path, out)
    tmp = out + ".parte.mkv"
    try:
        with av.open(path) as c, av.open(tmp, "w", format="matroska") as o:
            s = next(x for x in c.streams.video if not x.disposition & av.stream.Disposition.attached_pic)
            s.codec_context.thread_type = "AUTO"
            tb, fps = float(s.time_base), s.average_rate or 30
            t0 = (s.start_time or 0) * tb
            fin = end or (float(c.duration or 0) / 1e6) or 1e9
            c.seek(max(0, int((start + t0) / tb)), stream=s)
            v, ult = None, -1
            for f in c.decode(s):
                t = f.pts * tb - t0 if f.pts is not None else (ult + 1) / 1000 + 1 / float(fps)
                if t < start - 1.5 / float(fps):
                    continue
                if t > fin + 1 / float(fps):
                    break
                giro = (f.rotation or 0) % 360 // 90
                k = min(1, MAX / max(f.width, f.height))
                rgb = f.reformat(round(f.width * k / 2) * 2, round(f.height * k / 2) * 2, "rgb24").to_ndarray()
                g = (m(np.ascontiguousarray(np.rot90(rgb, giro)), True) * 255).astype("u1")
                if v is None:
                    v = o.add_stream("libx264", rate=fps, options={"crf": "15", "preset": "veryfast"})
                    v.height, v.width, v.pix_fmt = *g.shape, "gray"
                    v.codec_context.time_base = Fraction(1, 1000)
                    if t > .002:        # así los tiempos de la máscara son los del original
                        n = av.VideoFrame.from_ndarray(np.zeros_like(g), format="gray")
                        n.pts, n.time_base = 0, Fraction(1, 1000)
                        o.mux(v.encode(n))
                        ult = 0
                pts = max(ult + 1, round(t * 1000))
                n = av.VideoFrame.from_ndarray(g, format="gray")
                n.pts, n.time_base, ult = pts, Fraction(1, 1000), pts
                o.mux(v.encode(n))
                progress("Quitando el fondo...", min(.99, (t - start) / max(.1, fin - start)))
            if v is None:
                raise RuntimeError("Ese trozo del video no tiene imagen.")
            o.mux(v.encode(None))
        os.replace(tmp, out)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return out
