"""
Ajustes de MixCut: separar, quitar o reemplazar las pistas de un video.
"""

from dataclasses import dataclass


@dataclass
class MixCutConfig:
    # --- Archivos ---
    input_file: str = ""      # video de entrada
    audio_file: str = ""      # audio nuevo (solo en modo "replace")
    output_file: str = ""     # si está vacío, el engine genera la ruta

    # --- Modo ---
    # "split"   → separa: deja el video sin audio + el audio en un archivo aparte
    # "mute"    → quita el audio del video (queda mudo)
    # "replace" → pone un audio nuevo al video, sincronizado desde el segundo 0
    mode: str = "split"

    # --- Sincronía (modo "replace") ---
    # Desfase en segundos del audio nuevo respecto al video.
    # Positivo = el audio entra más tarde; negativo = entra antes.
    audio_offset: str = "0"
    # Ajustar la duración del resultado a la pista más corta. Evita colas de
    # video sin sonido (o de audio sin imagen) cuando no duran exactamente igual.
    match_shortest: bool = True

    # --- Exportación ---
    export_quality: str = "original"   # original | 720p | 1080p | 2k | 4k
    video_codec: str = "libx264"
    video_crf: str = "20"
    video_preset: str = "fast"
    audio_bitrate: str = "320k"
    audio_sample_rate: str = "48000"

    # Formato del audio extraído en modo "split":
    # "wav24" = WAV 24-bit (máxima calidad, para editar) · "mp3" · "aac"
    split_audio_format: str = "wav24"
