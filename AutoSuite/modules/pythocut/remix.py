"""
Alargar o acortar música sin que se note: busca dos pulsos de la canción que
suenen igual (con lo que los rodea) y salta de uno a otro. Solo numpy.

Principio y final son siempre los originales. Para clavar la duración, el
resto se reparte cambiando la velocidad un 3 % como mucho, sin tocar el tono.
"""

import numpy as np

HOP, WIN = 512, 2048
MAX_STRETCH = 0.03


def _bands(sr: int):
    """Filtros de bandas (escala mel) y de notas para el espectro."""
    f = np.fft.rfftfreq(WIN, 1 / sr)
    mel = np.linspace(0, 2595 * np.log10(1 + min(8000, sr / 2) / 700), 26)
    hz = 700 * (10 ** (mel / 2595) - 1)
    m = np.maximum(0, np.minimum((f - hz[:-2, None]) / (hz[1:-1] - hz[:-2])[:, None],
                                 (hz[2:, None] - f) / (hz[2:] - hz[1:-1])[:, None]))
    notas = np.zeros((12, len(f)))
    ok = np.where((f > 65) & (f < 4000))[0]
    notas[np.round(12 * np.log2(f[ok] / 440)).astype(int) % 12, ok] = 1
    return m.astype("float32"), notas.astype("float32")


