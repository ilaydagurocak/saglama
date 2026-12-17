"""Feature flags for Sağlama's guard layers.

Every guard can be switched on or off with an environment variable, so the
same harness runs every ablation: set the flags under `env:` in
`submission.yaml` (as quoted strings), or let `scripts/ablate.py` do it.

`SAGLAMA_PRESET=baseline` turns every guard off, which leaves the plain
tool-calling loop of the PLE `minimal` sample. Individual flags still override
the preset, so `SAGLAMA_PRESET=baseline` plus `SAGLAMA_DELIVERABLE_CHECK=1`
measures one guard on its own.
"""

from __future__ import annotations

import dataclasses
import os

TRUE = {"1", "true", "yes", "on"}
FALSE = {"0", "false", "no", "off"}


def _flag(env: dict[str, str], name: str, default: bool) -> bool:
  value = env.get(name)
  if value is None or not value.strip():
    return default
  value = value.strip().lower()
  if value in TRUE:
    return True
  if value in FALSE:
    return False
  raise ValueError(f"{name}={value!r}: use 1 or 0")


def _int(env: dict[str, str], name: str, default: int, low: int, high: int) -> int:
  value = env.get(name)
  if value is None or not value.strip():
    return default
  number = int(value)
  if not low <= number <= high:
    raise ValueError(f"{name}={number}: must be between {low} and {high}")
  return number


@dataclasses.dataclass(frozen=True)
class Config:
  """Which guards run, read once from the environment."""

  deliverable_check: bool = True  # check deliverables before accepting "done"
  early_draft: bool = True  # nudge for a first draft at half time
  self_review: bool = True  # one checklist review before finishing
  calc_tool: bool = True  # offer the unit-aware calculator
  mcp_tools: bool = True  # offer the task's MCP tools (mcp_find, mcp_call)
  summary: bool = True  # make sure the final message lists every deliverable
  max_fix_rounds: int = 2  # feedback rounds the deliverable check may ask for
  early_draft_at: float = 0.5  # share of the time after which to nudge

  @property
  def name(self) -> str:
    """A short label for logs and result tables, e.g. `deliv+review+calc`."""
    parts = [
        label
        for label, on in (
            ("deliv", self.deliverable_check),
            ("draft", self.early_draft),
            ("review", self.self_review),
            ("calc", self.calc_tool),
            ("mcp", self.mcp_tools),
            ("summary", self.summary),
        )
        if on
    ]
    return "+".join(parts) or "baseline"


def from_env(env: dict[str, str] | None = None) -> Config:
  """Reads the guard flags from `env` (default: `os.environ`)."""
  env = dict(os.environ if env is None else env)
  preset = (env.get("SAGLAMA_PRESET") or "full").strip().lower()
  if preset not in ("full", "baseline"):
    raise ValueError(f"SAGLAMA_PRESET={preset!r}: use full or baseline")
  on = preset == "full"
  return Config(
      deliverable_check=_flag(env, "SAGLAMA_DELIVERABLE_CHECK", on),
      early_draft=_flag(env, "SAGLAMA_EARLY_DRAFT", on),
      self_review=_flag(env, "SAGLAMA_SELF_REVIEW", on),
      calc_tool=_flag(env, "SAGLAMA_CALC_TOOL", on),
      mcp_tools=_flag(env, "SAGLAMA_MCP", on),
      summary=_flag(env, "SAGLAMA_SUMMARY", on),
      max_fix_rounds=_int(env, "SAGLAMA_MAX_FIX_ROUNDS", 2, 0, 5),
      early_draft_at=_int(env, "SAGLAMA_EARLY_DRAFT_AT_PCT", 50, 10, 90) / 100,
  )
