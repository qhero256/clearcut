"""
Motor de ClearCut: limpieza con IA, masterización y corte de silencios.

Código verificado — antes de tocarlo, lee docs/REGLAS.md.
"""

import os
import json
import tempfile
import subprocess
import shutil
from datetime import datetime
from typing import Callable

from core.utils import (detect_type, get_metadata, session_tmp, video_encode_args,
                        CREATE_NO_WINDOW, FROM_ZERO)
from modules.clearcut import cutter
from modules.clearcut.config import ClearCutConfig


ProgressFn = Callable[[str, float], None]  # (message, 0-1)


def _run_ffmpeg(args: list, check=True):
    proc = subprocess.run(
        args,
        capture_output=True,
        encoding="utf-8", errors="replace",
        creationflags=CREATE_NO_WINDOW,
    )
    if check and proc.returncode != 0:
        raise RuntimeError(f"ffmpeg error:\n{proc.stderr}")
    return proc


def _run_ffmpeg_with_progress(
    args: list,
    duration_sec: float,
    progress: ProgressFn = None,
    msg: str = "Procesando video",
    start_pct: float = 0.0,
    end_pct: float = 1.0,
):
    """
    Run ffmpeg with real-time progress reporting.
    Uses -progress pipe:1 to get machine-readable out_time on stdout,
    compared against `duration_sec` to calculate a percentage.
    Falls back to blocking _run_ffmpeg if duration is unknown.
    """
    if duration_sec <= 0 or progress is None:
        _run_ffmpeg(args)
        return

    # Insert -progress pipe:1 -nostats right after 'ffmpeg'
    full_args = [args[0], "-progress", "pipe:1", "-nostats"] + args[1:]

    # stderr va a un archivo temporal, NO a una tubería: si fuera tubería y
    # nadie la leyera (aquí solo se lee stdout), ffmpeg se bloquearía al
    # llenarse el buffer del sistema y la app se quedaría colgada para siempre.
    err_file = tempfile.TemporaryFile(mode="w+", encoding="utf-8", errors="replace")
    proc = subprocess.Popen(
        full_args,
        stdout=subprocess.PIPE,
        stderr=err_file,
        encoding="utf-8", errors="replace",
        creationflags=CREATE_NO_WINDOW,
    )

    span = max(0.01, end_pct - start_pct)
    last_pct_int = -1

    for line in proc.stdout:
        line = line.strip()
        if line.startswith("out_time="):
            time_str = line.split("=", 1)[1]
            try:
                parts = time_str.split(":")
                secs = float(parts[0]) * 3600 + float(parts[1]) * 60 + float(parts[2])
                pct = min(100, int(secs / duration_sec * 100))
                if pct != last_pct_int:
                    last_pct_int = pct
                    scaled = start_pct + span * (pct / 100.0)
                    progress(f"{msg} ({pct}%)...", min(end_pct, scaled))
            except (ValueError, IndexError):
                pass

    proc.wait()
    if proc.returncode != 0:
        err_file.seek(0)
        stderr_out = err_file.read()
        err_file.close()
        raise RuntimeError(f"ffmpeg error:\n{stderr_out}")
    err_file.close()


def _num(value) -> float | None:
    """Parse a UI field to float. Empty/invalid → None (= filter disabled)."""
    if value is None:
        return None
    s = str(value).strip().lower().replace("db", "").strip()
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Audio filter chain
# ---------------------------------------------------------------------------

def _build_pre_filters(cfg: ClearCutConfig) -> list[str]:
    """EQ / dynamics chain BEFORE loudnorm. Empty or 0 fields skip the filter."""
    filters = []
    if cfg.enable_subboost:
        filters.append("asubboost")

    hp = _num(cfg.highpass_freq)
    if hp and hp > 0:
        filters.append(f"highpass=f={hp:g}")

    for freq, gain, width in (
        (cfg.eq_box_freq, cfg.eq_box_gain, cfg.eq_box_width),
        (cfg.eq_mud_freq, cfg.eq_mud_gain, cfg.eq_mud_width),
        (cfg.eq_air_freq, cfg.eq_air_gain, "1"),
    ):
        f, g, w = _num(freq), _num(gain), _num(width)
        if f and g and w:
            filters.append(f"equalizer=f={f:g}:t=q:w={w:g}:g={g:g}")

    de = _num(cfg.deesser_intensity)
    if de and de > 0:
        filters.append(f"deesser=i={de:g}:f=0.5:m=0.5")

    points = (cfg.compand_points or "").strip()
    if points:
        # attack=0.003 s evita clicks en transientes; decays=0.15 suena natural
        filters.append(f"compand=attacks=0.003:decays=0.15:points={points}:gain=0")

    rc = _reacomp_filter(cfg)
    if rc:
        filters.append(rc)

    return filters


