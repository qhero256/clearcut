#!/usr/bin/env python3
"""
¿Algún paquete de ClearCut tiene un fallo de seguridad conocido? Pregunta a OSV (osv.dev).

    python3 scripts/revisar_dependencias.py

Sale con 1 si hay alguno sin revisar. Al cerrar cada versión, y de vez en cuando.
"""

import json
import re
import sys
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
# Revisados: no afectan a ClearCut o aún no tienen arreglo. {aviso: (motivo, palabra que NO puede salir en el código)}
VISTOS = {
    "GHSA-rr9w-vmjp-9cg9": ("Pillow ≤ 13.0.0, sin versión arreglada el 2026-12-22: solo afecta a ImageMath", "ImageMath"),
}

pares = sorted({m for f in (RAIZ / "AutoSuite/requirements").glob("*.txt")
                for m in re.findall(r"^([\w.-]+)==([^\s;\\]+)", f.read_text(encoding="utf-8"), re.M)})
codigo = "\n".join(f.read_text(encoding="utf-8") for d in ("core", "modules", "studio")
                   for f in (RAIZ / "AutoSuite" / d).rglob("*.py"))
r = urllib.request.Request("https://api.osv.dev/v1/querybatch", json.dumps({"queries": [
    {"package": {"name": n, "ecosystem": "PyPI"}, "version": v} for n, v in pares]}).encode(),
    {"Content-Type": "application/json"})
mal = 0
for (n, v), x in zip(pares, json.load(urllib.request.urlopen(r, timeout=60))["results"]):
    for a in x.get("vulns", ()):
        motivo, palabra = VISTOS.get(a["id"], ("SIN REVISAR", ""))
        grave = not palabra or palabra in codigo
        mal += grave
        print(f"{'MAL ' if grave else 'visto'} {n} {v} · https://osv.dev/{a['id']} · {motivo}")
print(f"{len(pares)} paquetes, {mal} avisos por resolver")
sys.exit(bool(mal))
