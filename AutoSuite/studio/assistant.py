"""
Editar con IA: la ventana donde se conecta un servicio y la ventana donde se le pide.

Aquí solo hay ventanas. Hablar con el servicio es de `modules/llm.py`; las claves, de `core/vault.py`; y
qué puede cambiar la IA y cómo se hace, de `plan.py`. Nada sale del equipo sin pulsar un botón, y encima
del botón pone qué se envía y a quién.
"""

import threading
import time

from PySide6.QtCore import QBuffer, QIODevice, QSize, Qt, QTimer
from PySide6.QtGui import QGuiApplication, QImage
from PySide6.QtWidgets import QAbstractItemView, QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit

from core import settings, vault
from core.i18n import LANGUAGES, get_lang, t, tp
from modules import llm
from studio import plan
from studio.compositor import Compositor
from studio.dialogs import _Ask, web
from studio.forms import Dialog, ask
from studio.media import FramePool
from studio.style import C, Combo, Toggle, box, btn, clock, col, icon, label, panel, row

SHOTS, SIDE = 12, 512           # imágenes que se le enseñan, y lo que mide su lado largo
PASTE = 60_000                  # letras que admiten las páginas de chat al pegar
IDEAS = {
    "Mejora el video": "Mejora este video: ritmo, títulos, zooms suaves en lo importante, color y transiciones.",
    "Quita lo que sobra": "Quita repeticiones, errores y lo que no aporta, sin cambiar lo que se cuenta.",
    "Versión corta": "Haz una versión de menos de un minuto con lo mejor.",
    "Pon títulos": "Pon un título corto al empezar cada tema.",
    "Corrige los subtítulos": "Corrige las faltas y la puntuación de los subtítulos, sin cambiar lo que se dice.",
    "Traduce los subtítulos": "Traduce los subtítulos al inglés.",
}
LOCAL = ("ollama", "lmstudio")


# ── lo que se recuerda ───────────────────────────────────────────────────────
def config() -> dict:
    c = settings.get("ai", {})
    c = c if isinstance(c, dict) else {}
    return {"service": str(c.get("service") or ""), "models": c["models"] if isinstance(c.get("models"), dict) else {}}


def service(key: str = "") -> llm.Service | None:
    """El servicio con ese nombre corto (o el elegido); None si no hay o su dirección ya no vale."""
    key = key or config()["service"]
    if key == llm.OTHER:
        try:
            return llm.other(settings.get("ai_url", ""))
        except (ValueError, RuntimeError):
            return None
    return llm.SERVICES.get(key)


def _try(fn):
    """Para otro hilo: el fallo se devuelve, no se lanza."""
    def f():
        try:
            return fn()
        except Exception as e:
            return e
    return f


def _why(e: Exception) -> str:
    return tp(str(e)) or t("Algo falló. Vuelve a intentarlo.")


def _say(q, text: str, color: str = ""):
    q.setText(text)
    q.setStyleSheet(f"color:{color or C.soft};")
    q.setVisible(bool(text))


