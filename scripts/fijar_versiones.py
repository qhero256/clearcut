#!/usr/bin/env python3
"""
Rehace AutoSuite/requirements/*.txt (versiones y sumas SHA-256) a partir de los .in.

    python3 scripts/fijar_versiones.py

Necesita `uv` en el PATH. Sirve para los tres sistemas a la vez. A cada módulo
opcional le quita lo que ya trae la base (o el motor de IA): se instalan sin
dependencias, así que nada repetido ni en otra versión.
"""

import re
import subprocess
import sys
from pathlib import Path

DIR = Path(__file__).resolve().parent.parent / "AutoSuite/requirements"
TITULOS = {
    "base": "Lo que ClearCut necesita para abrir.",
    "ia": "Motor de IA (procesador).",
    "ia-nvidia": "Motor de IA para tarjetas NVIDIA (CUDA 12: vale desde la serie GTX 900).",
    "ia-windows": "Motor de IA para cualquier tarjeta gráfica en Windows (DirectML).",
    "subtitulos": "Subtítulos automáticos (Whisper).",
}


def compila(n: str) -> list[str]:
    r = subprocess.run(["uv", "pip", "compile", "--universal", "--python-version", "3.12", "--generate-hashes",
                        "--no-header", "--no-annotate", "--quiet", "--python", sys.executable, f"{n}.in"], cwd=DIR, capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"{n}: {r.stderr}")
    return re.split(r"\n(?=[a-zA-Z])", r.stdout.strip())


def nombre(b: str) -> str:
    return re.match(r"[\w.-]+", b)[0].lower()


base, ia = {nombre(b) for b in compila("base")}, {nombre(b) for b in compila("ia")}
for n, titulo in TITULOS.items():
    fuera = set() if n == "base" else base | (ia if n == "subtitulos" else set())
    quedan = [b for b in compila(n) if nombre(b) not in fuera and "sys_platform == 'emscripten'" not in b]
    (DIR / f"{n}.txt").write_text(f"# {titulo}\n# Versiones y sumas fijadas; se rehace con scripts/fijar_versiones.py\n"
                                  + "\n".join(quedan) + "\n", encoding="utf-8")
    print(n, len(quedan))
