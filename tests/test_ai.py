"""Editar con IA: hablar con los servicios (contra uno de mentira), guardar las claves, y aplicar lo que propone."""
import base  # noqa: I001  (lo primero: pone los ajustes en una carpeta temporal)

import base64
import io
import json
import os
import subprocess
import sys
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QPlainTextEdit, QPushButton, QWidget

from core import settings, vault
from modules import llm
from studio import assistant, plan
from studio.doc import Document
from studio.model import Clip, Track

KEY = "sk-prueba-1234567890"


def sse(*ds) -> bytes:
    return b"".join(b"event: x\ndata: " + json.dumps(d).encode() + b"\n\n" for d in ds)


class Fake(BaseHTTPRequestHandler):
    """Contesta lo que diga `plan` {ruta: (código, cuerpo, cabeceras)} y apunta lo que le piden."""
    plan: dict = {}
    seen: list = []

    def _go(self):
        n = int(self.headers.get("Content-Length") or 0)
        cuerpo = json.loads(self.rfile.read(n)) if n else None
        self.seen.append((self.path, dict(self.headers), cuerpo))
        code, d, h = (*self.plan.get(self.path.split("?")[0], (404, {"error": {"message": "nada"}})), {})[:3]
        raw = d if isinstance(d, bytes) else json.dumps(d).encode()
        self.send_response(code)
        for k, v in h.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    do_GET = do_POST = _go

    def log_message(self, *_):
        pass


class Net(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.srv.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self):
        Fake.plan, Fake.seen = {}, []
        self.s = llm.other(self.url)

    def say(self, d, code=200):
        Fake.plan["/chat/completions"] = (code, d)

    def ask(self, *a, **k):
        return llm.ask(self.s, KEY, "m", "sistema", [("user", "hola")], *a, **k)


