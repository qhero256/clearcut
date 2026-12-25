"""
Formularios y ventanas: se describen con una lista de campos y salen solos.

    Form("musica", [group("Duración", num("minutes", "Minutos", 10, 1, 120))])

Recuerda lo último que se usó (`save`) y cada campo sabe volver a su valor.
"""

import os

from PySide6.QtCore import QEvent, QStandardPaths, Qt, Signal
from PySide6.QtWidgets import (QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSizePolicy,
                               QVBoxLayout, QWidget)

from core import settings
from core.i18n import t
from studio.media import kind_of
from studio.style import C, ColorBtn, Combo, Section, Segment, Slider, Toggle, box, btn, col, icon, label, plain, row, scroll

EXTS = {
    "video": "*.mp4 *.mov *.mkv *.webm *.avi *.m4v *.mts *.m2ts *.ts *.wmv *.flv *.mpg *.mpeg *.3gp *.gif",
    "audio": "*.mp3 *.wav *.m4a *.aac *.flac *.ogg *.opus *.wma *.aif *.aiff",
    "image": "*.jpg *.jpeg *.png *.webp *.bmp *.tif *.tiff *.avif",
    "subs": "*.srt *.vtt",
}


# ── campos ───────────────────────────────────────────────────────────────────

def num(key, name, value, lo, hi, unit="", dec=0, hint="", k=1.0, curve=1.0, show=None):
    return dict(kind="num", key=key, name=name, value=value, lo=lo, hi=hi, unit=unit, dec=dec, hint=hint, k=k, curve=curve, show=show)


def yes(key, name, value, hint="", show=None):
    return dict(kind="yes", key=key, name=name, value=value, hint=hint, show=show)


def pick(key, name, value, options, hint="", show=None):
    return dict(kind="pick", key=key, name=name, value=value, options=options, hint=hint, show=show)


def seg(key, name, value, options, hint="", show=None):
    return dict(kind="seg", key=key, name=name, value=value, options=options, hint=hint, show=show)


def text(key, name, value, hint="", show=None):
    return dict(kind="text", key=key, name=name, value=value, hint=hint, show=show)


def file(key, name, kinds=("audio",), hint="", show=None):
    return dict(kind="file", key=key, name=name, value="", kinds=kinds, hint=hint, show=show)


def color(key, name, value, show=None):
    return dict(kind="color", key=key, name=name, value=value, hint="", show=show)


def group(title, *fields, toggle="", on=True, desc="", opened=True, show=None):
    """`toggle`: clave del interruptor que enciende o apaga el grupo entero."""
    return dict(title=title, fields=fields, toggle=toggle, on=on, desc=desc, opened=opened, show=show)


# ── archivos ─────────────────────────────────────────────────────────────────

def _dir(name: str) -> str:
    d = settings.get("dirs", {}).get(name, "")
    where = {"image": QStandardPaths.StandardLocation.PicturesLocation, "audio": QStandardPaths.StandardLocation.MusicLocation}
    return d if os.path.isdir(d) else QStandardPaths.writableLocation(where.get(name, QStandardPaths.StandardLocation.MoviesLocation))


def _keep(name: str, path: str):
    settings.set("dirs", {**settings.get("dirs", {}), name: path if os.path.isdir(path) else os.path.dirname(path)})


def _filter(kinds) -> str:
    noms = {"video": t("Videos"), "audio": t("Audio"), "image": t("Imágenes"), "subs": t("Subtítulos")}
    todos = " ".join(EXTS[k] for k in kinds)
    todos += " " + todos.upper()        # en Linux «.MP4» no es «.mp4»
    return f"{' · '.join(noms[k] for k in kinds)} ({todos});;{t('Todos los archivos')} (*)"


def open_files(parent, title: str, kinds=("video", "audio", "image"), many=True) -> list[str]:
    n = kinds[0] if len(kinds) == 1 else "media"
    f = QFileDialog.getOpenFileNames if many else QFileDialog.getOpenFileName
    r, _ = f(parent, title, _dir(n), _filter(kinds))
    r = r if many else [r] if r else []
    if r:
        _keep(n, r[0])
    return [os.path.normpath(x) for x in r]


