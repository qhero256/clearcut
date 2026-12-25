"""
Comprobador de traducción.  Uso:  python tools/i18n_check.py [--list] [--sobran]
Hace falta el Python del programa: ~/.local/share/ClearCut/venv/bin/python

Recoge todo el texto que ve el usuario y dice qué falta y qué sobra en cada `core/lang/<idioma>.json`:
  1. `t("…")`, los campos de los formularios y las tarjetas de ajustes (leyendo el código).
  2. Las tablas de datos: filtros, efectos, animaciones, plantillas, ayuda, licencias…
  3. Los avisos y errores de los motores. Los que llevan datos dentro («Exportando… 40 %») se
     guardan con `{}` en cada hueco, y los traduce `core.i18n.tp`.
`tests/test_languages.py` hace la prueba contraria: abre la app en cada idioma y busca español en pantalla.
"""
import ast
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent / "AutoSuite"
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True
found: dict[str, set[str]] = {}

FIELDS = {"num": (1, 7), "yes": (1, 3), "pick": (1, 4), "seg": (1, 4), "text": (1, 3), "file": (1, 3), "color": (1,)}
AVISOS = {"progress", "prog", "report", "p", "say", "_tell", "avisa", "RuntimeError", "ValueError", "BadKey", "Unread", "_fail"}


def add(s, donde):
    if isinstance(s, str) and re.search(r"[A-Za-zÁÉÍÓÚÑáéíóúñ]{2}", s):
        found.setdefault(s, set()).add(donde)


def literal(n):
    """Textos fijos de una expresión: «a», «a» if x else «b», y las f"…" con {} en los huecos."""
    if isinstance(n, ast.Constant):
        yield n.value
    elif isinstance(n, ast.IfExp):
        yield from literal(n.body)
        yield from literal(n.orelse)
    elif isinstance(n, ast.JoinedStr):
        yield "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in n.values)
    elif isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add):
        a, b = list(literal(n.left)), list(literal(n.right))
        yield (a[0] if a else "{}") + (b[0] if b else "{}")


def code():
    for f in [ROOT / "main.py", *(ROOT / "studio").glob("*.py"), *(ROOT / "core").glob("*.py"), *(ROOT / "modules").rglob("*.py")]:
        if f.name == "i18n.py":
            continue
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if not isinstance(n, ast.Call):
                continue
            fn = n.func.id if isinstance(n.func, ast.Name) else getattr(n.func, "attr", "")
            kw = {k.arg: k.value for k in n.keywords}
            que = []
            if fn in ("t", "card", "every") or fn in AVISOS and n.args and (fn != "p" or len(n.args) == 2):
                que = n.args[:1]
            elif f.parent.name == "studio" and fn in FIELDS and isinstance(n.func, ast.Name):
                que = [n.args[i] for i in FIELDS[fn] if i < len(n.args)] + [kw[k] for k in ("hint",) if k in kw]
            elif f.parent.name == "studio" and fn == "group" and isinstance(n.func, ast.Name):
                que = n.args[:1] + [kw[k] for k in ("desc",) if k in kw]
            if f.parent.name == "studio" and fn in ("pick", "seg", "Combo", "Segment"):
                op = n.args[:1] if fn[0].isupper() else n.args[3:4]
                que = [*que, *(v for a in op for d in ast.walk(a) if isinstance(d, ast.Dict) for v in d.values)]
            for q in que:
                for s in literal(q):
                    if isinstance(s, str) and s.replace("{}", "").strip(" .:\n"):
                        add(s, f.name)


