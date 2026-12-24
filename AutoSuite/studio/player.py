"""
Reproductor de la vista previa: un hilo mezcla el sonido y manda el reloj; otro
pinta la imagen que toca. Si el PC no llega, baja la resolución, nunca la
sincronía.
"""

import shutil
import subprocess
import sys
import threading
import time

from PySide6.QtCore import QObject, Signal

from core.paths import NO_WINDOW
from studio.audio import SR, Mixer
from studio.compositor import Compositor
from studio.media import FramePool

BLOCK = 2048
LEVELS = (1.0, 0.75, 0.5, 0.375)


class _Device:
    """Tarjeta de sonido mediante PortAudio (viene incluido en Windows y macOS)."""

    def __init__(self):
        import sounddevice as sd
        self.s = sd.OutputStream(SR, channels=2, dtype="float32", blocksize=0, latency=0.12)
        self.s.start()
        self.latency = float(self.s.latency)

    def write(self, x):
        self.s.write(x)

    def close(self):
        self.s.abort()
        self.s.close()


class _Pipe:
    """En Linux, el reproductor del sistema: no hace falta instalar PortAudio."""

    CMDS = (["pacat", "--playback", "--raw", "--format=float32le", f"--rate={SR}", "--channels=2",
             "--latency-msec=90", "--client-name=ClearCut"],
            ["pw-cat", "-p", "--format=f32", f"--rate={SR}", "--channels=2", "--latency=90ms", "-"],
            ["aplay", "-q", "-t", "raw", "-f", "FLOAT_LE", "-r", str(SR), "-c", "2", "--buffer-time=120000"])

    def __init__(self):
        cmd = next((c for c in self.CMDS if shutil.which(c[0])), None)
        if not cmd:
            raise RuntimeError("sin salida de sonido")
        self.p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                  creationflags=NO_WINDOW, bufsize=0)
        self.latency = 0.12
        self.n, self.t0 = 0, None

    def write(self, x):
        self.p.stdin.write(x.tobytes())
        # la tubería guarda más de lo que dice: no adelantarse más de 0,2 s
        self.t0 = self.t0 or time.monotonic()
        self.n += len(x)
        sobra = self.n / SR - (time.monotonic() - self.t0) - 0.2
        if sobra > 0:
            time.sleep(sobra)
        elif sobra < -0.5:
            self.n, self.t0 = 0, None

    def close(self):
        self.p.kill()
        self.p.wait()


class _Mute:
    """Sin tarjeta de sonido la vista previa sigue funcionando, en silencio."""
    latency = 0.0

    def __init__(self):
        self.t = time.monotonic()

    def write(self, x):
        self.t = max(self.t + len(x) / SR, time.monotonic() - 0.1)
        time.sleep(max(0.0, self.t - time.monotonic() - 0.1))

    def close(self):
        pass


def open_sink():
    for k in ((_Pipe, _Device) if sys.platform.startswith("linux") else (_Device,)):
        try:
            return k()
        except Exception:
            continue
    return _Mute()


