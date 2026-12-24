"""
Mejorar la resolución de fotos y videos (Real-ESRGAN, modelo ligero).

El modelo siempre multiplica por 4; después se ajusta a la altura pedida. Va por
cuadros con margen, para que una imagen grande no llene la memoria.
"""

import os
from fractions import Fraction

import numpy as np

from modules import power

CUADRO, BORDE = 384, 12


def x4(s, rgb: np.ndarray) -> np.ndarray:
    """Imagen RGB uint8 cuatro veces más grande."""
    h, w = rgb.shape[:2]
    out = np.empty((h * 4, w * 4, 3), "u1")
    x = np.pad(rgb, ((BORDE, BORDE), (BORDE, BORDE), (0, 0)), "reflect" if min(h, w) > BORDE else "edge")
    e = s.get_inputs()[0].name
    for y0 in range(0, h, CUADRO):
        for x0 in range(0, w, CUADRO):
            y1, x1 = min(h, y0 + CUADRO), min(w, x0 + CUADRO)
            t = x[y0:y1 + 2 * BORDE, x0:x1 + 2 * BORDE].astype("f4").transpose(2, 0, 1)[None] / 255
            r = s.run(None, {e: t})[0][0].transpose(1, 2, 0)
            b = BORDE * 4
            out[y0 * 4:y1 * 4, x0 * 4:x1 * 4] = np.clip(r[b:-b, b:-b] * 255 + .5, 0, 255)
    return out


def _photo(s, src: str, out: str, height: int) -> str:
    from PIL import Image, ImageOps
    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im)
        im = im.convert("RGBA" if im.has_transparency_data else "RGB")
    if im.width * im.height > 12_000_000:
        raise RuntimeError("Esa foto ya es muy grande: no hace falta ampliarla.")
    r = Image.fromarray(x4(s, np.asarray(im.convert("RGB"))))
    if height and height < r.height:
        r = r.resize((round(r.width * height / r.height), height), Image.Resampling.LANCZOS)
    if im.mode == "RGBA":
        r.putalpha(im.getchannel("A").resize(r.size, Image.Resampling.LANCZOS))
    r.save(out, quality=95)
    return out


def enlarge(path: str, out: str, height: int = 1080, progress=None, photo: bool = False) -> str:
    """`height`: altura final (en videos de pie, el ancho). 0 en fotos = 4 veces más."""
    import av

    from core.utils import run_cmd
    carpeta, progress = power.ensure("ampliar", "maxima", progress)
    progress("Mejorando la resolución...", 0)
    s = power.session(carpeta / "realesr-general-x4v3.onnx")
    if photo:
        return _photo(s, path, out, height)
    tmp = out + ".parte.mkv"
    try:
        with av.open(path) as c, av.open(tmp, "w", format="matroska") as o:
            e = next(x for x in c.streams.video if not x.disposition & av.stream.Disposition.attached_pic)
            e.codec_context.thread_type = "AUTO"
            tb, fps = float(e.time_base), e.average_rate or 30
            total = max(.1, float(c.duration or 0) / 1e6)
            v, t0, ult = None, 0.0, -1
            for f in c.decode(e):
                # Un video HD sin etiqueta de color es bt709: por defecto se leería como bt601 (rojos cambiados).
                hd = {"src_colorspace": "ITU709"} if f.colorspace == 2 and min(f.width, f.height) >= 720 else {}
                vueltas = (f.rotation or 0) % 360 // 90
                rgb = np.ascontiguousarray(np.rot90(f.to_ndarray(format="rgb24", **hd), vueltas))
                h, w = rgb.shape[:2]
                k = height / min(h, w)
                sar = float(e.codec_context.sample_aspect_ratio or 1) or 1        # píxel no cuadrado (cámaras viejas, DVD)
                ancho, alto = (w, h * sar) if vueltas % 2 else (w * sar, h)
                if v is None:
                    if k <= 1:
                        raise RuntimeError("El video ya tiene esa resolución o más.")
                    v = o.add_stream("libx264", rate=fps, options={"crf": "17", "preset": "fast"})
                    v.width, v.height, v.pix_fmt = round(ancho * k / 2) * 2, round(alto * k / 2) * 2, "yuv420p"
                    x = v.codec_context
                    x.time_base = Fraction(1, 90000)
                    x.colorspace = x.color_primaries = x.color_trc = 1      # bt709
                    x.color_range = 1
                    # Lo que el video tarde en empezar respecto al sonido se conserva.
                    t0 = float(c.start_time or 0) / 1e6
                n = av.VideoFrame.from_ndarray(x4(s, rgb), format="rgb24").reformat(
                    v.width, v.height, "yuv420p", dst_colorspace="ITU709", interpolation="LANCZOS")
                t = max(0, f.pts * tb - t0) if f.pts is not None else (ult + 1) / 90000 + 1 / float(fps)
                ult = n.pts = max(ult + 1, round(t * 90000))
                n.time_base = Fraction(1, 90000)
                o.mux(v.encode(n))
                progress("Mejorando la resolución...", min(.97, t / total))
            if v is None:
                raise RuntimeError("Ese archivo no tiene imagen.")
            o.mux(v.encode(None))
            audio = c.streams.audio[0].codec_context.name if c.streams.audio else ""
        progress("Juntando con el sonido...", .98)
        run_cmd(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", tmp, "-i", path, "-map", "0:v:0", "-map", "1:a:0?",
                 "-c:v", "copy", *(["-c:a", "copy"] if audio in ("aac", "mp3", "ac3") else ["-c:a", "aac", "-b:a", "256k"]),
                 "-movflags", "+faststart", "-f", "mp4", out + ".parte"])
        os.replace(out + ".parte", out)
    finally:
        for x in (tmp, out + ".parte"):
            if os.path.exists(x):
                os.remove(x)
    return out
