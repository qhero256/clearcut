"""
ReaFIR — reducción de ruido por sustracción espectral, SIN el sonido robótico.

Qué hace
--------
Aprende cómo suena el ruido de fondo de TU grabación (el siseo del micro, el
zumbido del PC, el aire de la habitación) y lo resta del sonido. Es lo mismo que
el ReaFIR de REAPER en modo «Subtract» o la «Reducción de ruido» de Audacity,
pero sin el defecto que los hace sonar a robot o a agua.

Por qué ReaFIR suena robótico y esto no
---------------------------------------
El defecto se llama *musical noise*: cuando restas el ruido bin a bin, algunos
bins sueltos del espectro sobreviven por azar y aparecen y desaparecen en cada
cuadro. El oído los percibe como pitidos cortos y aleatorios → «robot», «agua».
Aquí se evita con las tres técnicas estándar que ReaFIR no aplica:

  1. SNR a priori con recursión *decision-directed* (Ephraim–Malah, 1984): la
     ganancia de cada bin se calcula mirando también el cuadro anterior, así no
     puede saltar de 0 a 1 de golpe. Es LA cura del musical noise.
  2. Suelo espectral: el ruido se BAJA X dB, nunca se resta hasta cero. Un poco
     de ruido de sala coherente suena infinitamente mejor que silencio con
     pitidos.
  3. Suavizado de la ganancia entre bins vecinos, para que no queden picos
     aislados en el espectro.

Todo con numpy: sin IA, sin GPU, funciona en equipos modestos.

Ojo: quita ruido de sala, siseo, zumbido y susurros continuos, y suaviza mucho
los resollos. NO sustituye al quita-respiros (`breath.py`) para las inhalaciones
fuertes entre frases: un respiro a −25 dBFS sobre un ruido de sala a −55 dBFS
sigue estando ahí después de restar el ruido. Son dos herramientas distintas.
"""

from typing import Callable, Optional

ProgressFn = Optional[Callable[[str, float], None]]

# ── Parámetros del análisis ────────────────────────────────────────────────
_N_FFT = 2048          # ~43 ms a 48 kHz: buen equilibrio tiempo/frecuencia
_HOP = _N_FFT // 4     # 75 % de solape → reconstrucción WOLA limpia
_DD_ALPHA = 0.98       # recursión decision-directed (0.98 = el valor clásico)
_BIN_SMOOTH = 3        # bins vecinos que se promedian en la ganancia
_QUIET_FRACTION = 0.10  # 10 % más silencioso del archivo = huella del ruido
_PROFILE_MAX_SEC = 6.0  # tope de audio usado para aprender el ruido


