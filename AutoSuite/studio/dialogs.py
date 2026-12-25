"""Ventanas de la app: exportar, apoyar, acerca de, ajustes, ayuda y desinstalar."""

import os
import tempfile
import threading

from PySide6.QtCore import QObject, QStandardPaths, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication, QPixmap
from PySide6.QtWidgets import QCheckBox, QFrame, QGridLayout, QTabWidget, QWidget

from core import about, donations, performance, settings, shortcut, uninstall
from core.i18n import LANGUAGES, get_lang, set_lang, t
from core.utils import open_file, open_folder
from modules import power
from modules.power import subs
from studio import forms
from studio.forms import Dialog, Form, ask, group, pick, seg, yes
from studio.jobs import free_name
from studio.render import FORMATS, Export
from studio.style import C, Combo, Segment, box, btn, clock, col, label, panel, row, scroll

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BRAND = os.path.join(ROOT, "assets", "brand")


def web(url: str):
    """Solo direcciones seguras y escritas en el programa."""
    if url.startswith("https://"):
        QDesktopServices.openUrl(QUrl(url))


def report(kind: str = "ghost") -> QWidget:
    """El botón de avisar de un fallo: el mismo en el pie, en la ayuda y en «Acerca de»."""
    return btn(t("Reportar un error"), "flag", lambda: web(about.REPORT), kind,
               t("Abre la página de contacto de Qhero. No se envía nada solo: cuentas tú lo que pasó."), size=16)


def signature() -> QWidget:
    """«Hecho por Qhero · qhero.net», para el pie y las ventanas."""
    q = label("", "soft")
    q.setTextFormat(Qt.TextFormat.RichText)
    q.setText(f'{t("Hecho por")} <a style="color:{C.accent};text-decoration:none" href="{about.SITE}">Qhero · qhero.net</a>')
    q.setAccessibleName(f'{t("Hecho por")} Qhero · qhero.net')
    q.linkActivated.connect(lambda _: web(about.SITE))
    return q


# ── exportar ─────────────────────────────────────────────────────────────────

USES = {        # para qué: (icono, etiqueta, texto, lo que cambia)
    "youtube": ("film", "YouTube", "Full HD, buena calidad", dict(format="mp4", height=1080, quality="alta", loudness=-14)),
    "redes": ("bolt", "TikTok, Reels, Shorts", "Full HD, sube rápido", dict(format="mp4", height=1080, quality="media", loudness=-14)),
    "mensaje": ("export", "WhatsApp y correo", "Pesa poco", dict(format="mp4", height=720, quality="ligera", loudness=-14)),
    "4k": ("star", "4K", "Máxima nitidez, tarda más", dict(format="mp4", height=2160, quality="alta", loudness=-14)),
    "audio": ("music", "Solo sonido", "MP3 para pódcast o música", dict(format="mp3", quality="alta", loudness=-16)),
}
HEIGHTS = {480: "480p", 720: "720p", 1080: "1080p", 1440: "2K", 2160: "4K"}
FPS = {0: "Igual que el proyecto", 24: "24", 25: "25", 30: "30", 50: "50", 60: "60"}
QUALITIES = {"maxima": "Máxima", "alta": "Alta", "media": "Media", "ligera": "Ligera"}
LOUD = {-14: "Redes y YouTube (−14 LUFS)", -16: "Pódcast (−16 LUFS)", -23: "Televisión (−23 LUFS)", 0: "Dejarlo como está"}
SPEEDS = {"rapido": "Rápido", "equilibrado": "Equilibrado", "mejor": "Mejor compresión"}


def video(v) -> bool:
    return v["format"] not in ("mp3", "wav")


def weight_mb(v: dict, w: int, h: int, fps: float, seconds: float) -> float:
    """Peso aproximado del resultado (estimado, no medido)."""
    f, q = v["format"], list(QUALITIES).index(v["quality"])
    if f in ("mp3", "wav"):
        return seconds * (.192 if f == "wav" else (.04, .032, .024, .016)[q])
    k = v["height"] / min(w, h)
    bits = {"mov": 2.4, "gif": 3.0}.get(f, (.17, .10, .06, .03)[q] * {"hevc": .6, "av1": .45, "webm": .6}.get(f, 1))
    return (w * k * h * k * (v["fps"] or fps) * bits / 8e6 + .03) * seconds


