"""Ajustes, donaciones, descargas, versiones, desinstalar y trabajos en segundo plano.  python tests/test_core.py"""
import hashlib
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import base

from core import components, donations, i18n, paths, settings, shortcut, uninstall
from studio.jobs import Jobs


class Core(unittest.TestCase):
    def test_settings_survive_damage(self):
        settings.set("prueba", [1, "ñ"])
        self.assertEqual(settings.get("prueba"), [1, "ñ"])
        settings.config_file().write_text("{roto", encoding="utf-8")
        settings._cache = None
        self.assertEqual(settings.get("prueba", 7), 7)
        self.assertTrue(settings.set("prueba", 1))
        self.assertEqual(settings.get("prueba"), 1)

    def test_donations(self):
        d, hoy = donations.DAY, 1_800_000_000
        settings.set("donate_until", 0)
        settings.set("donate_last", 0)
        self.assertTrue(donations.due(hoy))
        donations.shown(hoy)
        self.assertFalse(donations.due(hoy + 3600), "dos veces el mismo día")
        self.assertTrue(donations.due(hoy + d + 1))
        donations.rest(True, hoy)
        self.assertTrue(donations.resting(hoy + 5 * d))
        self.assertFalse(donations.due(hoy + 29 * d), "pidió no verla durante un mes")
        self.assertTrue(donations.due(hoy + 30 * d + 1), "al mes vuelve")
        self.assertTrue(donations.due(hoy - 90 * d), "un reloj atrasado no la calla para siempre")
        donations.rest(False, hoy)
        self.assertFalse(donations.resting(hoy))

    def test_system_language(self):
        for cod, r in (("es_CO.UTF-8", "es"), ("en_US.UTF-8", "en"), ("fr_FR", "fr"), ("de_DE", "en"), ("C", "es"), ("", "es"), ("C.UTF-8", "es"),
                       ("fil_PH.UTF-8", "fil"), ("tl_PH", "fil"), ("in_ID", "id"), ("zh_CN.UTF-8", "zh"), ("pt_BR", "pt"), ("ar_EG", "ar")):
            with mock.patch.dict(os.environ, {"LC_ALL": cod, "LC_MESSAGES": "", "LANG": "", "LANGUAGE": ""}), mock.patch("sys.platform", "linux"):
                self.assertEqual(i18n.system_lang(), r, cod)
        # Con varios idiomas puestos en orden, el primero que ClearCut hable
        for lang, lista, r in (("es_CO.UTF-8", "es_CO:es", "es"), ("en_US.UTF-8", "es_CO:es:en", "es"), ("ca_ES.UTF-8", "ca:es", "es"),
                               ("de_DE.UTF-8", "de", "en"), ("C.UTF-8", "fr", "es"), ("it_IT.UTF-8", "", "it")):
            with mock.patch.dict(os.environ, {"LC_ALL": "", "LC_MESSAGES": "", "LANG": lang, "LANGUAGE": lista}), mock.patch("sys.platform", "linux"):
                self.assertEqual(i18n.system_lang(), r, (lang, lista))
        for txt, r in (('(\n    "es-419",\n    "en-US"\n)\n', "es"), ('(\n    "de-DE",\n    "pt-BR"\n)\n', "pt"), ('(\n    "zh-Hans-CN"\n)\n', "zh"),
                       ("(\n    fr\n)\n", "fr"), ('(\n    "de-DE"\n)\n', "en"), ("", "es")):
            with mock.patch("sys.platform", "darwin"), mock.patch("subprocess.run", return_value=mock.Mock(stdout=txt)):
                self.assertEqual(i18n.system_lang(), r, txt)
        import ctypes
        for n, r in ((0x580A, "es"), (0x240A, "es"), (0x0409, "en"), (0x0816, "pt"), (0x0464, "fil"), (0x0429, "fa"), (0x0407, "en"), (0x0804, "zh")):
            dll = mock.Mock()
            dll.kernel32.GetUserDefaultUILanguage.return_value = n
            with mock.patch("sys.platform", "win32"), mock.patch.object(ctypes, "windll", dll, create=True):
                self.assertEqual(i18n.system_lang(), r, hex(n))

    def test_download_only_if_checksum_matches(self):
        """Ni http, ni archivo cambiado, ni más grande de lo dicho; y no queda nada a medias."""
        dst = Path(base.TMP) / "bajado.bin"
        with self.assertRaises(Exception):
            components.download("http://example.com/x", dst, 10, "0" * 64)
        datos = b"hola" * 1000

        class Resp:
            headers = {}
            url = "https://ejemplo/x"

            def __init__(self, b):
                self.b = b

            def read(self, n=-1):
                r, self.b = (self.b[:n], self.b[n:]) if n > 0 else (self.b, b"")
                return r

            def geturl(self):
                return self.url

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def baja(b, suma):
            op = mock.Mock()
            op.open.return_value = Resp(b)
            with mock.patch("urllib.request.build_opener", return_value=op):
                return components.download("https://ejemplo/x", dst, len(datos), suma)
        bien = hashlib.sha256(datos).hexdigest()
        for malo in (b"mala" * 1000, datos[:-9], datos + b"x" * 5000):
            with self.assertRaises(RuntimeError):
                baja(malo, bien)
            self.assertFalse(dst.exists())
        baja(datos, bien)
        self.assertEqual(dst.read_bytes(), datos)
        self.assertEqual([p.name for p in dst.parent.iterdir() if p.name.startswith("bajado") and p != dst], [])

    def test_no_internet_is_told_clearly(self):
        """Sin red, pip dice que «no existe» el paquete, y urllib algo en inglés: los dos dicen qué revisar."""
        import urllib.error
        op = mock.Mock()
        op.open.side_effect = urllib.error.URLError("Name or service not known")
        dst = Path(base.TMP) / "sin-red.bin"
        with mock.patch("urllib.request.build_opener", return_value=op), self.assertRaisesRegex(RuntimeError, "conexión a internet"):
            components.download("https://ejemplo/x", dst, 10, "0" * 64)
        self.assertEqual([x for x in os.listdir(base.TMP) if x.startswith(".descarga-")], [])

        def pip(lineas):
            p = mock.Mock(stdout=lineas)
            p.wait.return_value = 1
            with mock.patch.object(components.subprocess, "Popen", return_value=p), mock.patch.object(sys, "base_prefix", "/otro"):
                components.pip_install(["x==1"])
        with self.assertRaisesRegex(RuntimeError, "conexión a internet"):
            pip(["WARNING: Retrying (Retry(total=4)) after connection broken\n", "ERROR: No matching distribution found for x==1\n"])
        with self.assertRaisesRegex(RuntimeError, "No matching distribution"):
            pip(["ERROR: No matching distribution found for x==1\n"])

    def test_unzip_stays_inside(self):
        import zipfile
        z, d = Path(base.TMP) / "z.zip", Path(base.TMP) / "zz"
        with zipfile.ZipFile(z, "w") as f:
            f.writestr("../fuera.txt", "x")
        d.mkdir()
        try:
            components.unzip(z, d)
        except Exception:
            pass
        self.assertFalse((d.parent / "fuera.txt").exists())

    def test_uninstall_only_own_folders(self):
        datos = paths.data_dir()
        for n in (*uninstall.OWN, "del usuario"):
            (datos / n).mkdir(exist_ok=True)
        lista = [str(p) for p in uninstall.folders()]
        self.assertTrue(lista)
        for p in lista:
            self.assertTrue(p.startswith(base.TMP), p)
        self.assertNotIn(str(datos), lista)
        self.assertNotIn(str(datos / "del usuario"), lista)

    def test_uninstall_leaves_nothing(self):
        """Se borra al cerrarse la app, también los restos de un cierre brusco; lo que no es de ClearCut sigue."""
        with tempfile.TemporaryDirectory(dir=base.TMP, prefix="quitar %TEMP% & 'ñ' ") as d:
            datos, cfg, tmp = (Path(d) / n for n in ("datos", "cfg", "tmp"))
            for f in ("datos/app/main.py", "datos/venv/bin/x", "datos/models/m.onnx", "datos/instalando.lock", "datos/de la persona.txt",
                      "cfg/ClearCut/settings.json", "tmp/clearcut_viejo/a.wav", "tmp/clearcut-0123", "tmp/otro.txt"):
                (Path(d) / f).parent.mkdir(parents=True, exist_ok=True)
                (Path(d) / f).write_text("x")
            env = {**os.environ, "CLEARCUT_DATA": str(datos), "XDG_CONFIG_HOME": str(cfg), "APPDATA": str(cfg), "TMPDIR": str(tmp),
                   "TEMP": str(tmp), "TMP": str(tmp), "PYTHONPATH": str(shortcut.ROOT / "AutoSuite")}
            subprocess.run([sys.executable, "-c", "from core import uninstall as u; u.remove_when_closed()"], env=env, check=True)
            quedan = lambda: sorted(p.relative_to(d).as_posix() for p in Path(d).rglob("*") if p.is_file())  # noqa: E731
            suyo = ["datos/de la persona.txt", "tmp/otro.txt"]
            ajustes = [] if sys.platform != "darwin" else ["cfg/ClearCut/settings.json"]       # en Mac van con los datos
            self.assertTrue(base.until(lambda: quedan() == sorted(suyo + ajustes), 40000), quedan())
            self.assertFalse((datos / "venv").exists())

    @unittest.skipIf(sys.platform == "win32", "la de Windows se prueba instalando de verdad")
    def test_uninstall_erases_the_ai_keys(self):
        """Las claves viven en el llavero del sistema: si no se borran antes de quitar Python, se quedan para siempre."""
        orden = re.search(r"-c '\n(import contextlib.+?)' \"", (shortcut.ROOT / "uninstall.sh").read_text(encoding="utf-8"), re.S)[1]
        with tempfile.TemporaryDirectory(dir=base.TMP) as d:
            (Path(d) / "keyring.py").write_text("def delete_password(a, b):\n    print(a, b)\n    if b == 'openai': raise OSError('ya no está')\n")
            f = Path(d) / "settings.json"
            for ajustes, sale in (({"ai_keys": ["openai", "claude"]}, "ClearCut openai\nClearCut claude\n"), ({}, "")):
                f.write_text(json.dumps(ajustes), encoding="utf-8")
                r = subprocess.run([sys.executable, "-c", orden, str(f)], env={**os.environ, "PYTHONPATH": d}, capture_output=True, text=True)
                self.assertEqual((r.returncode, r.stdout), (0, sale), r.stderr)

    def test_installers(self):
        """Los guiones de instalar y quitar: misma versión y misma lista que la app, y legibles por cualquier PowerShell."""
        from core import about
        lee = lambda n: (shortcut.ROOT / n).read_bytes()      # noqa: E731
        self.assertIn(f"\nVERSION={about.VERSION}\n".encode(), lee("install.sh"))
        self.assertIn(f"$version = '{about.VERSION}'".encode(), lee("install.ps1"))
        self.assertIn(f"for d in {' '.join(uninstall.OWN)}; do".encode(), lee("uninstall.sh"))
        self.assertIn(f"foreach ($d in {', '.join(map(repr, uninstall.OWN))})".encode(), lee("uninstall.ps1"))
        sumas = [re.search(p, lee(n).decode())[1] for n, p in (("install.sh", r"\nSUMA=(\w+)"), ("install.ps1", r"\$suma = '(\w+)'"))]
        for s in sumas:
            self.assertRegex(s, r"^([0-9a-f]{64}|PENDIENTE)$")
        self.assertEqual("PENDIENTE" in sumas[0], "PENDIENTE" in sumas[1])
        for n in ("install.ps1", "uninstall.ps1"):
            self.assertTrue(lee(n).isascii(), n)
        for n in ("install.sh", "uninstall.sh", "ClearCut.sh", "ClearCut.command"):
            self.assertNotIn(b"\r", lee(n), n)

    @unittest.skipIf(sys.platform == "win32", "es el instalador de Linux y Mac")
    def test_installer_downloads_and_rejects_a_bad_file(self):
        """El tramo que baja la versión publicada: con un `curl` de mentira, sin internet. El sh de macOS lo leía mal."""
        for n in ("install.sh", "uninstall.sh", "ClearCut.sh", "ClearCut.command"):
            s = (shortcut.ROOT / n).read_text(encoding="utf-8")
            self.assertEqual(re.findall(r"\$\w+[^\x00-\x7F]", s, re.A), [], f"{n}: escribe ${{variable}} si le sigue un símbolo no inglés")
        d = Path(tempfile.mkdtemp(dir=base.TMP))
        (d / "curl").write_text('#!/bin/sh\nwhile [ "$1" != -o ]; do shift; done\necho otra cosa > "$2"\n')
        (d / "curl").chmod(0o755)
        for lang, dice in (("es_ES.UTF-8", "no coincide"), ("en_US.UTF-8", "does not match"), ("C", "no coincide")):
            r = subprocess.run(["sh", str(shortcut.ROOT / "install.sh")], capture_output=True, encoding="utf-8", env={
                "PATH": f"{d}{os.pathsep}{os.environ['PATH']}", "HOME": str(d), "TMPDIR": str(d), "LC_ALL": lang})
            self.assertEqual(r.returncode, 1, r.stderr)
            self.assertRegex(r.stdout, r"ClearCut [\d.]+…")
            self.assertIn(dice, r.stderr)
            self.assertEqual([x.name for x in d.iterdir()], ["curl"], "dejó algo de una descarga que no era la buena")

    @unittest.skipIf(sys.platform == "win32", "es el lanzador de Linux y Mac")
    def test_launcher_speaks_your_language(self):
        d = Path(tempfile.mkdtemp(dir=base.TMP))
        for n in ("zenity", "kdialog", "notify-send", "osascript"):      # que no salga ninguna ventana de verdad
            (d / n).write_text("#!/bin/sh\n")
        (d / "uname").write_text("#!/bin/sh\n[ $1 = -s ] && echo Linux || echo riscv64\n")
        for x in d.iterdir():
            x.chmod(0o755)
        for lang, dice in (("es_CO.UTF-8", "no es compatible"), ("en_US.UTF-8", "is not supported"), ("C.UTF-8", "no es compatible")):
            r = subprocess.run(["bash", str(shortcut.ROOT / "ClearCut.sh")], capture_output=True, encoding="utf-8", env={
                "PATH": f"{d}:{os.environ['PATH']}", "HOME": str(d), "CLEARCUT_DATA": str(d / "datos"), "LC_ALL": lang})
            self.assertEqual(r.returncode, 1)
            self.assertIn(dice, r.stderr)

    def test_old_systems_are_told_clearly(self):
        from unittest import mock

        from core import setup
        self.assertEqual(setup._too_old(), "")
        with mock.patch.object(setup.sys, "platform", "linux"), \
                mock.patch.object(setup.platform, "machine", return_value="x86_64"):
            for v, mal in ((("glibc", "2.31"), True), (("glibc", "2.35"), False), (("", ""), True)):
                with mock.patch.object(setup.platform, "libc_ver", return_value=v):
                    self.assertEqual(bool(setup._too_old()), mal, v)
        with mock.patch.object(setup.sys, "platform", "darwin"):
            for v, mal in (("13.6.1", True), ("14.0", False), ("26.1", False)):
                with mock.patch.object(setup.platform, "mac_ver", return_value=(v, (), "")):
                    self.assertEqual(bool(setup._too_old()), mal, v)

    def test_shortcut(self):
        """El acceso directo se pone, abre ESTE programa aunque la carpeta tenga espacios y tildes, y se quita del todo."""
        with mock.patch.dict(os.environ, HOME=base.TMP, XDG_DATA_HOME=os.path.join(base.TMP, "menu")):
            self.assertFalse(shortcut.exists())
            self.assertTrue(shortcut.create())
            self.assertTrue(shortcut.exists())
            if (d := shortcut.place()).suffix == ".desktop":
                self.assertIn(f'"{shortcut.ROOT / "ClearCut.sh"}"', d.read_text(encoding="utf-8"))
                self.assertIn("\nComment[es]=Edita, limpia la voz", d.read_text(encoding="utf-8"))     # el menú, en el idioma del equipo
                self.assertEqual(d.read_text(encoding="utf-8").count("\nComment["), len(i18n.LANGUAGES))
                if shutil.which("desktop-file-validate"):
                    self.assertEqual(subprocess.run(["desktop-file-validate", str(d)], capture_output=True).stdout, b"")
            shortcut.remove()
            self.assertFalse(shortcut.exists())
            app = Path(base.TMP) / "Mi carpeta" / "ClearCut.app"       # el de Mac se puede montar en cualquier sistema
            shortcut._mac(app)
            datos = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())
            self.assertTrue(os.access(app / "Contents" / "MacOS" / datos["CFBundleExecutable"], os.X_OK))
            self.assertTrue((app / "Contents" / "Resources" / "icon.icns").read_bytes().startswith(b"icns"))

    def test_tooltips_are_plain_text(self):
        """Qt lee como HTML un globo que lo parezca: con el nombre de un archivo podría pedir una imagen a otro equipo."""
        import ast
        for f in (Path(base.ROOT) / "AutoSuite" / "studio").glob("*.py"):
            for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
                if isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "setToolTip":
                    a = n.args[0]
                    self.assertIn(getattr(a.func, "id", None) or a.func.attr if isinstance(a, ast.Call) else "?", ("t", "plain"), f"{f.name}:{n.lineno}")
        from studio.style import plain
        self.assertEqual(plain("mi video.mp4"), "mi video.mp4")
        self.assertNotIn("<img", plain("<img src='//malo/x'>.mp4"))

    def test_odd_file_names_do_not_stop_saving(self):
        self.assertTrue(settings.set("raro", "v\udce9deo.mp4"))
        settings._cache = None
        self.assertEqual(settings.get("raro"), "v\udce9deo.mp4")
        settings.set("raro", None)

    def test_half_downloads_are_swept(self):
        d = paths.data_dir()
        restos = [d / "bin" / "nuevo-deep-filter", d / "models" / "x-1" / ".descarga-a", d / "packs" / ".nuevo-b" / "c"]
        buenos = [d / "bin" / "ffmpeg", d / "models" / "x-1" / "model.onnx", d / "packs" / "onnx-1" / "c"]
        for f in restos + buenos:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(b"1")
        components.sweep()
        self.assertEqual([f.exists() for f in restos + buenos], [False] * 3 + [True] * 3)
        for f in buenos:
            f.unlink()
        for n in ("models/x-1", "packs/onnx-1"):
            (d / n).rmdir()

    def test_installation_repairs_itself(self):
        """Una copia instala y las demás esperan; si falta una pieza con la marca puesta, se reinstala a la fuerza."""
        from types import SimpleNamespace as N

        from core import setup
        paths.venv_dir().mkdir(parents=True, exist_ok=True)
        dicho, vueltas, marcas = [], [], []
        instala = lambda f: N(run=lambda: marcas.append(setup._mark().read_text(encoding="ascii")))     # noqa: E731
        with mock.patch.multiple(setup, _inside=lambda: True, _tell=lambda *a: dicho.append(a), _Window=instala,
                                 _again=lambda a, v, *espera: vueltas.append(v) or 0), mock.patch.dict(os.environ):
            os.environ.pop("CLEARCUT_RELAUNCHED", None)
            setup._mark().write_text(setup._sum(), encoding="ascii")
            self.assertTrue(setup.ready())
            with setup._turn() as mio:
                self.assertTrue(mio)
                self.assertEqual((setup.relaunch([]), len(dicho), marcas), (0, 1, []))
            with mock.patch.object(setup.importlib.util, "find_spec", return_value=None):
                self.assertEqual((setup.relaunch([]), vueltas, marcas), (0, [1], [setup.BROKEN]))
            p = mock.Mock(stdout=[], wait=lambda: 0)
            with mock.patch.object(setup.subprocess, "Popen", return_value=p) as pip, mock.patch.object(setup.shortcut, "create"):
                setup._install(lambda *a: None)
                self.assertIn("--force-reinstall", pip.call_args[0][0])
                self.assertTrue(setup.ready())
                setup._install(lambda *a: None)
                self.assertNotIn("--force-reinstall", pip.call_args[0][0])
            os.environ["CLEARCUT_RELAUNCHED"] = "2"
            self.assertEqual((setup.relaunch([]), len(dicho)), (1, 2), "tiene que parar y decirlo")
            # Está todo pero no carga: una reparación por versión, y después se cuenta.
            e = ImportError("DLL load failed while importing QtCore")
            self.assertEqual((setup.damaged(e, []), vueltas[-1], setup._done()), (0, 0, False))
            self.assertEqual((setup.damaged(e, []), len(dicho)), (1, 3))
            setup.damaged(ImportError("libxkbcommon.so.0: cannot open shared object file"), [])
            self.assertIn("libxkbcommon.so.0", dicho[-1][1])
        # En Windows no se espera a la copia que repara: este proceso tiene cogidos los archivos que hay que cambiar.
        with mock.patch.object(setup.sys, "platform", "win32"), mock.patch.object(setup.subprocess, "Popen") as suelta, \
                mock.patch.object(setup.subprocess, "call", return_value=7) as espera:
            self.assertEqual((setup._again([], 0, False), suelta.call_count, espera.call_count), (0, 1, 0))
            self.assertEqual((setup._again([], 1), suelta.call_count, espera.call_count), (7, 1, 1))
        shutil.rmtree(paths.venv_dir())

    def test_windows_never_runs_what_is_next_to_the_video(self):
        """Windows busca los programas antes en la carpeta de trabajo: la app no puede quedarse en la del video que le sueltan."""
        import main
        aqui, visto = os.getcwd(), []
        with tempfile.TemporaryDirectory(dir=base.TMP) as d:
            descargas, windows = Path(d, "Descargas"), Path(d, "Windows")
            for c in (descargas, windows):
                c.mkdir()
            (descargas / "encargo.json").touch()
            try:
                os.chdir(descargas)
                with mock.patch.object(sys, "platform", "win32"), mock.patch.dict(os.environ, {"SystemRoot": str(windows)}), \
                        mock.patch.object(sys, "argv", ["main.py", "--trabajo", "encargo.json"]), \
                        mock.patch("studio.worker.main", lambda p: visto.append((p, os.getcwd())) or 0):
                    self.assertEqual(main.main(), 0)
            finally:
                os.chdir(aqui)
            self.assertEqual([os.path.realpath(x) for x in visto[0]],
                             [os.path.realpath(x) for x in (descargas / "encargo.json", windows)])

    def test_no_shell(self):
        """Ninguna orden pasa por el intérprete del sistema y nada va por http (salvo a este mismo equipo: Ollama y LM Studio)."""
        import re
        app = Path(base.ROOT) / "AutoSuite"
        for d in ("core", "studio", "modules"):
            for f in (app / d).rglob("*.py"):
                s = f.read_text(encoding="utf-8")
                self.assertNotRegex(s, r"shell\s*=\s*True|os\.system\(|os\.popen\(|\beval\(|\bexec\(compile|pickle\.load|mktemp\(", f.name)
                self.assertEqual([u for u in re.findall(r"http://[\w./-]+", s) if "w3.org" not in u and u != "http://localhost"], [], f.name)


