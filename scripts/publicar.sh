#!/usr/bin/env bash
# Publica en GitHub la versión de AutoSuite/core/about.py:
#   bash scripts/publicar.sh --preparar   tras cambiar la versión y antes de probarla en la rama «v5»: la pone en los instaladores y los README
#   bash scripts/publicar.sh              la publica
#
# Exige estar en «main», con todo guardado y con las pruebas de GitHub en verde para ese mismo commit. Hace el paquete, escribe
# su suma en install.sh e install.ps1 y su enlace en los README, sube la etiqueta y la versión, y lo último es «main»: así las órdenes del README nunca
# apuntan a algo que todavía no existe. Al publicarse, GitHub prueba esas órdenes en los tres sistemas.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
export GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=safe.directory GIT_CONFIG_VALUE_0="$PWD"      # en NTFS la carpeta es de root
repo=qhero256/clearcut
falla() { echo "No se publica: $1" >&2; exit 1; }

v=$(sed -n 's/^VERSION = "\([0-9.]*\)"$/\1/p' AutoSuite/core/about.py)
[ -n "$v" ] || falla "no encuentro la versión en AutoSuite/core/about.py"
pon() {     # la versión y las sumas del paquete (.tar.gz y .zip) en los instaladores y los README
    sed -i "s/^VERSION=.*/VERSION=$v/; s/^SUMA=.*/SUMA=$1/" install.sh
    sed -i "s/\(\$version = '\)[^']*/\1$v/; s/\(\$suma = '\)[^']*/\1$2/" install.ps1
    sed -i "s/ClearCut [0-9.]* (ZIP)/ClearCut $v (ZIP)/; s#/v[0-9.]*/ClearCut-[0-9.]*\.zip#/v$v/ClearCut-$v.zip#" README.md README.es.md
}
if [ "${1:-}" = --preparar ]; then
    pon PENDIENTE PENDIENTE
    echo "Versión $v puesta. Va a la rama «v5», nunca a «main»: sin las sumas, las órdenes de instalar del README no funcionan."
    exit
fi
[ "$(git branch --show-current)" = main ] || falla "hay que estar en la rama main"
[ -z "$(git status --porcelain)" ] || falla "hay cambios sin guardar"
! gh release view "v$v" -R $repo >/dev/null 2>&1 || falla "la versión $v ya existe"
grep -q "^## v$v " docs/CHANGELOG.md || falla "docs/CHANGELOG.md no cuenta la versión $v"
[ "$(gh run list -R $repo -w pruebas.yml -c "$(git rev-parse HEAD)" --json conclusion -q '.[0].conclusion')" = success ] ||
    falla "las pruebas de GitHub no están en verde para este commit"

tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
git archive --format=tar.gz --prefix=ClearCut/ -o "$tmp/ClearCut-$v.tar.gz" HEAD
git archive --format=zip --prefix=ClearCut/ -o "$tmp/ClearCut-$v.zip" HEAD
( cd "$tmp" && sha256sum ClearCut-* | tee SHA256SUMS )
suma() { sha256sum "$tmp/ClearCut-$v.$1" | cut -d' ' -f1; }
pon "$(suma tar.gz)" "$(suma zip)"
grep -q "/v$v/ClearCut-$v.zip" README.md && grep -q "/v$v/ClearCut-$v.zip" README.es.md || falla "no pude poner la versión en los README"
grep -q "SUMA=$(suma tar.gz)" install.sh && grep -q "$(suma zip)" install.ps1 || falla "no pude escribir las sumas"

{   echo "**Install · Instalar:** [English](https://github.com/$repo#-install-clearcut) · [Español](https://github.com/$repo/blob/main/README.es.md#-instalar-clearcut)"
    echo
    awk -v v="## v$v " 'index($0, v) == 1 { si = 1; next } /^## / { si = 0 } si' docs/CHANGELOG.md
} > "$tmp/notas.md"
git commit -qam "v$v: sumas del paquete publicado"
git tag "v$v"
git push -q origin "v$v"
gh release create "v$v" -R $repo --verify-tag --title "ClearCut $v" --notes-file "$tmp/notas.md" "$tmp"/ClearCut-* "$tmp/SHA256SUMS"
git push -q origin main
echo "Publicada: https://github.com/$repo/releases/tag/v$v"