class ExportDialog(Dialog):
    """Elige para qué es el video y dónde guardarlo; lo demás ya viene puesto."""

    def __init__(self, parent, doc, jobs):
        super().__init__(parent, t("Exportar"), width=560)
        self.doc, self.jobs = doc, jobs
        p = doc.project
        self.span = (0.0, p.duration)
        elegidos = doc.clips()
        self.lines = sorted((c.start, c.end, c.text) for c in p.clips() if c.subtitle and c.text.strip())
        nivel = performance.level()
        self.form = Form("exportar", [
            group("", pick("format", "Formato", "mp4", {k: v[0] for k, v in FORMATS.items()}),
                  seg("height", "Tamaño", 1080, HEIGHTS, show=video),
                  seg("quality", "Calidad", "alta", QUALITIES, show=lambda v: v["format"] not in ("mov", "gif", "wav"))),
            group("Más opciones",
                  pick("fps", "Imágenes por segundo", 0, FPS, show=video),
                  pick("loudness", "Volumen final", -14, LOUD, "Iguala el volumen al que pide cada sitio, sin saturar.",
                       show=lambda v: v["format"] != "gif"),
                  pick("speed", "Velocidad", performance.SPEED[nivel], SPEEDS, "«Mejor compresión» pesa menos y tarda más.",
                       show=lambda v: video(v) and v["format"] not in ("mov", "gif")),
                  yes("gpu", "Usar la tarjeta gráfica si se puede", True, "Mucho más rápido. Si falla, sigue sin ella.",
                      show=lambda v: v["format"] in ("mp4", "hevc", "av1")),
                  yes("sel", "Exportar solo lo elegido", False, show=lambda _: bool(elegidos)),
                  yes("srt", "Guardar también los subtítulos (.srt)", False, "Para subirlos aparte a YouTube.",
                      show=lambda _: bool(self.lines)), opened=False)], sel=False, speed=performance.SPEED[nivel])
        self.picked = (min(c.start for c in elegidos), max(c.end for c in elegidos)) if elegidos else self.span
        fichas = QGridLayout()
        fichas.setSpacing(8)
        self.uses = {}
        for i, (k, (ic, nom, desc, _)) in enumerate(USES.items()):
            b = btn(t(nom), ic, lambda k=k: self.use(k), "use", check=True, size=20)
            b.setToolTip(t(desc))
            b.setStyleSheet("text-align:left; padding:10px 12px;")
            fichas.addWidget(b, i // 2, i % 2)
            self.uses[k] = b
        self.where = label("", "soft", True)
        self.where.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.note = label("", "", True)
        cuerpo = box(col(label(t("¿Para qué es?"), "h3"), fichas, self.form,
                         panel(row((box(col(label(t("Se guarda en"), "h3"), self.where, gap=2)), 1),
                                   btn(t("Cambiar…"), "folder", self.browse), margins=(12, 10, 12, 10)), "card"),
                         self.note, None, gap=12, margins=(0, 0, 8, 0)))
        self.fill(cuerpo, 560, True)
        self.button(t("Cancelar"))
        self.ok = self.button(t("Exportar"), self.go, "accent", "export")
        self.path = ""
        self.dir = settings.get("export_dir", "")
        if not os.path.isdir(self.dir):
            base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.MoviesLocation) or os.path.expanduser("~")
            self.dir = os.path.join(base, "ClearCut")
        self.form.changed.connect(self.sync)
        self.sync()

    def use(self, k: str):
        self.form.set_values(USES[k][3])

    def out(self) -> str:
        ext = FORMATS[self.form.values()["format"]][1]
        if self.path:
            p = os.path.splitext(self.path)[0] + ext
            return p if p == self.path else free_name(p)        # reemplazar, solo el archivo que la persona eligió
        nom = "".join("_" if ch in '\\/:*?"<>|' or ord(ch) < 32 else ch for ch in self.doc.idea).strip(" .") or "ClearCut"
        return free_name(os.path.join(self.dir, nom + ext))

    def browse(self):
        v = self.form.values()["format"]
        r = forms.save_file(self, t("Guardar como"), self.out(), FORMATS[v][1], FORMATS[v][0])
        if r:
            self.path = r
            self.sync()

    def sync(self):
        v, p = self.form.values(), self.doc.project
        for k, b in self.uses.items():
            b.setChecked(all(v[a] == x for a, x in USES[k][3].items()))
        self.where.setText(self.out())
        ini, fin = self.picked if v["sel"] else self.span
        dur = fin - ini
        partes = [clock(dur)]
        if video(v):
            k = v["height"] / min(p.width, p.height)
            partes.append(f"\u2066{round(p.width * k / 2) * 2} × {round(p.height * k / 2) * 2}\u2069")    # en árabe se leería al revés
        mb = weight_mb(v, p.width, p.height, p.fps, dur)
        partes.append(t("unos {n} MB").format(n=f"{mb:.0f}") if mb < 1000 else t("unos {n} GB").format(n=f"{mb / 1000:.1f}"))
        nota, mal = " · ".join(partes), False
        if v["format"] == "gif" and dur > 20:
            nota += "\n" + t("Un GIF de más de 20 segundos pesa muchísimo: mejor un MP4.")
        elif video(v) and v["height"] > min(p.width, p.height) * 1.01 and v["height"] > 1080:
            nota += "\n" + t("Es más grande que tu proyecto: tardará más, pero no se verá más nítido si tus videos no son 4K.")
        if dur <= 0:
            nota, mal = t("El proyecto está vacío: añade algo a la línea de tiempo."), True
        self.note.setText(nota)
        self.note.setStyleSheet(f"color:{C.bad if mal else C.soft};")
        self.ok.setEnabled(not mal)

    def go(self):
        v, out = self.form.save(), self.out()
        falta = sorted({os.path.basename(c.path) for c in self.doc.project.clips() if c.path and not os.path.isfile(c.path)})
        if falta and forms.choose(self, t("Faltan archivos"), t(
                "No se encuentra: {n}. Esas partes saldrían en negro y sin sonido. Para arreglarlo, haz clic derecho en el clip "
                "y elige «Cambiar por otro archivo…».").format(n=", ".join(falta[:4]) + ("…" if len(falta) > 4 else "")),
                {"si": t("Exportar así"), "no": t("Volver a arreglarlo")}) != "si":
            return self.reject()
        try:        # antes de cerrar la ventana y de recordar la carpeta
            os.makedirs(os.path.dirname(out), exist_ok=True)
            tempfile.TemporaryFile(dir=os.path.dirname(out)).close()
        except OSError as x:
            self.note.setText(t("En esa carpeta no se puede guardar ({e}). Elige otra con «Cambiar…».").format(e=x.strerror or x))
            return self.note.setStyleSheet(f"color:{C.bad};")
        settings.set("export_dir", os.path.dirname(out))
        ini, fin = self.picked if v["sel"] else (0.0, 0.0)
        e = Export(out, v["format"], v["height"], float(v["fps"]), v["quality"], v["gpu"], v["loudness"], ini, fin,
                   0, v["speed"])
        entradas = {f for c in self.doc.project.clips() for f in (c.path, c.sound, c.mask) if f}
        lineas = [(max(0, a - ini), b - ini, x) for a, b, x in self.lines if b > ini and (not fin or a < fin)] if v["srt"] else []
        ventana = self.parent()

        def hecho(r):       # `r`: dónde quedó de verdad (quizá con otro número)
            if lineas:
                try:
                    with open(free_name(os.path.splitext(r)[0] + ".srt"), "w", encoding="utf-8") as f:
                        f.write(subs.srt(lineas))
                except OSError as x:
                    ventana.say(t("No se pudieron guardar los subtítulos: {e}").format(e=x.strerror or x), True)
            ventana.exported(r)
        j = self.jobs.run("exportar", {"project": self.doc.project.to_dict(), "export": {k: x for k, x in vars(e).items() if k != "path"}},
                          t("Exportando {n}").format(n=os.path.basename(out)), hecho, out=out, inputs=entradas)
        if j:
            self.accept()


