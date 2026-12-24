"""
Primer arranque: deja listo el entorno propio y relanza la app con él.

Solo usa la biblioteca estándar, porque corre antes de que haya nada instalado.
Los paquetes van con versión y suma fijadas (`requirements/base.txt`) a la
carpeta de datos del usuario, nunca al Python del sistema ni a la del programa.
"""

import contextlib
import hashlib
import importlib.util
import os
import platform
import queue
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path

from core import paths, shortcut
from core.i18n import t

ROOT = Path(__file__).resolve().parents[1]
REQ = ROOT / "requirements" / "base.txt"
NEED = ("PySide6", "av", "numpy", "PIL", "soundfile", "sounddevice", "imageio_ffmpeg", "certifi")
PYTHON = ((3, 12), (3, 14))         # lo que admiten los paquetes fijados
BROKEN = "roto"                     # en la marca: pip cree que está todo, así que se reinstala a la fuerza


def _mark() -> Path:
    return paths.venv_dir() / ".clearcut"


def _sum() -> str:
    return hashlib.sha256(REQ.read_bytes()).hexdigest()


def _inside() -> bool:
    """¿Corremos ya con el entorno de ClearCut?"""
    return Path(sys.prefix).resolve() == paths.venv_dir().resolve()


def ready() -> bool:
    if not all(importlib.util.find_spec(m) for m in NEED):
        return False
    if not _inside():
        return True                 # un entorno montado a mano por quien desarrolla
    try:
        return _mark().read_text(encoding="ascii") == _sum()
    except OSError:
        return False


def python(windowed: bool = False) -> Path:
    """El Python del entorno de ClearCut."""
    if sys.platform == "win32":
        return paths.venv_dir() / "Scripts" / ("pythonw.exe" if windowed else "python.exe")
    return paths.venv_dir() / "bin" / "python"


@contextlib.contextmanager
def _turn():
    """Una sola copia instala a la vez: dos escribiendo en la misma carpeta la dejan rota. Da False si ya hay otra."""
    with open(paths.data_dir() / "instalando.lock", "a") as f:
        try:
            if sys.platform == "win32":
                import msvcrt
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (BlockingIOError, PermissionError):
            yield False
            return
        except OSError:             # un disco que no sabe de candados
            pass
        yield True                  # al cerrar el archivo se suelta


def relaunch(args: list[str]) -> int:
    """Instala lo que falte y sigue con el Python bueno. Devuelve el código de salida."""
    vuelta = int(os.environ.get("CLEARCUT_RELAUNCHED") or 0)
    if vuelta > 1:                  # una para entrar en el entorno y otra para repararlo; nunca en bucle
        _tell(t("ClearCut no se pudo preparar"),
              t("La instalación no quedó completa. Vuelve a abrir ClearCut con internet."))
        return 1
    try:
        with _turn() as mio:
            if not mio:
                _tell(t("ClearCut ya se está preparando"), t("Espera un momento: se abrirá sola cuando termine."), "showinfo")
                return 0
            if not _inside() and not (python().exists() and paths.runs(str(python()), "-c", "pass")):
                _create()
            importlib.invalidate_caches()
            if _inside() and _done() and not ready():       # dice que está todo y falta algo
                _mark().write_text(BROKEN, encoding="ascii")
            if not _done():
                _Window(_install).run()
    except Exception as e:          # noqa: BLE001 — aquí no hay nadie más que pueda contarlo
        _tell(t("ClearCut no se pudo preparar"), str(e))
        return 1
    return _again(args, vuelta + 1)


def _again(args: list[str], vuelta: int, wait: bool = True) -> int:
    env = {**os.environ, "CLEARCUT_RELAUNCHED": str(vuelta)}
    cmd = [str(python(windowed=True)), str(ROOT / "main.py"), *args]
    if sys.platform == "win32":     # execv en Windows deja la consola suelta
        return subprocess.call(cmd, env=env) if wait else subprocess.Popen(cmd, env=env) and 0
    os.execve(cmd[0], cmd, env)
    return 1


