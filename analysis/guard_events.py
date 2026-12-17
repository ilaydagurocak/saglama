"""What did the guards do in a run? Counts per task, joined with the scores.

  python analysis/guard_events.py runs/full-gemini-3.8-flash-20261220-101500

Reads the `[saglama] {json}` lines the harness logs (guards/events.py) from
each trial's agent/ folder and writes analysis/out/guards-<run>.csv with, per
task: how many deliverable checks ran and sent the model back, the first
issues found, whether the review ran, the early-draft nudge, the issues still
open at the end, and the task's score.
"""

from __future__ import annotations

import argparse
import csv
import json
import pathlib
import sys

import common

MARK = "[saglama] {"


def events_in(folder: pathlib.Path) -> list[dict]:
  seen, out = set(), []
  decoder = json.JSONDecoder()
  for f in sorted(folder.rglob("*")):
    if not f.is_file() or f.stat().st_size > 50 * 2**20:
      continue
    try:
      text = f.read_text(encoding="utf-8", errors="replace")
    except OSError:
      continue
    start = text.find(MARK)
    while start != -1:
      try:
        record, _ = decoder.raw_decode(text, start + len(MARK) - 1)
      except ValueError:
        record = None
      if isinstance(record, dict):
        key = (record.get("t"), record.get("event"))
        if key not in seen:
          seen.add(key)
          out.append(record)
      start = text.find(MARK, start + 1)
  return sorted(out, key=lambda r: r.get("t") or 0)


def main() -> int:
  ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
  ap.add_argument("run", help="an eval/run.py output folder")
  args = ap.parse_args()
  run = common.load(args.run)
  rows = []
  for task in run.tasks:
    trial = run.path / task["trial"] if task.get("trial") else None
    agent = trial / "agent" if trial else None
    events = events_in(agent) if agent and agent.is_dir() else []
    checks = [e for e in events if e.get("event") == "deliverable_check"]
    finish = next((e for e in reversed(events) if e.get("event") == "finish"), {})
    draft = next((e for e in events if e.get("event") == "early_draft"), None)
    rows.append({
        "task": task["id"],
        "score": task.get("score"),
        "status": task.get("status"),
        "deliverables_found": len(next((e.get("deliverables") or [] for e in events if e.get("event") == "targets"), [])),
        "checks": len(checks),
        "sent_back": sum(1 for e in checks if e.get("sent_back")),
        "first_issues": " | ".join((checks[0].get("issues") or [])[:3]) if checks else "",
        "early_draft_missing": len(draft.get("missing") or []) if draft else "",
        "reviewed": finish.get("reviewed", ""),
        "issues_left": finish.get("issues_left", ""),
        "turns": finish.get("turns", ""),
        "events": len(events),
    })
  common.OUT.mkdir(exist_ok=True)
  out = common.OUT / f"guards-{run.path.name}.csv"
  with open(out, "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]) if rows else ["task"])
    w.writeheader()
    w.writerows(rows)
  fired = [r for r in rows if r["sent_back"]]
  print(f"{len(rows)} tasks; the deliverable check sent the model back in {len(fired)}")
  for r in fired:
    print(f"  {r['task']}: score {r['score']}, issues left {r['issues_left']}: {r['first_issues'][:160]}")
  if not any(r["events"] for r in rows):
    print("no [saglama] events found: is this a run of the Sağlama harness?")
  print(f"wrote {out}")
  return 0


if __name__ == "__main__":
  sys.exit(main())
