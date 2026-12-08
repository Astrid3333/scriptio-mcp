"""Interfaz web local para leer y editar guiones.

Servidor HTTP de la biblioteca estandar (sin dependencias nuevas) que
expone la misma capa de servicio que los servidores MCP y usa la misma
escritura segura (`scriptio.commit`): la interfaz no puede saltarse las
precondiciones ni el respaldo.

La interfaz sirve dos formatos:

* `.yw7` (yWriter 7): capitulos, estado de cada escena, objetivo, conflicto,
  desenlace, etiquetas y valoraciones;
* `.trelby` (Trelby): escenas con su encabezado y sus elementos.

Uso:

    python3 -m scriptio.web --port 8765 --dir ~/guiones

Por defecto escucha solo en 127.0.0.1. Con `--token` las peticiones deben
enviar la cabecera `X-Scriptio-Token`, y las peticiones con un origen
distinto al del servidor se rechazan.
"""
from __future__ import annotations

import argparse
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import history
from . import templates as templates_lib
from .commit import CommitError, commit_bytes
from .scripts import ScriptError, list_scripts, load_script

STATIC_DIR = Path(__file__).resolve().parent / "static"
JSON_TYPE = "application/json; charset=utf-8"


class WebError(Exception):
    """Error de la peticion, con el codigo HTTP que corresponde."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


class ScriptioWebApp:
    """Logica de la interfaz, independiente del servidor HTTP."""

    def __init__(self, base_dir: str | Path = ".", token: str = "", verbose: bool = False):
        self.base_dir = Path(base_dir).expanduser().resolve()
        self.token = token
        self.verbose = verbose

    def handle(
        self, method: str, path: str, query: dict, body: dict
    ) -> tuple[int, bytes, str]:
        """Devuelve (codigo, cuerpo, tipo de contenido) para una peticion."""
        if path.startswith("/api/"):
            return self._api(method, path, query, body)
        if method != "GET":
            raise WebError(405, "Metodo no permitido.")
        if path == "/":
            return self._static("index.html")
        if path.startswith("/static/"):
            return self._static(path[len("/static/") :])
        raise WebError(404, "Ruta desconocida.")

    def _api(
        self, method: str, path: str, query: dict, body: dict
    ) -> tuple[int, bytes, str]:
        if method == "GET":
            if path == "/api/templates":
                return self._json({"templates": templates_lib.describe_templates()})
            if path == "/api/projects":
                directory = self._first(query, "dir", str(self.base_dir))
                try:
                    projects = list_scripts(directory)
                except ScriptError as exc:
                    raise WebError(400, str(exc)) from exc
                return self._json({"dir": directory, "projects": projects})
            if path == "/api/project":
                script = self._load(query)
                return self._json(script.overview())
            if path == "/api/scene":
                script = self._load(query)
                scene_id = self._first(query, "id", "")
                try:
                    return self._json(script.scene(scene_id))
                except Exception as exc:
                    raise WebError(400, str(exc)) from exc
            if path == "/api/history":
                script_path = self._first(query, "path", "")
                if not script_path:
                    raise WebError(400, "Falta la ruta del guion.")
                limit = int(self._first(query, "limit", "50") or 50)
                entries = history.read_entries(Path(script_path), limit)
                return self._json({"entries": entries})
            raise WebError(404, "Ruta desconocida.")
        if method == "POST":
            if path != "/api/write":
                raise WebError(404, "Ruta desconocida.")
            return self._write(body)
        raise WebError(405, "Metodo no permitido.")

    def _write(self, body: dict) -> tuple[int, bytes, str]:
        op = str(body.get("op", ""))
        script_path = str(body.get("path", ""))
        params = body.get("params") or {}
        author = str(body.get("author", ""))
        if not op or not script_path:
            raise WebError(400, "Faltan la operacion o la ruta del guion.")
        try:
            script = load_script(script_path)
        except ScriptError as exc:
            raise WebError(400, str(exc)) from exc
        try:
            result = script.apply(op, params)
        except KeyError as exc:
            raise WebError(400, f"Falta un parametro: {exc}") from exc
        except Exception as exc:
            raise WebError(400, f"{type(exc).__name__}: {exc}") from exc
        try:
            out = commit_bytes(
                script.path,
                script.to_bytes(),
                f"web_{op}",
                author,
                script.app_names,
            )
        except CommitError as exc:
            raise WebError(409, str(exc)) from exc
        out.update(result)
        out["op"] = op
        return self._json(out)

    def _load(self, query: dict):
        script_path = self._first(query, "path", "")
        if not script_path:
            raise WebError(400, "Falta la ruta del guion.")
        try:
            return load_script(script_path)
        except ScriptError as exc:
            raise WebError(400, str(exc)) from exc

    @staticmethod
    def _first(query: dict, key: str, default: str = "") -> str:
        values = query.get(key) or []
        return values[0] if values else default

    @staticmethod
    def _json(payload: dict) -> tuple[int, bytes, str]:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        return 200, data, JSON_TYPE

    def _static(self, name: str) -> tuple[int, bytes, str]:
        if "/" in name or ".." in name:
            raise WebError(404, "Ruta desconocida.")
        target = STATIC_DIR / name
        if not target.is_file():
            raise WebError(404, "Ruta desconocida.")
        content_type = {
            ".html": "text/html; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".js": "application/javascript; charset=utf-8",
        }.get(target.suffix, "application/octet-stream")
        return 200, target.read_bytes(), content_type


def make_handler(app: ScriptioWebApp):
    """Crea el manejador HTTP ligado a una instancia de la aplicacion."""

    class Handler(BaseHTTPRequestHandler):
        server_version = "scriptio-web/1.0"

        def log_message(self, fmt, *args):
            if app.verbose:
                sys.stderr.write(
                    "scriptio-web: " + (fmt % args) + "\n"
                )

        def do_GET(self):
            self._dispatch("GET")

        def do_POST(self):
            self._dispatch("POST")

        def _authorized(self) -> bool:
            origin = self.headers.get("Origin")
            host = self.headers.get("Host")
            if origin and host:
                if urlparse(origin).netloc != host:
                    return False
            if app.token:
                return self.headers.get("X-Scriptio-Token") == app.token
            return True

        def _dispatch(self, method: str):
            parsed = urlparse(self.path)
            query = parse_qs(parsed.query)
            body: dict = {}
            if method == "POST":
                if not self._authorized():
                    self._send(
                        403,
                        json.dumps({"error": "Peticion no autorizada."}).encode(),
                        JSON_TYPE,
                    )
                    return
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b"{}"
                try:
                    body = json.loads(raw.decode("utf-8") or "{}")
                except (json.JSONDecodeError, UnicodeDecodeError):
                    self._send(
                        400,
                        json.dumps({"error": "JSON invalido."}).encode(),
                        JSON_TYPE,
                    )
                    return
            try:
                status, payload, content_type = app.handle(
                    method, parsed.path, query, body
                )
            except WebError as exc:
                status = exc.status
                payload = json.dumps({"error": exc.message}).encode("utf-8")
                content_type = JSON_TYPE
            except Exception as exc:
                status = 500
                payload = json.dumps(
                    {"error": f"{type(exc).__name__}: {exc}"}
                ).encode("utf-8")
                content_type = JSON_TYPE
            self._send(status, payload, content_type)

        def _send(self, status: int, payload: bytes, content_type: str):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(payload)

    return Handler


def build_server(
    host: str = "127.0.0.1", port: int = 8765, app: ScriptioWebApp | None = None
) -> ThreadingHTTPServer:
    app = app or ScriptioWebApp()
    return ThreadingHTTPServer((host, port), make_handler(app))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="scriptio-web",
        description="Interfaz web local para leer y editar guiones .yw7 y .trelby.",
    )
    parser.add_argument("--host", default="127.0.0.1", help="direccion de escucha")
    parser.add_argument("--port", type=int, default=8765, help="puerto")
    parser.add_argument(
        "--dir", default=".", help="directorio donde se buscan los guiones"
    )
    parser.add_argument(
        "--token",
        default="",
        help="token que deben enviar las peticiones en X-Scriptio-Token",
    )
    parser.add_argument("--verbose", action="store_true", help="registrar las peticiones")
    args = parser.parse_args(argv)
    app = ScriptioWebApp(base_dir=args.dir, token=args.token, verbose=args.verbose)
    server = build_server(args.host, args.port, app)
    url = f"http://{args.host}:{args.port}/"
    print(f"Scriptio: {url}")
    print(f"Guiones: {app.base_dir}")
    if app.token:
        print("Token requerido en X-Scriptio-Token.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nScriptio: cerrando.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
