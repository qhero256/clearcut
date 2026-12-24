"""
Herramientas: lo que ClearCut ya sabía hacer, sin abrir el editor.

Cada una es un archivo, un formulario, una prueba corta para escuchar o ver
antes, y el resultado con sus botones. El trabajo de verdad lo hacen los motores
de `modules/` en un proceso aparte (`jobs.py` → `worker.py`).
"""

import os
import uuid

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QFrame, QLabel, QProgressBar, QSizePolicy, QSlider, QStackedWidget, QToolButton, QWidget

from core import performance
from core.i18n import t
from core.utils import open_file, open_folder, session_tmp
from modules import power
from modules.clearcut.config import PRESETS, ClearCutConfig
from studio.forms import FileBox, Form, color, file, group, num, pick, seg, yes
from studio.jobs import free_name
from studio.media import kind_of
from studio.model import Clip, Project
from studio.style import C, Segment, box, btn, clear, clock, col, icon, label, ltr, panel, plain, prop, row, scroll
from studio.tasks import model_field, model_note, voice_ai_note, works_dir

CURVES = {"-80/-80 -50/-42 -30/-24 0/-6": "Normal", "-90/-90 -40/-25 -20/-9 0/-3": "Fuerte"}

# La cadena de sonido, en el orden en que la señal la atraviesa:
# (clave, viene encendido, título, explicación, campos, valores que lo apagan)
# Los que tienen `None` al final se apagan con su propio sí/no del motor.
CHAIN = [
    ("enable_ai", True, "Quitar ruido con IA", "Separa tu voz del ruido. Es lo más lento: si tu equipo es modesto, apágalo y enciende la limpieza rápida.",
     [("df_atten_lim", "Fuerza", 45, 5, 100, " dB", 0, "45 es lo recomendado. Con 100 puede comerse el inicio de las palabras.")], None),
    ("enable_reafir", False, "Limpieza rápida, sin IA", "Aprende el ruido de fondo de tu grabación y lo resta. Va rapidísimo.",
     [("reafir_reduction_db", "Reducción", 18, 3, 40, " dB", 0, ""),
      ("reafir_sensitivity", "Sensibilidad", 1.5, .5, 3, "", 1, "Más de 2 puede comerse el final de las palabras.")], None),
    ("enable_subboost", False, "Más cuerpo", "Añade graves a las voces delgadas. Con un micrófono cercano no hace falta.", [], None),
    ("highpass", True, "Quitar zumbido grave", "Elimina el retumbe que no aporta nada a la voz.",
     [("highpass_freq", "Por debajo de", 115, 40, 250, " Hz", 0, "Si tu voz queda fina, bájalo a 80.")], {"highpass_freq": ""}),
    ("eq", True, "Tono de la voz", "Corrige el sonido a lata, la voz empastada y la falta de brillo.",
     [("eq_box_gain", "Sonido a lata", -6, -18, 6, " dB", 1, ""), ("eq_box_freq", "Zona de la lata", 350, 250, 700, " Hz", 0, ""),
      ("eq_box_width", "Precisión", 1.5, .5, 4, "", 1, ""), ("eq_mud_gain", "Voz empastada", -3, -12, 6, " dB", 1, ""),
      ("eq_mud_freq", "Zona empastada", 250, 120, 400, " Hz", 0, ""), ("eq_air_gain", "Brillo", 3, -6, 12, " dB", 1, ""),
      ("eq_air_freq", "Zona de brillo", 12000, 6000, 16000, " Hz", 0, "")],
     {"eq_box_gain": "0", "eq_mud_gain": "0", "eq_air_gain": "0"}),
    ("deesser", True, "Suavizar las eses", "Baja las «s» y «ch» que silban.",
     [("deesser_intensity", "Intensidad", .3, .05, 1, "", 2, "")], {"deesser_intensity": "0"}),
    ("compand", True, "Emparejar el volumen", "Acerca lo bajito a lo fuerte.", [], {"compand_points": ""}),
    ("enable_reacomp", False, "Compresor clásico", "Los mandos de toda la vida, para quien ya los conoce.",
     [("reacomp_threshold", "Umbral", -18, -50, 0, " dB", 0, ""), ("reacomp_ratio", "Ratio", 3, 1, 20, "", 1, ""),
      ("reacomp_attack", "Ataque", 10, 1, 200, " ms", 0, ""), ("reacomp_release", "Soltar", 150, 10, 1000, " ms", 0, ""),
      ("reacomp_knee", "Codo", 3, 1, 12, " dB", 0, ""), ("reacomp_makeup", "Recuperar", 0, 0, 24, " dB", 0, "")], None),
    ("loudness", True, "Volumen final", "Deja el archivo al volumen que piden las plataformas.",
     [("loudness_i", "Volumen", -16, -30, -8, " LUFS", 0, "-16 para YouTube, -14 para Spotify y redes."),
      ("loudness_tp", "Tope", -1.5, -6, -.5, " dB", 1, "")], {"loudness_i": ""}),
    ("gate", True, "Silencio total en las pausas", "Calla lo que quede por debajo de este volumen.",
     [("gate_threshold", "Por debajo de", -48, -70, -25, " dB", 0, "Si lo subes mucho se come el inicio de las palabras."),
      ("gate_release", "Cierre", 250, 20, 800, " ms", 0, "")], {"gate_threshold": ""}),
    ("remove_breaths", True, "Bajar las respiraciones", "Las encuentra entre frases y las baja, sin borrarlas.",
     [("breath_atten_db", "Cuánto", 20, 6, 40, " dB", 0, "")], None),
]
QUALITY = {"original": "La misma", "720p": "720p", "1080p": "1080p", "2k": "2K", "4k": "4K"}


