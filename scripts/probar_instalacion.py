#!/usr/bin/env python3
"""Instala ClearCut con la orden del README en una carpeta personal de mentira, lo usa, lo quita y mira que no quede NADA.

    python scripts/probar_instalacion.py                 lo que hay en el último commit
    python scripts/probar_instalacion.py --arbol ÁRBOL   otro árbol de git (p. ej. el de «git write-tree»)
    python scripts/probar_instalacion.py --publicada     la versión publicada, con las órdenes de internet

Linux, macOS y Windows. Solo usa la biblioteca estándar. Todo pasa dentro de una carpeta temporal: ni la carpeta personal de
verdad ni un ClearCut ya instalado se tocan. Baja unos 300 MB y ocupa unos 900 mientras dura. Con CC_PANTALLA=1 las ventanas
son de verdad; si no, se abren sin pantalla.
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
WIN, MAC = sys.platform == "win32", sys.platform == "darwin"
WEB = "https://raw.githubusercontent.com/qhero256/clearcut/main/"
PS = r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"
VIDEO = '{"mío": "esto es un proyecto de la persona"}'

# Dentro del ClearCut instalado: abre la ventana de verdad y pulsa «Desinstalar» (la pregunta se contesta sola).
DESDE_LA_APP = """
import sys
sys.path.insert(0, sys.argv[1])
from core import screen
screen.missing()
from PySide6.QtCore import QTimer
from studio import app, forms
forms.ask = lambda *a, **k: True
begin = app.Window.begin
def abre(self, args):
    begin(self, args)
    QTimer.singleShot(1500, self._erase)
