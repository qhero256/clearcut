"""
Piezas que se descargan aparte: la voz con IA y los módulos potentes.

Cada descarga va por https, con tamaño y suma SHA-256 fijados aquí, y un
programa solo se da por bueno si además arranca. Sin interfaz: `progress(msg, 0-1)`.
"""

import hashlib
import http.client
import os
import platform
import shutil
import ssl
import stat
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

from core import paths

_DF = "https://github.com/Rikorose/DeepFilterNet/releases/download/v0.5.6/deep-filter-0.5.6-"
_DEEP_FILTER = {
    ("linux", "x86_64"): ("x86_64-unknown-linux-musl", 36417296,
        "70775e251eee44c0f2451a1e833326cf8bcbbe304d3e7cd12851e6fce72ef7da"),
    ("linux", "arm64"): ("aarch64-unknown-linux-gnu", 39238496,
        "14e02a1c0028f3ca0bdf83b62b3336e56ba0556894ef295a95e8573f06557166"),
    ("darwin", "x86_64"): ("x86_64-apple-darwin", 29933512,
        "d3be84003acb7c23e738ad7f70a158ec779a8d233a82e7fa3e717d112eb5b50f"),
    ("darwin", "arm64"): ("aarch64-apple-darwin", 27877081,
        "4601e7f4e4c03e59a4c5b5000216ef3add3e808799cfccd95e14e83ea4611081"),
    ("win32", "x86_64"): ("x86_64-pc-windows-msvc.exe", 26912256,
        "75e11fa16445f560cb6b021521ddb89e89270d13b83089705d98776f58fd7915"),
}


def machine() -> str:
    m = platform.machine().lower()
    return "arm64" if m in ("arm64", "aarch64") else "x86_64" if m in ("amd64", "x86_64") else m


def _offline() -> RuntimeError:
    return RuntimeError("No se pudo descargar. Revisa la conexión a internet y vuelve a intentarlo.")


class _SoloHttps(urllib.request.HTTPRedirectHandler):
    """Un servidor no puede desviar la descarga a http sin cifrar."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urllib.parse.urlsplit(newurl).scheme != "https":
            raise RuntimeError("Descarga rechazada: redirige a una dirección sin cifrar.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _ssl_context():
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


def download(url: str, dest: Path, size: int, sha256: str, progress=None, label: str = "") -> Path:
    """Descarga `url` en `dest` y solo lo deja ahí si tamaño y suma coinciden."""
    if urllib.parse.urlsplit(url).scheme != "https":
        raise RuntimeError("Solo se descarga por https.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".descarga-", dir=dest.parent)
    abridor = urllib.request.build_opener(_SoloHttps, urllib.request.HTTPSHandler(context=_ssl_context()))
    suma, hecho = hashlib.sha256(), 0
    try:
        with os.fdopen(fd, "wb") as f, abridor.open(
                urllib.request.Request(url, headers={"User-Agent": "ClearCut"}), timeout=30) as r:
            while trozo := r.read(1 << 18):
                hecho += len(trozo)
                if hecho > size:
                    break
                suma.update(trozo)
                f.write(trozo)
                if progress:
                    progress(f"{label}: {hecho / 1e6:.0f} de {size / 1e6:.0f} MB", hecho / size)
        if hecho != size or suma.hexdigest() != sha256:
            raise RuntimeError("La descarga no coincide con la original y se ha descartado. "
                               "Inténtalo de nuevo.")
        os.replace(tmp, dest)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"No se pudo descargar: la página respondió con el error {e.code}. Inténtalo más tarde.") from e
    except (urllib.error.URLError, TimeoutError, ConnectionError, ssl.SSLError, http.client.HTTPException) as e:
        raise _offline() from e
    except OSError as e:
        raise RuntimeError(f"No se pudo guardar la descarga: {e.strerror or e}") from e
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return dest


def sweep() -> None:
    """
    Borra las descargas a medias (hasta 1,6 GB): cancelar mata el proceso y no le da tiempo a recogerlas.
    Solo cuando nada está descargando.
    """
    for base in (paths.data_dir() / n for n in ("bin", "models", "packs")):
        for p in [*base.glob(".descarga-*"), *base.glob("*/.descarga-*"), *base.glob(".nuevo-*"), *base.glob("nuevo-*")]:
            if p.is_dir() and not p.is_symlink():
                shutil.rmtree(p, ignore_errors=True)
            else:
                p.unlink(missing_ok=True)


def deep_filter(progress=None, install: bool = True) -> str | None:
    """Ruta del limpiador de voz con IA; lo descarga la primera vez."""
    dst = paths.bin_dir() / paths.exe("deep-filter")
    if dst.exists():
        return str(dst)
    if not install:
        return None
    # En un Windows con ARM vale el programa de 64 bits normal: el sistema lo traduce.
    clave = (sys.platform, "x86_64" if sys.platform == "win32" else machine())
    if clave not in _DEEP_FILTER:
        raise RuntimeError("La limpieza de voz con IA no existe para este tipo de procesador. "
                           "Apágala y usa «Limpieza rápida, sin IA».")
    suf, size, sha = _DEEP_FILTER[clave]
    tmp = dst.with_name("nuevo-" + dst.name)
    download(_DF + suf, tmp, size, sha, progress, "Limpiador de voz con IA")
    tmp.chmod(tmp.stat().st_mode | stat.S_IXUSR)
    if not paths.runs(str(tmp), "--version"):
        tmp.unlink(missing_ok=True)
        raise RuntimeError("El limpiador de voz con IA no arranca en este equipo.")
    os.replace(tmp, dst)
    return str(dst)


def pip_install(requirements: list[str], progress=None, label: str = "", extra: list[str] = ()) -> None:
    """Instala paquetes en el entorno de la app. Solo ruedas ya compiladas."""
    if sys.prefix == sys.base_prefix:
        raise RuntimeError("Abre ClearCut con su lanzador para poder instalar módulos.")
    if progress:
        progress(f"{label}: descargando…", 0.05)
    cmd = [sys.executable, "-m", "pip", "install", "--no-cache-dir", "--only-binary=:all:",
           "--disable-pip-version-check", "--no-input", *extra, *requirements]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", errors="replace", creationflags=paths.NO_WINDOW)
    cola, n, red = [], 0, False
    for linea in p.stdout:
        cola = (cola + [linea.strip()])[-6:]
        red = red or "Retrying (" in linea or "ConnectionError" in linea or "Max retries" in linea
        if linea.startswith(("Collecting", "Downloading", "Installing")):
            n += 1
            if progress:
                progress(f"{label}: {linea.strip()[:70]}", min(0.95, 0.05 + n * 0.02))
    if p.wait():
        if red:         # sin internet pip dice que «no existe» el paquete
            raise _offline()
        raise RuntimeError("No se pudo instalar:\n" + "\n".join(cola))


def unzip(src: Path, dest: Path) -> None:
    """Extrae un zip sin dejar que ningún nombre se salga de `dest`."""
    raiz = dest.resolve()
    with zipfile.ZipFile(src) as z:
        for i in z.infolist():
            if not (raiz / i.filename).resolve().is_relative_to(raiz):
                raise RuntimeError("El zip trae rutas peligrosas y se ha descartado.")
        z.extractall(dest)