def exported(parent, out: str):
    """El video está listo: verlo, abrir la carpeta o seguir."""
    try:
        peso = f" · {os.path.getsize(out) / 1e6:.1f} MB"
    except OSError:         # ya lo movieron
        peso = ""
    d = Dialog(parent, t("¡Listo!"), f"{os.path.basename(out)}{peso}\n{os.path.dirname(out)}")
    d.button(t("Cerrar"))
    d.button(t("Abrir la carpeta"), lambda: open_folder(os.path.dirname(out)), "", "folder")
    d.button(t("Verlo"), lambda: (open_file(out), d.accept()), "accent", "play")
    d.exec()


# ── apoyar ───────────────────────────────────────────────────────────────────

class DonateDialog(Dialog):
    """Formas de donar a Qhero. La casilla la hace descansar un mes; el botón no se va."""

    def __init__(self, parent):
        super().__init__(parent, t("Apoya a Qhero"), t("Qhero (qhero.net) hace proyectos gratuitos, como ClearCut. Tu donación paga servidores, "
                         "mejoras y horas de trabajo. Cada aporte, por pequeño que sea, cuenta."), width=780)
        g = QGridLayout()
        g.setSpacing(12)
        paypal = btn(t("Donar con PayPal"), "", lambda: web(donations.PAYPAL))
        paypal.setStyleSheet("background:#ffc439; color:#111; border:none; font-weight:700; padding:11px;")
        g.addWidget(panel(col(label(t("PayPal o tarjeta"), "h2"),
                              label(t("Con tu cuenta de PayPal o con tarjeta de crédito o débito. Eliges el importe en la página de PayPal."), "soft", True),
                              paypal, label(t("Pago procesado por PayPal: Qhero no ve los datos de tu tarjeta."), "soft", True), None,
                              gap=10, margins=(16, 14, 16, 14)), "card"), 0, 0)
        qr = label("")
        qr.setPixmap(QPixmap(os.path.join(BRAND, "binance-qr.jpg")).scaledToHeight(178, Qt.TransformationMode.SmoothTransformation))
        qr.setAccessibleName(t("Código QR de Binance Pay"))
        g.addWidget(panel(col(label("Binance Pay", "h2"),
                              row(qr, box(col(label(t("Sin comisiones entre cuentas de Binance. Escanea el código con la app o copia el Pay ID."), "soft", True),
                                              self.copy("Pay ID", donations.BINANCE_ID), self.copy(t("Usuario"), donations.BINANCE_NICK), None, gap=8)), gap=14),
                              gap=10, margins=(16, 14, 16, 14)), "card"), 0, 1)
        g.addWidget(panel(col(label(t("Cripto"), "h2"),
                              label(t("A una billetera de Qhero. Envía solo la moneda y la red que dice cada línea: si no, se pierde."), "soft", True),
                              *(self.copy(n, d) for n, d in donations.CRYPTO), gap=7, margins=(16, 14, 16, 14)), "card"), 1, 0, 1, 2)
        g.setColumnStretch(0, 1)
        g.setColumnStretch(1, 1)
        self.fill(box(g), 780, True, 690)
        self.rest = QCheckBox(t("No mostrar más (te lo recordaré en un mes; el botón «Apoyar» sigue arriba)"))
        self.rest.setChecked(donations.resting())
        self.foot.insertWidget(0, self.rest)
        self.button(t("Cerrar"), self.accept)
        self.finished.connect(lambda _: self.keep())

    def keep(self):
        if self.rest.isChecked() != donations.resting():
            donations.rest(self.rest.isChecked())

    def copy(self, name: str, value: str) -> QFrame:
        v = label(value, "", True)
        v.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        v.setStyleSheet("font-family:monospace; font-size:12px;")
        b = btn(t("Copiar"), "copy")

        def hazlo():
            QGuiApplication.clipboard().setText(value)
            b.setText(t("Copiado"))
            QTimer.singleShot(1600, b, lambda: b.setText(t("Copiar")))
        b.clicked.connect(hazlo)
        b.setAccessibleName(f'{t("Copiar")} {name}')
        n = label(name)
        n.ensurePolished()
        n.setMinimumWidth(max(104 if len(name) > 8 else 52, n.sizeHint().width()))
        return box(row(n, (v, 1), b, gap=10))