def damaged(e: Exception, args: list[str]) -> int:
    """
    Los paquetes están, pero alguno no carga (un archivo borrado por un antivirus, un disco con fallos).
    Se reinstalan solos una vez por versión; si ni así, se cuenta qué pasa en vez de cerrarse en silencio.
    """
    m = re.search(r"(lib[\w.+-]+\.so[\w.]*): cannot open", str(e))
    if m and not re.search(r"-[0-9a-f]{8,}\.|Qt6|pyside6|shiboken6", m[1]):      # es del sistema, no de los paquetes
        return no_screen(m[1])
    sello = paths.venv_dir() / ".reparado"
    if _inside() and not (sello.exists() and sello.read_text(encoding="ascii") == _sum()):
        try:
            sello.write_text(_sum(), encoding="ascii")
            _mark().write_text(BROKEN, encoding="ascii")
            return _again(args, 0, False)       # sin esperarlo: Windows no deja reemplazar lo que este proceso ya cargó
        except OSError:
            pass
    _tell(t("ClearCut no puede abrir su ventana"), t("Una de sus piezas no carga: {e}").format(e=str(e)[:400]))
    return 1


def _done() -> bool:
    try:
        return _mark().read_text(encoding="ascii") == _sum()
    except OSError:
        return False


def _create() -> None:
    lo, hi = PYTHON
    if not lo <= sys.version_info[:2] <= hi:
        raise RuntimeError(t("Abre ClearCut con su lanzador (ClearCut.sh, ClearCut.bat o ClearCut.command): "
                             "él descarga el Python que hace falta."))
    dst = paths.venv_dir()
    if dst.exists():                # a medias o roto: es nuestro y se rehace entero
        shutil.rmtree(dst)
    r = subprocess.run([sys.executable, "-m", "venv", str(dst)], capture_output=True, encoding="utf-8", errors="replace",
                       creationflags=paths.NO_WINDOW)
    if r.returncode:
        shutil.rmtree(dst, ignore_errors=True)
        raise RuntimeError(t("Abre ClearCut con su lanzador (ClearCut.sh, ClearCut.bat o ClearCut.command): "
                             "él descarga el Python que hace falta."))


def _too_old() -> str:
    """Lo mínimo que piden los paquetes fijados. Sin este aviso, pip solo dice que no encuentra la versión."""
    if sys.platform == "darwin":
        return "" if int(platform.mac_ver()[0].split(".")[0] or 14) >= 14 else t("Hace falta macOS 14 o posterior.")
    if sys.platform == "win32":
        return "" if sys.getwindowsversion().build >= 17763 else t("Hace falta Windows 10 (1809) o posterior.")
    n, v = platform.libc_ver()
    pide = (2, 39) if platform.machine() == "aarch64" else (2, 34)
    if n == "glibc" and tuple(int(x) for x in v.split(".")[:2]) >= pide:
        return ""
    return t("Hace falta un Linux más nuevo: Ubuntu 22.04, Debian 12, Fedora 35 o posterior.")


