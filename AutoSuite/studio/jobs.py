"""
Cola de trabajos largos: uno a la vez, cada uno en su propio proceso.

`Jobs.run()` lanza una tarea de `studio/worker.py`. Lo que esta escribe nace en
una carpeta oculta junto al destino y solo pasa a su sitio cuando termina bien:
cancelar o fallar nunca deja un archivo a medias ni estropea uno que ya existía.
"""

import contextlib
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, Signal

from core import components, settings
from core.i18n import t, tp
from core.paths import NO_WINDOW

MAIN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "main.py")
# La ventana corre con pythonw (sin consola); el trabajo, con el Python que sí escribe sus avisos.
PYTHON = sys.executable[:-5] + ".exe" if sys.executable.lower().endswith("pythonw.exe") else sys.executable


def same(a: str, b: str) -> bool:
    if not a or not b:
        return False
    try:
        return os.path.samefile(a, b)
    except OSError:
        return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def free_name(path: str, taken=()) -> str:
    """La misma ruta, o «nombre (2)» si ya está ocupada (o la tiene pedida otro trabajo de `taken`)."""
    base, ext = os.path.splitext(path)
    n = 2
    while os.path.exists(path) or any(same(path, x) for x in taken):
        path, n = f"{base} ({n}){ext}", n + 1
    return path


def move(a: str, b: str) -> str:
    """Lleva `a` a su sitio. Si `b` está abierto en otro programa (Windows no deja pisarlo), se guarda al lado."""
    try:
        os.replace(a, b)
    except PermissionError:
        b = free_name(b)
        os.replace(a, b)
    return b


def sweep():
    """Borra las carpetas de trabajo que dejó un cierre brusco. Solo con la app recién abierta: aún no hay trabajos."""
    for d in settings.get("work_dirs", []):
        if os.path.basename(str(d)).startswith((".clearcut-", "clearcut_trabajo_")):
            shutil.rmtree(d, ignore_errors=True)
    if settings.get("work_dirs"):
        settings.set("work_dirs", [])
    with contextlib.suppress(OSError):
        components.sweep()