# ── conectar ─────────────────────────────────────────────────────────────────
class Connect(Dialog):
    """Elegir la IA, poner su clave y comprobar que contesta."""

    def __init__(self, parent):
        super().__init__(parent, t("Conectar una IA"), t("Usa la que ya tengas o la que más te guste. Puedes guardar varias y cambiar cuando quieras."), width=560)
        c = config()
        self.names, self.busy, self.gone = [], False, threading.Event()
        self.service = Combo({**{k: s.name for k, s in llm.SERVICES.items()}, llm.OTHER: "Otro servicio compatible"}, c["service"] or "openai", self.changed)
        self.service.setAccessibleName(t("Servicio de IA"))
        self.service.setMaxVisibleItems(24)
        self.url, self.key = QLineEdit(settings.get("ai_url", "")), QLineEdit()
        self.url.setPlaceholderText("https://…/v1")
        self.url.setAccessibleName(t("Dirección"))
        self.key.setEchoMode(QLineEdit.EchoMode.Password)
        self.key.setAccessibleName(t("Clave"))
        self.get = btn(t("Conseguir una clave"), "link", lambda: web(service(self.service.get()).keys))
        self.model, self.other = Combo({}, on=self.picked), QLineEdit()
        self.model.setAccessibleName(t("Modelo"))
        self.other.setAccessibleName(t("Modelo"))
        self.other.setPlaceholderText(t("Nombre del modelo"))
        self.about, self.msg = label("", "soft", True), label("", "soft", True)
        self.addr = box(col(label(t("Dirección")), self.url, gap=4))
        self.secret = box(col(label(t("Clave")), row((self.key, 1), self.get), gap=4))
        self.forget = btn(t("Quitar la clave"), "trash", self.remove, "ghost")
        self.fill(box(col(col(label(t("Servicio de IA")), self.service, gap=4), self.addr, self.secret, self.about,
                          col(label(t("Modelo")), self.model, self.other, gap=4), self.msg, gap=12)), 560)
        self.foot.insertWidget(0, self.forget)
        self.button(t("Cerrar"))
        self.go = self.button(t("Probar y guardar"), self.test, "accent")
        self.changed()

    def changed(self, _=""):
        k = self.service.get()
        s, tiene = llm.SERVICES.get(k), k in settings.get(vault.LIST, [])
        self.names = []
        self.addr.setVisible(k == llm.OTHER)
        self.secret.setVisible(True)
        self.key.setVisible(k not in LOCAL)
        self.secret.layout().itemAt(0).widget().setVisible(k not in LOCAL)
        self.get.setVisible(bool(s))
        self.get.setText(t("Descargar {s}").format(s=s.name) if k in LOCAL else t("Conseguir una clave"))
        self.key.clear()
        self.key.setPlaceholderText(t("Guardada. Escribe otra para cambiarla.") if tiene else t("Pega aquí tu clave"))
        self.forget.setVisible(tiene)
        self.about.setText(
            t("Funciona en tu equipo: gratis, sin clave y sin enviar nada a internet. Pide un equipo con buena memoria. En sus ajustes, sube el "
              "contexto a 32 000 o más; con menos, en los proyectos largos olvida el principio.") if k in LOCAL else
            t("Cualquier servicio que hable como ChatGPT. Pide a quien lo lleva la dirección, que suele acabar en /v1.") if k == llm.OTHER else
            t("La clave se crea en la web de {s}, y lo que uses te lo cobra esa empresa; algunas dan una parte gratis. Una suscripción de chat, "
              "como ChatGPT Plus o Claude Pro, no la incluye. Se guarda en el llavero de tu sistema, nunca en el proyecto.").format(s=s.name))
        self.fill_models([])
        _say(self.msg, "")
        if tiene or k in LOCAL:
            self.look()

    def fill_models(self, names: list):
        k, self.names = self.service.get(), names
        suyo, s = config()["models"].get(k, ""), service(k)
        elegido = suyo or (llm.best(s, names) if s and names else "")
        self.model.clear()
        for n in dict.fromkeys([*([elegido] if elegido else []), *names]):
            self.model.addItem(n, n)
        if not elegido:
            self.model.addItem(t("El mejor que haya"), "")
        self.model.addItem(t("Escribir otro…"), "*")
        self.model.setCurrentIndex(0)
        self.picked()

    def picked(self, _=""):
        self.other.setVisible(self.model.get() == "*")

    def look(self):
        """La lista de modelos de un servicio que ya tiene clave."""
        k, s = self.service.get(), service(self.service.get())

        def pon(r):
            if k == self.service.get() and not self.busy and isinstance(r, list) and self.model.get() != "*":
                self.fill_models(r)
        if s:
            _Ask(self, _try(lambda: llm.models(s, vault.load(k))), pon)

    def test(self):
        k = self.service.get()
        try:
            s = llm.other(self.url.text()) if k == llm.OTHER else llm.SERVICES[k]
            nueva = llm.clean_key(k, self.key.text()) if self.key.text().strip() else ""
        except (ValueError, RuntimeError) as e:
            return _say(self.msg, _why(e), C.bad)
        if k not in LOCAL and k != llm.OTHER and not nueva and k not in settings.get(vault.LIST, []):
            self.key.setFocus()
            return _say(self.msg, t("Falta la clave: pulsa «Conseguir una clave», créala allí y pégala aquí."), C.bad)
        modelo = self.other.text().strip() if self.model.get() == "*" else self.model.get()

        # La clave guardada de «Otro servicio» es de una dirección: si se cambia, no se le manda a la nueva.
        suya = k != llm.OTHER or s.base == settings.get("ai_url", "")

        def prueba():
            clave, nombres, fallo = nueva or (vault.load(k) if suya else ""), [], None
            try:
                nombres = llm.models(s, clave)
            except llm.BadKey as e:
                return e
            except Exception as e:      # hay servicios sin lista de modelos: manda la charla de prueba
                fallo = e
            m = modelo or llm.best(s, nombres)
            if m:
                try:
                    llm.ask(s, clave, m, "Contesta solo: ok", [("user", "ok")], timeout=90)
                    fallo = None
                except llm.BadKey as e:
                    return e
                except Exception as e:
                    fallo = e
            elif not fallo:
                fallo = RuntimeError(t("No tiene ningún modelo que sirva para conversar. Escribe el nombre de uno."))
            if self.gone.is_set():      # cerró la ventana a mitad de la prueba: todo sigue como estaba
                return None
            if not suya and not nueva:
                vault.remove(k)
            return nombres, m, fallo, not nueva or vault.save(k, nueva)
        self.work(True, t("Probando con {s}…").format(s=s.name))
        _Ask(self, _try(prueba), lambda r: self.tested(k, s, r))

    def done(self, r):
        self.gone.set()
        super().done(r)

    def tested(self, k: str, s, r):
        if self.gone.is_set():
            return
        self.work(False)
        if isinstance(r, Exception):
            return _say(self.msg, _why(r), C.bad)
        nombres, modelo, fallo, guardada = r
        c = config()
        settings.set("ai", {"service": k, "models": {**c["models"], **({k: modelo} if modelo else {})}})
        if k == llm.OTHER:
            settings.set("ai_url", s.base)
        if fallo:
            self.key.clear()
            self.forget.setVisible(k in settings.get(vault.LIST, []))
            self.fill_models(nombres)
            return _say(self.msg, t("Queda guardado, pero la prueba no salió bien: {e}").format(e=_why(fallo)), C.gold)
        if not guardada:
            ask(self, t("La clave dura hasta que cierres ClearCut"),
                t("Tu sistema no tiene un llavero donde guardarla con seguridad, y ClearCut no la deja escrita en un archivo. La próxima vez "
                  "tendrás que pegarla otra vez."), t("Entendido"))
        self.accept()

    def remove(self):
        k = self.service.get()
        s = service(k)
        if not ask(self, t("¿Quitar la clave?"), t("Se borra de este equipo. Para anularla del todo, bórrala también en la web de {s}.").format(
                s=s.name if s else t("ese servicio")), t("Quitar la clave")):
            return
        self.work(True)

        def hecho(ok):
            self.work(False)
            self.changed()
            _say(self.msg, t("Clave quitada.") if ok is True else t("El llavero de tu sistema no dejó borrarla. Desbloquéalo y vuelve a intentarlo."),
                 "" if ok is True else C.bad)
        _Ask(self, _try(lambda: vault.remove(k)), hecho)

    def work(self, on: bool, text: str = ""):
        self.busy = on
        for w in (self.service, self.url, self.key, self.model, self.other, self.go, self.forget):
            w.setEnabled(not on)
        _say(self.msg, text)


