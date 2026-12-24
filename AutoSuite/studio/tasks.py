"""
Los ayudantes: trabajos que se hacen solos sobre los clips del proyecto.

Cada uno pregunta lo justo, lanza el trabajo en su propio proceso (`jobs.py`) y,
al acabar, aplica el resultado como UN paso que se puede deshacer. Mientras
tanto se puede seguir editando: los clips se buscan otra vez por su número.
"""

import copy
import os
import re

from PySide6.QtCore import QObject, QStandardPaths

from core import components, performance, settings
from core.i18n import t
from modules import power
from studio import presets
from studio.forms import ask, choose, form, group, num, open_files, pick, seg, yes
from studio.jobs import free_name
from studio.media import kind_of
from studio.model import Clip, _ids
from studio.style import clock

CARDS = [
    ("Con palabras", [
        ("asistente", "magic", "Editar con IA", "Pide lo que quieras a ChatGPT, Claude, Gemini u otra. Ves los cambios antes de hacerlos."),
    ]),
    ("Voz y sonido", [
        ("limpiar", "mic", "Limpiar la voz", "Quita ruido, eco y respiraciones y deja el volumen parejo."),
        ("silencios", "silence", "Quitar silencios", "Corta las pausas y junta lo que hablas."),
        ("bajar", "wave", "Bajar la música al hablar", "Donde hay voz, la música baja sola."),
        ("ajustar", "music", "Ajustar la música al video", "La alarga o la acorta al ritmo, sin que se note."),
        ("grabar", "mic", "Grabar mi voz", "Narra mientras ves el video."),
        ("pistas", "cut", "Separar voz y música", "Saca la voz de una canción o de un video, cada una en su pista."),
    ]),
    ("Textos", [
        ("subtitulos", "sub", "Subtítulos automáticos", "Escribe lo que se dice, con sus tiempos. Todo en tu equipo."),
    ]),
    ("Imagen", [
        ("vertical", "resize", "Versión vertical", "Para TikTok, Reels y Shorts, con un clic."),
        ("fondo", "person", "Quitar el fondo", "Recorta a la persona sin pantalla verde."),
        ("ampliar", "star", "Mejorar resolución", "Da más detalle a fotos y videos pequeños."),
        ("congelar", "camera", "Congelar el instante", "Deja quieta la imagen dos segundos."),
    ]),
]
AI = ("subtitulos", "fondo", "pistas", "ampliar")       # los que bajan un modelo la primera vez


def works_dir() -> str:
    """Donde queda lo que hacen los ayudantes: a la vista, no dentro de la app."""
    base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.MoviesLocation) or os.path.expanduser("~")
    d = os.path.join(base, "ClearCut", t("Archivos de los proyectos"))
    os.makedirs(d, exist_ok=True)
    return d


def work_file(path: str, what: str, ext: str) -> str:
    nom = re.sub(r"[^\w .()-]", "_", os.path.splitext(os.path.basename(path))[0])[:80]
    return free_name(os.path.join(works_dir(), f"{nom} ({what}){ext}"))


def heard(c: Clip, segs) -> list[tuple[float, float]]:
    """De segundos del archivo a segundos del proyecto, solo lo que el clip deja oír."""
    a0, a1 = c.src_in, c.src_in + c.dur * c.speed
    return [(c.start + (max(a, a0) - a0) / c.speed, c.start + (min(b, a1) - a0) / c.speed)
            for a, b in segs if b > a0 and a < a1]