def _install(progress) -> None:
    if viejo := _too_old():
        raise RuntimeError(t("Este sistema es demasiado antiguo para ClearCut.") + " " + viejo)
    libre = shutil.disk_usage(paths.data_dir()).free
    if libre < 1.5e9:
        raise RuntimeError(t("Hacen falta 1,5 GB libres en el disco y quedan {n} GB.").format(n=f"{libre / 1e9:.1f}"))
    broken = _mark().exists() and _mark().read_text(encoding="ascii", errors="replace") == BROKEN
    total = sum(1 for li in REQ.read_text(encoding="utf-8").splitlines() if li[:1].isalnum())
    p = subprocess.Popen(
        [str(python()), "-m", "pip", "install", "--require-hashes", "--only-binary=:all:", "--no-cache-dir",
         "--disable-pip-version-check", "--no-input", *(["--force-reinstall"] if broken else []), "-r", str(REQ)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", errors="replace",
        creationflags=paths.NO_WINDOW)
    cola, n = [], 0
    for li in p.stdout:
        li = li.strip()
        cola = [*cola[-5:], li]
        if li.startswith(("Collecting", "Requirement already")):
            n += 1
            progress(t("Descargando componentes ({n} de {m})…").format(n=min(n, total), m=total), .9 * min(1, n / total))
        elif li.startswith("Installing"):
            progress(t("Instalando…"), .93)
    if p.wait():
        raise RuntimeError(t("No se pudieron descargar los componentes. Revisa la conexión a internet y vuelve a "
                             "abrir ClearCut.") + "\n\n" + "\n".join(cola[-3:])[:600])
    _mark().write_text(_sum(), encoding="ascii")
    importlib.invalidate_caches()           # lo recién instalado aún no lo ve este proceso
    shortcut.create()
    progress(t("Listo"), 1.0)


def no_screen(lib: str) -> int:
    _tell(t("ClearCut no puede abrir su ventana"),
          t("A tu Linux le falta una pieza: {n}. Instálala desde tu gestor de programas y vuelve a abrir ClearCut.").format(n=lib))
    return 1


def _tell(title: str, text: str, kind: str = "showerror") -> None:
    if sys.stderr:                  # con pythonw no hay consola
        print(f"\n{title}\n{text}\n", file=sys.stderr, flush=True)
    try:
        import tkinter
        from tkinter import messagebox
        r = tkinter.Tk()
        r.withdraw()
        getattr(messagebox, kind)(title, text)
        r.destroy()
    except Exception:               # noqa: BLE001 — sin pantalla o sin tkinter queda lo escrito arriba
        pass


class _Window:
    """Ventanita con barra mientras se instala; sin tkinter, lo mismo en texto."""

    def __init__(self, work):
        self.work, self.q, self.error = work, queue.Queue(), None

    def _go(self):
        try:
            self.work(lambda m, p: self.q.put((m, p)))
        except BaseException as e:  # noqa: BLE001 — se vuelve a lanzar en el hilo principal
            self.error = e
        self.q.put(None)

    def run(self):
        h = threading.Thread(target=self._go, daemon=True)
        try:
            import tkinter as tk
            from tkinter import ttk
            r = tk.Tk()
        except Exception:           # noqa: BLE001
            h.start()
            while (x := self.q.get()) is not None:
                print(f"  {x[1] * 100:3.0f} %  {x[0]}", flush=True)
        else:
            r.title("ClearCut")
            r.configure(bg="#0c0f14", padx=34, pady=26)
            r.resizable(False, False)
            tk.Label(r, text=t("Preparando ClearCut"), bg="#0c0f14", fg="#eaeff6",
                     font=("TkDefaultFont", 16, "bold")).pack(anchor="w")
            tk.Label(r, text=t("Solo pasa la primera vez: son unos 300 MB. Puedes seguir con otra cosa."),
                     bg="#0c0f14", fg="#95a2b5").pack(anchor="w", pady=(4, 16))
            b = ttk.Progressbar(r, length=460, maximum=1.0)
            b.pack()
            m = tk.Label(r, text=t("Empezando…"), bg="#0c0f14", fg="#95a2b5")
            m.pack(anchor="w", pady=(10, 0))
            tk.Label(r, text="Qhero · qhero.net", bg="#0c0f14", fg="#5d6a7d").pack(anchor="e", pady=(12, 0))
            r.protocol("WM_DELETE_WINDOW", lambda: None if h.is_alive() else r.destroy())

            def mira():
                try:
                    while True:
                        x = self.q.get_nowait()
                        if x is None:
                            return r.destroy()
                        m.config(text=x[0])
                        b.config(value=x[1])
                except queue.Empty:
                    r.after(120, mira)
            h.start()
            mira()
            r.mainloop()
        h.join()
        if self.error:
            raise self.error