def _reacomp_filter(cfg: ClearCutConfig) -> str | None:
    """
    Compresor tipo ReaComp (REAPER) con el filtro `acompressor` de ffmpeg, que
    tiene exactamente los mismos mandos. Apagado por defecto.

    `acompressor` espera el umbral y el makeup en LINEAL, no en dB, así que se
    convierten aquí; los rangos son los que acepta el filtro (fuera de ellos
    ffmpeg aborta el proceso entero).
    detection=rms es lo que usa ReaComp por defecto: mide el volumen medio en
    lugar del pico, que en voz suena mucho más natural.
    """
    if not getattr(cfg, "enable_reacomp", False):
        return None

    thr_db = _num(cfg.reacomp_threshold)
    thr_db = -18.0 if thr_db is None else thr_db
    # Rango real de acompressor: 0.000976563 (≈ -60 dB) a 1 (0 dB)
    thr = min(1.0, max(0.000976563, 10 ** (min(0.0, thr_db) / 20)))

    ratio = min(20.0, max(1.0, _num(cfg.reacomp_ratio) or 3.0))
    attack = min(2000.0, max(0.01, _num(cfg.reacomp_attack) or 10.0))
    release = min(9000.0, max(0.01, _num(cfg.reacomp_release) or 150.0))
    knee = min(8.0, max(1.0, _num(cfg.reacomp_knee) or 3.0))
    makeup_db = _num(cfg.reacomp_makeup) or 0.0
    makeup = min(64.0, max(1.0, 10 ** (max(0.0, makeup_db) / 20)))

    return (
        f"acompressor=threshold={thr:.6f}:ratio={ratio:g}:attack={attack:g}"
        f":release={release:g}:knee={knee:g}:makeup={makeup:g}"
        f":detection=rms:link=average"
    )


def _gate_filter(cfg: ClearCutConfig) -> str | None:
    """
    Noise gate DESPUÉS de loudnorm. El umbral se pasa en dB desde la UI y se
    convierte aquí a lineal (rango real de agate: 0–1).
    Umbral vacío o >= 0 → gate desactivado.
    ratio=2 es expansión suave: no mutea los inicios de palabra como ratio 5-10.
    """
    thr_db = _num(cfg.gate_threshold)
    if thr_db is None or thr_db >= 0:
        return None
    release = _num(cfg.gate_release) or 250
    linear = 10 ** (thr_db / 20)
    return f"agate=threshold={linear:.6f}:ratio=2:attack=5:release={release:g}"


def _loudnorm_filter(cfg: ClearCutConfig, measured: dict | None) -> str | None:
    i = _num(cfg.loudness_i)
    if i is None:
        return None
    tp = _num(cfg.loudness_tp)
    tp = tp if tp is not None else -1.5
    base = f"loudnorm=I={i:g}:TP={tp:g}:LRA=11"
    if measured:
        base += (
            f":measured_I={measured['input_i']}"
            f":measured_TP={measured['input_tp']}"
            f":measured_LRA={measured['input_lra']}"
            f":measured_thresh={measured['input_thresh']}"
            f":offset={measured['target_offset']}"
            f":linear=true"
        )
    return base