# ── acerca de ────────────────────────────────────────────────────────────────

LEGAL = [
    ("Licencia", "ClearCut es gratis y de código abierto, con licencia MIT: puedes usarlo, copiarlo y cambiarlo, también para "
     "trabajos con los que ganes dinero, mientras conserves el aviso de autoría de Qhero (qhero.net)."),
    ("Sin garantía", "Se entrega tal cual, sin garantías de ningún tipo. Guarda siempre una copia de tus grabaciones originales. "
     "Qhero no responde de pérdidas de datos ni de daños por usarlo."),
    ("Tu contenido", "Lo que haces con ClearCut es tuyo. Tú respondes de tener permiso para usar los videos, la música, las imágenes y "
     "las voces que metas. Separar o quitar la música de una canción no te da derechos sobre ella."),
    ("Marcas", "YouTube, TikTok, Instagram, WhatsApp, PayPal, Binance, NVIDIA, Windows, macOS, ChatGPT, Claude, Gemini y las demás marcas son de sus dueños. "
     "ClearCut no tiene relación con ellos ni está patrocinado por ellos."),
    ("Programas de otros", "ClearCut se apoya en los componentes de la pestaña «Componentes». Cada uno conserva su autor y su licencia, "
     "y se descarga de su página oficial. Qt se usa con licencia LGPL: puedes cambiarlo por tu propia versión."),
]
PRIVACY = [
    ("Todo se queda en tu equipo", "Tus videos, tu voz y tus proyectos se procesan en tu equipo. ClearCut no los sube a ningún sitio. "
     "La única excepción es «Editar con IA», y solo si tú la conectas."),
    ("Si conectas una IA", "Al pulsar «Pedir a la IA» se envían al servicio que elegiste los nombres de tus archivos, los tiempos y ajustes de "
     "los clips, los textos y los subtítulos y, solo si lo activas, unas pocas imágenes pequeñas. El video y el sonido no se envían nunca. "
     "Van directos a ese servicio, con tu clave: Qhero no recibe nada. Lo que haga con ellos lo dicen sus propias condiciones. Con Ollama o "
     "LM Studio nada sale de tu equipo."),
    ("Sin cuentas, anuncios ni seguimiento", "No pide registro, no mide lo que haces y no envía estadísticas."),
    ("Cuándo usa internet", "Para instalar sus componentes la primera vez (desde PyPI y GitHub) y para bajar los módulos de IA que tú pidas "
     "(desde GitHub y Hugging Face). Esos sitios ven tu dirección IP, como cualquier página que visitas. Cada archivo se comprueba "
     "antes de usarlo."),
    ("Enlaces y donaciones", "Se abren en tu navegador. ClearCut no ve ni guarda ningún dato de pago."),
    ("Qué guarda", "Tus ajustes, la lista de proyectos recientes y una copia de recuperación, solo en tu equipo. Si conectas una IA, "
     "su clave va al llavero de tu sistema. Todo se borra desde Ajustes › Desinstalar."),
]


