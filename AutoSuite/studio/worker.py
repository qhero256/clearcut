"""
Lo que tarda, en un proceso aparte: `main.py --trabajo encargo.json`.

Así la ventana nunca se frena, cancelar es cerrar el proceso (con sus ffmpeg) y
la memoria de la IA se libera al acabar. Habla por la salida estándar, una línea
JSON por aviso: {"m": mensaje, "p": 0-1}, y al final {"done": …} o {"error": …}.
Quien lo lanza y recoge el resultado es `studio/jobs.py`.
"""

import json
import os
import shutil
import sys
import time
import traceback


def _cfg(cls, d: dict):
    """Un objeto de ajustes a partir de lo que llega; ignora lo que no conozca."""
    from dataclasses import fields
    return cls(**{f.name: d[f.name] for f in fields(cls) if f.name in d})


def _early(path: str) -> float:
    """
    Segundos que el archivo empieza antes que su primera imagen. Los motores cuentan desde
    el inicio del archivo y el editor desde la imagen (`audio.origin`): esto pasa de uno a otro.
    """
    import av

    from studio.audio import origin
    with av.open(path) as c:
        if not c.streams.audio or c.start_time is None:
            return 0.0
        return max(0.0, origin(c, c.streams.audio[0]) - c.start_time / av.time_base)


def _skip(path: str, seconds: float) -> str:
    """Quita el principio de un WAV (lo que sonaba antes de la primera imagen)."""
    if seconds >= .001:
        import soundfile as sf
        with sf.SoundFile(path) as a:
            a.seek(min(a.frames, round(seconds * a.samplerate)))
            with sf.SoundFile(path + ".tmp", "w", a.samplerate, a.channels, a.subtype, format=a.format) as b:
                while len(x := a.read(1 << 18)):
                    b.write(x)
        os.replace(path + ".tmp", path)
    return path


def exportar(a, p):
    from PySide6.QtGui import QGuiApplication

    from studio.fonts import load_fonts
    from studio.model import Project
    from studio.render import Export, export
    app = QGuiApplication([])       # noqa: F841 — Qt lo exige para dibujar letras
    load_fonts()
    o = _cfg(Export, a["export"])
    o.path = a["out"]
    return export(Project.from_dict(a["project"]), o, p)


def sonido(a, p):
    """La cadena completa de ClearCut: sonido × salida × audio externo."""
    from modules import pipeline
    from modules.clearcut.config import ClearCutConfig
    from modules.mixcut.config import MixCutConfig
    cc, mx = _cfg(ClearCutConfig, a.get("cc", {})), _cfg(MixCutConfig, a.get("mx", {}))
    cc.input_file, cc.output_file = a["path"], a["out"]
    r = pipeline.process(cc, mx, a["sound"], a["output"], bool(a.get("external")), p)
    return [_skip(f, _early(a["path"])) for f in r] if a.get("align") else r


def sonido_prueba(a, p):
    from modules.clearcut import engine
    from modules.clearcut.config import ClearCutConfig
    cc = _cfg(ClearCutConfig, a.get("cc", {}))
    cc.input_file, cc.mode = a["path"], a.get("sound", "full")
    return shutil.move(engine.preview(cc, p), a["out"])


def voz(a, p):
    """Dónde se habla en cada archivo: [[inicio, fin], …] por ruta, en los segundos del editor."""
    from modules.clearcut import cutter
    todo, n = {}, len(a["paths"])
    for i, f in enumerate(a["paths"]):
        try:
            segs, info = cutter.find_segments(f, float(a.get("pct", 4)), float(a.get("margin", .4)),
                                              float(a.get("silence", .35)))
        except RuntimeError as e:
            if n == 1:
                raise
            segs, info = [], {"error": str(e)}
        d = _early(f) if segs else 0
        todo[f] = {"segs": [(max(0.0, x - d), y - d) for x, y in segs if y > d], "info": {k: float(v) if not isinstance(v, str) else v for k, v in info.items()}}
        p("Buscando dónde hablas...", (i + 1) / n)
    return todo


def musica(a, p):
    from modules.pythocut import engine
    from modules.pythocut.config import PythoCutConfig
    c = _cfg(PythoCutConfig, a.get("cfg", {}))
    c.input_file, c.output_file = a["path"], a["out"]
    return engine.process(c, p)