class Trabajos(unittest.TestCase):
    """Los procesos largos van aparte: acaban, se cancelan, fallan con aviso y no dejan restos."""

    def setUp(self):
        self.j, self.dicho, self.hecho = Jobs(), [], []
        self.j.trouble.connect(self.dicho.append)

    def tearDown(self):
        self.j.close()

    def corre(self, task, args, **k):
        r = self.j.run(task, args, task, self.hecho.append, **k)
        return r

    def fin(self, ms=60000):
        self.assertTrue(base.until(lambda: not self.j.queue, ms), "no acabó")

    def test_done_and_error(self):
        s, o = base.sound("cancion.wav", 8, gaps=False), os.path.join(base.TMP, "sale", "corta.wav")
        os.makedirs(os.path.dirname(o))
        self.corre("sonido", {"path": s, "sound": "cuts_only", "output": "audio", "cc": {}}, out=o, inputs=[s])
        self.corre("sonido", {"path": "/no/existe.wav", "sound": "cuts_only", "output": "audio", "cc": {}}, out=o + "2.wav")
        self.fin()
        self.assertEqual(len(self.hecho), 1)
        self.assertEqual(len(self.dicho), 1)
        self.assertEqual(os.listdir(os.path.dirname(o)), ["corta.wav"], "quedaron restos")

    def test_never_over_the_original(self):
        s = base.sound("mia.wav", 3)
        antes = open(s, "rb").read()
        self.corre("sonido", {"path": s, "sound": "cuts_only", "output": "audio", "cc": {}}, out=s, inputs=[s])
        self.fin()
        self.assertEqual(open(s, "rb").read(), antes)

    def test_cancel(self):
        d = os.path.join(base.TMP, "cancela")
        os.makedirs(d)
        v = base.video("largo.mp4", 20, 1280, 720)
        j = self.corre("sonido", {"path": v, "sound": "cuts_only", "output": "video", "cc": {}}, out=d + "/no.mp4")
        j.progress.connect(lambda m, p: p > .1 and self.j.cancel(j))
        self.fin()
        self.assertEqual((self.hecho, self.dicho, os.listdir(d)), ([], [], []))


if __name__ == "__main__":
    unittest.main()
