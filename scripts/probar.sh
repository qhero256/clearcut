#!/usr/bin/env bash
# Pasa todas las pruebas con el Python de ClearCut, de dos en dos y con prioridad baja.
#   scripts/probar.sh              todas
#   scripts/probar.sh model render solo tests/test_model.py y tests/test_render.py
#   scripts/probar.sh --ffmpeg-propio [...]  con el ffmpeg que trae la app (el que usan Windows y Mac), no el del sistema
# No toca los ajustes ni los proyectos de nadie: todo va a una carpeta temporal en la RAM.
set -uo pipefail
raiz="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
py="${CLEARCUT_PYTHON:-${XDG_DATA_HOME:-$HOME/.local/share}/ClearCut/venv/bin/python}"
[ -x "$py" ] || { echo "Falta el entorno de ClearCut ($py): abre la app una vez con ClearCut.sh." >&2; exit 2; }
tmp="$(mktemp -d -p "$([ -d /dev/shm ] && echo /dev/shm || echo "${TMPDIR:-/tmp}")" cc-pruebas-XXXX)"
trap 'rm -rf "$tmp"' EXIT
export TMPDIR="$tmp" PYTHONDONTWRITEBYTECODE=1 PYTHONWARNINGS=ignore QT_QPA_PLATFORM=offscreen QT_LOGGING_RULES='*.warning=false'

if [ "${1:-}" = --ffmpeg-propio ]; then
    shift; mkdir "$tmp/ff"
    ln -s "$("$py" -c 'import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())')" "$tmp/ff/ffmpeg"
    export PATH="$tmp/ff:$PATH"; ffmpeg -version | head -1 | cut -c1-40
fi

una() {
    local n; n="$(basename "$1" .py)"
    if timeout 300 nice -n10 "$2" "$1" >"$TMPDIR/$n.txt" 2>&1; then
        echo "bien   $n · $(grep -Eo '^Ran .*' "$TMPDIR/$n.txt" | tail -1)"
    else
        echo "FALLA  $n"; grep -vE 'inotify_add_watch|This plugin does not' "$TMPDIR/$n.txt" | tail -40 | cut -c1-400; return 1
    fi
}
export -f una
if [ $# -gt 0 ]; then archivos=("${@/#/$raiz/tests/test_}"); archivos=("${archivos[@]/%/.py}"); else archivos=("$raiz"/tests/test_*.py); fi
mal=0
printf '%s\0' "${archivos[@]}" | xargs -0 -P 2 -I{} bash -c 'una "$1" "$2"' _ {} "$py" || mal=1
[ $mal = 0 ] && ( cd "$raiz" && "$py" tools/i18n_check.py | tail -1 ) || mal=1
[ $mal = 0 ] && echo "TODO BIEN" || echo "HAY FALLOS"
exit $mal
