"""Grabar la voz mientras se ve el video."""

import contextlib
import os
import shutil
import subprocess
import sys
import threading
import time

from PySide6.QtCore import Qt, QTimer

from core.i18n import t
from studio.forms import Dialog, choose
from studio.stage import Meter
from studio.style import C, Combo, box, btn, clock, col, label, row

SR = 48000


class _Pipe:
    """En Linux graba con lo que trae el sistema: no hace falta instalar PortAudio."""

    CMDS = (["parec", "--raw", "--format=float32le", f"--rate={SR}", "--channels=1", "--latency-msec=60", "--client-name=ClearCut"],
            ["pw-record", "--format=f32", f"--rate={SR}", "--channels=1", "-"],
            ["arecord", "-q", "-t", "raw", "-f", "FLOAT_LE", "-r", str(SR), "-c", "1"])

    def __init__(self, fn):
        cmd = next((c for c in self.CMDS if shutil.which(c[0])), None)
        if not cmd:
            raise RuntimeError(t("No hay programa para grabar (parec, pw-record o arecord)."))
        self.fn, self.p = fn, subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.th = threading.Thread(target=self._lee, daemon=True)

    def _lee(self):
        import numpy as np
        while len(b := self.p.stdout.read(4 * 960)) == 4 * 960:
            self.fn(np.frombuffer(b, "f4").reshape(-1, 1), 960, None, None)

    def start(self):
        self.th.start()

    def stop(self):
        self.p.terminate()

    def close(self):
        try:
            self.p.wait(3)
        except subprocess.TimeoutExpired:       # el micrófono se desconectó y no atiende
            self.p.kill()
        self.th.join(3)

    @property
    def active(self) -> bool:
        return self.p.poll() is None and self.th.is_alive()     # sin sitio en el disco muere el hilo, no el programa


def inputs() -> dict:
    """Micrófonos: {número: nombre}. "" = el del sistema."""
    r = {"": t("El del sistema")}
    if sys.platform.startswith("linux"):
        return r        # se elige en los ajustes de sonido del sistema
    try:
        import sounddevice as sd
        api = sd.query_devices(kind="input")["hostapi"]
        for i, d in enumerate(sd.query_devices()):
            if d["max_input_channels"] > 0 and d["hostapi"] == api:
                r[str(i)] = d["name"]
    except Exception:
        pass
    return r


class Recorder(Dialog):
    """`path` y `at` (segundo del proyecto) quedan listos si se acepta."""

    def __init__(self, parent, doc, player, out: str):
        self.time = label(clock(0), "h1")
        self.time.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.msg = label(t("Ponte auriculares para que el micrófono no recoja el sonido del video."), "soft", True)
        self.mics = Combo(inputs())
        self.mics.setAccessibleName(t("Micrófono"))
        self.meter = Meter()
        super().__init__(parent, t("Grabar mi voz"), "", box(col(
            row(label(t("Micrófono")), None, (self.mics, 1)), self.time, self.meter, self.msg, gap=12)), 420)
        self.doc, self.player, self.out, self.path, self.at = doc, player, out, "", doc.t
        self.stream = self.file = None
        self.peak, self.count, self.frames, self.lock = 0.0, 0, 0, threading.Lock()
        self.b_no = self.button(t("Cancelar"))
        self.b = btn(t("Grabar"), "mic", self.toggle, "accent")
        self.foot.addWidget(self.b)
        self.tick = QTimer(self, interval=60, timeout=self._tick)
        self.wait = QTimer(self, interval=1000, timeout=self._count)

    def toggle(self):
        if self.stream:
            self.end()
        elif self.wait.isActive():
            self.wait.stop()
            self._idle()
        else:
            self.count = 3
            self.time.setText("3")
            self.b.setText(t("Parar"))
            self.wait.start()

    def _idle(self):
        self.b.setText(t("Grabar"))
        self.time.setText(clock(0))

    def _count(self):
        self.count -= 1
        self.time.setText(str(self.count))
        if self.count <= 0:
            self.wait.stop()
            self.start()

    def start(self):
        try:
            import soundfile as sf
            self.file = sf.SoundFile(self.out, "w", SR, 1, "PCM_24")
            if sys.platform.startswith("linux"):
                self.stream = _Pipe(self._data)
            else:
                import sounddevice as sd
                mic = self.mics.get()
                self.stream = sd.InputStream(SR, channels=1, dtype="float32", device=int(mic) if mic else None, callback=self._data)
            self.at = self.doc.t
            if self.doc.project.duration > self.at + .1:
                self.player.play()
            self.stream.start()
        except Exception as e:
            self.stop(False)
            return self._failed(str(e))
        self.mics.setEnabled(False)
        self.born = time.monotonic()
        self.tick.start()

    def _failed(self, why: str = ""):
        self._idle()
        self.mics.setEnabled(True)
        self.msg.setText((t("No se pudo usar el micrófono. Revisa que esté conectado y que el sistema dé permiso.") + f"\n{why}"[:200]).strip())
        self.msg.setStyleSheet(f"color:{C.bad};")
        self.layout().activate()        # el aviso es más largo que el texto de antes: la ventana crece
        self.resize(self.width(), max(self.height(), self.layout().totalHeightForWidth(self.width())))

    def end(self):
        """Fin de la toma. Si no llegó nada del micrófono se dice, en vez de dejar un clip vacío."""
        n = self.frames
        self.stop()
        if self.path:
            self.accept()
        elif n:             # un toque sin querer
            self._idle()
            self.mics.setEnabled(True)
        else:
            self._failed()

    def _data(self, x, n, _, __):      # hilo del sonido
        with self.lock:
            if self.file:
                self.file.write(x)
                self.frames += n
                self.peak = max(self.peak, float(abs(x).max()))

    def _tick(self):
        with self.lock:
            p, self.peak = self.peak, 0.0
        self.meter.push(p, p)
        self.time.setText(clock(self.frames / SR))
        if not self.stream.active or not self.frames and time.monotonic() - self.born > 4:      # se desconectó o no da señal
            if self.frames > SR // 5:
                self.doc.notice.emit(t("La grabación se paró sola: se desconectó el micrófono o no queda sitio en el disco. Se guardó lo que ya estaba grabado."), True)
            self.end()

    def stop(self, keep: bool = True):
        self.tick.stop()
        self.player.pause()
        s, self.stream = self.stream, None
        if s:
            s.stop()
            s.close()
        with self.lock:
            f, self.file = self.file, None
        if f:
            with contextlib.suppress(RuntimeError, OSError):        # disco lleno: vale lo que llegó a escribirse
                f.close()
        if keep and self.frames > SR // 5:
            self.path = self.out
        elif f:
            self._drop()

    def _drop(self):
        self.path, self.frames = "", 0
        if os.path.exists(self.out):
            os.remove(self.out)

    def reject(self):
        """Escape o Cancelar a media grabación: una narración larga no se tira sin preguntar."""
        self.wait.stop()
        if self.stream:
            self.stop()
            if self.path:
                if choose(self, t("¿Qué hago con lo grabado?"), t("Has grabado {s}.").format(s=clock(self.frames / SR)),
                          {"no": t("Borrarlo"), "si": t("Guardarlo")}) != "no":
                    return self.accept()
                self._drop()
        super().reject()
