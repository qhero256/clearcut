"""
Pipeline — combina el motor de ClearCut (sonido) con el de MixCut (pistas).

La pestaña «Video y Audio» ya no elige UN modo: elige DOS cosas que se combinan.

    sonido  = qué hacer con el audio   → full | audio_only | cuts_only | none
    salida  = qué archivos quieres     → video | video_wav | split | video_only | audio
    externo = usar un audio ya procesado en vez del audio del video (sí/no)

Así se pueden pedir cosas que antes exigían dos pasadas en dos pestañas:
«limpia el audio Y entrégame las pistas separadas», «mete este audio masterizado
y LUEGO corta los silencios», «solo separa las pistas sin tocar nada»...

Este módulo es una capa FINA: no reimplementa nada, solo llama en el orden
correcto a `modules.clearcut.engine` y `modules.mixcut.engine`, que están
verificados y no deben tocarse. Lo único propio son los remates con ffmpeg
(extraer el audio, quitar la pista de audio), que son copias de stream y por
tanto instantáneos y sin pérdida.
"""

import os
import shutil
import subprocess
from dataclasses import replace as _dc_replace
from datetime import datetime
from typing import Callable

from core.utils import (detect_type, scale_filter, video_encode_args,
                        CREATE_NO_WINDOW, FROM_ZERO)
from modules.clearcut import splitter
from modules.clearcut.config import ClearCutConfig
from modules.mixcut.config import MixCutConfig
from modules.mixcut.engine import _AUDIO_FORMATS, has_audio

ProgressFn = Callable[[str, float], None]


# Qué hacer con el sonido
SOUND_MODES = ("full", "audio_only", "cuts_only", "none")
# Qué archivos quieres al final
OUTPUTS = ("video", "video_wav", "split", "video_only", "audio")

# Salidas que además generan un archivo de audio suelto
OUTPUTS_WITH_AUDIO = ("video_wav", "split", "audio")
# Salidas que exigen que la entrada sea un video
OUTPUTS_NEED_VIDEO = ("video", "video_wav", "split", "video_only")


# ---------------------------------------------------------------------------
# Utilidades internas
# ---------------------------------------------------------------------------

def _run(args: list):
    proc = subprocess.run(args, capture_output=True, encoding="utf-8", errors="replace",
                          creationflags=CREATE_NO_WINDOW)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg error:\n{proc.stderr}")
    return proc


def _win(progress: ProgressFn, start: float, end: float) -> ProgressFn:
    """
    Envuelve una función de progreso para que el 0–100 % que reporta un motor
    caiga dentro de la ventana [start, end] del proceso completo.
    """
    span = end - start

    def inner(msg: str, pct: float):
        try:
            p = max(0.0, min(1.0, float(pct)))
        except (TypeError, ValueError):
            p = 0.0
        progress(msg, start + span * p)

    return inner


def audio_ext(fmt: str) -> str:
    """Extensión del archivo de audio suelto según el formato elegido."""
    return _AUDIO_FORMATS.get(fmt, _AUDIO_FORMATS["wav24"])[1]


def is_noop(sound: str, output: str, use_external: bool) -> bool:
    """
    True si la combinación elegida no haría absolutamente nada: no se toca el
    sonido, no se cambian las pistas y no hay audio externo que meter.
    La UI usa esto para desactivar «Procesar» en vez de dejar correr un proceso
    que solo copiaría el archivo.
    """
    return sound == "none" and output == "video" and not use_external


def _extract_audio(src: str, dst: str, fmt: str, sample_rate: str):
    """Saca la pista de audio de `src` al formato pedido."""
    acodec, _ext = _AUDIO_FORMATS.get(fmt, _AUDIO_FORMATS["wav24"])
    _run(["ffmpeg", "-y", "-v", "error", "-i", src,
          "-vn", "-af", FROM_ZERO, *acodec, "-ar", sample_rate, dst])


def _strip_audio(src: str, dst: str, cfg: ClearCutConfig, recode: bool):
    """
    Escribe `src` sin pista de audio. Si no hay que cambiar la resolución se
    copia el video tal cual (-c:v copy): instantáneo y sin pérdida.
    """
    va = (video_encode_args(cfg.video_codec, cfg.video_preset, cfg.video_crf,
                            cfg.export_quality, src=src, dst=dst)
          if recode else ["-c:v", "copy"])
    _run(["ffmpeg", "-y", "-v", "error", "-i", src, "-an", *va,
          "-movflags", "+faststart", dst])


def _deliver(src: str, dst: str, movable: bool):
    """Deja `src` en `dst`. Los temporales se mueven; los originales se copian."""
    if os.path.abspath(src) == os.path.abspath(dst):
        return
    if movable:
        os.replace(src, dst)
    else:
        shutil.copy(src, dst)


