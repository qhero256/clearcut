"""
El proyecto del editor: pistas, clips, fotogramas clave y deshacer.

Solo datos y reglas de edición, sin interfaz ni video. Los tiempos van en
segundos, ajustados al fotograma. `tracks[0]` es la pista de más arriba (la que
tapa a las demás) y las de audio van al final.

Un archivo `.clearcut` puede venir de otra persona: `from_dict` solo acepta
campos conocidos, con su tipo y dentro de rango.
"""

import copy
import itertools
import json
import math
import os
import re
import tempfile
import zlib
from dataclasses import asdict, dataclass, field, fields

VERSION = 1
MAX_CLIPS = 50_000          # solo al abrir un archivo: una hora de charla sin silencios pasa de 5.000
MAX_FILE = 50_000_000
MIN_DUR = 0.04
ANIMABLE = ("x", "y", "scale", "rotation", "opacity", "volume")
EASES = ("suave", "lineal", "entrada", "salida", "salto")
KINDS = ("video", "image", "audio", "text", "shape")
_ids = itertools.count(1)

LIMITS = {
    "start": (0, 86400), "dur": (MIN_DUR, 86400), "src_in": (0, 86400), "media_dur": (0, 1e6),
    "speed": (0.1, 16), "x": (-5, 5), "y": (-5, 5), "scale": (0.01, 20), "rotation": (-3600, 3600),
    "opacity": (0, 1), "volume": (0, 4), "pan": (-1, 1), "fade_in": (0, 600), "fade_out": (0, 600),
    "size": (0.005, 1), "radius": (0, 0.5), "stroke": (0, 0.5), "box_pad": (0, 2), "box_radius": (0, 1),
    "line_gap": (0.5, 3), "letter_gap": (-0.2, 1), "wrap": (0.1, 2), "trans_dur": (0.1, 5),
    "anim_in_dur": (0.05, 10), "anim_out_dur": (0.05, 10), "anim_loop_speed": (0.1, 5),
    "filter_amount": (0, 1), "chroma_sim": (0.01, 0.6), "chroma_smooth": (0, 0.5),
}
for _k in ("brightness", "contrast", "saturation", "temperature", "tint", "shadows", "highlights"):
    LIMITS[_k] = (-1, 1)
for _k in ("sharpen", "blur", "vignette", "grain", "effect_amount"):
    LIMITS[_k] = (0, 1)


def ease(u: float, how: str) -> float:
    u = min(1.0, max(0.0, u))
    if how == "lineal":
        return u
    if how == "entrada":
        return u * u * u
    if how == "salida":
        return 1 - (1 - u) ** 3
    if how == "salto":
        return 0.0 if u < 1 else 1.0
    return u * u * (3 - 2 * u)


