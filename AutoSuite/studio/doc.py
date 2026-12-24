"""
El proyecto abierto y todo lo que se puede hacer con él.

La línea de tiempo, el visor, la biblioteca y los ajustes comparten este objeto:
piden acciones aquí y se enteran de los cambios por sus señales. `touch()` avisa
de un cambio en curso (arrastrando); `commit()` lo da por hecho y crea el paso
de deshacer.
"""

import contextlib
import copy
import json
import os

from PySide6.QtCore import QObject, QTimer, Signal

from core import settings
from core.i18n import t
from studio.media import kind_of
from studio.model import MIN_DUR, Clip, History, Project, _ids, server

IMAGE_DUR = 4.0
RESCUE = "recuperar.clearcut"       # `app.run` lo cambia si esta ventana no pudo ser la única


def autosave_file() -> str:
    return str(settings.config_dir() / RESCUE)


class Document(QObject):
    changed = Signal()              # algo se ve o suena distinto
    structure = Signal()            # además, cambió la lista de clips o pistas
    selection = Signal()
    moved = Signal(float)           # cursor de tiempo
    renamed = Signal()
    flush = Signal()                # antes de guardar o deshacer: confirma lo que esté a medio escribir
    notice = Signal(str, bool)      # aviso para el usuario (texto, es un error)

    def __init__(self, media):
        super().__init__()
        self.media = media
        self.gapless = settings.get("gapless", True)
        self.magnet = settings.get("magnet", True)
        self.t, self.sel, self.path, self.dirty = 0.0, [], "", False
        self.clipboard = []
        self.warned = False     # ya se avisó de que no hay sitio para la copia de rescate
        self.opened = 0         # cuántos proyectos se han abierto: un trabajo largo sabe así si sigue siendo el suyo
        self.project = Project.new()
        self.history = History(self.project)
        self._auto = QTimer(self, singleShot=True, interval=15_000)
        self._auto.timeout.connect(self.autosave)

    # ── abrir y guardar ──────────────────────────────────────────────────
    def _open(self, p: Project, path: str = "", dirty: bool = False):
        if not dirty:
            self.discard_autosave()         # el proyecto anterior ya se guardó o se descartó
        self.project, self.path, self.dirty = p, path, dirty
        self.history, self.sel, self.t = History(p), [], 0.0
        self.opened += 1
        for m in {*p.media, *(f for c in p.clips() for f in (c.path, c.sound, c.mask) if f)}:
            self.media.forget(m)
        for m in p.media:
            self.media.info(m)
        self.structure.emit()
        self.changed.emit()
        self.selection.emit()
        self.renamed.emit()

    def new(self, fmt: str = "16:9", fps: float = 30.0):
        self._open(Project.new(fmt, fps))

    def load(self, path: str, recovered: bool = False):
        p = Project.load(path, settings.get("servers", []))
        # Lo que falta no se quita del proyecto: el disco puede volver. Mientras, suena y se ve el original.
        falta = sorted({os.path.basename(f) for c in p.clips() for f in (c.path, c.sound, c.mask) if f and not os.path.exists(f)})
        if recovered:
            self._open(p, p.origin, True)
        else:
            self._open(p, path)
            self._recent(path)
        if falta:
            s = t("Faltan archivos que se movieron o borraron: ") + ", ".join(falta[:4]) + ("…" if len(falta) > 4 else ".")
            self.notice.emit(s + " " + t("Haz clic derecho en el clip y elige «Cambiar por otro archivo…»."), True)

    def save(self, path: str = ""):
        path = path or self.path
        self.flush.emit()
        self.project.name = os.path.splitext(os.path.basename(path))[0]
        self.history.same(self.project)
        self.project.save(path)
        self.path, self.dirty = path, False
        self._recent(path)
        self.discard_autosave()
        self.renamed.emit()

    def _recent(self, path: str):
        path = os.path.abspath(path)
        settings.set("recent", [path, *(p for p in settings.get("recent", []) if p != path)][:12])

    @property
    def unsaved(self) -> bool:
        """¿Se perdería algo si se cerrara ahora?"""
        return self.dirty and any(True for _ in self.project.clips())

    def autosave(self) -> bool:
        """La copia de rescate. False: había algo que guardar y no se pudo."""
        if not self.unsaved:
            return True
        try:
            os.makedirs(settings.config_dir(), exist_ok=True)
            self.project.save(autosave_file(), self.path)
            return True
        except OSError:
            if not self.warned:
                self.warned = True
                self.notice.emit(t("No se pudo hacer la copia automática de tu video: puede que el disco esté lleno. Guárdalo en otro sitio."), True)
            return False

    def discard_autosave(self):
        self._auto.stop()
        with contextlib.suppress(OSError):
            os.unlink(autosave_file())

    def close(self, keep: bool = False):
        """Al cerrar la app. `keep`: se vuelve a abrir enseguida y seguirá por el rescate."""
        self._auto.stop()
        if not keep:
            self.discard_autosave()

    @property
    def title(self) -> str:
        return os.path.splitext(os.path.basename(self.path))[0] if self.path else t("Proyecto sin guardar")

    @property
    def idea(self) -> str:
        """Nombre que se propone al guardar o exportar: el del proyecto o, si aún no tiene, el del primer video."""
        c = next((c for c in [*self.project.main.clips, *self.project.clips()] if c.path and c.name), None)
        return self.title if self.path else os.path.splitext(c.name)[0] if c else t("Mi video")

    # ── cambios ──────────────────────────────────────────────────────────
    def touch(self):
        self.changed.emit()

    def commit(self, structure: bool = False):
        self.project.prune()
        if self.history.commit(self.project):
            if not self.dirty:
                self.dirty = True
                self.renamed.emit()
            if not self._auto.isActive():
                self._auto.start()
        vivos = {c.id for c in self.project.clips()}
        if any(i not in vivos for i in self.sel):
            self.select([i for i in self.sel if i in vivos])
        if structure:
            self.structure.emit()
        self.changed.emit()

    @contextlib.contextmanager
    def edit(self, follow: bool = True):
        """Agrupa un cambio: lo de encima sigue al video y queda un solo paso de deshacer."""
        a = self.project.anchors() if follow and self.gapless else []
        yield self.project
        if self.gapless and not self.project.main.locked:
            self.project.close_gaps(self.project.main)
        self.project.follow(a)
        self.commit(True)

    def _restore(self, p):
        if p is None:
            return
        self.project, self.dirty = p, True
        if not self._auto.isActive():
            self._auto.start()
        vivos = {c.id for c in p.clips()}
        self.sel = [i for i in self.sel if i in vivos]
        self.structure.emit()
        self.changed.emit()
        self.selection.emit()
        self.renamed.emit()

    def rollback(self):
        """Algo falló a mitad de un cambio: el proyecto vuelve a como estaba antes de empezarlo."""
        self._restore(self.history._top())

    def undo(self):
        self.flush.emit()
        self._restore(self.history.undo())

    def redo(self):
        self.flush.emit()
        self._restore(self.history.redo())

    # ── selección y cursor ───────────────────────────────────────────────
    def select(self, ids):
        ids = [getattr(i, "id", i) for i in ids]
        if ids != self.sel:
            self.sel = ids
            self.selection.emit()

    def clips(self) -> list[Clip]:
        return [c for c in (self.project.clip(i) for i in self.sel) if c]

    @property
    def one(self) -> Clip | None:
        c = self.clips()
        return c[-1] if c else None

    def move(self, t: float):
        self.t = max(0.0, t)
        self.moved.emit(self.t)

    def under(self, visual: bool = True) -> Clip | None:
        """El clip que se ve bajo el cursor (el de más arriba)."""
        for tr in self.project.tracks:
            c = tr.at(self.t)
            if c and c.visual == visual and not tr.hidden:
                return c
        return None

    def target(self) -> list[Clip]:
        """Sobre qué actúa un botón: lo elegido o, si no hay nada, el clip principal bajo el cursor."""
        c = self.clips()
        if c:
            return c
        m = self.project.main.at(self.t) or self.under()
        return [m] if m else []

    def locked(self, c: Clip) -> bool:
        tr = self.project.track_of(c)
        return not tr or tr.locked

    def free(self, clips) -> list[Clip]:
        """Los que se pueden tocar. Si no queda ninguno por estar bloqueados, se dice."""
        ok = [c for c in clips if not self.locked(c)]
        if clips and not ok:
            self.notice.emit(t("Esa pista está bloqueada: ábrela con su candado para cambiarla."), True)
        return ok

    def video_here(self) -> Clip | None:
        """El video del instante del cursor: el elegido o, si no, el de más arriba."""
        def vale(c):
            return c and c.kind == "video" and c.start - 1e-4 <= self.t < c.end - 1e-4
        arriba = [tr.at(self.t) for tr in self.project.tracks if not tr.hidden]
        return next((c for c in [*self.clips(), *arriba] if vale(c)), None)

    # ── añadir ───────────────────────────────────────────────────────────
    def import_files(self, paths) -> list[str]:
        """Añade archivos a la biblioteca. Devuelve los que valen."""
        ok, mal = [], []
        for p in paths:
            p = os.path.abspath(p)
            if os.path.isdir(p):
                ok += self.import_files(sorted(os.path.join(p, n) for n in os.listdir(p) if kind_of(n)))
                continue
            self.media.forget(p)        # quizá antes no estaba, o no valía, y ahora sí
            if self.media.info(p) if kind_of(p) else None:
                self._known(p)
                if p not in self.project.media:
                    self.project.media.append(p)
                ok.append(p)
            else:
                mal.append(os.path.basename(p))
        if mal:
            self.notice.emit(t("No se pudo abrir: ") + ", ".join(mal[:5]), True)
        if ok:
            self.commit(True)
        return ok

    @staticmethod
    def _known(path: str):
        """Un archivo que eligió la persona: si está en otro equipo de la red, ese ya es conocido."""
        red = server(path)
        if red and red not in settings.get("servers", []):
            settings.set("servers", [*settings.get("servers", []), red])

    def make(self, path: str) -> Clip | None:
        i = self.media.info(path)
        if not i:
            return None
        c = Clip(kind=i["kind"], path=path, name=os.path.basename(path), media_dur=i["duration"], has_audio=i["audio"])
        c.dur = max(MIN_DUR, self.project.snap(i["duration"])) if i["duration"] else IMAGE_DUR
        if c.media_dur and c.dur > c.media_dur + .5 / self.project.fps:
            c.dur = c.media_dur
        return c

    def add_media(self, paths, at: float | None = None, track=None, main: bool | None = None):
        """Pone archivos en la línea de tiempo: los videos en la principal, uno tras otro, y la música debajo de ellos."""
        paths = self.import_files([p for p in paths])
        if not paths:
            return
        nuevos = sorted((c for c in map(self.make, paths) if c), key=lambda c: not c.visual)
        vacio = not any(True for _ in self.project.clips())
        if vacio:
            self._adopt(next((c for c in nuevos if c.kind == "video"), None))
        with self.edit():
            pos = self.t if at is None else at
            for n, c in enumerate(nuevos):
                if n and not c.visual and nuevos[n - 1].visual:
                    pos = nuevos[0].start
                principal = c.visual and (main if main is not None else track is None or track.main)
                if principal and not self.project.main.locked:
                    fin = max((x.end for x in self.project.main.clips), default=0.0)
                    if at is None and pos >= fin - .05 or not self.project.main.clips:
                        self.project.append_main(c)
                    elif self.gapless or not self.project.main.free(pos, pos + c.dur):
                        self.project.insert_main(c, min(pos, fin))      # más allá del final no hay dónde: la música va con él
                    else:
                        c.start = pos
                        self.project.place(c, self.project.main)
                else:
                    c.start = self.project.snap(pos)
                    self.project.place(c, track)
                pos = c.end
        self.select(nuevos[:1])     # solo el primero: con todo elegido, cortar o borrar se llevaría también la música

    def _adopt(self, c: Clip | None):
        """El primer video decide la velocidad del proyecto; el formato, solo si está de pie."""
        i = self.media.info(c.path) if c else None
        if not i:
            return
        f = i.get("fps") or 30
        self.project.fps = 60.0 if f > 45 else 25.0 if 24.5 < f < 25.5 else 24.0 if f < 24.5 else 30.0
        if i["height"] > i["width"] and self.project.width > self.project.height:
            self.project.width, self.project.height = self.project.height, self.project.width

    def add(self, c: Clip, at: float | None = None, track=None):
        """Pone un texto, forma o imagen encima, donde está el cursor."""
        c.start = self.project.snap(self.t if at is None else at)
        with self.edit(False):
            self.project.place(c, track if track and not track.main else None)
        self.select([c])

    # ── cortar y quitar ──────────────────────────────────────────────────
    def split(self):
        lista = [c for c in self.clips() if c.start < self.t < c.end] or \
                [c for c in self.project.clips() if c.start < self.t < c.end]
        lista = self.free(lista)
        if not lista:
            return
        with self.edit(False):
            nuevos = [b for b in (self.project.split(c, self.t) for c in lista) if b]
        if nuevos:      # queda elegido el trozo del video: el siguiente corte es suyo, no de la música
            self.select([next((b for b in nuevos if self.project.track_of(b).main), nuevos[-1])])

    def cut_side(self, left: bool):
        """Quita lo que hay antes (o después) del cursor en el clip."""
        lista = self.free([c for c in self.target() if c.start < self.t < c.end])
        if not lista:
            return
        ini = lista[0].start
        with self.edit():
            for c in lista:
                self.project.trim(c, left, self.t, ripple=self.gapless and self.project.track_of(c).main)
        if left and self.gapless and self.project.track_of(lista[0]).main:
            self.move(ini)

    def remove(self):
        lista = self.free(self.clips())
        if not lista:
            return
        ids = {c.id for c in lista}
        a = [x for x in self.project.anchors() if x[0].id not in ids] if self.gapless else []
        self.project.remove(lista)
        if self.gapless and not self.project.main.locked:
            self.project.close_gaps(self.project.main)
            self.project.follow(a)
        self.select([])
        self.commit(True)

    def copy(self):
        c = sorted(self.clips(), key=lambda x: x.start)
        if c:
            ini = c[0].start
            self.clipboard = [(copy.deepcopy(x), x.start - ini, self.project.track_of(x).main) for x in c]

    def paste(self, at: float | None = None):
        at = self.t if at is None else at
        nuevos, corre, sigue = [], 0.0, None
        dentro = self.gapless and not self.project.main.locked
        with self.edit():
            # Primero los de la principal, uno detrás de otro; lo demás se corre lo mismo que ellos.
            for c, d, principal in sorted(self.clipboard, key=lambda x: not x[2]):
                n = copy.deepcopy(c)
                n.id = next(_ids)
                n.start = self.project.snap(at + d + corre)
                if principal and dentro:
                    self.project.insert_main(n, n.start if sigue is None else sigue)
                    corre = n.start - at - d if sigue is None else corre
                    sigue = n.end
                else:
                    self.project.place(n, None)
                nuevos.append(n)
        self.select(nuevos)

    def duplicate(self):
        antes, c = self.clipboard, self.free(self.clips())
        if c:
            self.copy()
            self.paste(max(x.end for x in c))
            self.clipboard = antes

    # ── acciones sobre clips ─────────────────────────────────────────────
    def set(self, props: dict, clips=None, commit: bool = True):
        """Cambia propiedades en lo elegido (las animables respetan los fotogramas clave)."""
        for c in self.free(clips or self.clips()):
            for k, v in props.items():
                if c.keys.get(k):
                    c.set_value(k, min(max(0.0, self.t - c.start), c.dur), v)
                else:
                    setattr(c, k, copy.copy(v) if isinstance(v, (list, dict)) else v)
        self.commit() if commit else self.touch()

    def speed(self, clips, v: float):
        with self.edit():
            for c in clips if isinstance(clips, list) else [clips]:
                self.project.set_speed(c, v, ripple=self.gapless and self.project.track_of(c).main)

    def transition(self, name: str, clip: Clip | None = None):
        """Pone la transición a la izquierda del clip (o en el corte más cercano al cursor)."""
        c = clip or self.nearest_cut()
        if c is None:
            return self.notice.emit(t("Pon dos clips seguidos para usar una transición."), True)
        if not self.free([c]):
            return
        c.trans = name
        ant = self.project.track_of(c).prev(c)
        c.trans_dur = min(c.trans_dur, max(.1, min(c.dur, ant.dur if ant else c.dur)))
        self.commit()

    def nearest_cut(self, t: float | None = None, track=None) -> Clip | None:
        t = self.t if t is None else t
        cortes = [c for tr in ([track] if track else self.project.tracks) if tr.kind == "video" and not tr.locked
                  for c in tr.cuts()]
        elegidos = [c for c in cortes if c.id in self.sel] if track is None else []
        return min(elegidos or cortes, key=lambda c: (abs(c.start - t), not self.project.track_of(c).main), default=None)

    def all_transitions(self, name: str):
        m = self.project.main
        for a, c in zip(m.clips, m.clips[1:]) if self.free(m.clips) else ():
            if m.joined(a, c):
                c.trans = name
                c.trans_dur = min(c.trans_dur, max(.1, min(c.dur, a.dur)))
        self.commit()

    def detach_audio(self):
        """Separa el sonido del video en su propia pista."""
        nuevos = []
        with self.edit(False):
            for c in self.clips():
                if c.kind != "video" or not c.has_audio or c.reverse or self.locked(c):
                    continue
                a = Clip(kind="audio", path=c.path, name=c.name, start=c.start, dur=c.dur, src_in=c.src_in,
                         media_dur=c.media_dur, has_audio=True, speed=c.speed, volume=c.volume, pan=c.pan,
                         fade_in=c.fade_in, fade_out=c.fade_out, voice=c.voice, sound=c.sound)
                if c.keys.get("volume"):
                    a.keys = {"volume": c.keys.pop("volume")}
                c.muted = True
                self.project.place(a)
                nuevos.append(a)
        if nuevos:
            self.select(nuevos)

    def freeze(self, image_path: str):
        """Mete una foto del instante actual, dejándolo congelado."""
        c = self.video_here()
        if not c or not self.free([c]):
            return
        nuevo = copy.deepcopy(c)
        nuevo.id = next(_ids)
        nuevo.kind, nuevo.path, nuevo.name = "image", image_path, t("Congelado")
        nuevo.media_dur, nuevo.src_in, nuevo.dur, nuevo.has_audio = 0.0, 0.0, 2.0, False
        nuevo.speed, nuevo.reverse, nuevo.keys, nuevo.crop = 1.0, False, {}, list(c.crop)
        nuevo.trans = nuevo.anim_in = nuevo.anim_out = nuevo.mask = nuevo.sound = ""
        for k in ("x", "y", "scale", "rotation", "opacity"):
            setattr(nuevo, k, c.value(k, self.t - c.start))
        with self.edit():
            tr = self.project.track_of(c)
            b = self.project.split(c, self.t)
            ini = b.start if b else c.start if self.t - c.start < c.end - self.t else c.end     # sin sitio para partir: al borde
            for x in tr.clips:
                if x.start >= ini - 1e-4:
                    x.start += nuevo.dur
            nuevo.start = ini
            tr.clips.append(nuevo)
            tr.sort()
        self.select([nuevo])

    def cut_silences(self, clip: Clip, segs) -> float:
        """Aplica al clip los tramos con voz. Devuelve los segundos quitados."""
        antes = self.project.duration
        with self.edit():
            nuevos = self.project.cut_segments(clip, segs)
        self.select(nuevos[:1])
        return antes - self.project.duration

    def format(self, w: int, h: int):
        self.project.width, self.project.height = w, h
        self.commit()

    def marker(self):
        x = self.project.snap(self.t)
        m = self.project.markers
        cerca = [k for k in m if abs(k - x) < .05]
        self.project.markers = [k for k in m if k not in cerca] if cerca else sorted([*m, x])
        self.commit()

    def key(self, prop: str):
        """Pone o quita un fotograma clave en el cursor."""
        c = self.one
        if not c or not self.free([c]):
            return
        rel = self.t - c.start
        if not -.02 <= rel <= c.dur + .02:
            return self.notice.emit(t("Pon el cursor encima del clip para marcar el movimiento."), True)
        if any(abs(k[0] - rel) <= .02 for k in c.keys.get(prop, [])):
            c.del_key(prop, rel)
        else:
            c.add_key(prop, rel)
        self.commit()

    def add_subtitles(self, lines, style: dict) -> int:
        """`lines`: [(ini, fin, texto, palabras)] en segundos del proyecto. Cambian a los que había; sin líneas, se quedan."""
        nuevos = []
        if not any(x[2].strip() for x in lines):
            return 0
        with self.edit(False):
            for tr in self.project.tracks:      # también los de una pista con candado: si no, saldrían dos veces
                tr.clips = [c for c in tr.clips if not c.subtitle]
            self.project.prune()
            tr = self.project.new_track("video")
            tr.name = t("Subtítulos")
            for a, b, texto, palabras in lines:
                a, b, texto = self.project.snap(a), self.project.snap(b), texto.strip()
                if b - a < MIN_DUR or not texto:
                    continue
                if nuevos and b - nuevos[-1].end < MIN_DUR:     # dos hablan a la vez: van juntos, que ninguno se pierda
                    x = nuevos[-1]
                    if f"\n{texto}\n" not in f"\n{x.text}\n":
                        x.text += "\n" + texto
                        x.words += [[w[0] - x.start, w[1] - x.start, w[2]] for w in palabras]
                    continue
                if nuevos:
                    a = max(a, nuevos[-1].end)
                c = Clip(kind="text", text=texto, start=a, dur=b - a, subtitle=True)
                for k, v in style.items():
                    setattr(c, k, v)
                c.words = [[w[0] - a, w[1] - a, w[2]] for w in palabras]
                nuevos.append(c)
            tr.clips = nuevos
        self.select(nuevos[:1])
        return len(nuevos)

    def nudge(self, n: int):
        """Mueve lo elegido `n` fotogramas, sin pisar a los vecinos."""
        cs = [c for c in self.clips() if not self.locked(c) and not (self.gapless and self.project.track_of(c).main)]
        if not cs:
            return self.notice.emit(t("Los videos de la pista principal van pegados: arrástralos para cambiar el orden."), False) if self.sel else None
        with self.edit(False) as p:
            for c in sorted(cs, key=lambda c: c.start, reverse=n > 0):
                a = p.snap(max(0.0, c.start + n / p.fps))
                if p.track_of(c).free(a, a + c.dur, (c.id,)):
                    c.start = a

    def replace(self, clip: Clip, path: str):
        """Cambia el archivo del clip y conserva lo demás. Si el viejo ya no existe, en todos los trozos que lo usaban."""
        n, viejo = self.make(path), clip.path
        cs = self.free([clip, *(c for c in self.project.clips() if c is not clip and c.path == viejo and not os.path.exists(viejo))])
        if not n or not cs:
            return
        if clip.kind not in ("video", "image", "audio") or \
                not (n.has_audio if clip.kind == "audio" else n.visual):
            return self.notice.emit(t("Ese archivo no sirve para este clip: elige uno del mismo tipo."), True)
        self._known(path)
        with self.edit():
            if path not in self.project.media:
                self.project.media.append(path)
            for c in cs:
                if not (n.has_audio if c.kind == "audio" else n.visual):
                    continue
                c.kind, c.path, c.name = "audio" if c.kind == "audio" else n.kind, path, n.name
                c.media_dur, c.has_audio, c.mask, c.sound = n.media_dur, n.has_audio, "", ""
                if n.media_dur:
                    c.src_in = min(c.src_in, max(0.0, n.media_dur - c.dur * c.speed))
                    c.dur = max(MIN_DUR, min(c.dur, (n.media_dur - c.src_in) / c.speed))
                else:
                    c.src_in, c.speed, c.reverse = 0.0, 1.0, False

    def state(self) -> str:
        """Resumen para las pruebas."""
        return json.dumps([[tr.kind, [[c.kind, round(c.start, 3), round(c.dur, 3)] for c in tr.clips]]
                           for tr in self.project.tracks])


