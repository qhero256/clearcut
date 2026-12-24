"""Mezcla de sonido del proyecto. La misma para escuchar y para exportar."""

import collections
import time

import av
import av.filter
import numpy as np

from core.utils import decimal_point

SR = 48000
VOICE = [("highpass", "f=85"), ("afftdn", "nr=14:nf=-45:tn=1"),
         ("equalizer", "f=280:t=q:w=1.1:g=-2.5"), ("equalizer", "f=3600:t=q:w=1.0:g=3"),
         ("acompressor", "threshold=0.09:ratio=3:attack=8:release=180:makeup=2.2")]


def origin(c, audio) -> float:
    """
    El segundo 0 es el de la IMAGEN: en grabaciones de OBS o de móvil el sonido
    empieza un poco antes o después, y esa diferencia hay que respetarla.
    """
    v = next((s for s in c.streams.video if not s.disposition & 0x400), None) or audio
    return float((v.start_time or 0) * v.time_base)


class AudioReader:
    """Sonido de un archivo, a 48 kHz estéreo y a la velocidad del clip, desde donde se pida."""

    def __init__(self, path: str, speed: float = 1.0, voice: bool = False):
        self.c = av.open(path)
        if not self.c.streams.audio:
            self.c.close()
            raise RuntimeError("sin sonido")
        self.s = self.c.streams.audio[0]
        self.s.codec_context.thread_type = "AUTO"
        self.speed, self.voice = speed, voice
        self.t0 = origin(self.c, self.s)
        self.pos = None             # muestra de salida (a velocidad del clip) que toca leer
        self.buf, self.n = collections.deque(), 0

    def close(self):
        self.buf.clear()
        self.it = self.g = None
        self.c.close()

    def _graph(self, f):
        g = av.filter.Graph()
        n = g.add_abuffer(sample_rate=f.sample_rate, format=f.format.name, layout=f.layout.name)
        self.src = n
        v, pasos = self.speed, [("aresample", str(SR)), ("aformat", f"sample_fmts=fltp:sample_rates={SR}:channel_layouts=stereo")]
        if self.voice:
            pasos += VOICE
        while abs(v - 1) > 1e-3:        # atempo solo admite de 0,5 a 2 sin perder calidad
            k = min(2.0, max(0.5, v))
            pasos.append(("atempo", f"{k:.5f}"))
            v /= k
        pasos.append(("aformat", f"sample_fmts=flt:sample_rates={SR}:channel_layouts=stereo"))
        for nom, arg in pasos:
            x = g.add(nom, arg)
            n.link_to(x)
            n = x
        out = g.add("abuffersink")
        n.link_to(out)
        g.configure()
        self.g = g

    def _seek(self, pos: int):
        t = pos / SR * self.speed           # segundo del archivo
        self.buf.clear()
        self.n, self.g = 0, None
        self.c.seek(max(0, int((t + self.t0 - 0.1) / self.s.time_base)), stream=self.s)
        self.it = self.c.decode(self.s)
        self.skip, self.want = None, t
        self.pos = pos

    def _more(self) -> bool:
        """Mete más sonido en la reserva. False cuando se acaba."""
        if self.it is None:
            return False
        try:
            f = next(self.it)
        except (StopIteration, av.EOFError):
            self.it = None
            if self.g is None:
                return False
            self.src.push(None)
        except av.FFmpegError:
            return True
        else:
            if self.g is None:
                self._graph(f)
                ini = (f.time if f.time is not None else self.want + self.t0) - self.t0
                self.skip = round((self.want - ini) / self.speed * SR)
                if self.skip < 0:           # el sonido empieza más tarde que la imagen
                    self.buf.append(np.zeros((-self.skip, 2), "float32"))
                    self.n -= self.skip
                    self.skip = 0
            f.pts = None
            self.src.push(f)
        while True:
            try:
                x = self.g.pull().to_ndarray().reshape(-1, 2)
            except (av.BlockingIOError, av.EOFError):
                return self.it is not None
            if self.skip:
                k = min(self.skip, len(x))
                x, self.skip = x[k:], self.skip - k
            if len(x):
                self.buf.append(x)
                self.n += len(x)

    def read(self, pos: int, n: int) -> np.ndarray:
        out = np.zeros((n, 2), "float32")
        ini = 0
        if pos < 0:
            ini = min(n, -pos)
            pos = 0
        if self.pos is None or not (self.pos <= pos <= self.pos + SR):
            self._seek(pos)
        sobra = pos - self.pos
        while ini < n:
            if not self.buf:
                if not self._more():
                    if not self.buf:
                        break
                continue
            x = self.buf[0]
            k = min(len(x), sobra or n - ini)
            if sobra:
                sobra -= k
            else:
                out[ini:ini + k] = x[:k]
                ini += k
            self.pos += k
            self.n -= k
            if k == len(x):
                self.buf.popleft()
            else:
                self.buf[0] = x[k:]
        return out


