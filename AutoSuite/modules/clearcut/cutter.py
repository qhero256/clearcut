"""
Corte de silencios propio: detecta dónde hablas y corta con UN pase de ffmpeg.

## Por qué existe

Hasta la v4.44 esto lo hacía auto-editor entero (detectar + renderizar). El
renderizador nos ha fallado dos veces con archivos reales del usuario, y las dos
veces en silencio, sin devolver error:

1. v4.20 — rellenaba el final con 40 s de ceros y se comía la última frase.
   Se parcheó con `_tail_silent()` y una escalera de reintentos.
2. v4.44 — con una grabación de 890 s, **el video salía bien los primeros 240 s
   y NEGRO el resto** (medido: 58 % de los fotogramas por debajo de YAVG 16, y
   el bitrate se desploma a 150 B/fotograma, o sea negro codificado de verdad).
   El audio seguía ahí, así que la guarda del punto 1 no lo detectaba.

Un renderizador que falla en silencio y depende de los datos no se puede
parchear a base de guardas: cada archivo nuevo es una lotería. Detectar dónde
hay voz son 40 líneas de numpy; cortar es un `select` de ffmpeg. Haciéndolo
aquí, el resultado es determinista y se puede comprobar.

## Cómo detecta

Energía (RMS) en ventanas de 20 ms → dB. El umbral **se adapta al archivo**:

    ruido   = percentil 10 de los dB   (el suelo de sala)
    voz     = percentil 95 de los dB   (lo que se considera hablar)
    umbral  = el valor del usuario, pero obligado a caer entre
              (ruido + 6 dB)  y  (voz − 25 dB)

Eso es lo que arregla la queja de «se come palabras». El 4 % de auto-editor es
un umbral FIJO de −28 dBFS: en un audio ya limpiado (Adobe Podcast deja el
silencio casi a cero y la voz con mucho rango) las sílabas suaves y los finales
de palabra caen por debajo y desaparecen. Medido en el archivo del usuario:
604 s de voz se quedaron en 331 s. Con el umbral atado al audio real, el corte
respeta la voz floja.

## Cómo corta

Un solo pase de ffmpeg con `select`/`aselect`. Cada fotograma conserva SU instante,
menos lo que se quitó antes de él; el sonido se cuenta por muestras:

    select='<¿cae en un trozo?>',  setpts='<T − inicio del trozo + lo ya conservado>'
    aselect='<lo mismo>',          asetpts=N/SR/TB

Una sola codificación (auto-editor también codificaba una vez), sin huecos, sin
fotogramas inventados y con los metadatos de color copiados del original — que
es lo que evita que el resultado «se vea más oscuro».
"""

import functools
import os
import subprocess
import tempfile
from typing import Callable, Optional

from core.utils import CREATE_NO_WINDOW, FROM_ZERO, probe

ProgressFn = Optional[Callable[[str, float], None]]

_SR = 8000              # suficiente para medir energía de voz
_HOP = 0.02             # ventana de 20 ms
_MIN_SPEECH = 0.10      # trozos de voz más cortos que esto son un clic
_FLOOR_MARGIN_DB = 6.0  # el umbral nunca pega al suelo de ruido
_SPEECH_MARGIN_DB = 25.0  # ni se acerca al nivel de la voz
_BLOCK = 64             # muestras: los cortes del sonido caen siempre en un múltiplo
_SLACK = .0005          # un fotograma justo en el borde es del trozo que empieza, no de los dos


# ── Detección ──────────────────────────────────────────────────────────────

def _decode_mono(path: str):
    """Decodifica el audio a mono 8 kHz float. Devuelve None si no hay audio."""
    import numpy as np

    proc = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", path, "-vn", "-ac", "1",
         "-af", FROM_ZERO, "-ar", str(_SR), "-f", "s16le", "-"],
        capture_output=True, creationflags=CREATE_NO_WINDOW,
    )
    if proc.returncode != 0 or not proc.stdout:
        return None
    y = np.frombuffer(proc.stdout, dtype="<i2").astype("float32") / 32768.0
    return y if len(y) else None