def _page(items) -> QWidget:
    return scroll(box(col(*(box(col(label(t(a), "h2", True), label(t(b), "soft", True), gap=3)) for a, b in items), None,
                          gap=14, margins=(14, 14, 14, 14))))


class AboutDialog(Dialog):
    def __init__(self, parent, tab: int = 0):
        super().__init__(parent, about.NAME, width=640)
        logo = label("")
        logo.setPixmap(QPixmap(os.path.join(BRAND, "logo-qhero-cuadrado.png")).scaledToHeight(120, Qt.TransformationMode.SmoothTransformation))
        logo.setAccessibleName("Qhero")
        firma = signature()
        firma.setStyleSheet("font-size:15px;")
        lema = label(t("Edita, limpia la voz, corta silencios y publica. Todo en uno."), wrap=True)
        lema.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ini = box(col(None, row(None, logo, None), row(None, label(f"{about.NAME} {about.VERSION}", "h1"), None),
                      lema, row(None, firma, None),
                      row(None, label(f"© {about.YEAR} Qhero (qhero.net) · {t('Licencia MIT')}", "soft"), None), 8,
                      row(None, btn("qhero.net", "globe", lambda: web(about.SITE)), btn("GitHub", "link", lambda: web(about.REPO)), report(""),
                          btn(t("Apoyar"), "heart", lambda: DonateDialog(self).exec(), "gold"), None), None, gap=8))
        g = QGridLayout()
        g.setContentsMargins(14, 14, 14, 14)
        g.setHorizontalSpacing(14)
        g.setVerticalSpacing(10)
        for i, (n, que, lic, url) in enumerate(about.PARTS):
            g.addWidget(box(col(label(n, "", True), label(t(que), "soft", True), gap=0)), i, 0)
            g.addWidget(label(t(lic), "soft", True), i, 1)
            g.addWidget(btn("", "link", lambda url=url: web(url), "ghost", t("Abrir su página")), i, 2)
        g.setColumnStretch(0, 3)
        g.setColumnStretch(1, 2)
        doc = os.path.dirname(ROOT)
        g.addLayout(row(None, btn(t("Licencia de ClearCut"), "file", lambda: open_file(os.path.join(doc, "LICENSE")), "ghost"),
                        btn(t("Lista completa y licencias"), "file", lambda: open_file(os.path.join(doc, "TERCEROS.md")), "ghost"), None),
                    len(about.PARTS), 0, 1, 3)
        fallos = os.path.join(settings.config_dir(), "errores.log")
        if os.path.exists(fallos):
            ini.layout().addWidget(btn(t("Ver el registro de fallos"), "folder", lambda: open_file(fallos), "ghost",
                                       t("Está solo en este equipo: no se envía a nadie.")), 0, Qt.AlignmentFlag.AlignHCenter)
        tabs = QTabWidget()
        for w, n in ((ini, t("Acerca de")), (_page(LEGAL), t("Aviso legal")), (_page(PRIVACY), t("Privacidad")),
                     (scroll(box(g)), t("Componentes"))):
            tabs.addTab(w, n)
        tabs.setCurrentIndex(tab)
        self.fill(tabs)
        self.resize(640, 560)
        self.button(t("Cerrar"), self.accept, "accent")


