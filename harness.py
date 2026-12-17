# Copyright 2026 Google LLC
# Copyright 2026 İlayda Gürocak
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
# Based on sample_submissions/minimal/serve.py from google-research/ple.
# Changes by İlayda Gürocak: the loop moved into harness.py; added the guard
# layers in guards/ (deliverable check, early-draft nudge, checklist review,
# final summary), the unit-aware calc tool, MCP tools, feature flags and
# structured guard events. See NOTICE.

"""Sağlama: a verification-first harness for Physical-Engineering's Last Exam.

The agent loop is the PLE `minimal` sample's: one model, a few tools, one loop.
Around it sit cheap, model-independent guards, each switchable with an
environment variable (guards/config.py) so their effect can be measured:

- deliverable check: before the model may finish, every path the task names is
  checked to exist, be non-empty, have changed, and open as its format;
- early draft: at half time, a nudge if no deliverable exists yet;
- self-review: one review round against the instruction's own requirements;
- calc: a unit-aware calculator that refuses mismatched conversions;
- MCP: the task's application tools through two compact tools;
- summary: the final message lists every deliverable with its size.
"""

import asyncio
import json
import os
import re
import time

import openai
import taskbridge
from guards import calc, checklist, config, deliverables, events, mcp, summary

MODEL = os.environ["MODEL_NAME"]
# The model's highest reasoning level: max for Claude, GLM, GPT-6 and
# DeepSeek-V4, high for the others (Gemini refuses max). REASONING_EFFORT
# overrides it.
MAX_EFFORT_MODELS = ("claude", "glm", "gpt-6", "deepseek-v4")
EFFORT = os.environ.get("REASONING_EFFORT") or (
    "max" if any(m in MODEL.lower() for m in MAX_EFFORT_MODELS) else "high"
)
WRAP_UP_SEC = 240  # ask for the summary this long before the time limit
WRAP_UP = {
    "role": "user",
    "content": "Time is almost up. Stop and reply with your summary.",
}
# A guard round only starts with at least this much time before the wrap-up.
FIX_MIN_SEC = 300
REVIEW_MIN_SEC = 600
CHECK_TIMEOUT_SEC = 90  # a deliverable check never holds up the end longer
RESULT_CHARS = 20_000  # a longer tool result loses its middle
RETRY_WAITS = (5, 15, 30, 60, 120)
CONTEXT_FULL = re.compile(
    r"context.?(length|window)|prompt is too long|maximum prompt length"
    r"|exceed[^.]{0,40}(token|context)",
    re.I,
)
CUT_KEEP = 1000  # characters a tool result keeps once the context is full
MAX_NUDGES = 3
MAX_OUTPUT_TOKENS = int(os.environ.get("MAX_OUTPUT_TOKENS", "32000"))
CACHE_MARK = "claude" in MODEL.lower()
CFG = config.from_env()

# The evaluator sets OPENAI_BASE_URL and OPENAI_API_KEY for every model.
client = openai.AsyncOpenAI(max_retries=5, timeout=1800)

SYSTEM = """You are an expert engineer working on a task in a Linux container with no internet access. Your tools \
act inside it, and bash starts in {workdir}. Read the task and the files it points to before you start. Compute with \
code, not by hand. Write each deliverable exactly where and in the format the task asks, then open it again to check \
it. When you are done, reply without calling a tool: a short summary of each deliverable, where it is, and the key \
results."""
SYSTEM_DELIVERABLES = """

The task names these paths to produce or change. They are checked before you may finish:
{paths}
Write a first complete version of each early, then improve it."""
SYSTEM_CALC = """

Engineering inputs mix units (kip, kN, psf, kPa, ft, m, gpm, l/s). Use the calc tool to check every unit \
conversion and any hand-derived number before you write it into a deliverable."""


def tool(name, description, **params):
  """Builds an OpenAI function-tool definition dictionary."""
  return {
      "type": "function",
      "function": {
          "name": name,
          "description": description,
          "parameters": {
              "type": "object",
              "properties": {k: {"type": v} for k, v in params.items()},
              "required": list(params),
          },
      },
  }


