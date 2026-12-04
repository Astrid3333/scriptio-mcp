#!/usr/bin/env bash
# Lanzador del servidor MCP ywriter-mcp.
# Usa el interprete del sistema: mcp y lxml ya estan instalados en el
# site-packages de Python 3.12 del sistema.
set -euo pipefail
cd "$(dirname "$0")"
export PYTHONPATH="$PWD:$PWD/..${PYTHONPATH:+:$PYTHONPATH}"
exec "${YWRITER_MCP_PYTHON:-/usr/bin/python3}" server.py
