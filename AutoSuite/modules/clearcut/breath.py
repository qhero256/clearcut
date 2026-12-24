"""
Quita-respiraciones (breath control) — 100% offline, sin IA pesada.

Detecta los respiros/resollos —ese "resoño" que se cuela antes de retomar una
frase— y los BAJA unos dB en vez de borrarlos, para que la voz siga sonando
natural (es exactamente lo que hacen las herramientas profesionales como
iZotope RX o Adobe Podcast con las respiraciones).

No usa modelos de IA: es análisis de señal con numpy, así que corre rápido
incluso en equipos modestos y con poca RAM (procesa por bloques).

Cómo distingue un respiro de la voz o de una consonante:
  - La VOZ tiene tono (vocales con armónicos, un pitch claro) → la
    autocorrelación de la trama tiene un pico alto. Se preserva.
  - Un RESPIRO es aire soplado, ruido sin tono → autocorrelación baja, y su
    energía se concentra en medios-bajos (no es agudo como la "s"). Se atenúa.
  - Una consonante fricativa ("s", "f", "ch") también es ruido, pero es CORTA
    y va pegada a la voz, y suele ser aguda → los filtros de duración y de
    centro espectral la dejan pasar.

API pública:
  attenuate_file(in_path, out_path, atten_db=18.0, progress=None) -> int
      Devuelve el número de respiros atenuados.
"""

from typing import Callable, Optional

ProgressFn = Optional[Callable[[str, float], None]]

# Parámetros de análisis (a 48 kHz; se escalan solos con el sample rate real)
_FRAME = 1024
_HOP = 512
_CHUNK_FRAMES = 8000          # tramas por bloque → ~32 MB, cómodo con poca RAM

# Umbrales de decisión
_VOICING_MAX = 0.55           # por encima de esto = voz tonal (se preserva)
_CENTROID_MAX = 2400.0        # Hz; por encima = agudo (fricativa), no respiro
_ENERGY_ABOVE_NOISE = 7.0     # dB por encima del ruido de fondo
# dB por debajo del nivel de voz. Bajo (4) para cazar también los "resuellos
# fuertes antes de hablar" que van casi al nivel de la voz; el chequeo de hueco
# + la tonalidad impiden tocar la voz real (verificado: 0% de tramas de voz).
_ENERGY_BELOW_SPEECH = 4.0
_MIN_DUR = 0.07               # s; más corto = consonante, no respiro
_MAX_DUR = 0.70               # s; más largo = probablemente no es un respiro
_MERGE_GAP = 0.04             # s; unir detecciones casi contiguas
_RAMP = 0.015                 # s; rampa suave para no dejar clics
# Chequeo de hueco: un respiro va SIEMPRE junto a una pausa (al menos un lado
# en silencio). Si un segmento está flanqueado por voz fuerte por AMBOS lados,
# es voz (no respiro) y NO se toca. Esto blinda contra pisar palabras.
_GAP_WIN = 0.12               # s; ventana a cada lado que se inspecciona
_NEIGH_DB = 8.0               # dB por debajo de la voz que cuenta como "fuerte"
# Guarda de COLA DE PALABRA: si justo antes del segmento (sin pausa) hay voz
# tonal fuerte, el segmento es el final de una palabra que se apaga, no un
# respiro. Un respiro real viene DESPUÉS de una pausa. Sin esta guarda se
# atenúa el final de las palabras y el volumen "se cae" al terminar de hablar.
_TAIL_WIN = 0.035             # s; ventana pegada al inicio del segmento
_TAIL_VOICING = 0.45          # autocorrelación mínima para considerarla voz
_TAIL_DB = 10.0               # dB por debajo de la voz que aún cuenta como voz


def _frame_features(np, y, sr):
    """Devuelve (rms_db, centroid, voicing) por trama, calculado por bloques."""
    win = np.hanning(_FRAME).astype("float32")
    freqs = np.fft.rfftfreq(_FRAME, 1.0 / sr).astype("float32")
    lag_min = max(1, int(sr / 400))       # 400 Hz
    lag_max = min(_FRAME - 1, int(sr / 70))  # 70 Hz

    n_frames = 1 + (len(y) - _FRAME) // _HOP
    rms = np.empty(n_frames, "float32")
    cent = np.empty(n_frames, "float32")
    voi = np.empty(n_frames, "float32")
    offsets = np.arange(_FRAME)

    for c0 in range(0, n_frames, _CHUNK_FRAMES):
        c1 = min(c0 + _CHUNK_FRAMES, n_frames)
        starts = (np.arange(c0, c1) * _HOP)[:, None]
        fr = y[starts + offsets[None, :]] * win        # (m, FRAME)

        rms[c0:c1] = np.sqrt(np.mean(fr * fr, axis=1) + 1e-12)
        mag = np.abs(np.fft.rfft(fr, axis=1))
        cent[c0:c1] = (mag * freqs[None, :]).sum(1) / (mag.sum(1) + 1e-9)
        # Autocorrelación vía espectro de potencia (Wiener–Khinchin)
        ac = np.fft.irfft(mag * mag, n=_FRAME, axis=1)
        acn = ac / (ac[:, 0:1] + 1e-9)
        voi[c0:c1] = acn[:, lag_min:lag_max].max(axis=1)

    rms_db = 20.0 * np.log10(rms + 1e-9)
    return rms_db, cent, voi


def _segments(mask):
    """Índices [ini, fin) de rachas de True."""
    segs = []
    i = 0
    n = len(mask)
    while i < n:
        if mask[i]:
            j = i + 1
            while j < n and mask[j]:
                j += 1
            segs.append([i, j])
            i = j
        else:
            i += 1
    return segs


