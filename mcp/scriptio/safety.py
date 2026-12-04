"""Guardas de seguridad para editar guiones (yWriter .yw7 / Trelby .trelby).

Reglas que aplica este modulo:

1. Ninguna escritura ocurre sin copia de respaldo fechada.
2. La escritura se rechaza si el archivo esta abierto por otro proceso
   (la aplicacion de edicion lo tiene cargado) o si acaba de ser modificado
   (senal de que la aplicacion esta escribiendo).
3. La escritura es atomica: se escribe a un temporal y se renombra, de modo
   que un fallo no deja el archivo a medias.
"""
from __future__ import annotations

import os
import shutil
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

BACKUP_ROOT = Path(
    os.environ.get("GUIONES_BACKUP_DIR", "~/guiones/respaldos")
).expanduser()

# Segundos tras los cuales el archivo se considera "recien modificado".
# Ventana corta a proposito: si yWriter/Trelby estuviera guardando, el
# mtime se actualizaria justo antes de la escritura.
RECENT_MTIME_SECONDS = int(os.environ.get("GUIONES_RECENT_MTIME_SECONDS", "15"))


class ScriptSafetyError(RuntimeError):
    """Error de precondicion: la operacion no debe ejecutarse."""


@dataclass
class EditPreconditions:
    path: Path
    open_handles: list[dict] = field(default_factory=list)
    lock_files: list[str] = field(default_factory=list)
    mtime_age_seconds: float = 0.0
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems

    def as_dict(self) -> dict:
        return {
            "path": str(self.path),
            "ok": self.ok,
            "open_handles": self.open_handles,
            "lock_files": self.lock_files,
            "mtime_age_seconds": round(self.mtime_age_seconds, 1),
            "problems": self.problems,
        }


def resolve_script(path: str, extensions: tuple[str, ...]) -> Path:
    """Valida la ruta y la extension del archivo de guion."""
    p = Path(path).expanduser()
    if not p.exists():
        raise ScriptSafetyError(f"No existe el archivo: {p}")
    if not p.is_file():
        raise ScriptSafetyError(f"No es un archivo: {p}")
    if p.suffix.lower() not in extensions:
        expected = ", ".join(extensions)
        raise ScriptSafetyError(
            f"Extension inesperada: '{p.suffix}'. Se esperaba: {expected}."
        )
    return p.resolve()


def open_handles(path: Path) -> list[dict]:
    """Procesos que tienen el archivo abierto (Linux: /proc/<pid>/fd)."""
    target = str(Path(path).resolve())
    found: list[dict] = []
    proc = Path("/proc")
    if not proc.is_dir():
        return found
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        fd_dir = entry / "fd"
        try:
            fds = list(fd_dir.iterdir())
        except (PermissionError, FileNotFoundError, OSError):
            continue
        for fd in fds:
            try:
                link = os.readlink(fd)
            except OSError:
                continue
            if link == target:
                comm = ""
                try:
                    comm = (entry / "comm").read_text(encoding="utf-8").strip()
                except OSError:
                    comm = "?"
                found.append({"pid": int(entry.name), "process": comm})
                break
    return found


def lock_file_candidates(path: Path) -> list[str]:
    """Archivos de bloqueo conocidos junto al proyecto (varios patrones)."""
    p = Path(path)
    name = p.name
    candidates = [
        p.with_name(f".~lock.{name}#"),
        p.with_name(f".{name}.lock"),
        p.with_suffix(p.suffix + ".lock"),
        p.with_suffix(p.suffix + ".lck"),
    ]
    data_dir = p.parent / f"{p.stem}_data"
    if data_dir.is_dir():
        candidates += [
            data_dir / ".yWriter.lock",
            data_dir / "project.ywlock",
            data_dir / f".{name}.lock",
        ]
    return [str(c) for c in candidates if c.exists()]


def running_apps(app_names: tuple[str, ...]) -> list[dict]:
    """Procesos de edicion (yWriter/Trelby) que estan en marcha.

    Deteccion por nombre de proceso via /proc; es heuristica pero evita
    depender solo del mtime para detectar la aplicacion abierta.
    """
    if not app_names:
        return []
    proc = Path("/proc")
    if not proc.is_dir():
        return []
    wanted = [name.lower() for name in app_names]
    found: list[dict] = []
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            comm = (entry / "comm").read_text(encoding="utf-8").strip()
        except (OSError, UnicodeDecodeError):
            continue
        lowered = comm.lower()
        if any(name in lowered for name in wanted):
            found.append({"pid": int(entry.name), "process": comm})
    return found


def check_edit_preconditions(
    path: Path, app_names: tuple[str, ...] = ()
) -> EditPreconditions:
    """Comprueba que el archivo se puede editar de forma segura."""
    path = Path(path)
    handles = open_handles(path)
    locks = lock_file_candidates(path)
    apps_running = running_apps(app_names)
    age = max(0.0, time.time() - path.stat().st_mtime)
    pre = EditPreconditions(
        path=path, open_handles=handles, lock_files=locks, mtime_age_seconds=age
    )
    apps = ", ".join(app_names) if app_names else "la aplicacion de edicion"
    if handles:
        who = ", ".join(f"{h['process']} (pid {h['pid']})" for h in handles)
        pre.problems.append(
            f"El archivo esta abierto por {who}. Cierra {apps} antes de escribir."
        )
    if apps_running:
        who = ", ".join(f"{a['process']} (pid {a['pid']})" for a in apps_running)
        pre.problems.append(
            f"{apps} esta en marcha ({who}). Cierra la aplicacion antes de escribir."
        )
    if locks:
        pre.problems.append(
            "Hay archivos de bloqueo presentes: " + ", ".join(locks)
        )
    if age < RECENT_MTIME_SECONDS:
        pre.problems.append(
            f"El archivo se modifico hace {age:.0f} s; {apps} podria estar "
            "guardando. Cierra la aplicacion y vuelve a intentarlo."
        )
    return pre


def make_backup(path: Path) -> Path:
    """Copia de respaldo fechada en GUIONES_BACKUP_DIR (~/guiones/respaldos)."""
    path = Path(path)
    BACKUP_ROOT.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = BACKUP_ROOT / f"{path.stem}.{stamp}{path.suffix}"
    counter = 1
    while dest.exists():
        dest = BACKUP_ROOT / f"{path.stem}.{stamp}-{counter}{path.suffix}"
        counter += 1
    shutil.copy2(path, dest)
    return dest


def atomic_write_bytes(path: Path, data: bytes) -> None:
    """Escribe de forma atomica (temporal + os.replace)."""
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp-scriptio")
    with open(tmp, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def backup_dir() -> Path:
    return BACKUP_ROOT