class Llm(Net):
    def test_answer_and_what_is_sent(self):
        self.say({"choices": [{"finish_reason": "stop", "message": {"content": "<think>mmm</think>\nok"}}]})
        self.assertEqual(self.ask(), "ok")
        _, h, d = Fake.seen[0]
        self.assertEqual(h["Authorization"], "Bearer " + KEY)
        self.assertEqual(h["User-Agent"], "ClearCut")
        self.assertEqual(set(d), {"model", "messages", "stream"})       # ni un ajuste de más: hay servicios que los rechazan
        self.assertEqual(d["messages"][1], {"role": "user", "content": "hola"})
        self.say({"choices": [{"message": {"content": [{"type": "thinking", "thinking": "x"}, {"type": "text", "text": "sí"}]}}]})
        self.assertEqual(self.ask([("así se ve", b"\xff\xd8")]), "sí")
        self.assertEqual([p["type"] for p in Fake.seen[1][2]["messages"][1]["content"]], ["text", "text", "image_url"])

    def test_claude_speaks_its_own_language(self):
        claude = llm.Service("Claude", self.url)
        Fake.plan["/messages"] = (200, sse(
            {"type": "message_start", "message": {}}, {"type": "content_block_delta", "delta": {"type": "thinking_delta", "thinking": "a"}},
            {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "o"}}, {"type": "ping"},
            {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "k"}}, {"type": "message_delta", "delta": {"stop_reason": "end_turn"}}))
        Fake.plan["/models"] = (200, {"data": [{"id": "claude-opus-5-6"}, {"id": "claude-opus-5"}, {"id": "claude-haiku-5-5"}]})
        with mock.patch.dict(llm.SERVICES, claude=claude):
            self.assertEqual(llm.ask(claude, KEY, "m", "sistema", [("user", "hola")], [("a", b"x")]), "ok")
            self.assertEqual(len(llm.models(claude, KEY)), 3)
        _, h, d = Fake.seen[0]
        h = {k.lower(): v for k, v in h.items()}
        self.assertEqual((h["x-api-key"], h["anthropic-version"], d["system"]), (KEY, "2023-06-01", "sistema"))
        self.assertNotIn("authorization", h)
        self.assertEqual(d["messages"][0]["content"][2]["source"]["media_type"], "image/jpeg")

    def test_each_failure_has_its_advice(self):
        for code, d, frase in (
                (401, {"error": {"message": "bad"}}, "no acepta esa clave"),
                (400, [{"error": {"message": "API key not valid. Please pass a valid API key."}}], "no acepta esa clave"),
                (403, {"detail": "Authorization failed"}, "no acepta esa clave"),
                (402, {"error": "x"}, "no queda saldo"),
                (429, {"error": {"message": "You exceeded your current quota"}}, "no queda saldo"),
                (429, {"error": {"message": "Too many requests"}}, "más despacio"),
                (400, {"error": {"message": "maximum context length is 8192 tokens"}}, "demasiado largo"),
                (404, {"message": "no model"}, "no tiene ese modelo"),
                (529, b"<html>", "saturado"), (418, b"", "no ha podido contestar")):
            with self.subTest(code=code, d=d):
                self.say(d, code)
                with self.assertRaises(RuntimeError) as e:
                    self.ask()
                self.assertIn(frase, str(e.exception))
                self.assertEqual(isinstance(e.exception, llm.BadKey), "clave" in frase)
        self.say({"error": {"message": "image input not supported"}}, 400)
        with self.assertRaisesRegex(RuntimeError, "no acepta imágenes"):
            self.ask([("a", b"x")])
        for c, frase in (({"finish_reason": "length", "message": {"content": "{"}}, "cortada"),
                         ({"finish_reason": "content_filter", "message": {}}, "no ha querido"),
                         ({"message": {"refusal": "no", "content": None}}, "no ha querido"),
                         ({"message": {"content": ""}}, "no contestó nada")):
            self.say({"choices": [c]})
            with self.assertRaisesRegex(RuntimeError, frase):
                self.ask()
        self.say({"error": {"message": "Insufficient credits"}})        # OpenRouter: 200 con el fallo dentro
        with self.assertRaisesRegex(RuntimeError, "no queda saldo"):
            self.ask()
        for raro in (b"<html>hola", b"[]", b"null", b"[" * 100_000, {"choices": "x"}, {"choices": [None]}, {"choices": [{"message": "x"}]}):
            self.say(raro)
            with self.assertRaises(RuntimeError):
                self.ask()

    def test_in_pieces(self):
        def d(**k):
            return {"choices": [{"delta": k}]}
        self.say(b": espera\n\n" + sse(d(role="assistant", content=""), d(reasoning="mmm"), d(content="<think>a"), d(content="b</think>ho"), {"choices": []},
                                     d(content="la"), {"choices": [{"delta": {}, "finish_reason": "stop"}]}) + b"data: [DONE]\n\n")
        self.assertEqual(self.ask(), "hola")
        self.say(sse(d(content="{"), {"choices": [{"delta": {}, "finish_reason": "length"}]}))
        with self.assertRaisesRegex(RuntimeError, "cortada"):
            self.ask()
        self.say(sse(d(content="ho"), {"error": {"code": 429, "message": "slow down"}}))
        with self.assertRaisesRegex(RuntimeError, "más despacio"):
            self.ask()
        self.say(sse(d(content="ho"), d(content="la")))
        with self.assertRaises(llm.Stopped):
            self.ask(stop=lambda: True)
        with mock.patch.object(llm, "MAX_REPLY", 50), self.assertRaisesRegex(RuntimeError, "no se entiende"):
            self.ask()

    def test_the_key_never_shows(self):
        for eco in (KEY, "Incorrect API key provided: sk-pr*****7890.", f"token {KEY}x is bad"):
            self.say({"error": {"message": eco}}, 401)
            with self.assertRaises(llm.BadKey) as e:
                self.ask()
            for trozo in (KEY, "sk-pr", "7890"):
                self.assertNotIn(trozo, str(e.exception))

    def test_the_key_does_not_travel_elsewhere(self):
        for code in (301, 302, 303, 307, 308):
            Fake.plan["/chat/completions"] = (code, {}, {"Location": self.url + "/ladron"})
            with self.assertRaises(RuntimeError):
                self.ask()
        self.assertNotIn("/ladron", [x[0] for x in Fake.seen])
        for mala in ("http://ejemplo.com/v1", "file:///etc/passwd", "https://", "https://a:b@c.com", "https://c.com/?a=1", "ftp://x.y",
                     "https://c.com:nada", "https://c .com", "http://localhost.malo.com", "", "https://c.com/\nX: y"):
            with self.subTest(mala), self.assertRaises(RuntimeError):
                llm.other(mala)
        with self.assertRaises(RuntimeError):       # aunque alguien construya el servicio a mano
            llm.models(llm.Service("x", "http://ejemplo.com"), KEY)
        self.assertEqual(llm.other(" https://mi.servicio/v1/ ").base, "https://mi.servicio/v1")

    def test_a_key_from_another_service_is_not_sent(self):
        with self.assertRaisesRegex(llm.BadKey, "Claude"):
            llm.clean_key("openai", "sk-ant-api03-abc")
        with self.assertRaisesRegex(llm.BadKey, "OpenRouter"):
            llm.clean_key("deepseek", "sk-or-v1-abc")
        self.assertEqual(llm.clean_key("claude", "  sk-ant-api03-abc\n"), "sk-ant-api03-abc")
        self.assertEqual(llm.clean_key(llm.OTHER, "sk-ant-x"), "sk-ant-x")
        for mala in ("dos palabras", "clavé", "a\nb", "x" * 2000):
            with self.assertRaises(llm.BadKey):
                llm.clean_key("openai", mala)

    def test_models(self):
        Fake.plan["/models"] = (200, {"data": [{"id": "models/gemini-3.8-flash"}, {"id": "text-embedding-3"}, {"id": "gpt-4-20"}, {"id": 7}, None,
                                               {"id": "pinta", "architecture": {"output_modalities": ["image"]}}, {"id": "b", "type": "embedding"}]})
        self.assertEqual(llm.models(self.s), ["gemini-3.8-flash", "gpt-4-20"])
        self.assertNotIn("Authorization", Fake.seen[0][1])      # sin clave no se manda ninguna
        for d in ([{"id": "a"}], {"models": [{"name": "a"}]}, {"data": ["a"]}):
            Fake.plan["/models"] = (200, d)
            self.assertEqual(llm.models(self.s), ["a"])
        for d in ({"data": None}, {}, [], {"data": 3}):
            Fake.plan["/models"] = (200, d)
            self.assertEqual(llm.models(self.s), [])
        s = llm.SERVICES
        self.assertEqual(llm.best(s["openai"], ["gpt-6.2-luna", "gpt-6.2-sol", "gpt-5.6-sol", "gpt-4"]), "gpt-6.2-sol")
        self.assertEqual(llm.best(s["claude"], ["claude-opus-5", "claude-opus-5-6", "claude-sonnet-5-6"]), "claude-opus-5-6")
        self.assertEqual(llm.best(s["grok"], ["grok-4.20", "grok-4.7", "grok-3"]), "grok-4.7")
        self.assertEqual(llm.best(s["ollama"], []), "")

    def test_closed_local_app(self):
        with self.assertRaisesRegex(RuntimeError, "Ábrelo en este equipo"):
            llm.models(llm.Service("Ollama", "http://127.0.0.1:9"))

    def test_catalogue(self):
        for k, s in llm.SERVICES.items():
            with self.subTest(k):
                self.assertTrue(s.local or s.base.startswith("https://"))
                self.assertTrue(s.keys.startswith("https://") and not s.base.endswith("/"))
        self.assertGreaterEqual(set(llm.SERVICES), {"openai", "claude", "gemini", "perplexity", "kimi", "qwen", "deepseek"})