def cc_config(v: dict) -> dict:
    """De lo elegido en pantalla a los ajustes del motor (que los quiere en texto)."""
    r = {}
    for key, _, _, _, campos, off in CHAIN:
        for k, *_ in campos:
            r[k] = f"{v[k]:g}"
        if off is None:
            r[key] = bool(v[key])
        elif not v[key]:
            r.update(off)
    if v["compand"]:
        r["compand_points"] = v["curve"]
    r["cut_margin"], r["cut_threshold"] = f"{v['cut_margin']:g}s", f"{v['cut_threshold']:g}"
    r["export_quality"], r["video_codec"], r["video_crf"] = v["export_quality"], v["video_codec"], v["video_crf"]
    r["split_minutes"] = f"{v['split_minutes']:g}" if v["split"] else "0"
    return r


def preset(name: str) -> dict:
    """De un preset del motor a los valores del formulario."""
    p, r = {**ClearCutConfig().__dict__, **PRESETS[name]}, {"curve": PRESETS[name]["compand_points"]}
    for key, on, _, _, campos, off in CHAIN:
        r[key] = bool(p[key]) if off is None else on
        for k, *_ in campos:
            r[k] = float(p[k])
    r["cut_margin"], r["cut_threshold"] = float(p["cut_margin"].rstrip("s")), float(p["cut_threshold"])
    return r


# ── vista previa ─────────────────────────────────────────────────────────────