# ── ayuda ────────────────────────────────────────────────────────────────────

KEYS = [
    ("Reproducir o parar", "Espacio"), ("Dividir por el cursor", "S"), ("Quitar lo de la izquierda", "Q"),
    ("Quitar lo de la derecha", "W"), ("Borrar lo elegido", "Supr"), ("Deshacer · Rehacer", "Ctrl+Z · Ctrl+Y"),
    ("Copiar · Cortar · Pegar", "Ctrl+C · Ctrl+X · Ctrl+V"), ("Duplicar", "Ctrl+D"), ("Elegir todo", "Ctrl+A"),
    ("Un fotograma atrás · adelante", "← · →"), ("Un segundo atrás · adelante", "Mayús+← · Mayús+→"),
    ("Al principio · al final", "Inicio · Fin"), ("Al corte anterior · siguiente", "↑ · ↓"),
    ("Mover el clip un fotograma", "Alt+← · Alt+→"), ("Poner una marca", "M"), ("Acercar · alejar la línea de tiempo", "+ · −"),
    ("Ver todo el proyecto", "0"), ("Pantalla completa", "F"), ("Guardar · Guardar como", "Ctrl+S · Ctrl+Mayús+S"),
    ("Proyecto nuevo · Abrir", "Ctrl+N · Ctrl+O"), ("Añadir archivos", "Ctrl+I"), ("Exportar", "Ctrl+E"), ("Esta ayuda", "F1"),
]
HOW = [
    ("Hacer mi primer video", "Arrastra tus videos a la ventana: se ponen uno tras otro. Corta lo que sobre con S y Supr, y pulsa Exportar."),
    ("Editar pidiéndolo con palabras", "Pulsa «Editar con IA» y escribe qué quieres. Antes de tocar nada verás la lista de cambios: quita la marca de "
     "los que no te gusten. Con Ctrl+Z se deshacen todos a la vez."),
    ("Quitar los silencios de golpe", "Elige el clip y pulsa Ayudantes › Quitar silencios. ClearCut busca tu voz y une los trozos."),
    ("Que mi voz suene limpia", "Ayudantes › Limpiar la voz. Quita ruido de fondo y respiros e iguala el volumen. Puedes volver al sonido original."),
    ("Que la música baje cuando hablo", "Pon la música debajo y pulsa Ayudantes › Bajar la música al hablar."),
    ("Poner una transición", "Abre Transiciones y suéltala entre dos clips, o pulsa el cuadrito que hay en el corte."),
    ("Animar un texto o una imagen", "Elígelo y mira la pestaña Animar de la derecha: entrada, salida y movimiento continuo. Para moverlo a tu "
     "gusto, usa los rombos: marcan cómo está en cada momento."),
    ("Subtítulos automáticos", "Ayudantes › Subtítulos automáticos. La primera vez descarga el módulo. Si ya los tienes en un archivo .srt, ábrelo desde Texto."),
    ("Hacer un video vertical", "Ayudantes › Versión vertical, o cambia el formato arriba de la vista previa."),
    ("Va lento en mi equipo", "En Ajustes elige «Ligero»: la vista previa pierde nitidez, pero el video final sale igual de bien."),
]


