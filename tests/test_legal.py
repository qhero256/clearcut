"""Todo lo que ClearCut usa de otros está acreditado con su licencia.  python tests/test_legal.py"""
import contextlib
import importlib.util
import io
import re
import unittest
from pathlib import Path
from unittest import mock

import base

from core import about, i18n
from modules import power
from modules.clearcut import denoise

ROOT = Path(base.__file__).resolve().parents[1]
APP = ROOT / "AutoSuite"
DOC = (ROOT / "TERCEROS.md").read_text(encoding="utf-8")
LISTA = " ".join(p[0] for p in about.PARTS).lower()


class Legal(unittest.TestCase):
    def test_license(self):
        s = (ROOT / "LICENSE").read_text(encoding="utf-8")
        self.assertTrue(s.startswith("MIT License"))
        self.assertIn(f"Copyright (c) {about.YEAR} {about.AUTHOR} ({about.SITE})", s)
        self.assertIn(f"[qhero.net]({about.SITE})", DOC)

    def test_packages(self):
        nombres = set()
        for f in (APP / "requirements").glob("*.txt"):
            nombres |= {m.lower() for m in re.findall(r"^([\w.-]+)(?:\[[^\]]*\])?==", f.read_text(encoding="utf-8"), re.M)}
        self.assertGreater(len(nombres), 30)
        palabras = set(re.findall(r"[\w.-]+", DOC.lower()))
        self.assertEqual(sorted(nombres - palabras), [], "paquetes sin acreditar en TERCEROS.md")

    def test_models(self):
        for clave, (repo, _, _, lic) in power.MODELS.items():
            fila = next((x for x in DOC.splitlines() if repo in x), "")
            self.assertIn(lic, fila, f"{clave}: falta {repo} con licencia {lic} en TERCEROS.md")

    def test_shipped_files(self):
        letras = (APP / "assets/fonts/LICENSE-OFL.txt").read_text(encoding="utf-8").lower()
        archivos = list((APP / "assets/fonts").glob("*.ttf"))
        self.assertIn(f"{len(archivos)} archivos de letra", DOC)
        for f in archivos:
            self.assertIn(f"- {re.sub('-.*', '', f.stem).lower()}:", letras, f.name)
        self.assertTrue((APP / "assets/linux/LICENCIA-xcb-util-cursor.txt").exists())
        raros = [str(f.relative_to(APP)) for f in APP.joinpath("assets").rglob("*") if f.is_file() and "icons8" in f.name.lower()]
        self.assertEqual(raros, [])

    def test_about(self):
        for n, que, lic, url in about.PARTS:
            self.assertTrue(n and que and lic and url.startswith("https://"), n)
        for x in ("pyside6", "pyav", "ffmpeg", "numpy", "pillow", "soundfile", "sounddevice", "certifi", "uv", "deepfilternet",
                  "onnx runtime", "cudnn", "whisper", "modnet", "birefnet", "demucs", "real-esrgan", "libxcb-cursor"):
            self.assertIn(x, LISTA)

    def test_repo_name(self):
        """El repositorio se llama «clearcut», en minúscula: las insignias y las órdenes de instalar no pueden depender de una redirección."""
        self.assertEqual(about.REPO, "https://github.com/qhero256/clearcut")
        for que in ("README*", "SECURITY*", "*install.*", "scripts/*.*", "docs/CHANGELOG.md"):
            for f in ROOT.glob(que):
                for m in re.findall(r"qhero256/(clearcut)\b", f.read_text(encoding="utf-8"), re.I):
                    self.assertEqual(m, "clearcut", f.name)

    def test_downloads_are_checked(self):
        """Todo lo que se baja va por https, de una versión fija y con su suma."""
        for clave, (_, rev, archivos, _) in power.MODELS.items():
            self.assertRegex(rev, r"^[0-9a-f]{40}$", clave)
            for _, tam, suma in archivos:
                self.assertRegex(suma, r"^[0-9a-f]{64}$", clave)
                self.assertGreater(tam, 0)
        for f in (APP / "requirements").glob("*.txt"):
            for bloque in re.split(r"\n(?=[\w])", f.read_text(encoding="utf-8")):
                if re.match(r"[\w.-]+(\[[^\]]*\])?==", bloque):
                    self.assertIn("--hash=sha256:", bloque, f"{f.name}: {bloque[:40]}")
        self.assertNotIn("http://", Path(denoise.__file__).read_text(encoding="utf-8"))

    def test_what_is_announced_is_true(self):
        """Los números de los README y del historial son los de verdad («Ninguna» no cuenta)."""
        from studio import fx, looks, presets
        hay = (("transiciones", "transitions", fx.TRANSITIONS), ("animaciones", "in/out animations", fx.ANIMS),
               ("en bucle", "loops", fx.LOOPS), ("filtros", "color filters", looks.FILTERS), ("efectos,", "effects,", looks.EFFECTS),
               ("estilos de texto", "text styles", presets.TEXTS), ("efectos de sonido", "sound effects", presets.SOUNDS))
        for f, en in (("README.md", 1), ("README.es.md", 0), ("docs/CHANGELOG.md", 0)):
            s = (ROOT / f).read_text(encoding="utf-8")
            for *que, d in hay:
                self.assertIn(f"{len([k for k in d if k])} {que[en]}", s, f)

    def test_readmes_lead_somewhere(self):
        """Los dos README enlazan la versión de ahora, y sus imágenes, archivos y secciones existen."""
        for f in ("README.md", "README.es.md", "SECURITY.md", "SECURITY.es.md"):
            s = (ROOT / f).read_text(encoding="utf-8")
            for v in re.findall(r"releases/download/v([\d.]+)/ClearCut-([\d.]+)\.zip", s):
                self.assertEqual(v, (about.VERSION, about.VERSION), f)
            anclas = {"#" + re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-") for h in re.findall(r"^#+ (.+)$", s, re.M)}
            for a in re.findall(r'(?:\]\(|src=")([^)"]+)', s):
                if a.startswith("#"):
                    self.assertIn(a, anclas, f)
                elif not a.startswith("https://"):
                    self.assertTrue((ROOT / a).exists(), f"{f}: {a}")

    def test_a_fixed_dependency_is_not_forgotten(self):
        """Un fallo ya visto y sin arreglo no molesta; el día que sale el arreglo, el control de los lunes falla y lo dice."""
        f = Path(__file__).resolve().parent.parent / "scripts" / "revisar_dependencias.py"
        spec = importlib.util.spec_from_file_location("revisar_dependencias", f)
        r = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(r)
        aviso = "GHSA-de-prueba"

        def red(hay_arreglo):
            def pide(url, datos=None):
                if "pypi.org" in url:
                    return {"info": {"version": "99.0"}}
                if url.endswith("querybatch"):
                    return {"results": [{"vulns": [{"id": aviso}]} if q["package"]["name"] == "pillow" else {} for q in datos["queries"]]}
                return {} if hay_arreglo else {"vulns": [{"id": aviso}]}
            return pide

        for arreglo in (False, True):
            dicho = io.StringIO()
            with mock.patch.object(r, "pide", red(arreglo)), mock.patch.dict(r.VISTOS, {aviso: ("motivo", "NoSaleEnElCodigo")}), \
                    contextlib.redirect_stdout(dicho):
                self.assertEqual(r.main(), arreglo)
            self.assertEqual("subir a 99.0" in dicho.getvalue(), arreglo)


if __name__ == "__main__":
    i18n.load_lang()
    unittest.main()