class Preview(QFrame):
    """Enseña una foto o reproduce un video o un sonido, con «antes / después»."""

    def __init__(self, test: bool = True):
        super().__init__()
        prop(self, card=True)
        self.empty = t("Aquí escucharás o verás la prueba antes de hacer el trabajo entero.") if test else t("Aquí aparecerá el resultado.")
        self.player, self.files, self.im = None, {}, None
        self.screen = QLabel()
        self.screen.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.screen.setMinimumHeight(190)
        self.screen.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.screen.setWordWrap(True)
        self.play = btn("", "play", lambda: self.player and self.player.toggle(), "accent", t("Reproducir o parar"))
        self.bar = QSlider(Qt.Orientation.Horizontal)
        self.bar.setRange(0, 1000)
        self.bar.setAccessibleName(t("Posición"))
        self.bar.sliderMoved.connect(self._seek)
        self.time = label("", "soft")
        self.ab = Segment({"after": "Resultado", "before": "Original"}, "after", self._which)
        self.mandos = ltr(box(row(self.play, (self.bar, 1), self.time)))
        self.setLayout(col(self.screen, self.mandos, self.ab, gap=10, margins=(12, 12, 12, 12)))
        self.clear()

    def clear(self):
        self.stop()
        self.files, self.im = {}, None
        self.screen.setPixmap(QPixmap())
        self.screen.setText(self.empty)
        self.screen.setStyleSheet(f"color:{C.soft};")
        self.mandos.hide()
        self.ab.hide()

    def show_file(self, path: str, before: tuple | None = None):
        """`before`: (archivo original, segundo donde empieza, duración)."""
        self.stop()
        self.files = {"after": (path, 0, 0)} | ({"before": before} if before else {})
        self.ab.setVisible(bool(before))
        self.ab.set("after")
        self._which("after")

    def _which(self, k):
        path, ini, dur = self.files[k]
        if kind_of(path) == "image":
            self.mandos.hide()
            self.im = QPixmap(path)
            return self._paint()
        if not self.player:
            from studio.player import Player
            self.player = Player(self)
            self.player.max_level = 1
            self.player.frame.connect(self._frame)
            self.player.playing_changed.connect(
                lambda si: self.play.setIcon(icon("pause" if si else "play", C.on_accent)))
        from studio.media import info
        i = info(path)
        dur = dur or i["duration"]
        self.audio = kind_of(path) == "audio" or self.files["after"][0].endswith(".wav")
        pr = Project.new("16:9", i.get("fps") or 30)
        if i.get("width"):
            pr.width, pr.height = i["width"] // 2 * 2, i["height"] // 2 * 2
        c = Clip(kind="audio" if self.audio else "video", path=path, src_in=ini, dur=dur, media_dur=i["duration"], has_audio=i["audio"])
        pr.place(c)
        sigue, pos = self.player.playing, self.player.position()
        self.player.pause()
        self.im = None
        self.screen.setPixmap(icon("wave", C.accent).pixmap(72, 72) if self.audio else QPixmap())
        self.dur = dur
        self.player.set_project(pr)
        self.player.set_size(*self._size(pr.width, pr.height))
        self.player.seek(min(pos, max(0, dur - .2)) if len(self.files) > 1 else 0)
        self.mandos.show()
        self._time(self.player.position())
        if sigue:
            self.player.play()

    def _size(self, w, h):
        k = min(self.screen.width() / w, max(190, self.screen.height()) / h) * self.devicePixelRatioF()
        return max(2, int(w * k)), max(2, int(h * k))

    def _frame(self, im, s):
        if not self.audio and im is not None:
            self.im = QPixmap.fromImage(im)
            self._paint()
        self._time(s)
        self.player.ui_ready()

    def _time(self, s):
        if not self.bar.isSliderDown():
            self.bar.setValue(round(1000 * s / max(.01, self.dur)))
        self.time.setText(f"{clock(s)} / {clock(self.dur)}")

    def _seek(self, v):
        self.player.seek(v / 1000 * self.dur, True)

    def _paint(self):
        if self.im:
            r = self.devicePixelRatioF()
            p = self.im.scaled(QSize(int(self.screen.width() * r), int(max(190, self.screen.height()) * r)),
                               Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            p.setDevicePixelRatio(r)
            self.screen.setPixmap(p)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._paint()

    def stop(self):
        if self.player:
            self.player.pause()

    def close_all(self):
        if self.player:
            self.player.close()
            self.player = None


# ── una herramienta ──────────────────────────────────────────────────────────

class Tool(QWidget):
    """Lo común: archivo a la izquierda con sus ajustes; prueba y resultado a la derecha."""
    key = icon = title = desc = ""
    kinds = ("video", "audio")
    go = "Procesar"
    test = ""                       # texto del botón de prueba ("" = no hay)
    to_editor = Signal(list)

    def __init__(self, jobs):
        super().__init__()
        self.jobs, self.job, self.kind, self.tmp, self.asked = jobs, None, "", "", ""
        self.src = FileBox(self.kinds)
        self.form = Form(self.key, self.groups())
        self.note = label("", "soft", True)
        self.note.setStyleSheet(f"color:{C.gold};")
        self.view = Preview(bool(self.test))
        self.b_test = btn(t(self.test), "play", self.preview)
        self.b_go = btn(t(self.go), "bolt", self.start, "accent")
        self.b_stop = btn(t("Cancelar"), "stop", self.cancel)
        self.state, self.pbar = label("", "soft", True), QProgressBar()
        self.pbar.setTextVisible(False)
        self.pbar.setRange(0, 1000)
        self.out = col(gap=6)
        izq = scroll(box(col(self.src, *self.extra(), self.form, None, gap=12, margins=(0, 0, 10, 0))))
        self.der = der = box(col(self.view, self.b_test, self.note, self.b_go, self.state, self.pbar, self.b_stop, self.out, None, gap=10))
        self.setLayout(col(label(t(self.title), "h2"), label(t(self.desc), "soft", True), 4, (box(row((izq, 1), der, gap=18)), 1),
                           gap=4, margins=(22, 18, 22, 16)))
        self.src.changed.connect(self._file)
        self.form.changed.connect(self.check)
        self._file("")

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.der.setFixedWidth(min(340, int(self.width() * .38)))       # en pantallas pequeñas cede sitio a los ajustes

    # Lo que cambia en cada una -------------------------------------------------
    def groups(self) -> list:
        return []

    def extra(self) -> list:
        return []

    def warn(self, v) -> tuple[str, bool]:
        """(aviso, ¿se puede empezar?)"""
        return "", True

    def launch(self, v):
        """Lanza el trabajo con `self.work(...)`."""

    def try_out(self, v, out):
        """Lanza la prueba con `self.work(..., done=self.tested)`."""

    # ---------------------------------------------------------------------------
    def _file(self, path):
        self.kind = kind_of(path) if path and os.path.isfile(path) else ""
        self.view.clear()
        clear(self.out)
        self.form._sync()
        self.check()

    def check(self):
        v = self.form.values()
        s, ok = self.warn(v) if self.src.path else ("", False)
        self.note.setText(s)
        self.note.setVisible(bool(s))
        libre = self.job is None
        self.b_go.setEnabled(ok and libre)
        self.b_go.setVisible(libre)
        self.b_test.setVisible(bool(self.test) and libre)
        self.b_test.setEnabled(ok and self.can_test(v))
        for w in (self.state, self.pbar, self.b_stop):
            w.setVisible(not libre)

    def can_test(self, v) -> bool:
        return True

    def near(self, what: str, ext: str, path: str = "") -> str:
        """Junto al original, o en Videos/ClearCut si ahí no se puede escribir."""
        d, n = os.path.split(path or self.src.path)
        if not os.access(d, os.W_OK):
            d = works_dir()
        return free_name(os.path.join(d, f"{os.path.splitext(n)[0]} ({what}){ext}"))

    def work(self, task, args, out="", done=None):
        self.view.stop()
        clear(self.out)
        self.asked = self.src.path      # mientras trabaja se puede elegir otro archivo
        self.job = self.jobs.run(task, args, t(self.title), done or self.finished, self._failed, out,
                                 [self.src.path] if out else ())
        if self.job:
            self.state.setText(t("En cola…"))
            self.pbar.setValue(0)
            self.job.progress.connect(self._progress)
            self.job.ended.connect(self._ended)
        self.check()

    def _progress(self, m, p):
        self.state.setText(m)
        self.pbar.setValue(round(p * 1000))

    def _ended(self, _):
        self.job = None
        self.check()

    def _failed(self, m):
        x = label(m, "", True)
        x.setStyleSheet(f"color:{C.bad};")
        self.out.addWidget(x)

    def cancel(self):
        if self.job:
            self.job.cancel()

    def start(self):
        self.launch(self.form.save())

    def preview(self):
        self.view.clear()
        if self.tmp and os.path.exists(self.tmp):
            try:
                os.remove(self.tmp)
            except OSError:
                pass                    # Windows no deja si aún suena; se va al cerrar con toda la carpeta
        self.tmp = os.path.join(session_tmp(), f"prueba_{uuid.uuid4().hex[:12]}.wav")
        self.try_out(self.form.save(), self.tmp)

    def tested(self, path):
        self.view.show_file(path)
        self._play()

    def _play(self):
        if self.view.player and self.isVisible():
            self.view.player.play()

    def finished(self, r):
        files = [f for f in (r if isinstance(r, list) else [r]) if isinstance(f, str)]
        for f in files:
            self.out.addWidget(self._result(f))
        if files and os.path.isfile(files[0]):
            self.view.show_file(files[0])

    def _result(self, f) -> QWidget:
        carpeta = os.path.isdir(f)
        nom = label(os.path.basename(f), "", True)
        nom.setToolTip(plain(f))
        mb = 0 if carpeta else os.path.getsize(f) / 1e6
        b = [btn(t("Abrir"), "", lambda: open_file(f)), *([] if carpeta else [btn("", "folder", lambda: open_folder(f), tip=t("Abrir la carpeta"))])]
        if not carpeta and kind_of(f):
            b.append(btn(t("Al editor"), "film", lambda: self.to_editor.emit([f]), tip=t("Llevarlo al editor")))
        return panel(col(row(label("✓"), (nom, 1), label(f"{mb:.1f} MB" if mb else "", "soft")), row(*b, None), gap=8, margins=(12, 10, 12, 10)), "card")

    def close_all(self):
        self.view.close_all()


class Clean(Tool):
    key, icon, title = "limpieza", "mic", "Limpiar y cortar"
    desc = "Mejora la voz, quita los silencios y deja el archivo listo. Lo de siempre de ClearCut."
    test = "Escuchar 20 segundos"

    def groups(self):
        video = lambda v: self.kind != "audio"                                            # noqa: E731
        limpia = lambda v: v["sound"] in ("full", "audio_only")                          # noqa: E731
        corta = lambda v: v["sound"] in ("full", "cuts_only")                            # noqa: E731
        g = [group("", pick("sound", "Qué hacer", "full", {
                "full": "Mejorar voz y quitar silencios", "audio_only": "Solo mejorar la voz",
                "cuts_only": "Solo quitar silencios (lo más rápido)", "none": "No tocar el sonido"}),
                   pick("output", "Qué quieres al final", "video", {
                       "video": "Un video con su sonido", "video_wav": "El video y una copia del sonido en WAV",
                       "split": "Video mudo y sonido aparte", "video_only": "Solo el video, mudo", "audio": "Solo el sonido"}, show=video),
                   pick("split_audio_format", "Formato del sonido", "wav24", {
                       "wav24": "WAV 24 bits (máxima calidad)", "wav16": "WAV 16 bits", "mp3": "MP3", "aac": "AAC (.m4a)"},
                       show=lambda v: self.kind == "audio" or v["output"] in ("split", "audio"))),
             group("Quitar silencios",
                   num("cut_margin", "Aire que deja al cortar", .4, .05, 1.5, " s", 2, "Si corta el final de las palabras, súbelo."),
                   num("cut_threshold", "Sensibilidad", 4, 1, 15, " %", 0, "Más alta corta más."), show=corta),
             group("Usar otro sonido", file("audio_file", "Archivo de sonido", ("audio", "video")),
                   num("audio_offset", "Adelantar o atrasar", 0, -30, 30, " s", 2, "Más de 0 lo atrasa; menos de 0 lo adelanta."),
                   yes("match_shortest", "Terminar cuando acabe el más corto", True),
                   toggle="external", on=False, desc="Cambia el sonido del video por el de otro archivo (por ejemplo, tu grabadora).",
                   opened=False, show=video),
             group("Calidad y tamaño", pick("export_quality", "Resolución", "original", QUALITY, "Nunca agranda: solo mantiene o reduce."),
                   seg("video_crf", "Calidad del video", "20", {"18": "Máxima", "20": "Alta", "25": "Ligera"}),
                   pick("video_codec", "Compatibilidad", "libx264", {"libx264": "H.264: abre en todas partes", "libx265": "H.265: pesa menos, tarda más"}),
                   opened=False, show=video),
             group("Partir en trozos", num("split_minutes", "Minutos por trozo", 15, 1, 120, " min"), toggle="split", on=False, opened=False)]
        for key, on, nom, desc, campos, _ in CHAIN:
            fs = [num(k, n, v, lo, hi, u, dec, hint) for k, n, v, lo, hi, u, dec, hint in campos]
            if key == "compand":
                fs = [seg("curve", "Curva", next(iter(CURVES)), CURVES)]
            g.append(group(nom, *fs, toggle=key, on=on, desc=desc, opened=False, show=limpia))
        return g

    def extra(self):
        self.pre = Segment({k: k for k in PRESETS}, next(iter(PRESETS)), lambda k: self.form.set_values(preset(k)))
        return [label(t("Punto de partida"), "h3"), self.pre]

    def _output(self, v):
        return "audio" if self.kind == "audio" else v["output"]

    def warn(self, v):
        if v["external"] and self.kind == "video" and not v["audio_file"]:
            return t("Elige el archivo de sonido que quieres poner."), False
        if v["sound"] == "none" and self._output(v) == "video" and not (v["external"] and self.kind == "video"):
            return t("Así no cambiaría nada: elige qué hacer o qué quieres al final."), False
        if v["sound"] in ("full", "audio_only") and v["enable_ai"]:
            return "\n".join(filter(None, (performance.level() == "ligero" and t(
                "Con la IA encendida, en este equipo tarda alrededor del doble de lo que dura el archivo."), voice_ai_note()))), True
        return "", True

    def can_test(self, v):
        return v["sound"] != "none" and not (v["external"] and self.kind == "video")

    def launch(self, v):
        o = self._output(v)
        ext = {"wav24": ".wav", "wav16": ".wav", "mp3": ".mp3", "aac": ".m4a"}[v["split_audio_format"]] if o == "audio" else ".mp4"
        mx = {k: v[k] for k in ("audio_file", "match_shortest", "split_audio_format")} | {"audio_offset": f"{v['audio_offset']:g}"}
        self.work("sonido", {"path": self.src.path, "cc": cc_config(v), "mx": mx, "sound": v["sound"], "output": o,
                             "external": v["external"] and self.kind == "video"}, self.near(t("limpio"), ext))

    def try_out(self, v, out):
        self.sound = v["sound"]
        self.work("sonido_prueba", {"path": self.src.path, "cc": cc_config(v), "sound": v["sound"], "out": out}, done=self.tested)

    def tested(self, path):
        from studio.media import info
        d = info(self.asked)["duration"]
        self.view.show_file(path, (self.asked, max(0.0, d / 2 - 10), min(20.0, d)))
        self._play()


class Music(Tool):
    key, icon, title = "musica", "music", "Alargar o acortar música"
    desc = "Hace que una canción dure lo que necesitas, repitiendo o quitando compases sin que se note."
    kinds = ("audio", "video")
    test = "Escuchar la unión"

    def groups(self):
        return [group("", num("minutes", "Duración final", 60, .2, 720, " min", 1, curve=3),
                      seg("ext", "Formato", ".wav", {".wav": "WAV", ".mp3": "MP3", ".m4a": "M4A"}),
                      num("fade_in", "Entrada suave", 0, 0, 15, " s", 1), num("fade_out", "Final suave", 0, 0, 15, " s", 1),
                      num("crossfade", "Mezcla en la unión", .15, .02, 2, " s", 2))]

    def cfg(self, v):
        return {"target_duration": v["minutes"] * 60, **{k: v[k] for k in ("fade_in", "fade_out", "crossfade")}}

    def launch(self, v):
        self.work("musica", {"path": self.src.path, "cfg": self.cfg(v)}, self.near(f"{v['minutes']:g} min", v["ext"]))

    def try_out(self, v, out):
        self.work("musica_prueba", {"path": self.src.path, "cfg": self.cfg(v), "out": out}, done=self.tested)


class Loop(Tool):
    key, icon, title = "bucle", "loop", "Video en bucle"
    desc = "Repite un clip corto durante el tiempo que quieras, sin salto. Ideal para fondos y música relajante."
    kinds = ("video",)

    def groups(self):
        return [group("", num("minutes", "Duración final", 30, .2, 720, " min", 1, curve=3),
                      yes("pingpong", "Ir y volver", True, "Lo pasa hacia delante y hacia atrás: así nunca salta."),
                      seg("audio", "Sonido", "none", {"none": "Sin sonido", "original": "El del video", "music": "Una canción"}),
                      file("music_file", "Canción", show=lambda v: v["audio"] == "music"),
                      pick("quality", "Resolución", "original", QUALITY))]

    def warn(self, v):
        return (t("Elige la canción."), False) if v["audio"] == "music" and not v["music_file"] else ("", True)

    def launch(self, v):
        self.work("bucle", {"path": self.src.path, "cfg": v}, self.near(f"{t('bucle')} {v['minutes']:g} min", ".mp4"))


SIZES = {"1280x720": "Miniatura de YouTube · 1280 × 720", "1920x1080": "Full HD · 1920 × 1080", "1080x1080": "Cuadrado · 1080 × 1080",
         "1080x1350": "Instagram · 1080 × 1350", "1080x1920": "Vertical · 1080 × 1920", "": "A mi medida"}


class Photos(Tool):
    key, icon, title = "fotos", "image", "Tamaño de fotos"
    desc = "Deja todas las fotos de una carpeta al mismo tamaño, sin deformarlas. Las originales no se tocan."
    kinds = ("folder",)
    test = "Ver cómo queda la primera"

    def groups(self):
        propio = lambda v: not v["size"]                                                  # noqa: E731
        return [group("", pick("size", "Tamaño", "1280x720", SIZES), num("w", "Ancho", 1280, 16, 8192, " px", curve=2, show=propio),
                      num("h", "Alto", 720, 16, 8192, " px", curve=2, show=propio),
                      seg("resize_mode", "Cómo encaja", "scale_crop", {"scale_crop": "Llenar y recortar", "canvas": "Solo el lienzo"}),
                      color("canvas_bg", "Color de fondo", "#000000", show=lambda v: v["resize_mode"] == "canvas"),
                      yes("magic", "Mejorar luz y nitidez", False), yes("smooth_upscale", "Agrandar sin que se pixele", True),
                      yes("recursive", "Incluir las carpetas de dentro", True), num("quality", "Calidad al guardar", 95, 50, 100, " %"))]

    def cfg(self, v):
        w, h = v["size"].split("x") if v["size"] else (f"{v['w']:.0f}", f"{v['h']:.0f}")
        return {"input_dir": self.src.path, "width": w, "height": h, "quality": f"{v['quality']:.0f}",
                "output_dir": os.path.join(self.src.path, f"ClearCut {w}x{h}"),
                **{k: v[k] for k in ("resize_mode", "canvas_bg", "magic", "smooth_upscale", "recursive")}}

    def launch(self, v):
        self.work("imagenes", {"cfg": self.cfg(v)})

    def try_out(self, v, out):
        self.work("imagenes_prueba", {"cfg": self.cfg(v), "out": out[:-4] + ".png"}, done=self.view.show_file)


class Bigger(Tool):
    key, icon, title = "ampliar", "star", "Mejorar resolución"
    desc = "Inventa el detalle que falta en fotos y videos pequeños, con IA y en tu equipo."
    kinds = ("image", "video")

    def groups(self):
        return [group("", seg("photo", "Tamaño", "0", {"0": "4 veces más grande", "2160": "Hasta 4K"}, show=lambda v: self.kind != "video"),
                      seg("height", "Resolución final", "1080", {"1080": "1080p", "1440": "2K", "2160": "4K"}, show=lambda v: self.kind == "video"))]

    def warn(self, v):
        lento = t("Sin tarjeta gráfica, un video tarda horas: mejor solo trozos cortos.") \
            if self.kind == "video" and power.engine_pack() == "ia" else ""
        return model_note("ampliar", lambda _: lento)({}), True

    def launch(self, v):
        foto = self.kind == "image"
        self.work("ampliar", {"path": self.src.path, "height": int(v["photo" if foto else "height"]), "photo": foto},
                  self.near(t("mejorado"), ".png" if foto else ".mp4"))


class Split(Tool):
    key, icon, title = "pistas", "cut", "Separar voz y música"
    desc = "Saca la voz de una canción o de un video: dos archivos, uno con la voz y otro con la música."

    def warn(self, v):
        return model_note("pistas", lambda _: t("Sin tarjeta gráfica tarda varias veces lo que dura el archivo.")
                          if power.engine_pack() != "ia-nvidia" else "")({}), True

    def launch(self, v):
        self.work("pistas", {"path": self.src.path}, self.near(t("separado"), ".wav"))


class Subs(Tool):
    key, icon, title = "srt", "sub", "Subtítulos para YouTube"
    desc = "Escribe lo que se dice y lo guarda en un archivo .srt para subirlo a YouTube. Tu voz no sale de tu equipo."

    def groups(self):
        from modules.power.subs import LANGS
        return [group("", pick("lang", "Idioma que se habla", "", LANGS), model_field("subtitulos"),
                      num("max_chars", "Letras por línea", 42, 16, 60))]

    def warn(self, v):
        return model_note("subtitulos")(v), True

    def launch(self, v):
        from studio.media import info
        i = info(self.src.path)
        c = Clip(kind=self.kind, path=self.src.path, dur=i["duration"], media_dur=i["duration"], has_audio=i["audio"])
        if not i["audio"]:
            return self._failed(t("Este archivo no tiene sonido."))
        p = Project.new()
        p.place(c)
        self.work("subtitulos", {"project": p.to_dict(), "ids": [c.id], "quality": v["quality"], "lang": v["lang"],
                                 "max_chars": int(v["max_chars"])})

    def finished(self, r):
        from modules.power.subs import srt
        if not r["lines"]:
            return self._failed(t("No se entendió ninguna voz."))
        f = self.near(r["lang"] or "sub", ".srt", self.asked)
        with open(f, "w", encoding="utf-8") as o:
            o.write(srt(r["lines"]))
        self.out.addWidget(self._result(f))


TOOLS = (Clean, Subs, Split, Music, Loop, Bigger, Photos)


class Tools(QWidget):
    to_editor = Signal(list)

    def __init__(self, jobs):
        super().__init__()
        self.jobs, self.pages, self.links = jobs, {}, {}
        self.stack = QStackedWidget()
        lista = col(gap=4, margins=(10, 14, 10, 10))
        for c in TOOLS:
            b = QToolButton()
            b.setText("  " + t(c.title))
            b.setIcon(icon(c.icon, C.soft, C.accent))
            b.setIconSize(QSize(20, 20))
            b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            prop(b, kind="ghost")
            b.setStyleSheet("QToolButton { text-align:left; padding:9px 10px; }")
            b.clicked.connect(lambda _=0, k=c.key: self.open(k))
            lista.addWidget(b)
            self.links[c.key] = b
        lista.addStretch(1)
        lado = panel(lista)
        lado.setFixedWidth(max(228, max(b.sizeHint().width() for b in self.links.values()) + 22))      # en griego no cabían
        self.setLayout(row(lado, (self.stack, 1), gap=6))

    def open(self, key: str, path: str = ""):
        if key not in self.pages:
            p = self.pages[key] = next(c for c in TOOLS if c.key == key)(self.jobs)
            p.to_editor.connect(self.to_editor)
            self.stack.addWidget(p)
        for q in self.pages.values():
            q.view.stop()
        self.stack.setCurrentWidget(self.pages[key])
        for k, b in self.links.items():
            b.setChecked(k == key)
            if k == key and any(x.hasFocus() for x in self.links.values()):
                b.setFocus()            # el marco del teclado va con la elegida
        if path:
            self.pages[key].src.set(path)

    def showEvent(self, e):
        super().showEvent(e)
        if not self.pages:
            self.open(TOOLS[0].key)

    def hideEvent(self, e):
        super().hideEvent(e)
        for q in self.pages.values():
            q.view.stop()

    def close_all(self):
        for q in self.pages.values():
            q.close_all()


__all__ = ["TOOLS", "Tools"]