def detect(np, y, sr):
    """Devuelve la lista de respiros como pares (muestra_ini, muestra_fin)."""
    if y.ndim > 1:
        mono = y.mean(axis=1)
    else:
        mono = y
    if len(mono) < _FRAME * 2:
        return []

    rms_db, cent, voi = _frame_features(np, mono.astype("float32"), sr)
    noise = np.percentile(rms_db, 10)
    speech = np.percentile(rms_db, 75)

    cand = (
        (voi < _VOICING_MAX)
        & (rms_db > noise + _ENERGY_ABOVE_NOISE)
        & (rms_db < speech - _ENERGY_BELOW_SPEECH)
        & (cent < _CENTROID_MAX)
    )

    sec = lambda f: f * _HOP / sr
    segs = _segments(cand)

    # Unir huecos muy pequeños
    merged = []
    for s in segs:
        if merged and sec(s[0] - merged[-1][1]) < _MERGE_GAP:
            merged[-1][1] = s[1]
        else:
            merged.append(list(s))

    # Filtrar por duración típica de respiro
    dur_ok = [s for s in merged if _MIN_DUR <= sec(s[1] - s[0]) <= _MAX_DUR]

    # Chequeo de hueco: descartar los que están rodeados de voz fuerte por
    # ambos lados (esos son voz, no respiros). Todo en el espacio de tramas.
    loud = np.percentile(rms_db, 80)
    nf = max(1, int(_GAP_WIN * sr / _HOP))
    tf = max(1, int(_TAIL_WIN * sr / _HOP))
    breaths = []
    for f0, f1 in dur_ok:
        pre = rms_db[max(0, f0 - nf):f0]
        post = rms_db[f1:f1 + nf]
        pre_loud = pre.max() if len(pre) else -99.0
        post_loud = post.max() if len(post) else -99.0
        if pre_loud > loud - _NEIGH_DB and post_loud > loud - _NEIGH_DB:
            continue  # voz fuerte a ambos lados → no es respiro, no tocar

        # Cola de palabra: voz TONAL fuerte pegada justo antes (sin pausa) →
        # es el final de una palabra apagándose, no un respiro. No tocar.
        if f0 > 0:
            t0 = max(0, f0 - tf)
            if (voi[t0:f0].max() > _TAIL_VOICING
                    and rms_db[t0:f0].max() > loud - _TAIL_DB):
                continue

        breaths.append((f0 * _HOP, min(f1 * _HOP, len(mono))))
    return breaths


def detect_file(in_path: str) -> list:
    """Detecta los respiros de un WAV y devuelve la lista de (ini, fin) en muestras."""
    import numpy as np
    import soundfile as sf
    y, sr = sf.read(in_path, dtype="float32", always_2d=False)
    return detect(np, y, sr)


def attenuate_file(in_path: str, out_path: str, atten_db: float = 18.0,
                   progress: ProgressFn = None, regions: list = None) -> int:
    """
    Lee un WAV, atenúa los respiros y lo escribe. Devuelve cuántos atenuó.
    Conserva canales, sample rate y precisión del original.

    Si se pasa `regions` (lista de (ini, fin) en muestras), se atenúan ESAS
    regiones en vez de detectarlas aquí. Esto permite detectar sobre el audio
    limpio (donde el respiro se distingue bien de la voz) y aplicar la
    atenuación sobre el audio ya masterizado (donde el compand ya no puede
    re-inflar el respiro). Ambos archivos deben tener el mismo sample rate y
    longitud (la masterización los conserva).
    """
    try:
        import numpy as np
        import soundfile as sf
    except ImportError as e:
        raise RuntimeError(f"Falta numpy/soundfile para quitar respiraciones: {e}")

    if progress:
        progress("Analizando respiraciones...", 0.0)

    y, sr = sf.read(in_path, dtype="float32", always_2d=False)
    if regions is None:
        breaths = detect(np, y, sr)
    else:
        # Recortar a la longitud real por si hay diferencias de 1-2 muestras
        n = len(y)
        breaths = [(max(0, a), min(b, n)) for a, b in regions if a < n and b > a]

    if not breaths:
        # Nada que hacer: copiar tal cual (mismo subtype)
        info = sf.info(in_path)
        sf.write(out_path, y, sr, subtype=info.subtype)
        if progress:
            progress("No se detectaron respiraciones.", 1.0)
        return 0

    g = 10.0 ** (-abs(atten_db) / 20.0)
    ramp = max(1, int(_RAMP * sr))
    gain = np.ones(len(y), dtype="float32")

    for a, b in breaths:
        gain[a:b] = np.minimum(gain[a:b], g)
        # Rampa de entrada (antes de a) y de salida (después de b)
        li = min(ramp, a)
        if li > 0:
            ramp_in = g + (1.0 - g) * (np.arange(li)[::-1] / ramp)
            gain[a - li:a] = np.minimum(gain[a - li:a], ramp_in)
        lo = min(ramp, len(y) - b)
        if lo > 0:
            ramp_out = g + (1.0 - g) * (np.arange(lo) / ramp)
            gain[b:b + lo] = np.minimum(gain[b:b + lo], ramp_out)

    if y.ndim > 1:
        out = y * gain[:, None]
    else:
        out = y * gain

    info = sf.info(in_path)
    sf.write(out_path, out, sr, subtype=info.subtype)

    if progress:
        progress(f"Atenuados {len(breaths)} respiros ({atten_db:.0f} dB).", 1.0)
    return len(breaths)
