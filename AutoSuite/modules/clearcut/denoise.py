"""
Limpieza de voz con IA (DeepFilterNet 3) mediante el programa oficial
`deep-filter`: el mismo modelo que la biblioteca de Python, sin torch (varios
GB menos) y con el mismo resultado en Windows, macOS y Linux.
"""

import os
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed

from core import components
from core.paths import NO_WINDOW

SR = 48000          # DeepFilterNet solo trabaja a 48 kHz
CHUNK = 60 * SR
CTX = SR            # 1 s de contexto: el modelo «entra en calor» fuera de lo que se conserva


def clean_file(src: str, dst: str, atten: float | None = None, progress=None,
               start: float = 0.0, end: float = 1.0) -> None:
    """Limpia `src` (cualquier formato que lea ffmpeg) y escribe `dst` en WAV de 48 kHz."""
    import numpy as np
    import soundfile as sf

    def avisa(msg, p):
        if progress:
            progress(msg, start + (end - start) * p)

    exe = components.deep_filter(lambda m, p: avisa(m, 0.1 * p))
    with tempfile.TemporaryDirectory(prefix="clearcut_ia_") as tmp:
        base = os.path.join(tmp, "todo.wav")
        r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", src, "-vn", "-ar", str(SR),
                            "-c:a", "pcm_f32le", "-rf64", "auto", base],
                           capture_output=True, encoding="utf-8", errors="replace", creationflags=NO_WINDOW)
        if r.returncode:
            raise RuntimeError(f"ffmpeg no pudo leer el audio:\n{r.stderr[-500:]}")
        with sf.SoundFile(base) as f:
            total, canales = f.frames, f.channels
        if not total:
            raise RuntimeError("El archivo no tiene sonido que limpiar.")

        cmd = [exe, "-D"]
        if atten is not None and 0 < atten < 100:
            cmd += ["-a", f"{atten:g}"]

        def bloque(i: int):
            a, b = i * CHUNK, min((i + 1) * CHUNK, total)
            izq, der = min(CTX, a), min(CTX, total - b)
            x, _ = sf.read(base, start=a - izq, stop=b + der, dtype="float32", always_2d=True)
            ent = os.path.join(tmp, f"b{i}.wav")
            sal = os.path.join(tmp, f"s{i}")
            sf.write(ent, x, SR, subtype="PCM_16")
            p = subprocess.run([*cmd, "-o", sal, ent], capture_output=True, encoding="utf-8", errors="replace",
                               creationflags=NO_WINDOW)
            os.unlink(ent)
            if p.returncode:
                raise RuntimeError(f"La IA de voz falló:\n{(p.stderr or p.stdout)[-500:]}")
            y, _ = sf.read(os.path.join(sal, f"b{i}.wav"), dtype="float32", always_2d=True)
            os.unlink(os.path.join(sal, f"b{i}.wav"))
            y = y[izq:izq + b - a]
            if len(y) < b - a:
                y = np.pad(y, ((0, b - a - len(y)), (0, 0)))
            return i, y

        # Cada proceso usa un núcleo. Se escribe en orden y sin juntar todo en memoria.
        n = (total + CHUNK - 1) // CHUNK
        a_la_vez = max(1, min(6, (os.cpu_count() or 2) // 2))
        with sf.SoundFile(dst, "w", SR, canales, subtype="FLOAT", format="RF64") as out, \
                ThreadPoolExecutor(a_la_vez) as ex:
            siguiente, listos, hechos = 0, {}, 0
            pendientes = iter(range(n))
            vivos = {ex.submit(bloque, i) for _, i in zip(range(a_la_vez), pendientes)}
            while vivos:
                fut = next(as_completed(vivos))
                vivos.discard(fut)
                i, y = fut.result()
                listos[i] = y
                hechos += 1
                while siguiente in listos:
                    out.write(listos.pop(siguiente))
                    siguiente += 1
                nuevo = next(pendientes, None)
                if nuevo is not None:
                    vivos.add(ex.submit(bloque, nuevo))
                avisa(f"IA: limpiando audio ({hechos * 100 // n}%)", 0.1 + 0.9 * hechos / n)
