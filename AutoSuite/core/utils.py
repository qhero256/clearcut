"""
Utilidades compartidas: tipo de archivo, metadatos, calidad de exportación y
lanzar procesos sin abrir consolas en Windows.
"""

import os
import platform
import shutil
import subprocess

from core.paths import setup_path

setup_path()

VIDEO_EXTS = {
    ".mp4", ".mkv", ".mov", ".avi", ".webm", ".flv", ".wmv",
    ".m4v", ".mts", ".m2ts", ".ts", ".3gp", ".mpeg", ".mpg",
    ".vob", ".ogv",
}
AUDIO_EXTS = {
    ".mp3", ".wav", ".aac", ".flac", ".m4a", ".ogg", ".wma",
    ".opus", ".alac", ".aiff", ".pcm", ".amr",
}

# Windows-only flag to hide console windows; safe to use as 0 on other platforms
CREATE_NO_WINDOW = 0x08000000 if platform.system() == "Windows" else 0


def detect_type(path: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    if ext in VIDEO_EXTS:
        return "VIDEO"
    if ext in AUDIO_EXTS:
        return "AUDIO"
    return "UNKNOWN"


def probe(path: str) -> dict:
    """
    Datos del archivo leídos con PyAV (así no hace falta el programa ffprobe).
    Claves: duration, video, audio, width, height, fps, color. Lanza si no se puede leer.
    """
    import av
    with av.open(path) as c:
        v = next((s for s in c.streams.video if not s.disposition & 0x400), None)  # 0x400 = carátula
        d = {"duration": float(c.duration or 0) / 1e6, "video": v is not None,
             "audio": bool(c.streams.audio), "width": 0, "height": 0, "fps": 0.0, "color": {}}
        if not d["duration"]:
            d["duration"] = max((float(s.duration * s.time_base) for s in c.streams
                                 if s.duration and s.time_base), default=0.0)
        if v is not None:
            cc = v.codec_context
            d.update(width=cc.width, height=cc.height,
                     fps=float(v.average_rate or v.base_rate or 0),
                     color={"-color_range": int(cc.color_range or 0),
                            "-color_primaries": int(cc.color_primaries or 0),
                            "-color_trc": int(cc.color_trc or 0),
                            "-colorspace": int(cc.colorspace or 0)})
        return d


def get_metadata(path: str) -> tuple[float, str]:
    """Returns (duration_seconds, size_str)."""
    try:
        return probe(path)["duration"], f"{os.path.getsize(path) / 1048576:.1f} MB"
    except Exception:
        return 0.0, "? MB"


def fmt_duration(seconds: float) -> str:
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    if h:
        return f"{h}h {m:02d}m {s:02d}s"
    return f"{m}m {s:02d}s"


def run_cmd(args: list, **kwargs):
    """Run a subprocess, hiding console window on Windows."""
    kwargs.setdefault("creationflags", CREATE_NO_WINDOW)
    proc = subprocess.run(args, capture_output=True, encoding="utf-8", errors="replace", **kwargs)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr or proc.stdout)
    return proc


# ---------------------------------------------------------------------------
# Calidad / resolución de exportación (compartido por ClearCut y MixCut)
# ---------------------------------------------------------------------------

# clave interna → (etiqueta, altura objetivo). None = tal cual el original.
QUALITY_PRESETS: dict[str, tuple[str, int | None]] = {
    "original": ("Igual que el original", None),
    "720p":     ("720p  (HD)",            720),
    "1080p":    ("1080p (Full HD)",       1080),
    "2k":       ("2K    (1440p)",         1440),
    "4k":       ("4K    (2160p)",         2160),
}


def quality_height(quality: str) -> int | None:
    """Altura objetivo de un preset de calidad, o None si es 'original'."""
    entry = QUALITY_PRESETS.get((quality or "original").strip().lower())
    return entry[1] if entry else None


