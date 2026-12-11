"""Learn seed parts without the API: a person (or Claude in a coding session) reads the pages and writes the
`submit_part` answer; this script fetches the pages and runs the same checks as the part finder.

    python -I scripts/learn_part.py fetch PAGES_DIR KEY URL [URL ...]   # save pages as text: PAGES_DIR/KEY/1.json ...
    python -I scripts/learn_part.py grep PAGES_DIR KEY [WORD ...]       # pin-table lines of the saved pages
    python -I scripts/learn_part.py check PAGES_DIR ANSWERS.json        # the same checks, nothing written
    python -I scripts/learn_part.py learn PAGES_DIR ANSWERS.json        # check each answer and learn it

ANSWERS.json is a list of {"key": KEY, "what": <seed what>, ...submit_part fields...}; `source` numbers refer
to the saved pages of that key (1-based). An answer is learned only when `sourcing.check_part` finds no
issue: every pin name and the supply range must be quoted from a fetched page. Outcomes go to
catalog/seed/progress.json like scripts/seed_catalog.py, so the two can be mixed. Several sessions working
at once use `check` only; one `learn` run afterwards writes the catalog (the files are rewritten whole).
"""

from __future__ import annotations

import html
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

MODEL = "claude-opus-5-5 (Claude Code session, no API)"
MAX_CHARS = 120_000
PIN_WORDS = ("pin", "vcc", "vin", "gnd", "ground", "supply", "voltage", "sda", "scl", "tx", "rx", "out",
             "signal", "input", "output", "operating", "power", "current", "range")


class _Text(HTMLParser):
    """Visible text of an HTML page, one line per block element / table cell."""
    SKIP = {"script", "style", "noscript", "svg", "head", "nav", "footer", "form"}
    BREAK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "table", "section", "article",
             "dt", "dd", "pre"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif tag in self.BREAK:
            self.out.append("\n")
        elif tag in ("td", "th"):
            self.out.append(" | ")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        elif tag in self.BREAK:
            self.out.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def page_text(raw: str) -> str:
    p = _Text()
    p.feed(raw)
    text = html.unescape("".join(p.out))
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line)[:MAX_CHARS]


def fetch(pages_dir: Path, key: str, urls: list[str]) -> None:
    import httpx

    folder = pages_dir / key
    folder.mkdir(parents=True, exist_ok=True)
    n = len(list(folder.glob("*.json")))  # a later fetch adds pages after the saved ones
    with httpx.Client(follow_redirects=True, timeout=30,
                      headers={"User-Agent": "Mozilla/5.0 (compatible; parts-catalog-builder)"}) as client:
        for url in urls:
            try:
                r = client.get(url)
            except httpx.HTTPError as e:
                print(f"  skip {url}: {type(e).__name__}")
                continue
            kind = r.headers.get("content-type", "")
            if r.status_code >= 400 or "html" not in kind:
                print(f"  skip {url}: HTTP {r.status_code} {kind[:30]}")
                continue
            text = page_text(r.text)
            if len(text) < 200:
                print(f"  skip {url}: only {len(text)} characters of text")
                continue
            n += 1
            (folder / f"{n}.json").write_text(json.dumps({"url": str(r.url), "content": text}, ensure_ascii=False),
                                              encoding="utf-8")
            print(f"  [{n}] {r.url} ({len(text)} chars)")


def load_pages(pages_dir: Path, key: str) -> list[dict]:
    files = sorted((pages_dir / key).glob("*.json"), key=lambda f: int(f.stem))
    return [json.loads(f.read_text(encoding="utf-8")) for f in files]


def grep(pages_dir: Path, key: str, words: list[str], limit: int = 40) -> None:
    pats = [w.lower() for w in (words or PIN_WORDS)]
    for n, page in enumerate(load_pages(pages_dir, key), 1):
        print(f"== [{n}] {page['url']}")
        shown = 0
        for line in page["content"].splitlines():
            low = line.lower()
            if len(line) <= 300 and any(re.search(r"(?<![a-z])" + re.escape(w), low) for w in pats):
                print("  " + line)
                shown += 1
                if shown >= limit:
                    print("  ...")
                    break


def learn(pages_dir: Path, answers_file: Path, catalog=None, progress_path: Path | None = None,
          write: bool = True) -> int:
    """Learn every answer that passes `check_part`; 1 when any answer had issues (those are not learned).
    `write=False` only reports (the `check` command)."""
    import importlib.util

    from app.catalog import get_catalog
    from app.models import PartRequest
    from app.sourcing import check_part, known_part, to_component

    spec = importlib.util.spec_from_file_location("seed_catalog", ROOT / "scripts" / "seed_catalog.py")
    seed = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(seed)

    catalog = catalog or get_catalog()
    progress_path = progress_path or seed.PROGRESS
    progress = seed.load_progress(progress_path)
    answers = json.loads(answers_file.read_text(encoding="utf-8"))
    bad = 0
    for a in answers:
        key, what = a.pop("key"), a.pop("what")
        req = PartRequest(request_id=a.get("id") or key, what=what, connects=[p["name"] for p in a.get("pins", [])])
        if a.get("found") is False:
            progress[what] = {"status": "failed", "reason": a.get("reason", "")[:300], "model": MODEL}
            print(f"FAIL  {what}: {a.get('reason', '')}")
            continue
        known = known_part(req, catalog)
        if known is not None:
            progress[what] = {"status": "known", "id": known.id, "model": MODEL}
            print(f"KNOWN {what} -> {known.id}")
            continue
        a["found"] = True
        pages = load_pages(pages_dir, key)
        issues = check_part(a, pages)
        if issues:
            bad += 1
            print(f"ISSUE {what}:")
            for i in issues:
                print(f"   {i.code}: {i.message}")
            continue
        comp = to_component(a, req, pages, catalog, MODEL)
        if write:
            catalog.learn(comp)
        progress[what] = {"status": "found", "id": comp.id, "urls": comp.source.urls, "model": MODEL}
        print(f"OK    {what} -> {comp.id} ({len(comp.pins)} pins)")
    if write:
        seed.save_progress(progress, progress_path)
    return 1 if bad else 0


def main(argv: list[str]) -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # pages hold symbols a Windows console code page lacks
    if len(argv) >= 3 and argv[0] == "fetch":
        fetch(Path(argv[1]), argv[2], argv[3:])
    elif len(argv) >= 3 and argv[0] == "grep":
        grep(Path(argv[1]), argv[2], argv[3:])
    elif len(argv) == 3 and argv[0] in ("learn", "check"):
        return learn(Path(argv[1]), Path(argv[2]), write=argv[0] == "learn")
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
