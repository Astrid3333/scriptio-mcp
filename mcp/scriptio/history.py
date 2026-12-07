"""Historial de cambios de los guiones editados por los servidores MCP.

Ni yWriter ni Trelby guardan un historial de cambios: el archivo solo
contiene el estado actual. Esta capa anade un registro *externo* (un JSONL
por guion) con quién editó, cuándo y qué cambió, sin tocar el archivo del
proyecto ni sus metadatos.

Cada entrada tiene:

* ``ts``: marca de tiempo ISO en UTC;
* ``author``: nombre del cliente MCP (detectado de la sesion) o el que
  indica el propio cliente en el parametro ``author``;
* ``action``: nombre de la operacion que produjo el cambio;
* ``before``/``after``: hashes SHA-256 y tamano del archivo antes y despues;
* ``added``/``removed``: lineas anadidas y quitadas (diff unificado);
* ``backup``: ruta del respaldo que permite deshacer el cambio.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

HISTORY_ROOT = Path(
    os.environ.get("GUIONES_HISTORY_DIR", "~/guiones/historial")
).expanduser()


def _slug(path: Path) -> str:
    """Nombre unico del archivo de historial de un guion."""
    resolved = str(Path(path).resolve())
    digest = hashlib.sha256(resolved.encode("utf-8")).hexdigest()[:8]
    stem = "".join(c if c.isalnum() or c in "-_" else "_" for c in Path(path).stem)
    return f"{stem or 'guion'}-{digest}"


def history_file(path: Path) -> Path:
    """Ruta del archivo de historial que corresponde a un guion."""
    return HISTORY_ROOT / f"{_slug(Path(path))}.jsonl"


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _line_changes(before: bytes, after: bytes) -> tuple[int, int]:
    """Lineas anadidas y quitadas entre dos versiones del archivo."""
    old = before.decode("utf-8", errors="replace").splitlines()
    new = after.decode("utf-8", errors="replace").splitlines()
    added = 0
    removed = 0
    for line in difflib.ndiff(old, new):
        if line.startswith("+ "):
            added += 1
        elif line.startswith("- "):
            removed += 1
    return added, removed


def append_entry(
    path: Path,
    action: str,
    author: str = "",
    before: bytes = b"",
    after: bytes = b"",
    backup: str = "",
    summary: str = "",
) -> dict:
    """Anade una entrada al historial y devuelve la entrada escrita."""
    path = Path(path)
    added, removed = _line_changes(before, after)
    entry = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "author": author or "desconocido",
        "action": action,
        "path": str(path.resolve()),
        "summary": summary,
        "before_sha256": _sha256(before) if before else "",
        "after_sha256": _sha256(after),
        "bytes_before": len(before),
        "bytes_after": len(after),
        "added_lines": added,
        "removed_lines": removed,
        "backup": backup,
    }
    dest = history_file(path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with open(dest, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def read_entries(path: Path, limit: int = 50) -> list[dict]:
    """Entradas del historial de un guion, de la mas reciente a la mas antigua."""
    dest = history_file(Path(path))
    if not dest.exists():
        return []
    entries = []
    for line in dest.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            entries.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    entries.reverse()
    if limit and limit > 0:
        entries = entries[:limit]
    return entries


def detect_author(context=None, explicit: str = "") -> str:
    """Nombre del autor: el que se indica, el del cliente MCP o el entorno."""
    if explicit:
        return explicit.strip()
    env = os.environ.get("GUIONES_AUTHOR", "").strip()
    if env:
        return env
    if context is not None:
        try:
            params = context.session.client_params
        except Exception:
            params = None
        if params is not None and getattr(params, "clientInfo", None) is not None:
            name = getattr(params.clientInfo, "name", "") or ""
            if name:
                return name
    return "desconocido"
