"""Structured logging of what the guards do, for the failure analysis.

Every guard decision is written as one line `[saglama] {json}` to the task's
run log (through the protocol's `log` message) and to standard output (the
serve log). `analysis/guard_events.py` collects these lines from a dev-set run
to count how often each guard fired and whether the task then scored better.
"""

from __future__ import annotations

import json
import sys
import time
from typing import Any

PREFIX = "[saglama]"


async def emit(session: Any, kind: str, **data: Any) -> None:
  """Logs one guard event; never raises."""
  record = {"t": round(time.time(), 1), "event": kind, **data}
  line = f"{PREFIX} {json.dumps(record, ensure_ascii=False, default=str)}"
  print(line, flush=True, file=sys.stdout)
  try:
    await session.log(line[:4000])
  except Exception:  # pylint: disable=broad-except
    pass
