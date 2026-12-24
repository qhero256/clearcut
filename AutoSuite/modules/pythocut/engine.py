"""
PythoCut: alargar o acortar música hasta una duración exacta.

La parte musical (dónde saltar y cómo unir) está en `remix.py`. Aquí se lee, se
escribe por bloques (una hora de música no cabe en la memoria de un PC modesto)
y se convierte al formato pedido.
"""

import os
import shutil
import subprocess
import tempfile
from typing import Callable

from core.utils import CREATE_NO_WINDOW, session_tmp
from modules.pythocut.config import PythoCutConfig

ProgressFn = Callable[[str, float], None]


# ---------------------------------------------------------------------------
# I/O — any format in, any format out (via ffmpeg when soundfile can't)
# ---------------------------------------------------------------------------

def _load_audio(sf, path: str, progress: ProgressFn):
    """Returns (audio (n, ch) float32, sample_rate)."""
    try:
        y, sr = sf.read(path, dtype="float32", always_2d=True)
        return y, sr
    except Exception:
        pass

    # Formatos que libsndfile no lee (M4A, AAC, WMA...) → decodificar con ffmpeg
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError(
            "No se pudo leer este formato de audio."
        )
    progress("Convirtiendo formato con ffmpeg...", 0.03)
    tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
    tmp.close()
    try:
        proc = subprocess.run(
            [ffmpeg, "-y", "-v", "error", "-i", path, "-acodec", "pcm_f32le", tmp.name],
            capture_output=True, encoding="utf-8", errors="replace", creationflags=CREATE_NO_WINDOW,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"ffmpeg no pudo decodificar el archivo:\n{proc.stderr}")
        y, sr = sf.read(tmp.name, dtype="float32", always_2d=True)
        return y, sr
    finally:
        try:
            os.unlink(tmp.name)
        except OSError:
            pass


# Codec por extensión para la exportación final
_ENCODERS = {
    ".mp3":  ["-codec:a", "libmp3lame", "-q:a", "0"],
    ".flac": ["-codec:a", "flac"],
    ".ogg":  ["-codec:a", "libvorbis", "-q:a", "7"],
    ".m4a":  ["-codec:a", "aac", "-b:a", "320k"],
    ".aac":  ["-codec:a", "aac", "-b:a", "320k"],
    ".opus": ["-codec:a", "libopus", "-b:a", "192k"],
    ".aiff": ["-codec:a", "pcm_s16be"],
}


def _load(path: str, progress: ProgressFn):
    if not path or not os.path.exists(path):
        raise RuntimeError("Archivo de entrada no encontrado.")
    import soundfile as sf
    y, sr = _load_audio(sf, path, progress)
    if y.shape[1] > 2:
        y = y[:, :2]
    if not len(y):
        raise RuntimeError("El archivo no tiene sonido.")
    return y, sr


def preview(cfg: PythoCutConfig, progress: ProgressFn) -> str:
    """WAV temporal con la unión más delicada: 5 s antes y 5 s después del salto."""
    import numpy as np
    import soundfile as sf
    from modules.pythocut import remix

    progress("Vista previa: cargando audio...", 0.05)
    y, sr = _load(cfg.input_file, progress)
    tramos, vel = remix.plan(y.mean(axis=1), sr, cfg.target_duration,
                             lambda p: progress("Vista previa: buscando el mejor punto de unión...", 0.1 + 0.6 * p))
    (a, b), (c, d) = tramos[0], tramos[1]
    corto = [(max(a, b - 5 * sr), b), (c, min(d, c + 5 * sr))]
    clip = np.concatenate(list(remix.stretch(remix.render(y, corto, int(cfg.crossfade * sr)),
                                             sr, y.shape[1], vel)))
    fd, out = tempfile.mkstemp(suffix=".wav", prefix="musica_", dir=session_tmp())
    os.close(fd)
    sf.write(out, clip, sr, subtype="PCM_16")
    progress("Vista previa lista — abriendo reproductor...", 1.0)
    return out


def process(cfg: PythoCutConfig, progress: ProgressFn) -> str:
    """Devuelve la ruta del archivo de salida. Lanza RuntimeError si algo falla."""
    import numpy as np
    import soundfile as sf
    from modules.pythocut import remix

    progress("Cargando audio...", 0.03)
    y, sr = _load(cfg.input_file, progress)
    original = len(y) / sr
    if abs(cfg.target_duration - original) < 1.0:
        raise RuntimeError(
            f"La duración objetivo ({cfg.target_duration:.0f}s) es casi igual a la original "
            f"({original:.0f}s). No hay nada que hacer.")

    tramos, vel = remix.plan(y.mean(axis=1), sr, cfg.target_duration,
                             lambda p: progress("Buscando el ritmo y el mejor punto de unión...", 0.05 + 0.35 * p))
    accion = "extended" if cfg.target_duration > original else "shortened"
    salida = cfg.output_file or f"{os.path.splitext(cfg.input_file)[0]}_PythoCut_{accion}.wav"
    if os.path.exists(salida) and os.path.samefile(salida, cfg.input_file):
        raise RuntimeError("Elige otro nombre: no se puede escribir encima del original.")
    ext = os.path.splitext(salida)[1].lower()
    ffmpeg = shutil.which("ffmpeg")
    if ext not in ("", ".wav") and not ffmpeg:
        salida, ext = os.path.splitext(salida)[0] + ".wav", ".wav"
        progress(f"ffmpeg no disponible — guardando como WAV: {os.path.basename(salida)}", 0.42)

    n = int(cfg.target_duration * sr)
    fi, fo = int(max(0, cfg.fade_in) * sr), int(max(0, cfg.fade_out) * sr)
    # Si aun así sobra música (casos raros), se termina con un fundido y no de golpe.
    if sum(b - a for a, b in tramos) / vel > n + sr:
        fo = max(fo, 3 * sr)
    destino = salida
    if ext not in ("", ".wav"):
        fd, destino = tempfile.mkstemp(suffix=".wav", prefix="musica_", dir=session_tmp())
        os.close(fd)
    try:
        hecho = 0
        with sf.SoundFile(destino, "w", sr, y.shape[1], subtype="FLOAT",
                          format="RF64" if n * y.shape[1] * 4 > 4e9 else "WAV") as f:
            for x in remix.stretch(remix.render(y, tramos, int(cfg.crossfade * sr)), sr, y.shape[1], vel):
                x = x[:n - hecho]
                if not len(x):
                    break
                pos = np.arange(hecho, hecho + len(x), dtype="float32")[:, None]
                if hecho < fi:
                    x = x * np.minimum(1, pos / fi)
                if hecho + len(x) > n - fo:
                    x = x * np.clip((n - pos) / max(1, fo), 0, 1)
                f.write(x)
                hecho += len(x)
                progress("Construyendo la canción...", 0.42 + 0.5 * hecho / n)
            if hecho < n:
                f.write(np.zeros((n - hecho, y.shape[1]), "float32"))
        if destino != salida:
            progress(f"Codificando {ext}...", 0.95)
            r = subprocess.run([ffmpeg, "-y", "-v", "error", "-i", destino, *_ENCODERS.get(ext, []), salida],
                               capture_output=True, encoding="utf-8", errors="replace", creationflags=CREATE_NO_WINDOW)
            if r.returncode:
                raise RuntimeError(f"ffmpeg no pudo codificar a {ext}:\n{r.stderr[-800:]}")
    finally:
        if destino != salida and os.path.exists(destino):
            os.unlink(destino)
    progress("Completado.", 1.0)
    return salida