def musica_prueba(a, p):
    from modules.pythocut import engine
    from modules.pythocut.config import PythoCutConfig
    c = _cfg(PythoCutConfig, a.get("cfg", {}))
    c.input_file = a["path"]
    return shutil.move(engine.preview(c, p), a["out"])


def bucle(a, p):
    from modules.loopy.engine import LoopConfig, process
    c = _cfg(LoopConfig, a.get("cfg", {}))
    c.input_file, c.output_file = a["path"], a["out"]
    return process(c, p)


def imagenes(a, p):
    from modules.piccut import engine
    from modules.piccut.config import PicCutConfig
    return engine.process(_cfg(PicCutConfig, a["cfg"]), p)


def imagenes_prueba(a, p):
    from modules.piccut import engine
    from modules.piccut.config import PicCutConfig
    return shutil.move(engine.preview(_cfg(PicCutConfig, a["cfg"]), p), a["out"])


def instalar(a, p):
    from modules import power
    power.install_pack(a["pack"], p)
    return a["pack"]


def subtitulos(a, p):
    """Mezcla solo los clips con voz elegidos: así los tiempos ya son los del proyecto."""
    import av
    import numpy as np

    from modules.power import subs
    from studio.audio import SR, Mixer
    from studio.model import Project
    pr, ids = Project.from_dict(a["project"], keep_ids=True), set(a["ids"])
    for tr in pr.tracks:
        tr.clips = [c for c in tr.clips if c.id in ids]
        tr.muted, tr.volume = False, 1.0
        for c in tr.clips:
            c.muted, c.volume, c.voice, c.fade_in, c.fade_out = False, 1.0, False, 0, 0
            c.keys.pop("volume", None)
    p("Preparando el sonido...", 0)
    mx, rs, trozos = Mixer(4), av.AudioResampler("flt", "mono", subs.SR), []
    for i in range(0, int(pr.duration * SR), SR):
        f = av.AudioFrame.from_ndarray(np.ascontiguousarray(mx.mix(pr, i, SR).reshape(1, -1)), "flt", "stereo")
        f.sample_rate = SR
        trozos += [x.to_ndarray()[0] for x in rs.resample(f)]
    mx.close()
    trozos += [x.to_ndarray()[0] for x in rs.resample(None)]
    return subs.transcribe(np.concatenate(trozos or [np.zeros(1, "f4")]), a["quality"], a.get("lang"), p,
                           a.get("max_chars", 32))


def fondo(a, p):
    from modules.power import matte
    return matte.mask_file(a["path"], a["out"], a["quality"], a.get("start", 0), a.get("end", 0), p, a.get("photo", False))


def pistas(a, p):
    from modules.power import stems
    r = stems.separate(a["path"], a["out"], p)
    return [_skip(f, _early(a["path"])) for f in r] if a.get("align") else r


def ampliar(a, p):
    from modules.power import upscale
    return upscale.enlarge(a["path"], a["out"], a.get("height", 1080), p, a.get("photo", False))


TASKS = {f.__name__: f for f in (
    exportar, sonido, sonido_prueba, voz, musica, musica_prueba, bucle, imagenes, imagenes_prueba,
    instalar, subtitulos, fondo, pistas, ampliar)}


def main(job: str) -> int:
    if sys.platform != "win32":     # en Windows «offscreen» no ve las letras del sistema ni los emojis: se exportaban cuadrados
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    os.environ.setdefault("SVT_LOG", "1")           # AV1 escribe mucho por la consola
    canal = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)       # lo que escriban las bibliotecas no se mezcla con los avisos
    ult = [0.0]

    def di(**k):
        canal.write(json.dumps(k, ensure_ascii=True, default=float) + "\n")
        canal.flush()

    def avisa(m, v):
        if time.monotonic() - ult[0] > .1 or v >= 1:
            ult[0] = time.monotonic()
            di(m=str(m), p=round(float(v), 4))

    try:
        with open(job, encoding="utf-8") as f:
            d = json.load(f)
        from core import paths
        paths.setup_path()
        di(done=TASKS[d["task"]](d["args"], avisa))
        return 0
    except MemoryError:
        di(error="No hay memoria suficiente. Cierra otros programas o baja el nivel de potencia.")
    except Exception as e:
        traceback.print_exc()
        di(error=str(e) or type(e).__name__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
