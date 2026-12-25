"""
Aspecto de toda la app: colores, iconos y los controles que se repiten.

Los iconos se dibujan aquí con trazos propios (24×24): no dependen de fuentes ni
de imágenes sueltas y salen nítidos en cualquier pantalla.
"""

import functools
import html
import math
import os

from PySide6.QtCore import (QByteArray, QDir, QEvent, QLibraryInfo, QLocale, QMimeData, QPoint, QPointF, QRectF, QSize, Qt,
                            QTimer, QTranslator, Signal)
from PySide6.QtGui import (QColor, QDrag, QFont, QFontDatabase, QFontMetrics, QIcon, QKeyEvent, QPainter,
                           QPainterPath, QPalette, QPen, QPixmap)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QAbstractButton, QApplication, QColorDialog, QComboBox, QDoubleSpinBox, QFrame,
                               QGridLayout, QHBoxLayout, QLabel, QLayout, QMenu, QPushButton, QScrollArea, QSlider, QToolButton, QVBoxLayout, QWidget, QWidgetAction)

from core.i18n import RTL, get_lang, t
from studio.fonts import BREAK

THEMES = {
    "oscuro": dict(bg="#0c0f14", panel="#141920", raised="#1c232d", hover="#27303d", line="#252d39", text="#eaeff6",
                   soft="#95a2b5", faint="#5d6a7d", accent="#2bd4d9", on_accent="#04262a", gold="#f3ba2f", bad="#ff6b6b",
                   ok="#4ade80", video="#2563a8", image="#2b7a8c", audio="#1d8a5f", text_clip="#a65b22", shape="#7a4bb8",
                   stage="#07090c"),
    "claro": dict(bg="#e9edf2", panel="#f8fafc", raised="#ffffff", hover="#dfe6ee", line="#d2dae4", text="#16202c",
                  soft="#53627a", faint="#8b98ab", accent="#05676f", on_accent="#ffffff", gold="#805900", bad="#b42626",
                  ok="#12703a", video="#4c8fd6", image="#4aa3b8", audio="#3fae80", text_clip="#d98a4b", shape="#9d75d6",
                  stage="#c9d1db"),
}


class C:
    """Colores del tema activo: `C.accent`, `C.panel`…"""


REGION = {"es": "es_ES", "en": "en_US", "pt": "pt_BR", "fr": "fr_FR", "it": "it_IT", "id": "id_ID", "fil": "fil_PH", "tr": "tr_TR",
          "el": "el_GR", "ja": "ja_JP", "zh": "zh_CN", "hi": "hi_IN", "ar": "ar_MA", "fa": "en_US"}     # ar y fa, con cifras 0-9
# «Inter» no trae estas letras, y el japonés y el chino comparten códigos con dibujos distintos: hay que decir cuál.
LETTERS = {"ja": ("Yu Gothic UI", "Meiryo UI", "Hiragino Sans", "Noto Sans CJK JP", "Noto Sans JP"),
           "zh": ("Microsoft YaHei UI", "PingFang SC", "Noto Sans CJK SC", "Noto Sans SC"),
           "hi": ("Noto Sans Devanagari", "Nirmala UI", "Kohinoor Devanagari", "Lohit Devanagari")}


def _speak(app: QApplication) -> list[str]:
    """Pone a Qt en el idioma de la app: decimales, menú de copiar y pegar, sentido de la escritura. Devuelve las letras."""
    lang = get_lang()
    # Los decimales, como en el idioma de la app: 0.5 en inglés y 0,5 en español (salvo que el equipo use punto).
    if lang in RTL or lang != QLocale.system().name().split("_")[0]:
        QLocale.setDefault(QLocale(REGION[lang]))
    q = QTranslator(app)
    if any(q.load(f"qtbase_{x}", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)) for x in (lang, REGION[lang])):
        app.installTranslator(q)
    app.setLayoutDirection(Qt.LayoutDirection.RightToLeft if lang in RTL else Qt.LayoutDirection.LeftToRight)
    hay = set(QFontDatabase.families()) if lang in LETTERS else ()
    return ["Inter", *(x for x in LETTERS.get(lang, ()) if x in hay)]


def painted(f):
    """Para los `paintEvent` largos: el pincel se suelta aunque dibujar falle. Si queda vivo, Qt cierra la app de golpe."""
    @functools.wraps(f)
    def paint(self, e):
        with QPainter(self) as p:
            f(self, e, p)
    return paint


def ltr(w: QWidget) -> QWidget:
    """Lo que va por tiempo o por números (línea de tiempo, reproductor, barras) no se voltea en árabe ni en persa."""
    w.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
    return w


