"""Escritura segura compartida por los servidores MCP y la interfaz web.

Una sola implementacion del ciclo completo de una escritura:

    precondiciones -> respaldo fechado -> escritura atomica -> historial

Los dos servidores MCP y la interfaz web pasan por aqui, de modo que la
interfaz no puede saltarse una proteccion que el MCP respeta, y una mejora
en las protecciones afecta a los tres a la vez.
"""
from __future__ import annotations

from pathlib import Path

from . import history, safety


class CommitError(RuntimeError):
    """La escritura se cancelo: no se cumplian las precondiciones."""


def commit_bytes(
    path: str | Path,
    data: bytes,
    action: str,
    author: str = "",
    app_names: tuple[str, ...] = (),
) -> dict:
    """Escribe `data` en `path` de forma segura y devuelve el resumen.

    Lanza `CommitError` si el archivo esta abierto, hay bloqueos, la
    aplicacion de edicion esta en marcha o el archivo se modifico hace
    muy poco (la aplicacion podria estar guardando).
    """
    path = Path(path)
    pre = safety.check_edit_preconditions(path, app_names)
    if not pre.ok:
        raise CommitError(
            "Escritura cancelada. Motivos:\n- " + "\n- ".join(pre.problems)
        )
    before = path.read_bytes()
    backup = safety.make_backup(path)
    safety.atomic_write_bytes(path, data)
    entry = history.append_entry(
        path,
        action=action,
        author=history.detect_author(explicit=author),
        before=before,
        after=data,
        backup=str(backup),
    )
    return {
        "ok": True,
        "path": str(path),
        "backup": str(backup),
        "history": {
            "ts": entry["ts"],
            "author": entry["author"],
            "action": entry["action"],
            "added_lines": entry["added_lines"],
            "removed_lines": entry["removed_lines"],
        },
    }
