"""La pantalla de inicio: empezar un video, usar una herramienta suelta o seguir un proyecto."""

import hashlib
import os
import time

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QGridLayout, QMenu, QVBoxLayout, QWidget

from core import settings
from core.i18n import t
from studio.library import Card
from studio.style import C, Tiles, col, icon, label, row, scroll
from studio.tools import TOOLS

START = [
    ("16:9", "film", "Video nuevo", "Horizontal, para YouTube."),
    ("9:16", "resize", "Video vertical", "Para TikTok, Reels y Shorts."),
    ("abrir", "folder", "Abrir un proyecto", "Sigue uno que ya guardaste."),
]


def cover_file(project: str) -> str:
    """Miniatura de un proyecto guardado, en la carpeta de ajustes."""
    return os.path.join(settings.config_dir(), "portadas", hashlib.sha256(os.path.abspath(project).encode()).hexdigest()[:24] + ".jpg")


def save_cover(project: str, img: QImage | None) -> None:
    if img is None or img.isNull():
        return
    f = cover_file(project)
    try:
        os.makedirs(os.path.dirname(f), exist_ok=True)
        img.convertToFormat(QImage.Format.Format_RGB32).scaled(
            352, 198, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation).save(f, "JPG", 80)
        vivas = {os.path.basename(cover_file(p)) for p in settings.get("recent", [])}
        for n in os.listdir(os.path.dirname(f)):        # las de proyectos que ya no están en la lista
            if n.endswith(".jpg") and n not in vivas:
                os.unlink(os.path.join(os.path.dirname(f), n))
    except OSError:
        pass            # es un adorno: sin ella sale el icono


def ago(ts: float) -> str:
    d = int((time.time() - ts) / 86400)
    return t("Hoy") if d <= 0 else t("Ayer") if d == 1 else t("Hace {n} días").format(n=d) if d < 31 else time.strftime("%d/%m/%Y", time.localtime(ts))


class Home(QWidget):
    start = Signal(str)             # formato del video nuevo, o «abrir»
    tool = Signal(str)
    project = Signal(str)           # ruta de un proyecto reciente

    def __init__(self):
        super().__init__()
        arriba = QGridLayout()
        arriba.setSpacing(12)
        for i, (k, ic, nom, desc) in enumerate(START):
            c = Card(k, ic, t(nom), t(desc), True)
            c.setMinimumHeight(98)
            c.clicked.connect(self.start)
            arriba.addWidget(c, 0, i)
            arriba.setColumnStretch(i, 1)
        fichas = QGridLayout()
        fichas.setSpacing(10)
        for i, c in enumerate(TOOLS):
            k = Card(c.key, c.icon, t(c.title), t(c.desc))
            k.clicked.connect(self.tool)
            fichas.addWidget(k, i // 3, i % 3)
        for i in range(3):
            fichas.setColumnStretch(i, 1)
        self.tiles = Tiles((176, 99), plus=False)
        self.tiles.clicked.connect(lambda p: self.project.emit(p))
        self.tiles.menu.connect(self._menu)
        self.recent_title = label(t("Tus proyectos"), "h2")
        dentro = QWidget()
        dentro.setMaximumWidth(1080)
        dentro.setLayout(col(
            label(t("¿Qué quieres hacer?"), "h1"),
            label(t("Arrastra aquí tus videos, fotos o música para empezar a editar."), "soft", True), arriba, 6,
            self.recent_title, self.tiles, 6,
            label(t("Herramientas rápidas"), "h2"),
            label(t("Para hacer una sola cosa con un archivo, sin abrir el editor."), "soft", True), fichas, None,
            gap=10, margins=(24, 26, 24, 20)))
        todo = QWidget()
        todo.setLayout(row(None, (dentro, 100), None))
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(scroll(todo))
        self.refresh()

    def refresh(self):
        fs = [p for p in settings.get("recent", []) if isinstance(p, str) and os.path.isfile(p)][:8]
        items = []
        for p in fs:
            im = QImage(cover_file(p))
            items.append({"key": p, "label": os.path.splitext(os.path.basename(p))[0], "icon": "film", "tag": ago(os.path.getmtime(p)),
                          **({} if im.isNull() else {"image": im})})
        self.tiles.set_items(items)
        self.tiles.setVisible(bool(items))
        self.recent_title.setVisible(bool(items))

    def _menu(self, key, pos):
        m = QMenu(self)
        m.addAction(icon("folder", C.soft), t("Abrir"), lambda: self.project.emit(key))
        m.addAction(icon("close", C.soft), t("Quitar de la lista"), lambda: self._forget(key))
        m.exec(pos)

    def _forget(self, key):
        settings.set("recent", [p for p in settings.get("recent", []) if p != key])
        self.refresh()

