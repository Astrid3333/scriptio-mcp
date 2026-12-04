#!/usr/bin/env python3
"""Sonda MCP por stdio: initialize -> tools/list -> tools/call opcional.

Uso:
    python3 tools/mcp_probe.py --command "python3 server.py" --cwd DIR
    python3 tools/mcp_probe.py --command "python3 server.py" --cwd DIR \
        --call exoplanet_tool --args '{"mode": "equilibrium_temperature", ...}'

Devuelve un JSON con: initialize, numero de tools, nombres (filtrados) y el
resultado de la llamada. No modifica nada: solo habla JSON-RPC con el servidor.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time


def _read_response(proc: subprocess.Popen, timeout: float) -> dict | None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        line = proc.stdout.readline()
        if not line:
            if proc.poll() is not None:
                return None
            time.sleep(0.05)
            continue
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        if msg.get("id") is not None:
            return msg
    return None


def probe(command: str, cwd: str, timeout: float, call_tool: str | None, call_args: dict,
          name_filter: str | None) -> dict:
    proc = subprocess.Popen(
        command,
        shell=True,
        cwd=cwd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1,
    )
    out: dict = {"command": command, "cwd": cwd}
    try:
        init = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "mcp_probe", "version": "1.0"},
            },
        }
        proc.stdin.write(json.dumps(init) + "\n")
        proc.stdin.flush()
        resp = _read_response(proc, timeout)
        out["initialize"] = resp.get("result", resp) if resp else None
        if not resp:
            out["error"] = "sin respuesta a initialize"
            out["stderr"] = _drain(proc)
            return out

        proc.stdin.write(
            json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n"
        )
        proc.stdin.flush()

        proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}) + "\n")
        proc.stdin.flush()
        resp = _read_response(proc, timeout)
        tools = []
        if resp and "result" in resp:
            tools = resp["result"].get("tools", [])
        out["tools_count"] = len(tools)
        names = [t.get("name") for t in tools]
        out["tools_sample"] = names[:10]
        if name_filter:
            out["tools_matching"] = [n for n in names if name_filter in n]
        out["schema_of_match"] = next(
            (t for t in tools if call_tool and t.get("name") == call_tool), None
        )

        if call_tool:
            proc.stdin.write(
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 3,
                        "method": "tools/call",
                        "params": {"name": call_tool, "arguments": call_args},
                    }
                )
                + "\n"
            )
            proc.stdin.flush()
            resp = _read_response(proc, timeout)
            out["call"] = resp.get("result", resp) if resp else None
    finally:
        try:
            proc.stdin.close()
        except Exception:
            pass
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
    return out


def _drain(proc: subprocess.Popen) -> str:
    try:
        err = proc.stderr.read()
    except Exception:
        err = ""
    return (err or "")[-4000:]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--command", required=True)
    ap.add_argument("--cwd", default=".")
    ap.add_argument("--timeout", type=float, default=120.0)
    ap.add_argument("--call", default=None)
    ap.add_argument("--args", default="{}")
    ap.add_argument("--filter", default=None)
    ap.add_argument("--raw", action="store_true")
    args = ap.parse_args()
    result = probe(
        args.command,
        args.cwd,
        args.timeout,
        args.call,
        json.loads(args.args),
        args.filter,
    )
    if args.raw:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2)[:4000])
    ok = result.get("initialize") is not None
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
