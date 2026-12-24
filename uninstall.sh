#!/bin/sh
# ClearCut · una app de Qhero (https://qhero.net) · MIT
# Quita ClearCut de raíz en Linux y en macOS, aunque la app ya no abra. / Removes ClearCut completely on Linux and macOS.
#
#   curl -fsSL https://raw.githubusercontent.com/qhero256/clearcut/main/uninstall.sh | sh
#
# Borra el programa, su Python, los módulos de IA, los ajustes y el acceso del menú. Tus videos y proyectos no se tocan.
# Lo mismo que «Ajustes › Desinstalar» (AutoSuite/core/uninstall.py). Todo corre desde main, al final.
set -eu

di() { case "${LC_ALL:-${LC_MESSAGES:-${LANG:-es}}}" in es*|C*|POSIX) printf '\n  %s\n' "$1" ;; *) printf '\n  %s\n' "$2" ;; esac; }

main() {
    [ "$(id -u)" != 0 ] || { di "Ejecútalo con tu usuario, sin «sudo»." "Run it as your own user, without «sudo»." >&2; exit 1; }
    mac=; [ "$(uname -s)" != Darwin ] || mac=1
    if [ $mac ]; then
        datos="$HOME/Library/Application Support/ClearCut"; ajustes=$datos; acceso=$HOME/Applications/ClearCut.app
    else
        datos=${XDG_DATA_HOME:-$HOME/.local/share}/ClearCut; ajustes=${XDG_CONFIG_HOME:-$HOME/.config}/ClearCut
        acceso=${XDG_DATA_HOME:-$HOME/.local/share}/applications/clearcut.desktop
    fi
    datos=${CLEARCUT_DATA:-$datos}

    if command -v pgrep >/dev/null && pgrep -u "$(id -u)" -f "$(printf %s "$datos/venv/bin/python" | sed 's/[][().*^$+?{|\\]/\\&/g')" >/dev/null; then
        di "ClearCut está abierto: ciérralo y vuelve a ejecutar esta orden." "ClearCut is open: close it and run this command again." >&2
        exit 1
    fi
    if [ ! -e "$datos" ] && [ ! -e "$ajustes" ] && [ ! -e "$acceso" ]; then
        di "ClearCut no está instalado: no hay nada que quitar." "ClearCut is not installed: there is nothing to remove."
        exit 0
    fi
    suelta=; [ -d "$datos/app" ] || suelta=1

    n=0                         # un video que se quedó sin guardar es tuyo, no de ClearCut
    for f in "$ajustes"/recuperar*.clearcut; do
        [ -f "$f" ] || continue
        while n=$((n+1)); g=$HOME/ClearCut-sin-guardar-$n.clearcut; [ -e "$g" ]; do :; done
        cp "$f" "$g"
        di "Tenías un video sin guardar. Queda aquí: $g" "You had an unsaved video. It is here: $g"
    done

    # Las claves de IA están en el llavero del sistema: se borran con el mismo Python que las guardó, antes de quitarlo.
    if [ -x "$datos/venv/bin/python" ] && [ -f "$ajustes/settings.json" ]; then
        "$datos/venv/bin/python" -c '
import contextlib, json, sys, keyring
for n in json.load(open(sys.argv[1], encoding="utf-8")).get("ai_keys", []):
    with contextlib.suppress(Exception):
        keyring.delete_password("ClearCut", n)' "$ajustes/settings.json" >/dev/null 2>&1 || true
    fi
    for d in app app.nueva app.vieja venv packs models bin sonidos python; do rm -rf "${datos:?}/$d"; done
    rm -f "$datos/instalando.lock"
    rmdir "$datos/.preparando" 2>/dev/null || true
    rm -rf "${ajustes:?}" "${acceso:?}"
    rmdir "$datos" "$(dirname "$acceso")" 2>/dev/null || true
    find "${TMPDIR:-/tmp}/" -maxdepth 1 -user "$(id -u)" -name 'clearcut[_-]*' -exec rm -rf {} + 2>/dev/null || true
    if [ $mac ]; then
        for d in Preferences Caches "Saved Application State" HTTPStorages; do rm -rf "$HOME/Library/$d"/net.qhero.clearcut*; done
        tccutil reset All net.qhero.clearcut >/dev/null 2>&1 || true       # el permiso del micrófono
    fi

    di "ClearCut se ha quitado del todo. Tus videos y proyectos siguen donde estaban." "ClearCut is completely gone. Your videos and projects are where they were."
    [ ! $suelta ] || di "Si lo descargaste en ZIP, borra también esa carpeta." "If you downloaded the ZIP, delete that folder too."
}

main "$@"
