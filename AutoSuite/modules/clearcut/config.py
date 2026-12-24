"""
Ajustes de ClearCut y sus presets. Los valores por defecto SON el preset
«Voz natural»; los comentarios explican por qué no deben volver a los de v3.40.
"""

from dataclasses import dataclass


@dataclass
class ClearCutConfig:
    # --- Archivo ---
    input_file: str = ""
    output_file: str = ""  # si está vacío, el engine genera la ruta automáticamente

    # --- Modo de operación ---
    # "full"       → IA + EQ + compresión + loudness + gate + cortes de silencio
    # "audio_only" → IA + EQ + compresión + loudness + gate  (SIN cortar silencios)
    # "cuts_only"  → solo corta silencios, el audio no se toca
    mode: str = "full"

    # --- IA & Limpieza inicial ---
    # DeepFilterNet es con diferencia el paso más lento de la cadena. Se puede
    # apagar y dejar la limpieza a ReaFIR, que es numpy puro y va rapidísimo.
    enable_ai: bool = True
    highpass_freq: str = "115"
    # Máxima reducción de ruido de la IA en dB. 100 = sin límite (agresivo).
    # 40–50 conserva mejor los inicios de palabra tras un silencio.
    df_atten_lim: str = "45"

    # --- ReaFIR (reducción de ruido espectral, sin IA) ---
    # Aprende el ruido de fondo de la grabación y lo resta. Es el ReaFIR de
    # REAPER / la reducción de ruido de Audacity, pero con recursión
    # decision-directed para que NO suene a robot. Ver modules/clearcut/reafir.py.
    # Va después de la IA: la IA quita lo grueso y ReaFIR pule el ruido de sala,
    # el siseo y los susurros que quedan.
    enable_reafir: bool = False
    reafir_reduction_db: str = "18"   # cuánto se baja el ruido (12 suave · 30 fuerte)
    reafir_sensitivity: str = "1.5"   # sobre-sustracción (1.0 suave · 2.5 agresiva)

    # --- ReaComp (compresor tipo REAPER) ---
    # Compresor clásico con los mismos mandos que el ReaComp de REAPER.
    # APAGADO por defecto: la cadena ya comprime con `compand`. Actívalo si
    # prefieres los mandos de siempre (umbral/ratio/ataque/release).
    enable_reacomp: bool = False
    reacomp_threshold: str = "-18"    # dB — por encima de esto empieza a comprimir
    reacomp_ratio: str = "3"          # 3:1 típico de voz
    reacomp_attack: str = "10"        # ms
    reacomp_release: str = "150"      # ms
    reacomp_knee: str = "3"           # dB — codo suave
    reacomp_makeup: str = "0"         # dB de recuperación de volumen

    # --- Quita-respiraciones (breath control) ---
    # Detecta los respiros/resollos entre frases y los BAJA (no los borra) para
    # que la voz suene natural. Análisis de señal, sin IA pesada. ON por defecto.
    # Complementa a ReaFIR: ReaFIR quita el ruido CONTINUO, esto las
    # inhalaciones FUERTES entre frases, que ninguna resta espectral elimina.
    remove_breaths: bool = True
    breath_atten_db: str = "20"   # cuántos dB se bajan los respiros (12–24 típico)

    # --- Ecualización ---
    eq_box_freq: str = "350"
    eq_box_gain: str = "-6"
    eq_box_width: str = "1.5"

    eq_mud_freq: str = "250"
    eq_mud_gain: str = "-3"
    eq_mud_width: str = "1.0"

    eq_air_freq: str = "12000"
    eq_air_gain: str = "3"

    # --- Dinámica ---
    # Sub Boost OFF por defecto: un micrófono cercano ya tiene graves
    # de sobra; activarlo enturbia. Actívalo para
    # voces muy delgadas o música.
    enable_subboost: bool = False
    deesser_intensity: str = "0.3"
    # Curva entrada/salida en dB. La curva v3.40 (-40/-25) subía +15 dB las
    # partes bajas y amplificaba respiraciones y ruido de sala.
    compand_points: str = "-80/-80 -50/-42 -30/-24 0/-6"

    # --- Volumen & Silencio ---
    loudness_i: str = "-16"
    loudness_tp: str = "-1.5"
    # -35dB cortaba los inicios suaves de palabra (quedan a -38..-45 dB tras
    # normalizar a -16 LUFS). -48dB solo elimina ruido de sala real.
    gate_threshold: str = "-48"
    gate_release: str = "250"

    # --- Exportación video ---
    video_codec: str = "libx264"
    video_crf: str = "20"
    video_fps: str = "30"
    video_preset: str = "fast"
    # Resolución de salida: "original" | "720p" | "1080p" | "2k" | "4k".
    # NUNCA agranda: si el video es menor que el objetivo se deja como está
    # (agrandar no añade detalle, solo peso). "original" = sin recodificar
    # el video cuando es posible → mucho más rápido.
    export_quality: str = "original"

    # --- Exportación audio ---
    audio_bitrate: str = "320k"
    audio_sample_rate: str = "48000"

    # --- Auto-Editor ---
    cut_margin: str = "0.4s"
    # % del volumen máximo bajo el cual se considera silencio. Es un punto
    # de partida: `cutter.py` lo ajusta al ruido real del archivo.
    cut_threshold: str = "4"

    # --- Partir la exportación ---
    # Minutos por trozo. 0 = un solo archivo entero. Un video de 30 min con
    # split_minutes="15" sale en dos archivos _parte01 y _parte02.
    split_minutes: str = "0"

    # --- Salida extra ---
    # Además del video procesado, guardar el audio solo en WAV de alta calidad
    # (24-bit), sincronizado con el video, para editarlo aparte (p. ej. pasarlo
    # por Adobe Podcast). Solo aplica a entradas de video.
    save_audio_copy: bool = False