TOOLS = [
    tool(
        "bash",
        "Run a bash command (120 s limit) and return its exit code and output.",
        command="string",
    ),
    tool("read_file", "Read a text file.", path="string"),
    tool(
        "write_file",
        "Create or overwrite a file; parent folders are created.",
        path="string",
        content="string",
    ),
]


def clip(text):
  """Truncates `text` in the middle if it exceeds `RESULT_CHARS` characters."""
  if len(text) <= RESULT_CHARS:
    return text
  half = RESULT_CHARS // 2
  return (
      f"{text[:half]}\n[... {len(text) - RESULT_CHARS} characters cut"
      f" ...]\n{text[-half:]}"
  )


def marked(messages):
  """For Claude, marks the system prompt and newest message for caching."""
  if not CACHE_MARK:
    return messages
  out = list(messages)
  for i in {0, len(out) - 1}:
    m, content = out[i], out[i].get("content")
    if isinstance(content, str) and content:
      out[i] = {
          **m,
          "content": [{
              "type": "text",
              "text": content,
              "cache_control": {"type": "ephemeral"},
          }],
      }
    else:
      out[i] = {**m, "cache_control": {"type": "ephemeral"}}
  return out


class State:
  """What one task's run knows beyond the conversation."""

  def __init__(self, session):
    self.session = session
    self.targets: list[deliverables.Target] = []
    self.catalog: mcp.Catalog | None = None
    self.written: dict[str, int] = {}  # paths written with write_file
    self.fixes = 0
    self.reviewed = False
    self.drafted = False
    self.turns = 0
    self.total = session.time_left()  # the task's whole budget, or None
    self.started = time.monotonic()

  @property
  def wanted(self) -> list[str]:
    return [t.path for t in self.targets if t.deliverable]

  def room(self, need: float) -> bool:
    """Whether at least `need` seconds remain before the wrap-up."""
    left = self.session.time_left()
    return left is None or left - WRAP_UP_SEC > need


async def run_tool(state, fn):
  """Executes a single tool call and returns its output for the model."""
  session, name = state.session, fn["name"]
  try:
    args = json.loads(fn["arguments"] or "{}")
    if not isinstance(args, dict):
      raise TypeError("not a JSON object")
    fn["arguments"] = json.dumps(args, allow_nan=False)
  except (TypeError, ValueError) as exc:
    fn["arguments"] = "{}"
    return (
        f"error: the arguments are not a JSON object ({exc}); send the call"
        " again"
    )
  try:
    if name == "bash":
      result = await session.exec(args["command"])
      return clip(f"exit code {result['exit_code']}\n{result['output']}")
    if name == "read_file":
      return clip(
          (await session.read_file(args["path"])).decode("utf-8", "replace")
      )
    if name == "write_file":
      size = await session.write_file(args["path"], args["content"])
      state.written[args["path"]] = size
      return f"wrote {size} bytes to {args['path']}"
    if name == "calc" and CFG.calc_tool:
      return calc.evaluate(args.get("expression"), args.get("to"))
    if name == "mcp_find" and state.catalog:
      return state.catalog.find(str(args.get("query", "")))
    if name == "mcp_call" and state.catalog:
      return await state.catalog.call(str(args.get("tool", "")), args.get("arguments"))
    return f"error: there is no tool named {name}"
  # ValueError: content with an unpaired surrogate
  except (taskbridge.TaskError, KeyError, ValueError) as exc:
    return f"error: {type(exc).__name__}: {exc}"


async def recover(session, messages, exc, waits, until):
  """Handles a failed model call and returns whether to retry."""
  status = getattr(exc, "status_code", None)  # None: no HTTP answer
  if status == 400 and CONTEXT_FULL.search(str(exc)):
    return await shorten(session, messages)
  wait = next(waits, None)
  if wait is None or not (
      status is None or status in (408, 409, 429) or status >= 500
  ):
    return False
  left = session.time_left()
  if left is not None and left > until:
    wait = min(wait, left - until)
  await session.log(
      f"model call failed ({str(exc)[:200]}); again in {wait:.0f} s"
  )
  await asyncio.sleep(wait)
  return True