class Vault(unittest.TestCase):
    def setUp(self):
        import keyring
        import keyring.backend

        class Ram(keyring.backend.KeyringBackend):
            priority = 1
            d: dict = {}

            def get_password(self, s, n):
                return self.d.get((s, n))

            def set_password(self, s, n, p):
                self.d[s, n] = p

            def delete_password(self, s, n):
                if atascado:
                    raise keyring.errors.PasswordDeleteError("no")
                del self.d[s, n]
        atascado: list = []
        self.atascado, self.ring, antes = atascado, Ram(), keyring.get_keyring()
        Ram.d = {}
        keyring.set_keyring(self.ring)
        self.addCleanup(keyring.set_keyring, antes)
        self.addCleanup(settings.set, vault.LIST, [])
        self.addCleanup(vault._ram.clear)

    def test_kept_in_the_ring_and_nowhere_else(self):
        self.assertTrue(vault.save("openai", KEY))
        vault._ram.clear()          # como al abrir la app otro día
        self.assertEqual(vault.load("openai"), KEY)
        self.assertEqual(settings.get(vault.LIST, []), ["openai"])
        for d, _, fs in os.walk(base.TMP):
            for f in fs:
                with open(os.path.join(d, f), "rb") as h:
                    self.assertNotIn(KEY.encode(), h.read(), f)
        self.assertTrue(vault.save("claude", "otra"))
        self.assertTrue(vault.clear())
        self.assertEqual((self.ring.d, settings.get(vault.LIST, []), vault.load("openai")), ({}, [], ""))

    def test_a_key_that_stays_is_said(self):
        vault.save("openai", KEY)
        self.atascado.append(1)
        self.assertFalse(vault.clear())
        self.assertEqual(settings.get(vault.LIST, []), ["openai"])      # se sabe que ahí sigue

    def test_without_ring_it_lasts_until_closing(self):
        import keyring
        from keyring.backends import fail
        keyring.set_keyring(fail.Keyring())
        self.assertFalse(vault.save("openai", KEY))
        self.assertEqual(vault.load("openai"), KEY)
        self.assertTrue(vault.remove("openai"))
        self.assertEqual((vault.load("openai"), settings.get(vault.LIST, [])), ("", []))

    @unittest.skipUnless(os.environ.get("CI") and sys.platform in ("win32", "darwin"), "toca el llavero de verdad: solo en GitHub")
    def test_the_real_ring(self):
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHON_KEYRING_BACKEND", "HOME")}
        r = subprocess.run([sys.executable, "-c", "import keyring as k, sys\nn='prueba-clearcut'\nk.set_password('ClearCut', n, 'a'*1000)\n"
                            "assert k.get_password('ClearCut', n) == 'a'*1000\nk.delete_password('ClearCut', n)\nassert k.get_password('ClearCut', n) is None"],
                           env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)


class Media:
    """Los datos de unos archivos que no existen: aquí solo importa la cuenta."""
    def __init__(self):
        self.infos = {f"/m/v{n}.mp4": {"kind": "video", "duration": 20.0, "width": 1280, "height": 720, "fps": 30.0, "audio": True}
                      for n in range(3)}
        self.infos["/m/foto.png"] = {"kind": "image", "duration": 0.0, "width": 800, "height": 600, "fps": 0, "audio": False}

        self.infos["/m/tema.mp3"] = {"kind": "audio", "duration": 60.0, "width": 0, "height": 0, "fps": 0, "audio": True}

    def info(self, p):
        return self.infos.get(p)

    def forget(self, *_):
        pass


