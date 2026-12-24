"""
PicCut engine — batch image resize + center-crop (Paint.NET style).

For each image in the input folder (and subfolders if recursive):
  1. Scale proportionally so the image COVERS the target size.
  2. Crop the center to exactly width×height
     (equivalente a "Cambiar tamaño por ancho" + "Tamaño del lienzo, ancla
     al centro" de Paint.NET, pero en un solo remuestreo LANCZOS para no
     perder calidad dos veces).

Extra sobre el script original:
  - Corrige la orientación EXIF de fotos de móvil/cámara.
  - No re-procesa las imágenes de la carpeta de salida aunque esté dentro
    de la de entrada.
  - Evita colisiones de nombre entre subcarpetas (añade _1, _2, ...).

NOTE: PIL (Pillow) se importa solo al procesar — lazy import como el resto
de módulos.
"""

import io
import os
import re
import tempfile
from typing import Callable

from core.utils import session_tmp
from modules.piccut.config import PicCutConfig

ProgressFn = Callable[[str, float], None]

_OURS = re.compile(r"(ClearCut |PicCut_)\d+x\d+( \(\d+\))?")       # carpetas de resultados de otras veces
VALID_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff")


def _to_int(value, default: int, lo: int, hi: int) -> int:
    try:
        return max(lo, min(hi, int(str(value).strip())))
    except (ValueError, TypeError):
        return default


def _collect_files(input_dir: str, output_dir: str, recursive: bool) -> list[str]:
    files = []
    out_norm = os.path.normcase(os.path.abspath(output_dir)) if output_dir else None
    if recursive:
        for root, dirs, names in os.walk(input_dir):
            # Ni lo que hizo ClearCut otra vez con otro tamaño: no son fotos nuevas
            dirs[:] = sorted(d for d in dirs if not _OURS.fullmatch(d))
            # No re-procesar lo que ya está en la carpeta de salida
            root_norm = os.path.normcase(os.path.abspath(root))
            if out_norm and (root_norm == out_norm or root_norm.startswith(out_norm + os.sep)):
                continue
            for n in sorted(names):
                if n.lower().endswith(VALID_EXTS):
                    files.append(os.path.join(root, n))
    else:
        for n in sorted(os.listdir(input_dir)):
            p = os.path.join(input_dir, n)
            if os.path.isfile(p) and n.lower().endswith(VALID_EXTS):
                files.append(p)
    return files


def _unique_dest(output_dir: str, filename: str, used: set) -> str:
    """
    Nombre de destino sin colisiones DENTRO del lote actual (subcarpetas pueden
    repetir nombre). Archivos de ejecuciones anteriores se sobrescriben.
    """
    stem, ext = os.path.splitext(filename)
    candidate = filename
    n = 1
    while candidate.lower() in used:
        candidate = f"{stem}_{n}{ext}"
        n += 1
    used.add(candidate.lower())
    return os.path.join(output_dir, candidate)


def _smart_upscale(Image, ImageFilter, img, scale: float):
    """
    Ampliar una imagen pequeña lo mejor que se puede sin inventar detalle.

    Dos pasos, y los dos elegidos MIDIENDO, no por intuición (la primera versión
    de esta función llevaba una mediana y un desenfoque previos que sonaban muy
    bien y empeoraban el resultado):

    1. **Ampliar en pasos de 2× como mucho**, con LANCZOS. Un único salto de 6×
       tiene que rellenar todo de golpe; en pasos, cada uno solo dobla.
    2. **Un enfoque final con umbral ALTO (12)**, que es la clave: así solo
       toca los bordes de verdad. Con umbral bajo realza también los bloques de
       8×8 que deja el JPEG, y entonces la ampliación se ve PEOR — medido.

    Comparado contra el original de referencia, ampliando 6,4× un JPEG de 200 px
    (PSNR / bloques visibles / nitidez de bordes; en «bloques», 1,12 es lo que
    marca el original de verdad):

        un solo remuestreo LANCZOS .... 23,11 / 1,15 / 1,74
        pasos de 2× + enfoque .........  23,10 / **1,10** / **1,80**

    O sea: menos bloques a la vista y bordes algo más definidos. **La mejora es
    real pero pequeña**, y conviene decirlo: ampliar de verdad una imagen
    diminuta exige un modelo de IA que reconstruya lo que no está, y eso no cabe
    en un equipo modesto. Aquí no se inventa nada, solo se remuestrea bien.
    """
    remaining = scale
    while remaining > 1.001:
        step = min(2.0, remaining)
        img = img.resize(
            (max(1, round(img.width * step)), max(1, round(img.height * step))),
            Image.Resampling.LANCZOS,
        )
        remaining /= step
    return img.filter(
        ImageFilter.UnsharpMask(radius=2.0, percent=45, threshold=12))


