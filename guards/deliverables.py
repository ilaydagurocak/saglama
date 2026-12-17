"""Find the deliverables a task asks for, and check them before finishing.

Graders read exact paths. The most common silent failure of an agent is to
finish with a deliverable missing, empty, in the wrong place, or in a format
that does not open. This module:

1. Pulls candidate file and folder paths out of the task instruction (only the
   instruction: the harness never looks at graders or task-specific answers).
2. Probes them once at the start, so paths that already exist are known to be
   inputs unless the instruction says to write or revise them.
3. At the end, probes them again and opens each deliverable to check its
   format (`formats.py`), returning plain-language issues for the model.
"""

from __future__ import annotations

import dataclasses
import posixpath
import re
import shlex
from typing import Any

from guards import formats

# Extensions an engineering deliverable is likely to have.
EXTENSIONS = (
    "md|txt|csv|json|yaml|yml|py|html|htm|xml|docx|xlsx|xlsm|pptx|pdf|ifc|dxf"
    "|dwg|png|svg|jpg|jpeg|zip|tex|rst|ipynb|log"
)
FILE_PATH = re.compile(
    # at least one "/": a bare file name does not say which folder it goes in
    r"(?<![\w/.\-])((?:/|\./)?(?:[\w.\-]+/)+[\w\-][\w.\-]*\.(?:" + EXTENSIONS + r"))(?![\w/\-])",
    re.IGNORECASE,
)
DIR_PATH = re.compile(r"(?<![\w/.\-])(/(?:[\w.\-]+/)+)(?![\w.\-])")
# Words that say a path is something to produce or change.
OUTPUT_WORDS = re.compile(
    r"\b(write|writes|written|save|saved|deliver|deliverables?|produce|create|"
    r"submit|output|outputs|export|generate|place|put|issue|prepare|store|"
    r"provide|update|revise|edit|modify|record|draft|return|upload|attach)\b",
    re.IGNORECASE,
)
CONTEXT_CHARS = 160
READ_LIMIT = 8 * 2**20  # open files up to this size to check their format
MAX_PATHS = 40


@dataclasses.dataclass
class Target:
  """One path the instruction mentions, and what we learned about it."""

  path: str
  is_dir: bool
  output_context: bool  # the words around it ask to write or change it
  existed: bool = False
  size: int = 0
  mtime: float = 0.0
  count: int = 0  # files in it, for folders

  @property
  def deliverable(self) -> bool:
    """Something to produce or change, rather than an input to read."""
    if self.is_dir:
      return self.output_context
    return self.output_context or not self.existed


def _context(text: str, start: int) -> str:
  """The text before a path, back to the previous paragraph break."""
  before = text[max(0, start - CONTEXT_CHARS) : start]
  return before.split("\n\n")[-1]


def _in_deliverables_list(text: str, start: int) -> bool:
  """Whether the path sits in a list headed by 'deliverables' or 'outputs'."""
  block = text[max(0, start - 600) : start].split("\n\n")[-1]
  lines = block.splitlines()
  return any(re.search(r"deliverable|output", l, re.I) for l in lines[:-1][-6:])


def extract(instruction: str, workdir: str) -> list[Target]:
  """Lists the file and folder paths that `instruction` mentions."""
  found: dict[str, Target] = {}
  for pattern, is_dir in ((FILE_PATH, False), (DIR_PATH, True)):
    for match in pattern.finditer(instruction):
      raw = match.group(1)
      if raw.startswith(("http:", "https:")) or "://" in instruction[max(0, match.start() - 8) : match.start()]:
        continue
      path = posixpath.normpath(posixpath.join(workdir or "/", raw))
      if path in ("/", ".") or path.startswith(("/proc", "/dev", "/sys", "/usr", "/etc", "/bin")):
        continue
      if is_dir and any(p.startswith(path + "/") for p in found):
        # a folder that only appears as part of a file path: keep the file
        if not OUTPUT_WORDS.search(_context(instruction, match.start())):
          continue
      output = bool(OUTPUT_WORDS.search(_context(instruction, match.start()))) or (
          _in_deliverables_list(instruction, match.start())
      )
      key = path
      if key in found:
        found[key].output_context |= output
        continue
      found[key] = Target(path=path, is_dir=is_dir, output_context=output)
      if len(found) >= MAX_PATHS:
        return list(found.values())
  return list(found.values())