def _frame_db(y):
    """dB de cada ventana de 20 ms."""
    import numpy as np

    n = int(_SR * _HOP)
    usable = (len(y) // n) * n
    if usable < n:
        return None
    frames = y[:usable].reshape(-1, n)
    rms = np.sqrt((frames ** 2).mean(axis=1))
    return 20.0 * np.log10(np.maximum(rms, 1e-7))


def threshold_db(db, user_pct: float) -> tuple[float, float, float]:
    """
    Umbral de silencio en dBFS, atado al audio real.
    Devuelve (umbral, suelo_de_ruido, nivel_de_voz) para poder registrarlo.
    """
    import numpy as np

    floor = float(np.percentile(db, 10))
    speech = float(np.percentile(db, 95))
    # El % del usuario es amplitud lineal, igual que en auto-editor: 4 % = −28 dB
    pedido = 20.0 * np.log10(max(user_pct, 0.01) / 100.0)

    bajo = floor + _FLOOR_MARGIN_DB
    alto = speech - _SPEECH_MARGIN_DB
    if alto < bajo:          # audio con poco rango: manda el suelo de ruido
        alto = bajo
    return float(min(max(pedido, bajo), alto)), floor, speech


def find_segments(path: str, user_pct: float = 4.0, margin: float = 0.4,
                  min_silence: float = 0.35,
                  progress: ProgressFn = None) -> tuple[list, dict]:
    """
    Devuelve (segmentos, info). Cada segmento es (inicio, fin) en segundos.

    `min_silence` es la pausa mínima que se corta: por debajo de eso es una
    pausa natural del habla y cortarla suena atropellado.
    """
    import numpy as np

    if progress:
        progress("Buscando dónde hablas...", 0.0)
    y = _decode_mono(path)
    if y is None:
        raise RuntimeError("No se pudo leer el audio del archivo para cortarlo.")
    db = _frame_db(y)
    if db is None or len(db) < 2:
        raise RuntimeError("El archivo es demasiado corto para cortar silencios.")

    thr, floor, speech = threshold_db(db, user_pct)
    total = len(y) / _SR

    if speech - floor < _FLOOR_MARGIN_DB + 3 and speech > -55:
        # Sonido parejo de principio a fin (música, habla sin pausas): no hay
        # silencio que medir, y con el umbral de siempre se iría todo.
        if progress:
            progress("El sonido no tiene pausas: se conserva entero.", 0.05)
        return [(0.0, total)], {
            "duracion": total, "conservado": total, "quitado": 0.0, "umbral_db": thr,
            "ruido_db": floor, "voz_db": speech, "trozos": 1}

    # Voz = por encima del umbral. Se cierran las pausas cortas ANTES de nada:
    # así una coma no parte la frase en dos trozos.
    voz = db > thr
    idx = np.flatnonzero(voz)
    if not len(idx):
        raise RuntimeError(
            "No se encontró voz por encima del umbral: baja la sensibilidad.")

    huecos_min = max(1, int(round(min_silence / _HOP)))
    cortes = np.flatnonzero(np.diff(idx) > huecos_min)
    inicios = np.concatenate(([idx[0]], idx[cortes + 1]))
    finales = np.concatenate((idx[cortes], [idx[-1]]))

    segs = []
    for a, b in zip(inicios, finales):
        t0 = max(0.0, a * _HOP - margin)
        t1 = min(total, (b + 1) * _HOP + margin)
        if t1 - t0 < _MIN_SPEECH:
            continue
        if segs and t0 <= segs[-1][1]:       # se solapan tras el margen
            segs[-1] = (segs[-1][0], max(segs[-1][1], t1))
        else:
            segs.append((t0, t1))

    if not segs:
        raise RuntimeError("No quedó nada que conservar: revisa la sensibilidad.")

    kept = sum(b - a for a, b in segs)
    info = {
        "duracion": total, "conservado": kept, "quitado": total - kept,
        "umbral_db": thr, "ruido_db": floor, "voz_db": speech,
        "trozos": len(segs),
    }
    if progress:
        progress(f"Se quitan {total - kept:.0f} s de silencio "
                 f"({len(segs)} trozos de voz).", 0.05)
    return segs, info


# ── Corte ──────────────────────────────────────────────────────────────────

def _color_args(src: str) -> list:
    """
    Copia las etiquetas de color del original.

    Sin esto, el archivo sale sin marcar y cada reproductor adivina: es la
    receta para que el resultado «se vea más oscuro» o lavado que el original.
    """
    # 0 = reservado y 2 = «sin especificar»; en el rango, 0 = sin especificar.
    args = []
    for bandera, val in probe(src)["color"].items():
        if val and (val != 2 or bandera == "-color_range"):
            args += [bandera, str(val)]
    return args


def output_fps(src: str) -> str:
    """
    Fotogramas por segundo de SALIDA: los del original si van a ritmo fijo. Si van a ritmo variable
    (grabaciones de pantalla, móviles), el ritmo habitual que no pierde ninguno en promedio.
    """
    import av
    with av.open(src) as c:
        v = next(s for s in c.streams.video if not s.disposition & 0x400)       # 0x400 = carátula
        medio, base = float(v.average_rate or 0), float(v.base_rate or 0)
        exacto = f"{v.base_rate.numerator}/{v.base_rate.denominator}" if base else "30"
    if not medio or abs(base - medio) <= medio * .02:
        return exacto
    return str(next((f for f in (24, 25, 30, 50, 60) if f >= medio * .98), min(round(medio), 240)))


def _by_segment(segs: list, var: str, inside, first: float = 0.0) -> str:
    """
    Expresión de ffmpeg que vale `inside(inicio, fin, ya_conservado)` en el trozo donde cae el instante
    `var`. Va por mitades: con mil trozos se hacen diez comparaciones por fotograma, no mil.
    """
    if len(segs) == 1:
        return inside(*segs[0], first)
    m = len(segs) // 2
    return (f"if(lt({var},{segs[m][0] - _SLACK:.6f}),{_by_segment(segs[:m], var, inside, first)},"
            f"{_by_segment(segs[m:], var, inside, first + expected_duration(segs[:m]))})")


@functools.cache
def _script_flag() -> str:
    """Cómo se le da a ffmpeg un grafo escrito en un archivo: cambió en la versión 7 y la 9 quitó la forma vieja."""
    p = subprocess.run(["ffmpeg", "-v", "error", "-/filter_complex", os.devnull, "-version"],
                       capture_output=True, creationflags=CREATE_NO_WINDOW)
    return "-filter_complex_script" if p.returncode else "-/filter_complex"


def build_command(src: str, dst: str, segs: list, is_video: bool,
                  video_args: list, audio_args: list, audio: str = "") -> tuple[list, str]:
    """
    Construye el comando de ffmpeg. Devuelve (cmd, ruta_del_script_de_filtros).
    `audio`: archivo del que sale el sonido, si no es el del propio video.

    El grafo de filtros va en un ARCHIVO, no en la línea de comandos: con
    doscientos trozos la expresión pasa de 6 KB y hay sistemas que no admiten
    argumentos tan largos.
    """
    import av
    with av.open(audio or src) as c:
        g = _BLOCK / (c.streams.audio[0].rate or 48000)
    # Los bordes, a la rejilla del sonido: así cada trozo dura lo mismo en imagen y en sonido
    # y el error no se va sumando de corte en corte.
    segs = [(round(a / g) * g, round(b / g) * g) for a, b in segs]
    dentro = _by_segment(segs, "t", lambda a, b, _: f"between(t,{a - _SLACK:.6f},{b - _SLACK:.6f})")

    partes = []
    if is_video:
        tiempo = _by_segment(segs, "T", lambda a, b, ya: f"T+{ya - a:.6f}")
        # El filtro `fps` y no solo `-r`: este último deja que se junten hasta 1,1 fotogramas de retraso.
        ritmo = output_fps(src)
        # `trim`: al acabar, `fps` alarga la última imagen hasta el final del original.
        partes.append(f"[0:v]select='{dentro}',setpts='({tiempo})/TB',fps={ritmo}:start_time=0,"
                      f"trim=end={expected_duration(segs) - _SLACK:.6f}[v]")
    partes.append(f"[{int(bool(audio))}:a]{FROM_ZERO},asetpts=N/SR/TB,asetnsamples=n={_BLOCK}:p=0,"
                  f"aselect='{dentro}',asetpts=N/SR/TB[a]")

    fd, script = tempfile.mkstemp(suffix=".txt", prefix="clearcut_cut_")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(";\n".join(partes))

    cmd = ["ffmpeg", "-y", "-v", "error", "-i", src, *(["-i", audio] if audio else []), _script_flag(), script]
    if is_video:
        cmd += ["-map", "[v]", "-map", "[a]", *video_args,
                "-r", ritmo, *_color_args(src)]
    else:
        cmd += ["-map", "[a]"]
    cmd += [*audio_args, dst]
    return cmd, script


def expected_duration(segs: list) -> float:
    return sum(b - a for a, b in segs)
