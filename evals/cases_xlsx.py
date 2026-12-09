"""Write an eval case file (e.g. evals/hobby_cases_2.json) to an Excel workbook a person can review
before the cases are run:

    python evals/cases_xlsx.py evals/hobby_cases_2.json -o evals/results/hobby_cases_2.xlsx

Sheet "Projects": one row per case with the request, the expected design, why it may fail (the
case's "risk", if any), the automatic checks in plain words, and two empty columns for the reviewer
(a verdict from a list: OK / Change / Remove, and notes).
Sheet "Summary": cases per difficulty and language.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

HEAD = PatternFill("solid", fgColor="1F3A5F")
FILL = {"easy": "E8F5E9", "medium": "FFF8E1", "hard": "FDECEA"}
REVIEW = PatternFill("solid", fgColor="EEF3FB")


def _alts(group: list[str]) -> str:
    return " or ".join(group)


def checks_text(checks: dict) -> str:
    """The automatic checks of one case, one per line, in plain words."""
    lines = []
    if checks.get("board_one_of"):
        lines.append(f"Board: {_alts(checks['board_one_of'])}")
    for group in checks.get("must_include_any", []):
        lines.append(f"Has: {_alts(group)}")
    for group in checks.get("must_include_like", []):
        lines.append(f"Has a part named like: {' / '.join(g.replace('|', ' / ') for g in group)}")
    for part, n in (checks.get("min_count") or {}).items():
        lines.append(f"At least {n} x {part}")
    for w in checks.get("wiring_must_have", []):
        pins = w["pin"] if isinstance(w["pin"], str) else "/".join(w["pin"])
        caps = w["board_cap"] if isinstance(w["board_cap"], str) else " or ".join(w["board_cap"])
        lines.append(f"{w['component']}.{pins} on a board pin with {caps}")
    if checks.get("min_questions"):
        lines.append(f"Asks at least {checks['min_questions']} question(s)")
    if checks.get("safety_warning"):
        lines.append("Gives a safety warning")
    if checks.get("must_not_include"):
        lines.append(f"Does not use: {', '.join(checks['must_not_include'])}")
    errs = (checks.get("max_bom_errors"), checks.get("max_wiring_errors"))
    if errs == (0, 0):
        lines.append("No BOM or wiring errors")
    else:
        if errs[0] is not None:
            lines.append(f"At most {errs[0]} BOM error(s)")
        if errs[1] is not None:
            lines.append(f"At most {errs[1]} wiring error(s)")
    return "\n".join(lines)


def build(cases: list[dict], title: str) -> Workbook:
    wb = Workbook()
    ws = wb.active
    ws.title = "Projects"
    cols = [("ID", 24), ("Difficulty", 10), ("Lang", 6), ("Request (what the user types)", 60),
            ("Expected design (by the test author)", 55), ("Why it may fail", 40), ("Automatic checks", 46),
            ("Your verdict", 13), ("Your notes", 40)]
    ws.append([c for c, _ in cols])
    for k, (_, width) in enumerate(cols, 1):
        cell = ws.cell(row=1, column=k)
        cell.font, cell.fill = Font(bold=True, color="FFFFFF"), HEAD
        cell.alignment = Alignment(vertical="center", wrap_text=True)
        ws.column_dimensions[cell.column_letter].width = width
    for c in cases:
        ws.append([c["id"], c.get("difficulty", ""), c.get("lang", ""), c["description"], c.get("expect", ""),
                   c.get("risk", ""), checks_text(c.get("checks", {})), "", ""])
        row = ws.max_row
        fill = PatternFill("solid", fgColor=FILL.get(c.get("difficulty", ""), "FFFFFF"))
        for k in range(1, len(cols) + 1):
            cell = ws.cell(row=row, column=k)
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            cell.fill = REVIEW if k > 7 else fill
    verdict = DataValidation(type="list", formula1='"OK,Change,Remove"', allow_blank=True)
    ws.add_data_validation(verdict)
    verdict.add(f"H2:H{ws.max_row}")
    ws.freeze_panes = "D2"
    ws.auto_filter.ref = ws.dimensions

    s = wb.create_sheet("Summary", 0)
    s.append([title])
    s["A1"].font = Font(bold=True, size=14)
    s.append([f"{len(cases)} cases. Review them in the Projects sheet: pick OK / Change / Remove in "
              "'Your verdict' and write what to change in 'Your notes'."])
    s.append([])
    langs = sorted({c.get("lang", "") for c in cases})
    s.append(["Difficulty", "Cases", *langs])
    for k in range(1, 3 + len(langs)):
        s.cell(row=s.max_row, column=k).font = Font(bold=True)
    for diff in ("easy", "medium", "hard", "all"):
        rs = [c for c in cases if diff == "all" or c.get("difficulty") == diff]
        n = Counter(c.get("lang", "") for c in rs)
        s.append([diff, len(rs), *[n[x] for x in langs]])
    s.column_dimensions["A"].width = 14
    return wb


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cases", type=Path)
    ap.add_argument("-o", "--out", type=Path, required=True)
    args = ap.parse_args()
    cases = json.loads(args.cases.read_text(encoding="utf-8"))
    build(cases, f"Wirewise eval cases: {args.cases.name}").save(args.out)
    print(f"saved {args.out}")


if __name__ == "__main__":
    main()
