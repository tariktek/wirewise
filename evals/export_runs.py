"""Export the public site's run log (`runs.jsonl`, written with COLLECT_RUNS=1) to Excel.

    python evals/export_runs.py /path/to/runs.jsonl                  # -> runs.xlsx next to it
    python evals/export_runs.py runs.jsonl -o evals/results/site_runs.xlsx

Sheets: Summary (plans, failures, votes, cost, most frequent check codes), Runs (one row per plan with
its last 👍/👎 and its comments), Feedback (every vote; the page sends the vote at once and again with
a comment). Visitors appear only as their hashed id.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

from openpyxl import Workbook

sys.path.insert(0, str(Path(__file__).resolve().parent))
from export_xlsx import _style_header, _wrap  # noqa: E402


def read(path: Path) -> tuple[list[dict], list[dict]]:
    runs, feedback = [], []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            continue  # a line cut short by a crash
        (feedback if rec.get("type") == "feedback" else runs).append(rec)
    return runs, feedback


def _parts(run: dict) -> str:
    out = []
    for c in (run.get("bom") or {}).get("components", []):
        q = f" x{c['quantity']}" if c.get("quantity", 1) > 1 else ""
        value = f" {c['value']}" if c.get("value") else ""
        out.append(f"{c['instance_id']}: {c.get('name') or c['id']}{value}{q}")
    return "\n".join(out)


def _codes(run: dict, level: str) -> str:
    return ", ".join(f"{k}: {c}" for k, v in (run.get("validation") or {}).items() for c in v.get(level, []))


def build(runs: list[dict], feedback: list[dict]) -> Workbook:
    votes: dict[str, list[dict]] = defaultdict(list)
    for f in feedback:
        votes[f["run_id"]].append(f)
    wb = Workbook()

    ws = wb.active
    ws.title = "Summary"
    done = [r for r in runs if r.get("status") == "done"]
    errors = Counter(c for r in done for v in (r.get("validation") or {}).values() for c in v.get("errors", []))
    warnings = Counter(c for r in done for v in (r.get("validation") or {}).values() for c in v.get("warnings", []))
    rows = [
        ("Plans", len(runs)), ("Finished", len(done)), ("Failed", len(runs) - len(done)),
        ("Visitors", len({r.get("visitor") for r in runs})),
        ("Without a board", sum(1 for r in done if (r.get("spec") or {}).get("architecture") == "mcu_less")),
        ("Finished with check errors", sum(1 for r in done if _codes(r, "errors"))),
        ("Rated plans", len(votes)),
        ("Thumbs up", sum(1 for fb in votes.values() if fb[-1].get("vote") == "up")),
        ("Thumbs down", sum(1 for fb in votes.values() if fb[-1].get("vote") == "down")),
        ("Cost (USD)", round(sum(r.get("cost_usd") or 0 for r in runs), 4)),
        ("Average seconds", round(sum(r.get("seconds") or 0 for r in done) / max(1, len(done)), 1)),
        ("Most frequent errors", ", ".join(f"{c} x{n}" for c, n in errors.most_common(8))),
        ("Most frequent warnings", ", ".join(f"{c} x{n}" for c, n in warnings.most_common(8))),
    ]
    ws.append(["Measure", "Value"])
    for row in rows:
        ws.append(list(row))
    _style_header(ws, [28, 90])
    ws.freeze_panes = "A2"
    _wrap(ws)

    ws = wb.create_sheet("Runs")
    head = ["Time", "Run", "Visitor", "Kind", "Status", "Description", "Settings", "Approach", "Spec answers",
            "Parts", "Wires", "Errors", "Warnings", "Repair rounds", "Models", "Seconds", "Cost (USD)", "Vote",
            "Comments"]
    ws.append(head)
    for r in runs:
        spec = r.get("spec") or {}
        answers = "\n".join(f"{a.get('question')} -> {a.get('answer')}" for a in spec.get("answers", []) if a.get("answer"))
        fb = votes.get(r.get("run_id"), [])
        settings = json.dumps({k: v for k, v in (r.get("constraints") or {}).items()}, ensure_ascii=False) + \
            f" depth={r.get('depth')} approve={','.join(r.get('approve') or []) or '-'}"
        ws.append([
            r.get("time"), r.get("run_id"), r.get("visitor"), r.get("kind"), r.get("status"), r.get("description"),
            settings, f"{spec.get('architecture', '')} {spec.get('topology', '')}".strip(), answers, _parts(r),
            len((r.get("wiring") or {}).get("connections", [])), _codes(r, "errors"), _codes(r, "warnings"),
            ", ".join(f"{k} {n}" for k, n in (r.get("repair_rounds") or {}).items() if n),
            ", ".join(r.get("models") or []), r.get("seconds"), r.get("cost_usd"),
            ("+" if fb[-1].get("vote") == "up" else "-") if fb else "", "\n".join(f["comment"] for f in fb if f.get("comment")),
        ])
    _style_header(ws, [19, 18, 18, 10, 9, 60, 30, 22, 40, 45, 8, 40, 40, 18, 18, 9, 10, 7, 40])
    _wrap(ws)

    ws = wb.create_sheet("Feedback")
    ws.append(["Time", "Run", "Visitor", "Vote", "Comment", "Description"])
    by_id = {r.get("run_id"): r for r in runs}
    for f in feedback:
        ws.append([f.get("time"), f.get("run_id"), f.get("visitor"), f.get("vote"), f.get("comment"),
                   (by_id.get(f.get("run_id")) or {}).get("description", "")])
    _style_header(ws, [19, 18, 18, 7, 60, 60])
    _wrap(ws)
    return wb


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("runs", type=Path, help="runs.jsonl from the site's data volume")
    ap.add_argument("-o", "--out", type=Path, help="Excel file to write (default: next to the log)")
    args = ap.parse_args(argv)
    runs, feedback = read(args.runs)
    out = args.out or args.runs.with_suffix(".xlsx")
    build(runs, feedback).save(out)
    print(f"{len(runs)} runs, {len(feedback)} votes -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
