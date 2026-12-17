"""A requirement checklist pulled from the task instruction.

Engineering tasks bury requirements in long briefs: numbered items, bullet
lists, and sentences with "must" or "shall". Agents tend to satisfy the first
few and forget the rest. The self-review step hands the model this list, in the
instruction's own words, and asks it to check each item against its files.
"""

from __future__ import annotations

import re

ITEM = re.compile(r"^\s*(?:\d{1,2}[.)]|[a-z][.)]|[-*•])\s+(.+)$")
DEMAND = re.compile(
    r"\b(must|shall|should|required?|requires|include|includes|ensure|"
    r"provide|state|report|list|show|verify|confirm|identify|specify)\b",
    re.IGNORECASE,
)
SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z(])")
MAX_ITEMS = 25
MAX_CHARS = 220


def _clip(text: str) -> str:
  text = " ".join(text.split())
  return text if len(text) <= MAX_CHARS else text[: MAX_CHARS - 1] + "…"


def extract(instruction: str) -> list[str]:
  """Lists the instruction's requirements, in order and without repeats."""
  items: list[str] = []
  seen: set[str] = set()

  def add(text: str) -> None:
    text = _clip(text)
    key = text.lower()
    if len(text) >= 12 and key not in seen:
      seen.add(key)
      items.append(text)

  for line in instruction.splitlines():
    match = ITEM.match(line)
    if match:
      add(match.group(1))
      continue
    for sentence in SENTENCE.split(line.strip()):
      if DEMAND.search(sentence):
        add(sentence)
  return items[:MAX_ITEMS]


def review_prompt(items: list[str], deliverables: list[str]) -> str:
  """The one-time review message sent before the model may finish."""
  lines = [
      "Before you finish, review your work against the task. For each item"
      " below, check the deliverable files (open them; do not rely on memory)."
      " Fix anything missing or wrong, then reply with your final summary.",
  ]
  if deliverables:
    lines.append("Deliverables the task names:")
    lines += [f"- {d}" for d in deliverables]
  if items:
    lines.append("Requirements, in the task's words:")
    lines += [f"{n}. {item}" for n, item in enumerate(items, 1)]
  lines.append(
      "Also check units (convert before comparing), that every number you"
      " report is computed, not guessed, and that each file is in the format the"
      " task asks for."
  )
  return "\n".join(lines)