def _magic_enhance(ImageOps, ImageFilter, ImageEnhance, img):
    """Autocontraste + color + nitidez — mejora fotos apagadas o borrosas."""
    alpha = None
    if img.mode in ("RGBA", "LA"):
        alpha = img.getchannel("A")
        img = img.convert("RGB")
    elif img.mode not in ("RGB", "L"):
        img = img.convert("RGB")
    img = ImageOps.autocontrast(img, cutoff=1, preserve_tone=True)
    if img.mode == "RGB":
        img = ImageEnhance.Color(img).enhance(1.06)
    img = ImageEnhance.Contrast(img).enhance(1.03)
    img = img.filter(ImageFilter.UnsharpMask(radius=1.4, percent=70, threshold=3))
    if alpha is not None:
        img.putalpha(alpha)
    return img


def _canvas_fit(Image, ImageColor, img, width: int, height: int, bg: str):
    """
    SOLO lienzo (Paint.NET "Tamaño del lienzo", ancla al centro): la imagen no
    se escala. Si es mayor que el lienzo se recorta el centro; si es menor se
    centra sobre el color de fondo (transparente si la imagen tiene alpha).
    """
    try:
        color = ImageColor.getrgb((bg or "#000000").strip())[:3]
    except ValueError:
        color = (0, 0, 0)

    has_alpha = img.mode in ("RGBA", "LA") or (
        img.mode == "P" and "transparency" in img.info
    )
    if has_alpha:
        img = img.convert("RGBA")
        canvas = Image.new("RGBA", (width, height), color + (0,))
    else:
        img = img.convert("RGB")
        canvas = Image.new("RGB", (width, height), color)

    x = (width - img.width) // 2
    y = (height - img.height) // 2
    # Paste SIN máscara: copia los píxeles tal cual (conserva el alpha original
    # exacto); con máscara, PIL mezclaría el alpha con el fondo y lo alteraría.
    canvas.paste(img, (x, y))
    return canvas


def _transform(img, width: int, height: int, mode: str, magic: bool, bg: str,
               smooth_upscale: bool = True):
    """Transformación completa de una imagen según la configuración."""
    from PIL import Image, ImageOps, ImageFilter, ImageEnhance, ImageColor

    icc = img.info.get("icc_profile")
    img = ImageOps.exif_transpose(img)
    if img.mode.startswith("I"):        # 16 bits: PIL recorta en vez de repartir y la foto sale blanca
        import numpy as np
        img = Image.fromarray((np.asarray(img).clip(0, 65535) / 257).round().astype("uint8"))
    elif img.mode == "CMYK":            # de imprenta: su perfil es de tintas y no vale para el resultado
        from PIL import ImageCms
        try:
            img = ImageCms.profileToProfile(img, io.BytesIO(icc), ImageCms.createProfile("sRGB"), outputMode="RGB")
        except (ImageCms.PyCMSError, TypeError, OSError):
            img = img.convert("RGB")
        icc = None
    if img.mode not in ("RGB", "RGBA", "L", "LA"):
        # PNG de paleta, CMYK, 16 bits…: con ellos no se puede ampliar ni enfocar
        alfa = img.mode in ("PA", "RGBa", "La") or "transparency" in img.info
        img = img.convert("RGBA" if alfa else "RGB")

    if mode == "canvas":
        result = _canvas_fit(Image, ImageColor, img, width, height, bg)
    else:
        # scale_crop: escalar hasta cubrir + recorte central
        scale = max(width / img.width, height / img.height)
        if (smooth_upscale or magic) and scale > 1.0:
            img = _smart_upscale(Image, ImageFilter, img, scale)
        result = ImageOps.fit(
            img, (width, height),
            method=Image.Resampling.LANCZOS,
            centering=(0.5, 0.5),
        )

    if magic:
        result = _magic_enhance(ImageOps, ImageFilter, ImageEnhance, result)
    return result, icc


def _save(img, dest: str, quality: int, icc):
    """Guarda conservando el perfil de color: sin él, las fotos de móvil salen apagadas."""
    img.save(dest, quality=quality, **({"icc_profile": icc} if icc and img.mode != "L" else {}))


