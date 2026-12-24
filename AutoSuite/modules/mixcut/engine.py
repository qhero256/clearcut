"""
MixCut — separar y reemplazar pistas de video/audio.

Tres modos:
  split   → del video saca DOS archivos: el video sin audio y el audio aparte.
  mute    → devuelve el video sin pista de audio.
  replace → pone un audio nuevo (ya procesado) sobre el video, sincronizado.

Todo se hace con ffmpeg. Cuando la calidad de exportación es "original" el
video se copia sin recodificar (-c:v copy): es casi instantáneo y no pierde
nada de calidad. Solo se recodifica si se pide bajar la resolución.
"""

import os
import shutil
import subprocess
from typing import Callable

from core.utils import (detect_type, get_metadata, probe, video_encode_args,
                        CREATE_NO_WINDOW, FROM_ZERO)
from modules.mixcut.config import MixCutConfig

ProgressFn = Callable[[str, float], None]


# Formato del audio extraído → (args de códec, extensión)
_AUDIO_FORMATS = {
    "wav24": (["-acodec", "pcm_s24le"], ".wav"),
    "wav16": (["-acodec", "pcm_s16le"], ".wav"),
    "mp3":   (["-acodec", "libmp3lame", "-q:a", "0"], ".mp3"),
    "aac":   (["-acodec", "aac"], ".m4a"),
}


def _run(args: list):
    proc = subprocess.run(args, capture_output=True, encoding="utf-8", errors="replace",
                          creationflags=CREATE_NO_WINDOW)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg error:\n{proc.stderr}")
    return proc


def has_audio(path: str) -> bool:
    """True si el archivo trae al menos una pista de audio."""
    try:
        return probe(path)["audio"]
    except Exception:
        return False


def _num(value, default=0.0) -> float:
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return default


def audio_ext(fmt: str) -> str:
    return _AUDIO_FORMATS.get(fmt, _AUDIO_FORMATS["wav24"])[1]


def process(cfg: MixCutConfig, progress: ProgressFn) -> str:
    """
    Ejecuta el modo elegido. Devuelve la ruta del archivo principal de salida
    (en modo split, la del VIDEO sin audio; el audio va al lado con sufijo).
    """
    if not cfg.input_file or not os.path.exists(cfg.input_file):
        raise RuntimeError("Archivo de entrada no encontrado.")
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg no encontrado en el sistema.")
    if detect_type(cfg.input_file) != "VIDEO":
        raise RuntimeError("El archivo de entrada debe ser un video.")

    mode = (cfg.mode or "split").strip()
    name, _ = os.path.splitext(cfg.input_file)
    va = video_encode_args(cfg.video_codec, cfg.video_preset, cfg.video_crf, cfg.export_quality,
                           src=cfg.input_file, dst=cfg.output_file or ".mp4")

    # ── Modo SPLIT: video sin audio + audio aparte ───────────────────────
    if mode == "split":
        if not has_audio(cfg.input_file):
            raise RuntimeError(
                "Este video no tiene pista de audio, no hay nada que separar."
            )
        video_out = cfg.output_file or f"{name}_MixCut_video.mp4"
        acodec, aext = _AUDIO_FORMATS.get(cfg.split_audio_format,
                                          _AUDIO_FORMATS["wav24"])
        audio_out = os.path.splitext(video_out)[0] + "_audio" + aext

        progress("Extrayendo el audio...", 0.15)
        _run(["ffmpeg", "-y", "-v", "error", "-i", cfg.input_file,
              "-vn", "-af", FROM_ZERO, *acodec, "-ar", cfg.audio_sample_rate, audio_out])

        progress("Guardando el video sin audio...", 0.6)
        _run(["ffmpeg", "-y", "-v", "error", "-i", cfg.input_file,
              "-an", *va, "-movflags", "+faststart", video_out])

        progress(f"Listo: video + {os.path.basename(audio_out)}", 1.0)
        return video_out

    # ── Modo MUTE: video sin audio ───────────────────────────────────────
    if mode == "mute":
        video_out = cfg.output_file or f"{name}_MixCut_mudo.mp4"
        progress("Quitando el audio del video...", 0.3)
        _run(["ffmpeg", "-y", "-v", "error", "-i", cfg.input_file,
              "-an", *va, "-movflags", "+faststart", video_out])
        progress("Listo.", 1.0)
        return video_out

    # ── Modo REPLACE: audio nuevo sincronizado ───────────────────────────
    if mode == "replace":
        if not cfg.audio_file or not os.path.exists(cfg.audio_file):
            raise RuntimeError("Selecciona el archivo de audio nuevo.")
        video_out = cfg.output_file or f"{name}_MixCut_nuevoaudio.mp4"

        v_dur, _ = get_metadata(cfg.input_file)
        a_dur, _ = get_metadata(cfg.audio_file)
        offset = _num(cfg.audio_offset, 0.0)

        args = ["ffmpeg", "-y", "-v", "error", "-i", cfg.input_file]
        # El desfase se aplica al ABRIR el audio: -itsoffset reescribe sus
        # timestamps, que es la forma correcta de sincronizar sin recortar.
        if offset:
            args += ["-itsoffset", f"{offset:g}"]
        args += ["-i", cfg.audio_file]
        args += [
            *va,
            "-c:a", "aac", "-b:a", cfg.audio_bitrate, "-ar", cfg.audio_sample_rate,
            # El video SIEMPRE sale del primer archivo y el audio del segundo:
            # así el audio viejo (si lo había) se descarta por completo.
            "-map", "0:v:0", "-map", "1:a:0",
        ]
        if cfg.match_shortest:
            args += ["-shortest"]
        args += ["-movflags", "+faststart", video_out]

        diff = abs(v_dur - a_dur)
        if v_dur and a_dur and diff > 1.0:
            progress(
                f"Aviso: el video dura {v_dur:.0f}s y el audio {a_dur:.0f}s "
                f"({diff:.0f}s de diferencia).", 0.1
            )
        progress("Uniendo el audio nuevo con el video...", 0.3)
        _run(args)
        progress("Listo.", 1.0)
        return video_out

    raise RuntimeError(f"Modo no reconocido: {mode}")