def tables():
    from core import about, performance
    from modules import power
    from modules.clearcut.config import PRESETS
    from modules.power import subs
    from studio import (app, assistant, compositor, dialogs, fx, home, inspector, library, looks, plan, presets, render, tasks, tools)

    def cols(nombre, filas, *idx):
        for x in filas:
            for i in idx:
                add(x[i], nombre)
    for nombre, d in (("FILTERS", looks.FILTERS), ("EFFECTS", looks.EFFECTS), ("SHAPES", compositor.SHAPES), ("LANGS", subs.LANGS),
                      ("EASE_NAMES", inspector.EASE_NAMES), ("CURVES", tools.CURVES), ("QUALITY", tools.QUALITY), ("SIZES", tools.SIZES),
                      ("HEIGHTS", dialogs.HEIGHTS), ("FPS", dialogs.FPS), ("QUALITIES", dialogs.QUALITIES), ("LOUD", dialogs.LOUD),
                      ("SPEEDS", dialogs.SPEEDS), *(("TABS", v) for v in inspector.TABS.values()), ("PRESETS", {k: k for k in PRESETS})):
        for v in d.values():
            add(v, nombre)
    cols("ANIMS", fx.ANIMS.values(), 0)
    cols("LOOPS", fx.LOOPS.values(), 0)
    cols("TRANSITIONS", fx.TRANSITIONS.values(), 0, 2)
    cols("BLENDS", compositor.BLENDS.values(), 0)
    cols("FORMATS", render.FORMATS.values(), 0, 2)
    cols("TEXTS", presets.TEXTS.values(), 0, 1)
    cols("SUBS", presets.SUBS.values(), 0)
    cols("SOUNDS", presets.SOUNDS.values(), 0)
    cols("library.PAGES", library.PAGES.values(), 0)
    cols("app.PAGES", app.PAGES, 2)
    cols("START", home.START, 2, 3)
    cols("USES", dialogs.USES.values(), 1, 2)
    cols("LEVELS", performance.LEVELS.values(), 0, 1)
    cols("PARTS", about.PARTS, 1, 2)
    for nombre in ("LEGAL", "PRIVACY", "KEYS", "HOW"):
        cols(nombre, getattr(dialogs, nombre), 0, 1)
    for grupo, filas in tasks.CARDS:
        add(grupo, "CARDS")
        cols("CARDS", filas, 2, 3)
    cols("PROPS", plan.PROPS.values(), 0)
    for d in (*plan.CHOICES.values(), plan.GROUPS, plan.HELPERS):
        for v in d.values():
            add(v, "plan")
    for par in assistant.IDEAS.items():
        cols("IDEAS", [par], 0, 1)
    for d in power.QUALITY.values():
        cols("power.QUALITY", d.values(), 0)
    for _k, _on, nom, desc, campos, _off in tools.CHAIN:
        add(nom, "CHAIN")
        add(desc, "CHAIN")
        cols("CHAIN", campos, 1, 7)
    for c in tools.TOOLS:
        for a in ("title", "desc", "go", "test"):
            add(getattr(c, a, ""), "TOOLS")


def collect() -> dict:
    code()
    tables()
    return found


def huecos(s: str) -> list:
    """Los `{}` de un texto. Una traducción puede cambiarlos de orden poniéndoles número: `{1} de {0}`."""
    return sorted(re.sub(r"\{\d\}", "{}", x) for x in re.findall(r"\{\w*\}", s))


if __name__ == "__main__":
    from core import i18n
    todo, total, mal = collect(), {"FALTAN": 0, "SOBRAN": 0}, False
    for cod in i18n.LANGUAGES:
        if cod == "es":
            continue
        D = i18n.words(cod)
        faltan, sobran = [k for k in todo if k not in D], [k for k in D if k not in todo]
        # Los huecos tienen que ser los mismos en los dos idiomas: si no, `format` falla delante del usuario.
        rotas = [k for k, v in D.items() if huecos(k) != huecos(v)]
        vacias = [k for k, v in D.items() if not v.strip()]
        # «No se pudo abrir: » + nombre: sin el espacio del final salen pegados. En japonés y chino, «：» ya lo lleva dentro.
        pegadas = [k for k, v in D.items() if (k[0] == " ") != (v[:1] == " ") or (k[-1] == " ") != (v[-1:] == " ") and v[-1:] != "："]
        total["FALTAN"] += len(faltan)
        total["SOBRAN"] += len(sobran)
        mal |= bool(faltan or sobran or rotas or vacias or pegadas)
        print(f"{cod:<4} textos={len(D)} faltan={len(faltan)} sobran={len(sobran)} huecos_rotos={len(rotas)} vacias={len(vacias)} pegadas={len(pegadas)}")
        for k in pegadas:
            print("  falta o sobra un espacio en la punta:", repr(k), "→", repr(D[k]))
        for k in rotas:
            print("  hueco distinto:", repr(k), "→", repr(D[k]))
        if "--list" in sys.argv:
            print("\n".join(f"  falta {', '.join(sorted(todo[k])):<24} {k!r}" for k in faltan))
        if "--sobran" in sys.argv:
            print("\n".join(f"  sobra {k!r}" for k in sobran))
    print(f"textos={len(todo)} idiomas={len(i18n.LANGUAGES)} FALTAN={total['FALTAN']} SOBRAN={total['SOBRAN']}")
    sys.exit(mal)