def _probe_command(targets: list[Target]) -> str:
  quoted = " ".join(shlex.quote(t.path) for t in targets)
  return (
      f"for p in {quoted}; do "
      'if [ -d "$p" ]; then '
      'n=$(find "$p" -type f 2>/dev/null | wc -l); '
      "m=$(find \"$p\" -type f -printf '%T@\\n' 2>/dev/null | sort -n | tail -1); "
      "printf 'D\\t%s\\t%s\\t%s\\n' \"$n\" \"${m:-0}\" \"$p\"; "
      'elif [ -e "$p" ]; then '
      "printf 'F\\t%s\\t%s\\t%s\\n' \"$(stat -c %s \"$p\" 2>/dev/null || echo 0)\" "
      "\"$(stat -c %Y \"$p\" 2>/dev/null || echo 0)\" \"$p\"; "
      "else printf 'M\\t0\\t0\\t%s\\n' \"$p\"; fi; done"
  )


def _parse_probe(output: str) -> dict[str, tuple[str, int, float]]:
  seen = {}
  for line in output.splitlines():
    parts = line.split("\t")
    if len(parts) != 4 or parts[0] not in ("D", "F", "M"):
      continue
    try:
      seen[parts[3]] = (parts[0], int(float(parts[1] or 0)), float(parts[2] or 0))
    except ValueError:
      continue
  return seen


async def probe(session: Any, targets: list[Target]) -> dict[str, tuple[str, int, float]]:
  """Stats every target in the task container with one command."""
  if not targets:
    return {}
  result = await session.exec(_probe_command(targets), timeout_sec=60)
  return _parse_probe(result.get("output") or "")


async def start(session: Any, instruction: str, workdir: str) -> list[Target]:
  """Extracts the targets and records their state before any work."""
  targets = extract(instruction, workdir)
  seen = await probe(session, targets)
  for t in targets:
    kind, size, mtime = seen.get(t.path, ("M", 0, 0.0))
    t.existed = kind != "M"
    if kind == "D":
      t.count, t.mtime = size, mtime
    elif kind == "F":
      t.size, t.mtime = size, mtime
  return targets


@dataclasses.dataclass
class Report:
  """What the end-of-task check found."""

  issues: list[str]  # things to fix: missing, empty, unreadable, unchanged
  warnings: list[str]  # things to look at: placeholders, formulas, short text
  present: list[tuple[str, int]]  # (path, size) of deliverables that exist

  @property
  def ok(self) -> bool:
    return not self.issues


async def check(session: Any, targets: list[Target]) -> Report:
  """Probes every deliverable again and opens the files to check them."""
  wanted = [t for t in targets if t.deliverable]
  report = Report(issues=[], warnings=[], present=[])
  if not wanted:
    return report
  seen = await probe(session, wanted)
  for t in wanted:
    kind, size, mtime = seen.get(t.path, ("M", 0, 0.0))
    if t.is_dir:
      if kind != "D":
        report.issues.append(f"{t.path} (a folder the task asks for) does not exist")
      elif size <= t.count and mtime <= t.mtime:
        report.issues.append(f"{t.path} has no new or changed files")
      else:
        report.present.append((t.path, size))
      continue
    if kind == "M":
      sure = "the task asks for it" if t.output_context else "the task mentions it"
      report.issues.append(f"{t.path} does not exist ({sure})")
      continue
    if kind == "D":
      report.issues.append(f"{t.path} is a folder, but the task names a file")
      continue
    if t.existed and t.output_context and size == t.size and mtime <= t.mtime:
      report.issues.append(f"{t.path} has not been changed since the task started")
      continue
    report.present.append((t.path, size))
    if size == 0:
      report.issues.append(f"{t.path} is empty")
      continue
    if size > READ_LIMIT:
      continue
    try:
      data = await session.read_file(t.path)
    except Exception as exc:  # pylint: disable=broad-except
      report.warnings.append(f"{t.path}: could not read it back ({exc})")
      continue
    problems, warnings = formats.check(t.path, data)
    report.issues += [f"{t.path}: {p}" for p in problems]
    report.warnings += [f"{t.path}: {w}" for w in warnings]
  return report


def feedback(report: Report) -> str:
  """The message that sends the model back to work."""
  lines = ["Before you finish, the deliverable check found problems:"]
  lines += [f"- {i}" for i in report.issues]
  if report.warnings:
    lines.append("Also worth a look:")
    lines += [f"- {w}" for w in report.warnings]
  lines.append(
      "Fix what applies (a path the task only mentions in passing may not be a"
      " deliverable), open each file again to confirm it, then reply with your"
      " final summary."
  )
  return "\n".join(lines)
