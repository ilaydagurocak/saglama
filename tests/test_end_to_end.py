"""End-to-end tests: the real serve.py over the real protocol, offline.

The harness runs as a subprocess, a scripted model answers its calls, and a
local evaluator carries out its requests in a temporary folder.
"""

import asyncio
import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from fakes import FakeMCP, FakeModel, Harness, LocalSession, reply, run_task  # noqa: E402


def last_user(body: dict) -> str:
  for m in reversed(body["messages"]):
    if m["role"] == "user":
      content = m["content"]
      return content if isinstance(content, str) else str(content)
  return ""


def tool_names(body: dict) -> set[str]:
  return {t["function"]["name"] for t in body.get("tools") or []}


def test_full_preset_catches_a_missing_deliverable(tmp_path):
  memo = tmp_path / "out" / "memo.md"
  instruction = f"Check the footing settlement and write the memo to {memo}."

  def script(body, n):
    if body["messages"][-1]["role"] == "tool":
      return reply(f"Wrote {memo}.")
    said = last_user(body)
    if "Before you finish, review" in said:
      return reply(f"Reviewed every item. The memo is at {memo}.")
    if "deliverable check found problems" in said:
      return reply(None, [
          ("calc", {"expression": "0.71 in", "to": "mm"}),
          ("write_file", {"path": str(memo), "content": "# Settlement memo\nSettlement is 18 mm (0.71 in), below the 25 mm limit.\n"}),
      ])
    return reply("All done.")  # finishes without writing anything

  model = FakeModel(script)
  harness = Harness(model)
  try:
    seen = asyncio.run(run_task(harness.port, instruction, tmp_path))
  finally:
    harness.close()
    model.close()

  assert seen["end"]["type"] == "done"
  assert memo.read_text().startswith("# Settlement memo")
  assert str(memo) in seen["end"]["final_message"]
  first = model.requests[0]
  assert {"bash", "read_file", "write_file", "calc"} <= tool_names(first)
  assert str(memo) in first["messages"][0]["content"]  # listed for the model
  calc_result = [m for m in model.requests[2]["messages"] if m["role"] == "tool"][0]["content"]
  assert calc_result.startswith("18.034 mm"), calc_result
  kinds = [e["event"] for e in harness.events()]
  assert kinds[:2] == ["start", "targets"]
  assert "self_review" in kinds and kinds[-1] == "finish"
  checks = [e for e in harness.events() if e["event"] == "deliverable_check"]
  assert checks[0]["sent_back"] and "does not exist" in checks[0]["issues"][0]
  assert len(seen["usage"]) == len(model.requests) == 4


def test_baseline_preset_is_the_plain_loop(tmp_path):
  memo = tmp_path / "out" / "memo.md"
  model = FakeModel([reply("All done.")])
  harness = Harness(model, {"SAGLAMA_PRESET": "baseline"})
  try:
    seen = asyncio.run(run_task(harness.port, f"Write the memo to {memo}.", tmp_path))
  finally:
    harness.close()
    model.close()
  assert seen["end"] == {"type": "done", "final_message": "All done."}
  assert len(model.requests) == 1
  assert tool_names(model.requests[0]) == {"bash", "read_file", "write_file"}
  assert not memo.exists()
  assert [e["event"] for e in harness.events()] == ["start", "finish"]


def test_mcp_tools_reach_the_task_applications(tmp_path):
  mcp = FakeMCP()
  script = [
      reply(None, [("mcp_find", {"query": "sheet"})]),
      reply(None, [("mcp_call", {"tool": "sheet_read", "arguments": {"range": "A1"}})]),
      reply("Cell A1 of the load sheet is 42 kN."),
  ]
  model = FakeModel(script)
  harness = Harness(model, {"SAGLAMA_SELF_REVIEW": "0"})
  try:
    seen = asyncio.run(run_task(harness.port, "What load is in cell A1?", tmp_path, mcp=mcp))
  finally:
    harness.close()
    model.close()
  first = model.requests[0]
  assert {"mcp_find", "mcp_call"} <= tool_names(first)
  assert "sheet_read" in first["messages"][0]["content"]
  found = [m for m in model.requests[1]["messages"] if m["role"] == "tool"][-1]["content"]
  assert "sheet_read:" in found and "parameters" in found
  called = [m for m in model.requests[2]["messages"] if m["role"] == "tool"][-1]["content"]
  assert called.startswith("A1=42 kN")
  assert mcp.calls == [{"name": "sheet_read", "arguments": {"range": "A1"}}]
  assert seen["end"]["final_message"] == "Cell A1 of the load sheet is 42 kN."


def test_early_draft_nudge_at_half_time(tmp_path):
  os.environ.setdefault("MODEL_NAME", "fake-model")
  os.environ.setdefault("OPENAI_API_KEY", "test")
  import harness  # pylint: disable=import-outside-toplevel
  from guards import deliverables  # pylint: disable=import-outside-toplevel

  instruction = f"Write the report to {tmp_path}/out/report.pdf."
  session = LocalSession(tmp_path, instruction, left=4000.0)
  state = harness.State(session)
  state.total = 7200.0  # 3200 s of 7200 s used: under half
  state.targets = asyncio.run(deliverables.start(session, instruction, str(tmp_path)))
  assert asyncio.run(harness.early_draft(state)) is None and not state.drafted
  session._left = 3000.0  # 4200 s used: past half
  nudge = asyncio.run(harness.early_draft(state))
  assert "report.pdf does not exist" in nudge and state.drafted
  assert asyncio.run(harness.early_draft(state)) is None  # only once
