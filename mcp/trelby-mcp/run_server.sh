#!/usr/bin/env bash
# Lanza el servidor MCP de Trelby por stdio.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PYTHON="${TRELBY_MCP_PYTHON:-/usr/bin/python3}"

export PYTHONPATH="$HERE:$HERE/..${PYTHONPATH:+:$PYTHONPATH}"

exec "$PYTHON" "$HERE/server.py"
