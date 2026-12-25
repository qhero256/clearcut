#!/bin/sh
# ClearCut · una app de Qhero (https://qhero.net) · MIT
# Instala ClearCut o lo pone al día, en Linux y en macOS. / Installs ClearCut or updates it, on Linux and macOS.
#
#   curl -fsSL https://raw.githubusercontent.com/qhero256/clearcut/main/install.sh | sh
#
# Baja la versión publicada por https, comprueba su suma y la deja en la carpeta de datos de tu usuario. No pide la
# contraseña ni toca el sistema. Todo corre desde main, al final: si la descarga de este guion se corta, no hace nada.
set -eu

VERSION=5.1.1
SUMA=5cc1f5d23e1a6a5f2e0cabc793e098a3cb705a7bd18982ceb1c504b88c031ca9
URL=https://github.com/qhero256/clearcut/releases/download/v$VERSION/ClearCut-$VERSION.tar.gz

di() { case "${LC_ALL:-${LC_MESSAGES:-${LANG:-es}}}" in es*|C*|POSIX) printf '\n  %s\n' "$1" ;; *) printf '\n  %s\n' "$2" ;; esac; }
falla() { di "$1" "$2" >&2; exit 1; }

baja() {
    if command -v curl >/dev/null; then curl --proto '=https' --tlsv1.2 -fL --progress-bar --retry 3 --connect-timeout 20 -o "$2" "$1"
    elif command -v wget >/dev/null; then wget -q --https-only --tries=3 --timeout=20 -O "$2" "$1"
    else falla "Hace falta «curl» o «wget». Instala uno desde tu gestor de programas." "«curl» or «wget» is needed. Install one from your package manager."
    fi
}

suma() { if command -v sha256sum >/dev/null; then sha256sum "$1"; else shasum -a 256 "$1"; fi | cut -d' ' -f1; }

main() {
    [ "$(id -u)" != 0 ] || falla "Ejecútalo con tu usuario, sin «sudo»." "Run it as your own user, without «sudo»."
    command -v bash >/dev/null || falla "Hace falta «bash»." "«bash» is needed."
    mac=; [ "$(uname -s)" != Darwin ] || mac=1
    if [ $mac ]; then datos="$HOME/Library/Application Support/ClearCut"; else datos=${XDG_DATA_HOME:-$HOME/.local/share}/ClearCut; fi
    datos=${CLEARCUT_DATA:-$datos}
    app=$datos/app

    if command -v pgrep >/dev/null && pgrep -u "$(id -u)" -f "$(printf %s "$datos/venv/bin/python" | sed 's/[][().*^$+?{|\\]/\\&/g')" >/dev/null; then
        falla "ClearCut está abierto: ciérralo y vuelve a ejecutar esta orden." "ClearCut is open: close it and run this command again."
    fi

    tmp=$(mktemp -d)
    trap 'rm -rf "$tmp"' EXIT
    trap 'exit 1' INT TERM HUP
    if [ -n "${CLEARCUT_SOURCE:-}" ]; then      # un archivo que ya está en este equipo: pruebas, o un PC sin internet
        cp "$CLEARCUT_SOURCE" "$tmp/c.tar.gz"
    else
        di "Descargando ClearCut ${VERSION}…" "Downloading ClearCut ${VERSION}…"
        baja "$URL" "$tmp/c.tar.gz" || falla "No se pudo descargar. Revisa la conexión a internet y vuelve a intentarlo." \
            "Could not download. Check your internet connection and try again."
        [ "$(suma "$tmp/c.tar.gz")" = "$SUMA" ] || falla "La descarga no coincide con la original y se ha descartado. Vuelve a intentarlo." \
            "The download does not match the original and has been discarded. Try again."
    fi
    mkdir -p "$datos" || falla "No se puede escribir en $datos." "Cannot write to $datos."
    rm -rf "$app.nueva" "$app.vieja"
    mkdir "$app.nueva"
    tar -xzf "$tmp/c.tar.gz" -C "$app.nueva" --strip-components=1 && [ -f "$app.nueva/AutoSuite/main.py" ] && [ -f "$app.nueva/ClearCut.sh" ] || {
        rm -rf "$app.nueva"
        falla "No se pudo descomprimir. Revisa el espacio en el disco." "Could not unpack it. Check the free disk space."
    }
    if [ -d "$app" ]; then mv "$app" "$app.vieja"; fi
    if ! mv "$app.nueva" "$app"; then
        if [ -d "$app.vieja" ]; then mv "$app.vieja" "$app"; fi
        falla "No se puede escribir en $datos." "Cannot write to $datos."
    fi
    rm -rf "$app.vieja"

    [ -e "$datos/venv" ] || di "Preparando los componentes: son unos 300 MB y solo se bajan la primera vez." "Setting up its components: about 300 MB, downloaded only the first time."
    bash "$app/ClearCut.sh" --comprobar </dev/null || falla "No se pudo terminar. Vuelve a ejecutar esta orden: sigue donde se quedó." \
        "It could not finish. Run this command again: it continues where it left off."

    if [ $mac ]; then
        di "Listo. ClearCut está en Aplicaciones, dentro de tu carpeta personal, y en Spotlight." "Done. ClearCut is in the Applications folder of your home, and in Spotlight."
    else
        di "Listo. Busca ClearCut en tu menú de aplicaciones." "Done. Look for ClearCut in your applications menu."
    fi
    [ -t 1 ] || exit 0          # con una persona delante, se abre
    if [ $mac ]; then open "$HOME/Applications/ClearCut.app" || true
    elif [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then nohup bash "$app/ClearCut.sh" </dev/null >/dev/null 2>&1 &
    fi
}

main "$@"
