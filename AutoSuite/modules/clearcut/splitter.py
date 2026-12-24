"""
Splitter — parte el archivo exportado en trozos de N minutos.

Un video de 30 minutos partido en trozos de 15 genera dos archivos:
    salida_parte01.mp4   salida_parte02.mp4

Siempre **copia de stream** (`-c copy`): no recodifica, así que es casi
instantáneo y no pierde nada de calidad.

Matiz importante (el mismo que tienen Camtasia, Filmora y ffmpeg):
en video los cortes caen en el *keyframe* más cercano, así que un trozo puede
durar unos segundos más o menos de lo pedido. Cortar exactamente al segundo
exigiría recodificar el video entero, que es justo lo que se quiere evitar.
En audio PCM el corte sí es exacto al sample.
"""

import os
import subprocess
from typing import Callable, Optional

from core.utils import detect_type, get_metadata, CREATE_NO_WINDOW

ProgressFn = Optional[Callable[[str, float], None]]


def _run(args: list):
    proc = subprocess.run(args, capture_output=True, encoding="utf-8", errors="replace",
                          creationflags=CREATE_NO_WINDOW)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg error:\n{proc.stderr}")
    return proc


def parse_minutes(value) -> float:
    """
    Lee el campo de la UI. 0, vacío o cualquier cosa rara = no partir.
    Acepta decimales ('7.5' = siete minutos y medio).
    """
    try:
        m = float(str(value).strip().replace(",", "."))
    except (TypeError, ValueError):
        return 0.0
    return m if m > 0 else 0.0


def split_file(path: str, minutes: float, progress: ProgressFn = None) -> list[str]:
    """
    Parte `path` en trozos de `minutes` minutos y devuelve la lista de trozos.

    Si no hay nada que partir (minutes <= 0, o el archivo dura menos que un
    trozo) devuelve `[path]` sin tocar nada.
    El archivo original se BORRA cuando sí se parte: lo que el usuario pidió
    son los trozos, no el entero más los trozos.
    """
    minutes = parse_minutes(minutes)
    if minutes <= 0 or not os.path.exists(path):
        return [path]

    seg = minutes * 60.0
    duration, _size = get_metadata(path)
    if duration <= 0:
        # Sin duración no hay nada que repartir. Pasa con archivos dañados: en
        # vez de devolver el archivo entero como si se hubiera partido (y que
        # el usuario se entere al buscar los trozos), se dice claramente.
        raise RuntimeError(
            "No se pudo leer la duración del archivo para partirlo. "
            "Puede estar dañado o a medio copiar.")
    # Margen de 1 s: un archivo de 15:00.4 partido a 15 min no debe generar un
    # segundo trozo de medio segundo.
    if duration <= seg + 1.0:
        return [path]

    n_parts = int(duration // seg) + (1 if duration % seg > 1.0 else 0)
    base, ext = os.path.splitext(path)
    # ffmpeg lee «%» como marca de numeración en el patrón de salida, así que un
    # archivo llamado «Directo 100% en vivo.mp4» rompería el muxer de segmentos.
    # En ese caso se parte trozo a trozo, que no necesita patrón.
    is_video = detect_type(path) == "VIDEO" and "%" not in base
    outs: list[str] = []

    if progress:
        progress(f"Partiendo en {n_parts} trozos de {minutes:g} min...", 0.0)

    if is_video:
        # -f segment corta en keyframes sin recodificar y sin dejar huecos ni
        # solapes. -reset_timestamps hace que cada trozo empiece en 0:00.
        pattern = f"{base}_parte%02d{ext}"
        _run([
            "ffmpeg", "-y", "-v", "error", "-i", path,
            "-c", "copy", "-map", "0",
            "-f", "segment", "-segment_time", f"{seg:g}",
            "-reset_timestamps", "1", "-segment_start_number", "1",
            "-movflags", "+faststart", pattern,
        ])
        # ffmpeg numera solo: se recogen los que existan de verdad.
        i = 1
        while True:
            p = f"{base}_parte{i:02d}{ext}"
            if not os.path.exists(p):
                break
            outs.append(p)
            i += 1
    else:
        # Audio (y el caso raro del video con «%» en el nombre): trozo a trozo,
        # sin patrón de numeración. En PCM el corte es exacto al sample.
        for i in range(n_parts):
            out = f"{base}_parte{i + 1:02d}{ext}"
            args = ["ffmpeg", "-y", "-v", "error",
                    "-ss", f"{i * seg:g}", "-i", path]
            if i < n_parts - 1:
                args += ["-t", f"{seg:g}"]
            args += ["-c", "copy", out]
            _run(args)
            outs.append(out)
            if progress:
                progress(f"Trozo {i + 1} de {n_parts}...", (i + 1) / n_parts)

    if not outs:
        return [path]

    # Ya están los trozos: el archivo entero sobra.
    try:
        os.remove(path)
    except OSError:
        pass

    if progress:
        progress(f"Partido en {len(outs)} archivos.", 1.0)
    return outs