async def shorten(session, messages):
  """Truncates the older half of long tool results to `CUT_KEEP` characters."""
  long = [
      n
      for n, m in enumerate(messages)
      if m["role"] == "tool" and len(m["content"]) > 2 * CUT_KEEP
  ]
  if not long:
    return False
  cut = long[: max(1, len(long) // 2)]
  for n in cut:
    messages[n]["content"] = (
        messages[n]["content"][:CUT_KEEP]
        + "\n[... cut to save context; run the tool again if needed]"
    )
  await session.log(f"context full: cut {len(cut)} old tool results")
  return True


async def check(state) -> deliverables.Report | None:
  """Runs the deliverable check, bounded in time; None if it failed."""
  try:
    return await asyncio.wait_for(
        deliverables.check(state.session, state.targets), CHECK_TIMEOUT_SEC
    )
  except (asyncio.TimeoutError, taskbridge.TaskError) as exc:
    await events.emit(state.session, "check_failed", error=str(exc)[:300])
    return None


async def after_answer(state) -> str | None:
  """Called when the model wants to finish; returns a message to keep going.

  The deliverable check runs first (cheap and deterministic), up to
  `max_fix_rounds` times; the checklist review runs once, after it.
  """
  session = state.session
  if (
      CFG.deliverable_check
      and state.wanted
      and state.fixes < CFG.max_fix_rounds
      and state.room(FIX_MIN_SEC)
  ):
    report = await check(state)
    if report is not None:
      # warnings alone send the model back only once
      act = bool(report.issues) or (bool(report.warnings) and state.fixes == 0)
      await events.emit(
          session,
          "deliverable_check",
          round=state.fixes + 1,
          issues=report.issues,
          warnings=report.warnings,
          sent_back=act,
      )
      if act:
        state.fixes += 1
        return deliverables.feedback(report)
  if CFG.self_review and not state.reviewed and state.room(REVIEW_MIN_SEC):
    state.reviewed = True
    items = checklist.extract(session.instruction)
    await events.emit(session, "self_review", items=len(items))
    return checklist.review_prompt(items, state.wanted)
  return None


async def early_draft(state) -> str | None:
  """At the set share of the time, a nudge if no deliverable exists yet."""
  if (
      not CFG.early_draft
      or state.drafted
      or not state.wanted
      or not state.total
  ):
    return None
  left = state.session.time_left()
  if left is None or (state.total - left) / state.total < CFG.early_draft_at:
    return None
  state.drafted = True
  report = await check(state)
  if report is None:
    return None
  missing = [i for i in report.issues if "does not exist" in i or "no new" in i]
  await events.emit(state.session, "early_draft", missing=missing)
  if not missing:
    return None
  return (
      "\n[Half of the time is used and these deliverables do not exist yet: "
      + "; ".join(missing)
      + ". Write a first complete version of each now, then refine it.]"
  )


async def finish(state, text: str) -> str:
  """The final message, with the deliverables listed when the model left any out."""
  session = state.session
  report = None
  if CFG.summary:
    if state.wanted:
      report = await check(state)
    # Only paths the task names are listed: files the model wrote elsewhere
    # may be scratch work.
    present = report.present if report is not None else []
    missing = [i for i in (report.issues if report else []) if "does not exist" in i]
    text = summary.complete(text, present, missing)
    session.final_message = text
  await events.emit(
      session,
      "finish",
      config=CFG.name,
      turns=state.turns,
      fixes=state.fixes,
      reviewed=state.reviewed,
      drafted=state.drafted,
      issues_left=None if report is None else len(report.issues),
      seconds=round(time.monotonic() - state.started),
  )
  return text


async def solve(session):
  """Runs the guarded tool-calling loop on `session` until completion."""
  state = State(session)
  await events.emit(session, "start", config=CFG.name, model=MODEL)
  if CFG.deliverable_check or CFG.early_draft or CFG.summary:
    try:
      state.targets = await deliverables.start(
          session, session.instruction, session.workdir
      )
    except (taskbridge.TaskError, ValueError) as exc:
      await events.emit(session, "targets_failed", error=str(exc)[:300])
    await events.emit(
        session,
        "targets",
        deliverables=state.wanted,
        inputs=[t.path for t in state.targets if not t.deliverable],
    )
  tools = list(TOOLS)
  system = SYSTEM.format(workdir=session.workdir)
  if CFG.deliverable_check and state.wanted:
    system += SYSTEM_DELIVERABLES.format(
        paths="\n".join(f"- {p}" for p in state.wanted)
    )
  if CFG.calc_tool:
    tools.append(calc.TOOL)
    system += SYSTEM_CALC
  if CFG.mcp_tools and session.mcp_servers:
    state.catalog = mcp.Catalog(session)
    await state.catalog.start()
    await events.emit(
        session,
        "mcp",
        tools=len(state.catalog.tools),
        errors=state.catalog.errors,
    )
    if state.catalog.tools:
      tools += mcp.TOOLS
      system += state.catalog.prompt()

  messages = [
      {"role": "system", "content": system},
      {"role": "user", "content": session.instruction},
  ]
  # head: the start of an answer cut off at the output limit
  nudges, head, waits = 0, "", iter(RETRY_WAITS)
  while True:
    left = session.time_left()  # None when the task has no time limit
    wrap_up = left is not None and left < WRAP_UP_SEC
    if wrap_up and messages[-1:] != [WRAP_UP]:  # asked once, also on a retry
      messages.append(dict(WRAP_UP))
    try:  # a call still running when the wrap-up starts is stopped
      reply = await asyncio.wait_for(
          client.chat.completions.create(
              model=MODEL,
              messages=marked(messages),
              tools=tools,
              tool_choice="none" if wrap_up else "auto",
              reasoning_effort=EFFORT,
              max_completion_tokens=MAX_OUTPUT_TOKENS,
          ),
          None if left is None or wrap_up else left - WRAP_UP_SEC,
      )
    except asyncio.TimeoutError:
      continue
    except openai.APIError as exc:
      if await recover(session, messages, exc, waits, WRAP_UP_SEC):
        continue
      raise
    waits = iter(RETRY_WAITS)
    state.turns += 1
    if reply.usage:
      details = getattr(reply.usage, "prompt_tokens_details", None)
      await session.usage(
          MODEL,
          reply.usage.prompt_tokens,
          reply.usage.completion_tokens,
          getattr(details, "cached_tokens", 0) or 0,
      )
    message, cut = (
        reply.choices[0].message,
        reply.choices[0].finish_reason == "length",
    )
    text = head + (message.content or "")
    if text:
      # what taskbridge sends if the time runs out first
      session.final_message = text
    # Send the message back as the endpoint returned it: Gemini refuses a tool
    # call that comes back without its thought signature.
    turn = message.model_dump(exclude_none=True)
    if wrap_up or not message.tool_calls:
      if wrap_up or (message.content and not cut) or nudges == MAX_NUDGES:
        follow = None if wrap_up else await after_answer(state)
        if follow:
          nudges, head = 0, ""
          messages.append(turn)
          messages.append({"role": "user", "content": follow})
          continue
        return await finish(state, session.final_message)
      nudges, head = nudges + 1, text
      if message.content:  # cut off at the output limit
        messages.append(turn)
      messages.append({
          "role": "user",
          "content": (
              "Your reply was cut off; continue where it stopped."
              if cut
              else "Continue the task, and finish with your summary."
          ),
      })
      continue
    nudges, head = 0, ""
    messages.append(turn)
    for call in turn["tool_calls"]:
      await session.log(
          f"{call['function']['name']} {call['function']['arguments'][:200]}"
      )
      content = await run_tool(state, call["function"])
      messages.append(
          {"role": "tool", "tool_call_id": call["id"], "content": content}
      )
    nudge = await early_draft(state)
    if nudge:
      messages[-1]["content"] += nudge
    if left is not None:
      messages[-1][
          "content"
      ] += f"\n[{int(session.time_left() // 60)} minutes left]"