def _measure_loudness(input_wav: str, cfg: ClearCutConfig) -> dict | None:
    """
    Pasada 1 de loudnorm: mide el volumen real del audio (ya filtrado) para que
    la pasada 2 aplique una ganancia LINEAL en vez del modo dinámico, que
    "bombea" el volumen (sube ruido en silencios, aplasta los picos).
    Devuelve None si la medición falla → se usa el modo dinámico como antes.
    """
    ln = _loudnorm_filter(cfg, None)
    if ln is None:
        return None
    chain = _build_pre_filters(cfg) + [f"{ln}:print_format=json"]
    try:
        proc = subprocess.run(
            [
                "ffmpeg", "-hide_banner", "-nostats",
                "-i", input_wav,
                "-af", ",".join(chain),
                "-f", "null", "-",
            ],
            capture_output=True,
            encoding="utf-8", errors="replace",
            creationflags=CREATE_NO_WINDOW,
        )
        start = proc.stderr.rfind("{")
        end = proc.stderr.rfind("}")
        if start == -1 or end == -1:
            return None
        data = json.loads(proc.stderr[start : end + 1])
        # Validar que todos los valores necesarios sean números finitos
        for key in ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset"):
            v = float(data[key])
            if v != v or v in (float("inf"), float("-inf")):
                return None
        return data
    except Exception:
        return None


def _build_master_chain(cfg: ClearCutConfig, measured: dict | None) -> str:
    chain = _build_pre_filters(cfg)
    ln = _loudnorm_filter(cfg, measured)
    if ln:
        chain.append(ln)
    gate = _gate_filter(cfg)
    if gate:
        chain.append(gate)
    return ",".join(chain) if chain else "anull"


# ---------------------------------------------------------------------------
# AI cleaning (DeepFilterNet)
# ---------------------------------------------------------------------------

def _run_ia(cfg: ClearCutConfig, input_wav: str, output_wav: str, progress: ProgressFn):
    """
    Limpia la voz con DeepFilterNet (ver `denoise.py`).

    `df_atten_lim` limita cuánto ruido puede quitar: sin límite (100) la IA
    también se come los inicios suaves de palabra tras un silencio.
    """
    from modules.clearcut import denoise
    denoise.clean_file(input_wav, output_wav, _num(cfg.df_atten_lim), progress, 0.1, 0.5)


# ---------------------------------------------------------------------------
# Corte de silencios
# ---------------------------------------------------------------------------

def _run_reafir(cfg: ClearCutConfig, wav_path: str, progress: ProgressFn):
    """
    Aplica ReaFIR sobre `wav_path` (en el sitio) si está activado.
    Si falla por lo que sea, se avisa y se sigue con el audio sin tocar: es un
    pulido opcional, nunca debe tumbar un proceso de media hora.
    """
    if not getattr(cfg, "enable_reafir", False):
        return
    try:
        from modules.clearcut import reafir
        red = _num(cfg.reafir_reduction_db)
        sens = _num(cfg.reafir_sensitivity)
        progress("Reduciendo ruido (ReaFIR)...", 0.46)
        reafir.denoise_file(
            wav_path, wav_path,
            reduction_db=18.0 if red is None else red,
            sensitivity=1.5 if sens is None else sens,
            progress=lambda m, p: progress(m, 0.46 + 0.04 * p),
        )
    except Exception as e:
        progress(f"ReaFIR omitido ({e}).", 0.5)