class HelpDialog(Dialog):
    def __init__(self, parent, tab: int = 0):
        super().__init__(parent, t("Ayuda"), width=620)
        g = QGridLayout()
        g.setContentsMargins(14, 14, 14, 14)
        g.setVerticalSpacing(8)
        for i, (n, k) in enumerate(KEYS):
            g.addWidget(label(t(n)), i, 0)
            q = label(t(k), "soft")
            q.setAlignment(Qt.AlignmentFlag.AlignRight)
            g.addWidget(q, i, 1)
        tabs = QTabWidget()
        tabs.addTab(_page(HOW), t("Cómo se hace"))
        tabs.addTab(scroll(box(g)), t("Teclas rápidas"))
        tabs.setCurrentIndex(tab)
        self.fill(tabs)
        self.resize(620, 600)
        self.foot.insertWidget(0, btn(t("Acerca de y aviso legal"), "info", lambda: AboutDialog(self).exec(), "ghost"))
        self.foot.insertWidget(1, report())
        self.button(t("Cerrar"), self.accept, "accent")


# ── ajustes ──────────────────────────────────────────────────────────────────

class _Ask(QObject):
    """Pregunta algo lento en otro hilo y trae la respuesta al de la ventana."""
    ready = Signal(object)

    def __init__(self, parent, fn, then):
        super().__init__(parent)
        self.ready.connect(then)

        def corre():
            r = fn()
            try:
                self.ready.emit(r)
            except RuntimeError:        # la ventana se cerró antes
                pass
        threading.Thread(target=corre, daemon=True).start()


