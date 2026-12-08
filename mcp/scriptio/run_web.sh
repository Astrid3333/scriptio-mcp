#!/usr/bin/env bash
# Lanzador de la interfaz web local de Scriptio.
#
# Sirve una pagina en http://127.0.0.1:8765/ para leer y editar los
# guiones .yw7 y .trelby del directorio indicado. No necesita dependencias
# nuevas: usa la biblioteca estandar y la misma capa de escritura segura
# que los servidores MCP.
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"
exec "${SCRIPTIO_WEB_PYTHON:-/usr/bin/python3}" -m scriptio.web "$@"
