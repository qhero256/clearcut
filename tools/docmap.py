#!/usr/bin/env python3
"""
Genera `docs/MAP.md`: el mapa de «qué archivo hace qué».

Se saca solo del código (primera línea del docstring de cada módulo), así que
actualizar el mapa nunca es trabajo manual ni se queda desfasado: se ejecuta
   python tools/docmap.py
y listo. Si un archivo aparece sin descripción, es que le falta el docstring.

Existe para que un agente que entre nuevo sepa dónde mirar sin tener que leer
(ni pagar) media base de código.
"""

import ast
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SKIP = {".venv", "__pycache__", ".git", "Temp", ".tools"}

GROUPS = [
    ("Arranque", ["AutoSuite/main.py", "ClearCut.sh", "ClearCut.bat",
                  "ClearCut.command"]),
    ("Interfaz y editor (studio/)", ["AutoSuite/studio"]),
    ("Motores (modules/)", ["AutoSuite/modules"]),
    ("Núcleo (core/)", ["AutoSuite/core", "AutoSuite/core/preparar.ps1"]),
    ("Pruebas (tests/)", ["tests"]),
    ("Herramientas (tools/ y scripts/)", ["tools", "scripts", "scripts/probar.sh", "scripts/actualizar-herramientas.sh"]),
]


def summary(path: pathlib.Path) -> str:
    """Primera frase del docstring del módulo, o del primer comentario."""
    try:
        text = path.read_text(encoding="utf-8")
    except Exception:
        return ""
    if path.suffix == ".py":
        try:
            doc = ast.get_docstring(ast.parse(text))
        except SyntaxError:
            doc = None
        if doc:
            first = doc.strip().splitlines()[0].strip()
            # Los docstrings de una línea suelen ser "Módulo — qué hace."
            return first.rstrip(".") if first else ""
        return ""
    for line in text.splitlines():
        s = line.strip()
        # Los .sh/.command comentan con # y los .bat con rem
        if s.lower().startswith("rem ") and len(s) > 6:
            return s[4:].strip().rstrip(".")
        if s.startswith("#") and len(s) > 3 and not s.startswith(("#!", "# shellcheck")):
            return s.lstrip("# ").rstrip(".")
    return ""


def collect(spec: str) -> list[tuple[str, int, str]]:
    p = ROOT / spec
    files = []
    if p.is_dir():
        for f in sorted(p.rglob("*.py")):
            if any(part in SKIP for part in f.parts):
                continue
            if f.name == "__init__.py" and f.stat().st_size == 0:
                continue
            files.append(f)
    elif p.exists():
        files.append(p)
    out = []
    for f in files:
        rel = f.relative_to(ROOT).as_posix()
        n = len(f.read_text(encoding="utf-8", errors="replace").splitlines())
        out.append((rel, n, summary(f)))
    return out


def main() -> int:
    rows = []
    total = 0
    for title, specs in GROUPS:
        group = []
        for spec in specs:
            group.extend(collect(spec))
        if not group:
            continue
        rows.append((title, group))
        total += sum(n for _r, n, _s in group)

    lines = [
        "# Mapa del proyecto",
        "",
        "<!-- GENERADO por tools/docmap.py — no editar a mano. -->",
        "",
        f"{sum(len(g) for _t, g in rows)} archivos · {total} líneas de código.",
        "",
        "Para saber dónde tocar algo sin leerse el repo entero.",
        "",
    ]
    for title, group in rows:
        lines += [f"## {title}", "", "| Archivo | Líneas | Qué hace |",
                  "|---------|-------:|----------|"]
        for rel, n, desc in group:
            lines.append(f"| `{rel}` | {n} | {desc or '—'} |")
        lines.append("")

    out = ROOT / "docs" / "MAP.md"
    out.parent.mkdir(exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8")
    missing = [r for _t, g in rows for r, _n, d in g if not d]
    print(f"docs/MAP.md actualizado: {sum(len(g) for _t, g in rows)} archivos, "
          f"{total} líneas")
    if missing:
        print("Sin docstring (añádeselo):")
        for m in missing:
            print("  -", m)
    return 0


if __name__ == "__main__":
    sys.exit(main())
