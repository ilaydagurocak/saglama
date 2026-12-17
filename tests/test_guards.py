"""Unit tests for the guard layers (no model, no network)."""

import asyncio
import io
import pathlib
import sys
import zipfile

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from fakes import LocalSession  # noqa: E402
from guards import calc, checklist, config, deliverables, formats, summary  # noqa: E402


def run(coro):
  return asyncio.run(coro)


def office(ext: str, parts: dict[str, str]) -> bytes:
  buf = io.BytesIO()
  with zipfile.ZipFile(buf, "w") as z:
    z.writestr("[Content_Types].xml", "<Types/>")
    for name, text in parts.items():
      z.writestr(name, text)
  return buf.getvalue()


# --- config -----------------------------------------------------------------


def test_config_presets_and_overrides():
  assert config.from_env({}).name == "deliv+draft+review+calc+mcp+summary"
  assert config.from_env({"SAGLAMA_PRESET": "baseline"}).name == "baseline"
  one = config.from_env({"SAGLAMA_PRESET": "baseline", "SAGLAMA_DELIVERABLE_CHECK": "1"})
  assert one.name == "deliv"
  assert config.from_env({"SAGLAMA_EARLY_DRAFT_AT_PCT": "30"}).early_draft_at == 0.3
  with pytest.raises(ValueError):
    config.from_env({"SAGLAMA_CALC_TOOL": "maybe"})
  with pytest.raises(ValueError):
    config.from_env({"SAGLAMA_MAX_FIX_ROUNDS": "9"})


# --- deliverable extraction -------------------------------------------------

BRIEF = """Review the drawings in /app/files/drawings/S-101.pdf and the soil report
/app/files/geotech/borings.xlsx.

Write the settlement memo to /app/files/output/settlement_memo.docx and save the
calculation workbook as output/calcs.xlsx. Revise /app/files/schedule.csv so the
footing sizes match. See https://example.com/spec/guide.pdf for background.

Deliverables:
- /app/files/output/register.json
"""


def test_extract_finds_paths_and_output_context():
  targets = {t.path: t for t in deliverables.extract(BRIEF, "/app")}
  assert "/app/files/output/settlement_memo.docx" in targets
  assert "/app/output/calcs.xlsx" in targets  # relative to the workdir
  assert targets["/app/files/output/settlement_memo.docx"].output_context
  assert targets["/app/files/schedule.csv"].output_context  # "Revise"
  assert targets["/app/files/output/register.json"].output_context  # list
  assert not targets["/app/files/drawings/S-101.pdf"].output_context
  assert not any("example.com" in p or p.endswith("guide.pdf") for p in targets)


def test_extract_ignores_bare_file_names():
  targets = deliverables.extract("Save the memo as memo.docx.", "/app")
  assert targets == []


def test_check_reports_missing_unchanged_and_bad_formats(tmp_path):
  (tmp_path / "in").mkdir()
  (tmp_path / "in" / "drawing.pdf").write_bytes(b"%PDF-1.7 ... %%EOF")
  (tmp_path / "schedule.csv").write_text("a,b\n1,2\n")
  brief = (
      f"Read {tmp_path}/in/drawing.pdf. Write the memo to {tmp_path}/out/memo.docx,"
      f" the data to {tmp_path}/out/data.json and update {tmp_path}/schedule.csv."
  )
  session = LocalSession(tmp_path, brief)
  targets = run(deliverables.start(session, brief, str(tmp_path)))
  wanted = {t.path for t in targets if t.deliverable}
  assert f"{tmp_path}/in/drawing.pdf" not in wanted  # an existing input
  assert f"{tmp_path}/schedule.csv" in wanted  # existing, but to update

  report = run(deliverables.check(session, targets))
  text = "\n".join(report.issues)
  assert "memo.docx does not exist" in text
  assert "data.json does not exist" in text
  assert "schedule.csv has not been changed" in text

  (tmp_path / "out").mkdir()
  (tmp_path / "out" / "memo.docx").write_bytes(b"not a zip")
  (tmp_path / "out" / "data.json").write_text("{bad json")
  report = run(deliverables.check(session, targets))
  text = "\n".join(report.issues)
  assert "memo.docx: not a valid .docx" in text
  assert "data.json: invalid JSON" in text
  assert "Before you finish" in deliverables.feedback(report)


def test_check_passes_good_deliverables(tmp_path):
  brief = f"Write the memo to {tmp_path}/out/memo.md and {tmp_path}/out/data.json."
  session = LocalSession(tmp_path, brief)
  targets = run(deliverables.start(session, brief, str(tmp_path)))
  (tmp_path / "out").mkdir()
  (tmp_path / "out" / "memo.md").write_text("# Memo\nSettlement is 18 mm, below the 25 mm limit.\n")
  (tmp_path / "out" / "data.json").write_text('{"settlement_mm": 18}')
  report = run(deliverables.check(session, targets))
  assert report.ok, report.issues
  assert {p for p, _ in report.present} == {f"{tmp_path}/out/memo.md", f"{tmp_path}/out/data.json"}


