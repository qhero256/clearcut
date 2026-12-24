#!/bin/bash
# ClearCut · una app de Qhero (https://qhero.net)
# Mac: doble clic. La primera vez: clic derecho › Abrir, porque la app no va firmada.
exec /bin/bash "$(cd "$(dirname "$0")" && pwd)/ClearCut.sh" "$@"
