"""
Acceso directo de ClearCut en el menú de aplicaciones de cada sistema.

Se crea al instalar, para no volver a buscar la carpeta del programa, y se quita
al desinstalar. Las rutas se escriben con las reglas de cada formato: valen con
espacios, tildes, comillas o «%».
"""

import contextlib
import os
import plistlib
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from core import about, paths, settings
from core.i18n import every, t

ROOT = Path(__file__).resolve().parents[2]      # donde están los lanzadores
ICON = ROOT / "AutoSuite" / "assets" / "icon.png"


def place() -> Path:
    if sys.platform == "win32":
        return Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/ClearCut.lnk"
    if sys.platform == "darwin":
        return Path.home() / "Applications" / "ClearCut.app"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "applications" / "clearcut.desktop"


def exists() -> bool:
    return place().exists()


def _quote(s: str) -> str:
    """Un argumento de `Exec=` (norma Desktop Entry de freedesktop)."""
    s = re.sub(r'(["`$\\])', r"\\\1", s).replace("\\", "\\\\")
    return '"' + s.replace("%", "%%") + '"'


def _linux(dst: Path) -> None:
    dice = every("Edita, limpia la voz, corta silencios y publica. Todo en uno.")       # el menú elige el suyo, aunque la app esté en otro
    dst.write_text("\n".join([
        "[Desktop Entry]", "Type=Application", "Version=1.0", f"Name={about.NAME}",
        "Comment=" + dice["en"], *(f"Comment[{k}]={v}" for k, v in dice.items()),
        f"Exec=/bin/bash {_quote(str(ROOT / 'ClearCut.sh'))} %F",
        "Icon=" + str(ICON).replace("\\", "\\\\"), "Terminal=false", "Categories=AudioVideo;Video;AudioVideoEditing;",
        "StartupWMClass=clearcut", ""]), encoding="utf-8")
    dst.chmod(0o755)


def _mac(dst: Path) -> None:
    dentro = dst / "Contents"
    (dentro / "MacOS").mkdir(parents=True, exist_ok=True)
    (dentro / "Resources").mkdir(exist_ok=True)
    from PIL import Image
    Image.open(ICON).resize((1024, 1024)).save(dentro / "Resources" / "icon.icns")
    guion = dentro / "MacOS" / "ClearCut"
    guion.write_text(f"#!/bin/bash\nexec /bin/bash {shlex.quote(str(ROOT / 'ClearCut.sh'))}\n", encoding="utf-8")
    guion.chmod(0o755)
    (dentro / "Info.plist").write_bytes(plistlib.dumps({
        "CFBundleName": about.NAME, "CFBundleExecutable": "ClearCut", "CFBundleIdentifier": "net.qhero.clearcut",
        "CFBundleVersion": about.VERSION, "CFBundleShortVersionString": about.VERSION, "CFBundlePackageType": "APPL",
        "CFBundleIconFile": "icon", "NSHighResolutionCapable": True,
        "NSMicrophoneUsageDescription": t("Para grabar tu voz en el editor.")}))


def _windows(dst: Path) -> None:
    from PIL import Image
    ico = paths.bin_dir() / "clearcut.ico"
    Image.open(ICON).save(ico, sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
    # Las rutas viajan como variables: dentro de la orden no hay nada que escapar.
    env = {**os.environ, "CC_LNK": str(dst), "CC_EXE": str(paths.venv_dir() / "Scripts" / "pythonw.exe"),
           "CC_MAIN": str(ROOT / "AutoSuite" / "main.py"), "CC_DIR": str(ROOT / "AutoSuite"), "CC_ICO": str(ico)}
    orden = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:CC_LNK);$s.TargetPath=$env:CC_EXE;"
             "$s.Arguments='\"'+$env:CC_MAIN+'\"';$s.WorkingDirectory=$env:CC_DIR;$s.IconLocation=$env:CC_ICO;$s.Save()")
    ps = os.path.join(os.environ["SystemRoot"], "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    subprocess.run([ps, "-NoProfile", "-NonInteractive", "-Command", orden], env=env, check=True, timeout=60,
                   stdin=subprocess.DEVNULL, capture_output=True, creationflags=paths.NO_WINDOW)


def create() -> bool:
    dst = place()
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
        {"win32": _windows, "darwin": _mac}.get(sys.platform, _linux)(dst)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        return False
    settings.set("shortcut", str(ROOT))
    return True


def remove() -> None:
    dst = place()
    if dst.is_dir():
        shutil.rmtree(dst, ignore_errors=True)
    else:
        dst.unlink(missing_ok=True)
    if sys.platform != "win32":
        with contextlib.suppress(OSError):      # solo si se queda vacía: antes de ClearCut no estaba
            dst.parent.rmdir()
    settings.set("shortcut", "")


def refresh() -> None:
    """Si se movió la carpeta del programa, el acceso directo la sigue."""
    if settings.get("shortcut") not in (None, "", str(ROOT)) and exists():
        create()