def analyze(mono, sr: int, progress=None):
    """Devuelve (pulsos en muestras, características por pulso)."""
    k = max(1, round(sr / 22050))
    x = mono[:len(mono) // k * k].reshape(-1, k).mean(axis=1).astype("float32")
    asr = sr / k
    mel, notas = _bands(int(asr))
    n = max(0, (len(x) - WIN) // HOP + 1)
    if n < 100:
        raise RuntimeError("La canción es demasiado corta para alargarla o acortarla.")
    win = np.hanning(WIN).astype("float32")
    M, C = np.empty((n, len(mel)), "float32"), np.empty((n, 12), "float32")
    vista = np.lib.stride_tricks.sliding_window_view(x, WIN)[::HOP]
    for a in range(0, n, 2048):
        S = np.abs(np.fft.rfft(vista[a:a + 2048] * win, axis=1)).astype("float32")
        M[a:a + 2048] = np.log1p(100 * (S @ mel.T))
        C[a:a + 2048] = S @ notas.T
        if progress:
            progress(min(1.0, (a + 2048) / n))
    onset = np.r_[0, np.maximum(0, np.diff(M, axis=0)).mean(axis=1)]
    onset -= np.convolve(onset, np.ones(43) / 43, "same")
    onset = np.maximum(0, onset) / (onset.std() + 1e-9)
    beats = _beats(onset, asr / HOP)

    C /= np.linalg.norm(C, axis=1, keepdims=True) + 1e-6
    M = (M - M.mean(axis=0)) / (M.std() + 1e-6)
    F = np.hstack([M / np.sqrt(M.shape[1]), 1.5 * C])
    corte = np.r_[beats, n]
    ac = np.vstack([np.zeros((1, F.shape[1])), np.cumsum(F, axis=0, dtype="float64")])
    feat = (ac[corte[1:]] - ac[corte[:-1]]) / np.maximum(1, np.diff(corte))[:, None]
    # +WIN/2: el pulso está en el centro de la ventana, no en su inicio.
    return (beats * HOP + WIN // 2) * k, feat.astype("float32")


def _beats(onset, rate: float):
    """Pulso de la canción por programación dinámica (método de Ellis)."""
    lags = np.arange(int(rate * 60 / 220), int(rate * 60 / 45) + 1)
    muestra = onset[:int(rate * 180)]
    ac = np.array([muestra[:-l] @ muestra[l:] for l in lags]) / len(muestra)
    p = lags[np.argmax(ac * np.exp(-0.5 * np.log2(60 * rate / lags / 120) ** 2))]
    local = np.convolve(onset, np.exp(-0.5 * (np.arange(-p, p + 1) * 32 / p) ** 2), "same")
    atras = np.arange(-2 * p, -(p // 2))
    coste = -100 * np.log(-atras / p) ** 2
    cum, prev = local.copy(), np.full(len(local), -1)
    for i in range(2 * p, len(local)):
        s = cum[i + atras] + coste
        j = int(np.argmax(s))
        if s[j] > 0:
            cum[i] += s[j]
            prev[i] = i + atras[j]
    i = len(cum) - 2 * p + int(np.argmax(cum[-2 * p:]))
    out = []
    while i >= 0:
        out.append(i)
        i = prev[i]
    beats = np.array(out[::-1])
    if len(beats) < 8 or len(beats) < 0.5 * len(onset) / p:    # sin ritmo claro (ambiente, voz)
        beats = np.arange(0, len(onset), max(1, int(rate / 2)))
    return beats


def plan(mono, sr: int, target: float, progress=None):
    """
    Decide los tramos del original que hay que tocar seguidos.
    Devuelve ([(ini, fin), …] en muestras, velocidad final).
    """
    total, quiero = len(mono), int(target * sr)
    beats, feat = analyze(mono, sr, progress)
    paso = int(np.ceil(len(beats) / 3000))      # canciones larguísimas: 1 de cada N pulsos
    beats, feat = beats[::paso], feat[::paso]
    n = len(beats)
    q = (feat ** 2).sum(axis=1)
    D = np.sqrt(np.maximum(0, q[:, None] + q[None] - 2 * feat @ feat.T))
    # Un salto suena bien si también se parece lo de antes y lo de después.
    S, peso = np.zeros_like(D), 0
    for d in range(-6, 7):
        w = 1 / (1 + abs(d) / 3)
        a, b = max(0, -d), min(n, n - d)
        fila = np.full_like(D, D.max())
        fila[a:b, a:b] = D[a + d:b + d, a + d:b + d]
        S += w * fila
        peso += w
    S /= peso * (np.median(S) / peso + 1e-9)
    S += _bar(S) if paso == 1 else 0

    L = (beats[None] - beats[:, None]).astype("float64")   # L[i, j] = b_j - b_i
    falta = quiero - total
    minimo = min(8 * sr, max(abs(falta) * 0.9, 1.5 * sr))
    L[L < minimo] = np.nan
    borde = 0.02 * total
    L[beats < borde] = np.nan
    L[:, beats > total - borde] = np.nan
    if np.isnan(L).all():
        raise RuntimeError("La canción es demasiado corta para esa duración.")
    veces = np.maximum(1, np.round(falta / L)) if falta > 0 else np.full_like(L, -1)
    largo = total + veces * L
    vel = largo / quiero
    coste = S + 15 * np.maximum(0, np.abs(vel - 1) - 0.01)    # hasta un 1 % no se nota
    if falta > 0:
        coste += 0.4 * np.exp(-L / sr / 20)     # mejor un trozo largo que uno corto muy repetido
    coste[np.abs(vel - 1) > MAX_STRETCH] += 10
    i, j = np.unravel_index(np.nanargmin(coste), coste.shape)
    a, b = int(beats[i]), int(beats[j])
    b = _align(mono, a, b, sr)
    if falta > 0:
        k = int(veces[i, j])
        tramos = [(0, b)] + [(a, b)] * (k - 1) + [(a, total)]
    else:
        tramos = [(0, a), (b, total)]
    largo = sum(f - o for o, f in tramos)
    vel = float(np.clip(largo / quiero, 1 - MAX_STRETCH, 1 + MAX_STRETCH))
    return tramos, vel if abs(vel - 1) > 1e-4 else 1.0


def _bar(S):
    """Recargo a los saltos que no son de compases enteros: aunque suenen parecido, cambian el paso de la canción."""
    n = len(S)
    k = np.arange(4, min(n - 8, 256))
    if len(k) < 24:
        return 0
    media = np.array([np.diagonal(S, d).mean() for d in k])
    gana = {c: media[k % c != 0].mean() - media[k % c == 0].mean() for c in (4, 3)}
    c = max(gana, key=gana.get)
    if gana[c] < 0.02:          # sin compás claro
        return 0
    d = np.abs(np.arange(n)[None] - np.arange(n)[:, None])
    return np.where(d % c, 0.5, 0.0).astype(S.dtype)


def _align(mono, a: int, b: int, sr: int) -> int:
    """Ajusta `b` unos milisegundos para que las dos ondas coincidan en el salto."""
    w, r = int(0.15 * sr), int(0.03 * sr)
    if a < w or b < w + r or b + w + r > len(mono):
        return b
    ref = mono[a - w:a + w]
    zona = mono[b - w - r:b + w + r]
    m = len(zona) + len(ref)
    c = np.fft.irfft(np.fft.rfft(zona, m) * np.conj(np.fft.rfft(ref, m)), m)[:2 * r + 1]
    return b - r + int(np.argmax(c))


def render(y, tramos, cf: int, block: int = 1 << 18):
    """Genera el audio por bloques, con un fundido centrado en cada unión."""
    h = max(16, cf // 2)
    for k in range(1, len(tramos)):
        h = min(h, tramos[k][0], len(y) - tramos[k - 1][1],
                (tramos[k][1] - tramos[k][0]) // 2, (tramos[k - 1][1] - tramos[k - 1][0]) // 2)
    t = np.linspace(0, np.pi / 2, 2 * h, dtype="float32")[:, None]
    for k, (a, b) in enumerate(tramos):
        ini, fin = a + (h if k else 0), b - (h if k < len(tramos) - 1 else 0)
        for p in range(ini, fin, block):
            yield y[p:min(fin, p + block)]
        if k < len(tramos) - 1:
            c = tramos[k + 1][0]
            u, v = y[b - h:b + h], y[c - h:c + h]
            # Misma potencia si las ondas no se parecen, misma amplitud si son iguales.
            r = float((u * v).sum() / (np.sqrt((u ** 2).sum() * (v ** 2).sum()) + 1e-9))
            g = 1 / np.sqrt(1 + max(0.0, min(1.0, r)) * np.sin(2 * t))
            yield (u * np.cos(t) + v * np.sin(t)) * g


def stretch(bloques, sr: int, canales: int, vel: float):
    """Cambia la velocidad sin tocar el tono, bloque a bloque."""
    if vel == 1.0:
        yield from bloques
        return
    import av
    import av.filter
    lay = "mono" if canales == 1 else "stereo"
    g = av.filter.Graph()
    src = g.add_abuffer(sample_rate=sr, format="flt", layout=lay)
    f = g.add("atempo", f"{vel:.6f}")
    fmt = g.add("aformat", f"sample_fmts=flt:channel_layouts={lay}")
    out = g.add("abuffersink")
    src.link_to(f); f.link_to(fmt); fmt.link_to(out)
    g.configure()

    def saca():
        while True:
            try:
                yield g.pull().to_ndarray().reshape(-1, canales)
            except (av.BlockingIOError, av.EOFError):
                return
    for x in bloques:
        fr = av.AudioFrame.from_ndarray(np.ascontiguousarray(x, "float32").reshape(1, -1),
                                        format="flt", layout=lay)
        fr.sample_rate = sr
        g.push(fr)
        yield from saca()
    g.push(None)
    yield from saca()