def _noise_profile(np, y, sr: int):
    """
    Aprende el espectro del ruido de fondo: parte el audio en bloques de 1 s,
    se queda con el 10 % de bloques más silenciosos (ahí no hay voz, solo sala)
    y promedia su espectro de potencia.
    """
    block = sr
    n_blocks = max(1, len(y) // block)
    if n_blocks < 4:
        # Archivo muy corto: se usa entero como referencia.
        quiet = y
    else:
        blocks = y[:n_blocks * block].reshape(n_blocks, block)
        rms = np.sqrt((blocks.astype(np.float64) ** 2).mean(axis=1) + 1e-20)
        keep = max(1, int(n_blocks * _QUIET_FRACTION))
        idx = np.argsort(rms)[:keep]
        quiet = blocks[np.sort(idx)].reshape(-1)

    max_len = int(_PROFILE_MAX_SEC * sr)
    if len(quiet) > max_len:
        quiet = quiet[:max_len]
    if len(quiet) < _N_FFT:
        quiet = np.pad(quiet, (0, _N_FFT - len(quiet)))

    win = np.hanning(_N_FFT + 1)[:-1].astype(np.float32)
    n_frames = 1 + (len(quiet) - _N_FFT) // _HOP
    acc = np.zeros(_N_FFT // 2 + 1, dtype=np.float64)
    for i in range(n_frames):
        seg = quiet[i * _HOP: i * _HOP + _N_FFT] * win
        acc += np.abs(np.fft.rfft(seg)) ** 2
    noise_pow = acc / max(1, n_frames)
    # Suelo mínimo: evita divisiones por cero en bins completamente vacíos.
    return np.maximum(noise_pow, 1e-12)


def denoise(np, y, sr: int, reduction_db: float = 18.0,
            sensitivity: float = 1.5, progress: ProgressFn = None):
    """
    Devuelve `y` con el ruido de fondo atenuado `reduction_db` dB.

    reduction_db : cuánto se baja el ruido. 12 suave · 18 normal · 30 agresivo.
    sensitivity  : factor de sobre-sustracción. 1.0 conservador · 1.5 normal ·
                   2.5 agresivo (más riesgo de comerse el final de las palabras).
    """
    y = np.asarray(y, dtype=np.float32)
    if y.ndim > 1:
        y = y.mean(axis=1).astype(np.float32)
    n = len(y)
    if n < _N_FFT * 2:
        return y  # demasiado corto para analizar nada

    noise_pow = _noise_profile(np, y, sr)
    over = max(0.1, float(sensitivity))
    # Suelo de ganancia: por debajo de esto no se baja más (evita el silencio
    # con pitidos que es justo lo que suena a robot).
    g_floor = float(10.0 ** (-abs(reduction_db) / 20.0))

    win = np.hanning(_N_FFT + 1)[:-1].astype(np.float32)
    # Se rellena por delante y por detrás para que el primer y el último cuadro
    # reciban tantas ventanas como el resto y no queden con menos volumen.
    pad = _N_FFT
    ypad = np.concatenate([np.zeros(pad, np.float32), y,
                           np.zeros(pad + _N_FFT, np.float32)])
    out = np.zeros(len(ypad), dtype=np.float64)
    wsum = np.zeros(len(ypad), dtype=np.float64)

    n_frames = 1 + (len(ypad) - _N_FFT) // _HOP
    # Estado de la recursión decision-directed (potencia limpia del cuadro previo)
    prev_clean = noise_pow.copy()
    report_every = max(1, n_frames // 20)

    for i in range(n_frames):
        start = i * _HOP
        spec = np.fft.rfft(ypad[start:start + _N_FFT] * win)
        power = np.abs(spec) ** 2

        # SNR a posteriori (lo que se mide) y a priori (lo que se estima)
        post = power / noise_pow
        prior = (_DD_ALPHA * (prev_clean / noise_pow)
                 + (1.0 - _DD_ALPHA) * np.maximum(post - over, 0.0))
        prior = np.maximum(prior, 1e-10)

        # Ganancia de Wiener sobre el SNR a priori suavizado en el tiempo
        gain = prior / (1.0 + prior)

        # Suavizado entre bins vecinos: mata los picos aislados del espectro
        if _BIN_SMOOTH > 1:
            k = np.ones(_BIN_SMOOTH, dtype=np.float64) / _BIN_SMOOTH
            gain = np.convolve(gain, k, mode="same")

        gain = np.clip(gain, g_floor, 1.0)
        prev_clean = gain * gain * power

        frame = np.fft.irfft(spec * gain, n=_N_FFT) * win
        out[start:start + _N_FFT] += frame
        wsum[start:start + _N_FFT] += win * win

        if progress and i % report_every == 0:
            progress("Reduciendo ruido (ReaFIR)...", i / max(1, n_frames))

    # Normalización WOLA exacta: divide por la suma real de ventanas²
    out = out / np.maximum(wsum, 1e-8)
    result = out[pad:pad + n].astype(np.float32)
    return np.clip(result, -1.0, 1.0)


def denoise_file(in_path: str, out_path: str, reduction_db: float = 18.0,
                 sensitivity: float = 1.5, progress: ProgressFn = None) -> str:
    """Aplica ReaFIR a un WAV y lo escribe manteniendo su formato original."""
    import numpy as np
    import soundfile as sf

    y, sr = sf.read(in_path, dtype="float32", always_2d=False)
    out = denoise(np, y, sr, reduction_db, sensitivity, progress)
    try:
        subtype = sf.info(in_path).subtype
    except Exception:
        subtype = "PCM_16"
    sf.write(out_path, out, sr, subtype=subtype)
    return out_path
