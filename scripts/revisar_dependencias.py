#!/usr/bin/env python3
"""
¿Algún paquete de ClearCut tiene un fallo de seguridad conocido? Pregunta a OSV (osv.dev).

    python3 scripts/revisar_dependencias.py

Sale con 1 si hay alguno sin revisar, o si uno ya revisado tiene por fin una versión arreglada. GitHub lo pasa en cada cambio y cada lunes.
"""

import json
import re
import sys
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
# Revisados: no afectan a ClearCut y no tenían arreglo. {aviso: (motivo, palabra que NO puede salir en el código)}
VISTOS = {
    "GHSA-rr9w-vmjp-9cg9": ("solo afecta a ImageMath, que ni ClearCut ni el propio Pillow 13 usan; sin arreglo el 2026-12-24", "ImageMath"),
}


def pide(url, datos=None):
    r = urllib.request.Request(url, datos and json.dumps(datos).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=60) as f:
        return json.load(f)


def arreglado(nombre, aviso):
    """La última versión del paquete si ya no tiene ese fallo; si lo tiene, nada."""
    v = pide(f"https://pypi.org/pypi/{nombre}/json")["info"]["version"]
    x = pide("https://api.osv.dev/v1/query", {"package": {"name": nombre, "ecosystem": "PyPI"}, "version": v})
    return "" if aviso in {a["id"] for a in x.get("vulns", ())} else v


def main():
    pares = sorted({m for f in (RAIZ / "AutoSuite/requirements").glob("*.txt")
                    for m in re.findall(r"^([\w.-]+)==([^\s;\\]+)", f.read_text(encoding="utf-8"), re.M)})
    codigo = "\n".join(f.read_text(encoding="utf-8") for d in ("core", "modules", "studio")
                       for f in (RAIZ / "AutoSuite" / d).rglob("*.py"))
    r = pide("https://api.osv.dev/v1/querybatch", {"queries": [
        {"package": {"name": n, "ecosystem": "PyPI"}, "version": v} for n, v in pares]})
    mal = 0
    for (n, v), x in zip(pares, r["results"]):
        for a in x.get("vulns", ()):
            motivo, palabra = VISTOS.get(a["id"], ("SIN REVISAR", ""))
            grave = not palabra or palabra in codigo
            if not grave and (nueva := arreglado(n, a["id"])):
                grave, motivo = True, f"YA HAY ARREGLO: subir a {nueva} (requirements/*.in y scripts/fijar_versiones.py) y quitarlo de VISTOS"
            mal += grave
            print(f"{'MAL ' if grave else 'visto'} {n} {v} · https://osv.dev/{a['id']} · {motivo}")
    print(f"{len(pares)} paquetes, {mal} avisos por resolver")
    return bool(mal)


if __name__ == "__main__":
    sys.exit(main())
