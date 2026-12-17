"""The writeup's figures: score vs. cost, and the failure breakdown.

  uv run --with matplotlib python analysis/plots.py runs/* \
      --prices analysis/prices.csv --failures notes/failures.csv

- analysis/out/score_vs_cost.png: dev score against estimated USD per run (or
  against total tokens, without --prices), one point per run.
- analysis/out/failures.png: with --failures, the categories you labeled (see
  docs/FAILURE_TAXONOMY.md); without it, an automatic outcome breakdown
  (solved, partial, scored 0, timeout, harness error, not measured).
"""

from __future__ import annotations

import argparse
import collections
import csv
import sys

import common


def outcome(task: dict) -> str:
  status, kind = str(task.get("status") or ""), task.get("kind")
  if not task.get("measured"):
    return "not measured"
  if kind == "harness":
    return "timeout" if "Timeout" in status else "harness error"
  score = float(task.get("score") or 0)
  if score >= 0.95:
    return "solved (≥0.95)"
  return "scored 0" if score == 0 else "partial"


def main() -> int:
  ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
  ap.add_argument("runs", nargs="+")
  ap.add_argument("--prices", help="CSV of USD per million tokens")
  ap.add_argument("--failures", help="CSV you labeled: run,task,category,notes")
  args = ap.parse_args()
  import matplotlib  # pylint: disable=import-outside-toplevel

  matplotlib.use("Agg")
  import matplotlib.pyplot as plt  # pylint: disable=import-outside-toplevel

  runs = common.load_all(args.runs)
  if not runs:
    print("no results.json found", file=sys.stderr)
    return 1
  table = common.prices(args.prices)
  common.OUT.mkdir(exist_ok=True)

  # Figure: score vs cost
  fig, ax = plt.subplots(figsize=(7, 4.5), dpi=150)
  use_usd = all(common.cost(r, table) is not None for r in runs)
  models = sorted({r.model for r in runs})
  colors = plt.rcParams["axes.prop_cycle"].by_key()["color"]
  for r in runs:
    tok = r.tokens()
    x = common.cost(r, table) if use_usd else (tok["input"] + tok["output"]) / 1e6
    c = colors[models.index(r.model) % len(colors)]
    ax.scatter([x], [r.score], s=60, color=c, zorder=3)
    ax.annotate(r.label, (x, r.score), textcoords="offset points", xytext=(6, 4), fontsize=8)
  for i, m in enumerate(models):
    ax.scatter([], [], color=colors[i % len(colors)], label=m.split("/")[-1])
  ax.set_xlabel("Estimated cost of the dev run (USD)" if use_usd else "Tokens in the dev run (millions, input + output)")
  ax.set_ylabel("Dev score (mean over the tasks run)")
  ax.set_ylim(0, max(0.6, max(r.score for r in runs) * 1.15))
  ax.grid(alpha=0.3)
  ax.legend(title="model", fontsize=8, title_fontsize=8, loc="lower right", frameon=True)
  ax.set_title("Score vs. cost on the PLE dev set", fontsize=11)
  fig.tight_layout()
  fig.savefig(common.OUT / "score_vs_cost.png")
  plt.close(fig)

  # Figure: failure breakdown
  counts: dict[str, collections.Counter] = {}
  if args.failures:
    with open(args.failures, newline="", encoding="utf-8") as f:
      for row in csv.DictReader(f):
        if row.get("category"):
          counts.setdefault(row.get("run") or "run", collections.Counter())[row["category"].strip()] += 1
    title = "Failure categories on the dev set (labeled by hand)"
  else:
    for r in runs:
      counts[r.label] = collections.Counter(outcome(t) for t in r.tasks)
    title = "Outcome of each dev task"
  categories = sorted({c for cnt in counts.values() for c in cnt})
  labels = list(counts)
  fig, ax = plt.subplots(figsize=(8, 0.6 * len(labels) + 1.8), dpi=150)
  left = [0] * len(labels)
  for i, cat in enumerate(categories):
    vals = [counts[l][cat] for l in labels]
    ax.barh(labels, vals, left=left, color=colors[i % len(colors)], label=cat)
    left = [a + b for a, b in zip(left, vals, strict=True)]
  ax.set_xlabel("Tasks")
  ax.legend(fontsize=7, ncol=3, frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.25))
  ax.set_title(title, fontsize=11)
  ax.invert_yaxis()
  fig.tight_layout()
  fig.savefig(common.OUT / "failures.png", bbox_inches="tight")
  plt.close(fig)
  print(f"wrote {common.OUT}/score_vs_cost.png and failures.png")
  return 0


if __name__ == "__main__":
  sys.exit(main())