def scale_filter(quality: str) -> str | None:
    """
    Filtro ffmpeg para bajar a la altura objetivo SIN agrandar nunca
    (si el video ya es menor, se queda igual) y manteniendo la proporción.
    -2 fuerza dimensiones pares, que es lo que exige H.264.
    """
    h = quality_height(quality)
    if not h:
        return None
    # min(ih,H): nunca escala hacia arriba. La coma va escapada dentro de min().
    return f"scale=-2:'min(ih,{h})':flags=lanczos"


# La muestra 0 es el instante 0 del archivo, aunque el sonido empiece más tarde que la imagen o tenga
# huecos. Sin esto, al sacarlo a un WAV todo se adelanta y ya no casa con el video.
FROM_ZERO = "aresample=async=1:first_pts=0"

_IN_MP4 = {"h264", "hevc", "av1", "vp9", "mpeg4", "mpeg2video", "mpeg1video", "mjpeg"}


def fits(src: str, dst: str) -> bool:
    """¿Cabe el video de `src` sin recodificar en `dst`? Los de WebM, WMV o FLV viejos no entran en un MP4."""
    if not dst.lower().endswith((".mp4", ".m4v")):
        return True
    import av
    with av.open(src) as c:
        return next(s for s in c.streams.video if not s.disposition & 0x400).codec_context.name in _IN_MP4


def video_encode_args(codec: str, preset: str, crf: str, quality: str,
                      fps: str | None = None, src: str = "", dst: str = "") -> list:
    """
    Argumentos de video para ffmpeg. Si la calidad es 'original' devuelve
    copia de stream (-c:v copy): instantáneo y sin pérdida de generación.
    Con `src` y `dst`, solo copia si el video cabe en ese formato.
    """
    sf = scale_filter(quality)
    if sf is None and (not src or fits(src, dst)):
        return ["-c:v", "copy"]
    args = ["-c:v", codec or "libx264", *(["-vf", sf] if sf else ["-pix_fmt", "yuv420p"])]
    if preset:
        args += ["-preset", preset]
    if crf:
        args += ["-crf", str(crf)]
    if fps:
        args += ["-r", str(fps)]
    return args


def open_file(path: str):
    """Open a file with the system default application (player, viewer...)."""
    system = platform.system()
    if system == "Windows":
        os.startfile(path)  # type: ignore[attr-defined]
        return
    if system == "Darwin":
        subprocess.Popen(["open", path])
        return
    # Linux: xdg-open es lo normal, pero no está en todas las instalaciones
    # (mínimas, servidores con escritorio ligero). Se prueban las alternativas
    # que traen GNOME y KDE antes de rendirse.
    for opener in ("xdg-open", "gio", "gnome-open", "kde-open"):
        exe = shutil.which(opener)
        if not exe:
            continue
        args = [exe, "open", path] if opener == "gio" else [exe, path]
        subprocess.Popen(args)
        return
    raise RuntimeError(
        "No se encontró con qué abrir el archivo (falta xdg-open). "
        f"Ábrelo a mano: {path}")


def open_folder(path: str):
    """Abre la carpeta de `path` y, donde el sistema lo permite, deja el archivo señalado."""
    path = os.path.abspath(path)
    system = platform.system()
    if system == "Windows" and os.path.isfile(path):
        # explorer quiere «/select,ruta» como UN argumento con las comillas solo en la ruta
        subprocess.Popen(f'"{os.environ["SystemRoot"]}\\explorer.exe" /select,"{path}"')
    elif system == "Darwin" and os.path.isfile(path):
        subprocess.Popen(["open", "-R", path])
    else:
        open_file(path if os.path.isdir(path) else os.path.dirname(path))


def decimal_point() -> None:
    """
    Qt activa el idioma del sistema y en español los decimales pasan a llevar
    coma: ffmpeg deja de entender «4.27» y lee mal las tablas de color.
    """
    import locale
    locale.setlocale(locale.LC_NUMERIC, "C")


_session = None


def session_tmp() -> str:
    """Carpeta temporal privada de esta sesión; se borra sola al cerrar."""
    global _session
    if _session is None:
        import tempfile
        _session = tempfile.TemporaryDirectory(prefix="clearcut_", ignore_cleanup_errors=True)
    return _session.name
