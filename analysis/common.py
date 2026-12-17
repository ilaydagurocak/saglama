"""Reading dev-set runs written by the competition's eval/run.py."""

from __future__ import annotations

import csv
import dataclasses
import json
import pathlib
import re

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE / "out"


@dataclasses.dataclass
class Run:
  """One eval/run.py output folder (runs/<name>-<time>/)."""

  path: pathlib.Path
  label: str  # the ablation variant, or the folder name
  model: str
  score: float
  complete: bool
  judge: str
  tasks: list[dict]

  def tokens(self) -> dict[str, int]:
    total = {"input": 0, "cache": 0, "output": 0}
    for t in self.tasks:
      for k in total:
        total[k] += int((t.get("tokens") or {}).get(k) or 0)
    return total


def load(path: str | pathlib.Path) -> Run:
  path = pathlib.Path(path)
  data = json.loads((path / "results.json").read_text(encoding="utf-8"))
  label = path.name
  variant = path / "variant.txt"
  if variant.is_file():
    label = variant.read_text(encoding="utf-8").split()[0]
  return Run(
      path=path,
      label=label,
      model=str(data.get("model") or ""),
      score=float(data.get("score") or 0.0),
      complete=bool(data.get("complete")),
      judge=str(data.get("judge_model") or ""),
      tasks=list(data.get("tasks") or []),
  )


def load_all(paths: list[str]) -> list[Run]:
  runs = []
  for p in paths:
    if (pathlib.Path(p) / "results.json").is_file():
      runs.append(load(p))
  return runs


def domains(dev_set: str | None) -> dict[str, str]:
  """Task id -> discipline, read from eval/dev_set.yaml of the PLE repo."""
  if not dev_set:
    return {}
  found, current = {}, None
  for line in pathlib.Path(dev_set).read_text(encoding="utf-8").splitlines():
    m = re.match(r"^- id:\s*(\S+)", line)
    if m:
      current = m.group(1)
      continue
    m = re.match(r"^\s+domain:\s*(.+)$", line)
    if m and current:
      found[current] = m.group(1).strip()
  return found


def prices(path: str | None) -> dict[str, tuple[float, float, float]]:
  """model -> (input, cached input, output) in USD per million tokens."""
  if not path:
    return {}
  table = {}
  with open(path, newline="", encoding="utf-8") as f:
    for row in csv.DictReader(f):
      try:
        table[row["model"].strip()] = (
            float(row["input_usd_per_mtok"]),
            float(row["cached_input_usd_per_mtok"] or row["input_usd_per_mtok"]),
            float(row["output_usd_per_mtok"]),
        )
      except (KeyError, ValueError):
        continue  # a row without prices yet
  return table


def cost(run: Run, table: dict[str, tuple[float, float, float]]) -> float | None:
  """Estimated USD for the run, or None without a price for its model.

  Assumes, as the harness reports usage, that `input` counts every prompt
  token including the cached ones, and `cache` counts the cached share.
  """
  key = run.model.split("/")[-1]
  price = table.get(run.model) or table.get(key)
  if price is None:
    return None
  tok = run.tokens()
  fresh = max(tok["input"] - tok["cache"], 0)
  return (fresh * price[0] + tok["cache"] * price[1] + tok["output"] * price[2]) / 1e6