app.Window.begin = abre
sys.exit(app.run([]))
"""


def di(s):
    print(f"── {s}", flush=True)


def exige(cond, s):
    if not cond:
        sys.exit(f"\nFALLA: {s}")


def registro() -> str:
    """Lo que un Python instalado suele dejar en Windows: su ficha en el registro y su carpeta en el PATH."""
    return "".join(subprocess.run(["reg", "query", c, "/s"], capture_output=True, text=True, errors="replace").stdout
                   for c in (r"HKCU\Software\Python", r"HKCU\Environment")) if WIN else ""


def espera_la_publicada():
    """GitHub sirve copias de hasta 5 minutos: espera a que las órdenes de internet sean ya las de esta carpeta."""
    fin = time.time() + 600
    for f in ("install.sh", "install.ps1", "uninstall.sh", "uninstall.ps1"):
        while True:
            try:
                with urllib.request.urlopen(WEB + f, timeout=30) as r:
                    if r.read().split() == (RAIZ / f).read_bytes().split():
                        break
            except OSError:
                pass
            exige(time.time() < fin, f"{WEB}{f} no es como el de esta carpeta")
            time.sleep(15)


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--arbol", default="HEAD")
    a.add_argument("--publicada", action="store_true")
    a = a.parse_args()

    base = Path(tempfile.mkdtemp(prefix="cc-instalar-")).resolve()
    casa, tmp = base / "Casa de Ñandú (1)", base / "tmp"
    local, roaming = casa / "AppData/Local", casa / "AppData/Roaming"
    de_serie = ((local, roaming / "Microsoft/Windows/Start Menu/Programs") if WIN else (casa / "Library/Application Support",) if MAC
                else (casa / ".local/share", casa / ".config"))
    for d in (casa / "Videos", tmp, *de_serie):
        d.mkdir(parents=True)
    (casa / "Videos" / "mi video.clearcut").write_text(VIDEO, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLEARCUT", "XDG_", "PYTHON", "CC_")) or k == "CC_PANTALLA"}
    env.update(HOME=str(casa), TMPDIR=str(tmp), QT_LOGGING_RULES="*.warning=false")
    if not env.get("CC_PANTALLA"):
        env["QT_QPA_PLATFORM"] = "offscreen"
    if WIN:
        env.update(USERPROFILE=str(casa), LOCALAPPDATA=str(local), APPDATA=str(roaming), TEMP=str(tmp), TMP=str(tmp))
        datos, ajustes = local / "ClearCut", roaming / "ClearCut"
        acceso, py = roaming / "Microsoft/Windows/Start Menu/Programs/ClearCut.lnk", datos / "venv/Scripts/python.exe"
    elif MAC:
        datos = ajustes = casa / "Library/Application Support/ClearCut"
        acceso, py = casa / "Applications/ClearCut.app", datos / "venv/bin/python"
    else:
        datos, ajustes = casa / ".local/share/ClearCut", casa / ".config/ClearCut"
        acceso, py = casa / ".local/share/applications/clearcut.desktop", datos / "venv/bin/python"
    programa = datos / "app/AutoSuite"

    def orden(que):
        """La orden del README, o el mismo guion de esta carpeta. Devuelve el código de salida."""
        f = f"{que}.{'ps1' if WIN else 'sh'}"
        if WIN:
            cmd = [PS, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                   *(["-Command", f"irm {WEB}{f} | iex"] if a.publicada else ["-File", str(RAIZ / f)])]
        else:
            cmd = ["sh", "-c", f"curl -fsSL {WEB}{f} | sh"] if a.publicada else ["sh", str(RAIZ / f)]
        return subprocess.run(cmd, env=env, stdin=subprocess.DEVNULL, timeout=900).returncode

    mudo = a.publicada and WIN      # pegada en PowerShell, la orden no puede dar código de salida: cerraría la ventana de la persona

    def cierra():
        """Bajado de internet, el instalador de Windows deja la app abierta."""
        if mudo:
            time.sleep(15)
            subprocess.run([PS, "-NoProfile", "-Command", "Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -and "
                            "$_.ExecutablePath.StartsWith($env:LOCALAPPDATA) -and $_.Name -like 'python*' } | ForEach-Object { "
                            "Stop-Process -Force -Id $_.ProcessId }"], env=env, check=True)
            time.sleep(2)

    def hay():
        """Todo lo que hay ahora en la carpeta personal, sin las cachés que el propio sistema crea para cualquier programa."""
        todo = {str(p.relative_to(casa)).replace("\\", "/") for p in casa.rglob("*")}
        ajeno = ("AppData/Local/Microsoft", "AppData/Roaming/Microsoft", ".cache/fontconfig", "Library/Caches/com.apple",
                 ".rustup")      # el Rust de las máquinas de GitHub, cuando pip le pregunta su versión
        return {p for p in todo if "clearcut" in p.lower() or p not in (".cache", "AppData/Local", "Library/Caches") and not p.startswith(ajeno)}

    def limpio(de_mas=()):
        fin = time.time() + 60
        while time.time() < fin and hay() - antes - set(de_mas):    # «desde la app» se borra solo, con la app ya cerrada
            time.sleep(1)
        exige(not (r := sorted(hay() - antes - set(de_mas))), f"quedan restos: {r[:12]}")
        exige(antes <= hay(), f"falta algo que era de la persona: {sorted(antes - hay())}")
        exige((casa / "Videos" / "mi video.clearcut").read_text(encoding="utf-8") == VIDEO, "se tocó un proyecto")
        time.sleep(2)
        exige(not (r := [p.name for p in tmp.iterdir() if "clearcut" in p.name.lower()]), f"quedan temporales: {r}")
        exige(registro() == reg, "cambió el registro de Windows")
        exige("prueba-instalacion" not in claves(), "queda una clave de IA en el llavero")

    def abre():
        """La app de verdad. En Linux y Mac, con su lanzador."""
        p = subprocess.Popen([str(py), str(programa / "main.py")] if WIN else ["bash", str(datos / "app/ClearCut.sh")], env=env,
                             stdin=subprocess.DEVNULL)
        fin = time.time() + 60
        while time.time() < fin and p.poll() is None and not (ajustes / "abierto.lock").exists():
            time.sleep(.5)
        time.sleep(5)
        exige(p.poll() is None, f"la app se cerró sola (código {p.returncode})")
        return p

    def idioma():
        """Se abre en el idioma del equipo. En Linux se cambia aquí; Windows y Mac, tal como están en GitHub (en inglés), y el Mac también en portugués."""
        def exige_que(sale, **mas):
            e = {k: v for k, v in env.items() if k not in ("LC_ALL", "LC_MESSAGES", "LANGUAGE")} | mas
            r = subprocess.run([str(py), "-c", "import sys; sys.path.insert(0, sys.argv[1]); from core import i18n; print(i18n.system_lang())",
                                str(programa)], env=e, stdin=subprocess.DEVNULL, capture_output=True, text=True).stdout.strip()
            exige(r == sale, f"el idioma del equipo es «{sale}» y la app entiende «{r}»")
        if not (WIN or MAC):
            for lang, sale in (("pt_BR.UTF-8", "pt"), ("es_CO.UTF-8", "es"), ("ko_KR.UTF-8", "en")):
                exige_que(sale, LANG=lang)
        elif os.environ.get("GITHUB_ACTIONS"):
            suya = {"HOME": os.environ.get("HOME", "")}         # el idioma es de la persona, no de la carpeta de mentira
            exige_que("en", **suya)
            if MAC:
                subprocess.run(["defaults", "write", "-g", "AppleLanguages", "-array", "ca-ES", "pt-BR", "en-US"], check=True)
                exige_que("pt", **suya)
                subprocess.run(["defaults", "write", "-g", "AppleLanguages", "-array", "en-US"], check=True)

    def clave():
        """Una clave de IA en el llavero de verdad. Solo en Windows: el de Mac y Linux depende de la carpeta personal, aquí de mentira."""
        if WIN:
            r = subprocess.run([str(py), "-c", "import sys; sys.path.insert(0, sys.argv[1]); from core import vault; "
                                "sys.exit(not vault.save('prueba-instalacion', 'no-es-una-clave'))", str(programa)], env=env, stdin=subprocess.DEVNULL)
            exige(r.returncode == 0 and "prueba-instalacion" in claves(), "no se guardó la clave en el llavero")

    def claves():
        return subprocess.run(["cmdkey", "/list"], capture_output=True, text=True, errors="replace").stdout if WIN else ""

    try:
        antes, reg = hay(), registro()
        if a.publicada:
            espera_la_publicada()
        else:
            paquete = base / ("c.zip" if WIN else "c.tar.gz")
            subprocess.run(["git", "-c", "safe.directory=*", "archive", f"--format={'zip' if WIN else 'tar.gz'}", "--prefix=ClearCut/",
                            "-o", str(paquete), a.arbol], cwd=RAIZ, check=True)
            env["CLEARCUT_SOURCE"] = str(paquete)
            di(f"paquete de {paquete.stat().st_size / 1e6:.1f} MB")

        di("quitar sin haber instalado")
        exige(orden("uninstall") == 0, "quitar sin haber nada tiene que acabar bien")
        limpio()

        di("instalar")
        exige(orden("install") == 0, "la instalación")
        for p in (acceso, py, programa / "main.py"):
            exige(p.exists(), f"no está {p}")

        cierra()
        di("el idioma del equipo")
        idioma()

        di("abrir; con la app abierta no se deja quitar ni actualizar")
        p = abre()
        viejo = programa / "viejo.txt"
        viejo.write_text("de la versión anterior", encoding="utf-8")
        exige((orden("uninstall") != 0 or mudo) and viejo.exists() and py.exists(), "se quitó con la app abierta")
        exige((orden("install") != 0 or mudo) and viejo.exists(), "se actualizó con la app abierta")
        p.kill()
        p.wait()
        time.sleep(1)
        exige((ajustes / "settings.json").exists(), "la app no guardó sus ajustes donde se esperaba")

        di("instalar encima (poner al día)")
        exige(orden("install") == 0, "la actualización")
        cierra()
        exige(programa.exists() and not viejo.exists() and not (datos / "app.vieja").exists(), "quedó algo de la versión anterior")
        exige((ajustes / "settings.json").exists(), "la actualización perdió los ajustes")

        # Una copia con enlaces duros (no ocupa) para poder quitarlo dos veces sin bajarlo todo otra vez.
        copia = base / "copia"
        shutil.copytree(datos, copia, symlinks=True, copy_function=os.link)

        di("quitar con la orden, con un video sin guardar")
        (ajustes / "recuperar.clearcut").write_text(VIDEO, encoding="utf-8")
        clave()
        exige(orden("uninstall") == 0, "quitar")
        limpio(["ClearCut-sin-guardar-1.clearcut"])
        rescate = casa / "ClearCut-sin-guardar-1.clearcut"
        exige(rescate.read_text(encoding="utf-8") == VIDEO, "se perdió el video sin guardar")
        rescate.unlink()

        di("quitar desde la app")
        datos.parent.mkdir(parents=True, exist_ok=True)
        os.replace(copia, datos)
        if ajustes == datos:
            (datos / "recuperar.clearcut").unlink(missing_ok=True)
        exige(subprocess.run([str(py), str(programa / "main.py"), "--comprobar"], env=env, stdin=subprocess.DEVNULL).returncode == 0, "--comprobar")
        exige(acceso.exists(), "no se repuso el acceso directo")
        clave()
        r = subprocess.run([str(py), "-c", DESDE_LA_APP, str(programa)], env=env, stdin=subprocess.DEVNULL, timeout=120)
        exige(r.returncode == 0, f"la app acabó con código {r.returncode}")
        limpio()
        print("\nTODO BIEN: se instala, abre, se actualiza y se quita sin dejar nada.")
    finally:
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
