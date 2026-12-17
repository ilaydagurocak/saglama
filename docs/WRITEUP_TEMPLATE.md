# Kaggle Writeup template (max 2,000 words)

> Put the GitHub repo URL under **Project Links**, and the 40-character commit SHA (`git rev-parse HEAD`) at the very top of the Writeup. Add a Media Gallery cover image (docs/figures/architecture.png works). The writeup must have three figures: (1) architecture, (2) score vs. cost, (3) failure breakdown on the 29 dev tasks. Write for an ML researcher with no civil, mechanical or electrical background, and put the headline finding near the top.

---

**Commit:** `<40-character SHA>`

# Sağlama: checking the work before "done" — a verification-first harness for PLE

## Headline (2–3 sentences)

*One sentence with the main number, e.g. "On the 29 dev tasks, model-independent guards raised Gemini 3.8 Flash from X to Y (+Z) for W% more tokens; most of the gain came from catching missing or unreadable deliverables, not from smarter reasoning."*

## 1. Approach (figure 1: architecture)

- Starting point: the PLE `minimal` loop, unchanged, as the control (`SAGLAMA_PRESET=baseline`).
- The guards and why each targets a named failure mode (one line each).
- Everything is switchable by flags, logged as events, and covered by offline tests.

## 2. Insight & failure analysis (25 pts)

- Failure taxonomy and figure 3. What fails most, per discipline.
- Controlled ablations: a table of baseline → +one guard → full, on the same tasks, model and judge.
- **Ideas that failed**, and why (e.g. a guard that fired but did not move the score).
- One or two concrete examples from the dev set (what the deliverable check caught, what it missed).

## 3. Engineering reasoning (25 pts)

- Walk through **one dev task** end to end: the agent's trajectory next to a licensed engineer's workflow (read the drawings → pick the code clauses → compute → check → issue the deliverable).
- Where its reasoning held up, where it took shortcuts, and which skills separated passes from failures (reading CAD/PDF drawings, checking code tables, running solvers).

## 4. Cross-model generalizability (15 pts)

| Change | Model A (family) | Model B (family) |
|---|---|---|
| baseline | | |
| + deliverable check | | |
| + review | | |
| full | | |
| tokens / cost (full) | | |

Which changes help every model, which help only one, and how the choice of model shifts accuracy and token cost. State the `model_api` committed for Stage 2.

## 5. Efficiency & scaling (20 pts; figure 2: score vs. cost)

- Dev score against cost or tokens, per variant and model.
- Where accuracy plateaus (e.g. a second fix round adds cost but no score). An estimate of the remaining headroom.

## 6. Limitations

- Local judge vs. the leaderboard judge (name the `JUDGE_MODEL` used).
- Run-to-run noise. Any subset used instead of all 29 tasks.
- Path extraction is heuristic, so it can miss deliverables named without a folder.

## Reproduce

```bash
git clone <repo> && cd saglama && python -m pytest -q tests/
# with google-research/ple next to it:
uv run python eval/run.py ../saglama --env-file local.env
```
