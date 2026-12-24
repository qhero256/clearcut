"""
Loop de video: repite un clip corto hasta la duración pedida, sin saltos.

`vaiven`: el clip va y vuelve (original + al revés). El tramo se codifica UNA
vez y después se repite copiando, así que media hora de loop tarda lo mismo que
medio minuto. La vuelta se decodifica por trozos: `reverse` de ffmpeg guarda
todos los fotogramas en memoria (un minuto en Full HD son 5 GB).
"""

import os
import subprocess
import tempfile
from dataclasses import dataclass

from core.paths import NO_WINDOW
from core.utils import probe, quality_height

MEMORIA = 300_000_000


@dataclass
class LoopConfig:
    input_file: str = ""
    output_file: str = ""
    minutes: float = 30.0
    pingpong: bool = True
    audio: str = "none"          # none | original | music
    music_file: str = ""
    quality: str = "original"
    crf: str = "18"


def _shape(f, sar: float, limit: int | None):
    """Tamaño y filtros para dejar la imagen derecha (los móviles la guardan girada) y con el píxel cuadrado."""
    giro = {90: [("transpose", "cclock")], 180: [("hflip", None), ("vflip", None)],
            270: [("transpose", "clock")]}.get((f.rotation or 0) % 360, [])
    w, h = f.width * (sar if .1 < sar < 10 else 1), f.height
    if len(giro) == 1:
        w, h = h, w
    k = min(1, (limit or h) / h)
    w, h = max(2, round(w * k / 2) * 2), max(2, round(h * k / 2) * 2)
    return w, h, [*giro, ("scale", f"{w}:{h}"), ("setsar", "1"), ("format", "yuv420p")]


def process(cfg: LoopConfig, progress) -> str:
    import av

    if not cfg.input_file or not os.path.exists(cfg.input_file):
        raise RuntimeError("Archivo de entrada no encontrado.")
    d = probe(cfg.input_file)
    if not d["video"]:
        raise RuntimeError("Elige un archivo de video.")
    if cfg.audio == "music" and not os.path.exists(cfg.music_file):
        raise RuntimeError("Elige el archivo de música.")
    if not cfg.output_file or os.path.abspath(cfg.output_file) in (
            os.path.abspath(cfg.input_file), os.path.abspath(cfg.music_file or "-")):
        raise RuntimeError("Elige otro nombre: no se puede escribir encima del original.")
    total = max(1.0, float(cfg.minutes) * 60)

    with tempfile.TemporaryDirectory(prefix="clearcut_loop_", dir=os.path.dirname(
            os.path.abspath(cfg.output_file))) as tmp:
        tramo = os.path.join(tmp, "tramo.mp4")
        with av.open(cfg.input_file) as src, av.open(tramo, "w") as out:
            v = next(s for s in src.streams.video if not s.disposition & 0x400)
            v.codec_context.thread_type = "AUTO"
            rate = v.average_rate or 30
            primero = next(src.decode(v), None)
            if primero is None:
                raise RuntimeError("El video es demasiado corto.")
            w, h, filtro = _shape(primero, float(v.codec_context.sample_aspect_ratio or 1), quality_height(cfg.quality))
            src.seek(0)
            g = av.filter.Graph()
            entra, sale = g.add_buffer(template=v), g.add("buffersink")
            fin_g = entra
            for nombre, args in filtro:
                f = g.add(nombre, args)
                fin_g.link_to(f)
                fin_g = f
            fin_g.link_to(sale)
            g.configure()
            o = out.add_stream("libx264", rate=rate)
            o.width, o.height, o.pix_fmt = w, h, "yuv420p"
            o.codec_context.options = {"crf": str(cfg.crf), "preset": "veryfast"}
            for k in ("color_range", "color_primaries", "color_trc", "colorspace"):
                val = getattr(v.codec_context, k)
                if val:
                    setattr(o.codec_context, k, val)
            n = 0

            def pasa(f):
                entra.push(f)
                return sale.pull()

            def mete(f):
                nonlocal n
                f.pts, f.time_base, f.pict_type = n, 1 / rate, 0
                n += 1
                out.mux(o.encode(f))

            tiempos = []
            for f in src.decode(v):
                tiempos.append(f.pts)
                mete(pasa(f))
                progress("Preparando el tramo…", min(0.4, 0.4 * (f.time or 0) / max(d["duration"], 0.1)))
            if len(tiempos) < 2:
                raise RuntimeError("El video es demasiado corto.")
            if cfg.pingpong:
                # Sin repetir el primer ni el último fotograma: serían dos iguales seguidos.
                vuelta = tiempos[1:-1]
                paso = max(8, MEMORIA // (w * h * 3 // 2))
                for fin in range(len(vuelta), 0, -paso):
                    quiero = set(vuelta[max(0, fin - paso):fin])
                    src.seek(min(quiero), stream=v)
                    guardados = []
                    for f in src.decode(v):
                        if f.pts in quiero:
                            guardados.append(pasa(f))
                        if f.pts is not None and f.pts >= max(quiero):
                            break
                    for f in reversed(guardados):
                        mete(f)
                    progress("Creando la vuelta…", 0.4 + 0.4 * (1 - max(0, fin - paso) / len(vuelta)))
            out.mux(o.encode(None))

        progress("Repitiendo hasta la duración elegida…", 0.85)
        cmd = ["ffmpeg", "-y", "-v", "error", "-stream_loop", "-1", "-i", tramo]
        fuente = {"original": cfg.input_file, "music": cfg.music_file}.get(cfg.audio)
        if fuente and (cfg.audio == "music" or d["audio"]):
            cmd += ["-stream_loop", "-1", "-i", fuente, "-map", "0:v:0", "-map", "1:a:0",
                    "-c:a", "aac", "-b:a", "192k", "-af", f"afade=t=out:st={max(0, total - 3):.2f}:d=3"]
        else:
            cmd += ["-map", "0:v:0"]
        cmd += ["-c:v", "copy", "-t", f"{total:.3f}", "-movflags", "+faststart", cfg.output_file]
        r = subprocess.run(cmd, capture_output=True, encoding="utf-8", errors="replace", creationflags=NO_WINDOW)
        if r.returncode:
            raise RuntimeError(f"ffmpeg no pudo crear el loop:\n{r.stderr[-800:]}")
    progress("Completado.", 1.0)
    return cfg.output_file
