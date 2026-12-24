#!/usr/bin/env bash
# ClearCut · una app de Qhero (https://qhero.net)
# Linux: doble clic, o «bash ClearCut.sh». En Mac, abre ClearCut.command.
#
# Si el entorno está listo, abre la app. Si no, descarga uv (comprobando su suma)
# y con él un Python propio en la carpeta de datos del usuario: no toca el del
# sistema ni pide permisos. Los paquetes los instala después core/setup.py.
set -u
unset PYTHONHOME PYTHONPATH

yo=$0
while [ -L "$yo" ]; do
    a=$(readlink "$yo")
    case $a in /*) yo=$a ;; *) yo=$(dirname "$yo")/$a ;; esac
done
APP=$(cd "$(dirname "$yo")/AutoSuite" && pwd) || exit 1

UV=0.14.0
URL=https://github.com/astral-sh/uv/releases/download/$UV
if [ "$(uname -s)" = Darwin ]; then
    DATA="$HOME/Library/Application Support/ClearCut"
else
    DATA=${XDG_DATA_HOME:-$HOME/.local/share}/ClearCut
fi
DATA=${CLEARCUT_DATA:-$DATA}
PY=$DATA/venv/bin/python

idioma=${LC_ALL:-${LC_MESSAGES:-${LANG:-}}}
[ "$(uname -s)" = Darwin ] && idioma=$(defaults read -g AppleLanguages 2>/dev/null | sed -n 's/^ *"*\([a-z][a-z]\).*/\1/p' | head -1)
di() { case $idioma in ''|es*|C|C.*|POSIX) printf %s "$1" ;; *) printf %s "$2" ;; esac; }     # como core/i18n.py

avisa() {   # en español, en inglés
    set -- "$(di "$@")"
    printf '\n  ClearCut: %s\n' "$1"
    if [ "$(uname -s)" = Darwin ]; then
        osascript -e 'on run a' -e 'display notification (item 1 of a) with title "ClearCut"' -e 'end run' "$1" >/dev/null 2>&1
    elif command -v notify-send >/dev/null; then
        notify-send -i "$APP/assets/icon.png" ClearCut "$1" >/dev/null 2>&1
    fi
}

falla() {
    set -- "$(di "$@")"
    printf '\n  ClearCut: %s\n\n' "$1" >&2
    if [ "$(uname -s)" = Darwin ]; then
        osascript -e 'on run a' -e 'display alert "ClearCut" message (item 1 of a) as critical' -e 'end run' "$1" >/dev/null 2>&1
    elif command -v zenity >/dev/null; then
        zenity --error --no-markup --width=420 --title=ClearCut --text="$1" 2>/dev/null
    elif command -v kdialog >/dev/null; then
        kdialog --title ClearCut --error "$1" 2>/dev/null
    fi
    exit 1
}

baja() {    # siempre por https, también si el servidor redirige
    if command -v curl >/dev/null; then
        curl --proto '=https' --tlsv1.2 -fsSL --retry 3 --connect-timeout 20 -o "$2" "$1"
    elif command -v wget >/dev/null; then
        wget -q --https-only --tries=3 --timeout=20 -O "$2" "$1"
    else
        falla "Hace falta «curl» o «wget» para la primera descarga. Instala uno desde tu gestor de programas." \
            "The first download needs curl or wget. Install one with your package manager."
    fi
}

suma() {
    if command -v sha256sum >/dev/null; then sha256sum "$1"; else shasum -a 256 "$1"; fi | cut -d' ' -f1
}

prepara() {
    case "$(uname -s)-$(uname -m)" in
        Linux-x86_64)          que=x86_64-unknown-linux-gnu  ok=5ef099434875a9c9178db4c6d058b829f9b0619aaf9258ee38dec848acc216b9 ;;
        Linux-aarch64)         que=aarch64-unknown-linux-gnu ok=8c02faed8eca1fba99194a9ee56c4795ff78d894bb28559cc2898257d7a88fef ;;
        Darwin-x86_64)         que=x86_64-apple-darwin       ok=07fdb9ee2c47f75a690aa112499a47795d16f4d4c6003e1fb039d129a7f75f45 ;;
        Darwin-arm64)          que=aarch64-apple-darwin      ok=9f29a3f22aff771cb5695eb5e3f77e359177e6d09ea0278b0aa3928ec6b63fb1 ;;
        *) falla "Este equipo ($(uname -s) $(uname -m)) no es compatible: hace falta uno de 64 bits." \
            "This computer ($(uname -s) $(uname -m)) is not supported: a 64-bit one is needed." ;;
    esac
    mkdir -p "$DATA" || falla "No se puede escribir en $DATA." \
            "Cannot write to $DATA."
    turno=$DATA/.preparando                 # dos clics seguidos no lo hacen dos veces
    [ -n "$(find "$turno" -maxdepth 0 -mmin +15 2>/dev/null)" ] && rmdir "$turno"
    if ! mkdir "$turno" 2>/dev/null; then
        avisa "Ya se está preparando. Se abrirá sola en un momento." \
            "It is already getting ready. It will open by itself in a moment."
        exit 0
    fi
    tmp=$(mktemp -d) || { rmdir "$turno"; exit 1; }
    trap 'rm -rf "$tmp"; rmdir "$turno" 2>/dev/null' EXIT
    trap 'exit 1' INT TERM HUP

    avisa "Preparando el primer arranque. Tarda unos minutos; se abrirá sola." \
            "Getting ready for the first time. It takes a few minutes and opens by itself."
    baja "$URL/uv-$que.tar.gz" "$tmp/uv.tar.gz" || falla "No se pudo descargar. Revisa la conexión a internet y vuelve a abrir ClearCut." \
            "Could not download. Check your internet connection and open ClearCut again."
    [ "$(suma "$tmp/uv.tar.gz")" = "$ok" ] || falla "La descarga no coincide con la original y se ha descartado. Vuelve a intentarlo." \
            "The download does not match the original and was discarded. Try again."
    tar -xzf "$tmp/uv.tar.gz" -C "$tmp" || falla "La descarga llegó dañada. Vuelve a intentarlo." \
            "The download arrived damaged. Try again."
    UV_PYTHON_INSTALL_DIR=$DATA/python UV_CACHE_DIR=$tmp/cache UV_PYTHON_DOWNLOADS=automatic \
    UV_PYTHON_INSTALL_BIN=0 UV_PYTHON_INSTALL_REGISTRY=0 \
        "$tmp/uv-$que/uv" venv --no-config --no-project --quiet --clear --seed \
        --python-preference only-managed --python 3.12 "$DATA/venv" \
        || falla "No se pudo preparar Python. Revisa la conexión y el espacio en el disco, y vuelve a abrir ClearCut." \
            "Could not set up Python. Check your connection and disk space, and open ClearCut again."
    rm -rf "$tmp"
    rmdir "$turno"
    trap - EXIT INT TERM HUP
}

{ [ -x "$PY" ] && "$PY" -c pass >/dev/null 2>&1; } || prepara
exec "$PY" "$APP/main.py" "$@"