def _cut_silences(
    cfg: ClearCutConfig,
    source: str,
    output: str,
    is_video: bool,
    progress: ProgressFn = None,
    start_pct: float = 0.5,
    end_pct: float = 1.0,
    audio: str = "",
):
    """
    Quita los silencios: detección propia + UN pase de ffmpeg.
    `audio`: el sonido que va con `source`, si no es el suyo.

    Antes lo hacía auto-editor entero. Su renderizador nos falló dos veces con
    archivos reales, las dos en silencio y sin error (ver `docs/BUGS.md`): la
    última dejó el video NEGRO a partir del minuto 4. El detalle de por qué se
    hace así está en `modules/clearcut/cutter.py`.

    Además ahorra una pasada: esto ya escribe el archivo final con su audio
    comprimido y su calidad, así que no hace falta `_finalize_video()` después.
    """
    thr = _num(cfg.cut_threshold)
    margin = _num((cfg.cut_margin or "0.4s").replace("s", "")) or 0.4

    segs, info = cutter.find_segments(
        audio or source, user_pct=thr if thr and thr > 0 else 4.0, margin=margin,
        progress=progress)
    if progress:
        progress(
            f"Cortando: se quitan {info['quitado']:.0f} s de silencio de "
            f"{info['duracion']:.0f} s (umbral {info['umbral_db']:.0f} dB).",
            start_pct)

    if is_video:
        va = video_encode_args(cfg.video_codec, cfg.video_preset,
                               cfg.video_crf, cfg.export_quality)
        if "copy" in va:
            # Cortar obliga a recodificar el video: no se puede copiar el
            # stream y saltarse trozos a la vez. Se usa el codec elegido.
            va = ["-c:v", cfg.video_codec or "libx264",
                  "-preset", cfg.video_preset or "fast",
                  "-crf", str(cfg.video_crf or "20")]
        aa = ["-c:a", "aac", "-b:a", cfg.audio_bitrate,
              "-ar", cfg.audio_sample_rate, "-movflags", "+faststart"]
    else:
        va = []
        aa = ["-c:a", "pcm_s24le"] if output.lower().endswith(".wav") else []

    cmd, script = cutter.build_command(source, output, segs, is_video, va, aa, audio)
    try:
        _run_ffmpeg_with_progress(
            cmd, duration_sec=cutter.expected_duration(segs), progress=progress,
            msg="Cortando silencios", start_pct=start_pct, end_pct=end_pct)
    finally:
        try:
            os.remove(script)
        except OSError:
            pass

    # Comprobación de que salió lo que se pidió. auto-editor fallaba EN SILENCIO
    # (video negro, cola vacía) y nadie se enteraba hasta ver el resultado.
    esperado = cutter.expected_duration(segs)
    real, _ = get_metadata(output)
    if real <= 0 or abs(real - esperado) > max(2.0, esperado * 0.02):
        raise RuntimeError(
            f"El corte salió mal: se esperaban {esperado:.1f} s y salieron "
            f"{real:.1f} s. No se ha guardado nada en falso.")


# ---------------------------------------------------------------------------
# Preview — 20 s del centro del archivo con los ajustes actuales
# ---------------------------------------------------------------------------

def preview(cfg: ClearCutConfig, progress: ProgressFn, clip_sec: int = 20) -> str:
    """
    Procesa solo un fragmento del CENTRO del archivo (en audio) con la
    configuración actual y devuelve la ruta a un WAV temporal para escucharlo
    antes de procesar el archivo completo. Aplica el mismo pipeline del modo
    elegido (IA + master y/o cortes), pero en segundos en vez de minutos.
    """
    if not cfg.input_file or not os.path.exists(cfg.input_file):
        raise RuntimeError("Archivo de entrada no encontrado.")
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg no encontrado en el sistema.")

    mode = getattr(cfg, "mode", "full") or "full"
    duration, _ = get_metadata(cfg.input_file)
    start = max(0.0, duration / 2 - clip_sec / 2)

    ts = datetime.now().strftime("%H%M%S")
    tmpdir = session_tmp()
    sample      = os.path.join(tmpdir, f"clearcut_prev_in_{ts}.wav")
    sample_clean = os.path.join(tmpdir, f"clearcut_prev_ia_{ts}.wav")
    sample_master = os.path.join(tmpdir, f"clearcut_prev_mx_{ts}.wav")
    out         = os.path.join(tmpdir, f"ClearCut_preview_{ts}.wav")

    try:
        progress("Vista previa: extrayendo muestra del centro...", 0.05)
        _run_ffmpeg([
            "ffmpeg", "-y", "-v", "error",
            "-ss", f"{start:.2f}", "-t", str(clip_sec),
            "-i", cfg.input_file,
            "-vn", "-acodec", "pcm_f32le",
            "-ar", cfg.audio_sample_rate, "-ac", "1",
            sample,
        ])

        if mode == "cuts_only":
            progress("Vista previa: cortando silencios...", 0.5)
            _cut_silences(cfg, sample, out, False, progress=progress,
                          start_pct=0.5, end_pct=0.95)
        else:
            if getattr(cfg, "enable_ai", True):
                _run_ia(cfg, sample, sample_clean, progress)
            else:
                shutil.copy(sample, sample_clean)
            _run_reafir(cfg, sample_clean, progress)
            # Detectar respiros en el limpio; aplicar sobre el masterizado
            breath_regions = None
            if getattr(cfg, "remove_breaths", False):
                from modules.clearcut import breath
                breath_regions = breath.detect_file(sample_clean)
            measured = None
            if _num(cfg.loudness_i) is not None:
                progress("Vista previa: midiendo volumen...", 0.55)
                measured = _measure_loudness(sample_clean, cfg)
            af = _build_master_chain(cfg, measured)
            progress("Vista previa: masterizando...", 0.7)
            _run_ffmpeg([
                "ffmpeg", "-y", "-v", "error",
                "-i", sample_clean, "-af", af,
                "-c:a", "pcm_s16le", "-ar", cfg.audio_sample_rate,
                sample_master,
            ])
            if breath_regions:
                atten = _num(cfg.breath_atten_db) or 20.0
                progress("Vista previa: quitando respiraciones...", 0.8)
                breath.attenuate_file(sample_master, sample_master, atten,
                                      regions=breath_regions)
            if mode == "full":
                progress("Vista previa: cortando silencios...", 0.85)
                _cut_silences(cfg, sample_master, out, False, progress=progress,
                              start_pct=0.85, end_pct=0.98)
            else:
                shutil.copy(sample_master, out)

        progress("Vista previa lista — abriendo reproductor...", 1.0)
        return out
    finally:
        for f in (sample, sample_clean, sample_master):
            if os.path.exists(f):
                try:
                    os.remove(f)
                except OSError:
                    pass


# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------

def process(cfg: ClearCutConfig, progress: ProgressFn) -> str:
    """
    Main processing function.
    Modes: "full" (IA+EQ+cortes), "audio_only" (IA+EQ sin cortes),
           "cuts_only" (cortes sin tocar el audio).
    Returns the path to the output file. Raises RuntimeError on failure.
    """
    if not cfg.input_file or not os.path.exists(cfg.input_file):
        raise RuntimeError("Archivo de entrada no encontrado.")
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg no encontrado en el sistema.")

    file_type = detect_type(cfg.input_file)
    if file_type == "UNKNOWN":
        raise RuntimeError("Formato de archivo no soportado.")

    mode = getattr(cfg, "mode", "full") or "full"
    if getattr(cfg, "cuts_only", False):  # compat con configs antiguas
        mode = "cuts_only"

    name, _ = os.path.splitext(cfg.input_file)

    # Determine the final output path (user-chosen or default)
    if cfg.output_file:
        output_file = cfg.output_file
    elif file_type == "VIDEO":
        output_file = f"{name}_ClearCut.mp4"
    else:
        output_file = f"{name}_ClearCut.wav"

    # Los temporales van junto al RESULTADO: la carpeta del original puede ser de solo lectura
    # (una tarjeta, un disco de otro).
    tmp = tempfile.mkdtemp(prefix=".clearcut-", dir=os.path.dirname(os.path.abspath(output_file)))
    audio_raw, audio_clean, audio_mastered = (os.path.join(tmp, f"{x}.wav") for x in ("raw", "clean", "mastered"))

    try:
        if mode == "cuts_only":
            # ── Solo cortes: el audio no se toca ─────────────────────────────
            # Una sola pasada: corta y escribe ya el archivo final con su
            # calidad y su audio comprimido.
            _cut_silences(
                cfg, cfg.input_file, output_file, file_type == "VIDEO",
                progress=progress, start_pct=0.05, end_pct=1.0
            )

        else:
            # ── Tratamiento de audio (modos "full" y "audio_only") ──────────
            # Paso 1: extraer audio en float32 (sin doble cuantización)
            progress("Extrayendo audio...", 0.05)
            _run_ffmpeg([
                "ffmpeg", "-y", "-v", "error",
                "-i", cfg.input_file,
                "-vn", "-af", FROM_ZERO, "-acodec", "pcm_f32le",
                "-ar", cfg.audio_sample_rate, "-ac", "1",
                audio_raw,
            ])

            # Paso 2: limpieza con IA (se puede apagar y dejarlo todo a ReaFIR,
            # que va muchísimo más rápido en equipos modestos)
            if getattr(cfg, "enable_ai", True):
                _run_ia(cfg, audio_raw, audio_clean, progress)
            else:
                progress("IA desactivada, se copia el audio...", 0.3)
                shutil.copy(audio_raw, audio_clean)

            # Paso 2a: ReaFIR — resta espectral del ruido de sala que quede.
            # Va DESPUÉS de la IA (la IA quita lo grueso, ReaFIR pule el siseo
            # y los susurros) y ANTES de detectar respiros, para que el detector
            # trabaje sobre la señal más limpia posible.
            _run_reafir(cfg, audio_clean, progress)

            # Paso 2b: DETECTAR respiros sobre el audio limpio, donde se
            # distinguen bien de la voz (el compand del master los comprimiría
            # hasta el nivel de la voz y serían indetectables). La atenuación
            # se APLICA más abajo, ya sobre el audio masterizado.
            breath_regions = None
            if getattr(cfg, "remove_breaths", False):
                from modules.clearcut import breath
                progress("Detectando respiraciones...", 0.51)
                breath_regions = breath.detect_file(audio_clean)

            # Paso 3: masterización (EQ + compand + loudnorm 2 pasadas + gate)
            measured = None
            if _num(cfg.loudness_i) is not None:
                progress("Midiendo volumen real (pasada 1/2)...", 0.52)
                measured = _measure_loudness(audio_clean, cfg)
            af = _build_master_chain(cfg, measured)
            progress("Masterizando audio (pasada 2/2)...", 0.6)
            _run_ffmpeg([
                "ffmpeg", "-y", "-v", "error",
                "-i", audio_clean, "-af", af,
                "-c:a", "pcm_s16le", "-ar", cfg.audio_sample_rate,
                audio_mastered,
            ])

            # Paso 3b: APLICAR la atenuación de respiros sobre el audio ya
            # masterizado (así el compand no puede re-inflarlos). Usa las
            # regiones detectadas en el audio limpio (misma longitud/sr).
            if breath_regions:
                atten = _num(cfg.breath_atten_db) or 20.0
                progress("Quitando respiraciones...", 0.72)
                breath.attenuate_file(audio_mastered, audio_mastered, atten,
                                      regions=breath_regions)

            # Paso 4: salida según modo/tipo
            if file_type == "VIDEO":
                progress("Uniendo audio y video...", 0.76)
                if mode == "full":
                    # El corte toma la imagen del original y el sonido ya limpio, sin juntarlos
                    # antes en un archivo intermedio: es la única pasada de codificación.
                    _cut_silences(
                        cfg, cfg.input_file, output_file, True,
                        progress=progress, start_pct=0.80, end_pct=0.95, audio=audio_mastered
                    )
                else:
                    # audio_only: no hay cortes, este mux ya es la salida final.
                    va = video_encode_args(cfg.video_codec, cfg.video_preset, cfg.video_crf,
                                           cfg.export_quality, src=cfg.input_file, dst=output_file)
                    largo, _ = get_metadata(cfg.input_file)
                    _run_ffmpeg([
                        "ffmpeg", "-y", "-v", "error", "-fflags", "+genpts",
                        "-i", cfg.input_file, "-i", audio_mastered,
                        *va, "-af", f"apad=whole_dur={largo:.3f}",     # el video no se acorta si el sonido acaba antes
                        "-c:a", "aac", "-b:a", cfg.audio_bitrate, "-ar", cfg.audio_sample_rate,
                        "-map", "0:v:0", "-map", "1:a:0",
                        "-movflags", "+faststart", output_file,
                    ])

                # Copia de audio en WAV, extraída del video YA procesado →
                # sincronía perfecta (es su propia pista de audio).
                if getattr(cfg, "save_audio_copy", False):
                    audio_copy = os.path.splitext(output_file)[0] + "_audio.wav"
                    progress("Guardando copia del audio en WAV (24-bit)...", 0.95)
                    _run_ffmpeg([
                        "ffmpeg", "-y", "-v", "error",
                        "-i", output_file, "-vn",
                        "-acodec", "pcm_s24le", "-ar", cfg.audio_sample_rate,
                        audio_copy,
                    ])
                    progress(f"Copia de audio: {os.path.basename(audio_copy)}", 0.96)
            else:
                if mode == "full":
                    _cut_silences(
                        cfg, audio_mastered, output_file, False,
                        progress=progress, start_pct=0.80, end_pct=0.99
                    )
                else:
                    # audio_only: el audio masterizado (con respiros quitados) es la salida
                    shutil.copy(audio_mastered, output_file)

        progress("Proceso completado.", 1.0)
        return output_file

    finally:
        shutil.rmtree(tmp, ignore_errors=True)