def duck_keys(c: Clip, spans, drop: float, gap: float = .9, ramp: float = .3) -> list:
    """Fotogramas clave de volumen: baja `drop` (0-1) en los tramos `spans` del proyecto."""
    juntos = []
    for a, b in sorted(spans):
        if juntos and a - juntos[-1][1] < gap:
            juntos[-1][1] = max(b, juntos[-1][1])
        else:
            juntos.append([a, b])
    v, bajo, ks = c.volume, c.volume * (1 - drop), []
    for a, b in juntos:
        a, b = a - c.start, b - c.start
        if b <= 0 or a >= c.dur:
            continue
        ks += [[0.0, bajo, "suave"]] if a - ramp <= 0 else [[a - ramp, v, "suave"], [a, bajo, "suave"]]
        ks += [[c.dur, bajo, "suave"]] if b + ramp >= c.dur else [[b, bajo, "suave"], [b + ramp, v, "suave"]]
    return [[round(x, 3), round(y, 4), e] for x, y, e in ks]


def model_field(task: str):
    """Elegir calidad, con lo que hay que bajar a la vista."""
    q = power.QUALITY[task]
    ops = {k: t(v[0]) for k, v in q.items()}
    return pick("quality", "Calidad", power.default(task, performance.level()), ops)


def model_note(task: str, extra=None):
    def f(v):
        q = v.get("quality", next(iter(power.QUALITY[task])))
        mb, ram = power.pending_mb(task, q), power.QUALITY[task][q][2]
        s = []
        if mb >= 1:
            s.append(t("La primera vez descarga {mb} MB; después funciona sin internet.").format(mb=round(mb)))
        if performance.ram_gb() < ram - .6:
            s.append(t("Esta calidad pide {gb} GB de memoria: en este equipo puede fallar o ir muy lenta.").format(gb=ram))
        s += [x for x in [extra(v)] if x] if extra else []
        return "\n".join(s)
    return f


def voice_ai_note() -> str:
    """El limpiador de voz con IA no viene dentro: se avisa antes de la primera vez."""
    return "" if components.deep_filter(install=False) else t("La primera vez descarga un programa de unos 36 MB; después funciona sin internet.")


def _src(c: Clip) -> str:
    return c.sound if c.sound and os.path.exists(c.sound) else c.path


class Mark:
    """
    Los clips de un trabajo, tal como estaban al pedirlo. Al acabar, `now()` los encuentra aunque
    entre medias se hayan movido o partido, y deja fuera los que se quitaron o ya usan otro archivo.
    """

    def __init__(self, doc, clips, src=lambda c: c.path):
        self.doc, self.src, self.opened, self.top = doc, src, doc.opened, next(_ids)
        self.was = {c.id: copy.copy(c) for c in clips}

    def now(self) -> list[Clip]:
        if self.doc.opened != self.opened:      # ya hay otro proyecto abierto: sus números no son estos
            return []
        rutas = {self.src(c) for c in self.was.values()}
        return [c for c in self.doc.project.clips()
                if (self.src(c) == self.src(self.was[c.id]) if c.id in self.was else c.id > self.top and self.src(c) in rutas)]


def relocate(lines, mark: Mark) -> list:
    """
    Los subtítulos se escribieron con el montaje de antes: lleva cada línea a donde está ahora lo que
    se dice en ella, y quita las de los trozos que ya no están.
    """
    def pinta(cs):
        return [(c.id, c.start, c.dur, c.src_in, c.speed) for c in cs]
    antes, ahora, r = list(mark.was.values()), mark.now(), []
    if sorted(pinta(antes)) == sorted(pinta(ahora)):
        return lines
    for a, b, texto, palabras in lines:
        m = (a + b) / 2
        o = min(antes, key=lambda c: max(c.start - m, m - c.end, 0))
        s = o.src_in + (m - o.start) * o.speed
        n = next((c for c in ahora if mark.src(c) == mark.src(o) and c.src_in - .05 <= s <= c.src_in + c.dur * c.speed + .05), None)
        if n:
            def lleva(x, o=o, n=n):
                x = n.start + (o.src_in + (x - o.start) * o.speed - n.src_in) / n.speed
                return min(max(x, n.start), n.end)
            r.append((lleva(a), lleva(b), texto, [(lleva(w[0]), lleva(w[1]), w[2]) for w in palabras]))
    return sorted(r, key=lambda x: x[0])


