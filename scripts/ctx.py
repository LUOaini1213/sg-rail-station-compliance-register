"""Research helper: print the main text of a cached page, or LEN characters from a regex match.

Usage: python scripts/ctx.py URL [REGEX] [LEN] [--skip N]
The page is cut at its main-content marker first, so navigation menus are left out.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from stationreg import sources  # noqa: E402

MARK = r'id="(mainContent|main-content|main)"|<main\b|<article\b'


def main_text(url: str) -> str:
    raw = sources.fetch(url)
    data = raw.read_bytes()
    if data[:5] == b"%PDF-":
        return sources.norm(sources.page_text(raw))
    page = data.decode("utf-8", errors="replace")
    m = re.search(MARK, page)
    if m:
        page = "<div " + page[m.start():]
    return sources.norm(sources.html_text(page))


def main() -> int:
    args = sys.argv[1:]
    skip = 0
    if "--skip" in args:
        i = args.index("--skip")
        skip = int(args[i + 1])
        del args[i:i + 2]
    url = args[0]
    pattern = args[1] if len(args) > 1 else None
    length = int(args[2]) if len(args) > 2 else 2500
    text = main_text(url)
    sys.stdout.reconfigure(encoding="utf-8")
    start = 0
    if pattern:
        hits = list(re.finditer(pattern, text))
        if len(hits) <= skip:
            print(f"[no match {skip} for {pattern!r} in {len(text)} chars] {url}")
            return 1
        start = hits[skip].start()
    print(f"[{len(text)} chars] {url}\n{text[start:start + length]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
