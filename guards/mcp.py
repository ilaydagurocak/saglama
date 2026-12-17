"""The task's MCP tools (documents, spreadsheets, email, CAD) for the model.

Twelve of the 29 PLE dev tasks serve project applications over MCP, and a
server's catalog can hold hundreds of tools (about 500 KB). Offering them all
as functions would flood the context, so the model gets two tools instead:
`mcp_find` searches the catalog and shows a tool's parameters, and `mcp_call`
runs one. The system prompt lists the tool names only.
"""

from __future__ import annotations

import json
import re
from typing import Any

import taskbridge

RESULT_CHARS = 20_000
CATALOG_CHARS = 6_000

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "mcp_find",
            "description": (
                "Search the task's application tools (MCP) by name or keywords"
                " and show their descriptions and JSON parameters."
            ),
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "mcp_call",
            "description": (
                "Run one of the task's application tools (MCP). Give the tool"
                " name as listed, and its arguments as a JSON object."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "tool": {"type": "string"},
                    "arguments": {"type": "object"},
                },
                "required": ["tool", "arguments"],
            },
        },
    },
]


class Catalog:
  """Every MCP server of the task, started once, with its tools by name."""

  def __init__(self, session: taskbridge.Session):
    self.session = session
    self.tools: dict[str, tuple[taskbridge.MCPClient, dict[str, Any]]] = {}
    self.errors: list[str] = []

  async def start(self) -> None:
    for spec in self.session.mcp_servers:
      url, name = spec.get("url"), spec.get("name") or "mcp"
      if not isinstance(url, str):
        continue
      client = taskbridge.MCPClient(self.session, url, client="saglama")
      try:
        await client.initialize()
        tools = await client.list_tools()
      except Exception as exc:  # pylint: disable=broad-except
        self.errors.append(f"{name}: {type(exc).__name__}: {exc}"[:300])
        continue
      for tool in tools:
        key = tool["name"]
        if key in self.tools:  # two servers with one name: prefix the second
          key = f"{name}__{tool['name']}"
        self.tools[key] = (client, tool)

  def prompt(self) -> str:
    """The catalog text for the system prompt (names only)."""
    if not self.tools:
      return ""
    names = ", ".join(self.tools)
    if len(names) > CATALOG_CHARS:
      cut = names[:CATALOG_CHARS].rsplit(", ", 1)[0]
      rest = len(self.tools) - cut.count(", ") - 1
      names = f"{cut}, … and {rest} more (search them with mcp_find)"
    return (
        "\n\nThe task also serves project applications as tools. Call mcp_find"
        " to see a tool's parameters, then mcp_call to run it. Tools: " + names
    )

  def find(self, query: str) -> str:
    words = [w for w in re.split(r"[^a-z0-9]+", (query or "").lower()) if w]

    def score(item):
      name, (_, tool) = item
      text = f"{name} {tool.get('description') or ''}".lower()
      return (
          (query == name) * 100
          + sum(w in name.lower() for w in words) * 3
          + sum(w in text for w in words)
      )

    best = [i for i in sorted(self.tools.items(), key=score, reverse=True)[:8] if score(i) > 0]
    if not best:
      return f"no tool matches {query!r}; the names are in the system prompt"
    found = [
        f"{name}: {(tool.get('description') or '')[:400]}\nparameters:"
        f" {json.dumps(tool.get('inputSchema') or {})}"
        for name, (_, tool) in best
    ]
    while len(found) > 1 and len("\n\n".join(found)) > RESULT_CHARS:
      found.pop()
    return "\n\n".join(found)

  async def call(self, name: str, arguments: Any) -> str:
    if name not in self.tools:
      return f"error: there is no tool named {name!r}; use mcp_find"
    if not isinstance(arguments, dict):
      return "error: arguments must be a JSON object"
    client, tool = self.tools[name]
    try:
      result = await client.call_tool(tool["name"], arguments)
    except (taskbridge.MCPError, taskbridge.TaskError) as exc:
      return f"error: {exc}"
    parts = []
    for item in result.get("content") or []:
      if not isinstance(item, dict):
        continue
      if item.get("type") == "text":
        parts.append(str(item.get("text", "")))
      else:
        parts.append(json.dumps(item)[:2000])
    if not parts and result.get("structuredContent") is not None:
      parts.append(json.dumps(result["structuredContent"]))
    text = "\n".join(parts) or "(no content)"
    text = text if len(text) <= RESULT_CHARS else text[:RESULT_CHARS] + "\n[... cut]"
    return f"error: {text}" if result.get("isError") else text