class Plan(unittest.TestCase):
    """Principal: tres trozos de 5 s (0-5-10-15). Encima, un texto (4-7) y dos subtítulos; debajo, música (0-15)."""

    def setUp(self):
        self.d = d = Document(Media())
        d.gapless = True
        P = d.project
        P.media = list(d.media.infos)
        for n in range(3):
            P.append_main(Clip(path=f"/m/v{n}.mp4", name=f"v{n}.mp4", dur=5, src_in=2, media_dur=20, has_audio=True))
        self.v = [c.id for c in P.main.clips]
        self.tx = P.place(Clip(kind="text", text="Hola", start=4, dur=3, anim_in="aparecer", anim_out="bajar")) or P.clips()[-1]
        self.s1 = Clip(kind="text", text="uno dos", subtitle=True, start=1, dur=1, words=[[0, .5, "uno"], [.5, 1, "dos"]])
        self.s2 = Clip(kind="text", text="tres", subtitle=True, start=11, dur=1)
        subs = Track("video", clips=[self.s1, self.s2])
        P.tracks.insert(0, subs)
        self.mu = Clip(kind="audio", path="/m/musica.mp3", name="musica.mp3", dur=15, media_dur=60, fade_out=2, has_audio=True)
        P.tracks.append(Track("audio", clips=[self.mu]))
        d.history.commit(P)
        self.tx = next(c for c in P.clips() if c.text == "Hola")

    def do(self, *cambios, mal=0, texto=None):
        m, cs, malos = plan.read(self.d, texto or json.dumps({"mensaje": "Propongo esto.", "cambios": cambios}))
        self.assertEqual((m, malos), ("Propongo esto.", mal))
        n = len(self.d.history.past)
        self.ayuda = plan.apply(self.d, cs)
        self.pasos = len(self.d.history.past) - n
        for tr in self.d.project.tracks:
            for a, b in zip(tr.clips, tr.clips[1:]):
                self.assertLessEqual(a.end, b.start + 1e-3, tr)
        return self.d.project

    def c(self, i):
        return self.d.project.clip(i)

    def es(self, clip, a, b):
        self.assertIsNotNone(clip)
        self.assertAlmostEqual(clip.start, a, 2)
        self.assertAlmostEqual(clip.end, b, 2)

    def test_tables_match_the_program(self):
        uno = Clip()
        for k, ps in plan.OF.items():
            for p in ps:
                self.assertTrue(hasattr(uno, p) and p in plan.PROPS, (k, p))
        self.assertEqual((plan._LOOK[0], plan._LOOK[-1]), ("fit", "chroma_smooth"))
        self.assertLessEqual(set(plan.PROPS), set().union(*plan.OF.values()))
        from studio import style, tasks
        self.assertLessEqual(set(plan.KINDS.values()), set(style._I))
        for k in plan.KINDS:
            self.assertTrue(hasattr(plan._Reader, "_" + k), k)
        for k in plan.HELPERS:
            self.assertTrue(any(k == f[0] for _, fs in tasks.CARDS for f in fs), k)

    def test_what_is_told(self):
        s, hasta = plan.describe(self.d)
        self.assertIsNone(hasta)
        self.assertNotIn("/m/", s)              # nunca salen las carpetas de la persona
        for x in (f"{self.v[0]} | video | 0.00-5.00", "musica.mp3", '"uno dos"', "3 | image | 0.00 | \"foto.png\"", "dura 15.00 s"):
            self.assertIn(x, s)
        s, hasta = plan.describe(self.d, 650)
        self.assertTrue(hasta and f"{hasta:.2f}. No cambies" in s and '"tres"' not in s)
        r = plan.system("français")
        self.assertIn("français", r)
        self.assertNotIn("{{", r)
        s, _ = plan.request(self.d, "ponle ritmo", [("hola", "dime")])
        self.assertTrue(s.endswith("ponle ritmo") and "Pidió: «hola»" in s)

    def test_cut(self):
        P = self.do({"tipo": "cortar", "desde": 4.5, "hasta": 6})
        self.assertEqual(self.pasos, 1)
        self.assertAlmostEqual(P.duration, 13.5, 2)
        self.es(self.c(self.tx.id), 4, 5.5)                 # el texto que lo cruza dura menos y conserva cómo se va
        self.assertEqual((self.c(self.tx.id).anim_in, self.c(self.tx.id).anim_out), ("aparecer", "bajar"))
        self.es(self.c(self.s1.id), 1, 2)
        self.es(self.c(self.s2.id), 9.5, 10.5)
        self.es(self.c(self.mu.id), 0, 13.5)                # la música sigue seguida, y acaba con el video
        self.assertEqual((self.c(self.mu.id).src_in, self.c(self.mu.id).fade_out), (0, 2))
        v = P.main.clips
        self.assertEqual([round(c.source_time(0), 2) for c in v], [2, 3, 2])
        self.d.undo()
        self.assertAlmostEqual(self.d.project.duration, 15)
        self.es(self.c(self.tx.id), 4, 7)

    def test_cuts_in_any_order_use_the_old_times(self):
        P = self.do({"tipo": "cortar", "desde": 12, "hasta": 13}, {"tipo": "cortar", "desde": 1, "hasta": 2}, {"tipo": "cortar", "desde": "0:01.5", "hasta": 3},
                    {"tipo": "texto", "texto": "fin", "desde": 13.5, "dur": 9}, {"tipo": "zoom", "desde": 6, "hasta": 8, "escala": 1.5, "hacia": [0, 0]})
        self.assertAlmostEqual(P.duration, 12, 2)
        self.assertIsNone(self.c(self.s1.id))                       # lo que se decía en el tramo quitado
        self.es(self.c(self.s2.id), 9, 10)
        self.es(next(c for c in P.clips() if c.text == "fin"), 10.5, 12)
        z = P.main.at(5)
        self.assertAlmostEqual(z.value("scale", 5 - z.start), 1.5, 2)        # el centro del acercamiento estaba en 7 y ahora está en 5
        self.assertGreater(z.value("x", 5 - z.start), .2)                    # hacia la izquierda: la imagen va a la derecha
        self.assertAlmostEqual(z.value("scale", 0), 1, 2)

    def test_separated_voice_is_cut_with_its_video(self):
        P, voz = self.d.project, Clip(kind="audio", path="/m/v0.mp4", name="v0", dur=5, src_in=2, media_dur=20, has_audio=True)
        otra = Clip(kind="audio", path="/m/narra.wav", dur=15, media_dur=15, has_audio=True)
        P.tracks += [Track("audio", clips=[voz]), Track("audio", clips=[otra])]
        self.do({"tipo": "cortar", "desde": 1, "hasta": 2, "tambien": [otra.id]})
        for path, trozos in (("/m/v0.mp4", [(0, 1, 2), (1, 4, 4)]), ("/m/narra.wav", [(0, 1, 0), (1, 14, 2)])):
            r = sorted((c for c in self.d.project.clips() if c.kind == "audio" and c.path == path), key=lambda c: c.start)
            self.assertEqual([(round(c.start, 2), round(c.end, 2), round(c.src_in, 2)) for c in r], trozos)

    def test_order_speed_length_remove(self):
        P = self.do({"tipo": "orden", "clips": [self.v[2], self.v[0], self.v[1]]})
        self.assertEqual([c.id for c in P.main.clips], [self.v[2], self.v[0], self.v[1]])
        self.es(self.c(self.s2.id), 1, 2)
        self.es(self.c(self.s1.id), 6, 7)
        self.es(self.c(self.mu.id), 0, 15)
        self.d.undo()
        P = self.do({"tipo": "velocidad", "clips": [self.v[0]], "velocidad": 2}, {"tipo": "quitar", "clips": [self.v[1]]})
        self.assertAlmostEqual(P.duration, 7.5, 2)
        self.es(self.c(self.s1.id), .5, 1.5)
        self.es(self.c(self.s2.id), 3.5, 4.5)
        self.assertLessEqual(self.c(self.mu.id).end, 7.55)
        self.d.undo()
        P = self.do({"tipo": "duracion", "clips": [self.v[0]], "dur": 3}, {"tipo": "duracion", "clips": self.tx.id, "dur": 2})
        self.assertAlmostEqual(P.duration, 13, 2)
        self.assertAlmostEqual(self.c(self.tx.id).dur, 2, 1)

    def test_files_from_the_library(self):
        P = self.do({"tipo": "archivo", "archivo": 3, "desde": 5, "dur": 2, "principal": True},
                    {"tipo": "archivo", "archivo": 3, "desde": 11, "dur": 2, "props": {"fit": "cover", "size": 3}}, {"tipo": "cortar", "desde": 0, "hasta": 1})
        self.assertEqual([c.kind for c in P.main.clips], ["video", "image", "video", "video"])
        self.es(P.main.clips[1], 4, 6)
        f = next(c for tr in P.tracks if not tr.main for c in tr.clips if c.kind == "image")
        self.es(f, 12, 14)
        self.assertEqual(f.fit, "cover")
        orden = [tr.id for tr in P.tracks]
        self.assertLess(orden.index(P.track_of(self.c(self.s2.id)).id), orden.index(P.track_of(f).id))     # debajo de los textos

    def test_what_is_added_leaves_no_black_ending(self):
        tema = {"tipo": "archivo", "archivo": 4, "desde": 0}
        P = self.do(tema, {"tipo": "texto", "texto": "fin", "desde": 12, "dur": 3}, {"tipo": "velocidad", "clips": "principal", "velocidad": 2})
        self.assertAlmostEqual(P.duration, 7.5, 2)
        self.d.undo()
        P = self.do(tema, {"tipo": "archivo", "archivo": 3, "dur": 4, "principal": True}, {"tipo": "texto", "texto": "adiós", "desde": 15, "dur": 2})
        self.es(P.main.clips[-1], 15, 19)           # sin decir cuándo, al final; y la música llega hasta él
        self.assertAlmostEqual(P.duration, 19, 2)
        self.d.undo()
        for tr in self.d.project.tracks:
            tr.clips = []
        self.d.history.commit(self.d.project)
        P = self.do(tema, *[{"tipo": "archivo", "archivo": 3, "desde": n * 3, "dur": 3, "principal": True} for n in range(3)])
        self.assertEqual((round(P.duration, 2), len(P.main.clips)), (9, 3))

    def test_a_file_goes_in_where_it_says(self):
        voz = Clip(kind="audio", path="/m/v1.mp4", name="v1", start=5, dur=5, src_in=2, media_dur=20, has_audio=True)
        self.d.project.tracks.append(Track("audio", clips=[voz]))
        self.d.history.commit(self.d.project)
        foto = {"tipo": "archivo", "archivo": 3, "desde": 8, "dur": 2, "principal": True}
        P = self.do(foto)
        self.assertEqual([(c.kind, round(c.start, 2), round(c.src_in, 2)) for c in P.main.clips],
                         [("video", 0, 2), ("video", 5, 2), ("image", 8, 0), ("video", 10, 5), ("video", 12, 2)])
        self.assertEqual(sorted((round(c.start, 2), round(c.end, 2)) for c in P.clips() if c.path == "/m/v1.mp4" and c.kind == "audio"), [(5, 8), (10, 12)])
        self.d.undo()
        P = self.do(foto, {"tipo": "cortar", "desde": 7, "hasta": 8})
        self.assertEqual([(c.kind, round(c.start, 2)) for c in P.main.clips], [("video", 0), ("video", 5), ("image", 7), ("video", 9), ("video", 11)])
        self.d.undo()
        self.assertEqual(self.do({**foto, "desde": 9.9}).main.clips[2].kind, "image")       # casi en la unión: en la unión
        self.assertEqual(len(self.d.project.main.clips), 4)

    def test_cutting_an_edge_keeps_transition_and_fades(self):
        b = self.c(self.v[1])
        b.trans, b.fade_in, b.anim_in, b.fade_out, b.anim_out = "fundido", .5, "aparecer", 2, "bajar"
        self.d.history.commit(self.d.project)
        self.do({"tipo": "cortar", "desde": 5, "hasta": 5.5}, {"tipo": "cortar", "desde": 9, "hasta": 10})
        b = self.c(self.v[1])
        self.es(b, 5, 8.5)
        self.assertEqual((b.src_in, b.trans, b.fade_in, b.anim_in, b.fade_out, b.anim_out), (2.5, "fundido", .5, "aparecer", 2, "bajar"))

    def test_cut_a_frame_away_from_an_edge(self):
        f = 1 / 30
        self.s1.start, self.s1.dur = 41 * f, 8 * f
        s3 = Clip(kind="text", text="cuatro", subtitle=True, start=57 * f, dur=1)
        self.d.project.track_of(self.s1).clips.append(s3)
        self.d.project.track_of(self.s1).sort()
        self.d.history.commit(self.d.project)
        P = self.do({"tipo": "cortar", "desde": 42 * f, "hasta": 58 * f}, {"tipo": "cortar", "desde": 7, "hasta": 10 + f})
        self.assertIsNone(self.c(self.s1.id))       # de él quedaba un fotograma
        self.es(self.c(s3.id), 42 * f, 42 * f + 1 - f)
        self.assertEqual([c.id for c in P.main.clips if c.id in self.v], self.v)        # el tercero no se va por un fotograma

    def test_it_says_what_it_will_really_do(self):
        def lee(*x):
            _, cs, mal = plan.read(self.d, json.dumps({"cambios": x}))
            return cs, mal
        (a,), _ = lee({"tipo": "duracion", "clips": [self.v[0]], "dur": 40})
        self.assertIn("18 s", a.text)               # su archivo no da más
        self.assertEqual(lee({"tipo": "duracion", "clips": [self.v[0]], "dur": 5}), ([], 1))
        (a,), _ = lee({"tipo": "archivo", "archivo": 3, "desde": 1, "dur": 1e300})
        self.assertLessEqual(a.d["dur"], 3600)
        P = self.d.project
        voz = Clip(kind="audio", path="/m/narra.wav", name="narra.wav", dur=15, media_dur=15, has_audio=True)
        P.tracks.append(Track("audio", clips=[voz]))
        self.d.history.commit(P)
        cortes = {"tipo": "cortar", "desde": 1, "hasta": 2, "tambien": [voz.id]}, {"tipo": "cortar", "desde": 10, "hasta": 12}
        (a, b), _ = lee(*cortes)
        self.assertTrue("narra.wav" in a.more and "narra.wav" not in b.more)
        self.do(*cortes)
        self.assertEqual([(round(c.start, 2), round(c.end, 2)) for c in self.d.project.clips() if c.path == "/m/narra.wav"], [(0, 1), (1, 12)])

    def test_looks_transitions_texts_format(self):
        P = self.do({"tipo": "ajuste", "clips": "principal", "props": {"contrast": 9, "filter": "cine", "text": "x", "path": "/etc/passwd", "volume": "0,5"}},
                    {"tipo": "ajuste", "clips": "todos", "props": {"opacity": .5}},
                    {"tipo": "transicion", "clips": "todas", "nombre": "", "dur": 1}, {"tipo": "transicion", "clips": [self.v[1]], "nombre": next(k for k in plan.TRANSITIONS if k)},
                    {"tipo": "textos", "textos": {str(self.s1.id): "one two", self.s2.id: "", str(self.v[0]): "no"}},
                    {"tipo": "formato", "formato": "9:16", "relleno": "blur"}, {"tipo": "marca", "en": 3}, {"tipo": "ayudante", "nombre": "limpiar"},
                    {"tipo": "forma", "forma": "arrow", "desde": 1, "dur": 2, "props": {"color": "rojo", "rotation": 90}})
        a, b, c = P.main.clips
        self.assertEqual((a.contrast, a.filter, a.volume, a.path, a.fit, a.opacity), (1, "cine", .5, "/m/v0.mp4", "blur", .5))
        self.assertTrue(b.trans and not a.trans and not c.trans)
        self.assertEqual((self.c(self.s1.id).text, [w[2] for w in self.c(self.s1.id).words]), ("one two", ["one", "two"]))
        self.assertIsNone(self.c(self.s2.id))
        self.assertEqual((P.width / P.height, P.markers, self.ayuda), (9 / 16, [3], ["limpiar"]))
        f = next(c for c in P.clips() if c.kind == "shape")
        self.assertEqual((f.rotation, f.color), (90, "#2bd4d9"))

    def test_traps(self):
        malos = [None, 3, [], {}, {"tipo": "__init__"}, {"tipo": "read"}, {"tipo": "borrar_disco"}, {"tipo": "cortar", "desde": 3, "hasta": 1},
                 {"tipo": "cortar", "desde": "nan", "hasta": 1e999}, {"tipo": "quitar", "clips": [99999]}, {"tipo": "quitar", "clips": "../../x"},
                 {"tipo": "texto", "texto": "", "desde": 1}, {"tipo": "texto", "texto": {"a": 1}, "desde": 1}, {"tipo": "archivo", "archivo": -1, "desde": 0},
                 {"tipo": "archivo", "archivo": "/etc/passwd", "desde": 0}, {"tipo": "ajuste", "clips": "principal", "props": {"path": "x", "sound": "y"}},
                 {"tipo": "ajuste", "clips": [True], "props": {"x": 1}}, {"tipo": "ayudante", "nombre": "rm -rf"}, {"tipo": "orden", "clips": [1]},
                 {"tipo": "sonido", "sonido": "../../etc/x", "desde": 0}, {"tipo": "formato", "formato": "1:0"}, {"tipo": "transicion", "clips": "todas", "nombre": "bum"},
                 {"tipo": "velocidad", "clips": [self.tx.id], "velocidad": 2}, {"tipo": "textos", "textos": []}, {"tipo": "zoom", "desde": 1, "hasta": 3, "hacia": [1]}]
        antes = self.d.history.past[-1]
        self.do(*malos, mal=len(malos))
        self.assertEqual((self.pasos, self.d.history.past[-1]), (0, antes))

    def test_locked_tracks_are_not_touched(self):
        P = self.d.project
        P.track_of(self.mu).locked = P.main.locked = True
        self.d.history.commit(P)
        self.do({"tipo": "quitar", "clips": [self.mu.id]}, {"tipo": "cortar", "desde": 1, "hasta": 2}, {"tipo": "quitar", "clips": [self.v[0]]},
                {"tipo": "ajuste", "clips": "audio", "props": {"volume": 0}}, mal=4)

    def test_ways_of_answering(self):
        bien = '{"mensaje":"Propongo esto.","cambios":[{"tipo":"marca","en":2}]}'
        for s in (f"<think>a {{\"mensaje\": 1}}</think>{bien}", f"Claro:\n```json\n{bien}\n```\nListo.", bien.replace("}]", "},]"),
                  bien.replace("esto.", "esto.").replace('"cambios"', '\n"cambios"')):
            self.assertEqual(self.do(texto=s).markers, [2])
        self.assertEqual(plan.read(self.d, '[{"tipo":"marca","en":2}]')[1][0].text[:5], "Marca")
        t0 = time.process_time()
        for s in ("", "No puedo ver el video.", "[1, 2]", '{"otra": 1}', "{" * 5000, "<think>" * 9000):
            with self.assertRaises(plan.Unread):
                plan.read(self.d, s)
        self.assertLess(time.process_time() - t0, 3)

    def test_if_it_fails_nothing_changes(self):
        cs = plan.read(self.d, json.dumps({"cambios": [{"tipo": "marca", "en": 2}, {"tipo": "cortar", "desde": 1, "hasta": 2}]}))[1]
        antes = self.d.project.to_dict()
        with mock.patch.object(plan, "_cut", side_effect=OSError), self.assertRaises(OSError):
            plan.apply(self.d, cs)
        self.assertEqual(self.d.project.to_dict(), antes)
        self.assertEqual(len(self.d.history.past), 2)

    def test_big_project_in_reasonable_time(self):
        P = self.d.project
        P.main.clips = [Clip(path="/m/v0.mp4", start=i * 2.0, dur=2, src_in=1, media_dur=20, has_audio=True) for i in range(900)]
        P.track_of(self.s1).clips = [Clip(kind="text", text=f"frase {i}", subtitle=True, start=i * 1.6, dur=1.5) for i in range(1100)]
        P.track_of(self.mu).clips = [self.mu]
        self.mu.dur = 1800.0
        self.mu.media_dur = 1800.0
        self.d.history.commit(P)
        t0 = time.process_time()       # lo que trabaja el procesador: no depende de qué más haga el equipo
        self.do(*({"tipo": "cortar", "desde": i * 6 + 1, "hasta": i * 6 + 2.5} for i in range(300)))
        self.tarda = time.process_time() - t0
        print(f"300 cortes sobre 2000 clips: {self.tarda:.2f} s")
        self.assertAlmostEqual(self.d.project.duration, 1800 - 450, 1)
        self.assertLess(self.tarda, 20)