def apply(app: QApplication, theme: str = "oscuro") -> None:
    for k, v in THEMES.get(theme, THEMES["oscuro"]).items():
        setattr(C, k, v)
    C.theme = theme
    pix.cache_clear()
    letras = _speak(app)
    f = QFont(letras)
    f.setPixelSize(13)
    app.setFont(f)
    p = QPalette()
    R = QPalette.ColorRole
    for rol, col in ((R.Window, C.bg), (R.Base, C.raised), (R.AlternateBase, C.panel), (R.Button, C.raised),
                     (R.Text, C.text), (R.WindowText, C.text), (R.ButtonText, C.text), (R.PlaceholderText, C.faint),
                     (R.Highlight, C.accent), (R.HighlightedText, C.on_accent), (R.ToolTipBase, C.raised),
                     (R.ToolTipText, C.text), (R.Link, C.accent)):
        p.setColor(rol, QColor(col))
    for rol in (R.Text, R.WindowText, R.ButtonText):
        p.setColor(QPalette.ColorGroup.Disabled, rol, QColor(C.faint))
    app.setStyle("Fusion")
    app.setPalette(p)
    QDir.setSearchPaths("clearcut", [os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")])
    # La primera regla es por macOS: allí setFont() no basta, cada tipo de control trae la letra del sistema.
    app.setStyleSheet(f"""
QWidget {{ font-family:{", ".join(f'"{x}"' for x in letras)}; font-size:13px; }}
QToolTip {{ background:{C.raised}; color:{C.text}; border:1px solid {C.line}; padding:5px 8px; border-radius:6px; }}
QLabel[soft="true"] {{ color:{C.soft}; }}
QLabel[h1="true"] {{ font-size:26px; font-weight:700; }}
QLabel[h2="true"] {{ font-size:16px; font-weight:650; }}
QLabel[h3="true"] {{ font-size:12px; font-weight:650; color:{C.soft}; }}
QFrame[panel="true"] {{ background:{C.panel}; border:1px solid {C.line}; border-radius:12px; }}
QFrame[card="true"] {{ background:{C.raised}; border:1px solid {C.line}; border-radius:12px; }}
QFrame[hot="true"]:hover {{ background:{C.hover}; border-color:{C.faint}; }}
QFrame[hot="true"]:focus {{ border-color:{C.accent}; }}
QToolButton[kind="side"] {{ background:transparent; border:1px solid transparent; border-radius:9px; padding:3px 1px; font-size:11px; color:{C.soft}; }}
QToolButton[kind="side"]:hover {{ background:{C.raised}; color:{C.text}; }}
QToolButton[kind="side"]:checked {{ background:{C.hover}; color:{C.accent}; }}
QToolButton[kind="side"]:focus {{ border-color:{C.accent}; }}
QPushButton, QToolButton {{ background:{C.raised}; border:1px solid {C.line}; border-radius:8px; padding:7px 13px; }}
QPushButton:hover, QToolButton:hover {{ background:{C.hover}; }}
QPushButton:focus, QToolButton:focus {{ border-color:{C.accent}; }}
QPushButton:disabled, QToolButton:disabled {{ color:{C.faint}; }}
QPushButton[kind="accent"] {{ background:{C.accent}; color:{C.on_accent}; border:2px solid {C.accent}; font-weight:700; padding:6px 16px; }}
QPushButton[kind="accent"]:hover {{ background:{QColor(C.accent).lighter(112).name()}; border-color:{QColor(C.accent).lighter(112).name()}; }}
QPushButton[kind="accent"]:focus {{ border-color:{C.text}; }}
QPushButton[kind="accent"]:disabled {{ background:{C.hover}; border-color:{C.hover}; color:{C.faint}; }}
QPushButton[kind="ghost"], QToolButton[kind="ghost"] {{ background:transparent; border:1px solid transparent; padding:6px 9px; }}
QPushButton[kind="ghost"]:hover, QToolButton[kind="ghost"]:hover {{ background:{C.hover}; }}
QPushButton[kind="ghost"]:focus, QToolButton[kind="ghost"]:focus {{ border-color:{C.accent}; }}
QPushButton[kind="ghost"]:checked, QToolButton[kind="ghost"]:checked {{ background:{C.hover}; color:{C.accent}; }}
QPushButton[kind="gold"] {{ background:transparent; border:1px solid {C.gold}; color:{C.gold}; font-weight:650; }}
QPushButton[kind="gold"]:hover {{ background:{C.gold}; color:{'#1a1200' if theme != 'claro' else '#fff'}; }}
QPushButton[seg="true"] {{ border-radius:7px; border:1px solid transparent; background:transparent; padding:5px 6px; color:{C.soft}; }}
QPushButton[seg="true"]:hover {{ color:{C.text}; }}
QPushButton[seg="true"]:checked {{ background:{C.hover}; color:{C.text}; font-weight:650; }}
QPushButton[seg="true"]:focus {{ border-color:{C.accent}; }}
QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QDoubleSpinBox, QSpinBox {{ background:{C.raised}; border:1px solid {C.line};
  border-radius:7px; padding:6px 8px; selection-background-color:{C.accent}; selection-color:{C.on_accent}; }}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus, QDoubleSpinBox:focus, QSpinBox:focus {{ border-color:{C.accent}; }}
QComboBox::drop-down {{ border:none; width:22px; }}
QComboBox QAbstractItemView {{ background:{C.raised}; border:1px solid {C.line}; padding:4px; outline:none; }}
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button, QSpinBox::up-button, QSpinBox::down-button {{ width:0; }}
QMenu {{ background:{C.raised}; border:1px solid {C.line}; border-radius:8px; padding:6px; }}
QMenu::item {{ padding:7px 26px 7px 12px; border-radius:6px; }}
QMenu::item:selected {{ background:{C.hover}; }}
QMenu::item:disabled {{ color:{C.faint}; }}
QMenu::separator {{ height:1px; background:{C.line}; margin:5px 8px; }}
QScrollArea {{ background:transparent; border:none; }}
QScrollBar:vertical {{ width:10px; background:transparent; margin:0; }}
QScrollBar:horizontal {{ height:10px; background:transparent; margin:0; }}
QScrollBar::handle {{ background:{C.hover}; border-radius:4px; margin:1px; min-height:28px; min-width:28px; }}
QScrollBar::handle:hover {{ background:{C.faint}; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background:none; border:none; width:0; height:0; }}
QSlider::groove:horizontal {{ height:4px; border-radius:2px; background:{C.hover}; }}
QSlider::sub-page:horizontal {{ background:{C.accent}; border-radius:2px; }}
QSlider::handle:horizontal {{ width:14px; height:14px; margin:-5px 0; border-radius:7px; background:{'#f4f8fb' if theme != 'claro' else C.accent}; }}
QSlider::handle:horizontal:focus {{ border:2px solid {C.accent}; width:12px; height:12px; }}
QProgressBar {{ background:{C.hover}; border:none; border-radius:4px; height:8px; text-align:center; }}
QProgressBar::chunk {{ background:{C.accent}; border-radius:4px; }}
QCheckBox {{ spacing:8px; }}
QCheckBox::indicator, QListWidget::indicator {{ width:14px; height:14px; border:1px solid {C.soft}; border-radius:4px; background:{C.raised}; }}
QCheckBox::indicator:checked, QListWidget::indicator:checked {{ background:{C.accent}; border-color:{C.accent}; image:url(clearcut:check-{theme if theme in THEMES else "oscuro"}.svg); }}
QCheckBox::indicator:focus {{ border:2px solid {C.text}; width:12px; height:12px; }}
QPushButton[kind="use"]:checked {{ border-color:{C.accent}; background:{C.hover}; }}
QTabWidget::pane {{ border:1px solid {C.line}; border-radius:10px; top:-1px; }}
QTabBar::tab {{ background:transparent; color:{C.soft}; padding:8px 14px; border:none; border-bottom:2px solid transparent; }}
QTabBar::tab:hover {{ color:{C.text}; }}
QTabBar::tab:selected {{ color:{C.accent}; border-bottom-color:{C.accent}; }}
QSplitter::handle {{ background:transparent; }}
QSplitter::handle:hover {{ background:{C.accent}; }}
""")


# ── iconos ───────────────────────────────────────────────────────────────────
_I = {
    "play": "f:M7 4.5v15l12.5-7.5z", "pause": "f:M7 5h3.6v14H7zM13.4 5H17v14h-3.6z", "stop": "f:M6 6h12v12H6z",
    "start": "M6 5v14M19 5.5v13L9.5 12z", "end": "M18 5v14M5 5.5v13l9.5-6.5z",
    "prev": "M15 5l-7 7 7 7", "next": "M9 5l7 7-7 7", "up": "M5 15l7-7 7 7", "down": "M5 9l7 7 7-7",
    "cut": "M6 9a3 3 0 100-6 3 3 0 000 6zM6 21a3 3 0 100-6 3 3 0 000 6zM8.2 8l12 9.5M8.2 16l12-9.5",
    "split": "M12 3v18M8 7H4.5A1.5 1.5 0 003 8.500v7A1.5 1.5 0 004.5 17H8M16 7h3.500A1.5 1.5 0 0121 8.500v7a1.5 1.5 0 01-1.5 1.500H16",
    "trim_l": "M6 4v16M10 7h9.500v10H10z", "trim_r": "M18 4v16M4.5 7H14v10H4.500z",
    "trash": "M4 7h16M9.5 7V4h5v3M6.5 7l1 13h9l1-13M10.300 11v5.500M13.700 11v5.5",
    "undo": "M8 5L4 9l4 4M4 9h10a6 6 0 010 12h-3", "redo": "M16 5l4 4-4 4M20 9H10a6 6 0 000 12h3",
    "zoom_in": "M10.5 17a6.5 6.5 0 100-13 6.5 6.5 0 000 13zM15.5 15.500L21 21M10.5 7.700v5.600M7.700 10.500h5.600",
    "zoom_out": "M10.5 17a6.5 6.5 0 100-13 6.5 6.5 0 000 13zM15.5 15.500L21 21M7.700 10.500h5.600",
    "fit": "M3 12h18M6.5 8.500L3 12l3.5 3.500M17.5 8.500L21 12l-3.5 3.5",
    "magnet": "M5 4h4v8a3 3 0 006 0V4h4v8a7 7 0 01-14 0zM5 8h4M15 8h4",
    "link": "M10 14a4 4 0 006 0l3-3a4 4 0 00-6-6l-1 1M14 10a4 4 0 00-6 0l-3 3a4 4 0 006 6l1-1",
    "plus": "M12 5v14M5 12h14", "minus": "M5 12h14", "close": "M6 6l12 12M18 6L6 18", "check": "M4.5 12.500l5 5L20 7",
    "film": "M4 5h16v14H4zM8 5v14M16 5v14M4 9.700h4M4 14.300h4M16 9.700h4M16 14.300h4",
    "image": "M4 5h16v14H4zM4 16l5-5 4.5 4.500L16 13l4 4M15.5 10a1.300 1.300 0 100-2.600 1.300 1.300 0 000 2.600z",
    "music": "M9 18V6l11-2v12M9 18a2.700 2.700 0 11-5.400 0A2.700 2.700 0 019 18zM20 16a2.700 2.700 0 11-5.400 0 2.700 2.700 0 015.400 0z",
    "text": "M5 7V5h14v2M12 5v14M9 19h6", "trans": "M4 6h9v12H4zM13 8h7v10h-9M7 12h6M10.5 9.500L13 12l-2.5 2.5",
    "magic": "M5 19L15 9M13.5 7.500l3 3M18 3v4M16 5h4M7 4v3M5.5 5.500h3M19 14v3M17.5 15.500h3",
    "color": "M12 21a9 9 0 110-18c5 0 9 3.5 9 7.5 0 2.5-2 4-4 4h-2a1.800 1.800 0 00-1 3.300c.8 1.200 0 3.200-2 3.200zM7.5 12.500h.01M9.5 8h.01M14.5 7.500h.01M17.300 11h.01",
    "shapes": "M4 13h7v7H4zM16.5 20a3.5 3.5 0 100-7 3.5 3.5 0 000 7zM12 3l4.5 7h-9z",
    "mic": "M12 14.500a3 3 0 003-3V6a3 3 0 00-6 0v5.500a3 3 0 003 3zM5.5 11.500a6.5 6.5 0 0013 0M12 18v3M8.5 21h7",
    "sub": "M4 5h16v14H4zM7 12.500h4M13.5 12.500H17M7 15.500h7M16 15.500h1",
    "volume": "M4 9.500v5h3.500L12 18.500v-13L7.5 9.500zM15.5 9a4 4 0 010 6M18 6.500a8 8 0 010 11",
    "mute": "M4 9.500v5h3.500L12 18.500v-13L7.5 9.500zM16 9.500l5 5M21 9.500l-5 5",
    "eye": "M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12zM12 15a3 3 0 100-6 3 3 0 000 6z",
    "eye_off": "M4 4l16 16M9.5 6A9 9 0 0112 5.500c6 0 9.5 6.5 9.5 6.500a16 16 0 01-3 3.700M6 7.700A15 15 0 002.5 12S6 18.5 12 18.500a9 9 0 004-1",
    "lock": "M6 11h12v9H6zM8.5 11V7.500a3.5 3.5 0 017 0V11", "unlock": "M6 11h12v9H6zM8.5 11V7.500a3.5 3.5 0 016.800-1.200",
    "speed": "M12 14l4.5-5M4.5 18a9 9 0 1115 0M12 14.800a.8.8 0 100-1.600.8.8 0 000 1.600z",
    "anim": "M4 12h5M2.5 8h5M4 16h4M15 17a5 5 0 100-10 5 5 0 000 10z",
    "person": "M12 11.500a4 4 0 100-8 4 4 0 000 8zM4.5 20.500a7.5 7.5 0 0115 0",
    "key": "M12 3.500l6 8.5-6 8.500L6 12z", "key_on": "f:M12 3.500l6 8.5-6 8.500L6 12z",
    "home": "M4 11l8-7 8 7v9h-5.500v-6h-5v6H4z", "tools": "M14 6a4 4 0 015-1l-2.5 2.5 2 2L21 7a4 4 0 01-5.5 5L8 19.500a2 2 0 01-3-3L12.5 9A4 4 0 0114 6z",
    "export": "M12 15V4M8 7.500L12 3.500l4 4M5 13.500V20h14v-6.5", "import": "M12 4v11M8 11.500l4 4 4-4M5 13.500V20h14v-6.5",
    "folder": "M3.5 6h6l2 2.500h9V19h-17z", "save": "M5 4h11l3 3v13H5zM8 4v5h7V4M8 20v-6h8v6", "file": "M6 3.500h8l4 4v13H6zM14 3.500v4h4",
    "flag": "M6 21V4M6 4.500h11.500l-2.500 4 2.500 4H6", "heart": "M12 20s-8-4.700-8-10.500A4.5 4.5 0 0112 7a4.5 4.5 0 018 2.500C20 15.300 12 20 12 20z",
    "heart_on": "f:M12 20.500S3.5 15.5 3.5 9.500A4.700 4.700 0 0112 6.700a4.700 4.700 0 018.5 2.800c0 6-8.5 11-8.5 11z",
    "gear": "M12 15.200a3.200 3.200 0 100-6.400 3.200 3.200 0 000 6.400zM19 12c0-.6 0-1-.2-1.500l2-1.5-2-3.400-2.300 1a7 7 0 00-2.600-1.500L13.5 2.500h-4L9.100 5.100a7 7 0 00-2.600 1.500l-2.300-1-2 3.400 2 1.500a7 7 0 000 3l-2 1.5 2 3.400 2.300-1a7 7 0 002.600 1.500l.4 2.600h4l.4-2.600a7 7 0 002.600-1.500l2.300 1 2-3.400-2-1.500c.2-.5.2-1 .2-1.500z",
    "bolt": "M13 2.500L5 13.500h6L10 21.500l8.5-11.500H12.500z", "help": "M12 21a9 9 0 100-18 9 9 0 000 18zM9.5 9.300a2.600 2.600 0 015 .7c0 1.800-2.5 2-2.5 4M12 17h.01",
    "info": "M12 21a9 9 0 100-18 9 9 0 000 18zM12 11v5.500M12 7.700h.01", "full": "M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5",
    "more": "M5.5 12h.01M12 12h.01M18.5 12h.01", "copy": "M8 8h12v12H8zM16 8V4H4v12h4", "loop": "M4 11a7 7 0 0112-4.500L19 9M19 4v5h-5M20 13a7 7 0 01-12 4.500L5 15M5 20v-5h5",
    "marker": "M6 3.500h12v11l-6 6-6-6z", "resize": "M4 14v6h6M20 10V4h-6M4 20l6.5-6.500M20 4l-6.5 6.5", "wave": "M3 12h1.500M7.5 8v8M11 4v16M14.5 8v8M18 10.500v3M21 12h.01",
    "al_left": "M4 6h16M4 12h10M4 18h13", "al_center": "M4 6h16M7 12h10M5.500 18h13", "al_right": "M4 6h16M10 12h10M7 18h13",
    "silence": "M3 10v4M6.5 7v10M10 12h4M17.5 7v10M21 10v4", "grid": "M4 4h16v16H4zM4 9.300h16M4 14.700h16M9.300 4v16M14.700 4v16",
    "crop": "M7 2.500V17h14.500M2.5 7H17v14.5", "flip": "M12 3v18M9 7L3.5 17H9zM15 7l5.5 10H15z", "rotate": "M19 12a7 7 0 11-2-5l2.5 2.500M19.5 4v5.500H14",
    "star": "M12 3.500l2.600 5.5 6 .8-4.400 4.200 1.100 6L12 17l-5.300 3 1.100-6L3.400 9.800l6-.8z", "search": "M10.5 17a6.5 6.5 0 100-13 6.5 6.5 0 000 13zM15.5 15.500L21 21",
    "reset": "M5 5v5h5M5.5 10A7.5 7.5 0 1112 19.5", "camera": "M3.5 8h4l1.5-2.500h6L16.5 8h4v11h-17zM12 16.500a3.5 3.5 0 100-7 3.5 3.5 0 000 7z",
    "cloud": "M7 18.500a4.5 4.5 0 01-.5-9A6 6 0 0118 11a3.800 3.800 0 010 7.500z", "globe": "M12 21a9 9 0 100-18 9 9 0 000 18zM3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18",
}


@functools.lru_cache(512)
def pix(name: str, color: str = "", size: int = 20, scale: float = 2.0) -> QPixmap:
    d = _I.get(name) or _I["info"]
    lleno = d.startswith("f:")
    color = color or C.text
    est = f'fill="{color}"' if lleno else \
        f'fill="none" stroke="{color}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"'
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path {est} d="{d[2:] if lleno else d}"/></svg>'
    p = QPixmap(int(size * scale), int(size * scale))
    p.fill(Qt.GlobalColor.transparent)
    q = QPainter(p)
    QSvgRenderer(QByteArray(svg.encode())).render(q)
    q.end()
    p.setDevicePixelRatio(scale)
    return p


def icon(name: str, color: str = "", on: str = "") -> QIcon:
    i = QIcon(pix(name, color))
    i.addPixmap(pix(name, C.faint), QIcon.Mode.Disabled)
    if on:
        i.addPixmap(pix(name, on), QIcon.Mode.Normal, QIcon.State.On)
    return i


# ── ayudas de montaje ────────────────────────────────────────────────────────
def prop(w, **k):
    for a, b in k.items():
        w.setProperty(a, b)
    return w


def plain(s: str) -> str:
    """Para `setToolTip`: Qt lee como HTML lo que se le parece, y un nombre de archivo podría traer una imagen de la red."""
    return f"<qt>{html.escape(s)}</qt>" if "<" in s else s


def label(text: str, kind: str = "", wrap: bool = False) -> QLabel:
    q = QLabel(text)
    # Los nombres de archivo y los mensajes de error no se interpretan como HTML.
    q.setTextFormat(Qt.TextFormat.PlainText)
    if kind:
        q.setProperty(kind, True)
    q.setWordWrap(wrap)
    if wrap and QApplication.layoutDirection() == Qt.LayoutDirection.RightToLeft:
        q.setContentsMargins(8, 0, 0, 0)    # Qt corre cada renglón el ancho de un espacio y cortaba la última letra
    return q


def btn(text: str = "", ic: str = "", on=None, kind: str = "", tip: str = "", check: bool = False, size: int = 18) -> QPushButton:
    b = QPushButton(text)
    col = {"accent": C.on_accent, "gold": C.gold}.get(kind, "")
    if ic:
        b.setIcon(icon(ic, col, C.accent if check else ""))
        b.setIconSize(QSize(size, size))
    if kind:
        b.setProperty("kind", kind)
    b.setCheckable(check)
    if tip:
        b.setToolTip(plain(tip))
        b.setAccessibleName(tip)
    if on:
        b.clicked.connect(lambda *_: on())
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    if not text:
        b.setFixedSize(size + 16, size + 16)
        b.setStyleSheet("padding:0")
    b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
    return b


def row(*items, gap: int = 8, margins=(0, 0, 0, 0)) -> QHBoxLayout:
    return _box(QHBoxLayout(), items, gap, margins)


def col(*items, gap: int = 8, margins=(0, 0, 0, 0)) -> QVBoxLayout:
    return _box(QVBoxLayout(), items, gap, margins)


def _box(b, items, gap, margins):
    b.setSpacing(gap)
    b.setContentsMargins(*margins)
    for i in items:
        if i is None:
            b.addStretch(1)
        elif isinstance(i, int):
            b.addSpacing(i)
        elif isinstance(i, QLayout):
            b.addLayout(i)
        elif isinstance(i, tuple):
            b.addWidget(i[0], i[1])
        else:
            b.addWidget(i)
    return b


def panel(layout=None, kind: str = "panel") -> QFrame:
    f = QFrame()
    f.setProperty(kind, True)
    if layout:
        f.setLayout(layout)
    return f


def box(layout) -> QWidget:
    w = QWidget()
    w.setLayout(layout)
    return w


def _halve(s: str) -> str:
    """El texto en dos líneas lo más parejas posible; "" si no se puede."""
    cortes = [i for i, x in enumerate(s) if x == " "] or [x.start() for x in BREAK.finditer(s)]      # chino y japonés, sin espacios
    if not cortes or "\n" in s or "<" in s:
        return ""
    i = min(cortes, key=lambda i: abs(i - len(s) / 2))
    return s[:i] + "\n" + s[i:].lstrip()


class _Scroll(QScrollArea):
    """
    Panel que no se ensancha con el idioma ni con la letra del sistema (en Windows sale más ancha): si algo no cabe, parte en dos
    líneas el texto más largo de donde no cabe.
    """

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()

    def eventFilter(self, o, e):
        r = super().eventFilter(o, e)
        if e.type() == QEvent.Type.LayoutRequest and o is self.widget():
            self._fit()
        return r

    def _fit(self):
        w = self.widget()
        while w and self.isVisible() and (sobra := w.minimumSizeHint().width() - self.viewport().width()) > 0:
            x = w
            while hijos := [h for h in x.findChildren(QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly)
                            if not h.isHidden() and h.minimumSizeHint().width() > x.minimumSizeHint().width() - max(sobra, 40)]:
                x = max(hijos, key=lambda h: h.minimumSizeHint().width())
            largos = [h for h in (x, *x.findChildren(QWidget)) if isinstance(h, (QAbstractButton, QLabel)) and not h.isHidden()
                      and not (isinstance(h, QLabel) and h.wordWrap()) and _halve(h.text())]
            if not largos:
                break
            x = max(largos, key=lambda h: h.fontMetrics().horizontalAdvance(h.text()))
            x.setText(_halve(x.text()))
            for q in w.findChildren(QWidget):
                if q.layout():
                    q.layout().invalidate()
            w.layout().invalidate()


def scroll(w: QWidget) -> QScrollArea:
    s = _Scroll()
    s.setWidgetResizable(True)
    s.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    s.setWidget(w)
    s.viewport().setAutoFillBackground(False)
    w.setAutoFillBackground(False)
    return s


def clear(layout) -> None:
    while layout.count():
        i = layout.takeAt(0)
        if i.widget():
            i.widget().hide()
            i.widget().deleteLater()
        elif i.layout():
            clear(i.layout())


def clock(s: float, fps: float = 0) -> str:
    """0:05 · 1:02:03; con `fps` añade las centésimas."""
    s = max(0.0, s)
    if fps:
        s = math.floor(s * 100 + .5) / 100
    h, m, r = int(s // 3600), int(s // 60 % 60), s % 60
    a = f"{h}:{m:02d}" if h else f"{m}"
    return f"{a}:{r:05.2f}" if fps else f"{a}:{int(r):02d}"


# ── controles ────────────────────────────────────────────────────────────────
class NoWheel:
    """La rueda desplaza la página: no cambia un valor por accidente al pasar por encima."""

    def wheelEvent(self, e):
        e.ignore()


class Combo(NoWheel, QComboBox):
    """Lista de opciones `{clave: etiqueta}`."""
    picked = Signal(object)         # hay opciones que son números (tamaño, imágenes por segundo)

    def __init__(self, options: dict, value: str = "", on=None, names: bool = False):
        """`names`: son nombres propios y no se traducen (los idiomas: «Español» se busca como «Español»)."""
        super().__init__()
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(8)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)     # con el ratón no se queda las teclas del editor
        for k, v in options.items():
            self.addItem(v if names else t(v), k)
        self.set(value)
        self.activated.connect(lambda _: self.picked.emit(self.get()))
        if on:
            self.picked.connect(on)

    def get(self) -> str:
        return self.currentData()

    def set(self, v):
        i = self.findData(v)
        if i >= 0:
            self.setCurrentIndex(i)

    def paintEvent(self, e):
        super().paintEvent(e)
        QPainter(self).drawPixmap(8 if self.isRightToLeft() else self.width() - 22, (self.height() - 14) // 2, pix("down", C.soft, 14))


class Toggle(QAbstractButton):
    """Interruptor de encendido y apagado."""

    def __init__(self, value: bool = False, on=None, tip: str = ""):
        super().__init__()
        self.setCheckable(True)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setChecked(value)
        self.setFixedSize(38, 22)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        if tip:
            self.setToolTip(plain(tip))
            self.setAccessibleName(tip)
        if on:
            self.toggled.connect(on)

    def set(self, v: bool):
        self.blockSignals(True)
        self.setChecked(bool(v))
        self.blockSignals(False)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        on = self.isChecked()
        p.setPen(QPen(QColor(C.text if self.hasFocus() else C.accent if on else C.faint), 1.4))
        p.setBrush(QColor(C.accent if on else C.hover))
        p.drawRoundedRect(QRectF(1, 1, 36, 20), 10, 10)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(C.on_accent if on else C.soft))
        p.drawEllipse(QPointF(27 if on != self.isRightToLeft() else 11, 11), 6.5, 6.5)


class _Slider(NoWheel, QSlider):
    zero = 0            # desde dónde se rellena la barra: el centro en los valores con + y −

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        x = lambda v: 8 + v / max(1, self.maximum()) * (self.width() - 16)          # noqa: E731
        y = self.height() / 2
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(C.hover))
        p.drawRoundedRect(QRectF(2, y - 2, self.width() - 4, 4), 2, 2)
        a, b = sorted((x(self.zero) if self.zero else 2, x(self.value())))
        p.setBrush(QColor(C.accent if self.isEnabled() else C.faint))
        p.drawRoundedRect(QRectF(a, y - 2, b - a, 4), 2, 2)
        p.setBrush(QColor("#f4f8fb" if C.theme != "claro" else C.accent))
        if self.hasFocus():
            p.setPen(QPen(QColor(C.accent), 2))
        p.drawEllipse(QPointF(x(self.value()), y), 7, 7)

    def mousePressEvent(self, e):
        # Pulsar en la barra lleva el mando ahí (de fábrica avanza una página).
        if e.button() == Qt.MouseButton.LeftButton:
            x = (e.position().x() - 7) / max(1, self.width() - 14)
            self.setValue(round(self.minimum() + min(1, max(0, x)) * (self.maximum() - self.minimum())))
        super().mousePressEvent(e)


class _Spin(NoWheel, QDoubleSpinBox):
    def keyPressEvent(self, e):
        """El punto y la coma valen los dos como decimal, sea cual sea el idioma. Intro acepta y suelta la casilla."""
        if e.text() in (".", ","):
            e = QKeyEvent(e.type(), e.key(), e.modifiers(), self.locale().decimalPoint())
        super().keyPressEvent(e)
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.clearFocus()       # con el foco dentro, Espacio y Ctrl+Z no llegaban al editor


class Slider(QWidget):
    """
    Etiqueta, barra y número. `changed` sale mientras se mueve; `done` al
    soltar (ahí se guarda el paso de deshacer). Doble clic: vuelve al valor
    de fábrica.
    """
    changed = Signal(float)
    done = Signal()

    def __init__(self, name, lo, hi, value, unit="", k=1.0, dec=0, default=None, extra=None, curve=1.0, tip=""):
        """`k` pasa del valor real al que se lee (0,5 → 50 %). `curve` > 1 da más finura abajo."""
        super().__init__()
        self.lo, self.hi, self.k, self.curve = lo, hi, k, curve
        self.default = value if default is None else default
        self.name = label(name)
        self.name.setToolTip(plain(tip or t("Doble clic: valor normal")))
        self.bar = ltr(_Slider(Qt.Orientation.Horizontal))
        self.bar.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.bar.setRange(0, 1000)
        self.bar.setAccessibleName(name)
        self.bar.zero = 500 if lo == -hi else 0
        self.num = _Spin()
        self.num.setDecimals(dec)
        self.num.setRange(lo * k, hi * k)
        self.num.setSingleStep(10 ** -dec)
        self.num.setSuffix(unit)
        self.num.setFixedWidth(76)
        self.num.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.num.setKeyboardTracking(False)
        self.num.setAccessibleName(name)
        top = row(self.name, None, *([extra] if extra else []), self.num, gap=4)
        self.setLayout(col(top, self.bar, gap=2))
        self.set(value)
        self.bar.valueChanged.connect(self._bar)
        self.bar.sliderReleased.connect(self.done)
        self.bar.actionTriggered.connect(lambda a: a != QSlider.SliderAction.SliderMove.value and QTimer.singleShot(0, self.done.emit))
        self.num.valueChanged.connect(self._num)
        self.name.installEventFilter(self)

    def eventFilter(self, o, e):
        if e.type() == QEvent.Type.MouseButtonDblClick:
            self.set(self.default)
            self.changed.emit(self.default)
            self.done.emit()
        return False

    def _bar(self, i):
        v = self.lo + (self.hi - self.lo) * (i / 1000) ** self.curve
        # Imán suave en el valor de fábrica: volver a 0 a mano es fácil.
        if abs(v - self.default) < (self.hi - self.lo) * .012:
            v = self.default
        self._show(v, bar=False)
        self.changed.emit(v)

    def _num(self, n):
        v = n / self.k
        self._show(v, num=False)
        self.changed.emit(v)
        self.done.emit()

    def _show(self, v, bar=True, num=True):
        for w, si, x in ((self.bar, bar, round(1000 * (max(0.0, (v - self.lo) / (self.hi - self.lo))) ** (1 / self.curve))),
                         (self.num, num, v * self.k)):
            if si:
                w.blockSignals(True)
                w.setValue(x)
                w.blockSignals(False)

    def set(self, v: float):
        if not self.num.hasFocus() and not self.bar.isSliderDown():
            self._show(v)

    def get(self) -> float:
        return self.num.value() / self.k


class Segment(QFrame):
    """Botones en fila donde solo uno está elegido."""
    picked = Signal(object)         # hay opciones que son números (tamaño, imágenes por segundo)

    def __init__(self, options: dict, value: str = "", on=None, icons: dict | None = None):
        super().__init__()
        self.setStyleSheet(f"Segment {{ background:{C.bg}; border-radius:9px; }}")
        self.b = {}
        lay = row(gap=2, margins=(3, 3, 3, 3))
        for k, v in options.items():
            b = QPushButton(t(v))
            b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            b.setProperty("seg", True)
            b.setCheckable(True)
            if icons and k in icons:
                b.setIcon(icon(icons[k], C.soft, C.accent))
                b.setToolTip(t(v))
            b.clicked.connect(lambda _=0, k=k: (self.set(k), self.picked.emit(k)))
            lay.addWidget(b, 1)
            self.b[k] = b
        pide = [b.sizeHint().width() for b in self.b.values()]
        if max(pide, default=0) * len(pide) > 280:      # si a partes iguales no caben, a cada uno según lo que ocupa su palabra
            for i, x in enumerate(pide):
                lay.setStretch(i, x)
        self.setLayout(lay)
        self.set(value)
        if on:
            self.picked.connect(on)

    def set(self, v):
        self.value = v
        for k, b in self.b.items():
            b.setChecked(k == v)

    def get(self):
        return self.value


SWATCHES = ("#ffffff", "#000000", "#2bd4d9", "#ffd21f", "#ff3b30", "#ff8a00", "#34c759", "#0a84ff",
            "#8e5bff", "#ff4f9a", "#5b6676", "#b3bcc9", "#7a4a21", "#00d000", "#1b2a49", "#f6e7cb")


class ColorBtn(QPushButton):
    """Muestra un color; al pulsar, una paleta rápida y «Más colores…»."""
    picked = Signal(str)

    def __init__(self, value: str = "#ffffff", on=None, none: str = ""):
        """`none`: texto de la opción «sin color», si se permite."""
        super().__init__()
        self.none = none
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setFixedSize(54, 26)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.set(value)
        self.clicked.connect(self._open)
        if on:
            self.picked.connect(on)

    def set(self, v):
        self.value = v
        self.update()

    def get(self):
        return self.value

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(QPen(QColor(C.accent if self.hasFocus() else C.faint), 1.2))
        p.setBrush(QColor(self.value) if self.value else QColor(C.raised))
        p.drawRoundedRect(r, 7, 7)
        if not self.value:
            p.setPen(QPen(QColor(C.bad), 2))
            p.drawLine(QPointF(16, r.bottom() - 6), QPointF(r.right() - 15, 7))

    def _open(self):
        m = QMenu(self)
        w = QWidget()
        g = QGridLayout(w)
        g.setSpacing(6)
        for i, c in enumerate(SWATCHES):
            b = QPushButton()
            b.setFixedSize(26, 26)
            b.setAccessibleName(c)
            b.setStyleSheet(f"background:{c}; border:1px solid {C.faint}; border-radius:13px; padding:0")
            b.clicked.connect(lambda _=0, c=c: (m.close(), self._pick(c)))
            g.addWidget(b, i // 8, i % 8)
        a = QWidgetAction(m)
        a.setDefaultWidget(w)
        m.addAction(a)
        if self.none:
            m.addAction(self.none, lambda: self._pick(""))
        m.addAction(t("Más colores…"), self._more)
        m.exec(self.mapToGlobal(QPoint(0, self.height() + 4)))

    def _more(self):
        c = QColorDialog.getColor(QColor(self.value or "#ffffff"), self, t("Elige un color"),
                                  QColorDialog.ColorDialogOption.DontUseNativeDialog)
        if c.isValid():
            self._pick(c.name())

    def _pick(self, c):
        self.set(c)
        self.picked.emit(c)


class Section(QWidget):
    """Título que pliega y despliega su contenido."""

    def __init__(self, title: str, *items, opened: bool = True, extra=None):
        super().__init__()
        self.head = QToolButton()
        self.head.setText(title)
        self.head.setProperty("kind", "ghost")
        self.head.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.head.setStyleSheet("font-weight:650; padding:4px 2px;")
        self.head.setCursor(Qt.CursorShape.PointingHandCursor)
        self.body = QWidget()
        self.lay = col(*items, gap=9, margins=(2, 2, 2, 8))
        self.body.setLayout(self.lay)
        self.setLayout(col(row(self.head, None, *([extra] if extra else [])), self.body, gap=2))
        self.head.clicked.connect(lambda: self.open(not self.opened))
        self.open(opened)

    def open(self, v: bool):
        self.opened = v
        self.body.setVisible(v)
        self.head.setIcon(icon("down" if v else "prev" if self.isRightToLeft() else "next", C.soft))


MIME = "application/x-clearcut-item"


class Tiles(QWidget):
    """
    Cuadrícula de fichas DIBUJADA en un solo widget (regla 18): con cien
    transiciones, un widget por ficha tarda segundos en este tipo de PC.

    `items`: lista de dict con `key`, `label` y opcionales `image` (QImage o
    función(u) → QImage para animar al pasar el ratón), `icon`, `tag`, `head`
    (título de grupo).
    """
    clicked = Signal(object)
    activated = Signal(object)          # doble clic o el botón «+»
    menu = Signal(object, QPoint)

    def __init__(self, tile=(104, 62), drag: str = "", plus: bool = False):
        super().__init__()
        self.tile, self.drag, self.plus = tile, drag, plus
        self.items, self.pos, self.sel, self.over = [], [], None, -1
        self.u, self.press = 0.0, None
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.anim = QTimer(self)
        self.anim.setInterval(70)
        self.anim.timeout.connect(self._tick)

    def set_items(self, items: list):
        self.items, self.over = items, -1
        self._place()

    def select(self, key):
        self.sel = key
        self.update()

    def _place(self):
        W, (w, h) = max(self.width(), 80), self.tile
        n = max(1, (W + 8) // (w + 8))
        self.real = (W + 8) // n - 8
        self.th = round(h * self.real / w)
        self.pos, x, y = [], 0, 0
        for i in self.items:
            if "head" in i:
                if x:
                    x, y = 0, y + self.th + 30
                self.pos.append(QRectF(0, y + 4, W, 24))
                y += 30
                continue
            self.pos.append(QRectF(x * (self.real + 8), y, self.real, self.th + 22))
            x += 1
            if x == n:
                x, y = 0, y + self.th + 30
        if self.isRightToLeft():
            for r in self.pos:
                r.moveRight(W - r.x())
        self.setMinimumHeight(int(y + (self.th + 30 if x else 0)) + 4)
        self.update()

    def resizeEvent(self, _):
        self._place()

    def _tick(self):
        self.u = (self.u + .05) % 1.3
        if 0 <= self.over < len(self.pos):
            self.update(self.pos[self.over].toRect())

    @painted
    def paintEvent(self, e, p):
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        f = QFont(self.font())
        f.setPixelSize(11)
        fm = QFontMetrics(f)
        for i, (it, r) in enumerate(zip(self.items, self.pos)):
            if not r.intersects(QRectF(e.rect())):
                continue
            if "head" in it:
                p.setPen(QColor(C.soft))
                g = QFont(self.font())
                g.setBold(True)
                g.setPixelSize(12)
                p.setFont(g)
                p.drawText(r, Qt.AlignmentFlag.AlignVCenter, it["head"])
                continue
            a = QRectF(r.x(), r.y(), r.width(), self.th)
            ruta = QPainterPath()
            ruta.addRoundedRect(a, 8, 8)
            p.fillPath(ruta, QColor(it.get("color") or C.raised))
            im = it.get("image")
            if callable(im):
                im = im(min(1.0, self.u) if i == self.over else -1)
            if im is not None and not im.isNull():
                p.save()
                p.setClipPath(ruta)
                s = max(a.width() / im.width(), a.height() / im.height()) if not it.get("contain") else \
                    min(a.width() / im.width(), a.height() / im.height())
                w, h = im.width() * s, im.height() * s
                p.drawImage(QRectF(a.center().x() - w / 2, a.center().y() - h / 2, w, h), im)
                p.restore()
            elif it.get("icon"):
                q = pix(it["icon"], C.soft, 26)
                p.drawPixmap(QPointF(a.center().x() - 13, a.center().y() - 13), q)
            if it.get("tag"):
                w = fm.horizontalAdvance(it["tag"]) + 10
                b = QRectF(a.right() - w - 4, a.bottom() - 20, w, 16)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(0, 0, 0, 170))
                p.drawRoundedRect(b, 4, 4)
                p.setPen(QColor("#fff"))
                p.setFont(f)
                p.drawText(b, Qt.AlignmentFlag.AlignCenter, it["tag"])
            if it.get("used"):
                p.drawPixmap(QPointF(a.x() + 5, a.y() + 5), pix("check", C.ok, 15))
            elegido = self.sel is not None and it.get("key") == self.sel
            if elegido or i == self.over:
                p.setPen(QPen(QColor(C.accent if elegido else C.faint), 2))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPath(ruta)
            if self.plus and i == self.over:
                b = self._plus(a)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(C.accent))
                p.drawEllipse(b)
                p.drawPixmap(b.topLeft() + QPointF(4, 4), pix("plus", C.on_accent, 16))
            p.setFont(f)
            p.setPen(QColor(C.text if elegido or i == self.over else C.soft))
            p.drawText(QRectF(r.x(), a.bottom() + 2, r.width(), 18), Qt.AlignmentFlag.AlignCenter,
                       fm.elidedText(it["label"], Qt.TextElideMode.ElideMiddle, int(r.width()) - 2))

    @staticmethod
    def _plus(a):
        return QRectF(a.right() - 29, a.y() + 5, 24, 24)

    def _at(self, p) -> int:
        return next((i for i, (it, r) in enumerate(zip(self.items, self.pos))
                     if "head" not in it and r.contains(QPointF(p))), -1)

    def mouseMoveEvent(self, e):
        if self.press is not None and self.drag and (e.position() - self.press[1]).manhattanLength() > 8:
            it, self.press = self.items[self.press[0]], None
            d, m = QDrag(self), QMimeData()
            m.setData(MIME, f"{self.drag}\n{it['key']}".encode())
            d.setMimeData(m)
            im = it.get("image")
            im = im(-1) if callable(im) else im
            q = QPixmap.fromImage(im.scaledToHeight(52, Qt.TransformationMode.SmoothTransformation)) if im is not None \
                and not im.isNull() else pix(it.get("icon", "film"), C.accent, 34)
            d.setPixmap(q)
            d.setHotSpot(QPoint(12, 20))
            d.exec(Qt.DropAction.CopyAction)
            return
        i = self._at(e.position())
        if i != self.over:
            self.over, self.u = i, 0.0
            it = self.items[i] if i >= 0 else {}
            self.setCursor(Qt.CursorShape.PointingHandCursor if i >= 0 else Qt.CursorShape.ArrowCursor)
            self.setToolTip(plain(it.get("tip", it.get("label", ""))))
            self.anim.start() if callable(it.get("image")) else self.anim.stop()
            self.update()

    def leaveEvent(self, _):
        self.over = -1
        self.anim.stop()
        self.update()

    def mousePressEvent(self, e):
        i = self._at(e.position())
        if i < 0:
            return
        if e.button() == Qt.MouseButton.RightButton:
            self.menu.emit(self.items[i]["key"], e.globalPosition().toPoint())
        elif e.button() == Qt.MouseButton.LeftButton:
            self.press = (i, e.position())

    def mouseReleaseEvent(self, e):
        if self.press is None:
            return
        i, self.press = self.press[0], None
        if self._at(e.position()) != i:
            return
        r = self.pos[i]
        if self.plus and self._plus(QRectF(r.x(), r.y(), r.width(), self.th)).contains(e.position()):
            self.activated.emit(self.items[i]["key"])
        else:
            self.clicked.emit(self.items[i]["key"])

    def mouseDoubleClickEvent(self, e):
        i = self._at(e.position())
        if i >= 0 and e.button() == Qt.MouseButton.LeftButton:
            self.press = None
            self.activated.emit(self.items[i]["key"])

    def event(self, e):
        # Con el foco aquí, flechas e Intro son de las fichas y no atajos del editor.
        if e.type() == QEvent.Type.ShortcutOverride and not e.modifiers() & ~Qt.KeyboardModifier.KeypadModifier and \
                e.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            e.accept()
            return True
        return super().event(e)

    def keyPressEvent(self, e):
        fichas = [i for i, it in enumerate(self.items) if "head" not in it]
        if not fichas:
            return super().keyPressEvent(e)
        paso = {Qt.Key.Key_Right: 1, Qt.Key.Key_Left: -1}.get(e.key(), 0) * (-1 if self.isRightToLeft() else 1)
        n = max(1, (self.width() + 8) // (self.real + 8))
        paso = paso or {Qt.Key.Key_Down: n, Qt.Key.Key_Up: -n}.get(e.key())
        if paso:
            j = fichas.index(self.over) if self.over in fichas else -1
            self.over = fichas[max(0, min(len(fichas) - 1, j + paso))]
            s = self.parent()
            while s and not isinstance(s, QScrollArea):
                s = s.parent()
            if s:
                c = self.pos[self.over].center()
                s.ensureVisible(int(c.x()), int(c.y()) + self.y(), 20, 60)
            self.update()
        elif e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.over >= 0:
            (self.activated if self.plus else self.clicked).emit(self.items[self.over]["key"])
        else:
            super().keyPressEvent(e)


class Toast(QLabel):
    """Aviso corto abajo que se va solo."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hide()
        self.timer = QTimer(self, singleShot=True)
        self.timer.timeout.connect(self.hide)

    def show_text(self, text: str, bad: bool = False, ms: int = 0):
        self.setStyleSheet(f"background:{C.raised}; color:{C.text}; border:1px solid {C.bad if bad else C.accent};"
                           "border-radius:10px; padding:10px 16px;")
        self.setText(text)
        w = min(620, self.parent().width() - 60)
        self.setFixedWidth(min(w, QFontMetrics(self.font()).horizontalAdvance(text) + 60))
        self.adjustSize()
        self.setFixedHeight(self.heightForWidth(self.width()))
        self.move((self.parent().width() - self.width()) // 2, self.parent().height() - self.height() - 54)
        self.show()
        self.raise_()
        self.timer.start(ms or max(2600, 60 * len(text)))
