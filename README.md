# Sağlama

**A verification-first agent harness for [Physical-Engineering's Last Exam (PLE)](https://github.com/google-research/ple).**

*Sağlama* is Turkish for the check you do after a calculation: you work it out a second way to confirm the answer. This harness does that for an engineering agent. It takes the plain tool-calling loop of the PLE `minimal` sample and adds cheap guards that do not depend on the model. They check the agent's work before it may say "done". Each guard can be turned off with a flag, so its effect on the dev set can be measured on its own.

![Architecture](docs/figures/architecture.png)

> **Status:** the harness, its guards, offline tests (`tests/`), ablation scripts and analysis tools are complete. **No dev-set run yet:** `artifacts/` and every result in the writeup come from running `eval/run.py` (see [docs/KURULUM.md](docs/KURULUM.md)).

## Why these guards

PLE tasks are long, multi-file engineering jobs graded on exact deliverable paths. The organizers list how current agents fail: they misread drawing callouts, apply the wrong code clause, drop unit conversions, or quit early. Several of these failures can be caught without a smarter model:

| Guard | Flag (`env:` in `submission.yaml`) | What it does |
|---|---|---|
| Deliverable check | `SAGLAMA_DELIVERABLE_CHECK` | Pulls every path the instruction asks for, probes it at the start (an existing file is an input unless the text says to revise it), and checks it again before the model may finish. A deliverable must exist, be non-empty, have changed, and open as its format: docx/xlsx/pptx packages, PDF, IFC (STEP), JSON, CSV, Python syntax, and every file inside a `submission.zip`. It also warns about placeholder text (TODO, TBD) and spreadsheet formulas with no saved values, because a grader reading cell values sees blanks. Problems go back to the model, for up to `SAGLAMA_MAX_FIX_ROUNDS` (default 2) rounds. |
| Early draft | `SAGLAMA_EARLY_DRAFT` | When `SAGLAMA_EARLY_DRAFT_AT_PCT` (default 50) percent of the time is used, nudges the model if a deliverable still does not exist. |
| Checklist review | `SAGLAMA_SELF_REVIEW` | Runs once, before finishing. Lists the instruction's own requirements (numbered items, bullets, "must/shall" sentences) and asks the model to check each one against its files. |
| Unit calculator | `SAGLAMA_CALC_TOOL` | A `calc` tool backed by [Pint](https://pint.readthedocs.io). It evaluates expressions with units, including kip, ksi, psf, plf, gpm and MBH, and refuses conversions between different dimensions. Pint's parser never runs Python code. |
| MCP tools | `SAGLAMA_MCP` | Exposes the task's applications (documents, spreadsheets, email, CAD) through two tools, `mcp_find` and `mcp_call`, instead of a catalog that can reach 500 KB. |
| Final summary | `SAGLAMA_SUMMARY` | Lists every deliverable with its size in the final message, which rubric judges read, whenever the model's own summary leaves one out. |

`SAGLAMA_PRESET=baseline` turns everything off. That leaves the PLE `minimal` loop unchanged, which is the control for every ablation. Every guard decision is logged as a `[saglama] {json}` line, so the failure analysis can count what fired and what it fixed.

## Repository layout

```
submission.yaml     entry config: model, install, serve, SAGLAMA_* flags
serve.py            WebSocket endpoint → harness.solve
harness.py          the agent loop (from PLE minimal) with the guard hooks
taskbridge.py       PLE serve protocol (unchanged copy)
guards/             deliverables, formats, checklist, calc, mcp, summary, events, config
tests/              offline tests: a scripted model + a local evaluator, no Docker needed
scripts/ablate.py   run one variant on the dev set without touching artifacts/
scripts/final_run.sh  kit check → full dev run → artifact validation
analysis/           summarize runs, guard-event counts, the writeup's figures
docs/               setup guide (TR), 19-day plan (TR), ablations, failure taxonomy, writeup template, figures
```

## Running it

Full setup, in Turkish: **[docs/KURULUM.md](docs/KURULUM.md)**. In short, with the [PLE repo](https://github.com/google-research/ple) cloned next to this one:

```bash
pip install -r requirements.txt pytest && python -m pytest -q tests/   # offline, a few seconds

cd ../ple
uv run python -m kit check ../saglama --env-file local.env            # build, model, smoke, MCP
uv run python eval/run.py ../saglama --env-file local.env --tasks lv-cable-sizing
```

Ablations (results go to `runs/`, which git ignores; `artifacts/` is left as it is):

```bash
python scripts/ablate.py --ple ../ple --env-file ../ple/local.env --variant baseline
python scripts/ablate.py --ple ../ple --env-file ../ple/local.env --variant deliv
python scripts/ablate.py --ple ../ple --env-file ../ple/local.env --variant full
python analysis/summarize.py runs/* --dev-set ../ple/eval/dev_set.yaml --prices analysis/prices.csv
python analysis/guard_events.py runs/<full run>
uv run --with matplotlib python analysis/plots.py runs/* --prices analysis/prices.csv --failures notes/failures.csv
```

See [docs/ABLATIONS.md](docs/ABLATIONS.md) for the experiment matrix.

## Results

*To be filled from the dev-set runs: dev score per variant and per model, tokens and cost, and the failure breakdown (docs/WRITEUP_TEMPLATE.md).*

## Fair play

The guards read only the task instruction and the files the harness itself can see in the task container. They never use dev-set graders, reference files, `artifacts/`, or task IDs, and nothing branches on a specific task. The final `artifacts/` must come from `eval/run.py` running this harness with the `model_api` in `submission.yaml` (`scripts/final_run.sh`).

## License

Apache 2.0 (see [LICENSE](LICENSE) and [NOTICE](NOTICE)). `taskbridge.py` and the loop in `harness.py` come from [google-research/ple](https://github.com/google-research/ple), © 2026 Google LLC, Apache 2.0. Changes are described at the top of `harness.py`.