def save_file(parent, title: str, name: str, ext: str, what: str = "") -> str:
    """Pregunta dónde guardar. `name` puede ser un nombre o una ruta; asegura la extensión."""
    if not os.path.isabs(name):
        name = os.path.join(_dir("save"), name)
    r, _ = QFileDialog.getSaveFileName(parent, title, name, f"{what or ext.lstrip('.').upper()} (*{ext})")
    if not r:
        return ""
    if not r.lower().endswith(ext):
        r += ext
        if os.path.exists(r) and not ask(parent, t("Ya existe un archivo con ese nombre"), os.path.basename(r), t("Reemplazar")):
            return ""
    _keep("save", r)
    return os.path.normpath(r)


def folder(parent, title: str) -> str:
    r = QFileDialog.getExistingDirectory(parent, title, _dir("folder"))
    if r:
        _keep("folder", os.path.join(r, ""))
    return os.path.normpath(r) if r else ""


def accepts(path: str, kinds) -> bool:
    return os.path.isdir(path) if "folder" in kinds else os.path.isfile(path) and kind_of(path) in kinds


class FileBox(QFrame):
    """Recuadro donde se suelta o se elige un archivo (o una carpeta)."""
    changed = Signal(str)

    def __init__(self, kinds=("video", "audio"), hint: str = "", small: bool = False):
        super().__init__()
        self.kinds, self.path, self.small = kinds, "", small
        self.setAcceptDrops(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.ic, self.name = QLabel(), label("", "" if small else "h3")
        self.empty = hint or t("Suéltalo aquí o pulsa para buscarlo")
        self.hint = label("", "soft", True)
        self.name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.hint.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.x = btn("", "close", lambda: self.set(""), "ghost", t("Quitar"))
        self.setLayout(row(self.ic, (box(col(self.name, *([] if small else [self.hint]), gap=2)), 1), self.x,
                           gap=12, margins=(12, 6, 8, 6) if small else (16, 14, 12, 14)))
        self.set("")

    def set(self, path: str):
        cambia = path != self.path
        self.path = path
        carpeta = "folder" in self.kinds
        self.name.setText(os.path.basename(path.rstrip("/\\")) if path else
                          t("Elige una carpeta") if carpeta else t("Elige un archivo"))
        self.name.setToolTip(plain(path))
        self.name.setStyleSheet(f"color:{C.text};" if path else "")
        self.hint.setText(t("Pulsa para cambiarlo") if path else self.empty)
        k = kind_of(path) if path and not carpeta else ""
        self.ic.setPixmap(icon("folder" if carpeta else {"video": "film", "audio": "music", "image": "image"}.get(k, "import"),
                               C.accent if path else C.soft).pixmap(20 if self.small else 28, 20 if self.small else 28))
        self.x.setVisible(bool(path))
        self.setAccessibleName(self.name.text())
        self._paint(False)
        if cambia:
            self.changed.emit(path)

    def get(self) -> str:
        return self.path

    def _paint(self, over):
        self.setStyleSheet(f"FileBox {{ border:{'1px solid' if self.path else '1.5px dashed'} "
                           f"{C.accent if over or self.hasFocus() else C.line}; border-radius:12px; background:{C.bg}; }}")

    def focusInEvent(self, e):
        super().focusInEvent(e)
        self._paint(False)

    focusOutEvent = focusInEvent

    def browse(self):
        if "folder" in self.kinds:
            r = folder(self, t("Elige una carpeta"))
        else:
            r = (open_files(self, t("Elige un archivo"), self.kinds, False) or [""])[0]
        if r:
            self.set(r)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.browse()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.browse()
        else:
            super().keyPressEvent(e)

    def _ok(self, e) -> str:
        return next((u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile() and accepts(u.toLocalFile(), self.kinds)), "")

    def dragEnterEvent(self, e):
        if self._ok(e):
            e.acceptProposedAction()
            self._paint(True)

    def dragLeaveEvent(self, e):
        self._paint(False)

    def dropEvent(self, e):
        e.acceptProposedAction()
        self.set(os.path.normpath(self._ok(e)))


# ── formulario ───────────────────────────────────────────────────────────────

class Form(QWidget):
    changed = Signal()

    def __init__(self, name: str, groups: list, **values):
        """`values` manda sobre lo recordado y sobre los valores de fábrica."""
        super().__init__()
        self.form = name
        self.fields, self.groups, self.first = {}, [], {}
        viejo = settings.get(f"form.{name}", {}) if name else {}
        partes = []
        for g in groups:
            items = [label(t(g["desc"]), "soft", True)] if g["desc"] else []
            for f in g["fields"]:
                items.append(self._make(f, values.get(f["key"], viejo.get(f["key"], f["value"]))))
            extra = None
            if g["toggle"]:
                k = g["toggle"]
                extra = Toggle(bool(values.get(k, viejo.get(k, g["on"]))), lambda _=0: self._touch(), t(g["title"]))
                self.fields[k] = (extra.isChecked, extra.set, None, None)
                self.first[k] = g["on"]
            if g["title"]:
                s = Section(t(g["title"]), *items, opened=g["opened"], extra=extra)
            else:
                s = box(col(*items, gap=11))
            self.groups.append((s, g["show"]))
            partes.append(s)
        self.setLayout(col(*partes, None, gap=10))
        self._sync()

    def _make(self, f, v) -> QWidget:
        k, nom, tip = f["key"], t(f["name"]), t(f["hint"]) if f["hint"] else ""
        self.first[k] = f["value"]
        try:
            if f["kind"] == "num":
                w = Slider(nom, f["lo"], f["hi"], min(f["hi"], max(f["lo"], float(v))), f["unit"], f["k"], f["dec"], f["value"], curve=f["curve"])
                w.changed.connect(lambda _: self._touch())
                par = (w.get, w.set)
            elif f["kind"] == "yes":
                b = Toggle(bool(v), lambda _: self._touch(), nom)
                w, par = box(row(label(nom, "", True), None, b)), (b.isChecked, b.set)
                w.layout().setStretch(0, 1)
            elif f["kind"] == "pick":
                b = Combo(f["options"], v if v in f["options"] else f["value"], lambda _: self._touch())
                b.setAccessibleName(nom)
                w, par = box(row((label(nom), 2), (b, 3))), (b.get, b.set)
            elif f["kind"] == "seg":
                b = Segment(f["options"], v if v in f["options"] else f["value"], lambda _: self._touch())
                w, par = box(col(*([label(nom)] if nom else []), b, gap=5)), (b.get, b.set)
            elif f["kind"] == "color":
                b = ColorBtn(v, lambda _: self._touch())
                w, par = box(row(label(nom), None, b)), (b.get, b.set)
            elif f["kind"] == "file":
                b = FileBox(f["kinds"], small=True)
                b.changed.connect(lambda _: self._touch())
                w, par = box(col(label(nom), b, gap=5)), (b.get, b.set)
            else:
                b = QLineEdit(str(v))
                b.setAccessibleName(nom)
                b.textChanged.connect(lambda _: self._touch())
                w, par = box(row(label(nom), None, (b, 1))), (lambda: b.text().strip(), lambda x: b.setText(str(x)))
        except (TypeError, ValueError):         # un ajuste guardado que ya no vale
            return self._make(f, f["value"])
        if tip:
            w = box(col(w, label(tip, "soft", True), gap=3))
        self.fields[k] = (*par, w, f["show"])
        return w

    def _touch(self):
        self._sync()
        self.changed.emit()

    def _sync(self):
        v = self.values()
        for _, _, w, show in self.fields.values():
            if show:
                w.setVisible(bool(show(v)))
        for s, show in self.groups:
            if show:
                s.setVisible(bool(show(v)))

    def values(self) -> dict:
        return {k: f[0]() for k, f in self.fields.items()}

    def set_values(self, d: dict):
        for k, v in d.items():
            if k in self.fields:
                self.fields[k][1](v)
        self._touch()

    def reset(self):
        self.set_values(self.first)

    def save(self) -> dict:
        v = self.values()
        settings.set(f"form.{self.form}", v)
        return v


# ── ventanas ─────────────────────────────────────────────────────────────────

class Dialog(QDialog):
    """Ventana de la casa: título, texto, contenido con desplazamiento y botones."""

    def __init__(self, parent, title: str, text: str = "", body: QWidget | None = None, width: int = 460, tall: bool = False):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(min(width, 420))
        self.resize(width, 200)
        self.foot = QHBoxLayout()
        self.foot.setSpacing(8)
        self.foot.addStretch(1)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 16)
        lay.setSpacing(12)
        lay.addWidget(label(title, "h2", True))
        if text:
            lay.addWidget(label(text, "soft", True))
        lay.addLayout(self.foot)
        if body is not None:
            self.fill(body, width, tall)

    def event(self, e) -> bool:
        """Qt no hace crecer una ventana cuando un texto de varias líneas no cabe: lo corta. Aquí crece ella."""
        r = super().event(e)
        if e.type() in (QEvent.Type.Show, QEvent.Type.LayoutRequest) and self.layout():
            alto = min(self.layout().totalMinimumHeightForWidth(self.width()), self.screen().availableGeometry().height() - 40)
            if alto > self.height():
                self.resize(self.width(), alto)
        return r

    def exec(self) -> int:
        r = super().exec()
        self.deleteLater()      # si no, cada ventana cerrada sigue viva (unos 100 controles y 3 MB) hasta salir de la app
        return r

    def fill(self, body: QWidget, width: int = 460, tall: bool = False, most: int = 760):
        """Pone el contenido; `tall` = con desplazamiento, para lo que no cabe siempre."""
        lay = self.layout()
        if tall:
            lay.insertWidget(lay.count() - 1, scroll(body), 1)
            p = self.parentWidget()
            self.resize(width, max(360, min((p.window().height() if p else 800) - 60, most)))
        else:
            lay.insertWidget(lay.count() - 1, body, 1)

    def button(self, text: str, on=None, kind: str = "", ic: str = "") -> QPushButton:
        b = btn(text, ic, on or self.reject, kind)
        self.foot.addWidget(b)
        if kind == "accent":
            b.setDefault(True)
        else:
            b.setAutoDefault(False)
        return b


