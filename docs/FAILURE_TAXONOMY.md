# Failure taxonomy

Label every dev task that does not reach full marks with **one main category** (the first thing that went wrong) in `notes/failures.csv` (columns: `run,task,category,notes`; see `analysis/failures.example.csv`). `notes/` is git-ignored, so labeling after the final run does not change the harness digest. Evidence comes from the trial folder: `runs/<run>/attempt1/jobs/dev/<task>__*/agent/` (transcript, serve log, trajectory) and `verifier/` (grader output).

The first five categories are the failure modes the PLE organizers name. The rest are what an agent harness adds.

| Category | Use it when | Typical evidence | Guard that targets it |
|---|---|---|---|
| `misread drawing` | A value, dimension, callout or schedule entry was read wrongly from a drawing or PDF | Wrong input number in the calc vs. the sheet | none (a possible next step) |
| `wrong code clause` | The wrong standard, edition, table or clause was applied | Memo cites the wrong clause, or the right one with the wrong factor | review (partly) |
| `unit error` | A unit was dropped or mixed (kip vs kN, psf vs kPa, kcmil vs mm²) | Result off by a unit factor | calc |
| `stopped early` | The agent finished with work left, or ran out of time without the main deliverable | Short run, deliverable thin or missing, `done` long before the limit | early draft, review |
| `missing deliverable` | A required file or folder was not written, or written at the wrong path | Deliverable check issues, grader "file not found" | deliverable check |
| `wrong format` | The file exists but does not open as required (text written as .docx, broken zip, formulas without values) | Deliverable check problems or warnings | deliverable check |
| `requirement missed` | The deliverable exists but leaves out something the instruction asked for | Rubric item scored 0; item visible in the instruction | review |
| `wrong engineering judgment` | Inputs and method look right, but the decision or design is wrong | Grader disagrees on the conclusion | none |
| `tool / environment` | Failed MCP calls, missing library in the container, command timeouts | Errors in the transcript | MCP tools (partly) |
| `harness error` | Crash, protocol problem or model API error that ended the task | `harness:` status in results.json | none |
| `grader / judge noise` | The work looks right, and a regrade or a second judge disagrees | Different score on `eval/run.py --artifacts` | none |

## How to use it in the writeup

- **Figure 3** (required): failure breakdown on the 29 dev tasks, made with `analysis/plots.py --failures notes/failures.csv`.
- For each guard, report two things: how often it fired (`analysis/guard_events.py`), and whether those tasks scored better than in the baseline (`per_task.csv`).
- Include **ideas that failed**: a guard that fired often but did not move the score is a useful, non-obvious finding (rubric item 1).
