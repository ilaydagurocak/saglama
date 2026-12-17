"""Run one ablation variant of Sağlama on the PLE dev set.

The guards are switched with SAGLAMA_* flags under `env:` in submission.yaml.
This script writes the variant's flags into submission.yaml, runs the
competition's `eval/run.py` with `--no-export` (so your committed artifacts/
stay as they are), and puts the original submission.yaml back afterwards,
even if the run fails or you press Ctrl-C.

Examples (from the root of this repository):

  python scripts/ablate.py --ple ../ple --variant baseline --tasks lv-cable-sizing
  python scripts/ablate.py --ple ../ple --variant deliv --env-file ../ple/local.env
  python scripts/ablate.py --ple ../ple --variant full --model google-cloud/gemma-4-26b

Results land in runs/<variant>-<model>-<time>/ (git ignores runs/). Compare
variants with `python analysis/summarize.py runs/*`.

The artifacts you submit must come from a normal run of the harness you
submit: `uv run python eval/run.py <this repo>` (scripts/final_run.sh).
"""

from __future__ import annotations

import argparse
import pathlib
import re
import shutil
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
YAML = ROOT / "submission.yaml"

# Each variant adds one guard to the baseline, then all of them together.
VARIANTS = {
    "baseline": {"SAGLAMA_PRESET": "baseline"},
    "deliv": {"SAGLAMA_PRESET": "baseline", "SAGLAMA_DELIVERABLE_CHECK": "1"},
    "draft": {"SAGLAMA_PRESET": "baseline", "SAGLAMA_EARLY_DRAFT": "1"},
    "review": {"SAGLAMA_PRESET": "baseline", "SAGLAMA_SELF_REVIEW": "1"},
    "calc": {"SAGLAMA_PRESET": "baseline", "SAGLAMA_CALC_TOOL": "1"},
    "mcp": {"SAGLAMA_PRESET": "baseline", "SAGLAMA_MCP": "1"},
    "summary": {"SAGLAMA_PRESET": "baseline", "SAGLAMA_SUMMARY": "1"},
    "full": {"SAGLAMA_PRESET": "full"},
    "full-no-review": {"SAGLAMA_PRESET": "full", "SAGLAMA_SELF_REVIEW": "0"},
}


def with_env(text: str, flags: dict[str, str], model: str | None) -> str:
  """Returns submission.yaml text with `env:` (and maybe model_api) replaced."""
  lines = text.splitlines()
  out, skipping = [], False
  for line in lines:
    if skipping:
      if line.startswith((" ", "\t")) or not line.strip():
        continue
      skipping = False
    if line.startswith("env:"):
      skipping = True
      continue
    if model and line.startswith("model_api:"):
      line = f"model_api: {model}"
    out.append(line)
  while out and not out[-1].strip():
    out.pop()
  out.append("env:")
  out += [f'  {k}: "{v}"' for k, v in flags.items()]
  return "\n".join(out) + "\n"


def main() -> int:
  parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
  parser.add_argument("--ple", required=True, help="path to your clone of google-research/ple")
  parser.add_argument("--variant", required=True, choices=sorted(VARIANTS))
  parser.add_argument("--model", help="model_api for this run (default: the one in submission.yaml)")
  parser.add_argument("--tasks", help="comma-separated dev task ids (default: all 29)")
  parser.add_argument("--env-file", help="local.env with the proxy, judge and HF settings")
  parser.add_argument("--extra", nargs=argparse.REMAINDER, default=[], help="more eval/run.py flags")
  args = parser.parse_args()

  ple = pathlib.Path(args.ple).resolve()
  if not (ple / "eval" / "run.py").is_file():
    print(f"{ple} is not a PLE clone (no eval/run.py)", file=sys.stderr)
    return 2
  original = YAML.read_text(encoding="utf-8")
  model = args.model or re.search(r"^model_api:\s*(\S+)", original, re.M).group(1)
  stamp = time.strftime("%Y%m%d-%H%M%S")
  out = ROOT / "runs" / f"{args.variant}-{model.split('/')[-1]}-{stamp}"
  backup = YAML.with_suffix(".yaml.ablate-backup")
  shutil.copyfile(YAML, backup)
  command = [
      "uv", "run", "python", "eval/run.py", str(ROOT),
      "--no-export", "--out", str(out),
  ]
  if args.tasks:
    command += ["--tasks", args.tasks]
  if args.env_file:
    command += ["--env-file", str(pathlib.Path(args.env_file).resolve())]
  command += args.extra
  try:
    YAML.write_text(with_env(original, VARIANTS[args.variant], args.model), encoding="utf-8")
    print(f"variant {args.variant}: {VARIANTS[args.variant]}  model {model}")
    print("running:", " ".join(command))
    code = subprocess.call(command, cwd=ple)
  finally:
    YAML.write_text(original, encoding="utf-8")
    backup.unlink(missing_ok=True)
  print(f"results: {out}/results.json (exit code {code})")
  (out / "variant.txt").parent.mkdir(parents=True, exist_ok=True)
  (out / "variant.txt").write_text(f"{args.variant}\n{model}\n", encoding="utf-8")
  return code


if __name__ == "__main__":
  sys.exit(main())