def ask(parent, title: str, text: str, yes_text: str, no_text: str = "", danger: bool = False) -> bool:
    d = Dialog(parent, title, text)
    d.button(no_text or t("Cancelar"))
    d.button(yes_text, d.accept, "accent")
    return d.exec() == QDialog.DialogCode.Accepted


def choose(parent, title: str, text: str, options: dict) -> str:
    """{clave: texto}; la última es la recomendada. "" si se cierra."""
    d, r = Dialog(parent, title, text), [""]

    def toma(k):
        r[0] = k
        d.accept()
    for i, (k, n) in enumerate(options.items()):
        d.button(n, lambda _=0, k=k: toma(k), "accent" if i == len(options) - 1 else "")
    d.exec()
    return r[0]


def form(parent, title: str, text: str, name: str, groups: list, ok: str, check=None, **values) -> dict | None:
    """Ventana con un formulario. `check(valores)` → aviso bajo los campos (o "")."""
    f = Form(name, groups, **values)
    nota = label("", "soft", True)
    nota.setStyleSheet(f"color:{C.gold};")
    d = Dialog(parent, title, text, box(col(f, nota, gap=8)))

    def mira():
        s = check(f.values()) if check else ""
        nota.setText(s)
        nota.setVisible(bool(s))
        d.adjustSize()
    f.changed.connect(mira)
    d.foot.insertWidget(0, btn(t("Valores normales"), "reset", f.reset, "ghost"))
    d.button(t("Cancelar"))
    d.button(ok, d.accept, "accent")
    mira()
    return f.save() if d.exec() == QDialog.DialogCode.Accepted else None

