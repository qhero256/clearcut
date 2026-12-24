"""
Separar la voz de la música con HT-Demucs (sin torch).

Va por trozos de 7,8 s que se cruzan un cuarto: la memoria no crece con la
duración. La «música» es la mezcla menos la voz, así que las dos sumadas dan
exactamente el original.
"""

import os
import subprocess
import tempfile

import numpy as np

from core.paths import NO_WINDOW
from modules import power

SR, N = 44100, int(7.8 * 44100)
PASO = N - N // 4
VOZ = 3             # orden del modelo: batería, bajo, resto, voz


def _trozos(pipe):
    """(bloque de N muestras, cuántas son de verdad, ¿es el último?)"""
    def lee(n):
        b = pipe.read(n * 8)
        return np.frombuffer(b[:len(b) // 8 * 8], "f4").reshape(-1, 2)
    buf, sig = lee(N), None
    while len(buf):
        sig = lee(PASO) if len(buf) == N else buf[:0]
        yield (buf if len(buf) == N else np.vstack([buf, np.zeros((N - len(buf), 2), "f4")])), len(buf), not len(sig)
        if not len(sig):
            return
        buf = np.vstack([buf[PASO:], sig])


def separate(path: str, out: str, progress=None) -> list[str]:
    """`out` termina en .wav: escribe «… voz.wav» y «… música.wav» y devuelve las dos rutas."""
    import soundfile as sf

    from core.utils import get_metadata
    carpeta, progress = power.ensure("pistas", "maxima", progress)
    progress("Separando la voz de la música...", 0)
    # DirectML da un resultado incorrecto con este modelo: ahí se usa el procesador.
    s = power.session(carpeta / "htdemucs_ft_vocals_fp16weights.onnx", dml=False)
    e, y = s.get_inputs()[0].name, s.get_outputs()[0].name
    dur = max(.1, get_metadata(path)[0])
    raiz = os.path.splitext(out)[0]
    rutas = [f"{raiz} voz.wav", f"{raiz} música.wav"]
    partes = [r + ".parte" for r in rutas]
    sube = np.linspace(0, 1, N // 4, dtype="f4")[:, None]
    with tempfile.TemporaryFile() as err:
        p = subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-i", path, "-vn", "-af",
                              "aresample=async=1:first_pts=0", "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"],
                             stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=err, creationflags=NO_WINDOW)
        try:
            with sf.SoundFile(partes[0], "w", SR, 2, "PCM_24", format="WAV") as fv, \
                    sf.SoundFile(partes[1], "w", SR, 2, "PCM_24", format="WAV") as fm:
                cola, hecho = None, 0
                for mezcla, n, ultimo in _trozos(p.stdout):
                    v = s.run([y], {e: mezcla.T[None].copy()})[0][0][VOZ].T.astype("f4").copy()
                    if cola is not None:
                        v[:N // 4] = v[:N // 4] * sube + cola * (1 - sube)
                    m = min(n, N if ultimo else PASO)
                    fv.write(np.clip(v[:m], -1, 1))
                    fm.write(np.clip(mezcla[:m] - v[:m], -1, 1))
                    cola = v[PASO:].copy()
                    hecho += m
                    progress("Separando la voz de la música...", min(.99, hecho / SR / dur))
                if not hecho:
                    err.seek(0)
                    raise RuntimeError(err.read().decode(errors="replace").strip()[-300:] or
                                       "Ese archivo no tiene sonido.")
            for a, b in zip(partes, rutas):
                os.replace(a, b)
        finally:
            p.kill()
            p.wait()
            for a in partes:
                if os.path.exists(a):
                    os.remove(a)
    return rutas
