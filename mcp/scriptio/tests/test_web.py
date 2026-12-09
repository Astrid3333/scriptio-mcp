"""Tests de la interfaz web local (capa de servicio y servidor HTTP).

La interfaz web comparte con los servidores MCP la capa de escritura segura
(`scriptio.commit`), asi que estos tests comprueban tambien que una
peticion de escritura:

* respeta las precondiciones (rechaza un guion modificado hace nada);
* deja un respaldo fechado y una entrada de historial;
* produce un archivo que el lector del formato sigue entendiendo.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
MCP_DIR = HERE.parent.parent
sys.path.insert(0, str(MCP_DIR))

from scriptio import history, safety  # noqa: E402
from scriptio.web import ScriptioWebApp, WebError, build_server  # noqa: E402

YW7_FIXTURE = MCP_DIR / "ywriter-mcp" / "tests" / "fixtures" / "minimal.yw7"


class WebAppTests(unittest.TestCase):
    """La logica de la interfaz, sin HTTP."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="scriptio-web-"))
        self.backup_root = self.tmp / "respaldos"
        self.history_root = self.tmp / "historial"
        self._old_backup = safety.BACKUP_ROOT
        self._old_history = history.HISTORY_ROOT
        safety.BACKUP_ROOT = self.backup_root
        history.HISTORY_ROOT = self.history_root
        self.script_path = self.tmp / "guion.yw7"
        shutil.copy2(YW7_FIXTURE, self.script_path)
        self.old = (time_now() - 600)
        os.utime(self.script_path, (self.old, self.old))
        self.app = ScriptioWebApp(base_dir=self.tmp)

    def tearDown(self):
        safety.BACKUP_ROOT = self._old_backup
        history.HISTORY_ROOT = self._old_history
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _get(self, route, **query):
        return self.app.handle("GET", route, _qs(query), {})

    def _write(self, op, params):
        body = {"op": op, "path": str(self.script_path), "params": params}
        return self.app.handle("POST", "/api/write", {}, body)

    def test_lists_scripts_of_a_directory(self):
        status, payload, ctype = self._get("/api/projects", dir=str(self.tmp))
        self.assertEqual(status, 200)
        self.assertIn("application/json", ctype)
        data = json.loads(payload)
        self.assertEqual(len(data["projects"]), 1)
        self.assertEqual(data["projects"][0]["kind"], "yw7")
        self.assertEqual(data["projects"][0]["name"], "guion.yw7")

    def test_project_overview(self):
        status, payload, _ = self._get("/api/project", path=str(self.script_path))
        self.assertEqual(status, 200)
        data = json.loads(payload)
        self.assertEqual(data["kind"], "yw7")
        self.assertIn("scenes", data)
        self.assertIn("operations", data)

    def test_scene_detail(self):
        _status, payload, _ = self._get("/api/project", path=str(self.script_path))
        scenes = json.loads(payload)["scenes"]
        self.assertTrue(scenes)
        status, payload, _ = self._get(
            "/api/scene", path=str(self.script_path), id=scenes[0]["id"]
        )
        self.assertEqual(status, 200)
        self.assertIn("content", json.loads(payload))

    def test_templates_are_listed(self):
        status, payload, _ = self._get("/api/templates")
        self.assertEqual(status, 200)
        names = [t["name"] for t in json.loads(payload)["templates"]]
        self.assertIn("tres_actos", names)

    def test_saving_a_scene_applies_everything_in_one_write(self):
        """Guardar una escena debe escribir titulo, texto, estado y metadatos.

        La interfaz hacia tres peticiones seguidas; la proteccion que
        rechaza los archivos modificados hace nada rechazaba la segunda, y
        el guardado se quedaba a medias (solo el titulo).
        """
        status, body, _ctype = self._write(
            "save_scene",
            {
                "scene_id": "1",
                "title": "TITULO EDITADO",
                "content": "Texto nuevo de la escena.",
                "status": "Draft",
                "goal": "Abrir la puerta",
                "conflict": "La puerta esta cerrada",
                "outcome": "Abre",
                "tags": ["prueba"],
                "campos_libres": {"Field1": "4"},
            },
        )
        self.assertEqual(status, 200)
        raw = self.script_path.read_text(encoding="utf-8", errors="replace")
        self.assertIn("TITULO EDITADO", raw)
        self.assertIn("Texto nuevo de la escena.", raw)
        self.assertIn("Abrir la puerta", raw)
        self.assertIn("La puerta esta cerrada", raw)
        self.assertIn("Abre", raw)
        self.assertIn("prueba", raw)
        self.assertIn(">4<", raw)
        self.assertIn("<Status>2</Status>", raw)

    def test_write_creates_backup_history_and_valid_file(self):
        _status, payload, _ = self._get("/api/project", path=str(self.script_path))
        scenes = json.loads(payload)["scenes"]
        status, payload, _ = self._write(
            "update_scene",
            {"scene_id": scenes[0]["id"], "title": "TITULO NUEVO"},
        )
        self.assertEqual(status, 200)
        data = json.loads(payload)
        self.assertTrue(data["ok"])
        self.assertTrue(Path(data["backup"]).exists())
        entries = history.read_entries(self.script_path)
        self.assertEqual(entries[0]["action"], "web_update_scene")
        sys.path.insert(0, str(MCP_DIR / "ywriter-mcp"))
        import yw7

        project = yw7.Yw7Project.load(self.script_path)
        self.assertEqual(project.scene(scenes[0]["id"]).title, "TITULO NUEVO")

    def test_write_is_rejected_when_the_file_was_touched_just_now(self):
        now = time_now()
        os.utime(self.script_path, (now, now))
        with self.assertRaises(WebError) as ctx:
            self._write("update_scene", {"scene_id": "1", "title": "X"})
        self.assertEqual(ctx.exception.status, 409)
        self.assertIn("se modifico hace", ctx.exception.message)

    def test_unknown_operation_is_rejected(self):
        with self.assertRaises(WebError) as ctx:
            self._write("volcar_base_de_datos", {})
        self.assertEqual(ctx.exception.status, 400)

    def test_static_files_are_served_and_traversal_is_blocked(self):
        status, payload, ctype = self.app.handle("GET", "/", {}, {})
        self.assertEqual(status, 200)
        self.assertIn("text/html", ctype)
        self.assertIn(b"Scriptio", payload)
        with self.assertRaises(WebError):
            self.app.handle("GET", "/static/../../etc/passwd", {}, {})