class Tasks(QObject):
    def __init__(self, window, doc, jobs, player, library):
        super().__init__(window)
        self.win, self.doc, self.jobs, self.player, self.library = window, doc, jobs, player, library
        self.said = (0, [])         # lo hablado con la IA, y en qué proyecto

    def run(self, key: str):
        getattr(self, "do_" + key)()

    def tags(self):
        """Pone en las tarjetas lo que falta por descargar."""
        for k in AI:
            q = settings.get(f"form.{k}", {}).get("quality", power.default(k, performance.level()))
            mb = power.pending_mb(k, q if q in power.QUALITY[k] else next(iter(power.QUALITY[k])))
            self.library.set_card(k, t("Descarga {mb} MB la primera vez").format(mb=round(mb)) if mb >= 1 else "")

    # ── elegir clips ─────────────────────────────────────────────────────
    def say(self, text: str, bad: bool = False):
        self.doc.notice.emit(text, bad)

    def pick(self, ok, msg: str) -> list[Clip]:
        cs = [c for c in self.doc.target() if ok(c) and not self.doc.locked(c)]
        if not cs:
            self.say(msg, True)
        return cs

    def alive(self, mark: Mark, path: str = "") -> list[Clip]:
        """Los clips del trabajo que siguen ahí. Si no queda ninguno se dice, y dónde quedó lo que se hizo."""
        cs = mark.now()
        if not cs:
            s = t("Mientras tanto se quitó o se cambió ese clip: no hay dónde aplicarlo.")
            self.say(s + (" " + t("El archivo quedó en {d}").format(d=path) if path else ""))
        return cs

    def voices(self) -> list[Clip]:
        """Los clips donde se supone que alguien habla."""
        def oye(cs):
            return [c for c in cs if c.sounds and not self.doc.project.track_of(c).muted]
        return (oye(self.doc.clips()) or oye(self.doc.project.main.clips) or oye(self.doc.project.clips()))

    # ── con palabras ─────────────────────────────────────────────────────
    def do_asistente(self):
        from studio.assistant import open_assistant
        if not (self.doc.project.media or self.doc.project.clips()):
            return self.say(t("Primero añade un video: la IA trabaja con lo que haya en el proyecto."), True)
        self.player.pause()
        if self.said[0] != self.doc.opened:
            self.said = self.doc.opened, []
        for k in open_assistant(self.win, self.doc, self.said[1]):
            self.run(k)

    # ── voz ──────────────────────────────────────────────────────────────
    def do_limpiar(self):
        cs = self.pick(lambda c: c.kind in ("video", "audio") and c.has_audio, t("Elige un clip que tenga sonido."))
        if not cs:
            return
        lento = performance.level() == "ligero"
        v = form(self.win, t("Limpiar la voz"), t("El original no se toca: puedes volver a él cuando quieras."), "limpiar", [
            group("", seg("how", "Cómo", "ia", {"ia": "Con IA", "fast": "Rápida, sin IA"}),
                  seg("power", "Cuánto ruido quita", "45", {"25": "Suave", "45": "Normal", "100": "Máximo"},
                      show=lambda v: v["how"] == "ia"),
                  yes("breaths", "Bajar las respiraciones", True),
                  yes("tone", "Mejorar el tono de la voz", True),
                  yes("level", "Dejar el volumen parejo", True))], t("Limpiar"),
            lambda v: "\n".join(filter(None, (lento and t("En este equipo tarda alrededor del doble de lo que dura el archivo. Puedes "
                                                          "seguir editando."), voice_ai_note()))) if v["how"] == "ia" else "")
        if not v:
            return
        cc = {"enable_ai": v["how"] == "ia", "df_atten_lim": v["power"], "enable_reafir": v["how"] == "fast",
              "remove_breaths": v["breaths"]}
        if not v["tone"]:
            cc.update(eq_box_gain="0", eq_mud_gain="0", eq_air_gain="0", deesser_intensity="0")
        if not v["level"]:
            cc.update(compand_points="", loudness_i="")
        for path in dict.fromkeys(c.path for c in cs):
            mark = Mark(self.doc, [c for c in cs if c.path == path])
            self.jobs.run("sonido", {"path": path, "cc": cc, "mx": {"split_audio_format": "wav16"}, "sound": "audio_only",
                                     "output": "audio", "align": True}, t("Limpiar la voz"),
                          lambda r, m=mark: self._cleaned(m, r[0]), out=work_file(path, t("voz limpia"), ".wav"), inputs=[path])

    def _cleaned(self, mark, path):
        cs = self.alive(mark, path)
        for c in cs:
            c.sound, c.voice = path, False
        if cs:
            self.doc.commit()
            self.say(t("Voz limpia. Para comparar, usa «Volver al sonido original»."))

    def do_limpiar_no(self):
        for c in self.doc.free(self.doc.target()):
            c.sound = ""
        self.doc.commit()

    def do_silencios(self):
        cs = self.pick(lambda c: c.sounds, t("Elige un clip que tenga voz."))
        if not cs:
            return
        v = form(self.win, t("Quitar silencios"), t("Corta las pausas y junta lo que queda. Se puede deshacer."), "silencios", [
            group("", num("margin", "Aire que deja al cortar", .4, .05, 1, " s", 2, "Si corta el final de las palabras, súbelo."),
                  num("silence", "Pausas de más de", .35, .1, 2, " s", 2),
                  num("pct", "Sensibilidad", 4, 1, 15, " %", 0, "Más alta corta más: también los susurros."))], t("Cortar"))
        if not v:
            return
        mark = Mark(self.doc, cs, _src)
        self.jobs.run("voz", {"paths": list({_src(c) for c in cs}), **v}, t("Quitar silencios"), lambda r: self._silences(mark, r))

    def _silences(self, mark, r):
        cs = self.alive(mark)
        if not cs:
            return
        s, n = 0.0, 0
        with self.doc.edit():
            for c in cs:
                segs = r.get(_src(c), {}).get("segs")
                if segs:
                    antes = self.doc.project.duration
                    n += len(self.doc.project.cut_segments(c, segs)) - 1
                    s += antes - self.doc.project.duration
        if n > 0 or s > .05:
            self.say(t("Listo: {n} cortes y {s} menos.").format(n=max(1, n), s=clock(s)))
        else:
            self.say(t("No hay pausas que quitar con estos ajustes."))

    def do_bajar(self):
        cs = [c for c in self.doc.clips() if c.sounds] or [c for c in self.doc.project.clips() if c.kind == "audio" and c.sounds]
        pistas = {self.doc.project.track_of(c).id for c in cs}
        if not cs or len(pistas) > 1 and not self.doc.clips():
            return self.say(t("Elige primero el clip de la música."), True)
        voces = [c for c in self.doc.project.clips() if c.sounds and self.doc.project.track_of(c).id not in pistas
                 and any(c.start < m.end and c.end > m.start for m in cs)]
        if not voces:
            return self.say(t("No hay otro clip con voz a la vez que esta música."), True)
        v = form(self.win, t("Bajar la música al hablar"), "", "bajar",
                 [group("", num("drop", "Cuánto baja", .75, .2, 1, " %", k=100))], t("Aplicar"))
        if not v:
            return
        musica, voz = Mark(self.doc, cs), Mark(self.doc, voces, _src)
        self.jobs.run("voz", {"paths": list({_src(c) for c in voces}), "margin": .15}, t("Bajar la música al hablar"),
                      lambda r: self._duck(musica, voz, r, v["drop"]))

    def _duck(self, musica, voz, r, drop):
        cs = self.alive(musica) and self.alive(voz) and musica.now()
        if not cs:
            return
        tramos = [x for c in voz.now() for x in heard(c, r.get(_src(c), {}).get("segs", []))]
        hay = False
        for c in cs:
            ks = duck_keys(c, tramos, drop)
            if ks:      # sin voz encima se queda como estaba: el volumen quizá lo movió la persona a mano
                c.keys["volume"], hay = ks, True
        self.doc.commit()
        self.say(t("La música baja sola donde hay voz.") if hay else t("No se encontró voz en esa parte."), not hay)

    def do_ajustar(self):
        cs = self.pick(lambda c: c.kind == "audio" and c.media_dur, t("Elige el clip de la música."))
        if not cs:
            return
        c = cs[0]
        fin = max((x.end for x in self.doc.project.clips() if x.visual), default=0)
        resto = round(fin - c.start, 2)
        v = form(self.win, t("Ajustar la música al video"), t("Repite o quita compases completos: no cambia la velocidad."), "ajustar", [
            group("", *([seg("to", "", "video", {"video": "Hasta el final del video", "time": "Otra duración"})] if resto > 5 else []),
                  num("minutes", "Minutos", 3, .2, 120, " min", 1, curve=2, show=lambda v: v.get("to") != "video"),
                  num("fade_out", "Final suave", 2, 0, 10, " s", 1))], t("Ajustar"))
        if not v:
            return
        dur = resto if v.get("to") == "video" else v["minutes"] * 60
        self.jobs.run("musica", {"path": c.path, "cfg": {"target_duration": dur, "fade_out": v["fade_out"]}},
                      t("Ajustar la música"), lambda r, m=Mark(self.doc, [c]): self._fitted(m, r, dur),
                      out=work_file(c.path, clock(dur).replace(":", "-"), ".wav"), inputs=[c.path])

    def _fitted(self, mark, path, dur):
        for c in self.alive(mark, path)[:1]:
            with self.doc.edit(False) as p:
                c.path, c.sound, c.src_in, c.speed, c.dur, c.media_dur, c.fade_out = path, "", 0.0, 1.0, dur, dur, 0.0
                c.keys = {}
                tr = p.track_of(c)
                if not tr.free(c.start, c.end, (c.id,)):        # más larga que su hueco: a una pista libre
                    tr.clips.remove(c)
                    p.place(c)
            self.say(t("La música ya dura {s}.").format(s=clock(dur)))

    def do_grabar(self):
        from studio.record import Recorder
        d = Recorder(self.win, self.doc, self.player, work_file(t("Mi voz.wav"), t("grabación"), ".wav"))
        if d.exec() and d.path:
            self.doc.add_media([d.path], at=d.at)

    def do_pistas(self):
        cs = self.pick(lambda c: c.kind in ("video", "audio") and c.has_audio, t("Elige un clip que tenga sonido."))
        if not cs:
            return
        c = cs[0]
        nota = model_note("pistas", lambda v: t("Sin tarjeta gráfica tarda varias veces lo que dura el archivo.")
                          if power.engine_pack() != "ia-nvidia" else "")({})
        if not ask(self.win, t("Separar voz y música"),
                   t("Crea dos pistas nuevas, una con la voz y otra con la música, y calla el original.") + "\n\n" + nota, t("Separar")):
            return
        self.jobs.run("pistas", {"path": c.path, "align": True}, t("Separar voz y música"),
                      lambda r, m=Mark(self.doc, [c]): self._stems(m, r), out=work_file(c.path, t("separado"), ".wav"), inputs=[c.path])

    def _stems(self, mark, files):
        self.tags()
        cs = self.alive(mark, os.path.dirname(files[0]))
        if not cs:
            return
        with self.doc.edit(False):
            for c in cs:
                for f, nom in zip(files, (t("Voz"), t("Música"))):
                    self.doc.project.place(Clip(kind="audio", path=f, name=nom, start=c.start, dur=c.dur, src_in=c.src_in,
                                                media_dur=c.media_dur, has_audio=True, speed=c.speed, volume=c.volume))
                c.muted = True
        self.say(t("Listo: la voz y la música están en pistas separadas."))

    # ── textos ───────────────────────────────────────────────────────────
    def do_subtitulos(self):
        from modules.power.subs import LANGS
        cs = self.voices()
        if not cs:
            return self.say(t("No hay ningún clip con voz."), True)
        v = form(self.win, t("Subtítulos automáticos"), t("Todo se hace en tu equipo: tu voz no se envía a ningún sitio."), "subtitulos", [
            group("", pick("lang", "Idioma que se habla", "", LANGS), model_field("subtitulos"),
                  pick("style", "Estilo", "claro", {k: s[0] for k, s in presets.SUBS.items()}))], t("Crear subtítulos"),
            model_note("subtitulos", lambda v: t("Los subtítulos que ya hay se cambiarán por los nuevos.")
                       if any(c.subtitle for c in self.doc.project.clips()) else ""))
        if not v:
            return
        p = self.doc.project
        largo = 20 if p.width < p.height else 30 if p.width == p.height else 40
        if v["style"] in ("viral", "impacto"):
            largo = round(largo * .6)
        mark = Mark(self.doc, cs)
        self.jobs.run("subtitulos", {"project": p.to_dict(), "ids": [c.id for c in cs], "quality": v["quality"], "lang": v["lang"],
                                     "max_chars": largo}, t("Subtítulos automáticos"), lambda r: self._subs(mark, r, v["style"]))

    def _subs(self, mark, r, style):
        self.tags()
        if not self.alive(mark):
            return
        n = self.doc.add_subtitles(relocate(r["lines"], mark), presets.SUBS[style][1])
        self.say(t("{n} subtítulos listos. Doble clic en uno para corregirlo.").format(n=n) if n else t("No se entendió ninguna voz."), not n)

    def do_srt(self, path: str = ""):
        """Subtítulos que ya están escritos en un archivo."""
        from modules.power.subs import read
        if not path:
            fs = open_files(self.win, t("Abrir subtítulos (.srt)"), ("subs",), False)
            if not fs:
                return
            path = fs[0]
        try:
            lineas = read(path)
        except OSError as e:
            return self.say(t("No se pudo abrir: ") + (e.strerror or str(e)), True)
        if not lineas:
            return self.say(t("Ese archivo no tiene subtítulos que se puedan leer."), True)
        if any(c.subtitle for c in self.doc.project.clips()) and not ask(
                self.win, t("¿Cambiar los subtítulos?"), t("Los subtítulos que ya hay se cambiarán por los nuevos."), t("Cambiarlos")):
            return
        n = self.doc.add_subtitles(lineas, presets.SUBS["claro"][1])
        self.say(t("{n} subtítulos listos. Doble clic en uno para corregirlo.").format(n=n))

    # ── imagen ───────────────────────────────────────────────────────────
    def do_vertical(self):
        k = choose(self.win, t("Versión vertical"), t("Cambia el proyecto a 9:16. ¿Qué hago con los lados?"),
                   {"blur": t("Fondo borroso"), "cover": t("Llenar la pantalla")})
        if k:
            for c in self.doc.project.main.clips:
                c.fit = k
            self.doc.format(1080, 1920)

    def do_fondo(self):
        cs = self.pick(lambda c: c.kind in ("video", "image"), t("Elige un video o una foto."))
        if not cs:
            return
        v = form(self.win, t("Quitar el fondo"), t("Recorta a la persona. Lo que haya debajo se verá detrás."), "fondo",
                 [group("", model_field("fondo"))], t("Quitar el fondo"),
                 model_note("fondo", lambda v: t("Con un video, esta calidad necesita una tarjeta gráfica potente.")
                            if v["quality"] == "maxima" and power.engine_pack() == "ia" and any(c.kind == "video" for c in cs) else ""))
        if not v:
            return
        for c in cs:
            foto = c.kind == "image"
            a = {"path": c.path, "quality": v["quality"], "photo": foto}
            if not foto:
                a |= {"start": max(0.0, c.src_in - 1), "end": c.src_in + c.dur * c.speed + 1}
            self.jobs.run("fondo", a, t("Quitar el fondo"), lambda r, m=Mark(self.doc, [c]), a=a: self._masked(m, r, a),
                          out=work_file(c.path, t("sin fondo"), ".png" if foto else ".mkv"), inputs=[c.path])

    def _masked(self, mark, path, a):
        """El recorte de un video cubre solo su trozo: un clip nuevo del mismo archivo vale si cae dentro."""
        self.tags()
        cs = [c for c in self.alive(mark, path) if c.visual and (c.id in mark.was or "end" not in a or (
            a["start"] - .01 <= c.src_in and c.src_in + c.dur * c.speed <= a["end"] + .01))]
        for c in cs:
            c.mask = path
        if cs:
            self.doc.commit()
            self.say(t("Fondo quitado. Pon otra imagen debajo o cambia el color de fondo del proyecto."))

    def do_fondo_no(self):
        for c in self.doc.free(self.doc.target()):
            c.mask = ""
        self.doc.commit()

    def do_ampliar(self):
        cs = self.pick(lambda c: c.kind in ("video", "image"), t("Elige un video o una foto."))
        if not cs:
            return
        c = cs[0]
        foto = c.kind == "image"
        ops = {"0": "4 veces más grande", "2160": "Hasta 4K"} if foto else {"1080": "1080p", "1440": "2K", "2160": "4K"}
        lento = not foto and power.engine_pack() == "ia"
        v = form(self.win, t("Mejorar resolución"), t("Inventa el detalle que falta. Sirve para fotos y videos pequeños."), "ampliar",
                 [group("", seg("height", "", next(iter(ops)), ops))], t("Mejorar"),
                 model_note("ampliar", lambda _: t("Sin tarjeta gráfica, un video tarda horas: mejor solo trozos cortos.") if lento else ""))
        if v:
            self.jobs.run("ampliar", {"path": c.path, "height": int(v["height"]), "photo": foto}, t("Mejorar resolución"),
                          lambda r, m=Mark(self.doc, [c]): self._bigger(m, r),
                          out=work_file(c.path, t("mejorado"), ".png" if foto else ".mp4"), inputs=[c.path])

    def _bigger(self, mark, path):
        self.tags()
        cs = [c for c in self.alive(mark, path) if c.visual]
        for c in cs:
            c.path = path
        if cs:
            self.doc.import_files([path])
            self.doc.commit(True)
            self.say(t("Listo: el clip ya usa la versión mejorada."))

    def do_congelar(self):
        c = self.doc.video_here()
        if not c:
            return self.say(t("Pon el cursor sobre un video."), True)
        if not self.doc.free([c]):
            return
        from studio.media import FramePool
        pool = FramePool(1, final=1)
        try:
            solo = Clip(kind="video", path=c.path, src_in=c.src_in, mask=c.mask)
            im = pool.frame(solo, c.source_time(self.doc.t - c.start, 1 / self.doc.project.fps), pool.source_size(solo))
        finally:
            pool.close()
        f = work_file(c.path, t("foto"), ".png")
        if im is None or not im.save(f):
            return self.say(t("No se pudo leer esa imagen."), True)
        self.doc.freeze(f)

    # ── sin espera ───────────────────────────────────────────────────────
    def do_separar(self):
        self.doc.detach_audio()

    def do_reemplazar(self):
        c = self.doc.one
        if c:
            f = open_files(self.win, t("Elige el archivo nuevo"), ("audio",) if c.kind == "audio" else ("video", "image"), False)
            if f and kind_of(f[0]):
                self.doc.replace(c, f[0])


__all__ = ["CARDS", "Tasks"]