# ── pedir ────────────────────────────────────────────────────────────────────
def shots(project, until: float, stop) -> list[tuple[str, bytes]]:
    """Unas pocas imágenes pequeñas repartidas por el video, con su instante. Corre en otro hilo."""
    w, h = project.width, project.height
    k = SIDE / max(w, h)
    tam, n = (max(2, round(w * k / 2) * 2), max(2, round(h * k / 2) * 2)), max(1, min(SHOTS, int(until / 2)))
    pool, out = FramePool(1), []
    try:
        comp = Compositor(pool, False)
        for i in range(n):
            if stop():
                raise llm.Stopped
            a = project.snap(until * (i + .5) / n)
            img, b = comp.render(project, a, tam), QBuffer()
            b.open(QIODevice.OpenModeFlag.WriteOnly)
            img.convertToFormat(QImage.Format.Format_RGB888).save(b, "JPEG", 80)
            out.append((f"Imagen del segundo {a:.2f}", bytes(b.data())))
    finally:
        pool.close()
    return out


class Assistant(Dialog):
    """`past`: lo hablado desde que se abrió el proyecto. Al aceptar, `helpers` dice qué ayudantes hay que abrir."""

    def __init__(self, parent, doc, past: list):
        super().__init__(parent, t("Editar con IA"), t("Pide con tus palabras. Verás la lista de cambios antes de que se haga ninguno."), width=640)
        self.doc, self.past, self.helpers, self.changes = doc, past, [], []
        self.stop, self.since, self.seen, self.wish_sent = None, 0.0, None, ""
        self.who = label("", "", True)
        self.wish = QPlainTextEdit()
        self.wish.setPlaceholderText(t("Por ejemplo: quita lo que se repite, pon un título al empezar y acerca la imagen en lo importante"))
        self.wish.setAccessibleName(t("Qué quieres que haga"))
        self.wish.setTabChangesFocus(True)
        self.wish.setFixedHeight(84)
        self.wish.textChanged.connect(self.sync)
        ideas = [btn(t(k), "", lambda _=0, v=v: self.wish.setPlainText(t(v)), "ghost") for k, v in IDEAS.items()]
        self.eyes = Toggle(False, lambda *_: self.sync(), t("Enseñarle imágenes del video"))
        self.sent, self.msg, self.said, self.more = (label("", "soft", True) for _ in range(4))
        self.said.setProperty("soft", False)
        self.send = btn(t("Pedir a la IA"), "magic", self.ask, "accent")
        self.halt = btn(t("Cancelar"), "close", self.cancel)
        self.paste = btn(t("Sin clave: copiar y pegar"), "copy", self.by_hand, "ghost", t("Usa la página de cualquier IA, sin conectar nada"))
        self.list = QListWidget()
        self.list.setAccessibleName(t("Cambios que propone"))
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.list.setWordWrap(True)
        self.list.setIconSize(QSize(18, 18))
        self.list.setMinimumHeight(170)
        self.list.setStyleSheet(f"QListWidget {{ background:{C.raised}; border:1px solid {C.line}; border-radius:8px; padding:4px; }}"
                                f"QListWidget::item {{ padding:5px 2px; }} QListWidget::item:selected {{ background:{C.hover}; color:{C.text}; }}")
        self.list.itemChanged.connect(lambda *_: self.count())
        self.list.currentRowChanged.connect(self.detail)
        self.result = box(col(self.said, (self.list, 1), self.more, gap=8))
        self.subs = panel(row((label(t("La IA no oye el video. Con subtítulos sabrá qué se dice y cortará mucho mejor."), "soft", True), 1),
                              btn(t("Crear subtítulos"), "sub", self.make_subs), margins=(12, 8, 8, 8)), "card")
        self.ideas = box(col(row(*ideas[:3], None, gap=4), row(*ideas[3:], None, gap=4), gap=4))
        self.change = btn(t("Cambiar…"), "gear", self.connect)
        todo = col(row((self.who, 1), self.change, gap=8), self.subs, self.wish, self.ideas,
                   row(self.eyes, (label(t("Enseñarle imágenes del video")), 1)), self.sent,
                   row(self.send, self.halt, self.paste, None), self.msg, (self.result, 100), None, gap=10, margins=(0, 0, 8, 0))
        self.fill(box(todo), 640, True, 820)
        self.close_b = self.button(t("Cerrar"))
        self.do = self.button("…", self.apply, "accent")
        self.do.setAutoDefault(False)
        self.do.setDefault(False)
        self.clock = QTimer(self, interval=1000)
        self.clock.timeout.connect(self.tick)
        self.finished.connect(lambda *_: self.quiet())
        self.show_changes("", [], 0)
        self.wish.setFocus()

    # ── lo que se ve ─────────────────────────────────────
    def sync(self):
        P, s, c = self.doc.project, service(), config()
        ocupada = self.stop is not None
        self.who.setText(f"{s.name} · {c['models'].get(c['service']) or t('El mejor que haya')}" if s else t("Todavía no hay ninguna IA conectada."))
        cs = P.clips()
        self.subs.setVisible(not self.changes and any(x.sounds for x in cs) and not any(x.subtitle for x in cs))
        self.ideas.setVisible(not self.changes)         # con la lista delante, que se vea la lista
        self.change.setVisible(bool(s))
        ojos = self.eyes.isChecked()
        que = (t("los nombres, tiempos y ajustes de los clips, los textos y subtítulos, y unas pocas imágenes pequeñas del video") if ojos else
               t("los nombres, tiempos y ajustes de los clips, y los textos y subtítulos; ni el video ni el sonido"))
        self.sent.setText("" if not s else t("Todo se queda en tu equipo.") if s.local else t("Al pulsar se envía a {s}: {que}.").format(s=s.name, que=que))
        self.sent.setVisible(bool(s))
        self.send.setText(t("Pedir a la IA") if s else t("Conectar una IA"))
        self.send.setEnabled(not ocupada and bool(cs or P.media) and (not s or bool(self.wish.toPlainText().strip())))
        self.paste.setEnabled(not ocupada and bool(cs or P.media) and bool(self.wish.toPlainText().strip()))
        self.halt.setVisible(ocupada)
        self.wish.setReadOnly(ocupada)
        self.eyes.setEnabled(not ocupada)

    def connect(self):
        if Connect(self).exec():
            _say(self.msg, t("Conectada. Ya puedes pedir."))
        self.sync()

    def tick(self):
        s = service()
        _say(self.msg, t("{s} está pensando… {d}").format(s=s.name if s else "", d=clock(time.monotonic() - self.since)))

    def show_changes(self, said: str, changes: list, bad: int):
        self.changes = changes
        self.said.setText(said)
        self.said.setVisible(bool(said))
        self.list.blockSignals(True)
        self.list.clear()
        for c in changes:
            i = QListWidgetItem(icon(plan.KINDS[c.kind], C.soft), c.text)
            i.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsUserCheckable)
            i.setCheckState(Qt.CheckState.Checked)
            self.list.addItem(i)
        self.list.blockSignals(False)
        self.list.setVisible(bool(changes))
        self.result.setVisible(bool(said or changes))
        self.do.setVisible(bool(changes))
        self.bad = bad
        self.detail(-1)
        self.count()
        self.sync()

    def detail(self, n: int):
        s = self.changes[n].more if 0 <= n < len(self.changes) else ""
        self.more.setText(s if len(s) < 1500 else s[:1500] + "…")
        self.more.setVisible(bool(s))

    def chosen(self) -> list:
        return [c for n, c in enumerate(self.changes) if self.list.item(n).checkState() == Qt.CheckState.Checked]

    def count(self):
        n = len(self.chosen())
        self.do.setText(t("Hacer 1 cambio") if n == 1 else t("Hacer {n} cambios").format(n=n))
        self.do.setEnabled(n > 0)

    # ── preguntar ────────────────────────────────────────
    def ask(self):
        s, c = service(), config()
        if not s:
            return self.connect()
        self.doc.flush.emit()
        deseo = self.wish.toPlainText().strip()
        texto, hasta = plan.request(self.doc, deseo, self.past)
        P, sistema, ojos = self.doc.project.clone(), plan.system(LANGUAGES[get_lang()]), self.eyes.isChecked()
        alto = threading.Event()
        self.stop, self.since, self.seen, self.wish_sent = alto, time.monotonic(), self.doc.history.past[-1], deseo
        self.opened, self.until = self.doc.opened, hasta
        k = c["service"]

        def va():
            clave = vault.load(k)       # el llavero puede pararse a pedir la contraseña del equipo
            if alto.is_set():
                raise llm.Stopped
            if not clave and k in settings.get(vault.LIST, []):
                raise llm.BadKey(t("Falta la clave de {s}: pulsa «Cambiar…» y pégala.").format(s=s.name))
            modelo = c["models"].get(k) or llm.best(s, llm.models(s, clave))
            fotos = shots(P, hasta or P.duration, alto.is_set) if ojos and P.duration else []
            turnos = [("user", texto)]
            r = llm.ask(s, clave, modelo, sistema, turnos, fotos, alto.is_set)
            try:
                plan._parse(r)
            except plan.Unread:         # una vez más, recordándole el formato
                turnos += [("assistant", r[:20_000]), ("user", "Eso no se puede leer. Contesta SOLO con el objeto JSON que se te pidió.")]
                r = llm.ask(s, clave, modelo, sistema, turnos, fotos, alto.is_set)
            return r
        self.show_changes("", [], 0)
        self.sync()
        self.tick()
        self.clock.start()
        _Ask(self, _try(va), lambda r: self.answer(r) if alto is self.stop else None)

    def quiet(self):
        """Deja de esperar: lo que llegue después se ignora."""
        if self.stop:
            self.stop.set()
        self.stop = None
        self.clock.stop()

    def cancel(self):
        self.quiet()
        _say(self.msg, t("Cancelado: no se ha cambiado nada."))
        self.sync()

    def answer(self, r):
        self.quiet()
        _say(self.msg, "")
        self.sync()
        if isinstance(r, Exception):
            return _say(self.msg, _why(r), C.bad)
        try:
            dice, cambios, malos = plan.read(self.doc, r)
        except plan.Unread as e:
            return _say(self.msg, _why(e), C.bad)
        if self.stale():
            return
        self.past.append((self.wish_sent, dice))
        self.show_changes(dice or (t("Propone estos cambios:") if cambios else t("No propone ningún cambio.")), cambios, malos)
        avisos = [t("Se descartó 1 cambio que no se podía hacer.") if malos == 1 else
                  t("Se descartaron {n} cambios que no se podían hacer.").format(n=malos)] if malos else []
        if self.until is not None:
            avisos.append(t("El proyecto es muy largo: la IA solo ha visto hasta {a}.").format(a=clock(self.until)))
        _say(self.msg, " ".join(avisos), C.gold)

    def stale(self) -> bool:
        """El proyecto cambió desde que se preguntó: los tiempos de la respuesta ya no son los suyos."""
        if self.doc.opened == self.opened and self.doc.history.past[-1] is self.seen:
            return False
        self.show_changes("", [], 0)
        _say(self.msg, t("El proyecto cambió mientras tanto. Vuelve a pedirlo."), C.gold)
        return True

    def apply(self):
        self.doc.flush.emit()
        cs = self.chosen()
        if not cs or self.stale():
            return
        QGuiApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self.helpers = plan.apply(self.doc, cs)
        except Exception as e:
            self.seen = self.doc.history.past[-1]       # el proyecto es el mismo: se puede reintentar con otros cambios
            _say(self.msg, t("No se pudo hacer, y el proyecto sigue como estaba: {e}").format(e=_why(e)), C.bad)
            return
        finally:
            QGuiApplication.restoreOverrideCursor()
        if any(c.kind != "ayudante" for c in cs):
            self.doc.notice.emit(t("Hecho. Con Ctrl+Z se deshacen todos los cambios de la IA."), False)
        self.accept()

    def make_subs(self):
        self.helpers = ["subtitulos"]
        self.accept()

    # ── sin clave ────────────────────────────────────────
    def by_hand(self):
        """La misma petición, llevada y traída a mano desde la página de cualquier IA."""
        self.doc.flush.emit()
        deseo = self.wish.toPlainText().strip()
        texto, hasta = plan.request(self.doc, deseo, self.past, PASTE)
        todo = plan.system(LANGUAGES[get_lang()]) + "\n\n" + texto
        d, hueco, nota = Dialog(self, t("Copiar y pegar"), width=540), QPlainTextEdit(), label("", "soft", True)
        hueco.setAccessibleName(t("Respuesta de la IA"))
        hueco.setPlaceholderText(t("Pega aquí lo que contestó"))
        hueco.setFixedHeight(120)
        nota.hide()

        def copia():
            QGuiApplication.clipboard().setText(todo)
            _say(nota, t("Copiado."))

        def lee():
            try:
                plan._parse(hueco.toPlainText())
                d.accept()
            except plan.Unread as e:
                _say(nota, _why(e), C.bad)
        d.fill(box(col(label(t("1. Copia la petición y pégala en ChatGPT, Claude, Gemini o la que uses, en su página."), "", True),
                       row(btn(t("Copiar la petición"), "copy", copia), None),
                       label(t("Lleva los nombres, tiempos y textos de tu proyecto; ni el video ni el sonido."), "soft", True),
                       label(t("2. Copia su respuesta entera y pégala aquí."), "", True), hueco, nota, gap=10)), 540)
        d.button(t("Cancelar"))
        d.button(t("Leer la respuesta"), lee, "accent")
        self.seen, self.opened, self.until, self.wish_sent = self.doc.history.past[-1], self.doc.opened, hasta, deseo
        if d.exec():
            self.answer(hueco.toPlainText())


def open_assistant(win, doc, past: list) -> list[str]:
    """Abre la ventana y devuelve los ayudantes que pidió la IA (o la persona) para después."""
    d = Assistant(win, doc, past)
    d.exec()
    return d.helpers