class Mixer:
    def __init__(self, max_open: int = 12):
        decimal_point()
        self.readers = collections.OrderedDict()
        self.max_open, self.bad = max_open, {}      # ruta que no abrió → cuándo volver a intentarlo

    def close(self):
        for r in self.readers.values():
            r.close()
        self.readers.clear()

    def _reader(self, c) -> AudioReader | None:
        for path in filter(None, (c.sound, c.path)):        # si la voz limpia no está (un disco sin conectar), el original
            k = (c.id, path, round(c.speed, 4), c.voice)
            r = self.readers.get(k)
            if r is None:
                if time.monotonic() < self.bad.get(path, 0):
                    continue
                try:
                    r = AudioReader(path, c.speed, c.voice)
                except Exception:
                    self.bad[path] = time.monotonic() + 3
                    continue
                for q in [q for q in self.readers if q[0] == c.id]:
                    self.readers.pop(q).close()
                self.readers[k] = r
                while len(self.readers) > self.max_open:
                    self.readers.popitem(last=False)[1].close()
            self.readers.move_to_end(k)
            return r
        return None

    def mix(self, project, start: int, n: int) -> np.ndarray:
        """`n` muestras de la mezcla desde la muestra `start`."""
        out = np.zeros((n, 2), "float32")
        a, b = start / SR, (start + n) / SR
        for tr in project.tracks:
            if tr.muted or not tr.volume:
                continue
            for i, c in enumerate(tr.clips):
                if c.start - 3 > b:
                    break
                if not c.sounds:
                    continue
                # En una transición los dos clips suenan a la vez y se cruzan.
                izq, der = tr.cross(i) / 2, tr.cross(i + 1) / 2
                ini, fin = c.start - izq, c.end + der
                if fin <= a or ini >= b:
                    continue
                r = self._reader(c)
                if r is None:
                    continue
                p = max(0, round((ini - a) * SR))
                q = min(n, round((fin - a) * SR))
                if q <= p:
                    continue
                rel = start + p - round(c.start * SR)
                try:
                    x = r.read(rel + round(c.src_in / c.speed * SR), q - p)
                except av.FFmpegError:
                    continue
                t = (rel + np.arange(q - p, dtype="float32")) / SR
                g = np.full(q - p, tr.volume, "float32")
                if c.keys.get("volume"):
                    m = np.linspace(0, q - p - 1, max(2, (q - p) // 512))
                    g *= np.interp(np.arange(q - p), m, [c.value("volume", (rel + k) / SR) for k in m])
                else:
                    g *= c.volume
                # 5 ms de rampa en cada corte: sin ella se oye un «clic».
                fi = max(c.fade_in, izq * 2, .005)
                fo = max(c.fade_out, der * 2, .005)
                g *= np.clip((t + izq) / fi, 0, 1) * np.clip((c.dur + der - t) / fo, 0, 1)
                x *= g[:, None]
                if c.pan:
                    x *= np.array([min(1, 1 - c.pan), min(1, 1 + c.pan)], "float32")
                out[p:q] += x
        return soften(out)


def soften(x: np.ndarray) -> np.ndarray:
    """Redondea los picos que se pasan, en vez de cortarlos."""
    m = np.abs(x)
    if m.max(initial=0) <= .9:
        return x
    return np.where(m > .9, np.sign(x) * (.9 + .1 * np.tanh((m - .9) / .1)), x)