def _copy_video(src: str, dst: str, cfg: ClearCutConfig, recode: bool,
                movable: bool):
    """
    Entrega el video (con su audio) en `dst`, aplicando la calidad de
    exportación solo si aún está pendiente y realmente cambia la resolución.
    """
    sf = scale_filter(cfg.export_quality) if recode else None
    if sf is None:
        _deliver(src, dst, movable)
        return
    _run(["ffmpeg", "-y", "-v", "error", "-i", src,
          *video_encode_args(cfg.video_codec, cfg.video_preset, cfg.video_crf,
                             cfg.export_quality),
          "-c:a", "aac", "-b:a", cfg.audio_bitrate,
          "-ar", cfg.audio_sample_rate,
          "-movflags", "+faststart", dst])


def _stage_cfg(cfg: ClearCutConfig, sound: str, input_file: str,
               output_file: str) -> ClearCutConfig:
    """
    Copia de la config para la etapa de sonido: rutas internas y el modo que
    manda el pipeline.

    `sound` es la ÚNICA fuente de verdad del modo. Antes se daba por hecho que
    el llamante ya había puesto `cfg.mode`, y bastaba con que se olvidara para
    que «Solo audio» acabara cortando silencios sin que nadie lo pidiera.
    """
    return _dc_replace(
        cfg, mode=sound, input_file=input_file, output_file=output_file,
        # El pipeline se encarga de la copia en WAV para los 4 modos de sonido;
        # el motor solo sabía hacerlo en «full» y «solo audio».
        save_audio_copy=False,
        # El partido lo hace el pipeline al final, sobre TODOS los archivos
        # producidos; el motor no debe partir su resultado intermedio.
        split_minutes="0",
    )


# ---------------------------------------------------------------------------
# Proceso principal
# ---------------------------------------------------------------------------