@dataclass
class Clip:
    kind: str = "video"
    path: str = ""
    name: str = ""
    start: float = 0.0
    dur: float = 5.0
    src_in: float = 0.0
    media_dur: float = 0.0          # 0 = sin límite (imagen, texto, forma)
    has_audio: bool = False
    speed: float = 1.0
    reverse: bool = False
    # imagen
    x: float = 0.0                  # desplazamiento del centro, en anchos/altos del lienzo
    y: float = 0.0
    scale: float = 1.0
    rotation: float = 0.0
    opacity: float = 1.0
    fit: str = "contain"            # contain | cover | blur
    crop: list = field(default_factory=lambda: [0.0, 0.0, 0.0, 0.0])
    flip_h: bool = False
    flip_v: bool = False
    radius: float = 0.0
    blend: str = "normal"
    mask: str = ""                  # recorte hecho por la IA: video gris, o la foto ya sin fondo
    sound: str = ""                 # sonido que sustituye al del archivo (la voz limpia), con sus mismos tiempos
    # aspecto
    filter: str = ""
    filter_amount: float = 1.0
    brightness: float = 0.0
    contrast: float = 0.0
    saturation: float = 0.0
    temperature: float = 0.0
    tint: float = 0.0
    shadows: float = 0.0
    highlights: float = 0.0
    sharpen: float = 0.0
    blur: float = 0.0
    vignette: float = 0.0
    grain: float = 0.0
    effect: str = ""
    effect_amount: float = 0.5
    chroma: bool = False
    chroma_color: str = "#00d000"
    chroma_sim: float = 0.18
    chroma_smooth: float = 0.06
    # animación
    anim_in: str = ""
    anim_in_dur: float = 0.6
    anim_out: str = ""
    anim_out_dur: float = 0.6
    anim_loop: str = ""
    anim_loop_speed: float = 1.0
    trans: str = ""                 # transición con el clip de la izquierda
    trans_dur: float = 0.8
    keys: dict = field(default_factory=dict)    # {propiedad: [[t, valor, suavizado], …]}
    # sonido
    volume: float = 1.0
    muted: bool = False
    pan: float = 0.0
    fade_in: float = 0.0
    fade_out: float = 0.0
    voice: bool = False             # «Voz clara»: limpieza ligera al vuelo
    # texto
    text: str = ""
    font: str = "Montserrat"
    size: float = 0.09              # alto de letra respecto al alto del lienzo
    color: str = "#ffffff"
    color2: str = ""                # degradado
    bold: bool = True
    italic: bool = False
    align: str = "center"
    line_gap: float = 1.0
    letter_gap: float = 0.0
    wrap: float = 0.9
    stroke: float = 0.0
    stroke_color: str = "#000000"
    shadow: bool = True
    box_color: str = ""
    box_pad: float = 0.35
    box_radius: float = 0.25
    words: list = field(default_factory=list)   # [[ini, fin, palabra]] para resaltar al hablar
    word_color: str = ""
    subtitle: bool = False
    # forma
    shape: str = "rect"
    w: float = 1.0
    h: float = 1.0
    id: int = field(default_factory=lambda: next(_ids))

    @property
    def end(self) -> float:
        return self.start + self.dur

    @property
    def visual(self) -> bool:
        return self.kind != "audio"

    @property
    def sounds(self) -> bool:
        return self.kind in ("video", "audio") and self.has_audio and not self.muted and not self.reverse

    def value(self, prop: str, rel: float) -> float:
        """Valor de una propiedad animable en el segundo `rel` del clip."""
        ks = self.keys.get(prop)
        if not ks:
            return getattr(self, prop)
        if rel <= ks[0][0]:
            return ks[0][1]
        for (t0, v0, _), (t1, v1, how) in zip(ks, ks[1:]):
            if rel < t1:
                return v0 + (v1 - v0) * ease((rel - t0) / max(1e-6, t1 - t0), how)
        return ks[-1][1]

    def set_value(self, prop: str, rel: float, v: float) -> None:
        """Cambia una propiedad; si ya tiene fotogramas clave, crea o ajusta el de ese instante."""
        lo, hi = LIMITS[prop]
        v = min(hi, max(lo, v))
        if self.keys.get(prop):
            self.add_key(prop, rel, v)
        else:
            setattr(self, prop, v)

    def add_key(self, prop: str, rel: float, v: float | None = None, how: str = "suave") -> None:
        v = self.value(prop, rel) if v is None else v
        ks = [k for k in self.keys.get(prop, []) if abs(k[0] - rel) > 0.02]
        ant = next((k for k in self.keys.get(prop, []) if abs(k[0] - rel) <= 0.02), None)
        self.keys[prop] = sorted([*ks, [round(rel, 4), v, ant[2] if ant else how]], key=lambda k: k[0])

    def del_key(self, prop: str, rel: float) -> None:
        antes = self.value(prop, rel)
        ks = [k for k in self.keys.get(prop, []) if abs(k[0] - rel) > 0.02]
        if ks:
            self.keys[prop] = ks
        else:
            self.keys.pop(prop, None)
            setattr(self, prop, antes)

    def source_time(self, rel: float, frame: float = 0.0) -> float:
        """
        Segundo del archivo original que toca en el segundo `rel` del clip. `frame` es lo que dura un
        fotograma del proyecto: marcha atrás, el primero que se ve es el último del tramo, no el siguiente.
        """
        t = self.src_in + (self.dur - rel - frame if self.reverse else rel) * self.speed
        return min(max(0.0, t), max(0.0, self.media_dur - 0.001)) if self.media_dur else max(0.0, t)