class Job(QObject):
    progress = Signal(str, float)
    done = Signal(object)
    failed = Signal(str)
    ended = Signal(bool)            # siempre, también al cancelar; True si salió bien

    def __init__(self, task: str, args: dict, title: str, out: str = ""):
        super().__init__()
        self.task, self.args, self.title, self.out = task, dict(args), title, out
        self.message, self.p, self.started = "", 0.0, 0.0
        self.cancelled = self.over = False
        self.proc = self.dir = self.near = None
        self._rest, self._result, self._error = b"", None, ""

    @property
    def left(self) -> float | None:
        """Segundos que faltan, o None si aún no se puede saber."""
        pasado = time.monotonic() - self.started if self.started else 0
        return pasado / self.p * (1 - self.p) if self.p > .03 and pasado > 4 else None

    def start(self):
        self.started = time.monotonic()
        try:
            self.dir = tempfile.mkdtemp(prefix="clearcut_trabajo_")
            args = self.args
            if self.out:
                destino = os.path.dirname(os.path.abspath(self.out))
                os.makedirs(destino, exist_ok=True)
                self.near = tempfile.mkdtemp(prefix=".clearcut-", dir=destino)
                args = {**args, "out": os.path.join(self.near, os.path.basename(self.out))}
            settings.set("work_dirs", [d for d in (self.near, self.dir) if d])
            encargo = os.path.join(self.dir, "encargo.json")
            with open(encargo, "w", encoding="utf-8") as f:
                json.dump({"task": self.task, "args": args}, f)
        except OSError as e:
            self._error = t("No se puede escribir en esa carpeta: {e}").format(e=e.strerror or e)
            return self._finish()
        p = self.proc = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        for k in ("TMPDIR", "TEMP", "TMP"):
            env.insert(k, self.dir)
        env.insert("PYTHONIOENCODING", "utf-8")
        env.insert("PYTHONDONTWRITEBYTECODE", "1")
        p.setProcessEnvironment(env)
        if os.name != "nt":         # grupo propio: al cancelar caen también sus ffmpeg
            u = QProcess.UnixProcessParameters()
            u.flags = QProcess.UnixProcessFlag.CreateNewSession
            p.setUnixProcessParameters(u)
        p.readyReadStandardOutput.connect(self._read)
        p.finished.connect(lambda *_: self._finish())
        p.errorOccurred.connect(self._oops)
        p.setStandardErrorFile(os.path.join(self.dir, "error.txt"))
        p.start(PYTHON, [MAIN, "--trabajo", encargo])

    def _oops(self, e):
        if e == QProcess.ProcessError.FailedToStart:
            self._error = t("No se pudo arrancar el proceso.")
            self._finish()

    def _read(self):
        self._rest += bytes(self.proc.readAllStandardOutput())
        *lineas, self._rest = self._rest.split(b"\n")
        for li in lineas:
            try:
                d = json.loads(li)
            except ValueError:
                continue
            if "done" in d:
                self._result = (d["done"],)
            elif "error" in d:
                self._error = tp(d["error"])
            else:
                self.message, self.p = tp(d["m"]), max(0.0, min(1.0, d["p"]))
                self.progress.emit(self.message, self.p)

    def cancel(self):
        self.cancelled = True
        if self.over:
            return
        if self.proc is None or self.proc.state() == QProcess.ProcessState.NotRunning:
            return self._finish()
        pid = self.proc.processId()
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True,
                           creationflags=NO_WINDOW)
        else:
            try:
                os.killpg(pid, signal.SIGKILL)
            except OSError:
                self.proc.kill()

    def _place(self, x):
        """Lleva a su sitio lo producido y traduce las rutas del resultado."""
        nuevas = {}
        for n in sorted(os.listdir(self.near)):
            a, b = os.path.join(self.near, n), os.path.join(os.path.dirname(os.path.abspath(self.out)), n)
            if n == os.path.basename(self.out):     # el nombre elegido puede reemplazar; sus acompañantes, nunca
                nuevas[a] = move(a, b)
            elif not n.startswith("."):
                nuevas[a] = move(a, free_name(b))

        def cambia(v):
            if isinstance(v, str):
                return nuevas.get(v, v)
            if isinstance(v, list):
                return [cambia(i) for i in v]
            return {k: cambia(i) for k, i in v.items()} if isinstance(v, dict) else v
        return cambia(x)

    def _finish(self):
        if self.over:
            return
        if self.proc is not None:
            self._read()
        self.over = True
        bien, valor = False, None
        if not self.cancelled and self._result and not self._error:
            try:
                valor = self._place(self._result[0]) if self.near else self._result[0]
                bien = True
            except OSError as e:
                self._error = t("No se pudo guardar el resultado: {e}").format(e=e.strerror or e)
        if not (bien or self.cancelled or self._error):
            self._error = t("El proceso se cerró de golpe. Suele ser falta de memoria: cierra otros "
                            "programas o baja el nivel de potencia.")
        for d in (self.near, self.dir):
            if d:
                shutil.rmtree(d, ignore_errors=True)
        settings.set("work_dirs", [])
        if bien:
            self.p = 1.0
            self.done.emit(valor)
        elif not self.cancelled:
            self.failed.emit(self._error)
        self.ended.emit(bien)


class Jobs(QObject):
    changed = Signal()              # entró, salió o empezó un trabajo
    progress = Signal(str, float)   # del que está en marcha
    trouble = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.queue: list[Job] = []

    @property
    def now(self) -> Job | None:
        return self.queue[0] if self.queue else None

    def run(self, task: str, args: dict, title: str, done=None, failed=None, out: str = "",
            inputs=()) -> Job | None:
        if out and any(same(out, i) for i in inputs):
            self.trouble.emit(t("Elige otro nombre: no se puede escribir encima del original."))
            return None
        pedidos = [j.out for j in self.queue if j.out]
        if out and any(same(out, x) for x in pedidos):
            out = free_name(out, pedidos)
        j = Job(task, args, title, out)
        if done:
            j.done.connect(done)
        j.failed.connect(failed or self.trouble.emit)
        j.progress.connect(self.progress)
        j.ended.connect(lambda _: self._next(j))
        self.queue.append(j)
        self.changed.emit()
        if len(self.queue) == 1:
            QTimer.singleShot(0, self._begin)
        return j

    def _begin(self):
        if self.queue and not self.queue[0].started:
            self.queue[0].start()

    def _next(self, j: Job):
        if j in self.queue:
            self.queue.remove(j)
        if j.cancelled and not self.queue:
            with contextlib.suppress(OSError):
                components.sweep()
        j.deleteLater()
        self.changed.emit()
        QTimer.singleShot(0, self._begin)

    def cancel(self, j: Job | None = None):
        j = j or self.now
        if j:
            j.cancel()

    def close(self):
        """Al cerrar la app: nada se queda corriendo por detrás."""
        for j in reversed(self.queue[:]):
            j.cancel()
            if j.proc is not None:
                j.proc.waitForFinished(3000)
