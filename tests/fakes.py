"""Test doubles: a scripted model, a local evaluator, and a local session.

They let the whole harness run offline on a laptop, without Docker, a model
key or the PLE tasks:

- `FakeModel` is an OpenAI-compatible `/v1/chat/completions` server that
  answers from a script and records every request.
- `run_task` plays the evaluator: it connects to the harness over WebSocket,
  sends a task, and carries out `exec`, `read_file`, `write_file` and `http`
  requests in a local folder (plus a tiny fake MCP server).
- `LocalSession` mimics `taskbridge.Session` for unit tests of the guards.
"""

from __future__ import annotations

import asyncio
import base64
import http.server
import json
import os
import pathlib
import socket
import subprocess
import sys
import threading
import time
from typing import Any, Callable

ROOT = pathlib.Path(__file__).resolve().parent.parent


def free_port() -> int:
  with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    return s.getsockname()[1]


def reply(content: str | None = None, calls: list[tuple[str, dict]] | None = None) -> dict:
  """One scripted model answer: text, tool calls, or both."""
  return {"content": content, "calls": calls or []}


class FakeModel:
  """A scripted OpenAI-compatible chat completions server."""

  def __init__(self, script: Callable[[dict, int], dict] | list[dict]):
    self.requests: list[dict] = []
    self.script = script
    self.port = free_port()
    model = self

    class Handler(http.server.BaseHTTPRequestHandler):
      def log_message(self, *args):  # keep test output quiet
        pass

      def do_POST(self):  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        model.requests.append(body)
        n = len(model.requests) - 1
        step = (
            model.script(body, n)
            if callable(model.script)
            else model.script[min(n, len(model.script) - 1)]
        )
        message: dict[str, Any] = {"role": "assistant", "content": step["content"]}
        if step["calls"]:
          message["tool_calls"] = [
              {
                  "id": f"call_{n}_{i}",
                  "type": "function",
                  "function": {"name": name, "arguments": json.dumps(args)},
              }
              for i, (name, args) in enumerate(step["calls"])
          ]
        data = json.dumps({
            "id": f"chatcmpl-{n}",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": body.get("model", "fake"),
            "choices": [{
                "index": 0,
                "message": message,
                "finish_reason": "tool_calls" if step["calls"] else "stop",
            }],
            "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
        }).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    self.server = http.server.ThreadingHTTPServer(("127.0.0.1", self.port), Handler)
    threading.Thread(target=self.server.serve_forever, daemon=True).start()

  @property
  def url(self) -> str:
    return f"http://127.0.0.1:{self.port}/v1"

  def close(self) -> None:
    self.server.shutdown()


class FakeMCP:
  """A tiny MCP server: two spreadsheet tools, answered in process."""

  TOOLS = [
      {
          "name": "sheet_read",
          "description": "Read a cell range from a project spreadsheet",
          "inputSchema": {"type": "object", "properties": {"range": {"type": "string"}}},
      },
      {
          "name": "mail_send",
          "description": "Send an email to the project team",
          "inputSchema": {"type": "object", "properties": {"to": {"type": "string"}}},
      },
  ]

  def __init__(self):
    self.calls: list[dict] = []

  def handle(self, body: bytes) -> tuple[int, dict, bytes]:
    message = json.loads(body)
    method = message.get("method")
    if "id" not in message:  # a notification
      return 202, {}, b""
    if method == "initialize":
      result = {"protocolVersion": "2025-06-18", "capabilities": {}, "serverInfo": {"name": "fake"}}
    elif method == "tools/list":
      result = {"tools": self.TOOLS}
    elif method == "tools/call":
      self.calls.append(message["params"])
      result = {"content": [{"type": "text", "text": "A1=42 kN"}]}
    else:
      return 200, {}, json.dumps({"jsonrpc": "2.0", "id": message["id"], "error": {"code": -1, "message": "no"}}).encode()
    headers = {"Content-Type": "application/json", "Mcp-Session-Id": "s1"}
    return 200, headers, json.dumps({"jsonrpc": "2.0", "id": message["id"], "result": result}).encode()