@dataclass
class Track:
    kind: str = "video"             # video (todo lo que se ve) | audio
    name: str = ""
    muted: bool = False
    hidden: bool = False
    locked: bool = False
    volume: float = 1.0
    main: bool = False
    clips: list = field(default_factory=list)
    id: int = field(default_factory=lambda: next(_ids))

    def sort(self):
        self.clips.sort(key=lambda c: c.start)

    def at(self, t: float) -> Clip | None:
        # Los tiempos se suman y arrastran un resto (0,30000000000000004): sin margen, el corte enseña negro.
        return next((c for c in self.clips if c.start - 1e-4 <= t < c.end - 1e-4), None)

    def free(self, a: float, b: float, skip=()) -> bool:
        return all(c.end <= a + 1e-4 or c.start >= b - 1e-4 for c in self.clips if c.id not in skip)

    def prev(self, clip: Clip) -> Clip | None:
        """El clip pegado a la izquierda, con el que puede haber transición."""
        return next((c for c in self.clips if c is not clip and abs(c.end - clip.start) < 0.02), None)

    def cross(self, i: int) -> float:
        """Lo que dura la transición con la que entra el clip `i` (0: no hay). La misma para la imagen y el sonido."""
        c, a = (self.clips[i], self.clips[i - 1]) if 0 < i < len(self.clips) else (None, None)
        return min(c.trans_dur, a.dur * 1.8, c.dur * 1.8) if c and c.trans and self.joined(a, c) else 0.0

    @staticmethod
    def joined(a: Clip, b: Clip) -> bool:
        return abs(a.end - b.start) < 0.02

    def cuts(self) -> list:
        """Los clips que tienen otro pegado a la izquierda. De una pasada: con cientos de clips se nota."""
        return [b for a, b in zip(self.clips, self.clips[1:]) if self.joined(a, b)]


COLOR = re.compile(r"#(?:[0-9a-fA-F]{2})?[0-9a-fA-F]{6}")
BROKEN = "Este proyecto está dañado y no se puede leer."


def local(p: str, servers=()) -> str:
    """
    La ruta si es de este equipo; si no, "". Un proyecto ajeno no puede hacer que la app se conecte a
    nada: ni direcciones (http:, tcp:, concat:…) ni carpetas de red que no se hayan usado antes aquí.
    """
    if re.match(r"[\\/]([\\/]|\?\?)", p):          # Windows acepta las barras mezcladas: «/\equipo\carpeta»
        return p if server(p) in servers else ""
    return p if p.startswith("/") or re.match(r"[A-Za-z]:[\\/]", p) else ""


def server(p: str) -> str:
    """El equipo de una carpeta de red («\\\\nas\\videos» → «nas»); "" si la ruta no es de red."""
    m = re.match(r"[\\/]{2}([^\\/?.][^\\/]*)", p)
    return m[1].lower() if m else ""


class Strangers(ValueError):
    """El proyecto usa archivos de equipos de la red que esta persona no ha usado antes: hay que preguntarle."""

    def __init__(self, names):
        super().__init__(BROKEN)
        self.names = sorted(names)


def _clean(cls, d: dict):
    """Crea `cls` solo con campos conocidos, del tipo esperado y dentro de rango."""
    if not isinstance(d, dict):
        raise ValueError(BROKEN)
    obj = cls()
    for f in fields(cls):
        if f.name in ("id", "clips", "tracks") or f.name not in d:
            continue
        v, ref = d[f.name], getattr(obj, f.name)
        if isinstance(ref, bool):
            v = bool(v)
        elif isinstance(ref, (int, float)):
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
                continue
            lo, hi = LIMITS.get(f.name, (-1e6, 1e6))
            v = type(ref)(min(hi, max(lo, v)))
        elif isinstance(ref, str):
            if not isinstance(v, str):
                continue
            v = v.replace("\0", "")[:20000]
            if ("color" in f.name or f.name == "background") and (v or ref) and not COLOR.fullmatch(v):
                continue
        elif type(v) is not type(ref):
            continue
        setattr(obj, f.name, v)
    return obj