class HttpTests(unittest.TestCase):
    """El servidor HTTP de verdad, en un puerto efimero."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="scriptio-web-http-"))
        self.backup_root = self.tmp / "respaldos"
        self.history_root = self.tmp / "historial"
        self._old_backup = safety.BACKUP_ROOT
        self._old_history = history.HISTORY_ROOT
        safety.BACKUP_ROOT = self.backup_root
        history.HISTORY_ROOT = self.history_root
        self.script_path = self.tmp / "guion.yw7"
        shutil.copy2(YW7_FIXTURE, self.script_path)
        old = time_now() - 600
        os.utime(self.script_path, (old, old))
        self.app = ScriptioWebApp(base_dir=self.tmp)
        self.server = build_server("127.0.0.1", 0, self.app)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        safety.BACKUP_ROOT = self._old_backup
        history.HISTORY_ROOT = self._old_history
        shutil.rmtree(self.tmp, ignore_errors=True)

    def url(self, path):
        return f"http://127.0.0.1:{self.port}{path}"

    def test_the_ui_reads_the_fields_the_api_returns(self):
        """Los nombres que lee el JS tienen que existir en la respuesta.

        Los adapters devuelven "Title"/"AuthorName" (yWriter) y "words"
        (los dos formatos); el JS leia "info.title" y "stats.word_count",
        que no existen: el panel de informacion salia vacio. El test
        comprueba las dos mitades a la vez (payload y JS).
        """
        url = self.url(f"/api/project?path={self.script_path}")
        with urllib.request.urlopen(url, timeout=5) as response:
            data = json.loads(response.read())
        app_js = (MCP_DIR / "scriptio/static/app.js").read_text(encoding="utf-8")
        self.assertIn("Title", data["info"])
        self.assertIn("words", data["stats"])
        self.assertIn("info.Title", app_js)
        self.assertIn("stats.words", app_js)
        with urllib.request.urlopen(self.url("/api/templates"), timeout=5) as response:
            templates = json.loads(response.read())
        self.assertIn("scenes", templates["templates"][0])
        self.assertIn("template.scenes", app_js)

    def test_the_ui_starts_in_the_directory_of_the_server(self):
        """La interfaz no debe arrancar en el directorio actual.

        Si el JS pone "." en el campo de directorio, la lista sale vacia
        (el servidor lista su directorio base, no el suyo): el campo tiene
        que tomar el directorio que devuelve la API.
        """
        app_js = (MCP_DIR / "scriptio/static/app.js").read_text(encoding="utf-8")
        self.assertNotIn('$("dir").value = "."', app_js)
        self.assertIn('$("dir").value = data.dir', app_js)

    def test_index_is_served(self):
        with urllib.request.urlopen(self.url("/"), timeout=5) as response:
            body = response.read()
            self.assertEqual(response.status, 200)
            self.assertIn(b"Scriptio", body)

    def test_api_returns_json(self):
        with urllib.request.urlopen(self.url("/api/templates"), timeout=5) as response:
            data = json.loads(response.read())
            self.assertIn("tres_actos", [t["name"] for t in data["templates"]])

    def test_write_over_http(self):
        body = json.dumps(
            {
                "op": "create_scene",
                "path": str(self.script_path),
                "params": {"title": "ESCENA DESDE LA WEB"},
            }
        ).encode("utf-8")
        request = urllib.request.Request(
            self.url("/api/write"),
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=5) as response:
            data = json.loads(response.read())
            self.assertTrue(data["ok"])
        self.assertTrue(Path(data["backup"]).exists())

    def test_cross_origin_write_is_refused(self):
        body = json.dumps(
            {"op": "create_scene", "path": str(self.script_path), "params": {}}
        ).encode("utf-8")
        request = urllib.request.Request(
            self.url("/api/write"),
            data=body,
            headers={"Content-Type": "application/json", "Origin": "http://otro.local"},
            method="POST",
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(request, timeout=5)
        self.assertEqual(ctx.exception.code, 403)

    def test_token_is_required_when_configured(self):
        app = ScriptioWebApp(base_dir=self.tmp, token="secreto")
        server = build_server("127.0.0.1", 0, app)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            body = json.dumps(
                {"op": "create_scene", "path": str(self.script_path), "params": {}}
            ).encode("utf-8")
            request = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/write",
                data=body,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(request, timeout=5)
            self.assertEqual(ctx.exception.code, 403)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)


def _qs(params: dict) -> dict:
    return {key: [str(value)] for key, value in params.items()}


def time_now() -> float:
    import time

    return time.time()


if __name__ == "__main__":
    unittest.main()
