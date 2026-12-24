"""
ClearCut — punto de entrada. Una app de Qhero (https://qhero.net).

    python main.py                      abre la app
    python main.py proyecto.clearcut    la abre con ese proyecto (o con videos)

Si faltan los componentes, los instala en la carpeta de datos del usuario
(`core/setup.py`) y se relanza con ese Python: nunca toca el del sistema.
`--trabajo` lo usa la propia app para lo que tarda (`studio/worker.py`) y
`--comprobar`, los instaladores y las pruebas: prepara todo, pone el acceso
directo y termina sin abrir la ventana.
"""

import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))


def main() -> int:
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)
    if sys.platform == "win32":
        # Windows busca cada programa (ffmpeg, taskkill…) antes en la carpeta de trabajo que en las suyas. Si es la de Descargas,
        # cualquiera puede haber dejado ahí un «ffmpeg.exe»: se trabaja desde una que solo escribe el administrador.
        sys.argv[1:] = [os.path.abspath(a) if os.path.exists(a) else a for a in sys.argv[1:]]
        os.chdir(os.environ["SystemRoot"])
    if len(sys.argv) == 3 and sys.argv[1] == "--trabajo":
        from studio.worker import main as trabajo
        return trabajo(sys.argv[2])
    from core import setup
    if not setup.ready():
        return setup.relaunch(sys.argv[1:])
    if sys.argv[1:] == ["--comprobar"]:
        import studio.app           # noqa: F401 — que cargue entera, con Qt y PyAV
        from core import about, shortcut
        shortcut.create()           # con los paquetes ya puestos por otra copia, nadie más lo haría
        print(f"ClearCut {about.VERSION} · bien")
        return 0
    from core import screen
    if falta := screen.missing():
        return setup.no_screen(falta)
    try:
        from studio.app import run
    except (ImportError, OSError) as e:
        return setup.damaged(e, sys.argv[1:])
    return run(sys.argv[1:])


if __name__ == "__main__":
    sys.exit(main())