def _num(v) -> float:
    v = float(v)
    if not math.isfinite(v):
        raise ValueError
    return v


def clip_from_dict(d: dict) -> Clip:
    c = _clean(Clip, d)
    if c.kind not in KINDS:
        raise ValueError("clip desconocido")
    try:
        c.crop = [min(0.95, max(0.0, _num(v))) for v in c.crop[:4]]
        if len(c.crop) != 4 or c.crop[0] + c.crop[2] > 0.98 or c.crop[1] + c.crop[3] > 0.98:
            raise ValueError
    except (TypeError, ValueError):
        c.crop = [0.0] * 4
    claves = {}
    for p, ks in c.keys.items():
        if p in ANIMABLE and isinstance(ks, list):
            lo, hi = LIMITS[p]
            try:
                claves[p] = sorted(([_num(k[0]), min(hi, max(lo, _num(k[1]))),
                                     k[2] if k[2] in EASES else "suave"] for k in ks[:2000]),
                                   key=lambda k: k[0])
            except (TypeError, ValueError, IndexError):
                pass
    c.keys = {p: ks for p, ks in claves.items() if ks}
    try:
        c.words = [[_num(a), _num(b), str(s)[:200]] for a, b, s in c.words[:500]]
    except (TypeError, ValueError):
        c.words = []
    c.chroma_color = "#" + c.chroma_color[-6:]
    return c


FORMATS = {"16:9": (1920, 1080), "9:16": (1080, 1920), "1:1": (1080, 1080),
           "4:5": (1080, 1350), "4:3": (1440, 1080), "21:9": (2560, 1080)}