class Harness:
  """Starts serve.py as a subprocess against a FakeModel."""

  def __init__(self, model: FakeModel, env: dict[str, str] | None = None):
    self.port = free_port()
    full_env = {
        **os.environ,
        "PORT": str(self.port),
        "MODEL_NAME": "fake-model",
        "OPENAI_BASE_URL": model.url,
        "OPENAI_API_KEY": "test",
        "PYTHONUNBUFFERED": "1",
        **(env or {}),
    }
    self.proc = subprocess.Popen(
        [sys.executable, str(ROOT / "serve.py")],
        cwd=ROOT,
        env=full_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    self.lines: list[str] = []
    ready = threading.Event()

    def pump():
      for line in self.proc.stdout:
        self.lines.append(line.rstrip("\n"))
        if "listening on" in line:
          ready.set()

    threading.Thread(target=pump, daemon=True).start()
    if not ready.wait(20):
      self.close()
      raise RuntimeError("harness did not start:\n" + "\n".join(self.lines))

  def close(self) -> None:
    self.proc.terminate()
    try:
      self.proc.wait(5)
    except subprocess.TimeoutExpired:
      self.proc.kill()

  def events(self) -> list[dict]:
    out = []
    for line in self.lines:
      if line.startswith("[saglama] "):
        out.append(json.loads(line[len("[saglama] "):]))
    return out


async def run_task(
    port: int,
    instruction: str,
    workdir: pathlib.Path,
    *,
    timeout_sec: int = 3600,
    mcp: FakeMCP | None = None,
) -> dict:
  """Plays the evaluator for one task; returns done/error plus what was seen."""
  import websockets  # pylint: disable=import-outside-toplevel

  seen: dict[str, Any] = {"logs": [], "usage": [], "requests": []}
  servers = [{"name": "apps", "url": "http://127.0.0.1:8000/mcp/", "transport": "streamable-http"}] if mcp else []

  def resolve(path: str) -> pathlib.Path:
    p = pathlib.Path(path)
    return p if p.is_absolute() else workdir / p

  async def handle(msg: dict) -> dict:
    kind = msg["type"]
    if kind == "exec":
      proc = await asyncio.create_subprocess_exec(
          "bash", "-c", msg["command"], cwd=workdir,
          stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
      )
      out, _ = await asyncio.wait_for(proc.communicate(), msg.get("timeout_sec") or 120)
      return {"exit_code": proc.returncode, "output": out.decode("utf-8", "replace"), "truncated": False, "timed_out": False}
    if kind == "read_file":
      p = resolve(msg["path"])
      if not p.is_file():
        return {"ok": False, "error": f"no such file: {msg['path']}"}
      data = p.read_bytes()
      return {"ok": True, "content_b64": base64.b64encode(data).decode(), "size": len(data), "truncated": False}
    if kind == "write_file":
      p = resolve(msg["path"])
      p.parent.mkdir(parents=True, exist_ok=True)
      data = base64.b64decode(msg["content_b64"])
      with open(p, "ab" if msg.get("append") else "wb") as f:
        f.write(data)
      return {"ok": True, "size": p.stat().st_size}
    if kind == "http" and mcp:
      status, headers, body = mcp.handle(base64.b64decode(msg.get("body_b64") or ""))
      return {"ok": True, "status": status, "headers": headers, "body_b64": base64.b64encode(body).decode(), "truncated": False}
    return {"ok": False, "error": f"unsupported request {kind}"}

  async with websockets.connect(f"ws://127.0.0.1:{port}", max_size=16 * 2**20) as ws:
    await ws.send(json.dumps({
        "type": "task", "protocol": 1, "session": "test",
        "instruction": instruction, "workdir": str(workdir),
        "limits": {"agent_timeout_sec": timeout_sec, "exec_timeout_sec": 600,
                   "max_output_bytes": 100000, "max_write_bytes": 10000000},
        "mcp_servers": servers,
    }))
    while True:
      msg = json.loads(await asyncio.wait_for(ws.recv(), 60))
      kind = msg.get("type")
      if kind == "log":
        seen["logs"].append(msg["text"])
      elif kind == "usage":
        seen["usage"].append(msg)
      elif kind in ("done", "error"):
        seen["end"] = msg
        return seen
      else:
        seen["requests"].append(kind)
        result = await handle(msg)
        await ws.send(json.dumps({"type": "result", "id": msg["id"], **result}))


class LocalSession:
  """Enough of `taskbridge.Session` to unit-test the guards on a folder."""

  def __init__(self, workdir: pathlib.Path, instruction: str = "", left: float | None = None):
    self.workdir = str(workdir)
    self.instruction = instruction
    self.mcp_servers: list = []
    self.logs: list[str] = []
    self._left = left

  def time_left(self):
    return self._left

  async def exec(self, command: str, timeout_sec: int = 120) -> dict:
    proc = await asyncio.create_subprocess_exec(
        "bash", "-c", command, cwd=self.workdir,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
    )
    out, _ = await proc.communicate()
    return {"exit_code": proc.returncode, "output": out.decode()}

  async def read_file(self, path: str) -> bytes:
    return pathlib.Path(path).read_bytes()

  async def log(self, text: str) -> None:
    self.logs.append(text)
