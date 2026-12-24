"""
Ajustes de PythoCut: duración objetivo y fundidos del loop.
"""

from dataclasses import dataclass


@dataclass
class PythoCutConfig:
    # --- Archivo ---
    input_file: str = ""
    output_file: str = ""  # si está vacío, el engine genera la ruta automáticamente

    # Duración objetivo en segundos.
    # El modo se auto-detecta: mayor que el original → extender; menor → acortar.
    target_duration: float = 3600.0

    # Fundido de entrada/salida en segundos.
    # 0 = el inicio y el final quedan EXACTAMENTE como en el original.
    fade_in: float = 0.0
    fade_out: float = 0.0

    # Crossfade en los puntos de loop (segundos) — 0.15 da transiciones suaves.
    # Solo se aplica en las uniones internas del loop, nunca al inicio/final.
    crossfade: float = 0.15
