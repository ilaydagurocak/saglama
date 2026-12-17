"""Make sure the final message names every deliverable.

Rubric judges read the final message together with the deliverable files, and
the PLE docs ask harnesses to finish with "a clear summary of what you produced
and where the files live". Models often end with a vague "Done." This adds a
short, factual list of the deliverables that exist, with their sizes, when the
model's own summary leaves any of them out.
"""

from __future__ import annotations


def _size(n: int) -> str:
  for unit in ("bytes", "KB", "MB"):
    if n < 1024 or unit == "MB":
      return f"{n:.0f} {unit}" if unit == "bytes" else f"{n:.1f} {unit}"
    n /= 1024
  return f"{n} bytes"


def complete(text: str, present: list[tuple[str, int]], missing: list[str]) -> str:
  """Returns `text` with a deliverables list appended if it needs one."""
  text = (text or "").strip()
  unnamed = [(p, s) for p, s in present if p not in text]
  if not unnamed and not missing:
    return text or "Finished; see the deliverables in the task's output paths."
  lines = [text, ""] if text else []
  lines.append("Deliverables:")
  lines += [f"- {p} ({_size(s)})" if s else f"- {p}" for p, s in present]
  if missing:
    lines.append("Not delivered:")
    lines += [f"- {m}" for m in missing]
  return "\n".join(lines).strip()