class PrefsDialog(Dialog):
    """`restart` queda en True si cambió el idioma o el tema: la app se vuelve a abrir donde estaba."""

    def __init__(self, parent, jobs):
        super().__init__(parent, t("Ajustes"), width=560)
        self.jobs, self.restart, self.erase = jobs, False, False
        self.pack = ""
        self.lang0, self.theme0 = settings.get("lang", get_lang()), C.theme
        self.level = Segment({k: v[0] for k, v in performance.LEVELS.items()}, performance.level(), self.set_level,
                             {"ligero": "speed", "equilibrado": "fit", "potente": "bolt"})
        self.desc, self.pc = label("", "soft", True), label(t("Mirando tu equipo…"), "soft", True)
        self.engine = btn("…", "bolt", self.install)       # sin texto nacería con el tamaño de un icono, y así se quedaba
        self.engine.hide()
        self.lang, self.theme = Combo(LANGUAGES, self.lang0, names=True), Segment({"oscuro": "Oscuro", "claro": "Claro"}, self.theme0)
        self.used = label("", "soft", True)
        self.wipe = btn(t("Borrar lo descargado"), "trash", self.clean)
        self.link = QCheckBox(t("Tener ClearCut en el menú de aplicaciones"))
        self.link.setChecked(shortcut.exists())
        self.link.clicked.connect(self.menu)
        cuerpo = box(col(
            self.card("Potencia", self.level, self.desc, self.pc, row(self.engine, None)),
            self.card("Aspecto", row((label(t("Idioma")), 1), (self.lang, 2)), row((label(t("Tema")), 1), (self.theme, 2)),
                      label(t("Al cambiarlos, ClearCut se vuelve a abrir solo, sin perder nada."), "soft", True)),
            self.card("Espacio en el disco", self.used, row(self.wipe, btn(t("Desinstalar ClearCut…"), "trash", self.remove, "ghost"), None)),
            self.card("Acceso directo", self.link),
            None, gap=12, margins=(0, 0, 8, 0)))
        self.fill(cuerpo, 560, True, 640)
        self.button(t("Listo"), self.close_ok, "accent")
        self.desc.setText(t(performance.LEVELS[self.level.get()][1]))       # mirar los ajustes no guarda nada: el nivel sigue siendo el del equipo
        self.measure()
        _Ask(self, lambda: (performance.gpu(), performance.can_power()), self.found)

    @staticmethod
    def card(title: str, *items) -> QFrame:
        return panel(col(label(t(title), "h2"), *items, gap=10, margins=(16, 14, 16, 14)), "card")

    def set_level(self, k: str):
        performance.set_level(k)
        self.desc.setText(t(performance.LEVELS[k][1]))

    def found(self, r):
        g, puede = r
        txt = t("Tu equipo: {n} hilos y {m} GB de memoria").format(n=performance.cores(), m=round(performance.ram_gb()))
        txt += f" · {g['name']}." if g["name"] else "."
        txt += " " + (t("Puede con el nivel Potente.") if puede else t("El nivel Potente funcionará, pero lento.") if performance.cores() > 4
                      else t("Lo más cómodo es Ligero."))
        self.pc.setText(txt)
        self.pack = power.GPU_PACK.get(g["kind"], "")
        self.engine.setVisible(bool(self.pack))
        if self.pack:
            listo = power.has_pack(self.pack)
            self.engine.setText(t("La IA ya usa tu tarjeta gráfica") if listo else
                                t("Usar mi tarjeta gráfica para la IA ({n} MB)").format(n=power.PACKS[self.pack]))
            self.engine.setEnabled(not listo)

    def menu(self, on: bool):
        shortcut.create() if on else shortcut.remove()
        self.link.setChecked(shortcut.exists())

    def install(self):
        ventana = self.parent()
        self.engine.setEnabled(False)
        self.jobs.run("instalar", {"pack": self.pack}, t("Preparando la tarjeta gráfica"),
                      lambda _: ventana.say(t("Listo: la IA ya usa tu tarjeta gráfica.")))
        self.engine.setText(t("Se está descargando: puedes seguir trabajando."))

    def measure(self):
        def dice(n):
            self.used.setText(t("Los módulos de IA descargados ocupan {n} MB. Si los borras, se vuelven a bajar cuando los uses.").format(n=round(n))
                              if n >= 1 else t("No hay módulos de IA descargados."))
            self.wipe.setEnabled(n >= 1 and not self.jobs.queue)
        self.wipe.setEnabled(False)
        _Ask(self, power.used_mb, dice)

    def clean(self):
        if ask(self, t("¿Borrar los módulos de IA?"), t("Se vuelven a descargar cuando los uses. Tus proyectos no se tocan."), t("Borrar")):
            power.remove_all()
            self.measure()

    def remove(self):
        mb = round(uninstall.size() / 1e6)
        if ask(self, t("¿Desinstalar ClearCut?"),
               (t("Se cierra la app y se borra del todo ({n} MB), con sus ajustes. Tus videos y proyectos no se tocan.")
                if uninstall.by_command() else
                t("Se cierra la app y se borra lo que instaló en este equipo ({n} MB) y tus ajustes. Tus videos y proyectos no se tocan. "
                  "Después puedes borrar tú la carpeta del programa.")).format(n=mb), t("Desinstalar")):
            self.erase = True
            self.accept()

    def close_ok(self):
        if self.lang.get() != self.lang0:
            set_lang(self.lang.get())
            self.restart = True
        if self.theme.get() != self.theme0:
            settings.set("theme", self.theme.get())
            self.restart = True
        self.accept()
