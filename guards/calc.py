"""A unit-aware calculator offered to the model as a tool.

Dropped or mixed-up unit conversions are one of the failure modes the PLE
organizers name. Engineering briefs mix kip, kN, psf, kPa, ft, m, gpm and l/s
freely. This tool evaluates an expression with its units attached (using Pint,
whose parser never runs Python code) and refuses to convert between units that
do not match dimensionally, which turns a silent unit error into a visible one.
"""

from __future__ import annotations

import functools

TOOL = {
    "type": "function",
    "function": {
        "name": "calc",
        "description": (
            "Evaluate an arithmetic expression with units and optionally convert"
            " the result, e.g. expression '1200 kip*ft / (36 ksi)', to 'inch**3';"
            " '25 psf * 30 ft * 60 ft', to 'kN'; '0.5 * 1.2 kg/m**3 * (40 m/s)**2',"
            " to 'Pa'. Supports + - * / ** and parentheses; write powers with **"
            " and square roots as **0.5. Refuses conversions between units of"
            " different dimensions. Use it to check every unit conversion."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "expression": {"type": "string"},
                "to": {
                    "type": "string",
                    "description": "Target unit (optional), e.g. 'kN*m'",
                },
            },
            "required": ["expression"],
        },
    },
}
MAX_CHARS = 500


@functools.lru_cache(maxsize=1)
def _registry():
  import pint  # pylint: disable=import-outside-toplevel

  ureg = pint.UnitRegistry(autoconvert_offset_to_baseunit=True)
  # US engineering shorthand Pint does not define by default.
  for line in (
      "kip = 1000 * pound_force = kips",
      "ksi = kip / inch ** 2",
      "psf = pound_force / foot ** 2",
      "plf = pound_force / foot",
      "klf = kip / foot",
      "ksf = kip / foot ** 2",
      "pcf = pound / foot ** 3",
      "gpm = gallon / minute",
      "cfm = foot ** 3 / minute",
      "MBH = 1000 * BTU / hour",
  ):
    try:
      ureg.define(line)
    except Exception:  # pylint: disable=broad-except
      pass  # already defined in this Pint version
  return ureg


def _format(quantity) -> str:
  magnitude = quantity.magnitude
  try:
    text = f"{float(magnitude):.6g}"
  except (TypeError, ValueError):
    text = str(magnitude)
  units = f"{quantity.units:~P}" if str(quantity.units) != "dimensionless" else ""
  return f"{text} {units}".strip()


def evaluate(expression: str, to: str | None = None) -> str:
  """Returns the result as text, or a message starting with 'error:'."""
  if not isinstance(expression, str) or not expression.strip():
    return "error: give an expression, e.g. '12 ft * 3 m'"
  if len(expression) > MAX_CHARS or (to and len(to) > MAX_CHARS):
    return f"error: keep the expression under {MAX_CHARS} characters"
  ureg = _registry()
  import pint  # pylint: disable=import-outside-toplevel

  try:
    value = ureg.parse_expression(expression)
    if not hasattr(value, "units"):
      value = ureg.Quantity(value)
    if to and to.strip():
      value = value.to(to.strip())
    else:
      value = value.to_reduced_units()
    base = value.to_base_units()
  except pint.DimensionalityError as exc:
    return (
        f"error: the units do not match: {exc}. Check the expression for a"
        " missing or wrong unit before converting."
    )
  except (pint.UndefinedUnitError, pint.errors.DefinitionSyntaxError) as exc:
    return f"error: unknown unit: {exc}"
  except Exception as exc:  # pylint: disable=broad-except
    return f"error: could not evaluate it: {type(exc).__name__}: {exc}"
  dims = str(value.dimensionality) if not value.dimensionless else "dimensionless"
  return f"{_format(value)}   (SI: {_format(base)}; dimensions: {dims})"