@dataclass
class Project:
    name: str = ""
    width: int = 1920
    height: int = 1080
    fps: float = 30.0
    background: str = "#000000"
    tracks: list = field(default_factory=list)
    media: list = field(default_factory=list)       # rutas de la biblioteca
    markers: list = field(default_factory=list)

    @classmethod
    def new(cls, fmt: str = "16:9", fps: float = 30.0) -> "Project":
        w, h = FORMATS[fmt]
        return cls(width=w, height=h, fps=fps, tracks=[Track("video", main=True), Track("audio")])

    # ── consultas ────────────────────────────────────────────────────────
    @property
    def duration(self) -> float:
        return max((c.end for t in self.tracks for c in t.clips), default=0.0)

    @property
    def main(self) -> Track:
        return next(t for t in self.tracks if t.main)

    def clips(self):
        return (c for t in self.tracks for c in t.clips)

    def clip(self, cid: int) -> Clip | None:
        return next((c for c in self.clips() if c.id == cid), None)

    def track_of(self, clip: Clip) -> Track | None:
        return next((t for t in self.tracks if any(c is clip for c in t.clips)), None)

    def snap(self, t: float) -> float:
        return round(max(0.0, t) * self.fps) / self.fps

    def edges(self, skip=()) -> list[float]:
        """Tiempos a los que se pegan los clips (el imán)."""
        out = {0.0, *self.markers}
        for c in self.clips():
            if c.id not in skip:
                out |= {c.start, c.end}
        return sorted(out)

    # ── edición ──────────────────────────────────────────────────────────
    def new_track(self, kind: str) -> Track:
        tr = Track(kind)
        if kind == "video":
            self.tracks.insert(0, tr)
        else:
            self.tracks.append(tr)
        return tr

    def place(self, clip: Clip, track: Track | None = None) -> Track:
        """Pone el clip en `track` si cabe; si no, en otra pista libre o en una nueva."""
        kind = "video" if clip.visual else "audio"
        a, b = clip.start, clip.end
        sirve = [t for t in self.tracks if t.kind == kind and not t.locked]
        if track not in sirve or not track.free(a, b, (clip.id,)):
            encima = kind == "video" and (clip.kind in ("text", "shape") or track is not None)
            orden = [t for t in sirve if not (encima and t.main)]
            if kind == "video":
                orden = orden[::-1]
            track = next((t for t in orden if t.free(a, b, (clip.id,))), None) or self.new_track(kind)
        track.clips.append(clip)
        track.sort()
        return track

    def append_main(self, clip: Clip) -> None:
        clip.start = max((c.end for c in self.main.clips), default=0.0)
        self.main.clips.append(clip)

    def insert_main(self, clip: Clip, t: float) -> None:
        """Mete el clip en la pista principal empujando lo que viene después."""
        m = self.main
        en = m.at(t)
        if en:
            t = en.start if t - en.start < en.end - t else en.end
        for c in m.clips:
            if c.start >= t - 1e-4:
                c.start += clip.dur
        clip.start = t
        m.clips.append(clip)
        m.sort()

    def close_gaps(self, track: Track) -> None:
        t = 0.0
        for c in track.clips:
            c.start = t
            t = c.end

    def remove(self, clips: list[Clip], ripple: bool = False) -> None:
        for c in clips:
            tr = self.track_of(c)
            if not tr or tr.locked:
                continue
            tr.clips = [x for x in tr.clips if x is not c]
            if ripple:
                for x in tr.clips:
                    if x.start >= c.end - 1e-4:
                        x.start = max(0.0, x.start - c.dur)
        self.prune()

    def prune(self) -> None:
        """Quita las pistas vacías que sobran (queda la principal y una de audio)."""
        audio = [t for t in self.tracks if t.kind == "audio"]
        self.tracks = [t for t in self.tracks if t.clips or t.main or (t is audio[0] if audio else False)]

    def split(self, clip: Clip, t: float) -> Clip | None:
        """Parte el clip en `t`. Devuelve la mitad derecha."""
        t = self.snap(t)
        rel = t - clip.start
        if rel < MIN_DUR or clip.dur - rel < MIN_DUR:
            return None
        b = copy.deepcopy(clip)
        b.id = next(_ids)
        b.start, b.dur = t, clip.dur - rel
        if clip.reverse:
            clip.src_in += b.dur * clip.speed
        else:
            b.src_in = clip.src_in + rel * clip.speed
        b.trans, b.anim_in, b.fade_in = "", "", 0.0
        for p, ks in clip.keys.items():
            v = clip.value(p, rel)
            b.keys[p] = [[0.0, v, "suave"]] + [[k[0] - rel, k[1], k[2]] for k in ks if k[0] > rel + 0.02]
        clip.keys = {p: [k for k in ks if k[0] < rel - 0.02] + [[rel, clip.value(p, rel), "suave"]]
                     for p, ks in clip.keys.items()}
        b.words = [[w[0] - rel, w[1] - rel, w[2]] for w in clip.words if w[0] >= rel]
        clip.words = [w for w in clip.words if w[0] < rel]
        clip.dur, clip.anim_out, clip.fade_out = rel, "", 0.0
        tr = self.track_of(clip)
        tr.clips.append(b)
        tr.sort()
        return b

    def trim(self, clip: Clip, left: bool, t: float, ripple: bool = False) -> None:
        """Arrastra un borde hasta el tiempo `t`, sin pisar vecinos ni pasarse del archivo."""
        tr = self.track_of(clip)
        t = round(t * self.fps) / self.fps
        if left:
            # Con lo demás pegado detrás, el clip crece hacia la derecha: su principio no se mueve y no hay tope en 0.
            lo = -math.inf if ripple else max((c.end for c in tr.clips if c is not clip and c.end <= clip.start + 1e-4),
                                              default=0.0)
            if clip.media_dur:
                resto = (clip.media_dur - clip.src_in - clip.dur * clip.speed if clip.reverse else clip.src_in)
                lo = max(lo, clip.start - max(0.0, resto) / clip.speed)
            t = min(max(t, lo), clip.end - MIN_DUR)
            d = t - clip.start
            if not clip.reverse:
                clip.src_in = max(0.0, clip.src_in + d * clip.speed)
            clip.dur -= d
            clip.keys = {p: [[k[0] - d, k[1], k[2]] for k in ks] for p, ks in clip.keys.items()}
            clip.words = [[w[0] - d, w[1] - d, w[2]] for w in clip.words]
            if ripple:
                for c in tr.clips:
                    if c.start > clip.start:
                        c.start -= d
            else:
                clip.start = t
        else:
            hi = math.inf if ripple else min((c.start for c in tr.clips if c is not clip and c.start >= clip.end - 1e-4),
                                             default=math.inf)
            if clip.media_dur:
                resto = clip.src_in if clip.reverse else clip.media_dur - clip.src_in - clip.dur * clip.speed
                hi = min(hi, clip.end + max(0.0, resto) / clip.speed)
            t = max(min(t, hi), clip.start + MIN_DUR)
            d = t - clip.end
            if clip.reverse:
                clip.src_in = max(0.0, clip.src_in - d * clip.speed)
            if ripple:
                for c in tr.clips:
                    if c.start >= clip.end - 1e-4 and c is not clip:
                        c.start += d
            clip.dur += d

    def set_speed(self, clip: Clip, speed: float, ripple: bool = False) -> None:
        lo, hi = LIMITS["speed"]
        speed = min(hi, max(lo, speed))
        nuevo = max(MIN_DUR, self.snap(clip.dur * clip.speed / speed))
        tr = self.track_of(clip)
        sig = min((c.start for c in tr.clips if c.start >= clip.end - 1e-4 and c is not clip), default=None)
        k = nuevo / clip.dur
        fin = clip.end
        clip.keys = {p: [[q[0] * k, q[1], q[2]] for q in ks] for p, ks in clip.keys.items()}
        clip.speed, clip.dur = speed, nuevo
        # Si pasa a durar más, se empuja lo que sigue: nunca se pisa.
        empuje = clip.end - fin if ripple else max(0.0, clip.end - sig) if sig is not None else 0.0
        if empuje:
            for c in tr.clips:
                if c is not clip and c.start >= fin - 1e-4:
                    c.start += empuje

    def cut_segments(self, clip: Clip, segs: list[tuple[float, float]]) -> list[Clip]:
        """Deja del clip solo los tramos `segs` (segundos del archivo) y cierra los huecos."""
        tr = self.track_of(clip)
        a0, a1 = clip.src_in, clip.src_in + clip.dur * clip.speed
        nuevos, t = [], clip.start
        for a, b in segs:
            a, b = max(a, a0), min(b, a1)
            dur = self.snap((b - a) / clip.speed)
            if dur < 2 / self.fps:
                continue
            n = copy.deepcopy(clip)
            n.id = next(_ids)
            n.start, n.dur, n.src_in, n.keys, n.words = t, dur, a, {}, []
            n.trans = n.anim_in = n.anim_out = n.anim_loop = ""
            n.fade_in = n.fade_out = 0.0
            nuevos.append(n)
            t += dur
        if not nuevos:
            return []
        nuevos[0].trans, nuevos[0].anim_in, nuevos[0].fade_in = clip.trans, clip.anim_in, clip.fade_in
        nuevos[-1].anim_out, nuevos[-1].fade_out = clip.anim_out, clip.fade_out
        quita = clip.end - t
        for c in tr.clips:
            if c is not clip and c.start >= clip.end - 1e-4:
                c.start -= quita
        tr.clips = [c for c in tr.clips if c is not clip] + nuevos
        tr.sort()
        return nuevos

    # ── lo de encima sigue a lo de abajo ─────────────────────────────────
    def anchors(self, order: bool = False) -> list:
        """
        A qué instante del VIDEO está pegado cada texto, imagen o sonido suelto.
        Se pide antes de cortar en la pista principal y se pasa a `follow` después:
        al quitar un silencio, los subtítulos no se descolocan.
        El sonido que sigue más allá de su clip (música, narración) no es de ese clip: puesto al
        principio se queda ahí, y tampoco se va con él al cambiar el orden (`order`).
        """
        m, out = self.main, []
        for tr in self.tracks:
            if tr is m or tr.locked:
                continue
            for c in tr.clips:
                b, uno = m.at(c.start), 1.5 / self.fps
                if b and not (not c.visual and c.end > b.end + uno and (order or c.start < uno)):
                    out.append((c, b.id, b.path, b.source_time(c.start - b.start), c.start - b.start, c.start))
        return out

    def follow(self, anchors: list) -> None:
        m, tocadas = self.main, set()
        pista = {id(c): tr for tr in self.tracks for c in tr.clips}
        por_id, por_ruta = {b.id: b for b in m.clips}, {}
        for b in m.clips:
            por_ruta.setdefault(b.path, []).append(b)
        for c, cid, path, src, rel, antes in anchors:
            tr = pista.get(id(c))
            if tr is None or tr is m:
                continue
            mejor = None
            suyo = [por_id[cid]] if cid in por_id else []
            for b in suyo + (por_ruta.get(path, []) if path else []):
                if b.media_dur:
                    s0, s1 = b.src_in, b.src_in + b.dur * b.speed
                    lejos = max(s0 - src, src - s1, 0.0)
                    d = (b.src_in + b.dur * b.speed - src if b.reverse else src - b.src_in) / b.speed
                else:
                    lejos, d = max(0.0, rel - b.dur), rel
                nota = (round(lejos, 3), b.id != cid)
                if mejor is None or nota < mejor[0]:
                    mejor = nota, b.start + min(max(0.0, d), max(0.0, b.dur - 1 / self.fps))
                    if nota == (0, False):      # sigue en su clip: no hay nada mejor que buscar
                        break
            if mejor and abs(mejor[1] - antes) > 1e-4:
                c.start = self.snap(mejor[1])
                tocadas.add(tr.id)
        for tr in self.tracks:
            if tr.id in tocadas:
                self._untangle(tr)

    def _untangle(self, tr: Track) -> None:
        """Si al moverse dos clips se pisan: se acorta el primero o, si no da, se empuja el segundo."""
        tr.sort()
        for a, b in zip(tr.clips, tr.clips[1:]):
            if a.end > b.start + 1e-4:
                if b.start - a.start >= 0.3:
                    a.dur = b.start - a.start
                else:
                    b.start = a.end

    # ── guardar y abrir ──────────────────────────────────────────────────
    def to_dict(self) -> dict:
        d = asdict(self)
        base = _defaults()
        for tr in d["tracks"]:
            tr["clips"] = [{k: v for k, v in c.items() if k == "id" or v != base[k]} for c in tr["clips"]]
        return {"app": "ClearCut", "version": VERSION, **d}

    @classmethod
    def from_dict(cls, d: dict, keep_ids: bool = False) -> "Project":
        if not isinstance(d, dict) or d.get("app") != "ClearCut":
            raise ValueError("Este archivo no es un proyecto de ClearCut.")
        if not isinstance(d.get("version"), int) or d["version"] > VERSION:
            raise ValueError("Este proyecto se hizo con una versión más nueva de ClearCut.")
        p = _clean(cls, d)
        p.width = min(7680, max(64, int(p.width))) // 2 * 2
        p.height = min(7680, max(64, int(p.height))) // 2 * 2
        p.fps = min(120.0, max(5.0, p.fps))
        p.media = [m for m in p.media if isinstance(m, str)][:5000]
        p.markers = [float(m) for m in p.markers if isinstance(m, (int, float)) and math.isfinite(m)][:1000]
        total = 0
        pistas = d.get("tracks") or []
        if not isinstance(pistas, list):
            raise ValueError(BROKEN)
        for td in pistas:
            tr = _clean(Track, td)
            tr.kind = "audio" if tr.kind == "audio" else "video"
            tr.volume = min(4.0, max(0.0, tr.volume))
            clips = td.get("clips") or []
            if not isinstance(clips, list):
                raise ValueError(BROKEN)
            total += len(clips)
            if total > MAX_CLIPS and not keep_ids:
                raise ValueError("El proyecto tiene demasiados clips.")
            for cd in clips:
                c = clip_from_dict(cd)
                if keep_ids:
                    c.id = cd["id"]
                tr.clips.append(c)
            if keep_ids:
                tr.id = td["id"]
            tr.sort()
            p.tracks.append(tr)
        principales = [t for t in p.tracks if t.main and t.kind == "video"]
        for t in p.tracks:
            t.main = bool(principales) and t is principales[0]
        if not principales:
            i = max((i for i, t in enumerate(p.tracks) if t.kind == "video"), default=None)
            if i is None:
                p.tracks.insert(0, Track("video", main=True))
            else:
                p.tracks[i].main = True
        return p

    def clone(self) -> "Project":
        """Copia para los hilos de imagen y sonido, que nunca tocan el original."""
        p = copy.copy(self)
        p.tracks = [copy.copy(t) for t in self.tracks]
        for t in p.tracks:
            t.clips = [copy.copy(c) for c in t.clips]
            for c in t.clips:
                c.keys = {k: list(v) for k, v in c.keys.items()}
        return p

    origin = ""         # en una copia de rescate: el archivo del proyecto

    def save(self, path: str, origin: str = "") -> None:
        """Guarda de una vez: si se corta la luz, queda el archivo anterior entero."""
        d = self.to_dict()
        if origin:
            d["origin"] = origin
        carpeta = os.path.dirname(os.path.abspath(path))
        # Rutas relativas además de las absolutas: el proyecto se puede mover con sus archivos.
        d["rel"] = {p: os.path.relpath(p, carpeta).replace(os.sep, "/") for p in {*self.media, *(p for c in self.clips() for p in (c.path, c.sound, c.mask))}
                    if p and os.path.splitdrive(p)[0] == os.path.splitdrive(carpeta)[0]}
        fd, tmp = tempfile.mkstemp(dir=carpeta, prefix=".clearcut-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(d, f)         # solo ASCII: un nombre de archivo raro (no UTF-8) también se guarda
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)

    @classmethod
    def load(cls, path: str, servers=()) -> "Project":
        """`servers`: equipos de la red de los que esta persona ya usó archivos."""
        if os.path.getsize(path) > MAX_FILE:
            raise ValueError("El archivo es demasiado grande para ser un proyecto.")
        with open(path, encoding="utf-8") as f:
            try:
                d = json.load(f)
            except (ValueError, RecursionError):
                raise ValueError(BROKEN) from None
        p = cls.from_dict(d)
        rel = d.get("rel") if isinstance(d.get("rel"), dict) else {}
        carpeta = os.path.dirname(os.path.abspath(path))
        servers = {*servers, server(carpeta)} - {""}

        ajenos = set()

        def busca(r: str) -> str:
            v, q = local(r, servers), rel.get(r)
            if isinstance(q, str) and not (v and os.path.exists(v)):
                q = local(os.path.normpath(os.path.join(carpeta, q)), servers)
                if q and os.path.exists(q):
                    return q
            if not v and server(r):
                ajenos.add(server(r))
            return v
        p.media = [m for m in map(busca, p.media) if m]
        for c in p.clips():
            c.path, c.sound, c.mask = busca(c.path), busca(c.sound), busca(c.mask)
        if ajenos:              # ni se abren ni se borran del proyecto
            raise Strangers(ajenos)
        p.origin = d["origin"] if isinstance(d.get("origin"), str) else ""
        return p