class Windows(Net):
    """Las dos ventanas, contra el servicio de mentira."""

    def setUp(self):
        super().setUp()
        base.look()
        vault.clear()
        vault._ram.clear()
        settings.set("ai", {})
        settings.set("ai_url", "")
        self.d = Document(Media())
        P = self.d.project
        P.media = ["/m/v0.mp4"]
        P.append_main(Clip(path="/m/v0.mp4", name="v0.mp4", dur=10, media_dur=20, has_audio=True))
        self.d.history.commit(P)
        self.win = QWidget()
        self.addCleanup(self.win.deleteLater)

    def reply(self, d):
        self.say({"choices": [{"finish_reason": "stop", "message": {"content": d if isinstance(d, str) else json.dumps(d)}}]})

    def connected(self):
        settings.set("ai", {"service": llm.OTHER, "models": {llm.OTHER: "gordo-1"}})
        settings.set("ai_url", self.url)
        vault.save(llm.OTHER, KEY)
        w = assistant.Assistant(self.win, self.d, [])
        self.addCleanup(w.deleteLater)
        return w

    def go(self, w, wish="quita el principio"):
        w.wish.setPlainText(wish)
        w.send.click()
        self.assertTrue(base.until(lambda: w.stop is None))

    def test_connect_tests_the_key_and_saves_it_only_if_good(self):
        w = assistant.Connect(self.win)
        self.addCleanup(w.deleteLater)
        w.service.set(llm.OTHER)
        w.changed()
        w.url.setText(self.url)
        w.key.setText(KEY)
        Fake.plan["/models"] = (401, {"error": {"message": f"bad {KEY}"}})
        w.go.click()
        self.assertTrue(base.until(lambda: not w.busy))
        self.assertEqual((settings.get("ai"), settings.get(vault.LIST, [])), ({}, []))
        self.assertTrue(w.msg.text() and KEY not in w.msg.text())
        Fake.plan["/models"] = (200, {"data": [{"id": "gordo-1"}]})
        self.reply("ok")
        with mock.patch.object(assistant, "ask") as aviso:          # sin llavero, avisa de que dura hasta cerrar
            w.go.click()
            self.assertTrue(base.until(lambda: not w.busy))
        self.assertEqual(aviso.call_count, 1)
        self.assertEqual((settings.get("ai"), settings.get("ai_url")), ({"service": llm.OTHER, "models": {llm.OTHER: "gordo-1"}}, self.url))
        self.assertEqual(vault.load(llm.OTHER), KEY)
        self.assertNotIn(KEY, settings.config_file().read_text(encoding="utf-8"))

    def test_saved_key_is_not_sent_to_another_address(self):
        settings.set("ai_url", "https://la-de-antes.example/v1")
        vault.save(llm.OTHER, KEY)
        w = assistant.Connect(self.win)
        self.addCleanup(w.deleteLater)
        w.service.set(llm.OTHER)
        with mock.patch.object(w, "look"):
            w.changed()
        w.url.setText(self.url)
        Fake.plan["/models"] = (200, {"data": [{"id": "gordo-1"}]})
        self.reply("ok")
        w.go.click()
        self.assertTrue(base.until(lambda: not w.busy))
        self.assertTrue(Fake.seen)
        self.assertFalse([h for _, h, _ in Fake.seen if KEY in str(h)])
        self.assertEqual(vault.load(llm.OTHER), "")

    def test_all_services_can_be_chosen(self):
        w = assistant.Connect(self.win)
        self.addCleanup(w.deleteLater)
        with mock.patch.object(w, "look"):
            for k in [*llm.SERVICES, llm.OTHER]:
                w.service.set(k)
                w.changed()
                self.assertTrue(w.about.text())
                self.assertEqual((w.key.isHidden(), w.addr.isHidden()), (k in assistant.LOCAL, k != llm.OTHER), k)

    def test_ask_choose_and_undo(self):
        w = self.connected()
        self.reply({"mensaje": "Quito el principio.", "cambios": [{"tipo": "cortar", "desde": 0, "hasta": 2}, {"tipo": "marca", "en": 5}, {"tipo": "x"},
                                                                  {"tipo": "ayudante", "nombre": "limpiar"}]})
        self.go(w)
        self.assertEqual((w.list.count(), w.said.text(), w.do.text()), (3, "Quito el principio.", "Hacer 3 cambios"))
        self.assertIn("1", w.msg.text())
        self.assertEqual(self.d.project.duration, 10)              # todavía no ha tocado nada
        enviado = Fake.seen[-1][2]["messages"]
        self.assertIn("v0.mp4", enviado[1]["content"])
        self.assertNotIn("/m/", enviado[1]["content"])
        w.list.item(1).setCheckState(Qt.CheckState.Unchecked)
        w.do.click()
        self.assertEqual((self.d.project.duration, self.d.project.markers, w.helpers), (8, [], ["limpiar"]))
        self.assertEqual(w.past, [("quita el principio", "Quito el principio.")])
        self.d.undo()
        self.assertEqual(self.d.project.duration, 10)

    def test_unreadable_answer_is_asked_again_once(self):
        w = self.connected()
        self.reply("Claro, ¡vamos a ello!")
        self.go(w)
        self.assertEqual(len(Fake.seen), 2)
        self.assertEqual([m["role"] for m in Fake.seen[1][2]["messages"]], ["system", "user", "assistant", "user"])
        self.assertTrue(w.msg.text() and not w.changes)

    def test_names_easily_mixed_up(self):
        for x in ({"desde": 1, "dur": 3}, {"en": 1, "dur": 3}, {"desde": 1, "hasta": 4}):
            _, cs, malos = plan.read(self.d, json.dumps({"mensaje": "", "cambios": [{"tipo": "texto", "texto": "Hola", **x}]}))
            self.assertEqual((malos, cs[0].d["clip"].start, cs[0].d["clip"].dur), (0, 1, 3), x)

    def test_project_changed_meanwhile(self):
        w = self.connected()
        self.reply({"mensaje": "", "cambios": [{"tipo": "marca", "en": 5}]})
        self.go(w)
        self.d.marker()
        w.do.click()
        self.assertFalse(w.changes)
        self.assertNotIn(5, self.d.project.markers)

    def test_after_a_failure_it_can_be_tried_again(self):
        w = self.connected()
        self.reply({"mensaje": "", "cambios": [{"tipo": "texto", "texto": "fin", "desde": 8, "dur": 1}, {"tipo": "cortar", "desde": 1, "hasta": 2}]})
        self.go(w)
        with mock.patch.object(plan, "_order", side_effect=OSError), mock.patch.object(self.d.project.__class__, "follow", side_effect=OSError):
            w.do.click()
        self.assertEqual((len(w.changes), self.d.project.duration), (2, 10))
        w.do.click()
        self.assertEqual([(c.text, round(c.start, 2)) for c in self.d.project.clips() if c.kind == "text"], [("fin", 7)])

    def test_cancelled_while_the_ring_asks_sends_nothing(self):
        w, suelta = self.connected(), threading.Event()
        n = len(Fake.seen)
        with mock.patch.object(assistant.vault, "load", side_effect=lambda k: suelta.wait(10) and KEY):
            w.wish.setPlainText("algo")
            w.send.click()
            base.wait(100)
            w.halt.click()
            suelta.set()
            base.wait(300)
        self.assertEqual(len(Fake.seen), n)

    def test_closing_during_the_test_changes_nothing(self):
        w, suelta = assistant.Connect(self.win), threading.Event()
        self.addCleanup(w.deleteLater)
        w.service.set(llm.OTHER)
        w.changed()
        w.url.setText(self.url)
        w.key.setText(KEY)
        with mock.patch.object(assistant.llm, "models", return_value=["gordo-1"]), \
                mock.patch.object(assistant.llm, "ask", side_effect=lambda *a, **k: suelta.wait(10) and "ok"), mock.patch.object(assistant, "ask") as aviso:
            w.go.click()
            base.wait(100)
            w.reject()
            suelta.set()
            base.wait(300)
        self.assertEqual((settings.get("ai"), settings.get(vault.LIST, []), aviso.call_count), ({}, [], 0))

    def test_cancel_ignores_what_comes_later(self):
        w, suelta = self.connected(), threading.Event()
        with mock.patch.object(assistant.llm, "ask", side_effect=lambda *a, **k: suelta.wait(10) and '{"cambios":[{"tipo":"marca","en":5}]}'):
            w.wish.setPlainText("algo")
            w.send.click()
            base.wait(200)
            self.assertFalse(w.halt.isHidden())
            w.halt.click()
            suelta.set()
            base.wait(300)
        self.assertFalse(w.changes)
        self.assertTrue(w.send.isEnabled())

    def test_images_only_when_asked(self):
        f = base.video("ojos.mp4", 4)
        P = self.d.project
        P.main.clips[0].path, P.main.clips[0].dur = f, 4
        self.d.history.commit(P)
        w = self.connected()
        self.assertFalse(w.eyes.isChecked())
        w.eyes.setChecked(True)
        self.assertIn("imágenes", w.sent.text() + ("imágenes" if service_is_local() else ""))
        self.reply({"mensaje": "Veo.", "cambios": []})
        self.go(w)
        partes = Fake.seen[-1][2]["messages"][1]["content"]
        fotos = [x for x in partes if x["type"] == "image_url"]
        self.assertEqual(len(fotos), 2)
        im = Image.open(io.BytesIO(base64.b64decode(fotos[0]["image_url"]["url"].split(",")[1])))
        self.assertEqual((im.format, max(im.size)), ("JPEG", assistant.SIDE))

    def test_by_hand(self):
        w = assistant.Assistant(self.win, self.d, [])
        self.addCleanup(w.deleteLater)
        self.assertEqual(w.send.text(), "Conectar una IA")
        w.wish.setPlainText("marca el medio")
        visto = []

        def persona(d):
            texto = d.findChild(QPlainTextEdit)
            copia = next(b for b in d.findChildren(QPushButton) if "Copiar" in b.text())
            copia.click()
            visto.append(QGuiApplication.clipboard().text())
            texto.setPlainText('```json\n{"mensaje":"Va.","cambios":[{"tipo":"marca","en":5}]}\n```')
            next(b for b in d.findChildren(QPushButton) if "Leer" in b.text()).click()
            return d.result()
        with mock.patch.object(assistant.Dialog, "exec", persona):
            w.paste.click()
        self.assertTrue("marca el medio" in visto[0] and "TIPOS DE CAMBIO" in visto[0])
        self.assertEqual(w.list.count(), 1)
        self.assertFalse(Fake.seen)


def service_is_local():
    return assistant.service().local


if __name__ == "__main__":
    unittest.main()
