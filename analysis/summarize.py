"""Compare dev-set runs: one row per run, one column per task.

  python analysis/summarize.py runs/* --dev-set ../ple/eval/dev_set.yaml \
      --prices analysis/prices.csv

Writes analysis/out/summary.md (the tables for the writeup), summary.csv and
per_task.csv, and prints the summary table.
"""

from __future__ import annotations

import argparse
import csv
import statistics
import sys

import common


def main() -> int:
  ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
  ap.add_argument("runs", nargs="+", help="eval/run.py output folders")
  ap.add_argument("--dev-set", help="eval/dev_set.yaml of the PLE repo (adds disciplines)")
  ap.add_argument("--prices", help="CSV of USD per million tokens (analysis/prices.example.csv)")
  args = ap.parse_args()

  runs = common.load_all(args.runs)
  if not runs:
    print("no results.json found in the given folders", file=sys.stderr)
    return 1
  domain = common.domains(args.dev_set)
  table = common.prices(args.prices)
  common.OUT.mkdir(exist_ok=True)
  disciplines = sorted(set(domain.values()))

  rows = []
  for r in runs:
    tok = r.tokens()
    by_domain = {}
    for d in disciplines:
      scores = [t["score"] for t in r.tasks if domain.get(t["id"]) == d]
      by_domain[d] = statistics.mean(scores) if scores else None
    usd = common.cost(r, table)
    rows.append({
        "run": r.label,
        "model": r.model,
        "score": r.score,
        "measured": sum(1 for t in r.tasks if t.get("measured")),
        "tasks": len(r.tasks),
        "input_tokens": tok["input"],
        "cached_tokens": tok["cache"],
        "output_tokens": tok["output"],
        "usd": usd,
        "judge": r.judge,
        **{f"{d} score": v for d, v in by_domain.items()},
    })

  with open(common.OUT / "summary.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)

  task_ids = sorted({t["id"] for r in runs for t in r.tasks})
  with open(common.OUT / "per_task.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["task", "discipline"] + [r.label for r in runs])
    for tid in task_ids:
      scores = []
      for r in runs:
        match = [t for t in r.tasks if t["id"] == tid]
        scores.append("" if not match else f"{match[0]['score']:.3f}")
      w.writerow([tid, domain.get(tid, "")] + scores)

  def fmt(v, digits=3):
    return "–" if v is None else (f"{v:.{digits}f}" if isinstance(v, float) else str(v))

  head = ["Run", "Model", "Dev score", "Measured", "Tokens in / cached / out", "Est. USD"]
  head += disciplines
  lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
  for row in rows:
    cells = [
        row["run"], row["model"], fmt(row["score"]), f"{row['measured']}/{row['tasks']}",
        f"{row['input_tokens']:,} / {row['cached_tokens']:,} / {row['output_tokens']:,}",
        fmt(row["usd"], 2),
    ] + [fmt(row[f"{d} score"]) for d in disciplines]
    lines.append("| " + " | ".join(cells) + " |")
  judges = sorted({r.judge for r in runs})
  lines.append("")
  lines.append(f"Judge model(s) for rubric tasks: {', '.join(judges)}.")
  if not table:
    lines.append("No prices given (--prices), so cost is not estimated.")
  text = "\n".join(lines)
  (common.OUT / "summary.md").write_text(text + "\n", encoding="utf-8")
  print(text)
  print(f"\nwrote {common.OUT}/summary.md, summary.csv, per_task.csv")
  return 0


if __name__ == "__main__":
  sys.exit(main())
