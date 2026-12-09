"""Write an eval run (from run_evals.py) to an Excel workbook a person can read.

    python evals/export_xlsx.py evals/results/<run>.json -o evals/results/hobby_projects.xlsx \
        [--review evals/results/hobby_review.json] [--after evals/results/<rerun>.json]

--review adds a person's (or Claude's) verdict per case and a list of system issues found:
    {"cases": {"<id>": {"verdict": "correct|partial|wrong", "notes": "..."}},
     "issues": [{"id": "I1", "title": "...", "cases": ["..."], "cause": "...", "fix": "...", "status": "fixed"}],
     "after": {"<id>": {"verdict": "...", "notes": "..."}}}
--after adds the result of a re-run (the same cases or a subset) next to the first one.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

HEAD = PatternFill("solid", fgColor="1F3A5F")
FILLS = {"PASS": "D9EAD3", "FAIL": "F4CCCC", "NOT RUN": "EEEEEE", "correct": "D9EAD3", "partial": "FFF2CC", "wrong": "F4CCCC"}
ORDER = {"easy": 0, "medium": 1, "hard": 2}


def _parts(rec: dict) -> str:
    out = []
    for p in rec.get("details", {}).get("parts", []):
        q = f" x{p['quantity']}" if p["quantity"] > 1 else ""
        tag = " [web]" if p.get("learned") else ""
        out.append(f"{p['instance_id']}: {p['name'] or p['id']}{q}{tag}")
    return "\n".join(out)


def _not_found(rec: dict) -> str:
    d = rec.get("details", {})
    failed = [f"{s['request']} ({s['reason'] or s['status']})" for s in d.get("sourcing", [])
              if s["status"] in ("failed", "skipped")]
    return "\n".join(failed + [f"outside plan: {m}" for m in d.get("missing_from_catalog", [])
                               if not any(m in f for f in failed)])


def _web(rec: dict) -> str:
    return "\n".join(f"{s['request']} -> {s['id']} ({s['status']})"
                     for s in rec.get("details", {}).get("sourcing", []) if s["status"] in ("found", "known"))


def _reviews(rec: dict) -> str:
    out = []
    for k, r in rec.get("details", {}).get("reviews", {}).items():
        out.append(f"{k}: {r['verdict']}")
        out += [f"  - {i}" for i in r.get("issues", [])]
    return "\n".join(out)


def _not_run(rec: dict) -> bool:
    """Stopped before the case (provider refused the key) or the provider refused the case (HTTP 401/402/403)."""
    why = " ".join(rec.get("failed_checks", []))
    return bool(rec.get("not_run")) or any(f"(HTTP {c})" in why for c in (401, 402, 403))


def _style_header(ws, widths: list[int]) -> None:
    for i, w in enumerate(widths, 1):
        cell = ws.cell(row=1, column=i)
        cell.font, cell.fill = Font(bold=True, color="FFFFFF"), HEAD
        cell.alignment = Alignment(wrap_text=True, vertical="center")
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "C2"
    ws.auto_filter.ref = ws.dimensions


def _wrap(ws) -> None:
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")


def build(run: dict, review: dict | None = None, after: dict | None = None) -> Workbook:
    review = review or {}
    verdicts = review.get("cases", {})
    after_verdicts = review.get("after", {})
    after_recs = {r["id"]: r for r in (after or {}).get("results", [])}
    recs = sorted(run["results"], key=lambda r: (ORDER.get(r.get("difficulty", ""), 9), r["id"]))
    wb = Workbook()

    # --- Summary ---------------------------------------------------------------------------------
    ws = wb.active
    ws.title = "Summary"
    ws.append(["Wirewise hobby project evaluation"])
    ws["A1"].font = Font(bold=True, size=14)
    models = sorted({r["model"] for r in recs if r.get("model") and not _not_run(r)}) or [run.get("model")]
    ws.append([f"Run: {run.get('date', '')}  mode {run.get('mode')}/{run.get('depth')}  model {', '.join(models)}"
               f"  repair rounds {run.get('max_repair_rounds')}"])
    if after:
        ws.append([f"Re-run after fixes: {after.get('date', '')}  {len(after_recs)} cases"])
    ws.append([])
    ws.append(["Difficulty", "Cases", "Not run", "Auto checks pass", "Verdict: correct", "partial", "wrong",
               "Avg model calls", "Avg time (s)", "After fixes: auto pass", "After: correct"])
    hdr = ws.max_row
    for c in range(1, 12):
        ws.cell(row=hdr, column=c).font = Font(bold=True)
    for diff in ("easy", "medium", "hard", "all"):
        rs = [r for r in recs if diff == "all" or r.get("difficulty") == diff]
        if not rs:
            continue
        ran = [r for r in rs if not _not_run(r)] or [{}]
        v = Counter(verdicts.get(r["id"], {}).get("verdict", "") for r in rs)
        final = [after_recs.get(r["id"], r) for r in rs]
        final_v = Counter((after_verdicts.get(r["id"]) or verdicts.get(r["id"], {})).get("verdict", "") for r in rs)
        ws.append([diff, len(rs), sum(_not_run(r) for r in rs), sum(r["passed"] for r in rs), v["correct"],
                   v["partial"], v["wrong"],
                   round(sum(r.get("calls", 0) for r in ran) / len(ran), 1),
                   round(sum(r.get("latency_ms", 0) for r in ran) / len(ran) / 1000, 1),
                   sum(r["passed"] for r in final) if after else "", final_v["correct"] if after_verdicts else ""])
    ws.append([])
    codes = Counter(c for r in recs for codes in r.get("initial_error_codes", {}).values() for c in codes)
    ws.append(["Most frequent first-answer check errors (fixed by the repair loop or not)"])
    ws.cell(row=ws.max_row, column=1).font = Font(bold=True)
    for code, n in codes.most_common(12):
        ws.append([code, n])
    final_codes = Counter(c for r in recs for c in r.get("bom_error_codes", []) + r.get("wiring_error_codes", []))
    ws.append([])
    ws.append(["Check errors left in the final plans"])
    ws.cell(row=ws.max_row, column=1).font = Font(bold=True)
    for code, n in final_codes.most_common(12) or [("none", 0)]:
        ws.append([code, n])
    ws.append([])
    ws.append(["Verdict legend: correct = buildable and matches the request; partial = buildable but something "
               "the request asked for is missing or a part choice / wire is questionable; wrong = not buildable "
               "or a key function is missing."])
    ws.column_dimensions["A"].width = 34
    for col in "BCDEFGHIJK":
        ws.column_dimensions[col].width = 15

    # --- Projects --------------------------------------------------------------------------------
    ws = wb.create_sheet("Projects")
    cols = [("ID", 22), ("Difficulty", 9), ("Lang", 5), ("Request", 48), ("Expected (by the test author)", 44),
            ("Board", 16), ("Parts", 46), ("Found on the web", 32), ("Not found / outside the plan", 30),
            ("Signal wires", 8), ("Power wires", 8), ("BOM errors", 14), ("Wiring errors", 16),
            ("Warnings", 40), ("Reviewers", 40), ("Questions to the user", 36), ("Auto checks", 9),
            ("Failed checks", 36), ("Verdict", 9), ("Evaluation notes", 60), ("Model calls", 7), ("Time (s)", 7),
            ("Model", 16)]
    if after:
        cols += [("After fixes: auto", 10), ("After: failed checks", 30), ("After: verdict", 10), ("After: notes", 50)]
    ws.append([c for c, _ in cols])
    for r in recs:
        d = r.get("details", {})
        warnings = [i for i in d.get("bom_issues", []) + d.get("wiring_issues", []) if i.startswith("warning")]
        v = verdicts.get(r["id"], {})
        row = [r["id"], r.get("difficulty", ""), r.get("lang", ""), r.get("description", ""), r.get("expect", ""),
               r.get("board") or "-", _parts(r), _web(r), _not_found(r), d.get("signal_wires", 0),
               d.get("power_wires", 0), ", ".join(r.get("bom_error_codes", [])) or "0",
               ", ".join(r.get("wiring_error_codes", [])) or "0", "\n".join(w.split(":", 1)[1] for w in warnings),
               _reviews(r), "\n".join(d.get("questions", [])),
               "NOT RUN" if _not_run(r) else "PASS" if r["passed"] else "FAIL",
               "\n".join(r.get("failed_checks", [])), v.get("verdict", ""), v.get("notes", ""),
               r.get("calls", 0), round(r.get("latency_ms", 0) / 1000, 1), r.get("model", "")]
        if after:
            a = after_recs.get(r["id"])
            av = after_verdicts.get(r["id"], {})
            row += (["PASS" if a["passed"] else "FAIL", "\n".join(a.get("failed_checks", []))] if a else
                    ["not re-run", ""]) + [av.get("verdict", ""), av.get("notes", "")]
        ws.append(row)
    _style_header(ws, [w for _, w in cols])
    _wrap(ws)
    names = [c for c, _ in cols]
    for row in ws.iter_rows(min_row=2):
        for idx, name in enumerate(names):
            val = row[idx].value
            if name in ("Auto checks", "Verdict", "After fixes: auto", "After: verdict") and val in FILLS:
                row[idx].fill = PatternFill("solid", fgColor=FILLS[val])

    # --- Wiring ----------------------------------------------------------------------------------
    ws = wb.create_sheet("Wiring")
    ws.append(["ID", "Difficulty", "Board", "Wire"])
    for r in recs:
        for w in r.get("details", {}).get("wires", []):
            ws.append([r["id"], r.get("difficulty", ""), r.get("board") or "-", w])
    _style_header(ws, [22, 9, 16, 80])

    # --- Issues ----------------------------------------------------------------------------------
    if review.get("issues"):
        ws = wb.create_sheet("System issues")
        cols = [("ID", 5), ("Problem", 50), ("Seen in", 30), ("Cause", 50), ("Fix", 60), ("Status", 10)]
        ws.append([c for c, _ in cols])
        for i in review["issues"]:
            ws.append([i.get("id", ""), i.get("title", ""), ", ".join(i.get("cases", [])), i.get("cause", ""),
                       i.get("fix", ""), i.get("status", "")])
        _style_header(ws, [w for _, w in cols])
        _wrap(ws)
    return wb


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run", type=Path)
    ap.add_argument("-o", "--out", type=Path, required=True)
    ap.add_argument("--review", type=Path)
    ap.add_argument("--after", type=Path)
    args = ap.parse_args(argv)
    load = lambda p: json.loads(p.read_text(encoding="utf-8")) if p else None  # noqa: E731
    wb = build(load(args.run), load(args.review), load(args.after))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(args.out)
    print(f"saved {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
