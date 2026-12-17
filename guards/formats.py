"""Cheap format checks for deliverable files, run in the harness container.

Graders open deliverables with ordinary libraries (python-docx, openpyxl,
pandas, ifcopenshell, a PDF reader). A file that has the right name but does
not open, or opens with nothing useful in it, scores like a missing file. These
checks catch the common ways that happens, using only the standard library.

`check(path, data)` returns `(problems, warnings)`: problems mean the file will
not open as its extension says; warnings mean it opens but something looks off.
"""

from __future__ import annotations

import csv
import io
import json
import re
import xml.etree.ElementTree as ET
import zipfile

# Text that usually means a draft was never finished.
PLACEHOLDER = re.compile(
    r"\bTODO\b|\bTBD\b|lorem ipsum|\[(?:insert|fill|todo|placeholder)[^\]]{0,60}\]"
    r"|\{\{[^}]{0,60}\}\}|<placeholder>",
    re.IGNORECASE,
)
OFFICE_PARTS = {
    ".docx": "word/document.xml",
    ".xlsx": "xl/workbook.xml",
    ".pptx": "ppt/presentation.xml",
}
TAG = re.compile(r"<[^>]+>")
CELL = re.compile(r"<c\b([^>]*)>(.*?)</c>", re.S)


def extension(path: str) -> str:
  name = path.rsplit("/", 1)[-1].lower()
  return "." + name.rsplit(".", 1)[-1] if "." in name else ""


def _text(data: bytes) -> str:
  return data.decode("utf-8", "replace")


def _placeholders(text: str) -> list[str]:
  found = sorted({m.group(0) for m in PLACEHOLDER.finditer(text)})
  if not found:
    return []
  return [f"contains placeholder-like text: {', '.join(found[:5])}"]


def _office(ext: str, data: bytes) -> tuple[list[str], list[str]]:
  try:
    archive = zipfile.ZipFile(io.BytesIO(data))
    names = set(archive.namelist())
  except zipfile.BadZipFile:
    return [
        f"not a valid {ext} file (it is not a zip package): create Office files"
        " with code, e.g. python3 with python-docx or openpyxl in the container,"
        " not as plain text with write_file"
    ], []
  if "[Content_Types].xml" not in names or OFFICE_PARTS[ext] not in names:
    return [f"not a valid {ext} file (missing {OFFICE_PARTS[ext]})"], []
  warnings: list[str] = []
  if ext == ".docx":
    text = TAG.sub(" ", _text(archive.read("word/document.xml")))
    words = len(text.split())
    if words < 40:
      warnings.append(f"the document holds only {words} words")
    warnings += _placeholders(text)
  if ext == ".xlsx":
    formulas = errors = without_value = 0
    for name in names:
      if not (name.startswith("xl/worksheets/") and name.endswith(".xml")):
        continue
      for attrs, body in CELL.findall(_text(archive.read(name))):
        if 't="e"' in attrs:
          errors += 1
        if "<f" in body:
          formulas += 1
          if "<v>" not in body and "<v " not in body:
            without_value += 1
    if errors:
      warnings.append(f"{errors} cells hold an error value (#REF!, #DIV/0!, ...)")
    if formulas and without_value == formulas:
      warnings.append(
          f"its {formulas} formulas have no saved results, so a grader that reads"
          " cell values sees empty cells: also write the computed numbers (or"
          " recalculate the workbook, e.g. with LibreOffice, before saving)"
      )
  return [], warnings


MAX_MEMBERS = 200
MEMBER_LIMIT = 8 * 2**20


def _zip(path: str, data: bytes) -> tuple[list[str], list[str]]:
  """A submission package: it must open, hold files, and each file must pass."""
  try:
    archive = zipfile.ZipFile(io.BytesIO(data))
    members = [m for m in archive.infolist() if not m.is_dir()]
  except zipfile.BadZipFile:
    return ["not a valid zip archive"], []
  if not members:
    return ["the zip archive is empty"], []
  problems, warnings = [], []
  for member in members[:MAX_MEMBERS]:
    if member.file_size > MEMBER_LIMIT or extension(member.filename) == ".zip":
      continue
    try:
      inner = archive.read(member)
    except Exception as exc:  # pylint: disable=broad-except
      problems.append(f"{member.filename} in the zip cannot be read ({exc})")
      continue
    p, w = check(member.filename, inner)
    problems += [f"{member.filename} in the zip: {x}" for x in p]
    warnings += [f"{member.filename} in the zip: {x}" for x in w]
  return problems, warnings


def check(path: str, data: bytes) -> tuple[list[str], list[str]]:
  """Checks that `data` opens as the format `path`'s extension names."""
  ext = extension(path)
  if not data:
    return ["the file is empty"], []
  if ext in OFFICE_PARTS:
    return _office(ext, data)
  if ext == ".zip":
    return _zip(path, data)
  if ext == ".pdf":
    if not data.startswith(b"%PDF"):
      return [
          "not a PDF (it does not start with %PDF): render it with code, e.g."
          " a PDF library or converter available in the container"
      ], []
    if b"%%EOF" not in data[-2048:]:
      return ["the PDF looks cut off (no %%EOF at its end)"], []
    return [], ["the PDF is under 1 KB"] if len(data) < 1024 else []
  if ext == ".ifc":
    text = _text(data[:200]) + _text(data[-200:])
    if "ISO-10303-21" not in text:
      return ["not an IFC (STEP) file: no ISO-10303-21 header"], []
    if "END-ISO-10303-21" not in text:
      return ["the IFC file looks cut off (no END-ISO-10303-21)"], []
    if not re.search(rb"^#\d+\s*=", data, re.M):
      return ["the IFC file holds no entities"], []
    return [], []
  if ext == ".json":
    try:
      json.loads(_text(data))
    except ValueError as exc:
      return [f"invalid JSON: {exc}"], []
    return [], []
  if ext == ".csv":
    try:
      rows = list(csv.reader(io.StringIO(_text(data))))
    except csv.Error as exc:
      return [f"invalid CSV: {exc}"], []
    rows = [r for r in rows if any(cell.strip() for cell in r)]
    return [], ["the CSV holds no data rows"] if len(rows) < 2 else []
  if ext == ".py":
    try:
      compile(_text(data), path, "exec")
    except SyntaxError as exc:
      return [f"Python syntax error on line {exc.lineno}: {exc.msg}"], []
    return [], _placeholders(_text(data))
  if ext in (".xml", ".svg"):
    try:
      ET.fromstring(data)
    except ET.ParseError as exc:
      return [f"invalid XML: {exc}"], []
    return [], []
  if ext == ".png":
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
      return ["not a PNG image"], []
    return [], []
  if ext in (".md", ".txt", ".html", ".htm", ".yaml", ".yml", ".tex", ".rst"):
    text = _text(data)
    if not text.strip():
      return ["the file holds only whitespace"], []
    return [], _placeholders(text)
  return [], []
