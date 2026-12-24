"""
Ajustes de PicCut: tamaño, modo de encuadre y calidad del lote de imágenes.
"""

from dataclasses import dataclass


@dataclass
class PicCutConfig:
    # --- Carpetas ---
    input_dir: str = ""
    output_dir: str = ""  # vacío → se crea <entrada>/PicCut_<ancho>x<alto>

    # --- Modo de redimensionado ---
    # "scale_crop" → escala proporcional hasta cubrir + recorte central (Paint.NET:
    #                cambiar tamaño + tamaño del lienzo)
    # "canvas"     → SOLO lienzo: la imagen no se escala; se recorta el centro si es
    #                mayor, o se centra sobre un fondo si es menor
    resize_mode: str = "scale_crop"

    # --- Tamaño final ---
    width: str = "1280"
    height: str = "720"

    # --- Ampliar sin pixelar ---
    # Cuando la imagen es MÁS PEQUEÑA que el tamaño pedido, se amplía por pasos
    # de 2× con limpieza previa y un solo enfoque final, en vez de un único
    # remuestreo. Encendido por defecto: nadie quiere una ampliación pixelada, y
    # cuando la imagen se reduce (el caso normal) esta opción ni se toca.
    smooth_upscale: bool = True

    # --- Mejora mágica ---
    # Escalado por pasos LANCZOS con enfoque + autocontraste + nitidez + color.
    # Al ampliar evita el desenfoque típico; en fotos apagadas mejora la calidad.
    magic: bool = False

    # --- Fondo del lienzo (modo "canvas" cuando el lienzo es mayor que la imagen) ---
    # Color hex (#000000 negro, #ffffff blanco...). En PNG con transparencia el
    # fondo queda transparente.
    canvas_bg: str = "#000000"

    # --- Calidad de guardado para JPG/WebP (1-100) ---
    quality: str = "95"

    # --- Buscar también dentro de subcarpetas ---
    recursive: bool = True