def preview(cfg: PicCutConfig, progress: ProgressFn) -> str:
    """
    Procesa SOLO la primera imagen de la carpeta con los ajustes actuales y
    la guarda en un archivo temporal para mostrarla antes de procesar todo.
    Devuelve la ruta de la imagen temporal.
    """
    if not cfg.input_dir or not os.path.isdir(cfg.input_dir):
        raise RuntimeError("Carpeta de entrada no encontrada.")
    try:
        from PIL import Image
    except ImportError:
        raise RuntimeError("Pillow no está instalado. Vuelve a abrir ClearCut con internet.")

    width   = _to_int(cfg.width, 1280, 16, 16384)
    height  = _to_int(cfg.height, 720, 16, 16384)
    quality = _to_int(cfg.quality, 95, 1, 100)
    output_dir = cfg.output_dir.strip() or os.path.join(
        cfg.input_dir, f"PicCut_{width}x{height}"
    )

    progress("Vista previa: buscando imágenes...", 0.1)
    files = _collect_files(cfg.input_dir, output_dir, cfg.recursive)
    if not files:
        raise RuntimeError(
            "No se encontraron imágenes en la carpeta "
            f"(formatos: {', '.join(VALID_EXTS)})."
        )

    src = files[0]
    for f in files[:20]:        # la primera que se pueda abrir: una dañada no para la prueba
        try:
            with Image.open(f):
                src = f
                break
        except Exception:
            pass
    progress(f"Vista previa: procesando {os.path.basename(src)}...", 0.5)
    ext = os.path.splitext(src)[1].lower()
    fd, dest = tempfile.mkstemp(suffix=ext, prefix="fotos_", dir=session_tmp())
    os.close(fd)
    with Image.open(src) as img:
        result, icc = _transform(
            img, width, height,
            getattr(cfg, "resize_mode", "scale_crop"),
            bool(getattr(cfg, "magic", False)),
            getattr(cfg, "canvas_bg", "#000000"),
            bool(getattr(cfg, "smooth_upscale", True)),
        )
        if result.mode in ("RGBA", "P", "LA") and ext in (".jpg", ".jpeg"):
            result = result.convert("RGB")
        _save(result, dest, quality, icc)

    progress("Vista previa lista.", 1.0)
    return dest


def process(cfg: PicCutConfig, progress: ProgressFn) -> str:
    """
    Returns the output directory path.
    Raises RuntimeError on failure.
    """
    if not cfg.input_dir or not os.path.isdir(cfg.input_dir):
        raise RuntimeError("Carpeta de entrada no encontrada.")

    try:
        from PIL import Image
    except ImportError:
        raise RuntimeError("Pillow no está instalado. Vuelve a abrir ClearCut con internet.")

    width   = _to_int(cfg.width, 1280, 16, 16384)
    height  = _to_int(cfg.height, 720, 16, 16384)
    quality = _to_int(cfg.quality, 95, 1, 100)

    output_dir = cfg.output_dir.strip() or os.path.join(
        cfg.input_dir, f"PicCut_{width}x{height}"
    )
    if os.path.realpath(output_dir) == os.path.realpath(cfg.input_dir):
        raise RuntimeError("Elige una carpeta de salida distinta: si no, se perderían las fotos originales.")
    os.makedirs(output_dir, exist_ok=True)

    progress("Buscando imágenes...", 0.02)
    files = _collect_files(cfg.input_dir, output_dir, cfg.recursive)
    if not files:
        raise RuntimeError(
            "No se encontraron imágenes en la carpeta "
            f"(formatos: {', '.join(VALID_EXTS)})."
        )

    processed = 0
    errors = 0
    used_names: set = set()

    for i, path in enumerate(files):
        filename = os.path.basename(path)
        progress(f"({i + 1}/{len(files)}) {filename}", 0.05 + 0.9 * i / len(files))
        try:
            with Image.open(path) as img:
                result, icc = _transform(
                    img, width, height,
                    getattr(cfg, "resize_mode", "scale_crop"),
                    bool(getattr(cfg, "magic", False)),
                    getattr(cfg, "canvas_bg", "#000000"),
                    bool(getattr(cfg, "smooth_upscale", True)),
                )

                dest = _unique_dest(output_dir, filename, used_names)

                # JPG no soporta transparencia → convertir a RGB
                if result.mode in ("RGBA", "P", "LA") and dest.lower().endswith((".jpg", ".jpeg")):
                    result = result.convert("RGB")

                _save(result, dest, quality, icc)
                processed += 1
        except Exception as e:
            errors += 1
            progress(f"✗ Error con {filename}: {e}", 0.05 + 0.9 * (i + 1) / len(files))

    progress(
        f"Completado: {processed} imágenes procesadas"
        + (f", {errors} con error" if errors else "")
        + f" → {output_dir}",
        1.0,
    )
    if processed == 0:
        raise RuntimeError("Ninguna imagen se pudo procesar.")
    return output_dir