_base = None


def _defaults() -> dict:
    global _base
    if _base is None:
        _base = asdict(Clip(id=0))
    return _base


class History:
    """Deshacer y rehacer con fotos comprimidas del proyecto."""

    MAX = 200

    def __init__(self, project: Project):
        self.past, self.future = [self._pack(project)], []

    @staticmethod
    def _pack(p: Project) -> bytes:
        return zlib.compress(json.dumps(p.to_dict()).encode(), 1)

    @staticmethod
    def _unpack(b: bytes) -> Project:
        return Project.from_dict(json.loads(zlib.decompress(b)), keep_ids=True)

    def commit(self, p: Project) -> bool:
        b = self._pack(p)
        if b == self.past[-1]:
            return False
        self.past = [*self.past, b][-self.MAX:]
        self.future.clear()
        return True

    def _top(self) -> Project:
        p = self._unpack(self.past[-1])
        self.same(p)
        return p

    def same(self, p: Project) -> None:
        """El proyecto es el de antes escrito de otra forma (90 → 90.0, otro nombre): no cuenta como cambio."""
        self.past[-1] = self._pack(p)

    def undo(self) -> Project | None:
        if len(self.past) < 2:
            return None
        self.future.append(self.past.pop())
        return self._top()

    def redo(self) -> Project | None:
        if not self.future:
            return None
        self.past.append(self.future.pop())
        return self._top()