def test_output_folder_needs_new_files(tmp_path):
  (tmp_path / "out").mkdir()
  brief = f"Save every sheet you revise to {tmp_path}/out/ as PDF."
  session = LocalSession(tmp_path, brief)
  targets = run(deliverables.start(session, brief, str(tmp_path)))
  assert [t.path for t in targets if t.is_dir] == [f"{tmp_path}/out"]
  report = run(deliverables.check(session, targets))
  assert any("no new or changed files" in i for i in report.issues)
  (tmp_path / "out" / "C-101.pdf").write_bytes(b"%PDF-1.7\n" + b"x" * 2000 + b"\n%%EOF\n")
  report = run(deliverables.check(session, targets))
  assert report.ok, report.issues


# --- formats ----------------------------------------------------------------


def test_formats_office_and_text():
  docx = office(".docx", {"word/document.xml": "<w:t>" + "word " * 60 + "</w:t>"})
  assert formats.check("a.docx", docx) == ([], [])
  short = office(".docx", {"word/document.xml": "<w:t>TODO write this</w:t>"})
  _, warnings = formats.check("a.docx", short)
  assert any("words" in w for w in warnings) and any("TODO" in w for w in warnings)
  problems, _ = formats.check("a.xlsx", office(".xlsx", {"word/document.xml": ""}))
  assert problems and "xl/workbook.xml" in problems[0]
  assert formats.check("a.md", b"   \n")[0]
  assert formats.check("a.py", b"def f(:\n")[0]
  assert formats.check("a.csv", b"a,b\n1,2\n") == ([], [])


def test_formats_xlsx_formulas_without_values():
  sheet = '<sheetData><row><c r="A1"><f>B1*2</f></c><c r="B1"><v>3</v></c></row></sheetData>'
  data = office(".xlsx", {"xl/workbook.xml": "<workbook/>", "xl/worksheets/sheet1.xml": sheet})
  _, warnings = formats.check("calc.xlsx", data)
  assert any("no saved results" in w for w in warnings)
  with_value = sheet.replace("<f>B1*2</f>", "<f>B1*2</f><v>6</v>")
  data = office(".xlsx", {"xl/workbook.xml": "<workbook/>", "xl/worksheets/sheet1.xml": with_value})
  assert formats.check("calc.xlsx", data) == ([], [])


def test_formats_zip_checks_its_members():
  good = io.BytesIO()
  with zipfile.ZipFile(good, "w") as z:
    z.writestr("design_basis.md", "# Basis\nLoads per ASCE 7-22.\n")
    z.writestr("register.json", '{"ok": true}')
  assert formats.check("out/submission.zip", good.getvalue()) == ([], [])
  bad = io.BytesIO()
  with zipfile.ZipFile(bad, "w") as z:
    z.writestr("calc.xlsx", "plain text, not a workbook")
    z.writestr("notes.md", "TODO")
  problems, warnings = formats.check("out/submission.zip", bad.getvalue())
  assert problems and problems[0].startswith("calc.xlsx in the zip: not a valid .xlsx")
  assert any("notes.md in the zip" in w for w in warnings)
  assert formats.check("a.zip", b"PK nope")[0] == ["not a valid zip archive"]


def test_formats_ifc_and_pdf():
  ifc = b"ISO-10303-21;\nHEADER;\nENDSEC;\nDATA;\n#1=IFCPROJECT('x');\nENDSEC;\nEND-ISO-10303-21;\n"
  assert formats.check("m.ifc", ifc) == ([], [])
  assert formats.check("m.ifc", b"hello")[0]
  assert formats.check("r.pdf", b"%PDF-1.4 cut")[0]


# --- checklist, summary, calc -----------------------------------------------


def test_checklist_keeps_requirements_in_order():
  text = (
      "The memo must state the allowable bearing pressure.\n"
      "1. Size each footing for the factored loads\n"
      "2. List the governing load combination\n"
      "Background: the site is flat. The report shall cite ACI 318.\n"
  )
  items = checklist.extract(text)
  assert items[0].startswith("The memo must state")
  assert "Size each footing for the factored loads" in items
  assert any("ACI 318" in i for i in items)
  assert not any(i.startswith("Background") for i in items)
  prompt = checklist.review_prompt(items, ["/app/out/memo.docx"])
  assert "/app/out/memo.docx" in prompt and "1. The memo must" in prompt


def test_summary_lists_unnamed_deliverables():
  text = summary.complete("Done.", [("/app/out/memo.docx", 20480)], ["/app/out/x.json does not exist"])
  assert "/app/out/memo.docx (20.0 KB)" in text and "Not delivered" in text
  named = summary.complete("Wrote /app/out/memo.docx.", [("/app/out/memo.docx", 10)], [])
  assert named == "Wrote /app/out/memo.docx."


def test_calc_units():
  assert calc.evaluate("1200 kip*ft / (36 ksi)", "inch**3").startswith("400 in")
  assert calc.evaluate("25 psf * 30 ft * 60 ft", "kN").startswith("200.17 kN")
  assert calc.evaluate("100 gpm", "L/s").startswith("6.30902")
  assert calc.evaluate("5 m", "kg").startswith("error: the units do not match")
  assert calc.evaluate("__import__('os')").startswith("error")
  assert calc.evaluate("").startswith("error")