# ---------------------------------------------------------------------------
# Presets seleccionables en la UI.
# Solo contienen los campos de tratamiento de audio/cortes; archivo, modo y
# exportación no cambian al aplicar un preset.
# ---------------------------------------------------------------------------

PRESET_NATURAL = {
    # Valores por defecto de ClearCutConfig — v3.40 con las correcciones de
    # gate/compresor/IA que evitan cortar inicios de palabra y el sonido áspero.
    "highpass_freq": "115",
    "df_atten_lim": "45",
    "eq_box_freq": "350",
    "eq_box_gain": "-6",
    "eq_box_width": "1.5",
    "eq_mud_freq": "250",
    "eq_mud_gain": "-3",
    "eq_mud_width": "1.0",
    "eq_air_freq": "12000",
    "eq_air_gain": "3",
    "enable_subboost": False,
    "deesser_intensity": "0.3",
    "compand_points": "-80/-80 -50/-42 -30/-24 0/-6",
    "loudness_i": "-16",
    "loudness_tp": "-1.5",
    "gate_threshold": "-48",
    "gate_release": "250",
    "cut_margin": "0.4s",
    "cut_threshold": "4",
}

PRESET_LEGACY_V340 = {
    # Réplica exacta del notebook Legacy/Qhero ClearCut v3.40.ipynb.
    # AVISO: el gate a -35 dB puede cortar los inicios de palabra tras un
    # silencio, y la curva -40/-25 amplifica respiraciones.
    "highpass_freq": "115",
    "df_atten_lim": "100",
    "eq_box_freq": "350",
    "eq_box_gain": "-12",
    "eq_box_width": "1.5",
    "eq_mud_freq": "250",
    "eq_mud_gain": "-4",
    "eq_mud_width": "1.0",
    "eq_air_freq": "12000",
    "eq_air_gain": "6",
    "enable_subboost": True,
    "deesser_intensity": "0.4",
    "compand_points": "-90/-90 -40/-25 -20/-9 0/-3",
    "loudness_i": "-16",
    "loudness_tp": "-1.5",
    "gate_threshold": "-35",
    "gate_release": "100",
    "cut_margin": "0.3s",
    "cut_threshold": "4",
}

PRESETS = {
    "Voz natural (recomendado)": PRESET_NATURAL,
    "Más fuerte (versión anterior)": PRESET_LEGACY_V340,
}