def process(cc_cfg: ClearCutConfig, mx_cfg: MixCutConfig,
            sound: str, output: str, use_external: bool,
            progress: ProgressFn) -> list[str]:
    """
    Ejecuta la combinación elegida y devuelve la LISTA de archivos creados
    (uno normalmente, dos cuando la salida separa el video y el audio).

    `cc_cfg.input_file`  = archivo de entrada (video o audio)
    `cc_cfg.output_file` = ruta final elegida por el usuario
    `mx_cfg.audio_file`  = audio externo (solo si use_external)
    """
    sound = (sound or "full").strip()
    output = (output or "video").strip()

    # ── Validación ───────────────────────────────────────────────────────
    if sound not in SOUND_MODES:
        raise RuntimeError(f"Modo de sonido no reconocido: {sound}")
    if output not in OUTPUTS:
        raise RuntimeError(f"Salida no reconocida: {output}")
    if not cc_cfg.input_file or not os.path.exists(cc_cfg.input_file):
        raise RuntimeError("Archivo de entrada no encontrado.")
    if not cc_cfg.output_file:
        raise RuntimeError("Falta la ruta de salida.")
    # Escribir encima de la entrada la destruiría a medio proceso: ffmpeg lee y
    # escribe el mismo archivo a la vez y el resultado queda corrupto.
    if os.path.abspath(cc_cfg.output_file) == os.path.abspath(cc_cfg.input_file):
        raise RuntimeError(
            "La salida no puede ser el mismo archivo de entrada: elige otro nombre."
        )
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg no encontrado en el sistema.")

    file_type = detect_type(cc_cfg.input_file)
    if file_type == "UNKNOWN":
        raise RuntimeError("Formato de archivo no soportado.")
    if file_type != "VIDEO" and output in OUTPUTS_NEED_VIDEO:
        raise RuntimeError(
            "La entrada es un archivo de audio: la única salida posible "
            "es «Solo el sonido»."
        )
    if is_noop(sound, output, use_external):
        raise RuntimeError(
            "Con estas opciones no habría nada que hacer: cambia el sonido, "
            "la salida, o enciende «Usar otro sonido»."
        )
    if use_external and not (mx_cfg.audio_file and os.path.exists(mx_cfg.audio_file)):
        raise RuntimeError("Elige el archivo con el otro sonido.")
    if (file_type == "VIDEO" and not use_external
            and (sound != "none" or output in OUTPUTS_WITH_AUDIO)
            and not has_audio(cc_cfg.input_file)):
        raise RuntimeError(
            "Este video no tiene pista de audio. Enciende «Usar otro sonido» "
            "o elige «Solo el video, mudo»."
        )

    final_out = cc_cfg.output_file
    base, _ = os.path.splitext(final_out)
    fmt = (mx_cfg.split_audio_format or "wav24") if mx_cfg else "wav24"
    ts = datetime.now().strftime("%H%M%S")
    tmp_stem = os.path.join(os.path.dirname(final_out) or ".",
                            f".clearcut_tmp_{ts}")

    temp_files: list[str] = []
    produced: list[str] = []

    def tmp(suffix: str) -> str:
        path = f"{tmp_stem}{suffix}"
        temp_files.append(path)
        return path

    try:
        work = cc_cfg.input_file

        # ── Etapa 1: meter el audio externo ──────────────────────────────
        # Se hace ANTES de tratar el sonido para que todo lo que venga después
        # (limpieza, cortes) trabaje ya sobre el audio definitivo. Si cortáramos
        # primero y pegáramos el audio al final, los cortes del video no
        # coincidirían con el audio nuevo y todo quedaría desincronizado.
        if use_external:
            from modules.mixcut import engine as mx_engine
            progress("Metiendo el otro sonido en el video...", 0.02)
            ext_cfg = MixCutConfig(
                input_file=cc_cfg.input_file,
                audio_file=mx_cfg.audio_file,
                # MKV admite cualquier video sin recodificarlo; si ya no se va a tocar más, MP4.
                output_file=tmp("_ext.mp4" if sound == "none" else "_ext.mkv"),
                mode="replace",
                audio_offset=mx_cfg.audio_offset,
                match_shortest=mx_cfg.match_shortest,
                # Sin recodificar aquí: la calidad final la aplica la última
                # etapa. Recodificar dos veces sería tiempo tirado y pérdida.
                export_quality="original",
                audio_bitrate=cc_cfg.audio_bitrate,
                audio_sample_rate=cc_cfg.audio_sample_rate,
            )
            work = mx_engine.process(ext_cfg, _win(progress, 0.02, 0.15))

        # ── Etapa 2: tratar el sonido ────────────────────────────────────
        sound_start = 0.15 if use_external else 0.0
        # ¿Queda por aplicar la calidad de exportación? El motor de ClearCut ya
        # la aplica; si el sonido no se toca, la aplica la etapa 3.
        recode_pending = True

        if sound != "none":
            from modules.clearcut import engine as cc_engine

            src = work
            if output == "audio" and file_type == "VIDEO":
                # «Solo el audio»: se extrae primero para que el motor tome su
                # rama de audio y devuelva un archivo de sonido, no un video.
                raw = tmp("_raw.wav")
                progress("Extrayendo el audio del video...", sound_start)
                _run(["ffmpeg", "-y", "-v", "error", "-i", src, "-vn",
                      "-af", FROM_ZERO, "-acodec", "pcm_s24le",
                      "-ar", cc_cfg.audio_sample_rate, raw])
                src = raw
                sound_start += 0.03

            # El motor escribe en la ruta final solo cuando su resultado ya es
            # exactamente lo que pide el usuario; si no, en un temporal.
            if output in ("video", "video_wav"):
                stage_out = final_out
            elif output == "audio":
                # Temporal en WAV: el formato final (MP3/AAC/16-bit) lo pone la
                # etapa 3.
                stage_out = tmp("_snd.wav")
            else:
                stage_out = tmp("_snd.mp4")

            work = cc_engine.process(_stage_cfg(cc_cfg, sound, src, stage_out),
                                     _win(progress, sound_start, 0.85))
            recode_pending = False
        else:
            progress("El sonido se deja tal cual.", 0.85)

        movable = work in temp_files   # los temporales se pueden mover, no copiar

        # ── Etapa 3: dar forma a la salida ───────────────────────────────
        fin = _win(progress, 0.85, 1.0)

        if output == "audio":
            if work != final_out:
                fin("Guardando el audio...", 0.2)
                _extract_audio(work, final_out, fmt, cc_cfg.audio_sample_rate)
            produced = [final_out]

        elif output == "video":
            if work != final_out:
                fin("Guardando el video...", 0.2)
                _copy_video(work, final_out, cc_cfg, recode_pending, movable)
            produced = [final_out]

        elif output == "video_wav":
            if work != final_out:
                fin("Guardando el video...", 0.2)
                _copy_video(work, final_out, cc_cfg, recode_pending, movable)
            # El audio se saca del video YA FINAL: es literalmente su propia
            # pista, así que la sincronía es exacta por construcción.
            audio_out = base + "_audio" + audio_ext(fmt)
            fin("Guardando el audio aparte...", 0.7)
            _extract_audio(final_out, audio_out, fmt, cc_cfg.audio_sample_rate)
            produced = [final_out, audio_out]

        elif output == "split":
            audio_out = base + "_audio" + audio_ext(fmt)
            fin("Guardando el audio aparte...", 0.2)
            _extract_audio(work, audio_out, fmt, cc_cfg.audio_sample_rate)
            fin("Guardando el video sin audio...", 0.6)
            _strip_audio(work, final_out, cc_cfg, recode_pending)
            produced = [final_out, audio_out]

        elif output == "video_only":
            fin("Quitando el audio del video...", 0.3)
            _strip_audio(work, final_out, cc_cfg, recode_pending)
            produced = [final_out]

        # ── Etapa 4: partir en trozos de N minutos ───────────────────────
        # Se hace al final, sobre cada archivo ya terminado: si la salida son
        # video + audio aparte, se parten los dos por igual.
        minutes = splitter.parse_minutes(getattr(cc_cfg, "split_minutes", "0"))
        if minutes > 0:
            fin("Partiendo el resultado en trozos...", 0.9)
            parts: list[str] = []
            for f in produced:
                parts.extend(splitter.split_file(f, minutes))
            produced = parts

        progress("Proceso completado.", 1.0)
        return produced

    finally:
        for f in temp_files:
            if f and f not in produced and os.path.exists(f):
                try:
                    os.remove(f)
                except OSError:
                    pass