class Player(QObject):
    frame = Signal(object, float)       # imagen, segundo
    playing_changed = Signal(bool)
    level = Signal(float, float)        # volumen izquierdo y derecho, para el medidor
    trouble = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.project = None
        self.size = (960, 540)
        self.max_level = 0              # índice en LEVELS: calidad máxima que se intenta
        self.playing = False
        self.loop = None                # (inicio, fin) para repetir un trozo
        self.volume = 1.0
        self._t = 0.0                   # posición cuando está parado
        self._start = 0.0               # reloj: instante en que sonó self._from
        self._from = 0.0
        self._written = 0.0
        self._gen = 0
        self._dirty = True
        self._quick = False
        self._proxies = {}
        self._wake = threading.Condition()
        self._quit = False
        self._busy_ui = False
        self._video = threading.Thread(target=self._video_loop, name="imagen", daemon=True)
        self._audio = threading.Thread(target=self._audio_loop, name="sonido", daemon=True)
        self._video.start()
        self._audio.start()

    # ── órdenes desde la interfaz ────────────────────────────────────────
    def set_project(self, project, proxies=None):
        """`project` debe ser una copia: los hilos la leen mientras se sigue editando."""
        with self._wake:
            self.project = project
            if proxies is not None:
                self._proxies = proxies
            self._dirty = True
            self._wake.notify_all()

    def set_size(self, w: int, h: int):
        with self._wake:
            self.size = (max(2, w), max(2, h))
            self._dirty = True
            self._wake.notify_all()

    def seek(self, t: float, quick: bool = False):
        with self._wake:
            self._t = max(0.0, t)
            self._quick, self._dirty = quick, True
            if self.playing:
                self._gen += 1
                self._from, self._start = self._t, 0.0
            self._wake.notify_all()

    def play(self):
        with self._wake:
            d = self.project.duration if self.project else 0
            if self.playing or d <= 0:
                return
            if self._t >= d - 0.05:
                self._t = 0.0
            self.playing, self._from, self._start = True, self._t, 0.0
            self._gen += 1
            self._wake.notify_all()
        self.playing_changed.emit(True)

    def pause(self):
        with self._wake:
            if not self.playing:
                return
            self._t = self.position()
            self.playing, self._dirty, self._quick = False, True, False
            self._gen += 1
            self._wake.notify_all()
        self.playing_changed.emit(False)

    def toggle(self):
        self.pause() if self.playing else self.play()

    def position(self) -> float:
        if not self.playing:
            return self._t
        if not self._start:
            return self._from
        return self._from + max(0.0, min(time.monotonic() - self._start, self._written))

    def ui_ready(self):
        """La interfaz ya pintó el último fotograma: se le puede mandar otro."""
        self._busy_ui = False

    def close(self):
        with self._wake:
            self._quit, self.playing = True, False
            self._gen += 1
            self._wake.notify_all()
        self._video.join(3)
        self._audio.join(3)

    # ── sonido (y reloj) ─────────────────────────────────────────────────
    def _audio_loop(self):
        import numpy as np
        mixer, sink, gen, pos, primero = Mixer(), None, -1, 0, True
        while True:
            with self._wake:
                if not self.playing and not self._quit:
                    if sink:
                        sink.close()
                        sink = None
                    self._wake.wait()
                if self._quit:
                    break
                if not self.playing:
                    continue
                nuevo = gen != self._gen
                gen, project, ini = self._gen, self.project, self._from
            try:
                if nuevo:
                    if sink:
                        sink.close()
                    sink, pos = open_sink(), round(ini * SR)
                    self._written = 0.0
                    primero = True
                fin = self.loop[1] if self.loop else project.duration
                if pos / SR >= fin + (0 if self.loop else 0.12):
                    if self.loop:
                        self.seek(self.loop[0])
                    else:
                        self._t = fin
                        with self._wake:
                            if self._gen == gen:
                                self.playing = False
                                self._dirty = True
                                self._wake.notify_all()
                        self.playing_changed.emit(False)
                    continue
                x = mixer.mix(project, pos, BLOCK)
                if self.volume != 1.0:
                    x = x * self.volume
                pico = np.abs(x).max(axis=0)
                if primero:
                    self._start, primero = time.monotonic() + sink.latency, False
                elif time.monotonic() - self._start > self._written + 0.05:
                    # El PC no llegó a tiempo: el reloj espera al sonido.
                    self._start = time.monotonic() - self._written + sink.latency
                sink.write(x.astype("float32"))
                pos += BLOCK
                self._written += BLOCK / SR
                self.level.emit(float(pico[0]), float(pico[1]))
            except Exception as e:
                self.trouble.emit(f"{type(e).__name__}: {e}")
                if sink and not isinstance(sink, _Mute):
                    sink.close()
                sink, primero = _Mute(), True
                pos += BLOCK
                time.sleep(BLOCK / SR)
                with self._wake:
                    if self._gen == gen:        # el reloj sigue desde aquí, no desde donde se pulsó reproducir
                        self._from, self._written, self._start = pos / SR, 0.0, 0.0
        if sink:
            sink.close()
        mixer.close()

    # ── imagen ───────────────────────────────────────────────────────────
    def _video_loop(self):
        pool = FramePool(4)
        comp = Compositor(pool)
        nivel, lentos, media, borroso = 0, 0, 0.0, False
        while True:
            with self._wake:
                fina = False
                if not self.playing and not self._dirty and not self._quit:
                    # Quieto: lo que se pintó pequeño se repite entero en cuanto deja de cambiar.
                    fina = not self._wake.wait(.15 if borroso else None)
                if self._quit:
                    break
                project, quick, playing = self.project, self._quick, self.playing
                self._dirty = False
                pool.proxies = self._proxies
            if project is None:
                continue
            nivel = max(nivel, self.max_level)
            t = self.position()
            paso = 1 / project.fps
            k = LEVELS[nivel if playing else self.max_level]
            if fina:
                k, quick = 1.0, False
            elif quick:
                k = min(k, 0.6)
            borroso = not playing and k < 1
            W, H = self.size
            size = (max(2, round(W * k)), max(2, round(H * k)))
            t0 = time.monotonic()
            try:
                img = comp.render(project, t, size, quick)
            except Exception as e:
                self.trouble.emit(f"{type(e).__name__}: {e}")
                time.sleep(0.05)
                continue
            espera = time.monotonic()
            while self._busy_ui and time.monotonic() - espera < 0.25 and not self._quit:
                time.sleep(0.002)
            self._busy_ui = True
            self.frame.emit(img, t)
            if playing:
                gasto = time.monotonic() - t0
                media = media * 0.9 + gasto * 0.1 if media else gasto
                if media > paso * 1.15:
                    lentos += 1
                    if lentos > 12 and nivel < len(LEVELS) - 1:
                        nivel, lentos, media = nivel + 1, 0, 0.0
                else:
                    lentos = max(0, lentos - 1)
                    if media < paso * 0.4 and nivel > self.max_level:
                        lentos -= 1
                        if lentos < -90:
                            nivel, lentos, media = nivel - 1, 0, 0.0
                # dormir hasta el fotograma siguiente
                prox = (int(t / paso + 1e-3) + 1) * paso
                time.sleep(max(0.0, min(0.1, prox - self.position())))
            elif quick:
                # Al soltar el cursor, el fotograma exacto y a buena calidad.
                with self._wake:
                    if not self._dirty:
                        self._wake.wait(0.12)
                    if not self._dirty and not self.playing:
                        self._quick, self._dirty = False, True
        pool.close()
